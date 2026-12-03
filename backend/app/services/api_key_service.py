"""Service for managing and resolving per-user encrypted BYOK credentials."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
import logging

from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.crypto import decrypt_secret, encrypt_secret, mask_secret
from app.models.api_key_models import UserApiKey
from app.schemas.api_key_schema import ApiKeyStatusResponse, SupportedProvider

logger = logging.getLogger(__name__)

PROVIDER_METADATA: tuple[dict, ...] = (
    {
        "provider": "ollama",
        "display_name": "Ollama Cloud",
        "tier": 1,
        "model_id": "llama3.2:3b",
    },
    {
        "provider": "groq",
        "display_name": "Groq",
        "tier": 1,
        "model_id": "qwen/qwen3.8-27b",
    },
    {
        "provider": "gemini",
        "display_name": "Google Gemini",
        "tier": 2,
        "model_id": "gemini-3.8-flash",
    },
    {
        "provider": "openai",
        "display_name": "OpenAI",
        "tier": 2,
        "model_id": "gpt-4o-mini",
    },
    {
        "provider": "claude",
        "display_name": "Anthropic Claude",
        "tier": 3,
        "model_id": "claude-sonnet-4-6",
    },
    {
        "provider": "cloudflare",
        "display_name": "Cloudflare Workers AI",
        "tier": 3,
        "model_id": "@cf/zai-org/glm-4.7-flash",
    },
)

SUPPORTED_PROVIDER_SET = {p["provider"] for p in PROVIDER_METADATA}


@dataclass(frozen=True)
class ProviderCredentials:
    """Resolved credentials for a single provider call."""

    api_key: str
    account_id: str | None = None
    base_url: str | None = None
    source: str = "user"  # "user" | "env"


def normalize_byok_provider(provider: str) -> SupportedProvider:
    norm = (provider or "").strip().lower().replace("-", "_")
    aliases = {
        "google": "gemini",
        "google_gemini": "gemini",
        "anthropic": "claude",
        "cf": "cloudflare",
    }
    norm = aliases.get(norm, norm)
    if norm not in SUPPORTED_PROVIDER_SET:
        raise ValueError(f"Unsupported provider: {provider}")
    return norm  # type: ignore[return-value]


def _get_env_credentials(provider: str) -> ProviderCredentials | None:
    """Return environment-configured credentials if fallback is enabled."""
    if not settings.allow_env_provider_fallback:
        return None

    if provider == "ollama" and settings.ollama_api_key.strip():
        return ProviderCredentials(
            api_key=settings.ollama_api_key.strip(),
            base_url=settings.ollama_base_url.strip() or "https://ollama.com",
            source="env",
        )
    if provider == "groq" and settings.groq_api_key.strip():
        return ProviderCredentials(
            api_key=settings.groq_api_key.strip(),
            source="env",
        )
    if provider == "gemini" and settings.gemini_api_key.strip():
        return ProviderCredentials(
            api_key=settings.gemini_api_key.strip(),
            source="env",
        )
    if provider == "openai" and settings.openai_api_key.strip():
        return ProviderCredentials(
            api_key=settings.openai_api_key.strip(),
            source="env",
        )
    if provider == "claude" and settings.anthropic_api_key.strip():
        return ProviderCredentials(
            api_key=settings.anthropic_api_key.strip(),
            source="env",
        )
    if (
        provider == "cloudflare"
        and settings.cloudflare_account_id.strip()
        and settings.cloudflare_api_token.strip()
    ):
        return ProviderCredentials(
            api_key=settings.cloudflare_api_token.strip(),
            account_id=settings.cloudflare_account_id.strip(),
            source="env",
        )
    return None


def resolve_user_credentials(
    db: Session | None,
    user_id: int | None,
    provider: str,
) -> ProviderCredentials | None:
    """Resolve credentials strictly for the given user_id first, then optional env fallback."""
    norm = normalize_byok_provider(provider)

    if db is not None and user_id is not None:
        record = (
            db.query(UserApiKey)
            .filter(
                UserApiKey.user_id == user_id,
                UserApiKey.provider == norm,
            )
            .first()
        )
        if record is not None:
            api_key = decrypt_secret(record.encrypted_api_key)
            account_id = (
                decrypt_secret(record.encrypted_account_id)
                if record.encrypted_account_id
                else None
            )
            return ProviderCredentials(
                api_key=api_key,
                account_id=account_id,
                base_url=record.base_url,
                source="user",
            )

    return _get_env_credentials(norm)


def get_user_credentials_map(
    db: Session | None,
    user_id: int | None,
) -> dict[str, ProviderCredentials]:
    """Resolve all available provider credentials for a specific user."""
    creds_map: dict[str, ProviderCredentials] = {}

    user_records: dict[str, UserApiKey] = {}
    if db is not None and user_id is not None:
        rows = db.query(UserApiKey).filter(UserApiKey.user_id == user_id).all()
        user_records = {row.provider: row for row in rows}

    for meta in PROVIDER_METADATA:
        prov = meta["provider"]
        if prov in user_records:
            rec = user_records[prov]
            api_key = decrypt_secret(rec.encrypted_api_key)
            account_id = (
                decrypt_secret(rec.encrypted_account_id)
                if rec.encrypted_account_id
                else None
            )
            creds_map[prov] = ProviderCredentials(
                api_key=api_key,
                account_id=account_id,
                base_url=rec.base_url,
                source="user",
            )
        else:
            env_creds = _get_env_credentials(prov)
            if env_creds is not None:
                creds_map[prov] = env_creds

    return creds_map


def save_user_api_key(
    db: Session,
    user_id: int,
    provider: str,
    api_key: str,
    account_id: str | None = None,
    base_url: str | None = None,
) -> UserApiKey:
    """Encrypt and store (or update) a user's API key for a provider."""
    norm = normalize_byok_provider(provider)
    cleaned_key = api_key.strip()
    if not cleaned_key:
        raise ValueError("API key cannot be empty.")

    cleaned_account = account_id.strip() if account_id and account_id.strip() else None
    if norm == "cloudflare" and not cleaned_account:
        raise ValueError("Cloudflare Workers AI requires an Account ID.")

    cleaned_base_url = base_url.strip() if base_url and base_url.strip() else None

    encrypted_key = encrypt_secret(cleaned_key)
    encrypted_account = encrypt_secret(cleaned_account) if cleaned_account else None
    key_hint = mask_secret(cleaned_key)
    account_hint = mask_secret(cleaned_account) if cleaned_account else None

    record = (
        db.query(UserApiKey)
        .filter(UserApiKey.user_id == user_id, UserApiKey.provider == norm)
        .first()
    )
    if record is None:
        record = UserApiKey(
            user_id=user_id,
            provider=norm,
            encrypted_api_key=encrypted_key,
            encrypted_account_id=encrypted_account,
            base_url=cleaned_base_url,
            key_hint=key_hint,
            account_id_hint=account_hint,
            connection_status="untested",
            last_tested_at=None,
            last_error=None,
        )
        db.add(record)
    else:
        record.encrypted_api_key = encrypted_key
        record.encrypted_account_id = encrypted_account
        record.base_url = cleaned_base_url
        record.key_hint = key_hint
        record.account_id_hint = account_hint
        record.connection_status = "untested"
        record.last_tested_at = None
        record.last_error = None

    db.commit()
    db.refresh(record)
    return record


