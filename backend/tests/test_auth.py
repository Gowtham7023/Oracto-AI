"""
Test suite for JWT authentication — 16 test cases.

Uses an isolated in-memory SQLite database; the production oracto.db is
never touched.
"""
from __future__ import annotations

from collections.abc import Iterator
from datetime import datetime, timedelta

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.api.auth import router as auth_router
from app.database.database import get_db
from app.models.database_models import Base
# Importing auth_models registers User / RefreshToken with Base
import app.models.auth_models  # noqa: F401


# ── Fixtures ──────────────────────────────────────────────────────────────────

@pytest.fixture(scope="function")
def auth_engine():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    yield engine
    engine.dispose()


@pytest.fixture(scope="function")
def auth_app(auth_engine):
    application = FastAPI()
    application.include_router(auth_router, prefix="/api/v1")

    def override_get_db() -> Iterator[Session]:
        with Session(auth_engine) as session:
            yield session

    application.dependency_overrides[get_db] = override_get_db
    return application


@pytest.fixture(scope="function")
def auth_client(auth_app) -> Iterator[TestClient]:
    with TestClient(auth_app, raise_server_exceptions=True) as c:
        yield c


# ── Helpers ───────────────────────────────────────────────────────────────────

_VALID_EMAIL = "alice@example.com"
_VALID_PASSWORD = "Str0ng!Pass"
_VALID_PAYLOAD = {"email": _VALID_EMAIL, "password": _VALID_PASSWORD, "full_name": "Alice"}


def _register(client: TestClient, email: str = _VALID_EMAIL, password: str = _VALID_PASSWORD):
    return client.post("/api/v1/auth/register", json={"email": email, "password": password})


def _login(client: TestClient, email: str = _VALID_EMAIL, password: str = _VALID_PASSWORD):
    return client.post("/api/v1/auth/login", json={"email": email, "password": password})


def _register_and_login(client: TestClient):
    _register(client)
    return _login(client)


# ── 1. Successful registration ────────────────────────────────────────────────

def test_register_success(auth_client: TestClient):
    r = auth_client.post("/api/v1/auth/register", json=_VALID_PAYLOAD)
    assert r.status_code == 201
    data = r.json()
    assert data["email"] == _VALID_EMAIL
    assert data["full_name"] == "Alice"
    assert data["is_active"] is True
    assert "hashed_password" not in data
    assert "password" not in data
    assert "id" in data


# ── 2. Duplicate email → 409 ──────────────────────────────────────────────────

def test_register_duplicate_email(auth_client: TestClient):
    _register(auth_client)
    r = _register(auth_client)
    assert r.status_code == 409


# ── 3. Invalid email format → 422 ─────────────────────────────────────────────

def test_register_invalid_email(auth_client: TestClient):
    r = auth_client.post("/api/v1/auth/register", json={"email": "not-an-email", "password": _VALID_PASSWORD})
    assert r.status_code == 422


# ── 4. Weak password → 422 ───────────────────────────────────────────────────

def test_register_weak_password_too_short(auth_client: TestClient):
    r = auth_client.post("/api/v1/auth/register", json={"email": "b@b.com", "password": "short"})
    assert r.status_code == 422


def test_register_weak_password_no_special(auth_client: TestClient):
    r = auth_client.post("/api/v1/auth/register", json={"email": "b@b.com", "password": "NoSpecial123"})
    assert r.status_code in (422, 422)


# ── 5. Successful login ───────────────────────────────────────────────────────

def test_login_success(auth_client: TestClient):
    _register(auth_client)
    r = _login(auth_client)
    assert r.status_code == 200
    data = r.json()
    assert "access_token" in data
    assert data["token_type"] == "bearer"
    # Refresh cookie must be set
    assert "refresh_token" in auth_client.cookies


# ── 6. Wrong password → 401 ───────────────────────────────────────────────────

def test_login_wrong_password(auth_client: TestClient):
    _register(auth_client)
    r = auth_client.post("/api/v1/auth/login", json={"email": _VALID_EMAIL, "password": "WrongP@ss1"})
    assert r.status_code == 401
    assert r.json()["detail"] == "Invalid credentials."


# ── 7. Unknown email → 401 (same message as wrong password) ──────────────────

def test_login_unknown_email(auth_client: TestClient):
    r = auth_client.post("/api/v1/auth/login", json={"email": "ghost@nowhere.com", "password": _VALID_PASSWORD})
    assert r.status_code == 401
    assert r.json()["detail"] == "Invalid credentials."


