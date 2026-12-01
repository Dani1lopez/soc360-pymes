"""Asset service behaviour with a mocked session (quota, create, update)."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock

import pytest

from tests.helpers.sql import where_equalities


def _mock_quota_execute(max_assets: int = 10, current: int = 0) -> AsyncMock:
    """Stub ``db.execute`` for the tenant lock and asset count queries."""
    from types import SimpleNamespace

    tenant_res = MagicMock()
    tenant_res.scalar_one_or_none.return_value = SimpleNamespace(max_assets=max_assets)
    count_res = MagicMock()
    count_res.scalar_one.return_value = current
    return AsyncMock(side_effect=[tenant_res, count_res])


# ---------------------------------------------------------------------------
class TestAssetService:
    """RED tests for the asset service module-level functions."""

    @pytest.mark.asyncio
    async def test_create_asset_flushes_commits_and_publishes_to_stream(self) -> None:
        """create_asset MUST flush + commit, then publish(stream='asset.events')."""
        db = MagicMock()
        # AsyncMock for the async methods we'll exercise
        db.execute = _mock_quota_execute()
        db.add = MagicMock()
        db.commit = AsyncMock()
        db.refresh = AsyncMock()

        # db.flush must simulate SQLAlchemy's flush() behaviour: populate
        # server defaults (id, timestamps) on the model instance so the
        # event snapshot can be built.
        async def _flush() -> None:
            obj = db.add.call_args.args[0]
            if getattr(obj, "id", None) is None:
                obj.id = uuid.uuid4()
            now = datetime.now(timezone.utc)
            if getattr(obj, "created_at", None) is None:
                obj.created_at = now
            if getattr(obj, "updated_at", None) is None:
                obj.updated_at = now

        db.flush = AsyncMock(side_effect=_flush)
        event_bus = MagicMock()
        event_bus.publish = AsyncMock(return_value=b"stream-id")

        from app.modules.assets import service
        from app.modules.assets.schemas import IpAssetCreate

        data = IpAssetCreate(
            tenant_id=uuid.uuid4(),
            value="192.0.2.50",
            type="ip",
        )

        asset = await service.create_asset(
            data=data,
            tenant_id=data.tenant_id,
            db=db,
            event_bus=event_bus,
        )

        db.add.assert_called_once()
        db.flush.assert_awaited_once()
        db.commit.assert_awaited_once()
        event_bus.publish.assert_awaited_once()
        kwargs = event_bus.publish.await_args.kwargs
        assert kwargs.get("stream") == "asset.events"
        evt = event_bus.publish.await_args.args[0]
        assert getattr(evt, "event_type", None) == "asset.created"
        assert getattr(asset, "value", None) == "192.0.2.50"

    @pytest.mark.asyncio
    async def test_update_asset_changed_fields_lists_changed_keys(self) -> None:
        """update_asset's ``changed_fields`` MUST contain the public field
        names that actually changed.
        """
        orm = MagicMock()
        orm.id = uuid.uuid4()
        orm.tenant_id = uuid.uuid4()
        orm.asset_type = "ip"
        orm.value = "192.0.2.10"
        orm.created_at = datetime.now(timezone.utc)
        orm.updated_at = datetime.now(timezone.utc)

        db = MagicMock()
        execute_result = MagicMock(scalar_one_or_none=MagicMock(return_value=orm))
        db.execute = AsyncMock(return_value=execute_result)
        db.add = MagicMock()
        db.flush = AsyncMock()
        db.commit = AsyncMock()
        db.refresh = AsyncMock()
        event_bus = MagicMock()
        event_bus.publish = AsyncMock(return_value=b"stream-id")

        from app.modules.assets import service
        from app.modules.assets.schemas import AssetUpdate

        data = AssetUpdate(value="192.0.2.99")
        result = await service.update_asset(
            asset_id=orm.id,
            tenant_id=orm.tenant_id,
            data=data,
            db=db,
            event_bus=event_bus,
        )
        assert result is not None
        # The publish call MUST carry changed_fields containing 'value' only.
        kwargs = event_bus.publish.await_args.kwargs
        assert kwargs.get("stream") == "asset.events"
        evt = event_bus.publish.await_args.args[0]
        assert "value" in evt.changed_fields
        assert "type" not in evt.changed_fields

    @pytest.mark.asyncio
    async def test_delete_asset_returns_true_and_publishes(self) -> None:
        """delete_asset MUST publish asset.deleted on 'asset.events'."""
        orm = MagicMock()
        orm.id = uuid.uuid4()
        orm.tenant_id = uuid.uuid4()

        db = MagicMock()
        execute_result = MagicMock(scalar_one_or_none=MagicMock(return_value=orm))
        db.execute = AsyncMock(return_value=execute_result)
        db.delete = AsyncMock()
        db.commit = AsyncMock()
        event_bus = MagicMock()
        event_bus.publish = AsyncMock(return_value=b"stream-id")

        from app.modules.assets import service

        ok = await service.delete_asset(
            asset_id=orm.id,
            tenant_id=orm.tenant_id,
            db=db,
            event_bus=event_bus,
        )
        assert ok is True
        db.delete.assert_awaited_once_with(orm)
        event_bus.publish.assert_awaited_once()
        kwargs = event_bus.publish.await_args.kwargs
        assert kwargs.get("stream") == "asset.events"
        evt = event_bus.publish.await_args.args[0]
        assert getattr(evt, "event_type", None) == "asset.deleted"

    @pytest.mark.asyncio
    async def test_list_assets_returns_items_and_total_scoped_to_tenant(self) -> None:
        """list_assets MUST return (items, total) and filter both queries by tenant."""
        items = [MagicMock(), MagicMock()]
        db = MagicMock()
        # First execute = count, second execute = items.
        count_result = MagicMock(scalar_one=MagicMock(return_value=7))
        items_result = MagicMock()
        items_result.scalars = MagicMock(
            return_value=MagicMock(all=MagicMock(return_value=items))
        )
        db.execute = AsyncMock(side_effect=[count_result, items_result])

        from app.modules.assets import service

        tenant_id = uuid.uuid4()
        result_items, total = await service.list_assets(
            tenant_id=tenant_id,
            db=db,
            limit=10,
            offset=0,
        )
        assert total == 7
        assert list(result_items) == items
        statements = [call.args[0] for call in db.execute.await_args_list]
        assert len(statements) == 2
        for stmt in statements:
            assert where_equalities(stmt) == {"tenant_id": tenant_id}

    @pytest.mark.asyncio
    async def test_create_asset_duplicate_raises_domain_error(self) -> None:
        """create_asset MUST translate IntegrityError on uq constraint -> AssetDuplicateError."""
        from sqlalchemy.exc import IntegrityError

        from app.modules.assets import service
        from app.modules.assets.schemas import IpAssetCreate

        db = MagicMock()
        db.execute = _mock_quota_execute()
        db.add = MagicMock()
        # First flush raises IntegrityError, second flush (after rollback) succeeds.
        err = IntegrityError("INSERT", {}, Exception("uq_assets_tenant_type_value"))
        err.orig = MagicMock(constraint_name="uq_assets_tenant_type_value")
        db.flush = AsyncMock(side_effect=[err, None])
        db.commit = AsyncMock()
        db.refresh = AsyncMock()
        event_bus = MagicMock()
        event_bus.publish = AsyncMock()

        data = IpAssetCreate(
            tenant_id=uuid.uuid4(),
            value="192.0.2.10",
            type="ip",
        )
        with pytest.raises(service.AssetDuplicateError):
            await service.create_asset(
                data=data,
                tenant_id=data.tenant_id,
                db=db,
                event_bus=event_bus,
            )
        event_bus.publish.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_create_asset_raises_limit_exceeded_at_max_assets(self) -> None:
        """create_asset MUST raise AssetLimitExceededError when current >= max_assets."""
        from app.modules.assets import service
        from app.modules.assets.schemas import IpAssetCreate

        db = MagicMock()
        db.execute = _mock_quota_execute(max_assets=2, current=2)
        db.add = MagicMock()
        db.commit = AsyncMock()
        event_bus = MagicMock()
        event_bus.publish = AsyncMock()

        data = IpAssetCreate(
            tenant_id=uuid.uuid4(),
            value="192.0.2.10",
            type="ip",
        )
        with pytest.raises(service.AssetLimitExceededError):
            await service.create_asset(
                data=data,
                tenant_id=data.tenant_id,
                db=db,
                event_bus=event_bus,
            )
        db.add.assert_not_called()
        db.commit.assert_not_awaited()
        event_bus.publish.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_create_asset_raises_tenant_not_found_when_missing(self) -> None:
        """create_asset MUST raise AssetTenantNotFoundError when tenant is missing."""
        from app.modules.assets import service
        from app.modules.assets.schemas import IpAssetCreate

        tenant_res = MagicMock()
        tenant_res.scalar_one_or_none.return_value = None
        db = MagicMock()
        db.execute = AsyncMock(return_value=tenant_res)
        db.add = MagicMock()
        db.commit = AsyncMock()
        event_bus = MagicMock()
        event_bus.publish = AsyncMock()

        data = IpAssetCreate(
            tenant_id=uuid.uuid4(),
            value="192.0.2.10",
            type="ip",
        )
        with pytest.raises(service.AssetTenantNotFoundError):
            await service.create_asset(
                data=data,
                tenant_id=data.tenant_id,
                db=db,
                event_bus=event_bus,
            )
        db.add.assert_not_called()
        db.commit.assert_not_awaited()
        event_bus.publish.assert_not_awaited()


# ---------------------------------------------------------------------------
# T5 — require_any_role guard (RED → GREEN)
# ---------------------------------------------------------------------------
