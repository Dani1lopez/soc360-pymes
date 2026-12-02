"""Service layer for F10 remediation agreements, metrics projection, exclusions, and disputes."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import and_, func, or_, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import set_tenant_context
from app.core.logging import get_logger
from app.modules.evidence.models import EvidenceRecord
from app.modules.remediation.calculator import (
    AgreementRuleInput,
    RemediationItemInput,
    RemediationMetricsResult,
    calculate_remediation_metrics,
)
from app.modules.remediation.models import (
    RemediationAgreement,
    RemediationDispute,
    RemediationExclusion,
)
from app.modules.remediation.schemas import (
    AgreementRuleSchema,
    RemediationMetricsResponse,
    SharedExcludedItemResponse,
)
from app.modules.scans.models import Scan
from app.modules.sharing.audit import record_dual_tenant_audit, record_single_tenant_audit
from app.modules.sharing.models import SharedProfileItem, TenantRelationship
from app.modules.threat_intel.models import KevEntry
from app.modules.vulnerabilities.models import Vulnerability

logger = get_logger(__name__)

_DEFAULT_SCAN_LOOKBACK_DAYS = 90


class RemediationNotFoundError(LookupError):
    """Raised when a relationship, agreement, vulnerability, or exclusion is not found."""


class RemediationConflictError(ValueError):
    """Raised on invalid state transitions (e.g. accepting own proposal)."""


class RemediationForbiddenError(PermissionError):
    """Raised when the acting tenant lacks a required grant or role."""


async def _get_active_relationship_for_tenant(
    db: AsyncSession,
    *,
    relationship_id: UUID,
    acting_tenant_id: UUID,
) -> TenantRelationship:
    rel = (
        await db.execute(
            select(TenantRelationship).where(
                and_(
                    TenantRelationship.id == relationship_id,
                    TenantRelationship.status == "active",
                    or_(
                        TenantRelationship.supplier_tenant_id == acting_tenant_id,
                        TenantRelationship.customer_tenant_id == acting_tenant_id,
                    ),
                )
            )
        )
    ).scalar_one_or_none()
    if rel is None:
        raise RemediationNotFoundError("Active relationship not found")
    return rel


async def propose_agreement(
    db: AsyncSession,
    *,
    relationship_id: UUID,
    acting_tenant_id: UUID,
    user_id: UUID,
    rules: list[AgreementRuleSchema],
    effective_from: datetime,
    ip: str | None = None,
) -> RemediationAgreement:
    """Propose a new remediation SLA agreement for an active relationship."""
    rel = await _get_active_relationship_for_tenant(
        db, relationship_id=relationship_id, acting_tenant_id=acting_tenant_id
    )
    eff_utc = (
        effective_from.replace(tzinfo=UTC)
        if effective_from.tzinfo is None
        else effective_from.astimezone(UTC)
    )
    agreement = RemediationAgreement(
        id=uuid.uuid4(),
        relationship_id=rel.id,
        supplier_tenant_id=rel.supplier_tenant_id,
        customer_tenant_id=rel.customer_tenant_id,
        proposed_by_tenant_id=acting_tenant_id,
        rules=[r.model_dump() for r in rules],
        effective_from=eff_utc,
        status="proposed",
    )
    db.add(agreement)
    await db.flush()

    other_tenant_id = (
        rel.customer_tenant_id
        if acting_tenant_id == rel.supplier_tenant_id
        else rel.supplier_tenant_id
    )
    await record_dual_tenant_audit(
        db,
        primary_tenant_id=acting_tenant_id,
        secondary_tenant_id=other_tenant_id,
        user_id=user_id,
        action="remediation_agreement.proposed",
        target_type="remediation_agreement",
        target_id=agreement.id,
        metadata={"relationship_id": str(rel.id), "rules_count": len(rules)},
        ip=ip,
    )
    await db.commit()
    await db.refresh(agreement)
    return agreement


async def accept_agreement(
    db: AsyncSession,
    *,
    agreement_id: UUID,
    acting_tenant_id: UUID,
    user_id: UUID,
    ip: str | None = None,
) -> RemediationAgreement:
    """Accept a proposed remediation agreement (must be the counterparty)."""
    agreement = (
        await db.execute(
            select(RemediationAgreement)
            .where(RemediationAgreement.id == agreement_id)
            .with_for_update()
        )
    ).scalar_one_or_none()
    if agreement is None or acting_tenant_id not in (
        agreement.supplier_tenant_id,
        agreement.customer_tenant_id,
    ):
        raise RemediationNotFoundError("Remediation agreement not found")

    await _get_active_relationship_for_tenant(
        db, relationship_id=agreement.relationship_id, acting_tenant_id=acting_tenant_id
    )

    if agreement.status != "proposed":
        raise RemediationConflictError("Only proposed agreements can be accepted")
    if agreement.proposed_by_tenant_id == acting_tenant_id:
        raise RemediationConflictError("Proposing party cannot accept its own agreement")

    now = datetime.now(UTC)
    previous_active = (
        await db.execute(
            select(RemediationAgreement)
            .where(
                and_(
                    RemediationAgreement.relationship_id == agreement.relationship_id,
                    RemediationAgreement.status == "active",
                )
            )
            .with_for_update()
        )
    ).scalar_one_or_none()
    if previous_active is not None:
        previous_active.status = "superseded"
        previous_active.updated_at = now

    agreement.status = "active"
    agreement.accepted_by_tenant_id = acting_tenant_id
    agreement.accepted_at = now
    agreement.updated_at = now
    try:
        await db.flush()
    except IntegrityError as exc:
        await db.rollback()
        raise RemediationConflictError(
            "Concurrent active agreement conflict"
        ) from exc

    other_tenant_id = agreement.proposed_by_tenant_id
    await record_dual_tenant_audit(
        db,
        primary_tenant_id=acting_tenant_id,
        secondary_tenant_id=other_tenant_id,
        user_id=user_id,
        action="remediation_agreement.accepted",
        target_type="remediation_agreement",
        target_id=agreement.id,
        metadata={"relationship_id": str(agreement.relationship_id)},
        ip=ip,
    )
    await db.commit()
    await db.refresh(agreement)
    return agreement


async def reject_agreement(
    db: AsyncSession,
    *,
    agreement_id: UUID,
    acting_tenant_id: UUID,
    user_id: UUID,
    ip: str | None = None,
) -> RemediationAgreement:
    """Reject a proposed remediation agreement (must be the counterparty)."""
    agreement = (
        await db.execute(
            select(RemediationAgreement)
            .where(RemediationAgreement.id == agreement_id)
            .with_for_update()
        )
    ).scalar_one_or_none()
    if agreement is None or acting_tenant_id not in (
        agreement.supplier_tenant_id,
        agreement.customer_tenant_id,
    ):
        raise RemediationNotFoundError("Remediation agreement not found")

    await _get_active_relationship_for_tenant(
        db, relationship_id=agreement.relationship_id, acting_tenant_id=acting_tenant_id
    )

    if agreement.status != "proposed":
        raise RemediationConflictError("Only proposed agreements can be rejected")
    if agreement.proposed_by_tenant_id == acting_tenant_id:
        raise RemediationConflictError("Proposing party cannot reject its own agreement")

    agreement.status = "rejected"
    agreement.updated_at = datetime.now(UTC)
    await db.flush()

    await record_dual_tenant_audit(
        db,
        primary_tenant_id=acting_tenant_id,
        secondary_tenant_id=agreement.proposed_by_tenant_id,
        user_id=user_id,
        action="remediation_agreement.rejected",
        target_type="remediation_agreement",
        target_id=agreement.id,
        metadata={"relationship_id": str(agreement.relationship_id)},
        ip=ip,
    )
    await db.commit()
    await db.refresh(agreement)
    return agreement


async def list_agreements(
    db: AsyncSession,
    *,
    relationship_id: UUID,
    acting_tenant_id: UUID,
) -> list[RemediationAgreement]:
    """List remediation agreements for an active relationship."""
    await _get_active_relationship_for_tenant(
        db, relationship_id=relationship_id, acting_tenant_id=acting_tenant_id
    )
    rows = (
        await db.execute(
            select(RemediationAgreement)
            .where(RemediationAgreement.relationship_id == relationship_id)
            .order_by(RemediationAgreement.created_at.desc())
        )
    ).scalars().all()
    return list(rows)


async def upsert_exclusion(
    db: AsyncSession,
    *,
    supplier_tenant_id: UUID,
    vulnerability_id: UUID,
    user_id: UUID,
    reason: str,
    ip: str | None = None,
) -> RemediationExclusion:
    """Record or update a supplier's justification for an excluded vulnerability."""
    vuln = (
        await db.execute(
            select(Vulnerability).where(
                and_(
                    Vulnerability.id == vulnerability_id,
                    Vulnerability.tenant_id == supplier_tenant_id,
                )
            )
        )
    ).scalar_one_or_none()
    if vuln is None:
        raise RemediationNotFoundError("Vulnerability not found")
    if vuln.status not in ("accepted_risk", "false_positive"):
        raise RemediationConflictError(
            "Only accepted_risk or false_positive vulnerabilities can have an exclusion justification"
        )

    is_kev = False
    if vuln.cve_id:
        kev_hit = (
            await db.execute(
                select(KevEntry.cve_id).where(
                    and_(
                        KevEntry.cve_id == vuln.cve_id.strip().upper(),
                        KevEntry.is_active.is_(True),
                    )
                )
            )
        ).scalar_one_or_none()
        is_kev = kev_hit is not None

    category = "kev" if is_kev else vuln.severity
    now = datetime.now(UTC)

    stmt = (
        pg_insert(RemediationExclusion)
        .values(
            id=uuid.uuid4(),
            supplier_tenant_id=supplier_tenant_id,
            vulnerability_id=vuln.id,
            status_at_exclusion=vuln.status,
            category=category,
            reason=reason,
            created_by_user_id=user_id,
            created_at=now,
            updated_at=now,
        )
        .on_conflict_do_update(
            index_elements=["supplier_tenant_id", "vulnerability_id"],
            set_={
                "status_at_exclusion": vuln.status,
                "category": category,
                "reason": reason,
                "updated_at": now,
            },
        )
        .returning(RemediationExclusion)
    )
    exclusion = (await db.execute(stmt)).scalar_one()

    await record_single_tenant_audit(
        db,
        tenant_id=supplier_tenant_id,
        user_id=user_id,
        action="remediation_exclusion.upserted",
        target_type="remediation_exclusion",
        target_id=exclusion.id,
        metadata={"status": vuln.status, "category": category},
        ip=ip,
    )
    await db.commit()
    await db.refresh(exclusion)
    return exclusion


