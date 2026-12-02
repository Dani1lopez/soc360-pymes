"""Collector for vulnerability.status_changed events (F04)."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.evidence.collectors._common import parse_observed_at
from app.modules.evidence.models import EvidenceRecord
from app.modules.evidence.service import EvidenceService


async def collect_vulnerability_status_changed(
    db: AsyncSession, service: EvidenceService, event_data: dict[str, Any]
) -> EvidenceRecord:
    observed_at = parse_observed_at(event_data["changed_at"])
    vuln_id = str(event_data["vulnerability_id"])
    subject = str(event_data.get("subject") or event_data.get("cve_id") or vuln_id)
    version = int(event_data.get("version", 1))
    return await service.record_evidence(
        db,
        tenant_id=UUID(str(event_data["tenant_id"])),
        kind="vulnerability_status_changed",
        subject=subject,
        observed_at=observed_at,
        valid_until=None,
        payload={
            "vulnerability_id": vuln_id,
            "asset_id": str(event_data["asset_id"]),
            "cve_id": str(event_data.get("cve_id", "")),
            "old_status": str(event_data["old_status"]),
            "new_status": str(event_data["new_status"]),
            "severity": str(event_data.get("severity", "unknown")),
        },
        idempotency_key=f"vulnerability_status_changed:{vuln_id}:{version}",
    )
