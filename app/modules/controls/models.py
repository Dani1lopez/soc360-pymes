"""SQLAlchemy models for F12 controls catalog and tenant self-declarations."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, Index, String, Text, text
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class Control(Base):
    """Global security control mapped to NIS2, ENS, and ISO 27001:2022 identifiers."""

    __tablename__ = "controls"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    title_es: Mapped[str] = mapped_column(String(200), nullable=False)
    description_es: Mapped[str] = mapped_column(Text, nullable=False)
    mappings: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    evidence_kinds: Mapped[list[str]] = mapped_column(
        ARRAY(Text), nullable=False, server_default=text("'{}'::text[]")
    )
    declarable: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("true")
    )
    keywords: Mapped[list[str]] = mapped_column(
        ARRAY(Text), nullable=False, server_default=text("'{}'::text[]")
    )


class ControlDeclaration(Base):
    """Tenant self-declaration for a control, backed by an F04 self_declaration evidence."""

    __tablename__ = "control_declarations"
    __mapper_args__ = {"eager_defaults": True}

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False
    )
    control_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("controls.id", ondelete="CASCADE"), nullable=False
    )
    statement: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="active")
    declared_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    evidence_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("evidence_records.id", ondelete="SET NULL"),
        nullable=True,
    )
    declared_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    valid_until: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )

    __table_args__ = (
        CheckConstraint(
            "status IN ('active', 'superseded')",
            name="chk_control_declarations_status",
        ),
        Index(
            "ix_control_declarations_tenant_control_status",
            "tenant_id",
            "control_id",
            "status",
        ),
    )
