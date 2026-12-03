import os
from pathlib import Path

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import sessionmaker

from app.models.database_models import Base
# Import auth, api_key, conversation & knowledge models so Base.metadata.create_all() picks them up
import app.models.auth_models  # noqa: F401
import app.models.api_key_models  # noqa: F401
import app.models.conversation_models  # noqa: F401
import app.models.knowledge_models  # noqa: F401

# Resolve absolute path to canonical backend/oracto.db so working directory changes do not fork DB
_BACKEND_DIR = Path(__file__).resolve().parent.parent.parent
_DEFAULT_DB_PATH = _BACKEND_DIR / "oracto.db"


def _resolve_database_url() -> str:
    raw = (
        os.getenv("DATABASE_URL")
        or os.getenv("ORACTO_DATABASE_URL")
        or f"sqlite:///{_DEFAULT_DB_PATH.as_posix()}"
    ).strip()
    # Normalize Render/Neon postgres:// or postgresql:// URLs to psycopg v3 driver
    if raw.startswith("postgres://"):
        return "postgresql+psycopg://" + raw[len("postgres://"):]
    if raw.startswith("postgresql://") and "+psycopg" not in raw:
        return "postgresql+psycopg://" + raw[len("postgresql://"):]
    return raw


DATABASE_URL = _resolve_database_url()
IS_SQLITE = DATABASE_URL.startswith("sqlite")

if IS_SQLITE:
    engine = create_engine(
        DATABASE_URL,
        connect_args={"check_same_thread": False},
    )
else:
    engine = create_engine(
        DATABASE_URL,
        pool_pre_ping=True,
        pool_recycle=300,
        pool_size=5,
        max_overflow=5,
    )


SessionLocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    bind=engine,
)


def _migrate_actual_cost_nullable(connection):
    """Safely migrate legacy completion_records where actual_cost is NOT NULL to NULLABLE.

    SQLite ALTER TABLE does not support modifying column nullability in-place.
    This performs an idempotent, transactional table recreation following the
    official SQLite 12-step table-schema modification procedure.
    """
    # 1. Check current nullability via PRAGMA table_info
    cursor = connection.exec_driver_sql("PRAGMA table_info(completion_records)").fetchall()
    cost_col = next((col for col in cursor if col[1] == "actual_cost"), None)
    if cost_col is None:
        return

    # col[3] is the 'notnull' flag: 0 means nullable, 1 means NOT NULL
    is_not_null = cost_col[3] == 1
    if not is_not_null:
        # Already nullable; nothing to do
        return

    # 2. Rebuild table transactionally
    connection.exec_driver_sql("PRAGMA foreign_keys=OFF")

    # Fetch existing column names dynamically to guarantee 100% data preservation
    existing_cols = [col[1] for col in cursor]
    cols_joined = ", ".join(f'"{c}"' for c in existing_cols)

    connection.exec_driver_sql(
        f"CREATE TABLE completion_records_migration_backup AS SELECT {cols_joined} FROM completion_records"
    )
    connection.exec_driver_sql("DROP TABLE completion_records")

    # Recreate the table with the canonical metadata schema (where actual_cost is nullable)
    Base.metadata.tables["completion_records"].create(connection)

    # Copy data back from the backup
    connection.exec_driver_sql(
        f"INSERT INTO completion_records ({cols_joined}) SELECT {cols_joined} FROM completion_records_migration_backup"
    )
    connection.exec_driver_sql("DROP TABLE completion_records_migration_backup")

    # Recreate model indexes if not present
    connection.exec_driver_sql(
        "CREATE INDEX IF NOT EXISTS ix_completion_records_request_id ON completion_records (request_id)"
    )
    connection.exec_driver_sql(
        "CREATE INDEX IF NOT EXISTS ix_completion_records_user_id ON completion_records (user_id)"
    )

    connection.exec_driver_sql("PRAGMA foreign_keys=ON")


def create_tables():
    Base.metadata.create_all(
        bind=engine,
    )
    # ── safe migrations for completion_records (SQLite legacy DBs only) ─────
    insp = inspect(engine)
    is_sqlite = engine.dialect.name == "sqlite"
    if is_sqlite and insp.has_table("completion_records"):
        columns = {col["name"] for col in insp.get_columns("completion_records")}
        missing_columns = {
            "user_id": "INTEGER REFERENCES users(id)",
            "verification_method": (
                "VARCHAR(20) NOT NULL DEFAULT 'unknown'"
            ),
            "primary_provider": "VARCHAR(50) NOT NULL DEFAULT ''",
            "primary_model": "VARCHAR(100) NOT NULL DEFAULT ''",
            "final_provider": "VARCHAR(50) NOT NULL DEFAULT ''",
            "final_model": "VARCHAR(100) NOT NULL DEFAULT ''",
            "fallback_used": "BOOLEAN NOT NULL DEFAULT 0",
            "fallback_reason": "TEXT",
            "quality_escalated": "BOOLEAN NOT NULL DEFAULT 0",
            "initial_model": "VARCHAR(100) NOT NULL DEFAULT ''",
            "initial_quality_score": "FLOAT",
            "final_quality_score": "FLOAT",
            "escalation_reason": "TEXT",
            "bleu_score": "REAL",
            "perplexity_score": "REAL",
            "hallucination_rate": "REAL",
            "rouge_score": "REAL",
            "response_source": "VARCHAR(50) NOT NULL DEFAULT 'live_provider'",
            "response_type": "VARCHAR(50) NOT NULL DEFAULT 'live_generation'",
            "operating_mode": "VARCHAR(20) NOT NULL DEFAULT 'auto'",
            "knowledge_record_id": "VARCHAR(32)",
            "knowledge_confidence": "REAL",
        }
        with engine.begin() as connection:
            for name, column_type in missing_columns.items():
                if name not in columns:
                    connection.execute(
                        text(
                            f"ALTER TABLE completion_records "
                            f"ADD COLUMN {name} {column_type}"
                        )
                    )

            # Ensure actual_cost is nullable on legacy databases
            _migrate_actual_cost_nullable(connection)

    # ── safe migrations for benchmark_runs (SQLite legacy DBs only) ──────────
    if is_sqlite and insp.has_table("benchmark_runs"):
        bench_columns = {col["name"] for col in insp.get_columns("benchmark_runs")}
        if "user_id" not in bench_columns:
            with engine.begin() as connection:
                connection.execute(
                    text(
                        "ALTER TABLE benchmark_runs "
                        "ADD COLUMN user_id INTEGER REFERENCES users(id)"
                    )
                )

    # ── seed persistent offline knowledge base (idempotent) ─────────────────
    try:
        from app.services.offline_knowledge_service import offline_knowledge_service

        with SessionLocal() as seed_db:
            offline_knowledge_service.ensure_seeded(seed_db)
    except Exception:
        pass


def get_db():
    db = SessionLocal()

    try:
        yield db
    finally:
        db.close()
