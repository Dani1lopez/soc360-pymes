"""Integration tests for the append-only audit_events table, RLS, and immutability."""

from __future__ import annotations

from uuid import UUID

import pytest
from sqlalchemy import delete, select, text, update
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import set_tenant_context
from app.modules.audit.models import AuditEvent
from tests.conftest import ADMIN_A_ID, SUPERADMIN_ID, TENANT_A_ID, TENANT_B_ID

pytestmark = pytest.mark.integration


async def test_audit_event_insert_sets_db_timestamp(
    db_session: AsyncSession, seed_data
) -> None:
    await set_tenant_context(db_session, UUID(TENANT_A_ID), is_superadmin=False)
    event = AuditEvent(
        tenant_id=UUID(TENANT_A_ID),
        actor_user_id=UUID(ADMIN_A_ID),
        actor_type="user",
        action="asset.ownership_verified",
        target_type="asset",
        target_id="00000000-0000-0000-0000-000000000001",
        event_metadata={"method": "dns_txt"},
        ip_hash="a" * 64,
    )
    db_session.add(event)
    await db_session.flush()

    assert event.id is not None
    assert event.created_at is not None

    fetched = await db_session.get(AuditEvent, event.id)
    assert fetched is not None
    assert fetched.action == "asset.ownership_verified"
    assert fetched.event_metadata == {"method": "dns_txt"}


async def test_audit_event_update_is_forbidden(
    db_session: AsyncSession, seed_data
) -> None:
    await set_tenant_context(db_session, UUID(TENANT_A_ID), is_superadmin=False)
    event = AuditEvent(
        tenant_id=UUID(TENANT_A_ID),
        actor_user_id=UUID(ADMIN_A_ID),
        actor_type="user",
        action="scan.created",
        target_type="scan",
        target_id="scan-1",
        event_metadata={},
    )
    db_session.add(event)
    await db_session.flush()

    with pytest.raises(DBAPIError):
        async with db_session.begin_nested():
            await db_session.execute(
                update(AuditEvent)
                .where(AuditEvent.id == event.id)
                .values(action="scan.tampered")
            )


async def test_audit_event_delete_is_forbidden(
    db_session: AsyncSession, seed_data
) -> None:
    await set_tenant_context(db_session, UUID(TENANT_A_ID), is_superadmin=False)
    event = AuditEvent(
        tenant_id=UUID(TENANT_A_ID),
        actor_user_id=UUID(ADMIN_A_ID),
        actor_type="user",
        action="scan.created",
        target_type="scan",
        target_id="scan-2",
        event_metadata={},
    )
    db_session.add(event)
    await db_session.flush()

    with pytest.raises(DBAPIError):
        async with db_session.begin_nested():
            await db_session.execute(
                delete(AuditEvent).where(AuditEvent.id == event.id)
            )


async def test_audit_events_tenant_isolation_rls(
    db_session: AsyncSession, seed_data
) -> None:
    await set_tenant_context(db_session, UUID(TENANT_A_ID), is_superadmin=False)
    event_a = AuditEvent(
        tenant_id=UUID(TENANT_A_ID),
        actor_user_id=UUID(ADMIN_A_ID),
        actor_type="user",
        action="user.created",
        target_type="user",
        target_id="user-a",
        event_metadata={},
    )
    db_session.add(event_a)
    await db_session.flush()

    # Tenant B must not see Tenant A's audit events
    await set_tenant_context(db_session, UUID(TENANT_B_ID), is_superadmin=False)
    rows_b = (
        await db_session.execute(
            select(AuditEvent).where(AuditEvent.id == event_a.id)
        )
    ).scalars().all()
    assert rows_b == []

    # Superadmin sees Tenant A's event
    await set_tenant_context(db_session, None, is_superadmin=True)
    rows_super = (
        await db_session.execute(
            select(AuditEvent).where(AuditEvent.id == event_a.id)
        )
    ).scalars().all()
    assert len(rows_super) == 1


async def test_audit_event_null_tenant_visible_only_to_superadmin(
    db_session: AsyncSession, seed_data
) -> None:
    await set_tenant_context(db_session, None, is_superadmin=True)
    sys_event = AuditEvent(
        tenant_id=None,
        actor_user_id=UUID(SUPERADMIN_ID),
        actor_type="system",
        action="auth.login_failed",
        target_type="auth",
        target_id=None,
        event_metadata={"email_hash": "b" * 64},
    )
    db_session.add(sys_event)
    await db_session.flush()

    # Tenant A cannot see NULL-tenant platform events
    await set_tenant_context(db_session, UUID(TENANT_A_ID), is_superadmin=False)
    rows_a = (
        await db_session.execute(
            select(AuditEvent).where(AuditEvent.id == sys_event.id)
        )
    ).scalars().all()
    assert rows_a == []

    # Superadmin can see it
    await set_tenant_context(db_session, None, is_superadmin=True)
    rows_super = (
        await db_session.execute(
            select(AuditEvent).where(AuditEvent.id == sys_event.id)
        )
    ).scalars().all()
    assert len(rows_super) == 1
    assert rows_super[0].tenant_id is None


async def test_audit_events_trigger_blocks_raw_sql_mutation(
    db_session: AsyncSession, seed_data
) -> None:
    await set_tenant_context(db_session, None, is_superadmin=True)
    event = AuditEvent(
        tenant_id=UUID(TENANT_A_ID),
        actor_user_id=UUID(ADMIN_A_ID),
        actor_type="user",
        action="vulnerability.status_changed",
        target_type="vulnerability",
        target_id="vuln-1",
        event_metadata={"from": "open", "to": "fixed"},
    )
    db_session.add(event)
    await db_session.flush()

    with pytest.raises(DBAPIError):
        async with db_session.begin_nested():
            await db_session.execute(
                text("UPDATE audit_events SET action = 'tampered' WHERE id = :id"),
                {"id": event.id},
            )
