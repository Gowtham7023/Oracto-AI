"""BYOK API Key management endpoints (authenticated, strictly user-scoped)."""
from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.crypto import mask_secret
from app.core.rate_limit import rate_limit_api_key_test
from app.database.database import get_db
from app.dependencies.auth import get_current_active_user
from app.models.auth_models import User
from app.schemas.api_key_schema import (
    ApiKeyStatusResponse,
    ApiKeyTestRequest,
    ApiKeyTestResponse,
    ApiKeyUpsertRequest,
)
from app.services.api_key_service import (
    ProviderCredentials,
    delete_user_api_key,
    list_user_api_keys,
    normalize_byok_provider,
    resolve_user_credentials,
    save_user_api_key,
    update_connection_test_status,
)
from app.services.provider_service import provider_service

router = APIRouter(prefix="/api-keys", tags=["API Keys"])


@router.get("", response_model=list[ApiKeyStatusResponse])
def get_api_keys(
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    """List masked API key status for all 6 providers for the authenticated user."""
    return list_user_api_keys(db=db, user_id=current_user.id)


@router.put("/{provider}", response_model=ApiKeyStatusResponse)
def upsert_api_key(
    provider: str,
    payload: ApiKeyUpsertRequest,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    """Encrypt and store (or update) a user's API key for the given provider."""
    try:
        norm = normalize_byok_provider(provider)
        save_user_api_key(
            db=db,
            user_id=current_user.id,
            provider=norm,
            api_key=payload.api_key,
            account_id=payload.account_id,
            base_url=payload.base_url,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    statuses = list_user_api_keys(db=db, user_id=current_user.id)
    for item in statuses:
        if item.provider == norm:
            return item
    raise HTTPException(status_code=500, detail="Failed to retrieve saved key status.")


@router.delete("/{provider}", status_code=status.HTTP_204_NO_CONTENT)
def remove_api_key(
    provider: str,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    """Delete the authenticated user's stored API key for the given provider."""
    try:
        norm = normalize_byok_provider(provider)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    deleted = delete_user_api_key(db=db, user_id=current_user.id, provider=norm)
    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No saved API key found for provider '{norm}'.",
        )
    return None


@router.post(
    "/{provider}/test",
    response_model=ApiKeyTestResponse,
    dependencies=[Depends(rate_limit_api_key_test)],
)
def test_api_key_connection(
    provider: str,
    payload: ApiKeyTestRequest | None = None,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    """Validate provider credentials using the smallest practical request."""
    try:
        norm = normalize_byok_provider(provider)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    testing_saved_key = False
    creds: ProviderCredentials | None = None

    if payload and payload.api_key and payload.api_key.strip():
        creds = ProviderCredentials(
            api_key=payload.api_key.strip(),
            account_id=payload.account_id.strip() if payload.account_id else None,
            base_url=payload.base_url.strip() if payload.base_url else None,
            source="user",
        )
    else:
        creds = resolve_user_credentials(db=db, user_id=current_user.id, provider=norm)
        if creds is not None and creds.source == "user":
            testing_saved_key = True

    if creds is None:
        return ApiKeyTestResponse(
            provider=norm,
            success=False,
            connection_status="failed",
            message="Configure your API keys to use this provider.",
            tested_at=datetime.utcnow(),
        )

    ok, msg = provider_service.test_connection(norm, creds)
    # Ensure no raw secret accidentally appears in response message
    if creds.api_key and creds.api_key in msg:
        msg = msg.replace(creds.api_key, mask_secret(creds.api_key))

    if testing_saved_key:
        update_connection_test_status(
            db=db,
            user_id=current_user.id,
            provider=norm,
            success=ok,
            message=msg,
        )

    return ApiKeyTestResponse(
        provider=norm,
        success=ok,
        connection_status="connected" if ok else "failed",
        message=msg,
        tested_at=datetime.utcnow(),
    )
