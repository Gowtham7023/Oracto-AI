"""Comprehensive tests for Offline Knowledge Base, Hybrid Retrieval, and API Failure Recovery."""
from __future__ import annotations

from collections.abc import Iterator
from unittest.mock import patch

import pytest
import requests
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.api.auth import router as auth_router
from app.api.routes import router as api_router
from app.data.offline_variations import OFFLINE_PROMPT_VARIATIONS
from app.database.database import get_db
from app.models.database_models import Base
from app.models.knowledge_models import OfflineKnowledgeRecord, OfflineKnowledgeVariation
from app.services.offline_knowledge_service import offline_knowledge_service
from app.services.resilience_service import (
    ErrorCategory,
    circuit_breaker,
    classify_provider_error,
)
import app.models.auth_models  # noqa: F401
import app.models.api_key_models  # noqa: F401
import app.models.conversation_models  # noqa: F401
import app.models.knowledge_models  # noqa: F401


@pytest.fixture
def off_engine():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    with Session(engine) as s:
        offline_knowledge_service.ensure_seeded(s)
    yield engine
    engine.dispose()


@pytest.fixture
def off_client(off_engine) -> Iterator[TestClient]:
    app = FastAPI()
    app.include_router(auth_router, prefix="/api/v1")
    app.include_router(api_router, prefix="/api/v1")

    def override_get_db() -> Iterator[Session]:
        with Session(off_engine) as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    circuit_breaker.reset()
    with TestClient(app) as c:
        yield c
    circuit_breaker.reset()


def _auth_headers(client: TestClient, email: str = "offline@example.com") -> dict[str, str]:
    client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "StrongPass123!", "full_name": "Offline Tester"},
    )
    res = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "StrongPass123!"},
    )
    assert res.status_code == 200
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


# ── Phase 2: Knowledge Ingestion & Persistence ──────────────────────────────

def test_knowledge_base_seeded_with_exact_30_records_and_330_variations(off_engine):
    with Session(off_engine) as s:
        recs = s.query(OfflineKnowledgeRecord).all()
        vars_ = s.query(OfflineKnowledgeVariation).all()
        assert len(recs) == 30
        assert sum(1 for r in recs if r.complexity == "simple") == 10
        assert sum(1 for r in recs if r.complexity == "moderate") == 10
        assert sum(1 for r in recs if r.complexity == "complex") == 10
        assert len(vars_) >= 300

        # Idempotent re-seed on restart
        res = offline_knowledge_service.ensure_seeded(s)
        assert res["records_inserted"] == 0
        assert res["variations_inserted"] == 0


# ── Phase 3: Retrieval & False-Match Rejection ──────────────────────────────

def test_all_30_original_prompts_and_variations_match_accurately(off_engine):
    records = offline_knowledge_service.load_canonical_json()
    with Session(off_engine) as s:
        for rec in records:
            m = offline_knowledge_service.search(rec["prompt"], db=s)
            assert m is not None, f"Original prompt missed: {rec['id']}"
            assert m.record_id == rec["id"]
            assert m.reference_answer == rec["reference_answer"]
            assert m.confidence == 1.0

            for var in OFFLINE_PROMPT_VARIATIONS[rec["id"]]:
                mv = offline_knowledge_service.search(var, db=s)
                assert mv is not None, f"Variation missed for {rec['id']}: {var}"
                assert mv.record_id == rec["id"], (
                    f"Variation mapped to wrong record {mv.record_id} != {rec['id']}: {var}"
                )


@pytest.mark.parametrize(
    "query",
    [
        "What does HTTP 403 mean?",
        "What does HTTP 500 mean?",
        "Convert 15 kilometers into meters.",
        "Convert 5 miles into meters.",
        "Write a Python function to check whether an integer is odd.",
        "Write a Java function to check whether an integer is even.",
        "What is a foreign key in a database?",
        "What is underfitting?",
        "What is the weather in Tokyo right now?",
        "Write a haiku about purple elephants.",
    ],
)
def test_false_match_rejection_for_similar_or_unrelated_queries(off_engine, query):
    with Session(off_engine) as s:
        match = offline_knowledge_service.search(query, db=s)
        assert match is None, f"False match returned {match} for query: {query}"


# ── Phase 5: Failure Classification, Failover & Recovery ─────────────────────

def test_invalid_credentials_classified_non_retryable():
    assert classify_provider_error(ValueError("401 Unauthorized: invalid api key")) == ErrorCategory.NON_RETRYABLE_AUTH
    assert classify_provider_error(ValueError("429 Rate limit exceeded")) == ErrorCategory.RATE_LIMIT_OR_QUOTA
    assert classify_provider_error(requests.Timeout("timed out")) == ErrorCategory.TRANSIENT_NETWORK


