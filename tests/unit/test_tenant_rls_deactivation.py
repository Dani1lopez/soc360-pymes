"""Unit tests for tenant admin RLS sessions and the deactivation lock."""

from __future__ import annotations

import inspect
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest

from app.core.outage import _FLOW_ID_AUTH_TENANT_DEACTIVATE_LOCK
from app.dependencies import lock_deps
from app.dependencies.auth import require_superadmin
from app.dependencies.db_deps import get_db_with_tenant
from app.modules.tenants import router as tenants_router
from app.modules.tenants import schemas as tenant_schemas


def test_tenant_admin_routes_use_rls_session_and_superadmin_first() -> None:
    for fn in (
        tenants_router.create_tenant,
        tenants_router.list_tenants,
        tenants_router.update_tenant,
    ):
        assert fn.__annotations__["db"] == "DBWithTenantDep"
    assert (
        tenants_router.deactivate_tenant.__annotations__["db"]
        == "TenantDeactivationDBDep"
    )

    params = inspect.signature(lock_deps.get_tenant_deactivation_db).parameters
    names = list(params)
    assert params["_current_user"].default.dependency is require_superadmin
    assert params["db"].default.dependency is get_db_with_tenant
    assert names.index("_current_user") < names.index("db")
    assert names.index("_current_user") < names.index("redis")


class _LockSpy:
    def __init__(self, events: list[str]) -> None:
        self.events = events
        self.kwargs: dict[str, object] | None = None

    def __call__(self, **kwargs: object) -> _LockSpy:
        self.kwargs = kwargs
        return self

    async def __aenter__(self) -> None:
        self.events.append("lock_enter")

    async def __aexit__(self, exc_type: object, exc: object, tb: object) -> bool:
        self.events.append("lock_exit")
        return False


@pytest.mark.asyncio
async def test_update_tenant_without_deactivation_takes_no_lock(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    events: list[str] = []
    lock = _LockSpy(events)
    tenant = SimpleNamespace()
    service_update = AsyncMock(return_value=tenant)
    monkeypatch.setattr(tenants_router, "acquire_dist_lock", lock)
    monkeypatch.setattr(tenants_router.service, "update_tenant", service_update)
    monkeypatch.setattr(
        tenants_router.schemas.TenantResponse,
        "model_validate",
        classmethod(lambda cls, obj: obj),
    )

    result = await tenants_router.update_tenant(
        uuid4(),
        tenant_schemas.TenantUpdate(name="Renamed"),
        db=MagicMock(),
        redis=MagicMock(),
        current_user=MagicMock(),
    )

    assert result is tenant
    assert lock.kwargs is None
    assert events == []
    service_update.assert_awaited_once()


@pytest.mark.asyncio
async def test_update_tenant_deactivation_commits_inside_lock(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    events: list[str] = []
    lock = _LockSpy(events)
    db = MagicMock()
    db.commit = AsyncMock(side_effect=lambda: events.append("commit"))
    db.rollback = AsyncMock(side_effect=lambda: events.append("rollback"))
    tenant = SimpleNamespace()
    monkeypatch.setattr(tenants_router, "acquire_dist_lock", lock)
    monkeypatch.setattr(
        tenants_router.service, "update_tenant", AsyncMock(return_value=tenant)
    )
    monkeypatch.setattr(
        tenants_router.schemas.TenantResponse,
        "model_validate",
        classmethod(lambda cls, obj: obj),
    )

    await tenants_router.update_tenant(
        uuid4(),
        tenant_schemas.TenantUpdate(is_active=False),
        db=db,
        redis=MagicMock(),
        current_user=MagicMock(),
    )

    assert lock.kwargs is not None
    assert lock.kwargs["flow_id"] == _FLOW_ID_AUTH_TENANT_DEACTIVATE_LOCK
    assert events == ["lock_enter", "commit", "lock_exit"]
    db.rollback.assert_not_awaited()


@pytest.mark.asyncio
async def test_update_tenant_deactivation_rolls_back_inside_lock_on_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    events: list[str] = []
    lock = _LockSpy(events)
    db = MagicMock()
    db.commit = AsyncMock(side_effect=lambda: events.append("commit"))
    db.rollback = AsyncMock(side_effect=lambda: events.append("rollback"))
    monkeypatch.setattr(tenants_router, "acquire_dist_lock", lock)
    monkeypatch.setattr(
        tenants_router.service,
        "update_tenant",
        AsyncMock(side_effect=RuntimeError("boom")),
    )

    with pytest.raises(RuntimeError, match="boom"):
        await tenants_router.update_tenant(
            uuid4(),
            tenant_schemas.TenantUpdate(is_active=False),
            db=db,
            redis=MagicMock(),
            current_user=MagicMock(),
        )

    assert events == ["lock_enter", "rollback", "lock_exit"]
    db.commit.assert_not_awaited()