_MAX_EVIDENCE_ROWS = 10000


async def _load_supplier_remediation_items(
    db: AsyncSession,
    *,
    supplier_tenant_id: UUID,
) -> list[RemediationItemInput]:
    """Load supplier vulnerabilities, KEV flags, exclusions, and evidence timestamps once."""
    vulns = (
        await db.execute(
            select(Vulnerability).where(Vulnerability.tenant_id == supplier_tenant_id)
        )
    ).scalars().all()

    cve_ids = {v.cve_id.strip().upper() for v in vulns if v.cve_id}
    kev_cves: set[str] = set()
    if cve_ids:
        kev_rows = (
            await db.execute(
                select(KevEntry.cve_id).where(
                    and_(KevEntry.cve_id.in_(cve_ids), KevEntry.is_active.is_(True))
                )
            )
        ).scalars().all()
        kev_cves = set(kev_rows)

    exclusions = (
        await db.execute(
            select(RemediationExclusion).where(
                RemediationExclusion.supplier_tenant_id == supplier_tenant_id
            )
        )
    ).scalars().all()
    excl_by_vuln = {e.vulnerability_id: e for e in exclusions}

    # Bounded query: earliest detection evidence and latest fixed evidence per vulnerability.
    ev_rows = (
        await db.execute(
            select(EvidenceRecord)
            .where(
                and_(
                    EvidenceRecord.tenant_id == supplier_tenant_id,
                    EvidenceRecord.kind == "vulnerability_status_changed",
                )
            )
            .order_by(EvidenceRecord.observed_at.asc())
            .limit(_MAX_EVIDENCE_ROWS)
        )
    ).scalars().all()
    earliest_ev_by_vuln: dict[str, datetime] = {}
    fixed_ev_by_vuln: dict[str, datetime] = {}
    for ev in ev_rows:
        vid = str(ev.payload.get("vulnerability_id", ""))
        if not vid:
            continue
        if vid not in earliest_ev_by_vuln:
            earliest_ev_by_vuln[vid] = ev.observed_at
        if ev.payload.get("new_status") == "fixed":
            fixed_ev_by_vuln[vid] = ev.observed_at

    items: list[RemediationItemInput] = []
    for v in vulns:
        excl = excl_by_vuln.get(v.id)
        is_kev = bool(v.cve_id and v.cve_id.strip().upper() in kev_cves)
        vid = str(v.id)
        earliest_ev = earliest_ev_by_vuln.get(vid)
        first_observed = (
            min(v.created_at, earliest_ev) if earliest_ev is not None else v.created_at
        )
        fixed_at = (
            fixed_ev_by_vuln.get(vid) or v.closed_at
            if v.status == "fixed"
            else None
        )
        items.append(
            RemediationItemInput(
                vulnerability_id=vid,
                severity=v.severity,
                is_kev=is_kev,
                status=v.status,
                first_observed_at=first_observed,
                fixed_at=fixed_at,
                exclusion_reason=excl.reason if excl else None,
                exclusion_id=str(excl.id) if excl else None,
            )
        )
    return items


