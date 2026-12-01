"""Integration tests for audit service transactional semantics (F01 T3)."""

from __future__ import annotations

from uuid import UUID

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import set_tenant_context
from app.modules.audit.models import AuditEvent
from app.modules.audit.service import AuditActor, record_audit_event
from tests.conftest import ADMIN_A_ID, TENANT_A_ID

pytestmark = pytest.mark.integration


async def test_record_audit_event_shares_transaction_and_rolls_back(
    db_session: AsyncSession, seed_data
) -> None:
    await set_tenant_context(db_session, UUID(TENANT_A_ID), is_superadmin=False)
    actor = AuditActor(actor_type="user", user_id=UUID(ADMIN_A_ID))

    # Write inside a nested transaction (savepoint) and roll it back.
    recorded_id: UUID | None = None
    try:
        async with db_session.begin_nested():
            event = await record_audit_event(
                db_session,
                action="scan.created",
                target_type="scan",
                target_id="rollback-scan",
                actor=actor,
                metadata={"profile": "quick"},
                tenant_id=UUID(TENANT_A_ID),
                ip="192.0.2.10",
            )
            recorded_id = event.id
            raise RuntimeError("simulated action failure")
    except RuntimeError:
        pass

    assert recorded_id is not None
    found = (
        await db_session.execute(
            select(AuditEvent).where(AuditEvent.id == recorded_id)
        )
    ).scalar_one_or_none()
    assert found is None


async def test_record_audit_event_persists_within_same_transaction(
    db_session: AsyncSession, seed_data
) -> None:
    await set_tenant_context(db_session, UUID(TENANT_A_ID), is_superadmin=False)
    actor = AuditActor(actor_type="user", user_id=UUID(ADMIN_A_ID))

    event = await record_audit_event(
        db_session,
        action="user.role_changed",
        target_type="user",
        target_id="target-user-1",
        actor=actor,
        metadata={"from_role": "viewer", "to_role": "analyst"},
        tenant_id=UUID(TENANT_A_ID),
        ip="192.0.2.11",
    )

    found = (
        await db_session.execute(
            select(AuditEvent).where(AuditEvent.id == event.id)
        )
    ).scalar_one_or_none()
    assert found is not None
    assert found.action == "user.role_changed"
    assert found.created_at is not None
    assert found.ip_hash is not None
    assert "192.0.2.11" not in found.ip_hash
