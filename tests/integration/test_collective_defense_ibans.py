"""Integration tests for F09 Slice B: verified IBANs, invoice check, rate limit, RLS."""

from __future__ import annotations

import uuid

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import set_tenant_context
from app.modules.assets.models import Asset
from app.modules.assets.ownership.models import AssetOwnershipDeclaration
from app.modules.audit.models import AuditEvent
from app.modules.collective_defense.service import (
    RelationshipRequiredError,
    add_verified_iban,
    check_invoice,
    list_verified_ibans,
    retire_verified_iban,
)
from app.modules.sharing.models import TenantRelationship
from tests.conftest import TENANT_A_ID, TENANT_B_ID

pytestmark = pytest.mark.integration

VALID_ES_IBAN_1 = "ES9121000418450200051332"
VALID_ES_IBAN_2 = "ES7921000813610123456789"


async def test_invoice_check_match_mismatch_retired_and_no_reference(
    db_session: AsyncSession,
    seed_data: dict[str, object],
) -> None:
    admin_a_id = seed_data["admin_a"].id  # type: ignore[union-attr]
    admin_b_id = seed_data["admin_b"].id  # type: ignore[union-attr]

    await set_tenant_context(db_session, None, is_superadmin=True)
    # Create active relationship: A is supplier, B is customer
    rel = TenantRelationship(
        id=uuid.uuid4(),
        supplier_tenant_id=TENANT_A_ID,
        customer_tenant_id=TENANT_B_ID,
        status="active",
    )
    db_session.add(rel)

    # Verified domain for supplier A
    asset = Asset(
        id=uuid.uuid4(),
        tenant_id=TENANT_A_ID,
        value="acme.es",
        asset_type="domain",
    )
    db_session.add(asset)
    await db_session.flush()
    db_session.add(
        AssetOwnershipDeclaration(
            id=uuid.uuid4(),
            tenant_id=TENANT_A_ID,
            asset_id=asset.id,
            declared_value="acme.es",
            method="dns_txt",
            token="soc360-verify-test-token",
            status="verified",
        )
    )
    await db_session.flush()

    async def no_dmarc(_domain: str) -> bool:
        return False

    # 1. Supplier has no verified IBANs -> "no_reference"
    res_no_ref = await check_invoice(
        db_session,
        customer_tenant_id=TENANT_B_ID,
        actor_user_id=admin_b_id,
        supplier_tenant_id=TENANT_A_ID,
        raw_iban=VALID_ES_IBAN_1,
        sender_domain=None,
        dmarc_check=no_dmarc,
    )
    assert res_no_ref.iban_status == "no_reference"
    assert any(s.code == "iban_no_reference" for s in res_no_ref.signals)

    # 2. Supplier registers verified IBAN -> stored only as HMAC + last4
    await set_tenant_context(db_session, TENANT_A_ID)
    iban_row = await add_verified_iban(
        db_session,
        tenant_id=TENANT_A_ID,
        actor_user_id=admin_a_id,
        raw_iban=VALID_ES_IBAN_1,
        label="Cuenta principal",
    )
    assert iban_row.last4 == "1332"
    assert VALID_ES_IBAN_1 not in iban_row.iban_hmac

    # 3. Customer checks matching IBAN + lookalike domain + no DMARC
    await set_tenant_context(db_session, TENANT_B_ID)
    res_match = await check_invoice(
        db_session,
        customer_tenant_id=TENANT_B_ID,
        actor_user_id=admin_b_id,
        supplier_tenant_id=TENANT_A_ID,
        raw_iban=VALID_ES_IBAN_1,
        sender_domain="acme.com",
        dmarc_check=no_dmarc,
    )
    assert res_match.iban_status == "matched"
    codes = {s.code for s in res_match.signals}
    assert "iban_matched" in codes
    assert "sender_domain_lookalike" in codes
    assert "sender_domain_no_dmarc" in codes

    # 4. Customer checks non-matching IBAN -> mismatch
    res_mismatch = await check_invoice(
        db_session,
        customer_tenant_id=TENANT_B_ID,
        actor_user_id=admin_b_id,
        supplier_tenant_id=TENANT_A_ID,
        raw_iban=VALID_ES_IBAN_2,
        sender_domain=None,
        dmarc_check=no_dmarc,
    )
    assert res_mismatch.iban_status == "mismatch"
    assert any(s.code == "iban_mismatch" for s in res_mismatch.signals)

    # 5. Supplier retires IBAN -> no longer active
    await set_tenant_context(db_session, TENANT_A_ID)
    await retire_verified_iban(
        db_session,
        tenant_id=TENANT_A_ID,
        actor_user_id=admin_a_id,
        iban_id=iban_row.id,
    )
    active = await list_verified_ibans(db_session, tenant_id=TENANT_A_ID)
    assert active == []

    # 6. Audit events never contain raw IBAN
    await set_tenant_context(db_session, TENANT_B_ID)
    audits = (
        await db_session.execute(
            select(AuditEvent).where(
                AuditEvent.action == "collective_defense.invoice_checked"
            )
        )
    ).scalars().all()
    assert len(audits) >= 3
    for ev in audits:
        assert VALID_ES_IBAN_1 not in str(ev.event_metadata)
        assert VALID_ES_IBAN_2 not in str(ev.event_metadata)


async def test_invoice_check_requires_relationship_and_external_mode(
    db_session: AsyncSession,
    seed_data: dict[str, object],
) -> None:
    admin_b_id = seed_data["admin_b"].id  # type: ignore[union-attr]
    await set_tenant_context(db_session, TENANT_B_ID)

    # Without relationship, checking against Tenant A is forbidden
    with pytest.raises(RelationshipRequiredError):
        await check_invoice(
            db_session,
            customer_tenant_id=TENANT_B_ID,
            actor_user_id=admin_b_id,
            supplier_tenant_id=TENANT_A_ID,
            raw_iban=VALID_ES_IBAN_1,
            sender_domain=None,
        )

    # External supplier (supplier_tenant_id=None) -> domain-only signals, no IBAN ref
    async def has_dmarc(_domain: str) -> bool:
        return True

    res = await check_invoice(
        db_session,
        customer_tenant_id=TENANT_B_ID,
        actor_user_id=admin_b_id,
        supplier_tenant_id=None,
        raw_iban=VALID_ES_IBAN_1,
        sender_domain="external-vendor.es",
        dmarc_check=has_dmarc,
    )
    assert res.iban_status == "no_reference"
    assert any(s.code == "external_supplier_no_iban_reference" for s in res.signals)


async def test_invoice_check_rate_limit_30_per_hour(
    client: AsyncClient,
    admin_a_headers: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "RATE_LIMIT_ENABLED", True)

    async def fake_dmarc(_domain: str) -> bool:
        return True

    monkeypatch.setattr(
        "app.modules.collective_defense.service.default_dmarc_check", fake_dmarc
    )

    last_status = 200
    for _ in range(31):
        resp = await client.post(
            "/api/v1/collective-defense/invoice-check",
            json={"sender_domain": "example.es"},
            headers=admin_a_headers,
        )
        last_status = resp.status_code
        if last_status == 429:
            break

    assert last_status == 429