async def _compute_supplier_metrics_for_agreement(
    db: AsyncSession,
    *,
    supplier_tenant_id: UUID,
    agreement: RemediationAgreement,
    as_of: datetime,
    preloaded_items: list[RemediationItemInput] | None = None,
) -> RemediationMetricsResult:
    """Compute SLA/MTTR metrics in the supplier's tenant context."""
    lookback_start = min(
        agreement.effective_from,
        as_of - timedelta(days=_DEFAULT_SCAN_LOOKBACK_DAYS),
    )
    completed_scans = int(
        (
            await db.execute(
                select(func.count())
                .select_from(Scan)
                .where(
                    and_(
                        Scan.tenant_id == supplier_tenant_id,
                        Scan.status == "completed",
                        Scan.created_at >= lookback_start,
                    )
                )
            )
        ).scalar_one()
    )

    items = (
        preloaded_items
        if preloaded_items is not None
        else await _load_supplier_remediation_items(
            db, supplier_tenant_id=supplier_tenant_id
        )
    )

    rules = [
        AgreementRuleInput(match=r["match"], days=int(r["days"]))
        for r in agreement.rules
    ]
    return calculate_remediation_metrics(
        items=items,
        rules=rules,
        effective_from=agreement.effective_from,
        as_of=as_of,
        completed_scans_in_period=completed_scans,
    )


