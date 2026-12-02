"""Dual-tenant audit, daily share.viewed, immediate revocation, and RBAC tests (F06 slice c)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from httpx import AsyncClient
from sqlalchemy import and_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import set_tenant_context
from app.core.security import hash_password
from app.modules.audit.models import AuditEvent
from app.modules.sharing.models import SharedProfileItem
from app.modules.users.models import User
from tests.conftest import TENANT_A_ID, TENANT_B_ID

pytestmark = pytest.mark.integration

VIEWER_B_ID = uuid.UUID("77777777-7777-7777-7777-777777777777")


async def _viewer_b_headers(client: AsyncClient, db_session: AsyncSession) -> dict[str, str]:
    await set_tenant_context(db_session, uuid.UUID(TENANT_B_ID), is_superadmin=False)
    viewer_b = User(
        id=VIEWER_B_ID,
        tenant_id=uuid.UUID(TENANT_B_ID),
        email="viewer-b-f06@beta.test",
        hashed_password=hash_password("ViewerB_Pass123!"),
        full_name="Viewer B",
        role="viewer",
        is_active=True,
        is_superadmin=False,
    )
    db_session.add(viewer_b)
    await db_session.commit()
    login_resp = await client.post(
        "/api/v1/auth/login",
        json={"email": "viewer-b-f06@beta.test", "password": "ViewerB_Pass123!"},
    )
    assert login_resp.status_code == 200
    return {"Authorization": f"Bearer {login_resp.json()['access_token']}"}


async def test_dual_tenant_audit_and_share_viewed_aggregation(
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
    assert inv.status_code == 201
    rel_id = (
        await client.post(
            "/api/v1/sharing/invitations/accept",
            json={"token": inv.json()["token"]},
            headers=admin_b_headers,
        )
    ).json()["id"]

    now = datetime.now(UTC)
    await set_tenant_context(db_session, uuid.UUID(TENANT_A_ID), is_superadmin=False)
    db_session.add(
        SharedProfileItem(
            supplier_tenant_id=uuid.UUID(TENANT_A_ID),
            scope="email_posture",
            summary={"dmarc": "reject"},
            observed_at=now,
            valid_until=now + timedelta(days=30),
        )
    )
    await db_session.flush()

    grant_id = (
        await client.post(
            f"/api/v1/sharing/relationships/{rel_id}/grants",
            json={"scopes": ["email_posture"]},
            headers=admin_a_headers,
        )
    ).json()["id"]

    # Two customer reads -> daily_count increments 1 -> 2 in supplier's audit_events
    assert (await client.get(f"/api/v1/suppliers/{rel_id}/profile", headers=admin_b_headers)).status_code == 200
    assert (await client.get(f"/api/v1/suppliers/{rel_id}/profile", headers=admin_b_headers)).status_code == 200

    # Revoke grant and relationship
    assert (await client.post(f"/api/v1/sharing/grants/{grant_id}/revoke", headers=admin_a_headers)).status_code == 200
    assert (await client.post(f"/api/v1/sharing/relationships/{rel_id}/revoke", headers=admin_b_headers)).status_code == 200

    # Immediate effect: next profile read returns 404
    assert (await client.get(f"/api/v1/suppliers/{rel_id}/profile", headers=admin_b_headers)).status_code == 404

    # Verify dual-tenant audit events in BOTH A and B
    for tid in (TENANT_A_ID, TENANT_B_ID):
        await set_tenant_context(db_session, uuid.UUID(tid), is_superadmin=False)
        actions = set(
            (
                await db_session.execute(
                    select(AuditEvent.action).where(AuditEvent.tenant_id == uuid.UUID(tid))
                )
            ).scalars().all()
        )
        assert {
            "sharing.invitation_accepted",
            "sharing.grant_created",
            "sharing.grant_revoked",
            "sharing.relationship_revoked",
        }.issubset(actions)

    # Verify share.viewed daily counter in supplier tenant A
    await set_tenant_context(db_session, uuid.UUID(TENANT_A_ID), is_superadmin=False)
    viewed_events = (
        await db_session.execute(
            select(AuditEvent)
            .where(
                and_(
                    AuditEvent.tenant_id == uuid.UUID(TENANT_A_ID),
                    AuditEvent.action == "share.viewed",
                )
            )
            .order_by(AuditEvent.created_at.asc())
        )
    ).scalars().all()
    assert len(viewed_events) == 2
    assert all(e.actor_type == "share_grantee" for e in viewed_events)
    assert {e.event_metadata["daily_count"] for e in viewed_events} == {1, 2}


async def test_rbac_viewer_can_read_profile_but_cannot_mutate(
    client: AsyncClient,
    db_session: AsyncSession,
    admin_a_headers: dict[str, str],
    viewer_a_headers: dict[str, str],
    admin_b_headers: dict[str, str],
    seed_data,
) -> None:
    viewer_b_headers = await _viewer_b_headers(client, db_session)

    # Viewer A cannot create invitation
    assert (
        await client.post(
            "/api/v1/sharing/invitations",
            json={"direction": "as_supplier"},
            headers=viewer_a_headers,
        )
    ).status_code == 403

    inv = await client.post(
        "/api/v1/sharing/invitations",
        json={"direction": "as_supplier"},
        headers=admin_a_headers,
    )
    token = inv.json()["token"]

    # Viewer B cannot accept invitation
    assert (
        await client.post(
            "/api/v1/sharing/invitations/accept",
            json={"token": token},
            headers=viewer_b_headers,
        )
    ).status_code == 403

    rel_id = (
        await client.post(
            "/api/v1/sharing/invitations/accept",
            json={"token": token},
            headers=admin_b_headers,
        )
    ).json()["id"]

    # Viewer A cannot create grant
    assert (
        await client.post(
            f"/api/v1/sharing/relationships/{rel_id}/grants",
            json={"scopes": ["email_posture"]},
            headers=viewer_a_headers,
        )
    ).status_code == 403

    # Viewer B CAN list relationships and read supplier profile
    assert (await client.get("/api/v1/sharing/relationships", headers=viewer_b_headers)).status_code == 200
    assert (await client.get(f"/api/v1/suppliers/{rel_id}/profile", headers=viewer_b_headers)).status_code == 200
