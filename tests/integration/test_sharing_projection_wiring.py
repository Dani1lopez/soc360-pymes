"""End-to-end wiring tests for F06 sharing projection (#72).

Verifies that:
1. Recording evidence via the real Celery entry point (`run_evidence_collection`)
   populates `SharedProfileItem` so a customer reading `GET /api/v1/suppliers/{rel}/profile`
   via HTTP with a normal tenant user sees the summarized data.
2. `asset.deleted` recalculates `scan_activity.findings_count` from the database
   rather than trusting an absent `remaining_findings` event field.
"""

from __future__ import annotations

import base64
from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import (
    Encoding,
    NoEncryption,
    PrivateFormat,
)
from httpx import AsyncClient
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import set_tenant_context
from app.modules.email_posture.models import EmailPostureCheck
from app.modules.evidence import tasks as evidence_tasks
from app.modules.evidence.keys import SigningKeyProvider
from app.modules.evidence.service import EvidenceService
from app.modules.scans.models import Scan
from app.modules.sharing.projection import dispatch_sharing_projection_event
from app.modules.vulnerabilities.models import Vulnerability
from tests.conftest import TENANT_A_ID
from tests.helpers.seed import declare_ownership, seed_asset, seed_scan

pytestmark = pytest.mark.integration

TENANT_A = UUID(TENANT_A_ID)


def _test_evidence_service() -> EvidenceService:
    priv = Ed25519PrivateKey.generate()
    priv_b64 = base64.b64encode(
        priv.private_bytes(Encoding.Raw, PrivateFormat.Raw, NoEncryption())
    ).decode("ascii")
    return EvidenceService(
        SigningKeyProvider.from_base64(key_id="sharing-wiring-key-1", private_key_b64=priv_b64)
    )


def _session_factory(db_session: AsyncSession):
    def make() -> AsyncSession:
        return AsyncSession(
            bind=db_session.bind,
            expire_on_commit=False,
            join_transaction_mode="create_savepoint",
        )

    return make


async def test_evidence_collection_populates_shared_profile_for_customer_http(
    client: AsyncClient,
    db_session: AsyncSession,
    admin_a_headers: dict[str, str],
    admin_b_headers: dict[str, str],
    seed_data,
) -> None:
    # 1. Supplier A has a verified domain and an email posture check row.
    await set_tenant_context(db_session, None, is_superadmin=True)
    asset_id = await seed_asset(db_session, "supplier-a.example", asset_type="domain")
    await declare_ownership(db_session, asset_id)
    check = EmailPostureCheck(
        tenant_id=TENANT_A,
        asset_id=UUID(asset_id),
        overall="protected",
        results={
            "spf": {"status": "pass"},
            "dkim": {"status": "pass"},
            "dmarc": {"status": "pass", "policy": "reject"},
        },
        checked_at=datetime.now(UTC),
    )
    db_session.add(check)
    await db_session.flush()

    # 2. Run the real Celery evidence collection entry point (no manual SharedProfileItem insert).
    service = _test_evidence_service()
    factory = _session_factory(db_session)
    await evidence_tasks._ensure_key_registered(factory, service)
    record = await evidence_tasks.run_evidence_collection(
        "email_posture.checked",
        str(TENANT_A),
        {"check_id": str(check.id)},
        session_factory=factory,
        service=service,
    )
    assert record is not None

    # 3. Supplier A invites Customer B and grants `email_posture`.
    inv_resp = await client.post(
        "/api/v1/sharing/invitations",
        json={"direction": "as_supplier"},
        headers=admin_a_headers,
    )
    assert inv_resp.status_code == 201
    acc_resp = await client.post(
        "/api/v1/sharing/invitations/accept",
        json={"token": inv_resp.json()["token"]},
        headers=admin_b_headers,
    )
    assert acc_resp.status_code == 200
    rel_id = acc_resp.json()["id"]

    grant_resp = await client.post(
        f"/api/v1/sharing/relationships/{rel_id}/grants",
        json={"scopes": ["email_posture"]},
        headers=admin_a_headers,
    )
    assert grant_resp.status_code == 201

    # 4. Customer B reads GET /api/v1/suppliers/{rel}/profile via HTTP (normal tenant user).
    profile_resp = await client.get(
        f"/api/v1/suppliers/{rel_id}/profile",
        headers=admin_b_headers,
    )
    assert profile_resp.status_code == 200
    items = profile_resp.json()["items"]
    assert len(items) == 1
    assert items[0]["scope"] == "email_posture"
    assert items[0]["summary"]["dmarc"] == "pass"
    assert items[0]["summary"]["spf"] == "pass"


