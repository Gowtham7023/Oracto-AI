"""
Authentication API router.

Endpoints:
  POST /auth/register  — public registration
  POST /auth/login     — returns access token + sets refresh cookie
  POST /auth/refresh   — rotate refresh token, return new access token
  POST /auth/logout    — revoke refresh token, clear cookie
  GET  /auth/me        — return current user profile (requires Bearer token)
"""
from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Cookie, Depends, HTTPException, Response, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from pydantic import ValidationError

from app.core.auth_config import COOKIE_SAMESITE, COOKIE_SECURE
from app.core.rate_limit import rate_limit_auth
from app.database.database import get_db
from app.dependencies.auth import get_current_active_user
from app.models.auth_models import RefreshToken, User
from app.schemas.auth_schema import TokenResponse, UserRegisterRequest, UserResponse, UserLoginRequest
from app.services.auth_service import (
    create_access_token,
    create_refresh_token,
    hash_password,
    hash_token,
    refresh_token_expires_at,
    validate_password_strength,
    verify_password,
)

router = APIRouter(prefix="/auth", tags=["auth"])

# Cookie configuration
_COOKIE_NAME = "refresh_token"
_COOKIE_PATH = "/api/v1/auth"
_COOKIE_SAMESITE = COOKIE_SAMESITE


def _set_refresh_cookie(response: Response, raw_token: str, expires_at: datetime) -> None:
    max_age = int((expires_at - datetime.utcnow()).total_seconds())
    response.set_cookie(
        key=_COOKIE_NAME,
        value=raw_token,
        httponly=True,
        samesite=_COOKIE_SAMESITE,
        secure=COOKIE_SECURE,
        path=_COOKIE_PATH,
        max_age=max_age,
    )


def _clear_refresh_cookie(response: Response) -> None:
    response.delete_cookie(
        key=_COOKIE_NAME,
        path=_COOKIE_PATH,
        httponly=True,
        samesite=_COOKIE_SAMESITE,
        secure=COOKIE_SECURE,
    )


# ── POST /auth/register ───────────────────────────────────────────────────────

@router.post(
    "/register",
    response_model=UserResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(rate_limit_auth)],
)
def register(
    body: UserRegisterRequest,
    db: Session = Depends(get_db),
) -> User:
    # Password policy check
    try:
        validate_password_strength(body.password)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc))

    # Check for duplicate email (also caught by DB constraint below, but prefer a clear message)
    existing = db.query(User).filter(User.email == body.email).first()
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists.",
        )

    user = User(
        email=body.email,
        hashed_password=hash_password(body.password),
        full_name=body.full_name,
    )
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists.",
        )
    db.refresh(user)
    return user


# ── POST /auth/login ──────────────────────────────────────────────────────────

@router.post(
    "/login",
    response_model=TokenResponse,
    dependencies=[Depends(rate_limit_auth)],
)
def login(
    body: UserLoginRequest,
    response: Response,
    db: Session = Depends(get_db),
) -> TokenResponse:
    # Generic message — no email enumeration
    _invalid = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid credentials.",
        headers={"WWW-Authenticate": "Bearer"},
    )

    user = db.query(User).filter(User.email == body.email).first()
    if user is None or not verify_password(body.password, user.hashed_password):
        raise _invalid

    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Inactive user account.",
        )

    # Create tokens
    raw_refresh, jti = create_refresh_token()
    expires = refresh_token_expires_at()
    access_token = create_access_token(sub=str(user.id), jti=jti)

    # Persist hashed refresh token
    rt = RefreshToken(
        user_id=user.id,
        token_hash=hash_token(raw_refresh),
        jti=jti,
        expires_at=expires,
    )
    db.add(rt)
    db.commit()

    _set_refresh_cookie(response, raw_refresh, expires)
    return TokenResponse(access_token=access_token)


# ── POST /auth/refresh ────────────────────────────────────────────────────────

@router.post("/refresh", response_model=TokenResponse)
def refresh(
    response: Response,
    refresh_token: str | None = Cookie(default=None, alias=_COOKIE_NAME),
    db: Session = Depends(get_db),
) -> TokenResponse:
    _invalid = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid or expired refresh token.",
    )

    if not refresh_token:
        raise _invalid

    token_hash = hash_token(refresh_token)
    rt = db.query(RefreshToken).filter(RefreshToken.token_hash == token_hash).first()

    if rt is None:
        raise _invalid

    # Reuse detection: token was already revoked
    if rt.is_revoked:
        # Revoke all tokens for this user (family invalidation)
        db.query(RefreshToken).filter(
            RefreshToken.user_id == rt.user_id,
            RefreshToken.revoked_at.is_(None),
        ).update({"revoked_at": datetime.utcnow()})
        db.commit()
        _clear_refresh_cookie(response)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh token has already been used. All sessions revoked.",
        )

    if rt.is_expired:
        raise _invalid

    # Rotate: revoke old token
    rt.revoked_at = datetime.utcnow()
    db.add(rt)

    # Issue new refresh token
    raw_new, new_jti = create_refresh_token()
    new_expires = refresh_token_expires_at()
    new_rt = RefreshToken(
        user_id=rt.user_id,
        token_hash=hash_token(raw_new),
        jti=new_jti,
        expires_at=new_expires,
    )
    db.add(new_rt)
    db.commit()

    new_access = create_access_token(sub=str(rt.user_id), jti=new_jti)
    _set_refresh_cookie(response, raw_new, new_expires)
    return TokenResponse(access_token=new_access)


# ── POST /auth/logout ─────────────────────────────────────────────────────────

@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(
    response: Response,
    refresh_token: str | None = Cookie(default=None, alias=_COOKIE_NAME),
    db: Session = Depends(get_db),
) -> None:
    if refresh_token:
        token_hash = hash_token(refresh_token)
        rt = db.query(RefreshToken).filter(RefreshToken.token_hash == token_hash).first()
        if rt and not rt.is_revoked:
            rt.revoked_at = datetime.utcnow()
            db.add(rt)
            db.commit()
    _clear_refresh_cookie(response)


# ── GET /auth/me ──────────────────────────────────────────────────────────────

@router.get("/me", response_model=UserResponse)
def get_me(current_user: User = Depends(get_current_active_user)) -> User:
    return current_user
