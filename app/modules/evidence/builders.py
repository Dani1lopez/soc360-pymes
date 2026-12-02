"""Evidence payload builders read under RLS, one per trigger event (F04).

Each builder returns exactly the ``event_data`` its collector reads, or ``None``
when the source row is missing or not in the state that earns evidence. Builders
never write; the caller decides the RLS context and the transaction.
"""

from __future__ import annotations

import uuid
from collections.abc import Awaitable, Callable, Sequence
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.assets.models import Asset
from app.modules.assets.ownership.models import AssetOwnershipDeclaration
from app.modules.email_posture.models import EmailPostureCheck
from app.modules.evidence.collectors._common import parse_observed_at
from app.modules.scans.models import Scan
from app.modules.threat_intel.models import EpssScore, KevEntry
from app.modules.vulnerabilities.models import Vulnerability

EventData = dict[str, Any]
EventBuilder = Callable[[AsyncSession, uuid.UUID, dict[str, str]], Awaitable[EventData | None]]

_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)


def _as_utc(moment: datetime) -> datetime:
    return moment.replace(tzinfo=UTC) if moment.tzinfo is None else moment.astimezone(UTC)


def _iso(moment: datetime) -> str:
    return _as_utc(moment).isoformat().replace("+00:00", "Z")


def _micro_version(moment: datetime) -> int:
    """Microseconds since the epoch: distinct per change, stable on replay."""
    return (_as_utc(moment) - _EPOCH) // timedelta(microseconds=1)


def _check_status(results: dict[str, Any], section: str) -> str:
    value = results.get(section)
    status = value.get("status") if isinstance(value, dict) else None
    return str(status) if status else "unknown"


async def build_ownership_verified(
    session: AsyncSession, tenant_id: uuid.UUID, refs: dict[str, str]
) -> EventData | None:
    declaration = (
        await session.execute(
            select(AssetOwnershipDeclaration).where(
                AssetOwnershipDeclaration.id == uuid.UUID(refs["declaration_id"]),
                AssetOwnershipDeclaration.tenant_id == tenant_id,
            )
        )
    ).scalar_one_or_none()
    if declaration is None or declaration.status != "verified":
        return None
    if declaration.verified_at is None:
        return None
    verified_at = _as_utc(declaration.verified_at)
    return {
        "tenant_id": str(tenant_id),
        "asset_id": str(declaration.asset_id),
        "domain": declaration.declared_value,
        "method": declaration.method,
        "verified_at": _iso(verified_at),
        "version": _micro_version(verified_at),
    }


async def build_scan_completed(
    session: AsyncSession, tenant_id: uuid.UUID, refs: dict[str, str]
) -> EventData | None:
    row = (
        await session.execute(
            select(Scan, Asset.value)
            .join(
                Asset,
                and_(Asset.id == Scan.asset_id, Asset.tenant_id == Scan.tenant_id),
            )
            .where(Scan.id == uuid.UUID(refs["scan_id"]), Scan.tenant_id == tenant_id)
        )
    ).one_or_none()
    if row is None:
        return None
    scan, target = row
    if scan.status != "completed" or scan.completed_at is None:
        return None
    findings_count = (
        await session.execute(
            select(func.count())
            .select_from(Vulnerability)
            .where(Vulnerability.scan_id == scan.id, Vulnerability.tenant_id == tenant_id)
        )
    ).scalar_one()
    return {
        "tenant_id": str(tenant_id),
        "scan_id": str(scan.id),
        "asset_id": str(scan.asset_id),
        "target": target,
        "profile": scan.scan_type,
        "findings_count": int(findings_count),
        "completed_at": _iso(scan.completed_at),
        "version": 1,
    }


