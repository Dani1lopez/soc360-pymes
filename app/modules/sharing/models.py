"""SQLAlchemy models for F06 consented sharing."""

from __future__ import annotations

import uuid
from datetime import datetime

from typing import Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base

RELATIONSHIP_STATUSES = ("pending", "active", "revoked")
INVITATION_DIRECTIONS = ("as_supplier", "as_customer")
SHARE_SCOPES = (
    "email_posture",
    "vulnerability_summary",
    "kev_exposure",
    "scan_activity",
    "ownership",
    "impersonation_alerts",
    "remediation_metrics",
)


class TenantRelationship(Base):
    """Supplier-customer relationship between two distinct tenants."""

    __tablename__ = "tenant_relationships"
    __mapper_args__ = {"eager_defaults": True}

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    supplier_tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False
    )
    customer_tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False
    )
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="active")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    activated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    revoked_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    revoked_by_tenant_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="SET NULL"), nullable=True
    )

    __table_args__ = (
        CheckConstraint(
            "status IN ('pending', 'active', 'revoked')",
            name="chk_tenant_relationships_status",
        ),
        CheckConstraint(
            "supplier_tenant_id <> customer_tenant_id",
            name="chk_tenant_relationships_distinct_tenants",
        ),
        Index(
            "uq_tenant_relationships_active_pair",
            "supplier_tenant_id",
            "customer_tenant_id",
            unique=True,
            postgresql_where=text("status <> 'revoked'"),
        ),
        Index(
            "ix_tenant_relationships_customer_status",
            "customer_tenant_id",
            "status",
        ),
    )


class RelationshipInvitation(Base):
    """Single-use, 7-day expiring invitation token (stored as SHA-256 hash)."""

    __tablename__ = "relationship_invitations"
    __mapper_args__ = {"eager_defaults": True}

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    created_by_tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False
    )
    direction: Mapped[str] = mapped_column(String(16), nullable=False)
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    used_by_tenant_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )

    __table_args__ = (
        CheckConstraint(
            "direction IN ('as_supplier', 'as_customer')",
            name="chk_relationship_invitations_direction",
        ),
    )


class ShareGrant(Base):
    """Consented scope grant created by a supplier for an active relationship."""

    __tablename__ = "share_grants"
    __mapper_args__ = {"eager_defaults": True}

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    relationship_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenant_relationships.id", ondelete="CASCADE"),
        nullable=False,
    )
    scopes: Mapped[list[str]] = mapped_column(ARRAY(Text), nullable=False)
    expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    revoked_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )

    __table_args__ = (
        CheckConstraint(
            "cardinality(scopes) > 0 AND scopes <@ ARRAY["
            "'email_posture', 'vulnerability_summary', 'kev_exposure', "
            "'scan_activity', 'ownership', 'impersonation_alerts', 'remediation_metrics'"
            "]::text[]",
            name="chk_share_grants_scopes",
        ),
        Index(
            "ix_share_grants_relationship_active",
            "relationship_id",
            postgresql_where=text("revoked_at IS NULL"),
        ),
    )


class SharedProfileItem(Base):
    """Summarized, non-sensitive supplier evidence projection protected by cross-tenant RLS."""

    __tablename__ = "shared_profile_items"
    __mapper_args__ = {"eager_defaults": True}

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    supplier_tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False
    )
    scope: Mapped[str] = mapped_column(Text, nullable=False)
    summary: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    evidence_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("evidence_records.id", ondelete="SET NULL"),
        nullable=True,
    )
    record_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    observed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    valid_until: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )

    __table_args__ = (
        UniqueConstraint(
            "supplier_tenant_id",
            "scope",
            name="uq_shared_profile_items_supplier_scope",
        ),
        CheckConstraint(
            "ARRAY[scope]::text[] <@ ARRAY["
            "'email_posture', 'vulnerability_summary', 'kev_exposure', "
            "'scan_activity', 'ownership', 'impersonation_alerts', 'remediation_metrics'"
            "]::text[]",
            name="chk_shared_profile_items_scope",
        ),
        Index(
            "ix_shared_profile_items_supplier_scope",
            "supplier_tenant_id",
            "scope",
        ),
    )
