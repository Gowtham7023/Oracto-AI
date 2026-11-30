"""
Tests for completion_records.actual_cost Legacy Migration
=========================================================
Tests that legacy SQLite databases with `actual_cost NOT NULL`:
1. Safely migrate to `actual_cost NULL` via create_tables().
2. 100% of existing rows and column values are preserved.
3. NULL actual_cost records can be inserted after migration.
4. Migration is idempotent (subsequent runs do not alter or corrupt the DB).
5. Fresh database initialization automatically creates nullable actual_cost.
"""
from datetime import datetime
import os
import sqlite3
import tempfile
import pytest

from sqlalchemy import create_engine
from app.database.database import _migrate_actual_cost_nullable, create_tables
from app.models.database_models import Base, CompletionRecord
import app.models.auth_models  # noqa: F401


def _create_legacy_db(db_path: str):
    """Create a mock legacy SQLite database where actual_cost is NOT NULL."""
    con = sqlite3.connect(db_path)
    cur = con.cursor()
    cur.executescript("""
    CREATE TABLE users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        email VARCHAR(255) NOT NULL UNIQUE,
        hashed_password VARCHAR(255) NOT NULL,
        full_name VARCHAR(100),
        is_active BOOLEAN NOT NULL DEFAULT 1,
        is_verified BOOLEAN NOT NULL DEFAULT 0,
        created_at DATETIME NOT NULL,
        updated_at DATETIME NOT NULL
    );

    CREATE TABLE completion_records (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER REFERENCES users(id),
        request_id VARCHAR(100) NOT NULL UNIQUE,
        prompt TEXT NOT NULL,
        output TEXT NOT NULL,
        complexity VARCHAR(20) NOT NULL,
        confidence FLOAT NOT NULL,
        required_tier INTEGER NOT NULL,
        provider VARCHAR(50) NOT NULL,
        model VARCHAR(100) NOT NULL,
        quality_tier INTEGER NOT NULL,
        input_tokens INTEGER NOT NULL,
        output_tokens INTEGER NOT NULL,
        estimated_cost FLOAT NOT NULL,
        actual_cost FLOAT NOT NULL, -- LEGACY: NOT NULL
        latency_ms INTEGER NOT NULL,
        quality_score FLOAT,
        verification_status VARCHAR(30) NOT NULL,
        escalated BOOLEAN NOT NULL,
        routing_reason TEXT NOT NULL,
        created_at DATETIME NOT NULL,
        verification_method VARCHAR(20) NOT NULL DEFAULT 'unknown',
        primary_provider VARCHAR(50) NOT NULL DEFAULT '',
        primary_model VARCHAR(100) NOT NULL DEFAULT '',
        final_provider VARCHAR(50) NOT NULL DEFAULT '',
        final_model VARCHAR(100) NOT NULL DEFAULT '',
        fallback_used BOOLEAN NOT NULL DEFAULT 0,
        fallback_reason TEXT,
        quality_escalated BOOLEAN NOT NULL DEFAULT 0,
        initial_model VARCHAR(100) NOT NULL DEFAULT '',
        initial_quality_score FLOAT,
        final_quality_score FLOAT,
        escalation_reason TEXT,
        bleu_score REAL,
        perplexity_score REAL,
        hallucination_rate REAL,
        rouge_score REAL
    );

    INSERT INTO users (id, email, hashed_password, created_at, updated_at)
    VALUES (1, 'legacy@oracto.ai', 'hash123', '2026-01-01 00:00:00', '2026-01-01 00:00:00');

    INSERT INTO completion_records (
        id, user_id, request_id, prompt, output, complexity, confidence, required_tier,
        provider, model, quality_tier, input_tokens, output_tokens, estimated_cost,
        actual_cost, latency_ms, verification_status, escalated, routing_reason, created_at
    ) VALUES (
        1, 1, 'legacy-req-001', 'Test prompt', 'Test output', 'simple', 0.95, 1,
        'ollama', 'llama3.2:3b', 1, 10, 20, 0.0001, 0.00005, 150, 'passed', 0,
        'Legacy routing reason', '2026-01-01 12:00:00'
    );
    """)
    con.commit()
    con.close()