async def build_vulnerability_status_changed(
    session: AsyncSession, tenant_id: uuid.UUID, refs: dict[str, str]
) -> EventData | None:
    row = (
        await session.execute(
            select(Vulnerability, Scan.asset_id, Asset.value)
            .join(
                Scan,
                and_(Scan.id == Vulnerability.scan_id, Scan.tenant_id == Vulnerability.tenant_id),
            )
            .join(
                Asset,
                and_(Asset.id == Scan.asset_id, Asset.tenant_id == Scan.tenant_id),
            )
            .where(
                Vulnerability.id == uuid.UUID(refs["vulnerability_id"]),
                Vulnerability.tenant_id == tenant_id,
            )
        )
    ).one_or_none()
    if row is None:
        return None
    vulnerability, asset_id, subject = row
    changed_at = _as_utc(parse_observed_at(refs["changed_at"]))
    return {
        "tenant_id": str(tenant_id),
        "vulnerability_id": str(vulnerability.id),
        "asset_id": str(asset_id),
        "subject": subject,
        "cve_id": vulnerability.cve_id or "",
        "old_status": refs["old_status"],
        "new_status": refs["new_status"],
        "severity": vulnerability.severity,
        "changed_at": _iso(changed_at),
        "version": _micro_version(changed_at),
    }


async def build_email_posture_checked(
    session: AsyncSession, tenant_id: uuid.UUID, refs: dict[str, str]
) -> EventData | None:
    row = (
        await session.execute(
            select(EmailPostureCheck, Asset.value)
            .join(
                Asset,
                and_(
                    Asset.id == EmailPostureCheck.asset_id,
                    Asset.tenant_id == EmailPostureCheck.tenant_id,
                ),
            )
            .where(
                EmailPostureCheck.id == uuid.UUID(refs["check_id"]),
                EmailPostureCheck.tenant_id == tenant_id,
            )
        )
    ).one_or_none()
    if row is None:
        return None
    check, domain = row
    results: dict[str, Any] = check.results or {}
    return {
        "tenant_id": str(tenant_id),
        "check_id": str(check.id),
        "asset_id": str(check.asset_id),
        "domain": domain,
        "spf_status": _check_status(results, "spf"),
        "dkim_status": _check_status(results, "dkim"),
        "dmarc_status": _check_status(results, "dmarc"),
        "mta_sts_status": _check_status(results, "mta_sts"),
        "overall": check.overall,
        "checked_at": _iso(check.checked_at),
        "version": 1,
    }


BUILDER_BY_EVENT: dict[str, EventBuilder] = {
    "ownership.verified": build_ownership_verified,
    "scan.completed": build_scan_completed,
    "vulnerability.status_changed": build_vulnerability_status_changed,
    "email_posture.checked": build_email_posture_checked,
}


async def find_kev_exposures(
    session: AsyncSession, cve_ids: Sequence[str]
) -> list[EventData]:
    """Open vulnerabilities whose normalized CVE is an active KEV entry.

    Must run under the superadmin RLS context: it spans tenants by design.
    """
    wanted = sorted({cve.strip().upper() for cve in cve_ids if cve and cve.strip()})
    if not wanted:
        return []
    norm_cve = func.upper(func.trim(Vulnerability.cve_id))
    rows = (
        await session.execute(
            select(Vulnerability, Scan.asset_id, Asset.value, EpssScore.percentile)
            .join(
                Scan,
                and_(Scan.id == Vulnerability.scan_id, Scan.tenant_id == Vulnerability.tenant_id),
            )
            .join(
                Asset,
                and_(Asset.id == Scan.asset_id, Asset.tenant_id == Scan.tenant_id),
            )
            .join(
                KevEntry,
                and_(norm_cve == KevEntry.cve_id, KevEntry.is_active.is_(True)),
            )
            .outerjoin(EpssScore, norm_cve == EpssScore.cve_id)
            .where(norm_cve.in_(wanted), Vulnerability.status == "open")
            .order_by(Vulnerability.id)
        )
    ).all()
    observed_at = datetime.now(UTC)
    exposures: list[EventData] = []
    for vulnerability, asset_id, subject, percentile in rows:
        exposures.append(
            {
                "tenant_id": str(vulnerability.tenant_id),
                "vulnerability_id": str(vulnerability.id),
                "asset_id": str(asset_id),
                "subject": subject,
                "cve_id": (vulnerability.cve_id or "").strip().upper(),
                "in_kev": True,
                "epss_percentile_bps": int(percentile * 10000) if percentile is not None else 0,
                "observed_at": _iso(observed_at),
                "version": 1,
            }
        )
    return exposures
