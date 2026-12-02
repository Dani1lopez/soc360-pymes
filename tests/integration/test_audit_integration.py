"""Integration tests verifying the 5 existing call sites emit audit events (F01 T5)."""

from __future__ import annotations

from unittest.mock import AsyncMock
from uuid import UUID

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import set_tenant_context
from app.modules.assets.models import Asset
from app.modules.assets.ownership import service as ownership_service
from app.modules.audit.models import AuditEvent
from app.modules.audit.service import hash_audit_value
from app.modules.scans.models import Scan
from app.modules.scans.schemas import DiscoveryScanCreate
from app.modules.scans import service as scans_service
from app.modules.users.schemas import RoleEnum, UserCreate, UserUpdate
from app.modules.users import service as users_service
from app.modules.vulnerabilities.models import Vulnerability
from app.modules.vulnerabilities.schemas import VulnerabilityUpdate
from app.modules.vulnerabilities import service as vuln_service
from tests.conftest import ADMIN_A_ID, TENANT_A_ID

pytestmark = pytest.mark.integration


async def test_auth_login_success_and_logout_emit_audit_events(
    client: AsyncClient, db_session: AsyncSession, seed_data
) -> None:
    resp = await client.post(
        "/api/v1/auth/login",
        json={"email": "admin@alpha.test", "password": "AdminAlpha123!"},
    )
    assert resp.status_code == 200
    token = resp.json()["access_token"]

    await set_tenant_context(db_session, UUID(TENANT_A_ID), is_superadmin=False)
    login_events = (
        await db_session.execute(
            select(AuditEvent).where(AuditEvent.action == "auth.login_succeeded")
        )
    ).scalars().all()
    assert len(login_events) >= 1
    assert login_events[-1].actor_user_id == UUID(ADMIN_A_ID)
    assert login_events[-1].ip_hash is not None

    logout_resp = await client.post(
        "/api/v1/auth/logout",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert logout_resp.status_code == 200

    logout_events = (
        await db_session.execute(
            select(AuditEvent).where(AuditEvent.action == "auth.logout")
        )
    ).scalars().all()
    assert len(logout_events) >= 1
    assert logout_events[-1].actor_user_id == UUID(ADMIN_A_ID)


async def test_auth_login_failed_emits_audit_event_without_plaintext_email(
    client: AsyncClient, db_session: AsyncSession, seed_data
) -> None:
    bad_email = "wrong-user@alpha.test"
    resp = await client.post(
        "/api/v1/auth/login",
        json={"email": bad_email, "password": "WrongPassword123!"},
    )
    assert resp.status_code == 401

    await set_tenant_context(db_session, None, is_superadmin=True)
    failed_events = (
        await db_session.execute(
            select(AuditEvent).where(AuditEvent.action == "auth.login_failed")
        )
    ).scalars().all()
    assert len(failed_events) >= 1
    ev = failed_events[-1]
    assert ev.event_metadata.get("email_hash") == hash_audit_value(
        bad_email, purpose="email"
    )
    assert bad_email not in str(ev.event_metadata)


async def test_auth_login_rate_limited_emits_audit_event_with_identical_response(
    client: AsyncClient, db_session: AsyncSession, seed_data, monkeypatch
) -> None:
    from app.core.config import settings
    from app.core.rate_limit import LockoutStatus, RateLimiter

    locked_email = "locked-out@alpha.test"

    async def _locked_check(self: RateLimiter, ip: str, email: str) -> LockoutStatus:
        return LockoutStatus(is_locked=True, retry_after=300, failures=10)

    monkeypatch.setattr(settings, "RATE_LIMIT_ENABLED", True)
    monkeypatch.setattr(RateLimiter, "check", _locked_check)
    resp = await client.post(
        "/api/v1/auth/login",
        json={"email": locked_email, "password": "AnyPassword123!"},
    )

    assert resp.status_code == 401
    assert resp.json() == {"detail": "Credenciales incorrectas"}

    await set_tenant_context(db_session, None, is_superadmin=True)
    failed_events = (
        await db_session.execute(
            select(AuditEvent).where(AuditEvent.action == "auth.login_failed")
        )
    ).scalars().all()
    matching = [
        ev
        for ev in failed_events
        if ev.event_metadata.get("email_hash")
        == hash_audit_value(locked_email, purpose="email")
    ]
    assert len(matching) == 1
    ev = matching[0]
    assert ev.event_metadata.get("reason") == "rate_limited"
    assert ev.ip_hash is not None
    assert locked_email not in str(ev.event_metadata)


async def test_auth_login_rate_limit_redis_error_emits_audit_event(
    client: AsyncClient, db_session: AsyncSession, seed_data, monkeypatch
) -> None:
    from redis.exceptions import RedisError

    from app.core.config import settings
    from app.core.rate_limit import RateLimiter

    outage_email = "redis-outage@alpha.test"

    async def _failing_check(self: RateLimiter, ip: str, email: str) -> None:
        raise RedisError("redis unavailable")

    monkeypatch.setattr(settings, "RATE_LIMIT_ENABLED", True)
    monkeypatch.setattr(RateLimiter, "check", _failing_check)
    resp = await client.post(
        "/api/v1/auth/login",
        json={"email": outage_email, "password": "AnyPassword123!"},
    )

    assert resp.status_code == 401
    assert resp.json() == {"detail": "Credenciales incorrectas"}

    await set_tenant_context(db_session, None, is_superadmin=True)
    failed_events = (
        await db_session.execute(
            select(AuditEvent).where(AuditEvent.action == "auth.login_failed")
        )
    ).scalars().all()
    matching = [
        ev
        for ev in failed_events
        if ev.event_metadata.get("email_hash")
        == hash_audit_value(outage_email, purpose="email")
    ]
    assert len(matching) == 1
    ev = matching[0]
    assert ev.event_metadata.get("reason") == "rate_limit_unavailable"
    assert ev.ip_hash is not None
    assert outage_email not in str(ev.event_metadata)


async def test_user_create_and_role_change_emit_audit_events(
    db_session: AsyncSession, seed_data
) -> None:
    await set_tenant_context(db_session, UUID(TENANT_A_ID), is_superadmin=False)
    created = await users_service.create_user(
        UserCreate(
            email="new-audit-user@alpha.test",
            password="StrongPassword123!",
            full_name="Audit Test User",
            role=RoleEnum.viewer,
            tenant_id=UUID(TENANT_A_ID),
        ),
        db_session,
    )
    assert created.role == "viewer"

    created_events = (
        await db_session.execute(
            select(AuditEvent).where(
                AuditEvent.action == "user.created",
                AuditEvent.target_id == str(created.id),
            )
        )
    ).scalars().all()
    assert len(created_events) == 1

    fake_redis = AsyncMock()
    updated = await users_service.update_user(
        current_user=seed_data["admin_a"],
        target=created,
        data=UserUpdate(role=RoleEnum.analyst),
        db=db_session,
        redis=fake_redis,
    )
    assert updated.role == "analyst"

    role_events = (
        await db_session.execute(
            select(AuditEvent).where(
                AuditEvent.action == "user.role_changed",
                AuditEvent.target_id == str(created.id),
            )
        )
    ).scalars().all()
    assert len(role_events) == 1
    assert role_events[0].event_metadata == {
        "from_role": "viewer",
        "to_role": "analyst",
    }


async def test_ownership_verify_and_revoke_emit_audit_events(
    db_session: AsyncSession, seed_data
) -> None:
    await set_tenant_context(db_session, UUID(TENANT_A_ID), is_superadmin=False)
    asset = Asset(
        tenant_id=UUID(TENANT_A_ID),
        asset_type="domain",
        value="audit-verify.example.com",
        status="active",
    )
    db_session.add(asset)
    await db_session.flush()

    decl = await ownership_service.declare_ownership(
        asset.id,
        method="dns_txt",
        declared_by_user_id=UUID(ADMIN_A_ID),
        tenant_id=UUID(TENANT_A_ID),
        db=db_session,
    )

    async def _txt_ok(_name: str) -> list[str]:
        return [f"soc360-verify={decl.token}"]

    async def _resolve(_host: str) -> list[str]:
        return ["10.0.0.7"]

    verified = await ownership_service.verify_ownership(
        asset.id,
        tenant_id=UUID(TENANT_A_ID),
        db=db_session,
        txt_lookup=_txt_ok,
        resolver=_resolve,
    )
    assert verified.status == "verified"

    verify_events = (
        await db_session.execute(
            select(AuditEvent).where(
                AuditEvent.action == "asset.ownership_verified",
                AuditEvent.target_id == str(asset.id),
            )
        )
    ).scalars().all()
    assert len(verify_events) == 1

    revoked = await ownership_service.revoke_ownership(
        asset.id,
        tenant_id=UUID(TENANT_A_ID),
        db=db_session,
    )
    assert revoked.status == "revoked"

    revoke_events = (
        await db_session.execute(
            select(AuditEvent).where(
                AuditEvent.action == "asset.ownership_revoked",
                AuditEvent.target_id == str(asset.id),
            )
        )
    ).scalars().all()
    assert len(revoke_events) == 1


async def test_scan_create_and_vulnerability_status_change_emit_audit_events(
    db_session: AsyncSession, seed_data
) -> None:
    await set_tenant_context(db_session, UUID(TENANT_A_ID), is_superadmin=False)
    asset = Asset(
        tenant_id=UUID(TENANT_A_ID),
        asset_type="domain",
        value="audit-scan.example.com",
        status="active",
    )
    db_session.add(asset)
    await db_session.flush()

    fake_bus = AsyncMock()
    scan = await scans_service.create_scan(
        data=DiscoveryScanCreate(
            tenant_id=UUID(TENANT_A_ID),
            asset_id=asset.id,
            name="Audit Test Scan",
            type="discovery",
            config={"host_discovery": True},
        ),
        tenant_id=UUID(TENANT_A_ID),
        db=db_session,
        event_bus=fake_bus,
    )
    assert isinstance(scan, Scan)

    scan_events = (
        await db_session.execute(
            select(AuditEvent).where(
                AuditEvent.action == "scan.created",
                AuditEvent.target_id == str(scan.id),
            )
        )
    ).scalars().all()
    assert len(scan_events) == 1

    vuln = Vulnerability(
        tenant_id=UUID(TENANT_A_ID),
        scan_id=scan.id,
        title="Test CVE",
        severity="high",
        status="open",
    )
    db_session.add(vuln)
    await db_session.flush()

    updated_vuln = await vuln_service.update_vulnerability(
        vulnerability_id=vuln.id,
        data=VulnerabilityUpdate(status="fixed"),
        tenant_id=UUID(TENANT_A_ID),
        db=db_session,
        event_bus=fake_bus,
    )
    assert updated_vuln is not None
    assert updated_vuln.status == "fixed"

    vuln_events = (
        await db_session.execute(
            select(AuditEvent).where(
                AuditEvent.action == "vulnerability.status_changed",
                AuditEvent.target_id == str(vuln.id),
            )
        )
    ).scalars().all()
    assert len(vuln_events) == 1
    assert vuln_events[0].event_metadata == {
        "from_status": "open",
        "to_status": "fixed",
    }


async def test_http_user_create_records_user_actor(
    client: AsyncClient,
    db_session: AsyncSession,
    seed_data,
    admin_a_headers: dict[str, str],
) -> None:
    resp = await client.post(
        "/api/v1/users/",
        headers=admin_a_headers,
        json={
            "email": "actor-check@alpha.test",
            "password": "StrongPassword123!",
            "full_name": "Actor Check",
            "role": "viewer",
            "tenant_id": TENANT_A_ID,
        },
    )
    assert resp.status_code == 201, resp.text
    created_id = resp.json()["id"]

    await set_tenant_context(db_session, UUID(TENANT_A_ID), is_superadmin=False)
    events = (
        await db_session.execute(
            select(AuditEvent).where(
                AuditEvent.action == "user.created",
                AuditEvent.target_id == created_id,
            )
        )
    ).scalars().all()
    assert len(events) == 1
    assert events[0].actor_type == "user"
    assert events[0].actor_user_id == UUID(ADMIN_A_ID)


async def test_http_scan_create_records_user_actor(
    client: AsyncClient,
    db_session: AsyncSession,
    seed_data,
    admin_a_headers: dict[str, str],
) -> None:
    await set_tenant_context(db_session, UUID(TENANT_A_ID), is_superadmin=False)
    asset = Asset(
        tenant_id=UUID(TENANT_A_ID),
        asset_type="domain",
        value="actor-scan.example.com",
        status="active",
    )
    db_session.add(asset)
    await db_session.flush()

    resp = await client.post(
        "/api/v1/scans/",
        headers=admin_a_headers,
        json={
            "name": "Actor check scan",
            "type": "discovery",
            "asset_id": str(asset.id),
            "tenant_id": TENANT_A_ID,
            "config": {"host_discovery": True},
        },
    )
    assert resp.status_code == 201, resp.text
    scan_id = resp.json()["id"]

    await set_tenant_context(db_session, UUID(TENANT_A_ID), is_superadmin=False)
    events = (
        await db_session.execute(
            select(AuditEvent).where(
                AuditEvent.action == "scan.created",
                AuditEvent.target_id == scan_id,
            )
        )
    ).scalars().all()
    assert len(events) == 1
    assert events[0].actor_type == "user"
    assert events[0].actor_user_id == UUID(ADMIN_A_ID)


async def test_http_vulnerability_status_change_records_user_actor(
    client: AsyncClient,
    db_session: AsyncSession,
    seed_data,
    admin_a_headers: dict[str, str],
) -> None:
    await set_tenant_context(db_session, UUID(TENANT_A_ID), is_superadmin=False)
    asset = Asset(
        tenant_id=UUID(TENANT_A_ID),
        asset_type="domain",
        value="actor-vuln.example.com",
        status="active",
    )
    db_session.add(asset)
    await db_session.flush()
    scan = Scan(
        tenant_id=UUID(TENANT_A_ID),
        asset_id=asset.id,
        name="Actor vuln scan",
        scan_type="discovery",
        status="completed",
        config={"targets": ["actor-vuln.example.com"]},
    )
    db_session.add(scan)
    await db_session.flush()
    vuln = Vulnerability(
        tenant_id=UUID(TENANT_A_ID),
        scan_id=scan.id,
        title="Actor Vuln CVE",
        severity="high",
        status="open",
    )
    db_session.add(vuln)
    await db_session.flush()

    resp = await client.patch(
        f"/api/v1/vulnerabilities/{vuln.id}",
        headers=admin_a_headers,
        json={"status": "fixed"},
    )
    assert resp.status_code == 200, resp.text

    await set_tenant_context(db_session, UUID(TENANT_A_ID), is_superadmin=False)
    events = (
        await db_session.execute(
            select(AuditEvent).where(
                AuditEvent.action == "vulnerability.status_changed",
                AuditEvent.target_id == str(vuln.id),
            )
        )
    ).scalars().all()
    assert len(events) == 1
    assert events[0].actor_type == "user"
    assert events[0].actor_user_id == UUID(ADMIN_A_ID)


async def test_http_ownership_verify_records_user_actor(
    client: AsyncClient,
    db_session: AsyncSession,
    seed_data,
    admin_a_headers: dict[str, str],
) -> None:
    from app.modules.assets.ownership import router as ownership_router

    await set_tenant_context(db_session, UUID(TENANT_A_ID), is_superadmin=False)
    asset = Asset(
        tenant_id=UUID(TENANT_A_ID),
        asset_type="domain",
        value="actor-own-verify.example.com",
        status="active",
    )
    db_session.add(asset)
    await db_session.flush()

    decl = await ownership_service.declare_ownership(
        asset.id,
        method="dns_txt",
        tenant_id=UUID(TENANT_A_ID),
        declared_by_user_id=UUID(ADMIN_A_ID),
        db=db_session,
    )
    expected_token = decl.token
    assert expected_token is not None

    async def _txt_lookup(_host: str) -> list[str]:
        return [f"soc360-verify={expected_token}"]

    async def _resolver(_host: str) -> list[str]:
        return ["10.0.0.7"]

    app = client._transport.app  # type: ignore[attr-defined]
    app.dependency_overrides[ownership_router.get_txt_lookup] = lambda: _txt_lookup
    app.dependency_overrides[ownership_router.get_target_resolver] = lambda: _resolver
    try:
        resp = await client.post(
            f"/api/v1/assets/{asset.id}/ownership/verify",
            headers=admin_a_headers,
        )
    finally:
        app.dependency_overrides.pop(ownership_router.get_txt_lookup, None)
        app.dependency_overrides.pop(ownership_router.get_target_resolver, None)

    assert resp.status_code == 200, resp.text

    await set_tenant_context(db_session, UUID(TENANT_A_ID), is_superadmin=False)
    events = (
        await db_session.execute(
            select(AuditEvent).where(
                AuditEvent.action == "asset.ownership_verified",
                AuditEvent.target_id == str(asset.id),
            )
        )
    ).scalars().all()
    assert len(events) == 1
    assert events[0].actor_type == "user"
    assert events[0].actor_user_id == UUID(ADMIN_A_ID)


async def test_http_ownership_revoke_records_user_actor(
    client: AsyncClient,
    db_session: AsyncSession,
    seed_data,
    admin_a_headers: dict[str, str],
) -> None:
    await set_tenant_context(db_session, UUID(TENANT_A_ID), is_superadmin=False)
    asset = Asset(
        tenant_id=UUID(TENANT_A_ID),
        asset_type="domain",
        value="actor-own-revoke.example.com",
        status="active",
    )
    db_session.add(asset)
    await db_session.flush()
    await ownership_service.declare_ownership(
        asset.id,
        method="dns_txt",
        tenant_id=UUID(TENANT_A_ID),
        declared_by_user_id=UUID(ADMIN_A_ID),
        db=db_session,
    )

    resp = await client.post(
        f"/api/v1/assets/{asset.id}/ownership/revoke",
        headers=admin_a_headers,
    )
    assert resp.status_code == 200, resp.text

    await set_tenant_context(db_session, UUID(TENANT_A_ID), is_superadmin=False)
    events = (
        await db_session.execute(
            select(AuditEvent).where(
                AuditEvent.action == "asset.ownership_revoked",
                AuditEvent.target_id == str(asset.id),
            )
        )
    ).scalars().all()
    assert len(events) == 1
    assert events[0].actor_type == "user"
    assert events[0].actor_user_id == UUID(ADMIN_A_ID)
