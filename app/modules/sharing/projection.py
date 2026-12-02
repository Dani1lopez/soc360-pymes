"""Shared profile projection maintenance and RLS-scoped reader (F06)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import and_, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.database import set_tenant_context
from app.core.logging import get_logger
from app.modules.evidence.models import EvidenceRecord
from app.modules.sharing.models import SharedProfileItem, TenantRelationship
from app.modules.vulnerabilities.models import Vulnerability

logger = get_logger(__name__)

_EVIDENCE_KIND_TO_SCOPE: dict[str, str] = {
    "email_posture_checked": "email_posture",
    "kev_exposure": "kev_exposure",
    "scan_completed": "scan_activity",
    "ownership_verified": "ownership",
    "vulnerability_status_changed": "vulnerability_summary",
}

_FORBIDDEN_SUMMARY_KEYS = frozenset({"ip", "ip_address", "hostname", "host", "cve_id", "target"})


def summarize_evidence_payload(kind: str, payload: dict[str, Any]) -> dict[str, Any]:
    """Build a non-sensitive summary dict from an evidence payload."""
    if kind == "email_posture_checked":
        return {
            "dmarc": str(
                payload.get(
                    "dmarc_status",
                    payload.get("dmarc_policy", payload.get("dmarc", "unknown")),
                )
            ),
            "spf": str(payload.get("spf_status", payload.get("spf", "unknown"))),
        }
    if kind == "kev_exposure":
        return {
            "open_kev": int(payload.get("kev_count", payload.get("open_kev", 0))),
        }
    if kind == "scan_completed":
        return {
            "findings_count": int(payload.get("findings_count", 0)),
        }
    if kind == "ownership_verified":
        return {
            "verified": True,
            "method": str(payload.get("method", "unknown")),
        }
    if kind == "vulnerability_status_changed":
        return {
            "status": str(payload.get("new_status", payload.get("status", "updated"))),
        }
    return {
        k: v
        for k, v in payload.items()
        if str(k).lower() not in _FORBIDDEN_SUMMARY_KEYS and isinstance(v, (str, int, float, bool))
    }


async def upsert_shared_profile_from_evidence(
    db: AsyncSession,
    *,
    evidence: EvidenceRecord,
) -> SharedProfileItem | None:
    """Update or insert the summarized projection item for a new evidence record."""
    scope = _EVIDENCE_KIND_TO_SCOPE.get(evidence.kind)
    if scope is None:
        return None

    summary = summarize_evidence_payload(evidence.kind, evidence.payload)
    now = datetime.now(UTC)

    stmt = (
        pg_insert(SharedProfileItem)
        .values(
            id=uuid.uuid4(),
            supplier_tenant_id=evidence.tenant_id,
            scope=scope,
            summary=summary,
            evidence_id=evidence.id,
            record_hash=evidence.record_hash,
            observed_at=evidence.observed_at,
            valid_until=evidence.valid_until,
            updated_at=now,
        )
        .on_conflict_do_update(
            index_elements=["supplier_tenant_id", "scope"],
            set_={
                "summary": summary,
                "evidence_id": evidence.id,
                "record_hash": evidence.record_hash,
                "observed_at": evidence.observed_at,
                "valid_until": evidence.valid_until,
                "updated_at": now,
            },
        )
        .returning(SharedProfileItem)
    )
    return (await db.execute(stmt)).scalar_one()


async def recalculate_supplier_projection(
    db: AsyncSession,
    *,
    supplier_tenant_id: UUID,
    scope: str,
    summary: dict[str, Any],
) -> SharedProfileItem | None:
    """Recalculate a supplier's summarized item (e.g. after asset deletion) without altering evidence."""
    item = (
        await db.execute(
            select(SharedProfileItem).where(
                and_(
                    SharedProfileItem.supplier_tenant_id == supplier_tenant_id,
                    SharedProfileItem.scope == scope,
                )
            )
        )
    ).scalar_one_or_none()
    if item is None:
        return None
    item.summary = summary
    item.updated_at = datetime.now(UTC)
    await db.flush()
    return item


async def get_supplier_profile_for_customer(
    db: AsyncSession,
    *,
    relationship_id: UUID,
    customer_tenant_id: UUID,
) -> tuple[UUID, list[SharedProfileItem]]:
    """Return ``(supplier_tenant_id, visible_items)`` strictly via PostgreSQL RLS."""
    rel = (
        await db.execute(
            select(TenantRelationship).where(
                and_(
                    TenantRelationship.id == relationship_id,
                    TenantRelationship.customer_tenant_id == customer_tenant_id,
                    TenantRelationship.status == "active",
                )
            )
        )
    ).scalar_one_or_none()
    if rel is None:
        raise LookupError("Not found")

    items = (
        await db.execute(
            select(SharedProfileItem)
            .where(SharedProfileItem.supplier_tenant_id == rel.supplier_tenant_id)
            .order_by(SharedProfileItem.scope.asc())
        )
    ).scalars().all()
    return rel.supplier_tenant_id, list(items)


async def recalculate_scan_activity_from_db(
    db: AsyncSession,
    *,
    supplier_tenant_id: UUID,
) -> SharedProfileItem | None:
    """Recompute the supplier's scan_activity findings_count from current DB rows."""
    remaining_findings = int(
        (
            await db.execute(
                select(func.count())
                .select_from(Vulnerability)
                .where(Vulnerability.tenant_id == supplier_tenant_id)
            )
        ).scalar_one()
    )
    return await recalculate_supplier_projection(
        db,
        supplier_tenant_id=supplier_tenant_id,
        scope="scan_activity",
        summary={"findings_count": remaining_findings},
    )


async def dispatch_sharing_projection_event(
    *,
    session_factory: async_sessionmaker[AsyncSession],
    event_type: str,
    event_data: dict[str, Any],
) -> SharedProfileItem | None:
    """Update shared projection in supplier's tenant context when evidence/asset events arrive."""
    try:
        tenant_id = UUID(str(event_data["tenant_id"]))
        async with session_factory() as session:
            async with session.begin():
                await set_tenant_context(session, tenant_id, is_superadmin=False)
                if event_type == "asset.deleted":
                    return await recalculate_scan_activity_from_db(
                        session,
                        supplier_tenant_id=tenant_id,
                    )
                evidence_id = event_data.get("evidence_id")
                if evidence_id is not None:
                    ev = (
                        await session.execute(
                            select(EvidenceRecord).where(EvidenceRecord.id == UUID(str(evidence_id)))
                        )
                    ).scalar_one_or_none()
                    if ev is not None:
                        item = await upsert_shared_profile_from_evidence(session, evidence=ev)
                        if ev.kind in ("vulnerability_status_changed", "scan_completed"):
                            from app.modules.remediation.service import (
                                refresh_remediation_projection_for_supplier,
                            )

                            await refresh_remediation_projection_for_supplier(
                                session, supplier_tenant_id=tenant_id
                            )
                        return item
    except Exception:
        logger.warning(
            "sharing_projection_event_failed",
            event_type=event_type,
            exc_info=True,
        )
    return None