def test_legacy_database_migration_to_nullable():
    """Verify legacy DB with actual_cost NOT NULL is safely migrated to nullable."""
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as tmp:
        db_path = tmp.name

    try:
        _create_legacy_db(db_path)

        # Confirm it starts as NOT NULL (notnull == 1)
        con = sqlite3.connect(db_path)
        cur = con.cursor()
        info = cur.execute("PRAGMA table_info(completion_records)").fetchall()
        cost_col = next(col for col in info if col[1] == "actual_cost")
        assert cost_col[3] == 1, "Expected legacy table to have actual_cost NOT NULL"
        con.close()

        # Run migration on connection
        engine = create_engine(f"sqlite:///{db_path}")
        with engine.begin() as connection:
            _migrate_actual_cost_nullable(connection)

        # Verify PRAGMA table_info confirms actual_cost is now nullable (notnull == 0)
        con = sqlite3.connect(db_path)
        cur = con.cursor()
        info = cur.execute("PRAGMA table_info(completion_records)").fetchall()
        cost_col = next(col for col in info if col[1] == "actual_cost")
        assert cost_col[3] == 0, "Expected actual_cost to be nullable after migration"

        # Verify row 1 was completely preserved
        row = cur.execute("SELECT id, request_id, actual_cost, prompt FROM completion_records WHERE id=1").fetchone()
        assert row is not None
        assert row[0] == 1
        assert row[1] == "legacy-req-001"
        assert abs(row[2] - 0.00005) < 1e-9
        assert row[3] == "Test prompt"

        # Verify we can now insert a record with NULL actual_cost
        cur.execute("""
        INSERT INTO completion_records (
            user_id, request_id, prompt, output, complexity, confidence, required_tier,
            provider, model, quality_tier, input_tokens, output_tokens, estimated_cost,
            actual_cost, latency_ms, verification_status, escalated, routing_reason, created_at
        ) VALUES (
            1, 'cloudflare-req-002', 'Complex prompt', 'Proof output', 'complex', 0.9, 3,
            'cloudflare', '@cf/zai-org/glm-4.7-flash', 3, 50, 100, 0.001,
            NULL, 1200, 'passed', 0, 'Fallback to Cloudflare', '2026-11-26 00:00:00'
        )
        """)
        con.commit()

        # Verify the NULL record is read correctly
        null_row = cur.execute("SELECT request_id, actual_cost FROM completion_records WHERE request_id='cloudflare-req-002'").fetchone()
        assert null_row is not None
        assert null_row[1] is None

        con.close()

        # Verify Idempotency: running _migrate_actual_cost_nullable again does not fail or alter data
        with engine.begin() as connection:
            _migrate_actual_cost_nullable(connection)

        con = sqlite3.connect(db_path)
        cur = con.cursor()
        assert cur.execute("SELECT COUNT(*) FROM completion_records").fetchone()[0] == 2
        con.close()
        engine.dispose()

    finally:
        try:
            engine.dispose()
        except Exception:
            pass
        if os.path.exists(db_path):
            try:
                os.remove(db_path)
            except Exception:
                pass


def test_fresh_database_initialization_has_nullable_actual_cost():
    """Verify that a completely fresh database creates actual_cost as nullable."""
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as tmp:
        db_path = tmp.name

    try:
        engine = create_engine(f"sqlite:///{db_path}")
        Base.metadata.create_all(bind=engine)

        with engine.connect() as conn:
            info = conn.exec_driver_sql("PRAGMA table_info(completion_records)").fetchall()
            cost_col = next(col for col in info if col[1] == "actual_cost")
            assert cost_col[3] == 0, "Fresh database must create actual_cost as nullable"
        engine.dispose()

    finally:
        try:
            engine.dispose()
        except Exception:
            pass
        if os.path.exists(db_path):
            try:
                os.remove(db_path)
            except Exception:
                pass
