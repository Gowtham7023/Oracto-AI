"""Symmetric authenticated encryption helpers for BYOK API key storage."""
from __future__ import annotations

import base64
import hashlib
import os

from cryptography.fernet import Fernet, InvalidToken

from app.core.config import settings


def _resolve_fernet_key() -> bytes:
    """Resolve the encryption key from the environment (never hardcoded).

    Accepts either a standard 44-char URL-safe base64 Fernet key or any
    high-entropy secret string (>= 32 chars), deriving a 32-byte Fernet key
    via SHA-256 when needed.
    """
    raw = (os.getenv("ORACTO_ENCRYPTION_KEY") or settings.oracto_encryption_key or "").strip()
    if not raw:
        raise RuntimeError(
            "ORACTO_ENCRYPTION_KEY environment variable is required to encrypt or decrypt API keys."
        )

    # Try as a direct Fernet key first
    try:
        Fernet(raw.encode("utf-8"))
        return raw.encode("utf-8")
    except Exception:
        if len(raw) < 32:
            raise RuntimeError(
                "ORACTO_ENCRYPTION_KEY must be a valid Fernet key or at least 32 characters long."
            )
        digest = hashlib.sha256(raw.encode("utf-8")).digest()
        return base64.urlsafe_b64encode(digest)


def get_fernet() -> Fernet:
    """Return a configured Fernet instance using ORACTO_ENCRYPTION_KEY."""
    return Fernet(_resolve_fernet_key())


def encrypt_secret(plaintext: str) -> str:
    """Encrypt a plaintext secret using Fernet authenticated encryption."""
    if not plaintext:
        raise ValueError("Cannot encrypt an empty secret.")
    token = get_fernet().encrypt(plaintext.encode("utf-8"))
    return token.decode("utf-8")


def decrypt_secret(ciphertext: str) -> str:
    """Decrypt a Fernet-encrypted secret."""
    if not ciphertext:
        raise ValueError("Cannot decrypt an empty ciphertext.")
    try:
        plaintext = get_fernet().decrypt(ciphertext.encode("utf-8"))
        return plaintext.decode("utf-8")
    except InvalidToken as exc:
        raise RuntimeError("Failed to decrypt stored API key (invalid token or wrong encryption key).") from exc


def mask_secret(secret: str) -> str:
    """Return a safe masked hint of a secret (never exposing the full value)."""
    cleaned = (secret or "").strip()
    if not cleaned:
        return ""
    if len(cleaned) <= 8:
        return "****"
    return f"{cleaned[:4]}...{cleaned[-4:]}"
