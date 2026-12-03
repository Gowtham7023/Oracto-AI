"""Comprehensive security, isolation, and integration tests for BYOK API Keys."""
from __future__ import annotations

from collections.abc import Iterator
from unittest.mock import MagicMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.api.api_keys import router as api_keys_router
from app.api.auth import router as auth_router
from app.api.routes import router as api_router
from app.core.crypto import decrypt_secret, encrypt_secret, mask_secret
from app.database.database import get_db
from app.models.api_key_models import UserApiKey
from app.models.database_models import Base
import app.models.auth_models  # noqa: F401


@pytest.fixture
def byok_engine():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    yield engine
    engine.dispose()


@pytest.fixture
def byok_app(byok_engine):
    app = FastAPI()
    app.include_router(auth_router, prefix="/api/v1")
    app.include_router(api_keys_router, prefix="/api/v1")
    app.include_router(api_router, prefix="/api/v1")

    def override_get_db() -> Iterator[Session]:
        with Session(byok_engine) as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    return app


@pytest.fixture
def byok_client(byok_app) -> Iterator[TestClient]:
    with TestClient(byok_app) as c:
        yield c


def _register_and_login(client: TestClient, email: str, password: str = "StrongPass123!") -> str:
    reg = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": password, "full_name": email.split("@")[0]},
    )
    assert reg.status_code == 201
    login = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": password},
    )
    assert login.status_code == 200
    return login.json()["access_token"]


# ── Encryption Tests ─────────────────────────────────────────────────────────

def test_encryption_roundtrip_and_masking(monkeypatch):
    monkeypatch.setenv("ORACTO_ENCRYPTION_KEY", "test-byok-encryption-secret-key-32-chars")
    secret = "sk-test-1234567890abcdef"
    cipher = encrypt_secret(secret)
    assert cipher != secret
    assert secret not in cipher
    assert decrypt_secret(cipher) == secret
    assert mask_secret(secret) == "sk-t...cdef"
    assert mask_secret("short") == "****"


def test_encryption_requires_env_key(monkeypatch):
    monkeypatch.setenv("ORACTO_ENCRYPTION_KEY", "")
    monkeypatch.setattr("app.core.crypto.settings.oracto_encryption_key", "")
    with pytest.raises(RuntimeError, match="ORACTO_ENCRYPTION_KEY"):
        encrypt_secret("sk-test-1234567890")


# ── Auth & CRUD & Masked Response Tests ──────────────────────────────────────

def test_api_keys_require_authentication(byok_client):
    res = byok_client.get("/api/v1/api-keys")
    assert res.status_code == 401


def test_save_update_delete_and_masked_responses(byok_client, byok_engine, monkeypatch):
    monkeypatch.setenv("ORACTO_ENCRYPTION_KEY", "test-byok-encryption-secret-key-32-chars")
    monkeypatch.setattr("app.services.api_key_service.settings.allow_env_provider_fallback", False)

    token = _register_and_login(byok_client, "usera@example.com")
    headers = {"Authorization": f"Bearer {token}"}

    # Initial list shows 6 unconfigured providers
    res = byok_client.get("/api/v1/api-keys", headers=headers)
    assert res.status_code == 200
    items = res.json()
    assert len(items) == 6
    assert all(it["is_configured"] is False and it["source"] == "none" for it in items)

    # Save Groq key
    raw_groq = "gsk_userA_super_secret_token_9988"
    save_res = byok_client.put(
        "/api/v1/api-keys/groq",
        json={"api_key": raw_groq},
        headers=headers,
    )
    assert save_res.status_code == 200
    data = save_res.json()
    assert data["provider"] == "groq"
    assert data["is_configured"] is True
    assert data["source"] == "user"
    assert data["masked_key"] == "gsk_...9988"
    assert raw_groq not in save_res.text

    # Verify DB stores ciphertext, not plaintext
    with Session(byok_engine) as s:
        row = s.query(UserApiKey).filter(UserApiKey.provider == "groq").first()
        assert row is not None
        assert row.encrypted_api_key != raw_groq
        assert raw_groq not in row.encrypted_api_key
        assert decrypt_secret(row.encrypted_api_key) == raw_groq

    # Cloudflare requires account_id
    cf_bad = byok_client.put(
        "/api/v1/api-keys/cloudflare",
        json={"api_key": "cf_token_secret_1234"},
        headers=headers,
    )
    assert cf_bad.status_code == 400

    cf_ok = byok_client.put(
        "/api/v1/api-keys/cloudflare",
        json={"api_key": "cf_token_secret_1234", "account_id": "acc_1234567890abcd"},
        headers=headers,
    )
    assert cf_ok.status_code == 200
    assert cf_ok.json()["masked_account_id"] == "acc_...abcd"
    assert "cf_token_secret_1234" not in cf_ok.text

    # Delete Groq key
    del_res = byok_client.delete("/api/v1/api-keys/groq", headers=headers)
    assert del_res.status_code == 204
    del_again = byok_client.delete("/api/v1/api-keys/groq", headers=headers)
    assert del_again.status_code == 404


