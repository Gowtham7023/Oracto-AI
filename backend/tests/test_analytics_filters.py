from datetime import datetime, timedelta
import pytest
from sqlalchemy.orm import Session

from app.models.database_models import CompletionRecord


@pytest.fixture
def client_with_records(client, test_engine):
    """Seed test completion records across dates and providers."""
    now = datetime.utcnow()
    past_10d = now - timedelta(days=10)
    past_2d = now - timedelta(days=2)

    records = [
        CompletionRecord(
            user_id=1,
            request_id="test-ollama-old",
            prompt="Simple prompt 1",
            output="Simple output 1",
            complexity="simple",
            confidence=0.98,
            required_tier=1,
            provider="ollama",
            model="llama3.2:3b",
            quality_tier=1,
            input_tokens=10,
            output_tokens=10,
            estimated_cost=0.0,
            actual_cost=0.0,
            latency_ms=200,
            quality_score=0.9,
            verification_status="passed",
            verification_method="heuristic",
            escalated=False,
            routing_reason="Tier 1",
            created_at=past_10d,
        ),
        CompletionRecord(
            user_id=1,
            request_id="test-gemini-recent",
            prompt="Moderate prompt 1",
            output="Moderate output 1",
            complexity="moderate",
            confidence=0.95,
            required_tier=2,
            provider="gemini",
            model="gemini-3.8-flash",
            quality_tier=2,
            input_tokens=50,
            output_tokens=20,
            estimated_cost=0.0005,
            actual_cost=0.0001,
            latency_ms=500,
            quality_score=0.85,
            verification_status="passed",
            verification_method="heuristic",
            escalated=False,
            routing_reason="Tier 2",
            created_at=past_2d,
        ),
        CompletionRecord(
            user_id=1,
            request_id="test-claude-now",
            prompt="Complex prompt 1",
            output="Complex output 1",
            complexity="complex",
            confidence=0.99,
            required_tier=3,
            provider="claude",
            model="claude-sonnet-4-6",
            quality_tier=3,
            input_tokens=100,
            output_tokens=80,
            estimated_cost=0.0015,
            actual_cost=0.0015,
            latency_ms=1200,
            quality_score=0.6,
            verification_status="failed",
            verification_method="heuristic",
            escalated=True,
            routing_reason="Tier 3",
            created_at=now,
        ),
    ]
    with Session(test_engine) as session:
        for r in records:
            session.add(r)
        session.commit()

    return client


def test_unfiltered_analytics_still_works(client_with_records):
    res = client_with_records.get("/api/v1/stats")
    assert res.status_code == 200
    data = res.json()
    assert data["total_requests"] == 3
    assert data["ollama_requests"] == 1
    assert data["gemini_requests"] == 1
    assert data["claude_requests"] == 1


def test_provider_filtering(client_with_records):
    res_ollama = client_with_records.get("/api/v1/stats?provider=ollama")
    assert res_ollama.status_code == 200
    d_ollama = res_ollama.json()
    assert d_ollama["total_requests"] == 1
    assert d_ollama["ollama_requests"] == 1
    assert d_ollama["gemini_requests"] == 0
    assert d_ollama["claude_requests"] == 0

    res_gemini = client_with_records.get("/api/v1/analytics/cost?provider=gemini")
    assert res_gemini.status_code == 200
    cost_data = res_gemini.json()
    assert len(cost_data) == 1
    assert all(item["provider"] == "gemini" for item in cost_data)


def test_date_range_filtering(client_with_records):
    now = datetime.utcnow()
    start_str = (now - timedelta(days=5)).strftime("%Y-%m-%d")
    end_str = (now + timedelta(days=1)).strftime("%Y-%m-%d")

    res = client_with_records.get(f"/api/v1/stats?start_date={start_str}&end_date={end_str}")
    assert res.status_code == 200
    data = res.json()
    # Past 10d (ollama) should be excluded; recent (gemini) and now (claude) included
    assert data["total_requests"] == 2
    assert data["ollama_requests"] == 0
    assert data["gemini_requests"] == 1
    assert data["claude_requests"] == 1


def test_combined_date_and_provider_filtering(client_with_records):
    now = datetime.utcnow()
    start_str = (now - timedelta(days=5)).strftime("%Y-%m-%d")
    end_str = (now + timedelta(days=1)).strftime("%Y-%m-%d")

    res = client_with_records.get(
        f"/api/v1/stats?start_date={start_str}&end_date={end_str}&provider=gemini"
    )
    assert res.status_code == 200
    data = res.json()
    assert data["total_requests"] == 1
    assert data["gemini_requests"] == 1
    assert data["ollama_requests"] == 0


def test_empty_results_when_filter_matches_nothing(client_with_records):
    res = client_with_records.get("/api/v1/stats?start_date=2099-01-01&end_date=2099-12-31")
    assert res.status_code == 200
    data = res.json()
    assert data["total_requests"] == 0
    assert data["total_actual_cost"] == 0.0
    assert data["average_quality_score"] is None


def test_invalid_date_format_returns_422(client_with_records):
    res = client_with_records.get("/api/v1/stats?start_date=invalid-date")
    assert res.status_code == 422
    assert "Invalid start_date format" in res.json()["detail"]


def test_invalid_provider_returns_422(client_with_records):
    res = client_with_records.get("/api/v1/stats?provider=unknown_provider")
    assert res.status_code == 422
    assert "Invalid provider" in res.json()["detail"]


def test_all_provider_option_treated_as_unfiltered(client_with_records):
    res_all = client_with_records.get("/api/v1/stats?provider=all")
    assert res_all.status_code == 200
    res_none = client_with_records.get("/api/v1/stats")
    assert res_all.json()["total_requests"] == res_none.json()["total_requests"]


def test_routing_quality_escalation_and_requests_with_filters(client_with_records):
    # Test /analytics/routing
    r_res = client_with_records.get("/api/v1/analytics/routing?provider=ollama")
    assert r_res.status_code == 200
    assert len(r_res.json()) >= 1
    assert all(item["provider"] == "ollama" for item in r_res.json())

    # Test /analytics/quality
    q_res = client_with_records.get("/api/v1/analytics/quality?provider=claude")
    assert q_res.status_code == 200
    assert len(q_res.json()) >= 1

    # Test /analytics/escalation
    e_res = client_with_records.get("/api/v1/analytics/escalation?provider=claude")
    assert e_res.status_code == 200
    assert e_res.json()["escalated_requests"] == 1

    # Test /requests
    req_res = client_with_records.get("/api/v1/requests?provider=gemini")
    assert req_res.status_code == 200
    assert len(req_res.json()) >= 1
    assert all(r["provider"] == "gemini" for r in req_res.json())
