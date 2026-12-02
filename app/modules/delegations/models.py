"""SQLAlchemy models for F11 provider delegations."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, String, Text, text
from sqlalchemy.dialects.postgresql import ARRAY, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base

DELEGATION_PERMISSIONS = ("read", "manage_assets", "run_scans", "triage")
DELEGATION_STATUSES = ("active", "revoked")


class ProviderDelegation(Base):
    """Explicit, scoped, expiring delegation from a client tenant to an IT provider tenant."""

    __tablename__ = "provider_delegations"
    __mapper_args__ = {"eager_defaults": True}

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    provider_tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False
    )
    client_tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False
    )
    permissions: Mapped[list[str]] = mapped_column(ARRAY(Text), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="active")
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    revoked_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    revoked_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )

    __table_args__ = (
        CheckConstraint(
            "status IN ('active', 'revoked')",
            name="chk_provider_delegations_status",
        ),
        CheckConstraint(
            "provider_tenant_id <> client_tenant_id",
            name="chk_provider_delegations_distinct_tenants",
        ),
        CheckConstraint(
            "permissions <@ ARRAY['read', 'manage_assets', 'run_scans', 'triage']::text[] "
            "AND cardinality(permissions) > 0",
            name="chk_provider_delegations_permissions",
        ),
        Index(
            "uq_provider_delegations_active_pair",
            "provider_tenant_id",
            "client_tenant_id",
            unique=True,
            postgresql_where=text("status = 'active'"),
        ),
        Index(
            "ix_provider_delegations_provider_status",
            "provider_tenant_id",
            "status",
            "expires_at",
        ),
        Index(
            "ix_provider_delegations_client_status",
            "client_tenant_id",
            "status",
        ),
    )


class DelegationInvitation(Base):
    """Single-use invitation created by a client admin to grant provider delegation."""

    __tablename__ = "delegation_invitations"
    __mapper_args__ = {"eager_defaults": True}

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    client_tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False
    )
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    permissions: Mapped[list[str]] = mapped_column(ARRAY(Text), nullable=False)
    delegation_expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    used_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    used_by_provider_tenant_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )

    __table_args__ = (
        CheckConstraint(
            "permissions <@ ARRAY['read', 'manage_assets', 'run_scans', 'triage']::text[] "
            "AND cardinality(permissions) > 0",
            name="chk_delegation_invitations_permissions",
        ),
    )
