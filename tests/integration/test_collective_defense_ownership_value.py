"""F09 honors the ownership gate rule D4: an edited asset loses its declaration."""

from __future__ import annotations

import uuid
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import set_tenant_context
from app.modules.assets.models import Asset
from app.modules.collective_defense import tasks as cd_tasks
from app.modules.collective_defense.service import (
    DomainOwnershipRequiredError,
    check_invoice,
    verify_domain_owned_by_tenant,
)
from app.modules.sharing.models import TenantRelationship
from tests.conftest import TENANT_A_ID, TENANT_B_ID
from tests.helpers.seed import declare_ownership, seed_asset

pytestmark = pytest.mark.integration


async def _verified_domain_then_edited(db: AsyncSession, declared: str, edited_to: str) -> str:
    """Verify `declared`, then edit the asset value without re-verifying."""
    asset_id = await seed_asset(db, declared, asset_type="domain")
    await declare_ownership(db, asset_id)
    await set_tenant_context(db, None, is_superadmin=True)
    await db.execute(update(Asset).where(Asset.id == uuid.UUID(asset_id)).values(value=edited_to))
    await db.flush()
    return asset_id


async def test_lookalike_scan_rejects_a_domain_edited_after_verification(
    db_session: AsyncSession, seed_data: dict[str, object]
) -> None:
    await _verified_domain_then_edited(db_session, "mine-edit.es", "victim-edit.es")

    with pytest.raises(DomainOwnershipRequiredError):
        await verify_domain_owned_by_tenant(
            db_session, tenant_id=uuid.UUID(TENANT_A_ID), domain="victim-edit.es"
        )


async def test_lookalike_scan_still_accepts_an_unchanged_verified_domain(
    db_session: AsyncSession, seed_data: dict[str, object]
) -> None:
    asset_id = await seed_asset(db_session, "intact-verify.es", asset_type="domain")
    await declare_ownership(db_session, asset_id)

    await verify_domain_owned_by_tenant(
        db_session, tenant_id=uuid.UUID(TENANT_A_ID), domain="intact-verify.es"
    )


async def test_daily_lookalike_task_skips_domains_edited_after_verification(
    db_session: AsyncSession, seed_data: dict[str, object], monkeypatch: pytest.MonkeyPatch
) -> None:
    await _verified_domain_then_edited(db_session, "mine-task.es", "victim-task.es")
    intact_id = await seed_asset(db_session, "intact-task.es", asset_type="domain")
    await declare_ownership(db_session, intact_id)

    def _session_on_test_connection() -> AsyncSession:
        return AsyncSession(
            bind=db_session.bind,
            expire_on_commit=False,
            join_transaction_mode="create_savepoint",
        )

    scanned: list[str] = []

    async def _record_scan(_db: AsyncSession, **kwargs: object) -> tuple[list, int, bool, bool, int]:
        scanned.append(str(kwargs["base_domain"]))
        return [], 0, False, False, 0

    monkeypatch.setattr(cd_tasks, "AsyncSessionLocal", _session_on_test_connection)
    monkeypatch.setattr(cd_tasks, "get_redis_client", AsyncMock(return_value=None))
    monkeypatch.setattr(cd_tasks, "scan_lookalikes_for_domain", _record_scan)

    await cd_tasks._run_lookalike_scan_all_verified()

    assert "intact-task.es" in scanned
    assert "victim-task.es" not in scanned


async def test_invoice_check_ignores_supplier_domains_edited_after_verification(
    db_session: AsyncSession, seed_data: dict[str, object]
) -> None:
    admin_b_id = seed_data["admin_b"].id  # type: ignore[union-attr]
    await _verified_domain_then_edited(db_session, "mine-invoice.es", "victim-invoice.es")
    db_session.add(
        TenantRelationship(
            id=uuid.uuid4(),
            supplier_tenant_id=TENANT_A_ID,
            customer_tenant_id=TENANT_B_ID,
            status="active",
        )
    )
    await db_session.flush()

    async def has_dmarc(_domain: str) -> bool:
        return True

    await set_tenant_context(db_session, uuid.UUID(TENANT_B_ID))
    result = await check_invoice(
        db_session,
        customer_tenant_id=uuid.UUID(TENANT_B_ID),
        actor_user_id=admin_b_id,
        supplier_tenant_id=uuid.UUID(TENANT_A_ID),
        raw_iban=None,
        sender_domain="victim-invoice.com",
        dmarc_check=has_dmarc,
    )

    assert "sender_domain_lookalike" not in {s.code for s in result.signals}
