"""SQLAlchemy models for F12 questionnaires and items."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Integer, String, Text, text
from sqlalchemy.dialects.postgresql import ARRAY, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base

QUESTIONNAIRE_STATUSES = ("uploaded", "processing", "ready", "failed")
APPROVAL_STATUSES = ("draft", "approved", "edited")


class Questionnaire(Base):
    """Uploaded security questionnaire with 90-day default retention."""

    __tablename__ = "questionnaires"
    __mapper_args__ = {"eager_defaults": True}

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    source_format: Mapped[str] = mapped_column(String(8), nullable=False)
    question_column: Mapped[str] = mapped_column(String(120), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="uploaded")
    total_questions: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    processed_questions: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    llm_calls_used: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    retention_expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )

    __table_args__ = (
        CheckConstraint(
            "source_format IN ('xlsx', 'csv')",
            name="chk_questionnaires_source_format",
        ),
        CheckConstraint(
            "status IN ('uploaded', 'processing', 'ready', 'failed')",
            name="chk_questionnaires_status",
        ),
        Index("ix_questionnaires_tenant_created", "tenant_id", "created_at"),
    )


class QuestionnaireItem(Base):
    """Individual question row with mapped controls, draft answer, evidence IDs, and approval."""

    __tablename__ = "questionnaire_items"
    __mapper_args__ = {"eager_defaults": True}

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    questionnaire_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("questionnaires.id", ondelete="CASCADE"),
        nullable=False,
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False
    )
    row_index: Mapped[int] = mapped_column(Integer, nullable=False)
    question_text: Mapped[str] = mapped_column(Text, nullable=False)
    control_ids: Mapped[list[str]] = mapped_column(
        ARRAY(Text), nullable=False, server_default=text("'{}'::text[]")
    )
    answer_draft: Mapped[str] = mapped_column(Text, nullable=False, default="")
    evidence_ids: Mapped[list[uuid.UUID]] = mapped_column(
        ARRAY(UUID(as_uuid=True)), nullable=False, server_default=text("'{}'::uuid[]")
    )
    confidence: Mapped[str] = mapped_column(String(16), nullable=False, default="low")
    approval_status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="draft"
    )
    approved_answer: Mapped[str | None] = mapped_column(Text, nullable=True)
    approved_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    approved_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    warnings: Mapped[list[str]] = mapped_column(
        ARRAY(Text), nullable=False, server_default=text("'{}'::text[]")
    )

    __table_args__ = (
        CheckConstraint(
            "confidence IN ('high', 'medium', 'low', 'manual')",
            name="chk_questionnaire_items_confidence",
        ),
        CheckConstraint(
            "approval_status IN ('draft', 'approved', 'edited')",
            name="chk_questionnaire_items_approval_status",
        ),
        Index(
            "ix_questionnaire_items_questionnaire_row",
            "questionnaire_id",
            "row_index",
        ),
    )
