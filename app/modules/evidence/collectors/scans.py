"""Collector for scan.completed events (F04)."""

from __future__ import annotations

from datetime import timedelta
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.evidence.collectors._common import parse_observed_at
from app.modules.evidence.models import EvidenceRecord
from app.modules.evidence.service import EvidenceService


async def collect_scan_completed(
    db: AsyncSession, service: EvidenceService, event_data: dict[str, Any]
) -> EvidenceRecord:
    observed_at = parse_observed_at(event_data["completed_at"])
    scan_id = str(event_data["scan_id"])
    target = str(event_data["target"])
    version = int(event_data.get("version", 1))
    return await service.record_evidence(
        db,
        tenant_id=UUID(str(event_data["tenant_id"])),
        kind="scan_completed",
        subject=target,
        observed_at=observed_at,
        valid_until=observed_at + timedelta(days=30),
        payload={
            "scan_id": scan_id,
            "asset_id": str(event_data["asset_id"]),
            "target": target,
            "profile": str(event_data.get("profile", "standard")),
            "findings_count": int(event_data.get("findings_count", 0)),
        },
        idempotency_key=f"scan_completed:{scan_id}:{version}",
    )