async def test_asset_deleted_computes_remaining_findings_from_db(
    db_session: AsyncSession,
    seed_data,
) -> None:
    await set_tenant_context(db_session, None, is_superadmin=True)
    asset_id = await seed_asset(db_session, "remaining.example", asset_type="domain")
    await declare_ownership(db_session, asset_id)
    scan = await seed_scan(
        db_session,
        asset_id=asset_id,
        name=f"scan-{uuid4().hex[:8]}",
        scan_type="vulnerability",
        status="completed",
    )
    await db_session.execute(
        update(Scan).where(Scan.id == scan.id).values(completed_at=datetime.now(UTC))
    )
    for idx in range(2):
        db_session.add(
            Vulnerability(
                tenant_id=TENANT_A,
                scan_id=scan.id,
                title=f"Finding {idx}",
                severity="high",
                status="open",
                cve_id=f"CVE-2025-100{idx}",
            )
        )
    await db_session.flush()

    service = _test_evidence_service()
    factory = _session_factory(db_session)
    await evidence_tasks._ensure_key_registered(factory, service)
    record = await evidence_tasks.run_evidence_collection(
        "scan.completed",
        str(TENANT_A),
        {"scan_id": str(scan.id)},
        session_factory=factory,
        service=service,
    )
    assert record is not None

    # Dispatch asset.deleted WITHOUT remaining_findings (matches AssetDeletedEvent schema).
    updated = await dispatch_sharing_projection_event(
        session_factory=factory,
        event_type="asset.deleted",
        event_data={"tenant_id": str(TENANT_A), "asset_id": str(uuid4())},
    )
    assert updated is not None
    assert updated.scope == "scan_activity"
    assert updated.summary["findings_count"] == 2


async def test_list_relationships_filters_by_role(
    client: AsyncClient,
    db_session: AsyncSession,
    admin_a_headers: dict[str, str],
    admin_b_headers: dict[str, str],
    seed_data,
) -> None:
    """GET /sharing/relationships?role=supplier|customer filters strictly by role (#75)."""
    # A supplies B (A is supplier, B is customer).
    inv_ab = await client.post(
        "/api/v1/sharing/invitations",
        json={"direction": "as_supplier"},
        headers=admin_a_headers,
    )
    assert inv_ab.status_code == 201
    acc_ab = await client.post(
        "/api/v1/sharing/invitations/accept",
        json={"token": inv_ab.json()["token"]},
        headers=admin_b_headers,
    )
    assert acc_ab.status_code == 200
    rel_ab_id = acc_ab.json()["id"]

    # B supplies A (A is customer, B is supplier).
    inv_ba = await client.post(
        "/api/v1/sharing/invitations",
        json={"direction": "as_supplier"},
        headers=admin_b_headers,
    )
    assert inv_ba.status_code == 201
    acc_ba = await client.post(
        "/api/v1/sharing/invitations/accept",
        json={"token": inv_ba.json()["token"]},
        headers=admin_a_headers,
    )
    assert acc_ba.status_code == 200
    rel_ba_id = acc_ba.json()["id"]

    as_supplier = await client.get(
        "/api/v1/sharing/relationships",
        params={"role": "supplier"},
        headers=admin_a_headers,
    )
    assert as_supplier.status_code == 200
    assert as_supplier.json()["total"] == 1
    assert [r["id"] for r in as_supplier.json()["items"]] == [rel_ab_id]

    as_customer = await client.get(
        "/api/v1/sharing/relationships",
        params={"role": "customer"},
        headers=admin_a_headers,
    )
    assert as_customer.status_code == 200
    assert as_customer.json()["total"] == 1
    assert [r["id"] for r in as_customer.json()["items"]] == [rel_ba_id]

    all_rels = await client.get(
        "/api/v1/sharing/relationships",
        headers=admin_a_headers,
    )
    assert all_rels.status_code == 200
    assert all_rels.json()["total"] == 2

    invalid = await client.get(
        "/api/v1/sharing/relationships",
        params={"role": "invalid"},
        headers=admin_a_headers,
    )
    assert invalid.status_code == 422


async def test_revoke_relationship_revokes_grants_and_rls_blocks_reactivation(
    client: AsyncClient,
    db_session: AsyncSession,
    admin_a_headers: dict[str, str],
    admin_b_headers: dict[str, str],
    seed_data,
) -> None:
    """#74 pt 2: revoking relationship revokes grants and RLS blocks UPDATE status='active'."""
    from sqlalchemy import select, text
    from sqlalchemy.exc import ProgrammingError

    from app.modules.sharing.models import ShareGrant
    from tests.conftest import TENANT_B_ID

    inv = await client.post(
        "/api/v1/sharing/invitations",
        json={"direction": "as_supplier"},
        headers=admin_a_headers,
    )
    assert inv.status_code == 201
    acc = await client.post(
        "/api/v1/sharing/invitations/accept",
        json={"token": inv.json()["token"]},
        headers=admin_b_headers,
    )
    assert acc.status_code == 200
    rel_id = acc.json()["id"]

    grant = await client.post(
        f"/api/v1/sharing/relationships/{rel_id}/grants",
        json={"scopes": ["email_posture"]},
        headers=admin_a_headers,
    )
    assert grant.status_code == 201
    grant_id = UUID(grant.json()["id"])

    # Customer B revokes the relationship -> active grant must also be revoked.
    rev = await client.post(
        f"/api/v1/sharing/relationships/{rel_id}/revoke",
        headers=admin_b_headers,
    )
    assert rev.status_code == 200

    await set_tenant_context(db_session, None, is_superadmin=True)
    grant_row = (
        await db_session.execute(select(ShareGrant).where(ShareGrant.id == grant_id))
    ).scalar_one()
    assert grant_row.revoked_at is not None

    # Under Customer B's RLS context, trying to re-activate the relationship must fail.
    await set_tenant_context(db_session, UUID(TENANT_B_ID), is_superadmin=False)
    with pytest.raises(ProgrammingError):
        await db_session.execute(
            text("UPDATE tenant_relationships SET status = 'active' WHERE id = :rid"),
            {"rid": rel_id},
        )
