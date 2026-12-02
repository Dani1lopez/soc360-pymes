"""Collector for email_posture.checked events (F04)."""

from __future__ import annotations

from datetime import timedelta
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.evidence.collectors._common import parse_observed_at
from app.modules.evidence.models import EvidenceRecord
from app.modules.evidence.service import EvidenceService


async def collect_email_posture_checked(
    db: AsyncSession, service: EvidenceService, event_data: dict[str, Any]
) -> EvidenceRecord:
    observed_at = parse_observed_at(event_data["checked_at"])
    check_id = str(event_data["check_id"])
    domain = str(event_data["domain"])
    version = int(event_data.get("version", 1))
    return await service.record_evidence(
        db,
        tenant_id=UUID(str(event_data["tenant_id"])),
        kind="email_posture_checked",
        subject=domain,
        observed_at=observed_at,
        valid_until=observed_at + timedelta(days=30),
        payload={
            "check_id": check_id,
            "asset_id": str(event_data["asset_id"]),
            "domain": domain,
            "spf_status": str(event_data["spf_status"]),
            "dkim_status": str(event_data["dkim_status"]),
            "dmarc_status": str(event_data["dmarc_status"]),
            "mta_sts_status": str(event_data["mta_sts_status"]),
            "overall": str(event_data["overall"]),
        },
        idempotency_key=f"email_posture_checked:{check_id}:{version}",
    )