def _serialize_metrics_summary(
    agreement_id: UUID,
    result: RemediationMetricsResult,
    computed_at: datetime,
) -> dict[str, Any]:
    return {
        "agreement_id": str(agreement_id),
        "has_sufficient_data": result.has_sufficient_data,
        "status_label": result.status_label,
        "fixed_in_sla": result.fixed_in_sla,
        "fixed_out_of_sla": result.fixed_out_of_sla,
        "open_in_sla": result.open_in_sla,
        "open_overdue": result.open_overdue,
        "excluded_count": result.excluded_count,
        "overall_mttr_days": result.overall_mttr_days,
        "mttr_by_category": result.mttr_by_category,
        "excluded_items": [
            {
                "exclusion_id": item.exclusion_id,
                "category": item.category,
                "status": item.status,
                "reason": item.reason,
            }
            for item in result.excluded_items
        ],
        "computed_at": computed_at.isoformat(),
    }


async def refresh_remediation_projection_for_supplier(
    db: AsyncSession,
    *,
    supplier_tenant_id: UUID,
    as_of: datetime | None = None,
) -> SharedProfileItem | None:
    """Recompute and upsert the supplier's ``remediation_metrics`` SharedProfileItem."""
    now = as_of or datetime.now(UTC)
    agreements = (
        await db.execute(
            select(RemediationAgreement).where(
                and_(
                    RemediationAgreement.supplier_tenant_id == supplier_tenant_id,
                    RemediationAgreement.status == "active",
                )
            )
        )
    ).scalars().all()
    if not agreements:
        return None

    preloaded_items = await _load_supplier_remediation_items(
        db, supplier_tenant_id=supplier_tenant_id
    )
    relationships_payload: dict[str, dict[str, Any]] = {}
    for ag in agreements:
        metrics = await _compute_supplier_metrics_for_agreement(
            db,
            supplier_tenant_id=supplier_tenant_id,
            agreement=ag,
            as_of=now,
            preloaded_items=preloaded_items,
        )
        relationships_payload[str(ag.relationship_id)] = _serialize_metrics_summary(
            ag.id, metrics, now
        )

    summary = {"relationships": relationships_payload}
    stmt = (
        pg_insert(SharedProfileItem)
        .values(
            id=uuid.uuid4(),
            supplier_tenant_id=supplier_tenant_id,
            scope="remediation_metrics",
            summary=summary,
            evidence_id=None,
            record_hash=None,
            observed_at=now,
            valid_until=None,
            updated_at=now,
        )
        .on_conflict_do_update(
            index_elements=["supplier_tenant_id", "scope"],
            set_={"summary": summary, "observed_at": now, "updated_at": now},
        )
        .returning(SharedProfileItem)
    )
    return (await db.execute(stmt)).scalar_one()


