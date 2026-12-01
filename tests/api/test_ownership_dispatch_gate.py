"""H2-T4 / H2-T7: the dispatch gate and how far one declaration reaches.

A scan whose asset has no verified ownership declaration must never become
claimable: the dispatch is the early guarantee, so it must not fix
``dispatched_at`` and must answer a stable error.

A declaration covers exactly the asset value that was declared (decision D4): a
subnet does not cover the hosts inside it, a different subnet needs its own
declaration, and editing the asset value invalidates the declaration it was
made for.
"""

from __future__ import annotations

import pytest
from sqlalchemy import select

from app.core.config import settings
from app.modules.scans.models import Scan
from tests.conftest import TENANT_A_ID
from tests.helpers.seed import (
    declare_ownership,
    seed_asset,
    seed_scan,
    set_superadmin_context,
)

ERROR_DETAIL = "asset ownership is not verified"


@pytest.fixture(autouse=True)
def execution_enabled(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "SCAN_EXECUTION_ENABLED", True)


async def _row(db, scan_id):
    await set_superadmin_context(db)
    return (
        await db.execute(
            select(Scan.status, Scan.dispatched_at).where(Scan.id == scan_id)
        )
    ).one()


async def _declare(db, asset_id: str, *, status: str) -> None:
    await declare_ownership(db, asset_id, status=status)


async def _seed(db) -> tuple[str, Scan]:
    asset_id = await seed_asset(db, "10.0.0.20", tenant_id=TENANT_A_ID)
    scan = await seed_scan(db, asset_id=asset_id, name="ownership-gate")
    return asset_id, scan


async def _scan_for(db, asset_id: str, name: str) -> Scan:
    return await seed_scan(db, asset_id=asset_id, name=name)


@pytest.mark.parametrize("declaration", ["missing", "pending", "revoked", "failed"])
async def test_run_without_a_verified_declaration_is_forbidden(
    tenant_client,
    admin_a_headers,
    db_session,
    dispatcher,
    declaration: str,
) -> None:
    asset_id, scan = await _seed(db_session)
    if declaration != "missing":
        await _declare(db_session, asset_id, status=declaration)

    response = await tenant_client.post(
        f"/api/v1/scans/{scan.id}/run", headers=admin_a_headers
    )

    assert response.status_code == 403, response.text
    assert response.json()["detail"] == ERROR_DETAIL
    assert dispatcher.calls == []
    assert tuple(await _row(db_session, scan.id)) == ("pending", None)


async def test_run_with_a_verified_declaration_dispatches(
    tenant_client, admin_a_headers, db_session, dispatcher
) -> None:
    asset_id, scan = await _seed(db_session)
    await _declare(db_session, asset_id, status="verified")

    response = await tenant_client.post(
        f"/api/v1/scans/{scan.id}/run", headers=admin_a_headers
    )

    assert response.status_code == 202, response.text
    status, dispatched_at = await _row(db_session, scan.id)
    assert status == "pending"
    assert dispatched_at is not None
    assert [call[0] for call in dispatcher.calls] == [scan.id]


async def test_a_hand_declaration_authorizes_a_scan_only_after_approval(
    tenant_client, admin_a_headers, superadmin_headers, db_session, dispatcher
) -> None:
    """S1 (H1): an unapproved declaration never authorizes a scan.

    The gate is unchanged, so the only thing that changes the outcome is the
    superadmin approval turning the pending row into a verified one.
    """
    asset_id, scan = await _seed(db_session)
    declared = await tenant_client.post(
        f"/api/v1/assets/{asset_id}/ownership",
        headers=admin_a_headers,
        json={"method": "declaration"},
    )
    assert declared.status_code == 201, declared.text
    assert declared.json()["status"] == "pending"

    refused = await tenant_client.post(
        f"/api/v1/scans/{scan.id}/run", headers=admin_a_headers
    )

    assert refused.status_code == 403, refused.text
    assert refused.json()["detail"] == ERROR_DETAIL
    assert dispatcher.calls == []
    assert tuple(await _row(db_session, scan.id)) == ("pending", None)

    approved = await tenant_client.post(
        f"/api/v1/assets/{asset_id}/ownership/approve", headers=superadmin_headers
    )
    assert approved.status_code == 200, approved.text
    assert approved.json()["status"] == "verified"

    allowed = await tenant_client.post(
        f"/api/v1/scans/{scan.id}/run", headers=admin_a_headers
    )

    assert allowed.status_code == 202, allowed.text
    assert [call[0] for call in dispatcher.calls] == [scan.id]
    status, dispatched_at = await _row(db_session, scan.id)
    assert status == "pending"
    assert dispatched_at is not None


