"""
End-to-end integration tests for Step 5: Multi-User Data Isolation.

Verifies:
1. Registration & login for User A and User B.
2. Unauthenticated access protection (401 Unauthorized) on all user-scoped endpoints:
   /completions, /requests, /stats, /benchmark/latest, /benchmark/results, /routing-config.
3. User A creates completions; User B cannot see User A's requests, stats, or costs.
4. User B receives 404 Not Found when directly requesting User A's request ID.
5. User-specific routing configuration isolation: User A updates thresholds, User B retains defaults.
6. Benchmark run isolation: User A's benchmark runs are inaccessible to User B.
7. Legacy data with user_id=None is never visible to User A or User B.
"""
from __future__ import annotations

from collections.abc import Iterator
from datetime import datetime
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.api.auth import router as auth_router
from app.api.benchmark import router as benchmark_router
from app.api.routes import router as routes_router
from app.database.database import get_db
from app.models.auth_models import User
from app.models.database_models import Base, BenchmarkRun, CompletionRecord


@pytest.fixture(scope="function")
def isolated_db():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    yield engine
    engine.dispose()


@pytest.fixture(scope="function")
def multi_user_client(isolated_db, monkeypatch):
    # Mock provider generation for instant offline completion
    monkeypatch.setattr(
        "app.api.routes.complexity_service.analyze",
        lambda prompt: {"complexity": "simple", "confidence": 0.95},
    )
    monkeypatch.setattr(
        "app.api.routes.quality_service.verify",
        lambda **kwargs: {
            "quality_score": 0.88,
            "verification_status": "passed",
            "verification_method": "heuristic",
            "reason": "Test ok",
            "dimensions": {
                "correctness": 0.9,
                "relevance": 0.9,
                "completeness": 0.9,
                "instruction_following": 0.9,
            },
        },
    )
    monkeypatch.setattr(
        "app.api.routes.metrics_service.compute_all",
        lambda **kwargs: {
            "inference_time_ms": 120.0,
            "bleu_score": None,
            "perplexity_score": None,
            "hallucination_rate": None,
            "rouge_score": None,
        },
    )
    monkeypatch.setattr(
        "app.api.routes.provider_service.check_availability",
        lambda provider, model: (True, "Available in test."),
    )
    monkeypatch.setattr(
        "app.services.router_service.provider_service.check_availability",
        lambda provider, model: (True, "Available in test."),
    )
    monkeypatch.setattr(
        "app.api.routes.provider_service.generate",
        lambda **kwargs: {
            "provider": kwargs.get("provider", "ollama"),
            "model": kwargs.get("model", "llama3.2:3b"),
            "output": "Isolated test response",
            "input_tokens": 15,
            "output_tokens": 25,
            "_response_received_at": 100.0,
        },
    )

    app = FastAPI()
    app.include_router(auth_router, prefix="/api/v1")
    app.include_router(routes_router, prefix="/api/v1")
    app.include_router(benchmark_router, prefix="/api/v1")

    def override_get_db() -> Iterator[Session]:
        with Session(isolated_db) as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db

    with TestClient(app) as test_client:
        yield test_client


def register_and_login(client: TestClient, email: str, password: str = "SecurePass123!") -> str:
    reg_resp = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": password, "full_name": f"User {email}"},
    )
    assert reg_resp.status_code == 201, reg_resp.text

    login_resp = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": password},
    )
    assert login_resp.status_code == 200, login_resp.text
    return login_resp.json()["access_token"]


def test_unauthenticated_endpoints_return_401(multi_user_client):
    """Endpoints requiring authentication return 401 when no token is provided."""
    client = multi_user_client
    assert client.get("/api/v1/requests").status_code == 401
    assert client.get("/api/v1/requests/dummy-id").status_code == 401
    assert client.get("/api/v1/stats").status_code == 401
    assert client.get("/api/v1/routing-config").status_code == 401
    assert client.put("/api/v1/routing-config", json={"simple_min_tier": 2}).status_code == 401
    assert client.post("/api/v1/completions", json={"prompt": "hi"}).status_code == 401
    assert client.get("/api/v1/benchmark/latest").status_code == 401
    assert client.get("/api/v1/benchmark/results").status_code == 401