async def _merge_disputes(
    db: AsyncSession,
    *,
    relationship_id: UUID,
    raw_excluded: list[dict[str, Any]],
) -> list[SharedExcludedItemResponse]:
    disputes = (
        await db.execute(
            select(RemediationDispute).where(
                RemediationDispute.relationship_id == relationship_id
            )
        )
    ).scalars().all()
    dispute_by_excl = {str(d.exclusion_id): d for d in disputes}

    out: list[SharedExcludedItemResponse] = []
    for item in raw_excluded:
        excl_id = item.get("exclusion_id")
        if not excl_id:
            continue
        disp = dispute_by_excl.get(str(excl_id))
        out.append(
            SharedExcludedItemResponse(
                exclusion_id=UUID(str(excl_id)),
                category=str(item.get("category", "")),
                status=str(item.get("status", "")),
                reason=str(item.get("reason", "")),
                disputed=disp is not None,
                dispute_comment=disp.comment if disp else None,
                dispute_created_at=disp.created_at if disp else None,
            )
        )
    return out


async def get_relationship_remediation_metrics(
    db: AsyncSession,
    *,
    relationship_id: UUID,
    acting_tenant_id: UUID,
    as_of: datetime | None = None,
) -> RemediationMetricsResponse:
    """Return aggregated remediation metrics for supplier or consented customer."""
    rel = await _get_active_relationship_for_tenant(
        db, relationship_id=relationship_id, acting_tenant_id=acting_tenant_id
    )
    now = as_of or datetime.now(UTC)

    if acting_tenant_id == rel.supplier_tenant_id:
        ag = (
            await db.execute(
                select(RemediationAgreement).where(
                    and_(
                        RemediationAgreement.relationship_id == rel.id,
                        RemediationAgreement.status == "active",
                    )
                )
            )
        ).scalar_one_or_none()
        if ag is None:
            return RemediationMetricsResponse(
                relationship_id=rel.id,
                has_sufficient_data=False,
                status_label="sin acuerdo activo",
            )
        result = await _compute_supplier_metrics_for_agreement(
            db, supplier_tenant_id=rel.supplier_tenant_id, agreement=ag, as_of=now
        )
        raw_excluded = [
            {
                "exclusion_id": e.exclusion_id,
                "category": e.category,
                "status": e.status,
                "reason": e.reason,
            }
            for e in result.excluded_items
        ]
        excluded_items = await _merge_disputes(
            db, relationship_id=rel.id, raw_excluded=raw_excluded
        )
        return RemediationMetricsResponse(
            relationship_id=rel.id,
            agreement_id=ag.id,
            has_sufficient_data=result.has_sufficient_data,
            status_label=result.status_label,
            fixed_in_sla=result.fixed_in_sla,
            fixed_out_of_sla=result.fixed_out_of_sla,
            open_in_sla=result.open_in_sla,
            open_overdue=result.open_overdue,
            excluded_count=result.excluded_count,
            overall_mttr_days=result.overall_mttr_days,
            mttr_by_category=result.mttr_by_category,
            excluded_items=excluded_items,
            computed_at=now,
        )

    # Customer path: strictly via RLS-protected SharedProfileItem (Invariante 1)
    proj = (
        await db.execute(
            select(SharedProfileItem).where(
                and_(
                    SharedProfileItem.supplier_tenant_id == rel.supplier_tenant_id,
                    SharedProfileItem.scope == "remediation_metrics",
                )
            )
        )
    ).scalar_one_or_none()
    if proj is None:
        raise RemediationForbiddenError(
            "Supplier has not shared remediation_metrics or projection is not yet available"
        )

    rel_data = (proj.summary.get("relationships") or {}).get(str(rel.id))
    if not isinstance(rel_data, dict):
        return RemediationMetricsResponse(
            relationship_id=rel.id,
            has_sufficient_data=False,
            status_label="sin acuerdo activo",
        )

    excluded_items = await _merge_disputes(
        db,
        relationship_id=rel.id,
        raw_excluded=rel_data.get("excluded_items") or [],
    )
    computed_at_raw = rel_data.get("computed_at")
    computed_at = (
        datetime.fromisoformat(computed_at_raw)
        if isinstance(computed_at_raw, str)
        else proj.updated_at
    )
    ag_id_raw = rel_data.get("agreement_id")
    return RemediationMetricsResponse(
        relationship_id=rel.id,
        agreement_id=UUID(str(ag_id_raw)) if ag_id_raw else None,
        has_sufficient_data=bool(rel_data.get("has_sufficient_data", False)),
        status_label=str(rel_data.get("status_label", "sin datos suficientes")),
        fixed_in_sla=int(rel_data.get("fixed_in_sla", 0)),
        fixed_out_of_sla=int(rel_data.get("fixed_out_of_sla", 0)),
        open_in_sla=int(rel_data.get("open_in_sla", 0)),
        open_overdue=int(rel_data.get("open_overdue", 0)),
        excluded_count=int(rel_data.get("excluded_count", 0)),
        overall_mttr_days=rel_data.get("overall_mttr_days"),
        mttr_by_category=dict(rel_data.get("mttr_by_category") or {}),
        excluded_items=excluded_items,
        computed_at=computed_at,
    )


