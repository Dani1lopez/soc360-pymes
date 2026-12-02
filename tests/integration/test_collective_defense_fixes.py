"""RED -> GREEN tests for F09 collective defense P1 fixes (#79, points 1-3)."""

from __future__ import annotations

import json
from unittest.mock import patch
from uuid import UUID

import httpx
import pytest
from httpx import AsyncClient
from pydantic import SecretStr
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import set_tenant_context
from app.modules.collective_defense.ct_logs import CrtShClient
from app.modules.collective_defense.service import DnsProbeResult, scan_lookalikes_for_domain
from app.modules.notifications.models import Notification
from app.modules.sharing.models import ShareGrant, TenantRelationship
from tests.conftest import TENANT_A_ID, TENANT_B_ID
from tests.helpers.seed import declare_ownership, seed_asset

pytestmark = pytest.mark.integration

TENANT_A = UUID(TENANT_A_ID)
TENANT_B = UUID(TENANT_B_ID)


async def test_ct_log_query_uses_stem_and_detects_lookalike_domain(
    db_session: AsyncSession,
    seed_data,
) -> None:
    """Point 1 (#79): crt.sh query must not restrict to %.domain so lookalikes match."""
    captured_queries: list[str] = []

    def _handler(request: httpx.Request) -> httpx.Response:
        q = request.url.params.get("q", "")
        captured_queries.append(q)
        body = json.dumps(
            [
                {"name_value": "acme.com\nwww.acme.com"},
                {"name_value": "acme-pagos.es"},
            ]
        ).encode("utf-8")
        return httpx.Response(200, content=body)

    ct_client = CrtShClient(
        transport=httpx.MockTransport(_handler),
        min_interval_seconds=0.0,
    )

    async def _no_dns(_domain: str) -> DnsProbeResult:
        return DnsProbeResult(has_a=False, has_mx=False)

    await set_tenant_context(db_session, TENANT_A, is_superadmin=False)
    findings, _checked, _wildcard, ct_degraded, new_count = (
        await scan_lookalikes_for_domain(
            db_session,
            tenant_id=TENANT_A,
            base_domain="acme.es",
            include_ct_logs=True,
            redis=None,
            dns_probe=_no_dns,
            ct_client=ct_client,
        )
    )

    assert not ct_degraded
    assert captured_queries, "crt.sh was not queried"
    assert not captured_queries[0].startswith("%."), (
        f"crt.sh query {captured_queries[0]!r} only matches subdomains of base domain"
    )
    found_domains = {f.candidate for f in findings}
    assert "acme.com" in found_domains
    assert new_count >= 1


async def test_manual_lookalike_check_http_notifies_subscribed_customer_without_500(
    client: AsyncClient,
    db_session: AsyncSession,
    admin_a_headers: dict[str, str],
    seed_data,
) -> None:
    """Point 2 (#79): POST /lookalikes/check as tenant admin must fan out to customers without 500."""
    await set_tenant_context(db_session, None, is_superadmin=True)
    asset_id = await seed_asset(db_session, "miempresa.es", asset_type="domain")
    await declare_ownership(db_session, asset_id)

    rel = TenantRelationship(
        supplier_tenant_id=TENANT_A,
        customer_tenant_id=TENANT_B,
        status="active",
    )
    db_session.add(rel)
    await db_session.flush()
    db_session.add(
        ShareGrant(
            relationship_id=rel.id,
            scopes=["impersonation_alerts"],
        )
    )
    await db_session.commit()

    async def _fake_dns(domain: str) -> DnsProbeResult:
        if domain == "miempresa.com":
            return DnsProbeResult(has_a=True, has_mx=True)
        return DnsProbeResult(has_a=False, has_mx=False)

    with patch(
        "app.modules.collective_defense.service.default_dns_probe",
        new=_fake_dns,
    ):
        resp = await client.post(
            "/api/v1/collective-defense/lookalikes/check",
            json={"domain": "miempresa.es", "include_ct_logs": False},
            headers=admin_a_headers,
        )

    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert any(f["candidate"] == "miempresa.com" for f in body["findings"])

    await set_tenant_context(db_session, None, is_superadmin=True)
    cust_notifs = (
        await db_session.execute(
            select(Notification).where(
                Notification.tenant_id == TENANT_B,
                Notification.kind == "collective_defense.supplier_lookalike_detected",
            )
        )
    ).scalars().all()
    assert any("miempresa.com" in n.title for n in cust_notifs)


async def test_iban_verification_survives_hmac_key_rotation(
    client: AsyncClient,
    db_session: AsyncSession,
    admin_a_headers: dict[str, str],
    admin_b_headers: dict[str, str],
    seed_data,
) -> None:
    """Point 3 (#79): rotating IBAN_HMAC_SECRET keeps existing VerifiedIBAN rows matching."""
    await set_tenant_context(db_session, None, is_superadmin=True)
    rel = TenantRelationship(
        supplier_tenant_id=TENANT_A,
        customer_tenant_id=TENANT_B,
        status="active",
    )
    db_session.add(rel)
    await db_session.commit()

    iban = "ES9121000418450200051332"
    old_secret = "old-iban-secret-key-at-least-32-bytes-long-v1"
    new_secret = "new-iban-secret-key-at-least-32-bytes-long-v2"

    with (
        patch.object(settings, "IBAN_HMAC_SECRET", SecretStr(old_secret)),
        patch.object(settings, "IBAN_HMAC_KEY_VERSION", 1),
    ):
        reg = await client.post(
            "/api/v1/collective-defense/ibans",
            json={"iban": iban, "label": "Cuenta principal"},
            headers=admin_a_headers,
        )
        assert reg.status_code == 201, reg.text

    with (
        patch.object(settings, "IBAN_HMAC_SECRET", SecretStr(new_secret)),
        patch.object(settings, "IBAN_HMAC_PREVIOUS_SECRET", SecretStr(old_secret)),
        patch.object(settings, "IBAN_HMAC_KEY_VERSION", 2),
    ):
        chk = await client.post(
            "/api/v1/collective-defense/invoice-check",
            json={"supplier_tenant_id": str(TENANT_A), "iban": iban},
            headers=admin_b_headers,
        )
        assert chk.status_code == 200, chk.text
        assert chk.json()["iban_status"] == "matched"
