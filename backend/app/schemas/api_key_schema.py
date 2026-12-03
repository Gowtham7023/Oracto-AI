"""Pydantic schemas for Bring Your Own API Key (BYOK) management."""
from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

SupportedProvider = Literal[
    "ollama",
    "groq",
    "gemini",
    "openai",
    "claude",
    "cloudflare",
]


class ApiKeyUpsertRequest(BaseModel):
    api_key: str = Field(..., min_length=4, max_length=512)
    account_id: str | None = Field(default=None, max_length=128)
    base_url: str | None = Field(default=None, max_length=255)


class ApiKeyTestRequest(BaseModel):
    api_key: str | None = Field(default=None, max_length=512)
    account_id: str | None = Field(default=None, max_length=128)
    base_url: str | None = Field(default=None, max_length=255)


class ApiKeyStatusResponse(BaseModel):
    provider: SupportedProvider
    display_name: str
    tier: int
    model_id: str
    is_configured: bool
    source: Literal["user", "env", "none"]
    masked_key: str | None = None
    masked_account_id: str | None = None
    base_url: str | None = None
    connection_status: Literal["untested", "connected", "failed"] = "untested"
    last_tested_at: datetime | None = None
    last_error: str | None = None
    updated_at: datetime | None = None


class ApiKeyTestResponse(BaseModel):
    provider: SupportedProvider
    success: bool
    connection_status: Literal["connected", "failed"]
    message: str
    tested_at: datetime
