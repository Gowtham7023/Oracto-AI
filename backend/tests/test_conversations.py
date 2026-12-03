"""Tests for continuous multi-turn Playground conversations and user isolation."""
from __future__ import annotations

from collections.abc import Iterator
from unittest.mock import patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.api.auth import router as auth_router
from app.api.conversations import router as conversations_router
from app.api.routes import router as api_router
from app.database.database import get_db
from app.models.database_models import Base
import app.models.auth_models  # noqa: F401
import app.models.api_key_models  # noqa: F401
import app.models.conversation_models  # noqa: F401


@pytest.fixture
def conv_engine():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    yield engine
    engine.dispose()


@pytest.fixture
def conv_client(conv_engine) -> Iterator[TestClient]:
    app = FastAPI()
    app.include_router(auth_router, prefix="/api/v1")
    app.include_router(conversations_router, prefix="/api/v1")
    app.include_router(api_router, prefix="/api/v1")

    def override_get_db() -> Iterator[Session]:
        with Session(conv_engine) as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as c:
        yield c


def _login(client: TestClient, email: str) -> dict[str, str]:
    client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "StrongPass123!", "full_name": email},
    )
    res = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "StrongPass123!"},
    )
    assert res.status_code == 200
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def test_continuous_chat_context_and_multi_provider_continuity(conv_client):
    headers = _login(conv_client, "chat_user@example.com")
    captured_calls = []

    def fake_generate(*, provider, model, prompt, temperature=0.0, max_tokens=256, on_request_start=None, credentials=None, messages=None):
        captured_calls.append({"provider": provider, "model": model, "messages": messages})
        return {
            "output": f"Reply to: {prompt}",
            "input_tokens": 10,
            "output_tokens": 12,
            "total_tokens": 22,
            "provider_latency_ms": 100,
            "_response_received_at": 1000.0,
            "provider": provider,
            "model": model,
        }

    with patch("app.services.provider_service.provider_service.generate", side_effect=fake_generate):
        # Turn 1 (Simple)
        r1 = conv_client.post(
            "/api/v1/completions",
            json={"prompt": "Explain machine learning."},
            headers=headers,
        )
        assert r1.status_code == 200
        conv_id = r1.json()["conversation_id"]
        assert conv_id is not None
        assert captured_calls[0]["messages"] == [
            {"role": "user", "content": "Explain machine learning."}
        ]

        # Turn 2 (Follow-up)
        r2 = conv_client.post(
            "/api/v1/completions",
            json={"prompt": "Explain its types.", "conversation_id": conv_id},
            headers=headers,
        )
        assert r2.status_code == 200
        assert r2.json()["conversation_id"] == conv_id
        assert captured_calls[1]["messages"] == [
            {"role": "user", "content": "Explain machine learning."},
            {"role": "assistant", "content": "Reply to: Explain machine learning."},
            {"role": "user", "content": "Explain its types."},
        ]

        # Turn 3 (Complex Python follow-up -> routes to higher tier, preserves context)
        r3 = conv_client.post(
            "/api/v1/completions",
            json={
                "prompt": "Write a comprehensive Python example implementing a neural network classifier with backpropagation and cross-entropy loss.",
                "conversation_id": conv_id,
            },
            headers=headers,
        )
        assert r3.status_code == 200
        assert len(captured_calls[2]["messages"]) == 5

    # Reopen conversation and verify persisted chronological order
    detail = conv_client.get(f"/api/v1/conversations/{conv_id}", headers=headers)
    assert detail.status_code == 200
    msgs = detail.json()["messages"]
    assert len(msgs) == 6
    assert [m["role"] for m in msgs] == [
        "user",
        "assistant",
        "user",
        "assistant",
        "user",
        "assistant",
    ]


def test_new_chat_resets_context_and_preserves_history(conv_client):
    headers = _login(conv_client, "newchat@example.com")
    captured = []

    def fake_generate(*, provider, model, prompt, temperature=0.0, max_tokens=256, on_request_start=None, credentials=None, messages=None):
        captured.append(messages)
        return {
            "output": f"Ans: {prompt}",
            "input_tokens": 5,
            "output_tokens": 5,
            "total_tokens": 10,
            "provider_latency_ms": 50,
            "_response_received_at": 1000.0,
            "provider": provider,
            "model": model,
        }

    with patch("app.services.provider_service.provider_service.generate", side_effect=fake_generate):
        c1 = conv_client.post(
            "/api/v1/completions",
            json={"prompt": "First topic"},
            headers=headers,
        ).json()["conversation_id"]

        # New Chat (no conversation_id) starts fresh
        c2 = conv_client.post(
            "/api/v1/completions",
            json={"prompt": "Second topic"},
            headers=headers,
        ).json()["conversation_id"]

    assert c1 != c2
    assert captured[1] == [{"role": "user", "content": "Second topic"}]

    listed = conv_client.get("/api/v1/conversations", headers=headers).json()
    assert len(listed) == 2


def test_failed_provider_does_not_save_failed_assistant_message(conv_client):
    headers = _login(conv_client, "failcheck@example.com")

    def ok_then_fail(*, provider, model, prompt, temperature=0.0, max_tokens=256, on_request_start=None, credentials=None, messages=None):
        if "fail" in prompt:
            raise RuntimeError("Provider error")
        return {
            "output": "Good answer",
            "input_tokens": 5,
            "output_tokens": 5,
            "total_tokens": 10,
            "provider_latency_ms": 50,
            "_response_received_at": 1000.0,
            "provider": provider,
            "model": model,
        }

    with patch("app.services.provider_service.provider_service.generate", side_effect=ok_then_fail):
        r1 = conv_client.post(
            "/api/v1/completions",
            json={"prompt": "Hello"},
            headers=headers,
        )
        conv_id = r1.json()["conversation_id"]

        r_fail = conv_client.post(
            "/api/v1/completions",
            json={"prompt": "Please fail", "conversation_id": conv_id},
            headers=headers,
        )
        assert r_fail.status_code == 503

    msgs = conv_client.get(f"/api/v1/conversations/{conv_id}", headers=headers).json()["messages"]
    assert len(msgs) == 2  # Only the successful turn is saved


def test_conversation_user_isolation(conv_client):
    headers_a = _login(conv_client, "user_one@example.com")
    headers_b = _login(conv_client, "user_two@example.com")

    created = conv_client.post("/api/v1/conversations", json={"title": "Private Chat"}, headers=headers_a)
    assert created.status_code == 201
    conv_id = created.json()["id"]

    # User B cannot list, read, continue, or delete User A's conversation
    assert conv_client.get("/api/v1/conversations", headers=headers_b).json() == []
    assert conv_client.get(f"/api/v1/conversations/{conv_id}", headers=headers_b).status_code == 404
    assert (
        conv_client.post(
            "/api/v1/completions",
            json={"prompt": "Hi", "conversation_id": conv_id},
            headers=headers_b,
        ).status_code
        == 404
    )
    assert conv_client.delete(f"/api/v1/conversations/{conv_id}", headers=headers_b).status_code == 404
