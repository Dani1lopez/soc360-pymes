from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class Vulnerability(Base):
    __tablename__ = "vulnerabilities"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    scan_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        nullable=False,
        index=True,
    )
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    severity: Mapped[str] = mapped_column(String(50), nullable=False)
    status: Mapped[str] = mapped_column(String(50), nullable=False, default="open")
    closed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    cve_id: Mapped[str | None] = mapped_column(String(50), nullable=True)
    cvss_score: Mapped[float | None] = mapped_column(Numeric(4, 1), nullable=True)
    vulnerability_metadata: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        server_default=func.now(),
    )

    __table_args__ = (
        UniqueConstraint("id", "tenant_id", name="uq_vulnerabilities_id_tenant_id"),
        CheckConstraint(
            "severity IN ('critical', 'high', 'medium', 'low', 'info')",
            name="chk_vulnerabilities_severity",
        ),
        CheckConstraint(
            "status IN ('open', 'fixed', 'accepted_risk', 'false_positive')",
            name="chk_vulnerabilities_status",
        ),
        ForeignKeyConstraint(
            ["scan_id", "tenant_id"],
            ["scans.id", "scans.tenant_id"],
            ondelete="CASCADE",
            name="fk_vulnerabilities_scan_tenant",
        ),
        Index("ix_vulnerabilities_scan_tenant", "scan_id", "tenant_id"),
        # Tenant-first indexes back dashboard aggregations.
        Index(
            "ix_vulnerabilities_tenant_status_severity",
            "tenant_id",
            "status",
            "severity",
        ),
        Index("ix_vulnerabilities_tenant_created_at", "tenant_id", "created_at"),
        Index("ix_vulnerabilities_cve_id", "cve_id"),
        Index(
            "ix_vulnerabilities_tenant_closed_at",
            "tenant_id",
            "closed_at",
            postgresql_where="closed_at IS NOT NULL",
        ),
    )

    def __repr__(self) -> str:
        return f"<Vulnerability id={self.id} title={self.title!r}>"
