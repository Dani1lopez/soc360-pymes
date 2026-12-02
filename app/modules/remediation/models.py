"""SQLAlchemy models for F10 remediation agreements, exclusions, and disputes."""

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
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base

AGREEMENT_STATUSES = ("proposed", "active", "superseded", "rejected")
EXCLUSION_STATUSES = ("accepted_risk", "false_positive")


class RemediationAgreement(Base):
    """Bilaterally agreed SLA rules between a supplier and a customer."""

    __tablename__ = "remediation_agreements"
    __mapper_args__ = {"eager_defaults": True}

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    relationship_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenant_relationships.id", ondelete="CASCADE"),
        nullable=False,
    )
    supplier_tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False
    )
    customer_tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False
    )
    proposed_by_tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False
    )
    accepted_by_tenant_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="SET NULL"), nullable=True
    )
    rules: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False)
    effective_from: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="proposed", server_default="proposed"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    accepted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )

    __table_args__ = (
        CheckConstraint(
            "status IN ('proposed', 'active', 'superseded', 'rejected')",
            name="chk_remediation_agreements_status",
        ),
        CheckConstraint(
            "supplier_tenant_id <> customer_tenant_id",
            name="chk_remediation_agreements_distinct_tenants",
        ),
        Index(
            "uq_remediation_agreements_active_rel",
            "relationship_id",
            unique=True,
            postgresql_where=text("status = 'active'"),
        ),
        Index(
            "ix_remediation_agreements_rel_status",
            "relationship_id",
            "status",
        ),
        Index(
            "ix_remediation_agreements_supplier",
            "supplier_tenant_id",
        ),
        Index(
            "ix_remediation_agreements_customer",
            "customer_tenant_id",
        ),
    )


class RemediationExclusion(Base):
    """Supplier-provided justification for excluding accepted_risk / false_positive."""

    __tablename__ = "remediation_exclusions"
    __mapper_args__ = {"eager_defaults": True}

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    supplier_tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False
    )
    vulnerability_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("vulnerabilities.id", ondelete="CASCADE"),
        nullable=False,
    )
    status_at_exclusion: Mapped[str] = mapped_column(String(24), nullable=False)
    category: Mapped[str] = mapped_column(String(24), nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )

    __table_args__ = (
        CheckConstraint(
            "status_at_exclusion IN ('accepted_risk', 'false_positive')",
            name="chk_remediation_exclusions_status",
        ),
        UniqueConstraint(
            "supplier_tenant_id",
            "vulnerability_id",
            name="uq_remediation_exclusions_tenant_vuln",
        ),
        Index(
            "ix_remediation_exclusions_supplier",
            "supplier_tenant_id",
        ),
    )


class RemediationDispute(Base):
    """Customer informational dispute on a supplier's remediation exclusion."""

    __tablename__ = "remediation_disputes"
    __mapper_args__ = {"eager_defaults": True}

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    relationship_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenant_relationships.id", ondelete="CASCADE"),
        nullable=False,
    )
    exclusion_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("remediation_exclusions.id", ondelete="CASCADE"),
        nullable=False,
    )
    supplier_tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False
    )
    customer_tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False
    )
    comment: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="disputed", server_default="disputed"
    )
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )

    __table_args__ = (
        CheckConstraint(
            "status IN ('disputed')",
            name="chk_remediation_disputes_status",
        ),
        UniqueConstraint(
            "relationship_id",
            "exclusion_id",
            name="uq_remediation_disputes_rel_exclusion",
        ),
        Index(
            "ix_remediation_disputes_rel",
            "relationship_id",
        ),
    )