@pytest.mark.parametrize(
    "asset_type,value",
    [("ip", "10.0.0.5"), ("subnet", "10.0.0.0/24")],
)
async def test_an_internal_asset_can_be_declared_and_dispatched(
    tenant_client, admin_a_headers, db_session, dispatcher, asset_type, value
) -> None:
    """The layer S5 defines for SSH, MySQL and internal ranges: no challenge."""
    asset_id = await seed_asset(
        db_session, value, tenant_id=TENANT_A_ID, asset_type=asset_type
    )
    await declare_ownership(db_session, asset_id, tenant_id=TENANT_A_ID)
    scan = await _scan_for(db_session, asset_id, f"internal-{asset_type}")

    response = await tenant_client.post(
        f"/api/v1/scans/{scan.id}/run", headers=admin_a_headers
    )

    assert response.status_code == 202, response.text


async def test_a_subnet_declaration_does_not_cover_an_interior_host(
    tenant_client, admin_a_headers, db_session, dispatcher
) -> None:
    subnet_id = await seed_asset(db_session, "10.0.0.0/24", tenant_id=TENANT_A_ID)
    host_id = await seed_asset(db_session, "10.0.0.5", tenant_id=TENANT_A_ID)
    await declare_ownership(db_session, subnet_id, tenant_id=TENANT_A_ID)
    scan = await _scan_for(db_session, host_id, "interior-host")

    response = await tenant_client.post(
        f"/api/v1/scans/{scan.id}/run", headers=admin_a_headers
    )

    assert response.status_code == 403, response.text
    assert response.json()["detail"] == ERROR_DETAIL


async def test_a_different_subnet_needs_its_own_declaration(
    tenant_client, admin_a_headers, db_session, dispatcher
) -> None:
    declared_id = await seed_asset(db_session, "10.0.0.0/24", tenant_id=TENANT_A_ID)
    other_id = await seed_asset(db_session, "10.0.1.0/24", tenant_id=TENANT_A_ID)
    await declare_ownership(db_session, declared_id, tenant_id=TENANT_A_ID)
    scan = await _scan_for(db_session, other_id, "other-subnet")

    response = await tenant_client.post(
        f"/api/v1/scans/{scan.id}/run", headers=admin_a_headers
    )

    assert response.status_code == 403, response.text


async def test_editing_the_asset_value_invalidates_the_declaration(
    tenant_client, admin_a_headers, db_session, dispatcher
) -> None:
    """D4: a wider subnet cannot reuse the declaration made for a narrower one."""
    asset_id = await seed_asset(db_session, "10.0.0.0/24", tenant_id=TENANT_A_ID)
    await declare_ownership(db_session, asset_id, tenant_id=TENANT_A_ID)

    widened = await tenant_client.patch(
        f"/api/v1/assets/{asset_id}",
        headers=admin_a_headers,
        json={"type": "subnet", "value": "10.0.0.0/16"},
    )
    assert widened.status_code == 200, widened.text

    scan = await _scan_for(db_session, asset_id, "widened-subnet")
    response = await tenant_client.post(
        f"/api/v1/scans/{scan.id}/run", headers=admin_a_headers
    )

    assert response.status_code == 403, response.text
    assert response.json()["detail"] == ERROR_DETAIL
    assert dispatcher.calls == []
    await set_superadmin_context(db_session)
    assert (
        await db_session.scalar(select(Scan.dispatched_at).where(Scan.id == scan.id))
        is None
    )