# ── 8. GET /auth/me returns profile ──────────────────────────────────────────

def test_get_me_success(auth_client: TestClient):
    _register(auth_client)
    r = _login(auth_client)
    token = r.json()["access_token"]
    r2 = auth_client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert r2.status_code == 200
    assert r2.json()["email"] == _VALID_EMAIL


# ── 9. Expired access token → 401 ────────────────────────────────────────────

def test_expired_access_token(auth_client: TestClient):
    import uuid
    from jose import jwt
    from app.core.auth_config import JWT_SECRET_KEY, JWT_ALGORITHM

    payload = {
        "sub": "1",
        "jti": str(uuid.uuid4()),
        "iat": datetime.utcnow() - timedelta(hours=2),
        "exp": datetime.utcnow() - timedelta(hours=1),
        "type": "access",
    }
    expired_token = jwt.encode(payload, JWT_SECRET_KEY, algorithm=JWT_ALGORITHM)

    r = auth_client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {expired_token}"})
    assert r.status_code == 401


# ── 10. Invalid token signature → 401 ────────────────────────────────────────

def test_invalid_token_signature(auth_client: TestClient):
    r2 = auth_client.get("/api/v1/auth/me", headers={"Authorization": "Bearer invalid.jwt.here"})
    assert r2.status_code == 401


# ── 11. Refresh token rotation ────────────────────────────────────────────────

def test_refresh_token_rotation(auth_client: TestClient):
    _register(auth_client)
    _login(auth_client)
    old_cookie = auth_client.cookies.get("refresh_token")
    assert old_cookie is not None

    r = auth_client.post("/api/v1/auth/refresh")
    assert r.status_code == 200
    assert "access_token" in r.json()
    new_cookie = auth_client.cookies.get("refresh_token")
    # New cookie must differ from old
    assert new_cookie != old_cookie


# ── 12. Revoked refresh token → 401 ──────────────────────────────────────────

def test_revoked_refresh_token_rejected(auth_client: TestClient):
    _register(auth_client)
    _login(auth_client)

    # Rotate once (this revokes the original token)
    auth_client.post("/api/v1/auth/refresh")

    # Logout revokes the NEW token
    auth_client.post("/api/v1/auth/logout")

    # Attempt refresh with cleared cookie — expect 401
    r = auth_client.post("/api/v1/auth/refresh")
    assert r.status_code == 401


# ── 13. Refresh token reuse detection ────────────────────────────────────────

def test_refresh_token_reuse_detection(auth_client: TestClient):
    _register(auth_client)
    _login(auth_client)
    original_token = auth_client.cookies.get("refresh_token")

    # Normal rotation
    auth_client.post("/api/v1/auth/refresh")

    # Replay the old (now revoked) token — should revoke entire family
    auth_client.cookies.clear()
    auth_client.cookies.set("refresh_token", original_token, path="/api/v1/auth")
    r = auth_client.post("/api/v1/auth/refresh")
    assert r.status_code == 401


# ── 14. Logout clears cookie, subsequent refresh fails ───────────────────────

def test_logout_clears_session(auth_client: TestClient):
    _register(auth_client)
    _login(auth_client)

    r_logout = auth_client.post("/api/v1/auth/logout")
    assert r_logout.status_code == 204

    # Cookie should be gone
    r_refresh = auth_client.post("/api/v1/auth/refresh")
    assert r_refresh.status_code == 401


# ── 15. GET /auth/me without Authorization → 401 ─────────────────────────────

def test_get_me_no_token(auth_client: TestClient):
    r = auth_client.get("/api/v1/auth/me")
    assert r.status_code == 401


# ── 16. GET /auth/me with valid token returns correct user ────────────────────

def test_get_me_correct_user(auth_client: TestClient):
    # Register two users; ensure /me returns the right one
    _register(auth_client, email="user1@example.com", password=_VALID_PASSWORD)
    _register(auth_client, email="user2@example.com", password=_VALID_PASSWORD)

    r = auth_client.post("/api/v1/auth/login", json={"email": "user2@example.com", "password": _VALID_PASSWORD})
    token = r.json()["access_token"]

    r2 = auth_client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert r2.status_code == 200
    assert r2.json()["email"] == "user2@example.com"
