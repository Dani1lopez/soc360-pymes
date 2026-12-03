"""Integration tests for GET /api/v1/audit-events (F01 T6)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from uuid import UUID

import pytest
from httpx import AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import set_tenant_context
from app.modules.audit.service import AuditActor, record_audit_event
from tests.conftest import ADMIN_A_ID, ADMIN_B_ID, TENANT_A_ID, TENANT_B_ID

pytestmark = pytest.mark.integration


async def test_audit_endpoint_forbids_viewer_and_analyst(
    client: AsyncClient, viewer_a_token: str, analyst_a_token: str
) -> None:
    r_viewer = await client.get(
        "/api/v1/audit-events",
        headers={"Authorization": f"Bearer {viewer_a_token}"},
    )
    assert r_viewer.status_code == 403

    r_analyst = await client.get(
        "/api/v1/audit-events",
        headers={"Authorization": f"Bearer {analyst_a_token}"},
    )
    assert r_analyst.status_code == 403


async def test_audit_endpoint_cursor_pagination_and_filters(
    client: AsyncClient,
    db_session: AsyncSession,
    admin_a_token: str,
    seed_data,
) -> None:
    await set_tenant_context(db_session, UUID(TENANT_A_ID), is_superadmin=False)
    actor = AuditActor(
        actor_type="user", user_id=UUID(ADMIN_A_ID), tenant_id=UUID(TENANT_A_ID)
    )
    created_ids: list[str] = []
    for idx in range(5):
        ev = await record_audit_event(
            db_session,
            action="scan.created" if idx % 2 == 0 else "user.role_changed",
            target_type="scan" if idx % 2 == 0 else "user",
            target_id=f"target-{idx}",
            actor=actor,
            metadata={"idx": idx},
            tenant_id=UUID(TENANT_A_ID),
        )
        created_ids.append(str(ev.id))
    await db_session.commit()

    # Cursor pagination with limit=2
    seen_ids: list[str] = []
    cursor: str | None = None
    pages = 0
    while True:
        params: dict[str, str | int] = {"limit": 2, "action": "scan.created"}
        if cursor is not None:
            params["cursor"] = cursor
        resp = await client.get(
            "/api/v1/audit-events",
            params=params,
            headers={"Authorization": f"Bearer {admin_a_token}"},
        )
        assert resp.status_code == 200
        body = resp.json()
        pages += 1
        for item in body["items"]:
            assert item["action"] == "scan.created"
            assert item["target_type"] == "scan"
            seen_ids.append(item["id"])
        if not body["has_more"]:
            assert body["next_cursor"] is None
            break
        assert body["next_cursor"] is not None
        cursor = body["next_cursor"]
        assert pages < 10

    assert len(seen_ids) == len(set(seen_ids))
    assert len(seen_ids) >= 3

    # Filter by target_type and date range
    now = datetime.now(timezone.utc)
    r_filtered = await client.get(
        "/api/v1/audit-events",
        params={
            "target_type": "user",
            "from_dt": (now - timedelta(hours=1)).isoformat(),
            "to_dt": (now + timedelta(hours=1)).isoformat(),
        },
        headers={"Authorization": f"Bearer {admin_a_token}"},
    )
    assert r_filtered.status_code == 200
    items = r_filtered.json()["items"]
    assert len(items) >= 2
    assert all(item["target_type"] == "user" for item in items)

    # Invalid cursor -> 400
    r_bad = await client.get(
        "/api/v1/audit-events",
        params={"cursor": "not-a-valid-cursor"},
        headers={"Authorization": f"Bearer {admin_a_token}"},
    )
    assert r_bad.status_code == 400


async def test_audit_endpoint_tenant_isolation_and_superadmin_visibility(
    client: AsyncClient,
    db_session: AsyncSession,
    admin_a_token: str,
    admin_b_token: str,
    superadmin_token: str,
    seed_data,
) -> None:
    await set_tenant_context(db_session, UUID(TENANT_A_ID), is_superadmin=False)
    ev_a = await record_audit_event(
        db_session,
        action="scan.created",
        target_type="scan",
        target_id="tenant-a-only",
        actor=AuditActor(
            actor_type="user", user_id=UUID(ADMIN_A_ID), tenant_id=UUID(TENANT_A_ID)
        ),
        metadata={},
        tenant_id=UUID(TENANT_A_ID),
    )
    await set_tenant_context(db_session, UUID(TENANT_B_ID), is_superadmin=False)
    ev_b = await record_audit_event(
        db_session,
        action="scan.created",
        target_type="scan",
        target_id="tenant-b-only",
        actor=AuditActor(
            actor_type="user", user_id=UUID(ADMIN_B_ID), tenant_id=UUID(TENANT_B_ID)
        ),
        metadata={},
        tenant_id=UUID(TENANT_B_ID),
    )
    await set_tenant_context(db_session, None, is_superadmin=True)
    ev_sys = await record_audit_event(
        db_session,
        action="auth.login_failed",
        target_type="auth",
        target_id="sys-only",
        actor=AuditActor(actor_type="system"),
        metadata={"email_hash": "c" * 64},
        tenant_id=None,
    )
    await db_session.commit()

    r_b = await client.get(
        "/api/v1/audit-events",
        headers={"Authorization": f"Bearer {admin_b_token}"},
    )
    assert r_b.status_code == 200
    b_ids = {item["id"] for item in r_b.json()["items"]}
    assert str(ev_b.id) in b_ids
    assert str(ev_a.id) not in b_ids
    assert str(ev_sys.id) not in b_ids

    r_super = await client.get(
        "/api/v1/audit-events",
        headers={"Authorization": f"Bearer {superadmin_token}"},
    )
    assert r_super.status_code == 200
    super_ids = {item["id"] for item in r_super.json()["items"]}
    assert str(ev_a.id) in super_ids
    assert str(ev_b.id) in super_ids
    assert str(ev_sys.id) in super_ids


async def test_audit_events_indexes_exist_for_explain(
    db_session: AsyncSession, seed_data
) -> None:
    rows = (
        await db_session.execute(
            text(
                "SELECT indexname FROM pg_indexes "
                "WHERE schemaname = 'public' AND tablename = 'audit_events'"
            )
        )
    ).scalars().all()
    assert "ix_audit_events_tenant_created_at" in rows
    assert "ix_audit_events_tenant_action_created_at" in rows


async def test_audit_endpoint_returns_provider_actor_type(
    client: AsyncClient,
    db_session: AsyncSession,
    admin_a_token: str,
    seed_data,
) -> None:
    await set_tenant_context(db_session, UUID(TENANT_A_ID), is_superadmin=False)
    ev = await record_audit_event(
        db_session,
        action="delegation.acted",
        target_type="scan",
        target_id="provider-scan-1",
        actor=AuditActor(
            actor_type="provider",
            user_id=UUID(ADMIN_A_ID),
            tenant_id=UUID(TENANT_A_ID),
        ),
        metadata={"delegated": True},
        tenant_id=UUID(TENANT_A_ID),
    )
    await db_session.commit()

    resp = await client.get(
        "/api/v1/audit-events",
        params={"action": "delegation.acted"},
        headers={"Authorization": f"Bearer {admin_a_token}"},
    )
    assert resp.status_code == 200
    items = resp.json()["items"]
    matched = [item for item in items if item["id"] == str(ev.id)]
    assert len(matched) == 1
    assert matched[0]["actor_type"] == "provider"
