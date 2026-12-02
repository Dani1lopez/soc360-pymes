"""Integration tests for F09 Slice C: fraud indicators, anti-poisoning, auto-dismiss, disputes, expiry, visibility."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import set_tenant_context
from app.modules.assets.models import Asset
from app.modules.assets.ownership.models import AssetOwnershipDeclaration
from app.modules.collective_defense.indicators import (
    BASE_REPORTER_WEIGHT,
    dispute_indicator,
    list_visible_indicators,
    report_indicator,
)
from app.modules.notifications.models import Notification
from app.modules.sharing.models import TenantRelationship
from app.modules.tenants.models import Tenant
from tests.conftest import TENANT_A_ID, TENANT_B_ID

pytestmark = pytest.mark.integration

TENANT_C_ID = uuid.UUID("99999999-9999-9999-9999-999999999999")


async def test_indicator_anti_poisoning_weight_and_auto_dismiss_verified_domain(
    db_session: AsyncSession,
    seed_data: dict[str, object],
) -> None:
    admin_a_id = seed_data["admin_a"].id  # type: ignore[union-attr]
    admin_b_id = seed_data["admin_b"].id  # type: ignore[union-attr]
    secret = settings.IBAN_HMAC_SECRET.get_secret_value()

    await set_tenant_context(db_session, None, is_superadmin=True)

    # 1. Unverified Tenant B reports a domain -> low weight (0.1)
    ind_low = await report_indicator(
        db_session,
        reporter_tenant_id=TENANT_B_ID,
        actor_user_id=admin_b_id,
        kind="domain",
        raw_value="suspicious-clone.es",
        target_tenant_id=None,
        reason="Recibimos correo sospechoso pidiendo cambio de IBAN.",
        iban_hmac_secret=secret,
    )
    assert ind_low.weight == BASE_REPORTER_WEIGHT
    assert ind_low.status == "suspected"

    # 2. Give Tenant A a verified domain + active relationship with B
    await set_tenant_context(db_session, None, is_superadmin=True)
    asset = Asset(
        id=uuid.uuid4(),
        tenant_id=TENANT_A_ID,
        value="official-acme.es",
        asset_type="domain",
    )
    db_session.add(asset)
    await db_session.flush()
    db_session.add(
        AssetOwnershipDeclaration(
            id=uuid.uuid4(),
            tenant_id=TENANT_A_ID,
            asset_id=asset.id,
            declared_value="official-acme.es",
            method="dns_txt",
            token="soc360-verify-official-token",
            status="verified",
        )
    )
    db_session.add(
        TenantRelationship(
            id=uuid.uuid4(),
            supplier_tenant_id=TENANT_A_ID,
            customer_tenant_id=TENANT_B_ID,
            status="active",
        )
    )
    await db_session.flush()

    # Tenant A reports -> higher weight (0.9)
    ind_high = await report_indicator(
        db_session,
        reporter_tenant_id=TENANT_A_ID,
        actor_user_id=admin_a_id,
        kind="domain",
        raw_value="fake-official-acme.es",
        target_tenant_id=TENANT_A_ID,
        reason="Dominio clonado detectado enviando facturas alteradas.",
        iban_hmac_secret=secret,
    )
    assert ind_high.weight > ind_low.weight

    # 3. Tenant B reports Tenant A's verified domain -> auto-dismissed + Tenant A notified
    ind_auto = await report_indicator(
        db_session,
        reporter_tenant_id=TENANT_B_ID,
        actor_user_id=admin_b_id,
        kind="domain",
        raw_value="official-acme.es",
        target_tenant_id=None,
        reason="Intento de reporte erróneo sobre dominio verificado.",
        iban_hmac_secret=secret,
    )
    assert ind_auto.status == "dismissed"
    await set_tenant_context(db_session, TENANT_A_ID)
    notifs = (
        await db_session.execute(
            select(Notification).where(
                Notification.tenant_id == TENANT_A_ID,
                Notification.dedup_key == f"cd:auto-dismiss:{ind_auto.id}",
            )
        )
    ).scalars().all()
    assert len(notifs) == 1


async def test_indicator_dispute_expiry_and_restricted_visibility(
    db_session: AsyncSession,
    seed_data: dict[str, object],
) -> None:
    admin_a_id = seed_data["admin_a"].id  # type: ignore[union-attr]
    admin_b_id = seed_data["admin_b"].id  # type: ignore[union-attr]
    secret = settings.IBAN_HMAC_SECRET.get_secret_value()

    await set_tenant_context(db_session, None, is_superadmin=True)
    # Create unrelated Tenant C
    db_session.add(
        Tenant(
            id=TENANT_C_ID,
            name="Unrelated Corp",
            slug="unrelated-corp",
            is_active=True,
        )
    )
    db_session.add(
        TenantRelationship(
            id=uuid.uuid4(),
            supplier_tenant_id=TENANT_A_ID,
            customer_tenant_id=TENANT_B_ID,
            status="active",
        )
    )
    await db_session.flush()

    ind = await report_indicator(
        db_session,
        reporter_tenant_id=TENANT_B_ID,
        actor_user_id=admin_b_id,
        kind="domain",
        raw_value="clone-acme-invoice.es",
        target_tenant_id=TENANT_A_ID,
        reason="Correo sospechoso de facturación detectado.",
        iban_hmac_secret=secret,
    )

    # Tenant A (target) and Tenant B (reporter) can see it
    rows_a, total_a = await list_visible_indicators(db_session, tenant_id=TENANT_A_ID)
    assert total_a == 1
    assert rows_a[0].id == ind.id

    # Unrelated Tenant C cannot see it
    await set_tenant_context(db_session, TENANT_C_ID)
    rows_c, total_c = await list_visible_indicators(db_session, tenant_id=TENANT_C_ID)
    assert total_c == 0
    assert rows_c == []

    # Dispute -> status becomes `disputed`, excluded from status="suspected"
    await set_tenant_context(db_session, TENANT_A_ID)
    disputed = await dispute_indicator(
        db_session,
        indicator_id=ind.id,
        tenant_id=TENANT_A_ID,
        actor_user_id=admin_a_id,
        reason="Este dominio corresponde a nuestra campaña legítima de cobros.",
    )
    assert disputed.status == "disputed"
    suspected_only, _ = await list_visible_indicators(
        db_session, tenant_id=TENANT_A_ID, status_filter="suspected"
    )
    assert suspected_only == []

    # Expiry -> expired indicator hidden by default
    disputed.expires_at = datetime.now(UTC) - timedelta(days=1)
    await db_session.flush()
    active_rows, active_total = await list_visible_indicators(
        db_session, tenant_id=TENANT_A_ID, include_expired=False
    )
    assert active_total == 0
    assert active_rows == []
