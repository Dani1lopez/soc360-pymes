"""Integration tests for email posture API, tenant isolation, rate limits, and Celery task."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import set_tenant_context
from app.modules.assets.models import Asset
from app.modules.assets.ownership.models import AssetOwnershipDeclaration
from app.modules.email_posture.checker import DnsNxdomainError
from app.modules.email_posture.models import EmailPostureCheck
from tests.conftest import TENANT_A_ID

pytestmark = pytest.mark.asyncio

BASE_URL = "/api/v1/email-posture"
PROHIBITED_WORDS = ("seguro", "certificado", "aprobado")


class FakeDnsResolver:
    """In-memory DNS resolver for deterministic integration tests."""

    def __init__(
        self,
        *,
        txt: dict[str, list[str]] | None = None,
        mx: dict[str, list[str]] | None = None,
        delay: float = 0.0,
    ) -> None:
        self._txt = {k.lower(): v for k, v in (txt or {}).items()}
        self._mx = {k.lower(): v for k, v in (mx or {}).items()}
        self._delay = delay
        self.active_queries = 0
        self.max_concurrent_queries = 0

    async def query_txt(self, qname: str) -> list[str]:
        self.active_queries += 1
        self.max_concurrent_queries = max(
            self.max_concurrent_queries, self.active_queries
        )
        try:
            if self._delay:
                await asyncio.sleep(self._delay)
            key = qname.lower()
            if key not in self._txt:
                raise DnsNxdomainError(qname)
            return list(self._txt[key])
        finally:
            self.active_queries -= 1

    async def query_mx(self, domain: str) -> list[str]:
        if self._delay:
            await asyncio.sleep(self._delay)
        return list(self._mx.get(domain.lower(), []))

    async def query_a_exists(self, domain: str) -> bool:
        return False


@pytest.fixture
def override_resolver(client):
    from app.modules.email_posture.router import get_dns_resolver

    app = client._transport.app
    resolver = FakeDnsResolver(
        mx={"ejemplo-pyme.es": ["mx1.ejemplo-pyme.es"]},
        txt={
            "ejemplo-pyme.es": ["v=spf1 include:_spf.google.com -all"],
            "_dmarc.ejemplo-pyme.es": [
                "v=DMARC1; p=reject; rua=mailto:dmarc@ejemplo-pyme.es"
            ],
            "google._domainkey.ejemplo-pyme.es": ["v=DKIM1; k=rsa; p=MIIBIjANBg"],
            "_mta-sts.ejemplo-pyme.es": ["v=STSv1; id=20261201"],
        },
    )
    app.dependency_overrides[get_dns_resolver] = lambda: resolver
    try:
        yield resolver
    finally:
        app.dependency_overrides.pop(get_dns_resolver, None)


async def _seed_asset(
    db: AsyncSession,
    *,
    tenant_id: str = TENANT_A_ID,
    asset_type: str = "domain",
    value: str = "ejemplo-pyme.es",
    verified: bool = True,
) -> Asset:
    await set_tenant_context(db, None, is_superadmin=True)
    asset = Asset(
        id=uuid4(),
        tenant_id=UUID(tenant_id),
        asset_type=asset_type,
        value=value,
        status="active",
    )
    db.add(asset)
    await db.flush()
    if verified:
        db.add(
            AssetOwnershipDeclaration(
                tenant_id=UUID(tenant_id),
                asset_id=asset.id,
                declared_value=value,
                method="dns_txt",
                token=f"tok-{uuid4()}",
                status="verified",
                verified_at=datetime.now(UTC),
            )
        )
        await db.flush()
    await db.commit()
    return asset


async def test_unverified_domain_returns_403_and_persists_nothing(
    client, seed_data, admin_a_headers, db_session, override_resolver
) -> None:
    asset = await _seed_asset(
        db_session, value="unverified.example", verified=False
    )

    resp = await client.post(
        f"{BASE_URL}/domains/{asset.id}/check",
        headers=admin_a_headers,
    )
    assert resp.status_code == 403, resp.text
    assert "asset ownership is not verified" in resp.json()["detail"]

    await set_tenant_context(db_session, None, is_superadmin=True)
    count = (
        await db_session.execute(
            select(func.count())
            .select_from(EmailPostureCheck)
            .where(EmailPostureCheck.asset_id == asset.id)
        )
    ).scalar_one()
    assert count == 0


async def test_non_domain_asset_returns_422(
    client, seed_data, admin_a_headers, db_session, override_resolver
) -> None:
    asset = await _seed_asset(
        db_session, asset_type="ip", value="203.0.113.10", verified=True
    )

    resp = await client.post(
        f"{BASE_URL}/domains/{asset.id}/check",
        headers=admin_a_headers,
    )
    assert resp.status_code == 422, resp.text


async def test_verified_domain_check_persists_and_returns_guidance_without_prohibited_words(
    client, seed_data, admin_a_headers, db_session, override_resolver
) -> None:
    asset = await _seed_asset(
        db_session, value="ejemplo-pyme.es", verified=True
    )

    resp = await client.post(
        f"{BASE_URL}/domains/{asset.id}/check",
        headers=admin_a_headers,
        json={"dkim_selectors": ["custom1"]},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["asset_id"] == str(asset.id)
    assert body["domain"] == "ejemplo-pyme.es"
    assert body["overall"] == "protected"
    assert body["results"]["spf"]["status"] == "valid"
    assert body["results"]["dmarc"]["status"] == "enforced"
    assert body["results"]["dkim"]["found_selectors"] == ["google"]
    assert "custom1" in body["results"]["dkim"]["tested_selectors"]

    for item in body["guidance"]:
        joined = " ".join(
            [item["title"], item["what_it_means"], *item["steps"]]
        ).lower()
        for word in PROHIBITED_WORDS:
            assert word not in joined

    await set_tenant_context(db_session, UUID(TENANT_A_ID), is_superadmin=False)
    persisted = (
        await db_session.execute(
            select(EmailPostureCheck).where(
                EmailPostureCheck.asset_id == asset.id
            )
        )
    ).scalar_one_or_none()
    assert persisted is not None
    assert persisted.overall == "protected"


async def test_tenant_isolation_and_rbac(
    client,
    seed_data,
    admin_a_headers,
    viewer_a_headers,
    admin_b_headers,
    db_session,
    override_resolver,
) -> None:
    asset_a = await _seed_asset(
        db_session, tenant_id=TENANT_A_ID, value="ejemplo-pyme.es", verified=True
    )

    # Viewer cannot trigger an active DNS check
    viewer_post = await client.post(
        f"{BASE_URL}/domains/{asset_a.id}/check",
        headers=viewer_a_headers,
    )
    assert viewer_post.status_code == 403

    # Admin A triggers a check
    ok_post = await client.post(
        f"{BASE_URL}/domains/{asset_a.id}/check",
        headers=admin_a_headers,
    )
    assert ok_post.status_code == 200

    # Tenant B cannot check, view history, or see Tenant A's domain in list
    b_check = await client.post(
        f"{BASE_URL}/domains/{asset_a.id}/check",
        headers=admin_b_headers,
    )
    assert b_check.status_code == 404

    b_history = await client.get(
        f"{BASE_URL}/domains/{asset_a.id}/history",
        headers=admin_b_headers,
    )
    assert b_history.status_code == 404

    b_list = await client.get(f"{BASE_URL}/domains", headers=admin_b_headers)
    assert b_list.status_code == 200
    assert all(item["asset_id"] != str(asset_a.id) for item in b_list.json()["items"])

    # Viewer A can read domains and history
    v_list = await client.get(f"{BASE_URL}/domains", headers=viewer_a_headers)
    assert v_list.status_code == 200
    assert any(item["asset_id"] == str(asset_a.id) for item in v_list.json()["items"])

    v_history = await client.get(
        f"{BASE_URL}/domains/{asset_a.id}/history", headers=viewer_a_headers
    )
    assert v_history.status_code == 200
    assert v_history.json()["total"] == 1


async def test_rate_limit_check_now_returns_429_within_10_minutes(
    client, seed_data, admin_a_headers, db_session, override_resolver
) -> None:
    asset = await _seed_asset(
        db_session, value="ejemplo-pyme.es", verified=True
    )

    first = await client.post(
        f"{BASE_URL}/domains/{asset.id}/check",
        headers=admin_a_headers,
    )
    assert first.status_code == 200, first.text

    second = await client.post(
        f"{BASE_URL}/domains/{asset.id}/check",
        headers=admin_a_headers,
    )
    assert second.status_code == 429, second.text
    assert "Retry-After" in second.headers
    assert int(second.headers["Retry-After"]) > 0


async def test_paginated_history_newest_first(
    client, seed_data, admin_a_headers, db_session, override_resolver
) -> None:
    asset = await _seed_asset(
        db_session, value="ejemplo-pyme.es", verified=True
    )
    await set_tenant_context(db_session, None, is_superadmin=True)
    base_time = datetime(2026, 12, 1, 10, 0, tzinfo=UTC)
    for idx, overall in enumerate(["spoofable", "partial", "protected"]):
        db_session.add(
            EmailPostureCheck(
                tenant_id=UUID(TENANT_A_ID),
                asset_id=asset.id,
                checked_at=base_time + timedelta(minutes=idx * 15),
                overall=overall,
                results={"schema_version": 1, "domain": "ejemplo-pyme.es"},
            )
        )
    await db_session.commit()

    page1 = await client.get(
        f"{BASE_URL}/domains/{asset.id}/history",
        params={"limit": 2, "offset": 0},
        headers=admin_a_headers,
    )
    assert page1.status_code == 200, page1.text
    body1 = page1.json()
    assert body1["total"] == 3
    assert body1["limit"] == 2
    assert body1["offset"] == 0
    assert [item["overall"] for item in body1["items"]] == [
        "protected",
        "partial",
    ]

    page2 = await client.get(
        f"{BASE_URL}/domains/{asset.id}/history",
        params={"limit": 2, "offset": 2},
        headers=admin_a_headers,
    )
    assert page2.status_code == 200
    assert [item["overall"] for item in page2.json()["items"]] == ["spoofable"]


async def test_list_domains_returns_latest_posture_and_verification_flag(
    client, seed_data, admin_a_headers, db_session, override_resolver
) -> None:
    verified_domain = await _seed_asset(
        db_session, value="verified-list.es", verified=True
    )
    unverified_domain = await _seed_asset(
        db_session, value="unverified-list.es", verified=False
    )
    await _seed_asset(
        db_session, asset_type="ip", value="198.51.100.5", verified=True
    )

    await set_tenant_context(db_session, None, is_superadmin=True)
    db_session.add(
        EmailPostureCheck(
            tenant_id=UUID(TENANT_A_ID),
            asset_id=verified_domain.id,
            checked_at=datetime(2026, 12, 1, 12, 0, tzinfo=UTC),
            overall="partial",
            results={"schema_version": 1, "domain": "verified-list.es"},
        )
    )
    await db_session.commit()

    resp = await client.get(f"{BASE_URL}/domains", headers=admin_a_headers)
    assert resp.status_code == 200, resp.text
    items_by_id = {item["asset_id"]: item for item in resp.json()["items"]}
    assert str(verified_domain.id) in items_by_id
    assert str(unverified_domain.id) in items_by_id
    assert len(items_by_id) == 2  # IP asset is excluded
    assert items_by_id[str(verified_domain.id)]["verified"] is True
    assert items_by_id[str(verified_domain.id)]["latest_overall"] == "partial"
    assert items_by_id[str(unverified_domain.id)]["verified"] is False
    assert items_by_id[str(unverified_domain.id)]["latest_overall"] is None


async def test_weekly_task_checks_only_verified_domains_with_bounded_concurrency(
    db_session, seed_data
) -> None:
    from app.modules.email_posture.tasks import run_weekly_email_posture_checks

    verified_assets = [
        await _seed_asset(
            db_session, value=f"weekly-{i}.es", verified=True
        )
        for i in range(6)
    ]
    unverified_asset = await _seed_asset(
        db_session, value="weekly-unverified.es", verified=False
    )

    resolver = FakeDnsResolver(delay=0.01)
    checked = await run_weekly_email_posture_checks(
        db_session, resolver=resolver, max_concurrency=5
    )

    assert checked == 6
    assert resolver.max_concurrent_queries <= 5

    await set_tenant_context(db_session, None, is_superadmin=True)
    rows = (
        await db_session.execute(
            select(EmailPostureCheck.asset_id).where(
                EmailPostureCheck.asset_id.in_(
                    [a.id for a in verified_assets] + [unverified_asset.id]
                )
            )
        )
    ).scalars().all()
    assert set(rows) == {a.id for a in verified_assets}
