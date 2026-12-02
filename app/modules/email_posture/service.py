"""Service layer for email posture checks, domain listing, and history."""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import Select, false, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.assets.models import Asset
from app.modules.assets.ownership.gate import ensure_scan_authorized, OwnershipRequiredError
from app.modules.assets.ownership.models import AssetOwnershipDeclaration
from app.modules.email_posture.checker import (
    DkimResult,
    DkimSelectorResult,
    DmarcResult,
    DnsResolver,
    EmailPostureReport,
    MtaStsResult,
    MxResult,
    SpfResult,
    check_domain_email_posture,
)
from app.modules.email_posture.guidance import build_guidance
from app.modules.email_posture.models import EmailPostureCheck
from app.modules.evidence.dispatch import enqueue_evidence_event


def _scope_asset_query(stmt: Select[Any], tenant_id: uuid.UUID | None, is_superadmin: bool) -> Select[Any]:
    if is_superadmin:
        return stmt
    if tenant_id is None:
        return stmt.where(false())
    return stmt.where(Asset.tenant_id == tenant_id)


async def _get_visible_asset(
    db: AsyncSession,
    *,
    asset_id: uuid.UUID,
    tenant_id: uuid.UUID | None,
    is_superadmin: bool,
) -> Asset:
    stmt = _scope_asset_query(select(Asset).where(Asset.id == asset_id), tenant_id, is_superadmin)
    asset = (await db.execute(stmt)).scalar_one_or_none()
    if asset is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Asset not found",
        )
    return asset


def report_from_dict(data: dict[str, Any]) -> EmailPostureReport | None:
    """Reconstruct an EmailPostureReport from persisted JSONB results when complete."""
    required = {"domain", "overall", "mx", "spf", "dmarc", "dkim", "mta_sts", "queries_used"}
    if not required.issubset(data.keys()):
        return None
    dkim_raw = data["dkim"]
    dkim_records = [
        DkimSelectorResult(**rec) for rec in dkim_raw.get("records", [])
    ]
    return EmailPostureReport(
        domain=data["domain"],
        overall=data["overall"],
        mx=MxResult(**data["mx"]),
        spf=SpfResult(**data["spf"]),
        dmarc=DmarcResult(**data["dmarc"]),
        dkim=DkimResult(
            status=dkim_raw["status"],
            tested_selectors=dkim_raw.get("tested_selectors", []),
            found_selectors=dkim_raw.get("found_selectors", []),
            records=dkim_records,
        ),
        mta_sts=MtaStsResult(**data["mta_sts"]),
        queries_used=int(data["queries_used"]),
        schema_version=int(data.get("schema_version", 1)),
    )


def guidance_from_results(results: dict[str, Any]) -> list[dict[str, Any]]:
    report = report_from_dict(results)
    if report is None:
        return []
    return build_guidance(report)


