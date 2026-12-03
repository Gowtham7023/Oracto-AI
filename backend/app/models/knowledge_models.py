"""SQLAlchemy models for the persistent offline knowledge base."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.database_models import Base


class OfflineKnowledgeRecord(Base):
    """Canonical stored prompt and reference answer record."""

    __tablename__ = "offline_knowledge_records"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    complexity: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    prompt: Mapped[str] = mapped_column(Text, nullable=False)
    reference_answer: Mapped[str] = mapped_column(Text, nullable=False)
    source_pdf: Mapped[str] = mapped_column(String(255), nullable=False)
    source_page: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    variations: Mapped[list["OfflineKnowledgeVariation"]] = relationship(
        "OfflineKnowledgeVariation",
        back_populates="record",
        cascade="all, delete-orphan",
        order_by="OfflineKnowledgeVariation.id.asc()",
    )


class OfflineKnowledgeVariation(Base):
    """Validated meaning-preserving prompt variations mapped to canonical records."""

    __tablename__ = "offline_knowledge_variations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    record_id: Mapped[str] = mapped_column(
        String(32),
        ForeignKey("offline_knowledge_records.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    variation_prompt: Mapped[str] = mapped_column(Text, nullable=False)
    normalized_prompt: Mapped[str] = mapped_column(Text, nullable=False, index=True)

    record: Mapped["OfflineKnowledgeRecord"] = relationship(
        "OfflineKnowledgeRecord",
        back_populates="variations",
    )