def test_fresh_user_has_empty_workspace(multi_user_client):
    """A newly registered user has 0 requests, 0 cost, empty benchmarks, and default routing."""
    client = multi_user_client
    token = register_and_login(client, "newuser@example.com")
    headers = {"Authorization": f"Bearer {token}"}

    # Requests empty
    req_resp = client.get("/api/v1/requests", headers=headers)
    assert req_resp.status_code == 200
    assert req_resp.json() == []

    # Stats empty
    stats_resp = client.get("/api/v1/stats", headers=headers)
    assert stats_resp.status_code == 200
    stats = stats_resp.json()
    assert stats["total_requests"] == 0
    assert stats["total_actual_cost"] == 0.0
    assert stats["average_quality_score"] is None
    assert stats["average_bleu_score"] is None

    # Benchmark empty
    bench_resp = client.get("/api/v1/benchmark/latest", headers=headers)
    assert bench_resp.status_code == 404

    bench_list = client.get("/api/v1/benchmark/results", headers=headers)
    assert bench_list.status_code == 200
    assert bench_list.json() == []

    # Routing config has defaults
    cfg_resp = client.get("/api/v1/routing-config", headers=headers)
    assert cfg_resp.status_code == 200
    cfg = cfg_resp.json()
    assert cfg["simple_min_tier"] == 1
    assert cfg["moderate_min_tier"] == 2
    assert cfg["complex_min_tier"] == 3
    assert cfg["quality_threshold"] == 0.70


def test_completion_and_history_isolation_between_users(multi_user_client):
    """User A's completion requests are isolated from User B."""
    client = multi_user_client
    token_a = register_and_login(client, "usera@example.com")
    token_b = register_and_login(client, "userb@example.com")

    headers_a = {"Authorization": f"Bearer {token_a}"}
    headers_b = {"Authorization": f"Bearer {token_b}"}

    # User A creates a completion
    comp_resp = client.post(
        "/api/v1/completions",
        json={"prompt": "What is Python for User A?"},
        headers=headers_a,
    )
    assert comp_resp.status_code == 200
    req_id_a = comp_resp.json()["request_id"]

    # User A sees 1 request
    reqs_a = client.get("/api/v1/requests", headers=headers_a).json()
    assert len(reqs_a) == 1
    assert reqs_a[0]["request_id"] == req_id_a

    # User B sees 0 requests
    reqs_b = client.get("/api/v1/requests", headers=headers_b).json()
    assert len(reqs_b) == 0

    # User A can get request details
    detail_a = client.get(f"/api/v1/requests/{req_id_a}", headers=headers_a)
    assert detail_a.status_code == 200

    # User B cannot get User A's request details (must be 404)
    detail_b = client.get(f"/api/v1/requests/{req_id_a}", headers=headers_b)
    assert detail_b.status_code == 404


def test_analytics_and_stats_isolation(multi_user_client):
    """User A's stats and analytics are not leaked to User B."""
    client = multi_user_client
    token_a = register_and_login(client, "stats_a@example.com")
    token_b = register_and_login(client, "stats_b@example.com")

    headers_a = {"Authorization": f"Bearer {token_a}"}
    headers_b = {"Authorization": f"Bearer {token_b}"}

    client.post(
        "/api/v1/completions",
        json={"prompt": "Analytics prompt for A"},
        headers=headers_a,
    )

    stats_a = client.get("/api/v1/stats", headers=headers_a).json()
    assert stats_a["total_requests"] == 1
    assert stats_a["total_actual_cost"] >= 0.0

    stats_b = client.get("/api/v1/stats", headers=headers_b).json()
    assert stats_b["total_requests"] == 0
    assert stats_b["total_actual_cost"] == 0.0

    cost_a = client.get("/api/v1/analytics/cost", headers=headers_a).json()
    assert len(cost_a) >= 1

    cost_b = client.get("/api/v1/analytics/cost", headers=headers_b).json()
    assert len(cost_b) == 0


def test_routing_configuration_isolation(multi_user_client):
    """User A's custom routing thresholds do not alter User B's settings."""
    client = multi_user_client
    token_a = register_and_login(client, "config_a@example.com")
    token_b = register_and_login(client, "config_b@example.com")

    headers_a = {"Authorization": f"Bearer {token_a}"}
    headers_b = {"Authorization": f"Bearer {token_b}"}

    # User A updates config
    update_resp = client.put(
        "/api/v1/routing-config",
        json={
            "simple_min_tier": 2,
            "moderate_min_tier": 3,
            "complex_min_tier": 3,
            "quality_threshold": 0.85,
            "enable_escalation": False,
        },
        headers=headers_a,
    )
    assert update_resp.status_code == 200

    # User A sees updated values
    cfg_a = client.get("/api/v1/routing-config", headers=headers_a).json()
    assert cfg_a["simple_min_tier"] == 2
    assert cfg_a["quality_threshold"] == 0.85
    assert cfg_a["enable_escalation"] is False

    # User B still sees standard default values
    cfg_b = client.get("/api/v1/routing-config", headers=headers_b).json()
    assert cfg_b["simple_min_tier"] == 1
    assert cfg_b["quality_threshold"] == 0.70
    assert cfg_b["enable_escalation"] is True


