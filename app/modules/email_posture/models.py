"""SQLAlchemy model for tenant-scoped email posture checks."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, String, desc, text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base

OVERALL_POSTURE_VALUES = ("protected", "partial", "spoofable", "unknown")


class EmailPostureCheck(Base):
    """Historical snapshot of DNS email posture checks for a verified domain asset."""

    __tablename__ = "email_posture_checks"
    __mapper_args__ = {"eager_defaults": True}

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=False,
    )
    asset_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("assets.id", ondelete="CASCADE"),
        nullable=False,
    )
    checked_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=text("now()"),
    )
    overall: Mapped[str] = mapped_column(String(16), nullable=False)
    results: Mapped[dict[str, Any]] = mapped_column(
        JSONB,
        nullable=False,
        default=dict,
        server_default=text("'{}'::jsonb"),
    )

    __table_args__ = (
        CheckConstraint(
            "overall IN ('protected', 'partial', 'spoofable', 'unknown')",
            name="chk_email_posture_checks_overall",
        ),
        Index(
            "ix_email_posture_checks_tenant_asset_checked_at",
            "tenant_id",
            "asset_id",
            desc("checked_at"),
        ),
    )

    def __repr__(self) -> str:
        return (
            f"<EmailPostureCheck id={self.id} asset_id={self.asset_id} "
            f"overall={self.overall!r}>"
        )