async def create_dispute(
    db: AsyncSession,
    *,
    relationship_id: UUID,
    exclusion_id: UUID,
    customer_tenant_id: UUID,
    user_id: UUID,
    comment: str,
    ip: str | None = None,
) -> RemediationDispute:
    """Create or update an informational dispute from a customer on a shared exclusion."""
    rel = await _get_active_relationship_for_tenant(
        db, relationship_id=relationship_id, acting_tenant_id=customer_tenant_id
    )
    if rel.customer_tenant_id != customer_tenant_id:
        raise RemediationForbiddenError("Only the customer can dispute an exclusion")

    # Verify exclusion is visible in the customer's RLS-scoped SharedProfileItem
    proj = (
        await db.execute(
            select(SharedProfileItem).where(
                and_(
                    SharedProfileItem.supplier_tenant_id == rel.supplier_tenant_id,
                    SharedProfileItem.scope == "remediation_metrics",
                )
            )
        )
    ).scalar_one_or_none()
    if proj is None:
        raise RemediationForbiddenError("remediation_metrics scope is not shared")

    rel_data = (proj.summary.get("relationships") or {}).get(str(rel.id)) or {}
    visible_ids = {
        str(item.get("exclusion_id"))
        for item in (rel_data.get("excluded_items") or [])
        if item.get("exclusion_id")
    }
    if str(exclusion_id) not in visible_ids:
        raise RemediationNotFoundError("Exclusion not found in shared metrics")

    now = datetime.now(UTC)
    stmt = (
        pg_insert(RemediationDispute)
        .values(
            id=uuid.uuid4(),
            relationship_id=rel.id,
            exclusion_id=exclusion_id,
            supplier_tenant_id=rel.supplier_tenant_id,
            customer_tenant_id=customer_tenant_id,
            comment=comment,
            status="disputed",
            created_by_user_id=user_id,
            created_at=now,
        )
        .on_conflict_do_update(
            index_elements=["relationship_id", "exclusion_id"],
            set_={"comment": comment, "created_by_user_id": user_id},
        )
        .returning(RemediationDispute)
    )
    dispute = (await db.execute(stmt)).scalar_one()

    await record_dual_tenant_audit(
        db,
        primary_tenant_id=customer_tenant_id,
        secondary_tenant_id=rel.supplier_tenant_id,
        user_id=user_id,
        action="remediation_dispute.created",
        target_type="remediation_dispute",
        target_id=dispute.id,
        metadata={
            "relationship_id": str(rel.id),
            "exclusion_id": str(exclusion_id),
        },
        ip=ip,
    )
    await db.commit()
    await db.refresh(dispute)
    return dispute


async def refresh_all_remediation_projections(
    session_factory: Any,
) -> int:
    """Maintenance job: refresh ``remediation_metrics`` projection for all active suppliers."""
    updated = 0
    async with session_factory() as session:
        async with session.begin():
            await set_tenant_context(session, None, is_superadmin=True)
            supplier_ids = (
                await session.execute(
                    select(RemediationAgreement.supplier_tenant_id)
                    .where(RemediationAgreement.status == "active")
                    .distinct()
                )
            ).scalars().all()

    for supplier_id in supplier_ids:
        async with session_factory() as session:
            async with session.begin():
                await set_tenant_context(session, supplier_id, is_superadmin=False)
                item = await refresh_remediation_projection_for_supplier(
                    session, supplier_tenant_id=supplier_id
                )
                if item is not None:
                    updated += 1
    return updated
