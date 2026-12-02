"""Collector for threat_intel.kev_exposure events (F04)."""

from __future__ import annotations

from datetime import timedelta
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.evidence.collectors._common import parse_observed_at
from app.modules.evidence.models import EvidenceRecord
from app.modules.evidence.service import EvidenceService


async def collect_kev_exposure(
    db: AsyncSession, service: EvidenceService, event_data: dict[str, Any]
) -> EvidenceRecord:
    observed_at = parse_observed_at(event_data["observed_at"])
    vuln_id = str(event_data["vulnerability_id"])
    subject = str(event_data.get("subject") or event_data["cve_id"])
    version = int(event_data.get("version", 1))
    return await service.record_evidence(
        db,
        tenant_id=UUID(str(event_data["tenant_id"])),
        kind="kev_exposure",
        subject=subject,
        observed_at=observed_at,
        valid_until=observed_at + timedelta(days=30),
        payload={
            "vulnerability_id": vuln_id,
            "asset_id": str(event_data["asset_id"]),
            "cve_id": str(event_data["cve_id"]),
            "in_kev": bool(event_data["in_kev"]),
            "epss_percentile_bps": int(event_data.get("epss_percentile_bps", 0)),
        },
        idempotency_key=f"kev_exposure:{vuln_id}:{version}",
    )
