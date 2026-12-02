"""Vulnerability service: module-level async functions implementing the
Vulnerabilities CRUD.

Follows the same shape as ``app.modules.scans.service``: standalone
``async def`` functions that take ``AsyncSession`` and ``EventBus`` explicitly,
with no class holding mutable state.
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import TYPE_CHECKING, Any, Literal, get_args

from sqlalchemy import and_, case, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.search import contains_pattern, normalize_search
from app.event_bus import EventBus
from app.event_schemas import (
    VulnerabilityCreatedEvent,
    VulnerabilityDeletedEvent,
    VulnerabilitySeverity,
    VulnerabilityStatus,
    VulnerabilityUpdatedEvent,
)
from app.modules.audit.service import AuditActor, record_audit_event
from app.modules.evidence.dispatch import enqueue_evidence_event, enqueue_kev_sweep
from app.modules.threat_intel.models import EpssScore, KevEntry
from app.modules.vulnerabilities.models import Vulnerability
from app.modules.vulnerabilities.schemas import VulnerabilityCreate, VulnerabilityUpdate

if TYPE_CHECKING:
    from app.modules.scans.nmap.findings import FindingDraft

logger = logging.getLogger(__name__)

VALID_SEVERITIES: frozenset[str] = frozenset(get_args(VulnerabilitySeverity))

__all__ = [
    "UpsertVulnerabilitiesResult",
    "VULNERABILITY_EVENTS_STREAM",
    "VulnerabilityScanNotFoundError",
    "create_vulnerability",
    "delete_vulnerability",
    "finding_identity",
    "get_vulnerability",
    "list_vulnerabilities",
    "update_vulnerability",
    "upsert_findings",
]

VULNERABILITY_EVENTS_STREAM: Literal["vulnerability.events"] = "vulnerability.events"

# The composite FK guarding the vulnerability/scan relationship; its
# flush-time violation is the deleted-scan race.
_SCAN_FK_CONSTRAINT = "fk_vulnerabilities_scan_tenant"


class VulnerabilityScanNotFoundError(Exception):
    """Raised when the vulnerability's scan disappeared between resolution and INSERT.

    The deleted-scan race: the router validated the scan moments before the
    INSERT, but ``fk_vulnerabilities_scan_tenant`` fires at flush time. The
    router maps this to HTTP 404 with the same ``vulnerability scan not
    found`` detail as the pre-INSERT path, so the two 404s are
    indistinguishable to the caller.
    """

    def __init__(self, message: str = "vulnerability scan not found") -> None:
        super().__init__(message)


@dataclass(frozen=True, slots=True)
class UpsertVulnerabilitiesResult:
    """Outcome of :func:`upsert_findings`.

    ``skipped`` counts the findings that were not written because the same
    finding was already present in the scan (twice in one run, or from an
    earlier attempt) or because the draft was not valid.
    """

    created: int
    updated: int
    skipped: int

    @property
    def total(self) -> int:
        return self.created + self.updated

    @property
    def has_new_findings(self) -> bool:
        return self.created > 0


def _add_tenant_predicate(stmt: Any, tenant_id: uuid.UUID | None) -> Any:
    """Apply the tenant predicate unless ``tenant_id`` is None.

    ``None`` is reserved for the deliberately global superadmin path. For any
    other caller it would silently widen the query, so the router must only
    pass None for a superadmin.
    """
    if tenant_id is not None:
        return stmt.where(Vulnerability.tenant_id == tenant_id)
    return stmt


def _violates_constraint(exc: IntegrityError, constraint_name: str) -> bool:
    """Detect a named-constraint violation across drivers.

    Inspects the driver's constraint name first (asyncpg exposes it on the
    exception, psycopg on ``diag``) and falls back to the driver message.
    """
    orig = getattr(exc, "orig", None)
    if orig is None:
        return False

    name = getattr(orig, "constraint_name", None)
    if not name:
        diag = getattr(orig, "diag", None)
        name = getattr(diag, "constraint_name", None)
    if name and constraint_name in str(name):
        return True

    return constraint_name in str(orig)


def _is_scan_fk_violation(exc: IntegrityError) -> bool:
    """Detect an fk_vulnerabilities_scan_tenant violation across drivers."""
    return _violates_constraint(exc, _SCAN_FK_CONSTRAINT)


async def create_vulnerability(
    data: VulnerabilityCreate,
    tenant_id: uuid.UUID,
    db: AsyncSession,
    event_bus: EventBus,
) -> Vulnerability:
    """Create a new vulnerability; persist then publish ``vulnerability.created``.

    Ordering guarantee: INSERT + flush (the scan FK fires here) -> commit ->
    publish, so a failed commit publishes nothing and a Redis failure after
    commit cannot roll back the persisted row. Tenant-scoping rule: the row
    always carries the caller's ``tenant_id`` (creation is never global), and
    the lifecycle is forced server-side to ``"open"``, whatever the client
    sent.
    """
    vulnerability = Vulnerability(
        tenant_id=tenant_id,
        scan_id=data.scan_id,
        title=data.title,
        description=data.description,
        severity=data.severity,
        status="open",
        cve_id=data.cve_id,
        cvss_score=data.cvss_score,
        vulnerability_metadata=data.vulnerability_metadata,
    )
    db.add(vulnerability)
    try:
        await db.flush()
    except IntegrityError as exc:
        if _is_scan_fk_violation(exc):
            raise VulnerabilityScanNotFoundError("vulnerability scan not found") from exc
        raise

    await _hydrate_threat_intel(db, vulnerability)
    await db.commit()
    if vulnerability.cve_id:
        await enqueue_kev_sweep([vulnerability.cve_id])

    # Capture-after-flush / publish-after-commit: the snapshot is read from
    # the flushed row and only sent once commit succeeded.
    event = VulnerabilityCreatedEvent(
        event_id=uuid.uuid4(),
        tenant_id=tenant_id,
        vulnerability_id=vulnerability.id,
        scan_id=vulnerability.scan_id,
        title=vulnerability.title,
        severity=vulnerability.severity,
        status=vulnerability.status,
        cve_id=vulnerability.cve_id,
        cvss_score=(
            float(vulnerability.cvss_score)
            if vulnerability.cvss_score is not None
            else None
        ),
        created_at=vulnerability.created_at,
    )
    await event_bus.publish(event, stream=VULNERABILITY_EVENTS_STREAM)
    return vulnerability


def _attach_threat_intel(
    vuln: Vulnerability,
    epss_score: Any,
    epss_percentile: Any,
    in_kev: bool,
    kev_due_date: Any,
) -> Vulnerability:
    setattr(vuln, "_epss_score", epss_score)
    setattr(vuln, "_epss_percentile", epss_percentile)
    setattr(vuln, "_in_kev", bool(in_kev))
    setattr(vuln, "_kev_due_date", kev_due_date)
    return vuln


async def _hydrate_threat_intel(
    db: AsyncSession, vulnerability: Vulnerability
) -> Vulnerability:
    """Populate KEV/EPSS attributes on a newly created or updated Vulnerability."""
    raw_cve = (vulnerability.cve_id or "").strip().upper()
    if not raw_cve:
        return _attach_threat_intel(vulnerability, None, None, False, None)
    kev_row = (
        await db.execute(
            select(KevEntry.cve_id, KevEntry.due_date).where(
                KevEntry.cve_id == raw_cve,
                KevEntry.is_active.is_(True),
            )
        )
    ).first()
    epss_row = (
        await db.execute(
            select(EpssScore.score, EpssScore.percentile).where(
                EpssScore.cve_id == raw_cve
            )
        )
    ).first()
    return _attach_threat_intel(
        vulnerability,
        epss_row[0] if epss_row else None,
        epss_row[1] if epss_row else None,
        kev_row is not None,
        kev_row[1] if kev_row else None,
    )


def _threat_intel_select():
    norm_cve = func.upper(func.trim(Vulnerability.cve_id))
    return (
        select(
            Vulnerability,
            EpssScore.score,
            EpssScore.percentile,
            KevEntry.cve_id.is_not(None),
            KevEntry.due_date,
        )
        .outerjoin(
            KevEntry,
            and_(norm_cve == KevEntry.cve_id, KevEntry.is_active.is_(True)),
        )
        .outerjoin(EpssScore, norm_cve == EpssScore.cve_id)
    )


async def get_vulnerability(
    vulnerability_id: uuid.UUID,
    tenant_id: uuid.UUID | None,
    db: AsyncSession,
) -> Vulnerability | None:
    """Return the vulnerability or None.

    Ordering guarantee: a single SELECT, no flush, no commit, no events.
    Tenant-scoping rule: when ``tenant_id`` is not None the predicate
    ``Vulnerability.tenant_id == tenant_id`` is added explicitly (the
    database RLS policy is a second layer, not a substitute); ``None`` is the
    deliberately global superadmin path and adds no predicate.
    """
    if isinstance(db, AsyncSession):
        stmt = _add_tenant_predicate(
            _threat_intel_select().where(Vulnerability.id == vulnerability_id),
            tenant_id,
        )
        row = (await db.execute(stmt)).one_or_none()
        if row is None:
            return None
        return _attach_threat_intel(row[0], row[1], row[2], row[3], row[4])

    stmt = _add_tenant_predicate(
        select(Vulnerability).where(Vulnerability.id == vulnerability_id), tenant_id
    )
    result = await db.execute(stmt)
    return result.scalar_one_or_none()


async def list_vulnerabilities(
    tenant_id: uuid.UUID | None,
    db: AsyncSession,
    *,
    limit: int,
    offset: int,
    scan_id: uuid.UUID | None = None,
    status: VulnerabilityStatus | None = None,
    severity: VulnerabilitySeverity | None = None,
    q: str | None = None,
    sort: Literal["recent", "priority"] = "recent",
) -> tuple[Sequence[Vulnerability], int]:
    """Return ``(items, total)`` ordered by ``created_at DESC, id DESC`` or ``priority``.

    Ordering guarantee: the count query runs first, then the items query with
    a deterministic order plus offset/limit.
    """
    count_stmt = _add_tenant_predicate(
        select(func.count()).select_from(Vulnerability),
        tenant_id,
    )
    filters = []
    if scan_id is not None:
        filters.append(Vulnerability.scan_id == scan_id)
    if status is not None:
        filters.append(Vulnerability.status == status)
    if severity is not None:
        filters.append(Vulnerability.severity == severity)
    search = normalize_search(q)
    if search is not None:
        pattern = contains_pattern(search)
        filters.append(
            or_(
                Vulnerability.title.ilike(pattern, escape="\\"),
                Vulnerability.cve_id.ilike(pattern, escape="\\"),
            )
        )

    count_stmt = count_stmt.where(*filters)
    total = (await db.execute(count_stmt)).scalar_one()

    if isinstance(db, AsyncSession):
        joined_stmt = _add_tenant_predicate(_threat_intel_select(), tenant_id).where(
            *filters
        )
        if sort == "priority":
            joined_stmt = joined_stmt.order_by(
                case((KevEntry.cve_id.is_not(None), 1), else_=0).desc(),
                EpssScore.score.desc().nullslast(),
                Vulnerability.cvss_score.desc().nullslast(),
                Vulnerability.created_at.desc(),
                Vulnerability.id.desc(),
            )
        else:
            joined_stmt = joined_stmt.order_by(
                Vulnerability.created_at.desc(), Vulnerability.id.desc()
            )
        rows = (await db.execute(joined_stmt.offset(offset).limit(limit))).all()
        items = [_attach_threat_intel(r[0], r[1], r[2], r[3], r[4]) for r in rows]
        return items, int(total or 0)

    base_stmt = _add_tenant_predicate(select(Vulnerability), tenant_id).where(*filters)
    items_stmt = (
        base_stmt.order_by(Vulnerability.created_at.desc(), Vulnerability.id.desc())
        .offset(offset)
        .limit(limit)
    )
    items = (await db.execute(items_stmt)).scalars().all()
    return items, int(total or 0)


async def update_vulnerability(
    vulnerability_id: uuid.UUID,
    tenant_id: uuid.UUID | None,
    data: VulnerabilityUpdate,
    db: AsyncSession,
    event_bus: EventBus,
    *,
    actor: AuditActor | None = None,
) -> Vulnerability | None:
    """Apply a partial update; return the updated vulnerability or None.

    Ordering guarantee: flush, commit, and only after a successful commit is
    ``vulnerability.updated`` published. Tenant-scoping rule: the row is
    fetched through the explicit ``Vulnerability.tenant_id == tenant_id``
    predicate unless ``tenant_id`` is None (superadmin path); an invisible
    vulnerability yields ``None`` and publishes nothing.

    ``changed_fields`` lists only public fields whose value actually changed,
    in the fixed order ``status``, ``description``, ``cvss_score``,
    ``vulnerability_metadata``. When it is empty - every sent value already
    matches the row - the flush and commit still run, but nothing is
    published: a PATCH that changed nothing is not an update, so no
    ``vulnerability.updated`` event is emitted.
    """
    stmt = _add_tenant_predicate(
        select(Vulnerability).where(Vulnerability.id == vulnerability_id), tenant_id
    )
    vulnerability = (await db.execute(stmt)).scalar_one_or_none()
    if vulnerability is None:
        return None

    update_data = data.model_dump(exclude_unset=True)

    changed_fields: list[str] = []
    closing = False
    previous_status = vulnerability.status
    if "status" in update_data and update_data["status"] != vulnerability.status:
        if update_data["status"] == "open":
            vulnerability.closed_at = None
        elif vulnerability.status == "open":
            vulnerability.closed_at = func.now()
            closing = True
        vulnerability.status = update_data["status"]
        changed_fields.append("status")
    if (
        "description" in update_data
        and update_data["description"] != vulnerability.description
    ):
        vulnerability.description = update_data["description"]
        changed_fields.append("description")
    if "cvss_score" in update_data:
        score = update_data["cvss_score"]
        normalized_score = (
            Decimal(str(score)).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
            if score is not None
            else None
        )
        if normalized_score != vulnerability.cvss_score:
            vulnerability.cvss_score = normalized_score
            changed_fields.append("cvss_score")
    if (
        "vulnerability_metadata" in update_data
        and update_data["vulnerability_metadata"] != vulnerability.vulnerability_metadata
    ):
        vulnerability.vulnerability_metadata = update_data["vulnerability_metadata"]
        changed_fields.append("vulnerability_metadata")

    await db.flush()
    if closing:
        # Materialize the SQL clock value before synchronous response serialization.
        await db.refresh(vulnerability, attribute_names=["closed_at"])
    if "status" in changed_fields:
        await record_audit_event(
            db,
            action="vulnerability.status_changed",
            target_type="vulnerability",
            target_id=vulnerability.id,
            actor=actor
            or AuditActor(actor_type="system", tenant_id=vulnerability.tenant_id),
            metadata={"from_status": previous_status, "to_status": vulnerability.status},
            tenant_id=vulnerability.tenant_id,
            flush=False,
        )
    await _hydrate_threat_intel(db, vulnerability)
    await db.commit()
    if "status" in changed_fields:
        await enqueue_evidence_event(
            "vulnerability.status_changed",
            vulnerability.tenant_id,
            {
                "vulnerability_id": str(vulnerability.id),
                "old_status": previous_status,
                "new_status": vulnerability.status,
                "changed_at": datetime.now(UTC).isoformat(),
            },
        )

    # Nothing public changed: no event. The flush and commit still ran, but a
    # PATCH whose values already match the row is not an update, so
    # publishing an empty ``vulnerability.updated`` would be noise for
    # consumers.
    if not changed_fields:
        return vulnerability

    event = VulnerabilityUpdatedEvent(
        event_id=uuid.uuid4(),
        tenant_id=vulnerability.tenant_id,
        vulnerability_id=vulnerability.id,
        changed_fields=changed_fields,
    )
    await event_bus.publish(event, stream=VULNERABILITY_EVENTS_STREAM)
    return vulnerability


async def delete_vulnerability(
    vulnerability_id: uuid.UUID,
    tenant_id: uuid.UUID | None,
    db: AsyncSession,
    event_bus: EventBus,
) -> bool:
    """Delete the vulnerability (tenant-scoped); return True on success, False on miss.

    Ordering guarantee: ``db.delete`` then ``commit``, and only after commit
    succeeds is ``vulnerability.deleted`` published with the id and tenant
    captured BEFORE the delete, so a Redis failure cannot roll back the
    committed removal nor publish a corrupted snapshot. Tenant-scoping rule:
    the visibility SELECT carries the explicit
    ``Vulnerability.tenant_id == tenant_id`` predicate unless ``tenant_id``
    is None (superadmin path); an invisible vulnerability yields False and
    publishes nothing.
    """
    stmt = _add_tenant_predicate(
        select(Vulnerability).where(Vulnerability.id == vulnerability_id), tenant_id
    )
    vulnerability = (await db.execute(stmt)).scalar_one_or_none()
    if vulnerability is None:
        return False

    captured_id = vulnerability.id
    captured_tenant = vulnerability.tenant_id

    await db.delete(vulnerability)
    await db.commit()

    event = VulnerabilityDeletedEvent(
        event_id=uuid.uuid4(),
        tenant_id=captured_tenant,
        vulnerability_id=captured_id,
    )
    await event_bus.publish(event, stream=VULNERABILITY_EVENTS_STREAM)
    return True


def finding_identity(
    *,
    metadata: Mapping[str, object] | None,
    cve_id: str | None,
    title: str,
) -> str:
    """Identity of a finding inside one scan.

    Nmap can report the same script twice in one run (host script plus port
    script, or two addresses of the same target) and a retried scan produces the
    same drafts again. The key is built from the fields that describe the
    observed surface, so it stays stable across runs of the same scan; when the
    metadata carries none of them, the title is the fallback.
    """
    fields = metadata or {}

    def field(name: str) -> str:
        value = fields.get(name)
        return "" if value is None else str(value).strip()

    parts = [
        field("script_id").lower(),
        field("host").lower(),
        field("port"),
        field("protocol").lower(),
        (cve_id or "").strip().upper(),
    ]
    if not any(parts):
        return title.strip().lower()
    return "|".join(parts)


async def upsert_findings(
    session: AsyncSession,
    *,
    scan_id: uuid.UUID,
    tenant_id: uuid.UUID,
    drafts: Sequence[FindingDraft],
) -> UpsertVulnerabilitiesResult:
    """Insert the findings of a scan that are not stored for it yet.

    Idempotent inside one scan: a draft whose identity repeats in the same batch
    or already exists in the database for ``scan_id`` is skipped, and so is a
    draft whose severity is not canonical (it would trip the severity CHECK
    constraint at flush). The caller owns the transaction; this function only
    flushes, so the scan executor can still roll the whole scan back.

    ``updated`` stays 0: cross-scan identity is not defined yet, because
    vulnerabilities are scan-scoped, so nothing is updated in place.
    """
    existing = await session.execute(
        select(
            Vulnerability.vulnerability_metadata,
            Vulnerability.cve_id,
            Vulnerability.title,
        ).where(Vulnerability.scan_id == scan_id, Vulnerability.tenant_id == tenant_id)
    )
    seen = {
        finding_identity(metadata=metadata, cve_id=cve_id, title=title)
        for metadata, cve_id, title in existing.all()
    }

    created = skipped = 0
    for draft in drafts:
        if draft.severity not in VALID_SEVERITIES:
            logger.warning("Skipping finding with severity %r", draft.severity)
            skipped += 1
            continue
        key = finding_identity(
            metadata=draft.metadata, cve_id=draft.cve_id, title=draft.title
        )
        if key in seen:
            skipped += 1
            continue
        seen.add(key)
        session.add(
            Vulnerability(
                tenant_id=tenant_id,
                scan_id=scan_id,
                title=draft.title,
                description=draft.description,
                severity=draft.severity,
                cve_id=draft.cve_id,
                cvss_score=draft.cvss_score,
                vulnerability_metadata=draft.metadata,
            )
        )
        created += 1

    await session.flush()
    return UpsertVulnerabilitiesResult(created=created, updated=0, skipped=skipped)