def test_benchmark_isolation_between_users(multi_user_client, isolated_db):
    """User A's benchmark runs are never visible to User B."""
    client = multi_user_client
    token_a = register_and_login(client, "bench_a@example.com")
    token_b = register_and_login(client, "bench_b@example.com")

    headers_a = {"Authorization": f"Bearer {token_a}"}
    headers_b = {"Authorization": f"Bearer {token_b}"}

    # Simulate a benchmark run directly in db for user A
    with Session(isolated_db) as session:
        user_a = session.query(User).filter(User.email == "bench_a@example.com").first()
        bench_a = BenchmarkRun(
            user_id=user_a.id,
            run_id="bench-run-user-a",
            provider="ollama",
            model="llama3.2:3b",
            started_at=datetime.utcnow(),
            completed_at=datetime.utcnow(),
            total_items=10,
            completed_items=10,
            failed_items=0,
            avg_inference_ms=120.0,
            avg_bleu=0.85,
            avg_rouge_l=0.80,
            avg_hallucination=0.02,
            perplexity_score=30.5,
            per_item_results="[]",
        )
        session.add(bench_a)
        session.commit()

    # User A sees the benchmark
    latest_a = client.get("/api/v1/benchmark/latest", headers=headers_a)
    assert latest_a.status_code == 200
    assert latest_a.json()["run_id"] == "bench-run-user-a"

    runs_a = client.get("/api/v1/benchmark/results", headers=headers_a)
    assert runs_a.status_code == 200
    assert len(runs_a.json()) == 1

    # User B sees 404 and empty results
    latest_b = client.get("/api/v1/benchmark/latest", headers=headers_b)
    assert latest_b.status_code == 404

    runs_b = client.get("/api/v1/benchmark/results", headers=headers_b)
    assert runs_b.status_code == 200
    assert runs_b.json() == []


def test_legacy_null_user_id_records_isolated(multi_user_client, isolated_db):
    """Legacy records with user_id=None are preserved in DB but hidden from users."""
    with Session(isolated_db) as session:
        legacy_rec = CompletionRecord(
            user_id=None,
            request_id="legacy-req-123",
            prompt="Legacy prompt",
            output="Legacy output",
            complexity="simple",
            confidence=0.9,
            required_tier=1,
            provider="ollama",
            model="llama3.2:3b",
            quality_tier=1,
            input_tokens=10,
            output_tokens=10,
            estimated_cost=0.0,
            actual_cost=0.0,
            latency_ms=100,
            quality_score=0.9,
            verification_status="passed",
            verification_method="heuristic",
            escalated=False,
            routing_reason="Tier 1",
            created_at=datetime.utcnow(),
        )
        legacy_bench = BenchmarkRun(
            user_id=None,
            run_id="legacy-run-456",
            provider="ollama",
            model="llama3.2:3b",
            started_at=datetime.utcnow(),
            completed_at=datetime.utcnow(),
            total_items=10,
            completed_items=10,
            failed_items=0,
            avg_inference_ms=150.0,
            avg_bleu=0.8,
            avg_rouge_l=0.75,
            avg_hallucination=0.05,
            perplexity_score=25.0,
        )
        session.add(legacy_rec)
        session.add(legacy_bench)
        session.commit()

    client = multi_user_client
    token = register_and_login(client, "user_after_migration@example.com")
    headers = {"Authorization": f"Bearer {token}"}

    # Cannot see legacy requests
    reqs = client.get("/api/v1/requests", headers=headers).json()
    assert len(reqs) == 0

    # Cannot fetch legacy request by ID
    assert client.get("/api/v1/requests/legacy-req-123", headers=headers).status_code == 404

    # Stats remain 0
    stats = client.get("/api/v1/stats", headers=headers).json()
    assert stats["total_requests"] == 0

    # Cannot see legacy benchmark
    assert client.get("/api/v1/benchmark/latest", headers=headers).status_code == 404
    assert client.get("/api/v1/benchmark/results", headers=headers).json() == []
