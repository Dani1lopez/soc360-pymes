from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, String, desc, text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base

AUDIT_ACTOR_TYPES = ("user", "system", "share_grantee", "provider")
AuditActorType = Literal["user", "system", "share_grantee", "provider"]


class AuditEvent(Base):
    __tablename__ = "audit_events"
    __mapper_args__ = {"eager_defaults": True}

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    tenant_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=True,
    )
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=True,
    )
    actor_type: Mapped[str] = mapped_column(String(32), nullable=False)
    action: Mapped[str] = mapped_column(String(100), nullable=False)
    target_type: Mapped[str] = mapped_column(String(64), nullable=False)
    target_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    event_metadata: Mapped[dict[str, Any]] = mapped_column(
        "metadata",
        JSONB,
        nullable=False,
        default=dict,
        server_default=text("'{}'::jsonb"),
    )
    ip_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=text("now()"),
    )

    __table_args__ = (
        CheckConstraint(
            "actor_type IN ("
            + ", ".join(repr(v) for v in AUDIT_ACTOR_TYPES)
            + ")",
            name="chk_audit_events_actor_type",
        ),
        Index(
            "ix_audit_events_tenant_created_at",
            "tenant_id",
            desc("created_at"),
        ),
        Index(
            "ix_audit_events_tenant_action_created_at",
            "tenant_id",
            "action",
            desc("created_at"),
        ),
    )

    def __repr__(self) -> str:
        return f"<AuditEvent id={self.id} action={self.action!r} tenant_id={self.tenant_id}>"
