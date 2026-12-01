"""Shared database seeding helpers for API and integration tests.

Every helper inserts rows directly through the ORM so tests can build state
without going through the API's forced defaults.  The superadmin context is
enabled first, which bypasses RLS for the remainder of the caller's session.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from sqlalchemy import delete, select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import set_tenant_context
from app.modules.assets.models import Asset
from app.modules.assets.ownership.models import AssetOwnershipDeclaration
from app.modules.scans.models import Scan
from app.modules.tenants.models import Tenant
from tests.conftest import TENANT_A_ID


async def set_superadmin_context(db_session: AsyncSession) -> None:
    """Bypass RLS for the remainder of the test's outer transaction."""
    await set_tenant_context(db_session, None, True)


async def seed_asset(
    db_session: AsyncSession,
    value: str,
    tenant_id: str = TENANT_A_ID,
    asset_type: str = "ip",
) -> str:
    """Insert one asset directly; return its id as a string."""
    await set_superadmin_context(db_session)
    asset = Asset(tenant_id=UUID(tenant_id), asset_type=asset_type, value=value)
    db_session.add(asset)
    await db_session.flush()
    await db_session.commit()
    return str(asset.id)


async def declare_ownership(
    db_session: AsyncSession,
    asset_id: str,
    *,
    tenant_id: str = TENANT_A_ID,
    status: str = "verified",
) -> str:
    """Insert one ownership declaration directly; return its id as a string.

    H2: dispatching a scan requires a verified declaration for its asset.
    """
    await set_superadmin_context(db_session)
    value = await db_session.scalar(
        select(Asset.value).where(Asset.id == UUID(asset_id))
    )
    declaration = AssetOwnershipDeclaration(
        tenant_id=UUID(tenant_id),
        asset_id=UUID(asset_id),
        declared_value=value,
        method="declaration",
        token="seed-token",
        status=status,
        verified_at=datetime.now(timezone.utc) if status == "verified" else None,
    )
    db_session.add(declaration)
    await db_session.flush()
    await db_session.commit()
    return str(declaration.id)


async def seed_scan(
    db_session: AsyncSession,
    *,
    asset_id: str,
    name: str,
    tenant_id: str = TENANT_A_ID,
    scan_type: str = "discovery",
    config: dict[str, Any] | None = None,
    status: str = "pending",
    scan_id: UUID | None = None,
    created_at: datetime | None = None,
) -> Scan:
    """Insert one scan row directly, bypassing the API's forced defaults."""
    await set_superadmin_context(db_session)
    scan = Scan(
        tenant_id=UUID(tenant_id),
        asset_id=UUID(asset_id),
        name=name,
        scan_type=scan_type,
        status=status,
        config=config if config is not None else {"host_discovery": True},
        started_at=None,
        completed_at=None,
    )
    if scan_id is not None:
        scan.id = scan_id
    if created_at is not None:
        scan.created_at = created_at
    db_session.add(scan)
    await db_session.flush()
    await db_session.commit()
    return scan


async def enable_superadmin(session) -> None:
    await session.execute(text("SET LOCAL app.is_superadmin = 'true'"))


async def seed_pending_scan(db_session, *, dispatched: bool = True) -> Scan:
    """Insert a fresh asset + pending scan in the savepoint transaction."""
    await enable_superadmin(db_session)
    asset = Asset(
        id=uuid.uuid4(),
        tenant_id=UUID(TENANT_A_ID),
        value=f"state-machine-{uuid.uuid4().hex[:12]}",
        asset_type="hostname",
    )
    db_session.add(asset)
    await db_session.flush()
    scan = Scan(
        id=uuid.uuid4(),
        tenant_id=UUID(TENANT_A_ID),
        asset_id=asset.id,
        name=f"state-machine-{uuid.uuid4().hex[:12]}",
        scan_type="discovery",
        status="pending",
        # Omitted (not None) when undispatched so the column default applies.
        **({"dispatched_at": datetime.now(timezone.utc)} if dispatched else {}),
    )
    db_session.add(scan)
    await db_session.flush()
    return scan


async def seed_committed_scan(
    make_session, *, status: str
) -> tuple[uuid.UUID, uuid.UUID]:
    """Commit tenant + asset + scan + ownership declaration; return (scan, asset).

    The verified declaration is part of the seed because H2-T5 makes it a
    precondition for the executor to run at all.
    """
    session = make_session()
    try:
        await enable_superadmin(session)
        # Idempotent: the tenant may already be committed by a previous test.
        await session.execute(
            pg_insert(Tenant)
            .values(
                id=UUID(TENANT_A_ID),
                name="Empresa Alpha",
                slug="empresa-alpha",
                plan="starter",
                is_active=True,
                max_assets=50,
            )
            .on_conflict_do_nothing(index_elements=["id"])
        )
        asset = Asset(
            id=uuid.uuid4(),
            tenant_id=UUID(TENANT_A_ID),
            value=f"state-race-{uuid.uuid4().hex[:12]}",
            asset_type="hostname",
        )
        session.add(asset)
        await session.flush()
        scan = Scan(
            id=uuid.uuid4(),
            tenant_id=UUID(TENANT_A_ID),
            asset_id=asset.id,
            name=f"state-race-{uuid.uuid4().hex[:12]}",
            scan_type="discovery",
            status=status,
            dispatched_at=datetime.now(timezone.utc),
            started_at=(datetime.now(timezone.utc) if status != "pending" else None),
        )
        session.add(scan)
        await session.flush()
        session.add(
            AssetOwnershipDeclaration(
                tenant_id=UUID(TENANT_A_ID),
                asset_id=asset.id,
                declared_value=asset.value,
                method="declaration",
                token=f"state-race-{uuid.uuid4().hex[:12]}",
                status="verified",
                verified_at=datetime.now(timezone.utc),
            )
        )
        await session.flush()
        await session.commit()
        return scan.id, asset.id
    finally:
        await session.close()


async def cleanup_committed_scan(
    make_session, scan_id: uuid.UUID, asset_id: uuid.UUID
) -> None:
    session = make_session()
    try:
        await enable_superadmin(session)
        await session.execute(delete(Scan).where(Scan.id == scan_id))
        await session.execute(delete(Asset).where(Asset.id == asset_id))
        await session.commit()
    finally:
        await session.close()


async def seed_vulnerability_scan(
    db_session: AsyncSession,
    *,
    asset_id: str,
    name: str,
    tenant_id: str = TENANT_A_ID,
) -> Scan:
    """Insert one pending vulnerability-type scan (the vulnerabilities API fixture)."""
    return await seed_scan(
        db_session,
        asset_id=asset_id,
        name=name,
        tenant_id=tenant_id,
        scan_type="vulnerability",
        config={"checks": ["ssh-login-bruteforce"]},
    )


async def seed_dispatchable_scan(db, **kwargs):
    tenant = kwargs.get("tenant_id", TENANT_A_ID)
    asset = await seed_asset(db, "192.0.2.123", tenant_id=tenant)
    # H2-T4: a dispatchable scan needs a verified ownership declaration.
    await declare_ownership(db, asset, tenant_id=tenant)
    return await seed_scan(db, asset_id=asset, name="run-test", **kwargs)
