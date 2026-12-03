"""SQLAlchemy model for per-user encrypted BYOK provider credentials."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.models.database_models import Base


class UserApiKey(Base):
    """Stores encrypted provider API credentials isolated per user."""

    __tablename__ = "user_api_keys"
    __table_args__ = (
        UniqueConstraint("user_id", "provider", name="uq_user_provider_api_key"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)

    user_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    provider: Mapped[str] = mapped_column(String(32), nullable=False, index=True)

    # Encrypted at rest via Fernet; plaintext is never persisted
    encrypted_api_key: Mapped[str] = mapped_column(Text, nullable=False)
    encrypted_account_id: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Optional provider endpoint override (e.g. Ollama base URL)
    base_url: Mapped[str | None] = mapped_column(String(255), nullable=True)

    # Safe masked hints for UI display without decrypting
    key_hint: Mapped[str] = mapped_column(String(32), nullable=False)
    account_id_hint: Mapped[str | None] = mapped_column(String(32), nullable=True)

    # Connection test metadata
    connection_status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="untested"
    )
    last_tested_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        default=datetime.utcnow,
        onupdate=datetime.utcnow,
    )
