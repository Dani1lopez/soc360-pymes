"""Collector for ownership.verified events (F04)."""

from __future__ import annotations

from datetime import timedelta
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.evidence.collectors._common import parse_observed_at
from app.modules.evidence.models import EvidenceRecord
from app.modules.evidence.service import EvidenceService


async def collect_ownership_verified(
    db: AsyncSession, service: EvidenceService, event_data: dict[str, Any]
) -> EvidenceRecord:
    observed_at = parse_observed_at(event_data["verified_at"])
    asset_id = str(event_data["asset_id"])
    domain = str(event_data["domain"])
    version = int(event_data.get("version", 1))
    return await service.record_evidence(
        db,
        tenant_id=UUID(str(event_data["tenant_id"])),
        kind="ownership_verified",
        subject=domain,
        observed_at=observed_at,
        valid_until=observed_at + timedelta(days=365),
        payload={
            "asset_id": asset_id,
            "domain": domain,
            "method": str(event_data["method"]),
            "verified_at": observed_at.isoformat().replace("+00:00", "Z"),
        },
        idempotency_key=f"ownership_verified:{asset_id}:{version}",
    )
