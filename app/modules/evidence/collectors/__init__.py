"""Evidence collector registry and isolated transaction dispatcher (F04)."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.database import set_tenant_context
from app.core.logging import get_logger
from app.modules.evidence.collectors.email_posture import collect_email_posture_checked
from app.modules.evidence.collectors.kev_exposure import collect_kev_exposure
from app.modules.evidence.collectors.ownership import collect_ownership_verified
from app.modules.evidence.collectors.scans import collect_scan_completed
from app.modules.evidence.collectors.vulnerabilities import (
    collect_vulnerability_status_changed,
)
from app.modules.evidence.models import EvidenceRecord
from app.modules.evidence.service import EvidenceService

logger = get_logger(__name__)

CollectorFn = Callable[
    [AsyncSession, EvidenceService, dict[str, Any]], Awaitable[EvidenceRecord]
]

COLLECTOR_BY_EVENT: dict[str, CollectorFn] = {
    "ownership.verified": collect_ownership_verified,
    "scan.completed": collect_scan_completed,
    "vulnerability.status_changed": collect_vulnerability_status_changed,
    "email_posture.checked": collect_email_posture_checked,
    "threat_intel.kev_exposure": collect_kev_exposure,
}


async def dispatch_evidence_event(
    *,
    session_factory: async_sessionmaker[AsyncSession],
    service: EvidenceService,
    event_type: str,
    event_data: dict[str, Any],
) -> EvidenceRecord | None:
    """Run the matching evidence collector in its own transaction.

    Failures are logged and swallowed so a collector error never breaks the
    originating business action.
    """
    collector = COLLECTOR_BY_EVENT.get(event_type)
    if collector is None:
        return None
    try:
        tenant_id = UUID(str(event_data["tenant_id"]))
        async with session_factory() as session:
            async with session.begin():
                await set_tenant_context(session, tenant_id, is_superadmin=False)
                return await collector(session, service, event_data)
    except Exception:
        logger.warning(
            "evidence_collector_failed",
            event_type=event_type,
            exc_info=True,
        )
        return None