# ── Multi-User Isolation Tests ───────────────────────────────────────────────

def test_user_isolation_between_user_a_and_user_b(byok_client, monkeypatch):
    monkeypatch.setenv("ORACTO_ENCRYPTION_KEY", "test-byok-encryption-secret-key-32-chars")
    monkeypatch.setattr("app.services.api_key_service.settings.allow_env_provider_fallback", False)
    monkeypatch.setattr("app.services.provider_service.settings.allow_env_provider_fallback", False)

    token_a = _register_and_login(byok_client, "alice@example.com")
    token_b = _register_and_login(byok_client, "bob@example.com")

    # Alice saves her Groq key
    byok_client.put(
        "/api/v1/api-keys/groq",
        json={"api_key": "gsk_alice_secret_key_1111"},
        headers={"Authorization": f"Bearer {token_a}"},
    )

    # Bob must NOT see Alice's key
    bob_keys = byok_client.get(
        "/api/v1/api-keys",
        headers={"Authorization": f"Bearer {token_b}"},
    ).json()
    bob_groq = next(k for k in bob_keys if k["provider"] == "groq")
    assert bob_groq["is_configured"] is False
    assert bob_groq["masked_key"] is None

    # Bob's completion must fail with 503 (never silently using Alice's key)
    bob_comp = byok_client.post(
        "/api/v1/completions",
        json={"prompt": "What is 2 + 2?"},
        headers={"Authorization": f"Bearer {token_b}"},
    )
    assert bob_comp.status_code == 503
    assert "Configure your API keys to use this provider" in bob_comp.text


# ── Connection Testing & Secret Redaction ────────────────────────────────────

def test_connection_validation_and_no_secret_leak(byok_client, monkeypatch):
    monkeypatch.setenv("ORACTO_ENCRYPTION_KEY", "test-byok-encryption-secret-key-32-chars")
    monkeypatch.setattr("app.services.api_key_service.settings.allow_env_provider_fallback", False)

    token = _register_and_login(byok_client, "tester@example.com")
    headers = {"Authorization": f"Bearer {token}"}
    secret = "sk-openai-very-secret-9999"

    byok_client.put("/api/v1/api-keys/openai", json={"api_key": secret}, headers=headers)

    mock_ok = MagicMock(status_code=200)
    with patch("app.services.provider_service.requests.get", return_value=mock_ok):
        res = byok_client.post("/api/v1/api-keys/openai/test", json={}, headers=headers)
        assert res.status_code == 200
        assert res.json()["success"] is True
        assert res.json()["connection_status"] == "connected"
        assert secret not in res.text

    mock_bad = MagicMock(status_code=401)
    with patch("app.services.provider_service.requests.get", return_value=mock_bad):
        res = byok_client.post("/api/v1/api-keys/openai/test", json={}, headers=headers)
        assert res.status_code == 200
        assert res.json()["success"] is False
        assert res.json()["connection_status"] == "failed"
        assert secret not in res.text


# ── Routing & Fallback with BYOK Credentials ─────────────────────────────────

def test_completion_uses_user_key_and_fallback_without_leaking_secret(byok_client, monkeypatch):
    monkeypatch.setenv("ORACTO_ENCRYPTION_KEY", "test-byok-encryption-secret-key-32-chars")
    monkeypatch.setattr("app.services.api_key_service.settings.allow_env_provider_fallback", False)
    monkeypatch.setattr("app.services.provider_service.settings.allow_env_provider_fallback", False)

    token = _register_and_login(byok_client, "router_user@example.com")
    headers = {"Authorization": f"Bearer {token}"}

    ollama_secret = "ollama-user-secret-1111"
    groq_secret = "groq-user-secret-2222"

    byok_client.put("/api/v1/api-keys/ollama", json={"api_key": ollama_secret}, headers=headers)
    byok_client.put("/api/v1/api-keys/groq", json={"api_key": groq_secret}, headers=headers)

    seen_credentials = []

    def fake_generate(*, provider, model, prompt, temperature=0.0, max_tokens=256, on_request_start=None, credentials=None, **kwargs):
        seen_credentials.append((provider, credentials.api_key if credentials else None))
        if provider == "ollama":
            raise ValueError(f"Ollama failed with key {ollama_secret}")
        return {
            "output": "4",
            "input_tokens": 5,
            "output_tokens": 2,
            "total_tokens": 7,
            "provider_latency_ms": 120,
            "_response_received_at": 1000.0,
            "provider": provider,
            "model": model,
        }

    with patch("app.services.provider_service.provider_service.generate", side_effect=fake_generate):
        res = byok_client.post(
            "/api/v1/completions",
            json={"prompt": "What is 2 + 2?"},
            headers=headers,
        )

    assert res.status_code == 200
    body = res.json()
    assert body["provider"] == "groq"
    assert body["routing"]["fallback_used"] is True
    assert body["routing"]["final_provider"] == "groq"
    assert ollama_secret not in res.text
    assert groq_secret not in res.text
    assert ("ollama", ollama_secret) in seen_credentials
    assert ("groq", groq_secret) in seen_credentials