def test_all_30_prompts_succeed_when_all_providers_unavailable(off_client, monkeypatch):
    monkeypatch.setattr("app.services.api_key_service.settings.allow_env_provider_fallback", False)
    monkeypatch.setattr("app.services.provider_service.settings.allow_env_provider_fallback", False)
    headers = _auth_headers(off_client, "no_keys@example.com")

    records = offline_knowledge_service.load_canonical_json()
    with patch("app.api.routes.check_local_ollama_available", return_value=(False, None)):
        for rec in records:
            res = off_client.post(
                "/api/v1/completions",
                json={"prompt": rec["prompt"], "operating_mode": "auto"},
                headers=headers,
            )
            assert res.status_code == 200, f"Failed for {rec['id']}: {res.text}"
            body = res.json()
            assert body["output"] == rec["reference_answer"]
            assert body["response_source"] == "local_knowledge_base"
            assert body["response_type"] == "stored_reference_answer"
            assert body["actual_cost"] == 0.0
            assert body["api_required"] is False
            assert body["knowledge_record_id"] == rec["id"]


def test_provider_outages_and_recovery_back_to_live_provider(off_client):
    headers = _auth_headers(off_client, "outage@example.com")

    # 1. Simulate complete outage / connection error across all providers
    with patch(
        "app.services.provider_service.provider_service.generate",
        side_effect=requests.ConnectionError("Network unreachable"),
    ), patch("app.api.routes.check_local_ollama_available", return_value=(False, None)):
        r_outage = off_client.post(
            "/api/v1/completions",
            json={"prompt": "What is an API?", "operating_mode": "auto"},
            headers=headers,
        )
        assert r_outage.status_code == 200
        assert r_outage.json()["response_source"] == "local_knowledge_base"

    # 2. Reset circuit breaker / simulate provider recovery -> live provider succeeds
    circuit_breaker.reset()
    live_mock = {
        "output": "Live API response",
        "input_tokens": 5,
        "output_tokens": 5,
        "total_tokens": 10,
        "provider_latency_ms": 80,
        "_response_received_at": 1000.0,
    }
    with patch("app.services.provider_service.provider_service.generate", return_value=live_mock):
        r_live = off_client.post(
            "/api/v1/completions",
            json={"prompt": "What is an API?", "operating_mode": "auto"},
            headers=headers,
        )
        assert r_live.status_code == 200
        assert r_live.json()["response_source"] == "live_provider"
        assert r_live.json()["output"] == "Live API response"


# ── Phase 6: OFFLINE and DEMO Operating Modes ────────────────────────────────

def test_offline_mode_uses_kb_then_local_ollama_with_no_external_calls(off_client):
    headers = _auth_headers(off_client, "offlinemode@example.com")

    with patch(
        "app.services.provider_service.provider_service.generate",
        side_effect=AssertionError("External provider must NOT be called in OFFLINE mode"),
    ):
        # 1. Supported prompt -> Local KB
        r_kb = off_client.post(
            "/api/v1/completions",
            json={"prompt": "What does HTTP 404 mean?", "operating_mode": "offline"},
            headers=headers,
        )
        assert r_kb.status_code == 200
        assert r_kb.json()["response_source"] == "local_knowledge_base"
        assert r_kb.json()["api_required"] is False

        # 2. Unmatched prompt + Local Ollama available -> Local Ollama
        with patch("app.api.routes.check_local_ollama_available", return_value=(True, "llama3.2:3b")), patch(
            "app.api.routes.generate_with_local_ollama",
            return_value={
                "output": "Local Ollama answer",
                "input_tokens": 4,
                "output_tokens": 6,
                "total_tokens": 10,
                "provider_latency_ms": 200,
                "provider": "ollama",
                "model": "llama3.2:3b",
            },
        ):
            r_oll = off_client.post(
                "/api/v1/completions",
                json={"prompt": "Tell me a short space fact.", "operating_mode": "offline"},
                headers=headers,
            )
            assert r_oll.status_code == 200
            assert r_oll.json()["response_source"] == "local_ollama"
            assert r_oll.json()["model"] == "llama3.2:3b"
            assert r_oll.json()["actual_cost"] == 0.0

        # 3. Unmatched prompt + Local Ollama unavailable -> 503
        with patch("app.api.routes.check_local_ollama_available", return_value=(False, None)):
            r_unavail = off_client.post(
                "/api/v1/completions",
                json={"prompt": "Tell me a short space fact.", "operating_mode": "offline"},
                headers=headers,
            )
            assert r_unavail.status_code == 503


def test_demo_mode_serves_stored_reference_answers_transparently(off_client):
    headers = _auth_headers(off_client, "demomode@example.com")

    with patch(
        "app.services.provider_service.provider_service.generate",
        side_effect=AssertionError("External provider must NOT be called in DEMO mode"),
    ):
        r_demo = off_client.post(
            "/api/v1/completions",
            json={"prompt": "Convert 5 km to meters.", "operating_mode": "demo"},
            headers=headers,
        )
        assert r_demo.status_code == 200
        body = r_demo.json()
        assert body["response_source"] == "demo_knowledge_base"
        assert body["response_type"] == "stored_reference_answer"
        assert body["actual_cost"] == 0.0
        assert body["api_required"] is False
        assert "5,000 meters" in body["output"]

        r_miss = off_client.post(
            "/api/v1/completions",
            json={"prompt": "Convert 15 kilometers into meters.", "operating_mode": "demo"},
            headers=headers,
        )
        assert r_miss.status_code == 503
