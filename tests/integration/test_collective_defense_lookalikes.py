"""Integration tests for F09 Slice A: lookalike domains, wildcard, notifications, RLS."""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import set_tenant_context
from app.modules.collective_defense.models import LookalikeFinding
from app.modules.collective_defense.service import (
    DnsProbeResult,
    LookalikeNotFoundError,
    list_lookalike_findings,
    scan_lookalikes_for_domain,
    update_lookalike_status,
)
from app.modules.notifications.models import Notification
from app.modules.sharing.models import ShareGrant, TenantRelationship
from tests.conftest import TENANT_A_ID, TENANT_B_ID

pytestmark = pytest.mark.integration


async def test_lookalike_scan_persists_and_notifies_scoped_customers(
    db_session: AsyncSession,
    seed_data: dict[str, object],
) -> None:
    await set_tenant_context(db_session, None, is_superadmin=True)
    rel = TenantRelationship(
        id=uuid.uuid4(),
        supplier_tenant_id=TENANT_A_ID,
        customer_tenant_id=TENANT_B_ID,
        status="active",
    )
    db_session.add(rel)
    await db_session.flush()
    db_session.add(
        ShareGrant(
            id=uuid.uuid4(),
            relationship_id=rel.id,
            scopes=["impersonation_alerts"],
        )
    )
    await db_session.flush()

    async def fake_dns(domain: str) -> DnsProbeResult:
        if domain == "acme.com":
            return DnsProbeResult(has_a=True, has_mx=True)
        return DnsProbeResult(has_a=False, has_mx=False)

    findings, checked, wildcard, ct_degraded, new_count = (
        await scan_lookalikes_for_domain(
            db_session,
            tenant_id=TENANT_A_ID,
            base_domain="acme.es",
            include_ct_logs=False,
            dns_probe=fake_dns,
        )
    )

    assert checked > 0
    assert wildcard is False
    assert ct_degraded is False
    assert new_count == 1
    assert len(findings) == 1
    assert findings[0].candidate == "acme.com"
    assert findings[0].has_mx is True
    assert findings[0].has_a is True

    # Supplier and scoped customer both notified
    notifs = (
        await db_session.execute(
            select(Notification).where(
                Notification.dedup_key == "cd:lookalike:acme.es:acme.com"
            )
        )
    ).scalars().all()
    notified_tenants = {str(n.tenant_id) for n in notifs}
    assert TENANT_A_ID in notified_tenants
    assert TENANT_B_ID in notified_tenants
    # Invariant 5: never use the word "fraudulento"
    for n in notifs:
        assert "fraudulent" not in n.title.lower()
        assert "fraudulent" not in n.body.lower()


async def test_wildcard_dns_suppresses_false_positives(
    db_session: AsyncSession,
    seed_data: dict[str, object],
) -> None:
    await set_tenant_context(db_session, TENANT_A_ID)

    async def wildcard_dns(domain: str) -> DnsProbeResult:
        return DnsProbeResult(has_a=True, has_mx=False)

    findings, _, wildcard, _, new_count = await scan_lookalikes_for_domain(
        db_session,
        tenant_id=TENANT_A_ID,
        base_domain="wildcard-example.es",
        include_ct_logs=False,
        dns_probe=wildcard_dns,
    )
    assert wildcard is True
    assert new_count == 0
    assert findings == []


async def test_lookalike_own_defensive_and_tenant_isolation(
    db_session: AsyncSession,
    seed_data: dict[str, object],
) -> None:
    admin_a_id = seed_data["admin_a"].id  # type: ignore[union-attr]
    admin_b_id = seed_data["admin_b"].id  # type: ignore[union-attr]

    await set_tenant_context(db_session, TENANT_A_ID)
    finding = LookalikeFinding(
        id=uuid.uuid4(),
        tenant_id=TENANT_A_ID,
        base_domain="acme.es",
        candidate="acme.net",
        technique="tld_swap",
        has_a=True,
        has_mx=False,
        source="dns",
        status="new",
    )
    db_session.add(finding)
    await db_session.flush()

    # Tenant A marks as own_defensive
    updated = await update_lookalike_status(
        db_session,
        tenant_id=TENANT_A_ID,
        actor_user_id=admin_a_id,
        finding_id=finding.id,
        new_status="own_defensive",
    )
    assert updated.status == "own_defensive"

    # Tenant B cannot see or update Tenant A's finding (RLS)
    await set_tenant_context(db_session, TENANT_B_ID)
    rows_b, total_b = await list_lookalike_findings(db_session, tenant_id=TENANT_B_ID)
    assert total_b == 0
    assert rows_b == []

    with pytest.raises(LookalikeNotFoundError):
        await update_lookalike_status(
            db_session,
            tenant_id=TENANT_B_ID,
            actor_user_id=admin_b_id,
            finding_id=finding.id,
            new_status="dismissed",
        )
