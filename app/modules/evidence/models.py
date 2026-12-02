"""SQLAlchemy models for signed, hash-chained evidence records (F04)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    desc,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base

SIGNING_KEY_STATUSES = ("active", "retired", "revoked")
EVIDENCE_KINDS = (
    "ownership_verified",
    "scan_completed",
    "vulnerability_status_changed",
    "email_posture_checked",
    "kev_exposure",
    "self_declaration",
)


class SigningKey(Base):
    """Global registry of Ed25519 public keys and their lifecycle state."""

    __tablename__ = "signing_keys"
    __mapper_args__ = {"eager_defaults": True}

    key_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    public_key: Mapped[str] = mapped_column(String(128), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="active")
    activated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    retired_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revocation_reason: Mapped[str | None] = mapped_column(String(255), nullable=True)

    __table_args__ = (
        CheckConstraint(
            "status IN (" + ", ".join(repr(s) for s in SIGNING_KEY_STATUSES) + ")",
            name="chk_signing_keys_status",
        ),
    )


class EvidenceChainHead(Base):
    """Per-tenant chain head locked via SELECT ... FOR UPDATE on insert."""

    __tablename__ = "evidence_chain_heads"
    __mapper_args__ = {"eager_defaults": True}

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="CASCADE"),
        primary_key=True,
    )
    last_seq: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    last_hash: Mapped[str] = mapped_column(String(64), nullable=False, default="0" * 64)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )


class EvidenceRecord(Base):
    """Immutable, signed, hash-chained evidence record per tenant."""

    __tablename__ = "evidence_records"
    __mapper_args__ = {"eager_defaults": True}

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=False,
    )
    seq: Mapped[int] = mapped_column(BigInteger, nullable=False)
    kind: Mapped[str] = mapped_column(String(48), nullable=False)
    subject: Mapped[str] = mapped_column(String(255), nullable=False)
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    valid_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    schema_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    payload_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    prev_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    record_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    signature: Mapped[str] = mapped_column(String(128), nullable=False)
    key_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("signing_keys.key_id"), nullable=False
    )
    supersedes_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("evidence_records.id"), nullable=True
    )
    idempotency_key: Mapped[str] = mapped_column(String(160), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )

    __table_args__ = (
        CheckConstraint(
            "kind IN (" + ", ".join(repr(k) for k in EVIDENCE_KINDS) + ")",
            name="chk_evidence_records_kind",
        ),
        UniqueConstraint("tenant_id", "seq", name="uq_evidence_records_tenant_seq"),
        UniqueConstraint(
            "tenant_id", "idempotency_key", name="uq_evidence_records_tenant_idempotency"
        ),
        Index(
            "ix_evidence_records_tenant_kind_observed",
            "tenant_id",
            "kind",
            desc("observed_at"),
        ),
    )

    def __repr__(self) -> str:
        return (
            f"<EvidenceRecord id={self.id} tenant_id={self.tenant_id} "
            f"seq={self.seq} kind={self.kind!r}>"
        )
