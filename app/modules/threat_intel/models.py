from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import Boolean, Date, DateTime, Index, Integer, Numeric, String, Text, text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class KevEntry(Base):
    """Global CISA Known Exploited Vulnerabilities (KEV) catalog entry."""

    __tablename__ = "kev_entries"
    __table_args__ = (
        Index("ix_kev_entries_pending_notify", "is_active", "notified_at"),
    )

    cve_id: Mapped[str] = mapped_column(String(50), primary_key=True)
    vendor: Mapped[str] = mapped_column(String(255), nullable=False)
    product: Mapped[str] = mapped_column(String(255), nullable=False)
    date_added: Mapped[date] = mapped_column(Date, nullable=False)
    due_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    known_ransomware: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("true")
    )
    removed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    notified_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )


class EpssScore(Base):
    """Global FIRST EPSS 30-day exploitation probability score."""

    __tablename__ = "epss_scores"

    cve_id: Mapped[str] = mapped_column(String(50), primary_key=True)
    score: Mapped[Decimal] = mapped_column(Numeric(6, 5), nullable=False)
    percentile: Mapped[Decimal] = mapped_column(Numeric(6, 5), nullable=False)
    score_date: Mapped[date] = mapped_column(Date, nullable=False)


class ThreatIntelSync(Base):
    """Sync state and freshness metadata for global threat-intel feeds."""

    __tablename__ = "threat_intel_sync"

    source: Mapped[str] = mapped_column(String(32), primary_key=True)
    last_success_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    etag: Mapped[str | None] = mapped_column(String(255), nullable=True)
    last_modified: Mapped[str | None] = mapped_column(String(255), nullable=True)
    row_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    data_date: Mapped[date | None] = mapped_column(Date, nullable=True)