def delete_user_api_key(db: Session, user_id: int, provider: str) -> bool:
    """Delete a user's saved API key for a provider."""
    norm = normalize_byok_provider(provider)
    record = (
        db.query(UserApiKey)
        .filter(UserApiKey.user_id == user_id, UserApiKey.provider == norm)
        .first()
    )
    if record is None:
        return False
    db.delete(record)
    db.commit()
    return True


def update_connection_test_status(
    db: Session,
    user_id: int,
    provider: str,
    success: bool,
    message: str,
) -> None:
    """Persist the connection test result on an existing user API key record."""
    norm = normalize_byok_provider(provider)
    record = (
        db.query(UserApiKey)
        .filter(UserApiKey.user_id == user_id, UserApiKey.provider == norm)
        .first()
    )
    if record is None:
        return
    record.connection_status = "connected" if success else "failed"
    record.last_tested_at = datetime.utcnow()
    record.last_error = None if success else message[:500]
    db.commit()


def list_user_api_keys(db: Session, user_id: int) -> list[ApiKeyStatusResponse]:
    """Return masked status for all 6 providers for the authenticated user."""
    rows = db.query(UserApiKey).filter(UserApiKey.user_id == user_id).all()
    by_provider = {row.provider: row for row in rows}

    items: list[ApiKeyStatusResponse] = []
    for meta in PROVIDER_METADATA:
        prov = meta["provider"]
        rec = by_provider.get(prov)
        if rec is not None:
            items.append(
                ApiKeyStatusResponse(
                    provider=prov,  # type: ignore[arg-type]
                    display_name=meta["display_name"],
                    tier=meta["tier"],
                    model_id=meta["model_id"],
                    is_configured=True,
                    source="user",
                    masked_key=rec.key_hint,
                    masked_account_id=rec.account_id_hint,
                    base_url=rec.base_url,
                    connection_status=rec.connection_status,  # type: ignore[arg-type]
                    last_tested_at=rec.last_tested_at,
                    last_error=rec.last_error,
                    updated_at=rec.updated_at,
                )
            )
        else:
            env_creds = _get_env_credentials(prov)
            items.append(
                ApiKeyStatusResponse(
                    provider=prov,  # type: ignore[arg-type]
                    display_name=meta["display_name"],
                    tier=meta["tier"],
                    model_id=meta["model_id"],
                    is_configured=env_creds is not None,
                    source="env" if env_creds is not None else "none",
                    masked_key="Server env configured" if env_creds is not None else None,
                    masked_account_id=(
                        "Server env configured"
                        if (env_creds is not None and prov == "cloudflare")
                        else None
                    ),
                    base_url=env_creds.base_url if env_creds is not None else None,
                    connection_status="untested",
                )
            )
    return items
