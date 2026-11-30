"""
Authentication service: password hashing, JWT creation/validation, token utilities.

Security principles:
- Argon2 for password hashing (memory-hard, recommended by OWASP)
- HS256 JWT for access tokens (short-lived)
- Opaque random bytes for refresh tokens (stored hashed)
- No secrets logged or exposed in error messages
"""
from __future__ import annotations

import hashlib
import re
import secrets
import uuid
from datetime import datetime, timedelta
from typing import Any

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError, VerificationError, InvalidHashError
from jose import JWTError, jwt
from fastapi import HTTPException, status

from app.core.auth_config import (
    ACCESS_TOKEN_EXPIRE_MINUTES,
    JWT_ALGORITHM,
    JWT_SECRET_KEY,
    REFRESH_TOKEN_EXPIRE_DAYS,
)


# ── Argon2 hasher (singleton) ────────────────────────────────────────────────

_hasher = PasswordHasher(
    time_cost=2,
    memory_cost=65536,
    parallelism=2,
    hash_len=32,
    salt_len=16,
)

# ── Password policy ──────────────────────────────────────────────────────────

_PASSWORD_MIN_LENGTH = 8
_PASSWORD_PATTERN = re.compile(
    r"^(?=.*[a-z])(?=.*[A-Z])(?=.*\d)(?=.*[^a-zA-Z\d]).{8,}$"
)


def validate_password_strength(password: str) -> None:
    """Raise ValueError if *password* does not meet policy."""
    if len(password) < _PASSWORD_MIN_LENGTH:
        raise ValueError(
            f"Password must be at least {_PASSWORD_MIN_LENGTH} characters long."
        )
    if not _PASSWORD_PATTERN.match(password):
        raise ValueError(
            "Password must contain at least one uppercase letter, "
            "one lowercase letter, one digit, and one special character."
        )


# ── Password hashing ─────────────────────────────────────────────────────────

def hash_password(plain: str) -> str:
    """Return an Argon2 hash of *plain*."""
    return _hasher.hash(plain)


def verify_password(plain: str, hashed: str) -> bool:
    """Return True if *plain* matches *hashed*; never raises."""
    try:
        return _hasher.verify(hashed, plain)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


# ── Token helpers ────────────────────────────────────────────────────────────

def hash_token(raw: str) -> str:
    """SHA-256 hex digest of *raw* — used for refresh-token storage."""
    return hashlib.sha256(raw.encode()).hexdigest()


# ── JWT access tokens ────────────────────────────────────────────────────────

def create_access_token(sub: str, jti: str | None = None) -> str:
    """
    Create a signed JWT access token.

    Claims: sub, exp, iat, jti, type="access"
    """
    if jti is None:
        jti = str(uuid.uuid4())

    now = datetime.utcnow()
    expire = now + timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)

    payload: dict[str, Any] = {
        "sub": sub,
        "jti": jti,
        "iat": now,
        "exp": expire,
        "type": "access",
    }
    return jwt.encode(payload, JWT_SECRET_KEY, algorithm=JWT_ALGORITHM)


def validate_access_token(token: str) -> dict[str, Any]:
    """
    Decode and validate *token*.

    Raises HTTP 401 on any failure (expired, invalid signature, wrong type).
    """
    credentials_exc = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials.",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = jwt.decode(token, JWT_SECRET_KEY, algorithms=[JWT_ALGORITHM])
    except JWTError:
        raise credentials_exc

    if payload.get("type") != "access":
        raise credentials_exc
    if not payload.get("sub"):
        raise credentials_exc

    return payload


# ── Refresh tokens ───────────────────────────────────────────────────────────

def create_refresh_token() -> tuple[str, str]:
    """
    Generate a new opaque refresh token.

    Returns:
        (raw_token, jti)  — raw_token must NOT be stored; store hash_token(raw) instead.
    """
    jti = str(uuid.uuid4())
    raw = secrets.token_urlsafe(64)
    return raw, jti


def refresh_token_expires_at() -> datetime:
    return datetime.utcnow() + timedelta(days=REFRESH_TOKEN_EXPIRE_DAYS)
