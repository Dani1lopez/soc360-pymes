"""SQLAlchemy models for F09 collective defense."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base

LOOKALIKE_STATUSES = ("new", "dismissed", "reported", "own_defensive")
LOOKALIKE_SOURCES = ("dns", "ct_log", "both")
INDICATOR_KINDS = ("domain", "iban_hmac")
INDICATOR_STATUSES = ("suspected", "disputed", "dismissed")


class LookalikeFinding(Base):
    """Detected lookalike domain mimicking a tenant's verified domain."""

    __tablename__ = "lookalike_findings"
    __mapper_args__ = {"eager_defaults": True}

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False
    )
    base_domain: Mapped[str] = mapped_column(String(253), nullable=False)
    candidate: Mapped[str] = mapped_column(String(253), nullable=False)
    technique: Mapped[str] = mapped_column(String(32), nullable=False)
    has_mx: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    has_a: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    source: Mapped[str] = mapped_column(String(16), nullable=False, default="dns")
    first_seen: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    last_seen: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="new")

    __table_args__ = (
        CheckConstraint(
            "status IN ('new', 'dismissed', 'reported', 'own_defensive')",
            name="chk_lookalike_findings_status",
        ),
        CheckConstraint(
            "source IN ('dns', 'ct_log', 'both')",
            name="chk_lookalike_findings_source",
        ),
        UniqueConstraint(
            "tenant_id",
            "base_domain",
            "candidate",
            name="uq_lookalike_findings_tenant_base_candidate",
        ),
        Index(
            "ix_lookalike_findings_tenant_status_last_seen",
            "tenant_id",
            "status",
            "last_seen",
        ),
    )


class VerifiedIBAN(Base):
    """Supplier's verified IBAN stored strictly as HMAC-SHA256 + last 4 digits."""

    __tablename__ = "verified_ibans"
    __mapper_args__ = {"eager_defaults": True}

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False
    )
    iban_hmac: Mapped[str] = mapped_column(String(64), nullable=False)
    key_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    last4: Mapped[str] = mapped_column(String(4), nullable=False)
    country_code: Mapped[str] = mapped_column(String(2), nullable=False)
    label: Mapped[str | None] = mapped_column(String(100), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    retired_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "iban_hmac",
            "key_version",
            name="uq_verified_ibans_tenant_hmac_version",
        ),
        Index("ix_verified_ibans_tenant_retired", "tenant_id", "retired_at"),
    )


class FraudIndicator(Base):
    """Suspected indicator (domain or IBAN HMAC) shared across direct relationships."""

    __tablename__ = "fraud_indicators"
    __mapper_args__ = {"eager_defaults": True}

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    value: Mapped[str] = mapped_column(String(253), nullable=False)
    reported_by_tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False
    )
    target_tenant_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="SET NULL"), nullable=True
    )
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    weight: Mapped[float] = mapped_column(Float, nullable=False, default=0.1)
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="suspected"
    )
    dispute_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    disputed_by_tenant_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="SET NULL"), nullable=True
    )
    disputed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )

    __table_args__ = (
        CheckConstraint(
            "kind IN ('domain', 'iban_hmac')",
            name="chk_fraud_indicators_kind",
        ),
        CheckConstraint(
            "status IN ('suspected', 'disputed', 'dismissed')",
            name="chk_fraud_indicators_status",
        ),
        Index("ix_fraud_indicators_kind_value_status", "kind", "value", "status"),
        Index("ix_fraud_indicators_status_expires", "status", "expires_at"),
        Index(
            "ix_fraud_indicators_reporter_created",
            "reported_by_tenant_id",
            "created_at",
        ),
    )
