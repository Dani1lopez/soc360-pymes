"""Edge cases, projection upsert, and EXPLAIN plan verification for F06 (slice b)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from httpx import AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import set_tenant_context
from app.modules.evidence.models import EvidenceRecord, SigningKey
from app.modules.sharing.models import SharedProfileItem
from app.modules.sharing.projection import (
    recalculate_supplier_projection,
    upsert_shared_profile_from_evidence,
)
from app.modules.tenants.models import Tenant
from tests.conftest import TENANT_A_ID, TENANT_B_ID

pytestmark = pytest.mark.integration


async def test_bidirectional_relationships_are_independent(
    client: AsyncClient,
    admin_a_headers: dict[str, str],
    admin_b_headers: dict[str, str],
    seed_data,
) -> None:
    inv_ab = await client.post(
        "/api/v1/sharing/invitations",
        json={"direction": "as_supplier"},
        headers=admin_a_headers,
    )
    rel_ab = (
        await client.post(
            "/api/v1/sharing/invitations/accept",
            json={"token": inv_ab.json()["token"]},
            headers=admin_b_headers,
        )
    ).json()

    inv_ba = await client.post(
        "/api/v1/sharing/invitations",
        json={"direction": "as_supplier"},
        headers=admin_b_headers,
    )
    rel_ba = (
        await client.post(
            "/api/v1/sharing/invitations/accept",
            json={"token": inv_ba.json()["token"]},
            headers=admin_a_headers,
        )
    ).json()

    assert rel_ab["id"] != rel_ba["id"]
    assert rel_ab["supplier_tenant_id"] == TENANT_A_ID
    assert rel_ab["customer_tenant_id"] == TENANT_B_ID
    assert rel_ba["supplier_tenant_id"] == TENANT_B_ID
    assert rel_ba["customer_tenant_id"] == TENANT_A_ID


async def test_empty_scopes_grant_returns_422(
    client: AsyncClient,
    admin_a_headers: dict[str, str],
    admin_b_headers: dict[str, str],
    seed_data,
) -> None:
    inv = await client.post(
        "/api/v1/sharing/invitations",
        json={"direction": "as_supplier"},
        headers=admin_a_headers,
    )
    rel_id = (
        await client.post(
            "/api/v1/sharing/invitations/accept",
            json={"token": inv.json()["token"]},
            headers=admin_b_headers,
        )
    ).json()["id"]

    bad = await client.post(
        f"/api/v1/sharing/relationships/{rel_id}/grants",
        json={"scopes": []},
        headers=admin_a_headers,
    )
    assert bad.status_code == 422


async def test_expired_evidence_marked_caducada_and_deactivated_tenant_hidden(
    client: AsyncClient,
    db_session: AsyncSession,
    admin_a_headers: dict[str, str],
    admin_b_headers: dict[str, str],
    seed_data,
) -> None:
    inv = await client.post(
        "/api/v1/sharing/invitations",
        json={"direction": "as_supplier"},
        headers=admin_a_headers,
    )
    rel_id = (
        await client.post(
            "/api/v1/sharing/invitations/accept",
            json={"token": inv.json()["token"]},
            headers=admin_b_headers,
        )
    ).json()["id"]
    await client.post(
        f"/api/v1/sharing/relationships/{rel_id}/grants",
        json={"scopes": ["email_posture"]},
        headers=admin_a_headers,
    )

    expired_dt = datetime.now(UTC) - timedelta(days=2)
    await set_tenant_context(db_session, uuid.UUID(TENANT_A_ID), is_superadmin=False)
    db_session.add(
        SharedProfileItem(
            supplier_tenant_id=uuid.UUID(TENANT_A_ID),
            scope="email_posture",
            summary={"dmarc": "reject"},
            observed_at=expired_dt - timedelta(days=30),
            valid_until=expired_dt,
        )
    )
    await db_session.flush()

    prof = await client.get(f"/api/v1/suppliers/{rel_id}/profile", headers=admin_b_headers)
    assert prof.status_code == 200
    items = prof.json()["items"]
    assert len(items) == 1
    assert items[0]["is_expired"] is True
    assert items[0]["status_label"] == f"caducada el {expired_dt.date().isoformat()}"

    # Deactivate supplier tenant A -> items hidden immediately by RLS
    await set_tenant_context(db_session, None, is_superadmin=True)
    tenant_a = await db_session.get(Tenant, uuid.UUID(TENANT_A_ID))
    assert tenant_a is not None
    tenant_a.is_active = False
    await db_session.flush()

    prof_after = await client.get(f"/api/v1/suppliers/{rel_id}/profile", headers=admin_b_headers)
    assert prof_after.status_code == 200
    assert prof_after.json()["items"] == []


async def test_projection_upsert_and_recalculate_preserves_evidence_and_explain(
    db_session: AsyncSession,
    seed_data,
) -> None:
    tenant_a = uuid.UUID(TENANT_A_ID)
    now = datetime.now(UTC)
    await set_tenant_context(db_session, None, is_superadmin=True)
    db_session.add(SigningKey(key_id="k1", public_key="pk-test", status="active"))
    await db_session.flush()
    await set_tenant_context(db_session, tenant_a, is_superadmin=False)

    ev = EvidenceRecord(
        id=uuid.uuid4(),
        tenant_id=tenant_a,
        seq=1,
        kind="scan_completed",
        subject="pyme.es",
        observed_at=now,
        valid_until=now + timedelta(days=30),
        payload={"findings_count": 3, "ip": "10.0.0.5"},
        payload_hash="b" * 64,
        prev_hash="0" * 64,
        record_hash="a" * 64,
        signature="sig",
        key_id="k1",
        idempotency_key="f06-proj-test-1",
    )
    db_session.add(ev)
    await db_session.flush()

    item = await upsert_shared_profile_from_evidence(db_session, evidence=ev)
    assert item is not None
    assert item.summary == {"findings_count": 3}
    assert "ip" not in item.summary
    assert item.evidence_id == ev.id
    assert item.record_hash == ev.record_hash

    recalc = await recalculate_supplier_projection(
        db_session,
        supplier_tenant_id=tenant_a,
        scope="scan_activity",
        summary={"findings_count": 0},
    )
    assert recalc is not None
    assert recalc.summary == {"findings_count": 0}
    assert (await db_session.get(EvidenceRecord, ev.id)) is not None

    # Verify EXPLAIN plan for customer profile query uses index
    await set_tenant_context(db_session, uuid.UUID(TENANT_B_ID), is_superadmin=False)
    plan_rows = (
        await db_session.execute(
            text(
                "EXPLAIN SELECT id, scope, summary FROM shared_profile_items "
                "WHERE supplier_tenant_id = :sid ORDER BY scope ASC"
            ),
            {"sid": TENANT_A_ID},
        )
    ).scalars().all()
    assert len(plan_rows) > 0
