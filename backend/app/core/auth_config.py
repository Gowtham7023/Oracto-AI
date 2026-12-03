"""
JWT and password-hashing configuration.

Values are read from environment variables (loaded from .env via pydantic-settings,
consistent with the rest of the Oracto project).  JWT_SECRET_KEY is required; the
server refuses to start if it is absent or too short.
"""
from __future__ import annotations

import sys
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


_BACKEND_DIR = Path(__file__).resolve().parents[2]   # …/backend/
_BACKEND_ENV = _BACKEND_DIR / ".env"
_ROOT_ENV    = _BACKEND_DIR.parent / ".env"


class _AuthSettings(BaseSettings):
    jwt_secret_key: str = ""
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 30
    refresh_token_expire_days: int = 7
    # Set to False for local HTTP development; set to True for production HTTPS
    cookie_secure: bool = False
    cookie_samesite: str = "lax"

    model_config = SettingsConfigDict(
        env_file=(str(_ROOT_ENV), str(_BACKEND_ENV)),
        env_file_encoding="utf-8",
        extra="ignore",
    )


_settings = _AuthSettings()

# Validate the secret at import-time (raises RuntimeError if missing/too short)
if not _settings.jwt_secret_key or len(_settings.jwt_secret_key) < 32:
    print(
        "[auth_config] FATAL: JWT_SECRET_KEY is not set or is shorter than 32 characters. "
        "Add it to backend/.env before starting the server.",
        file=sys.stderr,
    )
    raise RuntimeError(
        "Required environment variable 'JWT_SECRET_KEY' is missing or too short "
        f"(got {len(_settings.jwt_secret_key)} chars; need >= 32)."
    )

# ── Public constants ─────────────────────────────────────────────────────────

JWT_SECRET_KEY: str = _settings.jwt_secret_key
JWT_ALGORITHM: str = _settings.jwt_algorithm
ACCESS_TOKEN_EXPIRE_MINUTES: int = _settings.access_token_expire_minutes
REFRESH_TOKEN_EXPIRE_DAYS: int = _settings.refresh_token_expire_days
COOKIE_SECURE: bool = _settings.cookie_secure
COOKIE_SAMESITE: str = _settings.cookie_samesite
