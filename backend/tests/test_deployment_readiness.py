"""Tests for PostgreSQL DDL compatibility, Render low-memory mode, and rate limiting."""
from __future__ import annotations

import pytest
from fastapi import HTTPException
from sqlalchemy.dialects import postgresql
from sqlalchemy.schema import CreateTable

from app.core.rate_limit import SlidingWindowRateLimiter
from app.database.database import _resolve_database_url
from app.models.database_models import Base
from app.services.perplexity_service import PerplexityService
import app.models.auth_models  # noqa: F401
import app.models.api_key_models  # noqa: F401
import app.models.conversation_models  # noqa: F401
import app.models.knowledge_models  # noqa: F401


def test_all_tables_compile_for_postgresql_dialect():
    """Verify every ORM table compiles cleanly to valid PostgreSQL DDL."""
    pg_dialect = postgresql.dialect()
    for table in Base.metadata.sorted_tables:
        ddl = str(CreateTable(table).compile(dialect=pg_dialect))
        assert table.name in ddl
        # Ensure no SQLite integer defaults on PostgreSQL BOOLEAN columns
        assert "BOOLEAN DEFAULT 0" not in ddl
        assert "BOOLEAN DEFAULT 1" not in ddl


def test_database_url_normalization(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgres://user:pass@ep-test.neon.tech/neondb?sslmode=require")
    assert _resolve_database_url() == "postgresql+psycopg://user:pass@ep-test.neon.tech/neondb?sslmode=require"

    monkeypatch.setenv("DATABASE_URL", "postgresql://user:pass@ep-test.neon.tech/neondb")
    assert _resolve_database_url() == "postgresql+psycopg://user:pass@ep-test.neon.tech/neondb"


def test_low_memory_perplexity_disable_flag(monkeypatch):
    monkeypatch.setenv("ENABLE_LOCAL_PERPLEXITY", "false")
    svc = PerplexityService()
    assert svc.load_model() is False
    res = svc.compute_perplexity("Hello world, this is a test sentence.")
    assert res.score is None
    assert res.status == "not_available"


def test_sliding_window_rate_limiter():
    limiter = SlidingWindowRateLimiter(max_requests=3, window_seconds=60, name="test")
    limiter.check("ip:1.2.3.4")
    limiter.check("ip:1.2.3.4")
    limiter.check("ip:1.2.3.4")
    with pytest.raises(HTTPException) as exc_info:
        limiter.check("ip:1.2.3.4")
    assert exc_info.value.status_code == 429