async def list_domain_postures(
    db: AsyncSession,
    *,
    tenant_id: uuid.UUID | None,
    is_superadmin: bool,
    limit: int = 20,
    offset: int = 0,
) -> tuple[list[dict[str, Any]], int]:
    """List domain assets with ownership verification flag and latest posture snapshot."""
    base_where = [Asset.asset_type == "domain"]
    count_stmt = _scope_asset_query(
        select(func.count()).select_from(Asset).where(*base_where),
        tenant_id,
        is_superadmin,
    )
    total = int((await db.execute(count_stmt)).scalar_one())

    assets_stmt = _scope_asset_query(
        select(Asset).where(*base_where),
        tenant_id,
        is_superadmin,
    ).order_by(Asset.created_at.desc(), Asset.id.asc()).limit(limit).offset(offset)
    assets: Sequence[Asset] = (await db.execute(assets_stmt)).scalars().all()
    if not assets:
        return [], total

    asset_ids = [a.id for a in assets]

    # Batch verified declarations (no N+1)
    verified_stmt = (
        select(AssetOwnershipDeclaration.asset_id)
        .join(Asset, Asset.id == AssetOwnershipDeclaration.asset_id)
        .where(
            AssetOwnershipDeclaration.asset_id.in_(asset_ids),
            AssetOwnershipDeclaration.status == "verified",
            AssetOwnershipDeclaration.declared_value == Asset.value,
        )
        .distinct()
    )
    verified_ids = set((await db.execute(verified_stmt)).scalars().all())

    # Batch latest check per asset using DISTINCT ON (PostgreSQL)
    latest_stmt = (
        select(EmailPostureCheck)
        .where(EmailPostureCheck.asset_id.in_(asset_ids))
        .distinct(EmailPostureCheck.asset_id)
        .order_by(EmailPostureCheck.asset_id, EmailPostureCheck.checked_at.desc())
    )
    latest_rows = (await db.execute(latest_stmt)).scalars().all()
    latest_by_asset = {row.asset_id: row for row in latest_rows}

    items: list[dict[str, Any]] = []
    for asset in assets:
        latest = latest_by_asset.get(asset.id)
        items.append(
            {
                "asset_id": asset.id,
                "domain": asset.value,
                "verified": asset.id in verified_ids,
                "latest_check_id": latest.id if latest else None,
                "latest_checked_at": latest.checked_at if latest else None,
                "latest_overall": latest.overall if latest else None,
                "latest_results": latest.results if latest else None,
                "latest_guidance": guidance_from_results(latest.results) if latest else [],
            }
        )
    return items, total


async def ensure_checkable_domain(
    db: AsyncSession,
    *,
    asset_id: uuid.UUID,
    tenant_id: uuid.UUID | None,
    is_superadmin: bool,
) -> Asset:
    """Validate that the asset is visible, a domain, and ownership-verified."""
    asset = await _get_visible_asset(
        db, asset_id=asset_id, tenant_id=tenant_id, is_superadmin=is_superadmin
    )
    if asset.asset_type != "domain":
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Email posture checks only apply to domain assets",
        )
    try:
        await ensure_scan_authorized(db, asset_id=asset.id)
    except OwnershipRequiredError as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=exc.reason,
        ) from exc
    return asset


async def run_posture_check(
    db: AsyncSession,
    *,
    asset_id: uuid.UUID,
    tenant_id: uuid.UUID | None,
    is_superadmin: bool,
    selectors: Sequence[str] = (),
    resolver: DnsResolver | None = None,
) -> tuple[EmailPostureCheck, list[dict[str, Any]]]:
    """Run an active DNS email posture check for a verified domain asset and persist it."""
    asset = await ensure_checkable_domain(
        db, asset_id=asset_id, tenant_id=tenant_id, is_superadmin=is_superadmin
    )

    report = await check_domain_email_posture(
        asset.value, selectors=list(selectors), resolver=resolver
    )
    guidance = build_guidance(report)

    row = EmailPostureCheck(
        tenant_id=asset.tenant_id,
        asset_id=asset.id,
        overall=report.overall,
        results=report.to_dict(),
    )
    db.add(row)
    await db.commit()
    await db.refresh(row)
    await enqueue_evidence_event("email_posture.checked", row.tenant_id, {"check_id": str(row.id)})
    return row, guidance


async def list_check_history(
    db: AsyncSession,
    *,
    asset_id: uuid.UUID,
    tenant_id: uuid.UUID | None,
    is_superadmin: bool,
    limit: int = 20,
    offset: int = 0,
) -> tuple[list[EmailPostureCheck], int]:
    """Return paginated historical posture checks for a visible domain asset."""
    asset = await _get_visible_asset(
        db, asset_id=asset_id, tenant_id=tenant_id, is_superadmin=is_superadmin
    )
    count_stmt = (
        select(func.count())
        .select_from(EmailPostureCheck)
        .where(EmailPostureCheck.asset_id == asset.id)
    )
    total = int((await db.execute(count_stmt)).scalar_one())

    rows_stmt = (
        select(EmailPostureCheck)
        .where(EmailPostureCheck.asset_id == asset.id)
        .order_by(EmailPostureCheck.checked_at.desc(), EmailPostureCheck.id.desc())
        .limit(limit)
        .offset(offset)
    )
    rows = list((await db.execute(rows_stmt)).scalars().all())
    return rows, total
