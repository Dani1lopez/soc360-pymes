"""Asset validator matrix, SQLAlchemy-layer uniqueness and the service contract, checked against the real database."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock

import pytest


def _mock_quota_execute(max_assets: int = 10, current: int = 0) -> AsyncMock:
    """Stub ``db.execute`` for the tenant lock and asset count queries."""
    from types import SimpleNamespace

    tenant_res = MagicMock()
    tenant_res.scalar_one_or_none.return_value = SimpleNamespace(max_assets=max_assets)
    count_res = MagicMock()
    count_res.scalar_one.return_value = current
    return AsyncMock(side_effect=[tenant_res, count_res])


# ---------------------------------------------------------------------------


class TestAssetValidatorsFullMatrix:
    """Validator cases that are not exact-value rows (see TestAssetValidators)."""

    def test_validate_web_app_happy_accepts_https_url_with_path_and_query(
        self,
    ) -> None:
        from app.modules.assets.service import _validate_asset_value

        canonical = _validate_asset_value("web_app", "https://app.example.com/path?q=1")
        # Pydantic HttpUrl canonicalizes the scheme + host; the slice does
        # not require the path/query to be preserved verbatim, only that the
        # input is accepted and returns a valid http(s) string.
        assert canonical.startswith("https://app.example.com")
        assert "?" not in canonical or "q=1" in canonical


# ---------------------------------------------------------------------------
# T10.2 — SQLAlchemy uniqueness (live DB integration test)
# ---------------------------------------------------------------------------
# Reuses the ``db_session`` + ``seed_data`` fixtures from tests/conftest.py
# to drive two INSERTs against the real ``assets`` table and assert that
# the unique constraint fires with the expected name.
class TestAssetUniquenessAtSQLAlchemyLayer:
    """SQLAlchemy-level uniqueness test for ``uq_assets_tenant_type_value``.

    The asyncpg driver raises IntegrityError whose ``orig.constraint_name``
    is ``uq_assets_tenant_type_value``. This test guards the contract
    directly against the live database (no in-memory mocking) so the
    constraint is exercised exactly the way production code will hit it.
    """

    @pytest.mark.asyncio
    async def test_duplicate_insert_raises_integrity_error_with_constraint_name(
        self, db_session, seed_data
    ) -> None:
        from sqlalchemy.exc import IntegrityError

        from app.core.database import set_tenant_context
        from app.modules.assets.models import Asset

        tenant_a = seed_data["tenant_a"]
        await set_tenant_context(db_session, tenant_a.id, is_superadmin=False)
        # Two rows: identical (tenant_id, asset_type, value).
        first = Asset(
            tenant_id=tenant_a.id,
            asset_type="ip",
            value="192.0.2.42",
        )
        second = Asset(
            tenant_id=tenant_a.id,
            asset_type="ip",
            value="192.0.2.42",
        )

        db_session.add(first)
        await db_session.flush()
        db_session.add(second)

        with pytest.raises(IntegrityError) as exc_info:
            await db_session.flush()

        orig = exc_info.value.orig
        assert orig is not None
        # SQLAlchemy's asyncpg adapter wraps the driver exception and
        # only preserves the SQLSTATE code. The constraint name is
        # surfaced through the error message string, which is exactly
        # what ``_is_duplicate_constraint_error`` in service.py uses as
        # its fallback. We assert both: pgcode == '23505' AND the
        # constraint name appears in the message body.
        assert getattr(orig, "pgcode", None) == "23505"
        assert "uq_assets_tenant_type_value" in str(orig)


# ---------------------------------------------------------------------------
# T10.3 — Service purity (extended)
# ---------------------------------------------------------------------------
# This class extends the prior T10.3 subset by covering:
# * flush → commit → publish call ordering for create_asset;
# * list_assets ordering (created_at DESC, id DESC);
# * update_asset changed_fields for both fields in stable order;
# * delete_asset returns False (the 404-equivalent contract) when the
#   asset is missing in the visible scope.
class TestAssetServiceFullContract:
    """RED tests for service-level invariants required by T10.3."""

    @pytest.mark.asyncio
    async def test_create_asset_calls_flush_then_commit_then_publish_in_order(
        self,
    ) -> None:
        """flush → commit → publish(stream='asset.events') MUST be the order.

        The contract (design.md D-005) is: capture-after-flush /
        publish-after-commit. Reversing flush and commit, or publishing
        before commit, would leak phantom events on rollback.
        """
        from app.modules.assets import service
        from app.modules.assets.schemas import IpAssetCreate

        db = MagicMock()
        db.execute = _mock_quota_execute()
        db.add = MagicMock()
        db.commit = AsyncMock()
        db.refresh = AsyncMock()

        call_log: list[str] = []

        async def _flush() -> None:
            call_log.append("flush")
            obj = db.add.call_args.args[0]
            if getattr(obj, "id", None) is None:
                obj.id = uuid.uuid4()
            now = datetime.now(timezone.utc)
            if getattr(obj, "created_at", None) is None:
                obj.created_at = now
            if getattr(obj, "updated_at", None) is None:
                obj.updated_at = now

        async def _commit() -> None:
            call_log.append("commit")

        db.flush = AsyncMock(side_effect=_flush)
        db.commit = AsyncMock(side_effect=_commit)

        event_bus = MagicMock()

        async def _publish(event, **kwargs):  # type: ignore[no-untyped-def]
            call_log.append("publish")
            return b"stream-id"

        event_bus.publish = AsyncMock(side_effect=_publish)

        data = IpAssetCreate(
            tenant_id=uuid.uuid4(),
            value="192.0.2.50",
            type="ip",
        )
        await service.create_asset(
            data=data, tenant_id=data.tenant_id, db=db, event_bus=event_bus
        )

        assert call_log == [
            "flush",
            "commit",
            "publish",
        ], f"Expected flush→commit→publish ordering; got {call_log!r}"
        # stream= override MUST be asset.events.
        assert event_bus.publish.await_args.kwargs["stream"] == "asset.events"

    @pytest.mark.asyncio
    async def test_list_assets_uses_created_at_desc_then_id_desc(
        self, db_session, seed_data
    ) -> None:
        """list_assets MUST order items by created_at DESC, id DESC.

        Drives the real ``list_assets`` against ``db_session`` so the
        ORDER BY clause is exercised against PostgreSQL itself. Inserts
        three rows with explicit, monotonically-increasing timestamps
        then asserts the returned order is newest-first.
        """
        from app.core.database import set_tenant_context
        from app.modules.assets import service
        from app.modules.assets.models import Asset

        tenant_a = seed_data["tenant_a"]
        await set_tenant_context(db_session, tenant_a.id, is_superadmin=False)

        # Insert three assets with explicit, distinct timestamps.
        base_ts = datetime.now(timezone.utc)
        rows = [
            Asset(
                tenant_id=tenant_a.id,
                asset_type="ip",
                value="192.0.2.11",
                created_at=base_ts + timedelta(microseconds=0),
            ),
            Asset(
                tenant_id=tenant_a.id,
                asset_type="ip",
                value="192.0.2.12",
                created_at=base_ts + timedelta(microseconds=100),
            ),
            Asset(
                tenant_id=tenant_a.id,
                asset_type="ip",
                value="192.0.2.13",
                created_at=base_ts + timedelta(microseconds=200),
            ),
        ]
        for row in rows:
            db_session.add(row)
        await db_session.flush()
        await db_session.commit()

        items, total = await service.list_assets(
            tenant_id=tenant_a.id, db=db_session, limit=10, offset=0
        )
        # All three are visible (the seed_data only inserts tenants and
        # users, never assets) so the total reflects this test only.
        assert total == 3
        assert [item.value for item in items] == [
            "192.0.2.13",
            "192.0.2.12",
            "192.0.2.11",
        ]

    @pytest.mark.asyncio
    async def test_update_asset_changed_fields_lists_both_keys_in_stable_order(
        self,
    ) -> None:
        """Updating BOTH ``type`` and ``value`` MUST emit ``["type", "value"]``.

        The ordering matches ``_public_field_names()`` so consumers can
        rely on a stable contract.
        """
        from app.modules.assets import service
        from app.modules.assets.schemas import AssetUpdate

        orm = MagicMock()
        orm.id = uuid.uuid4()
        orm.tenant_id = uuid.uuid4()
        orm.asset_type = "ip"
        orm.value = "192.0.2.10"
        orm.created_at = datetime.now(timezone.utc)
        orm.updated_at = datetime.now(timezone.utc)

        db = MagicMock()
        db.execute = AsyncMock(
            return_value=MagicMock(scalar_one_or_none=MagicMock(return_value=orm))
        )
        db.add = MagicMock()
        db.flush = AsyncMock()
        db.commit = AsyncMock()
        db.refresh = AsyncMock()
        event_bus = MagicMock()
        event_bus.publish = AsyncMock(return_value=b"stream-id")

        data = AssetUpdate(type="hostname", value="app.example.com")
        await service.update_asset(
            asset_id=orm.id,
            tenant_id=orm.tenant_id,
            data=data,
            db=db,
            event_bus=event_bus,
        )

        evt = event_bus.publish.await_args.args[0]
        assert evt.changed_fields == [
            "type",
            "value",
        ], f"Expected changed_fields=['type','value']; got {evt.changed_fields!r}"

    @pytest.mark.asyncio
    async def test_update_asset_persists_canonical_value(
        self, db_session, seed_data
    ) -> None:
        """A PATCH with a non-canonical value MUST store the canonical form.

        Regression for JD-002: ``update_asset`` discarded the return value of
        ``_validate_asset_value`` and persisted the raw input, so
        ``"2001:0DB8:0:0:0:0:0:1"`` could live next to the already-stored
        canonical ``"2001:db8::1"``. Both rows are the same asset logically,
        but ``uq_assets_tenant_type_value`` compares raw strings, so the
        uniqueness guarantee leaked.
        """
        from app.core.database import set_tenant_context
        from app.modules.assets import service
        from app.modules.assets.models import Asset
        from app.modules.assets.schemas import AssetUpdate

        tenant_a = seed_data["tenant_a"]
        await set_tenant_context(db_session, tenant_a.id, is_superadmin=False)
        asset = Asset(
            tenant_id=tenant_a.id,
            asset_type="ip",
            value="192.0.2.10",
        )
        db_session.add(asset)
        await db_session.flush()
        await db_session.commit()

        event_bus = MagicMock()
        event_bus.publish = AsyncMock(return_value=b"stream-id")

        updated = await service.update_asset(
            asset_id=asset.id,
            tenant_id=tenant_a.id,
            data=AssetUpdate(value="2001:0DB8:0:0:0:0:0:1"),
            db=db_session,
            event_bus=event_bus,
        )

        assert updated is not None
        assert updated.value == "2001:db8::1", (
            "PATCH MUST persist the canonical value; " f"got {updated.value!r}"
        )
        evt = event_bus.publish.await_args.args[0]
        assert evt.changed_fields == ["value"], (
            "a real value change MUST still be reported exactly once; "
            f"got {evt.changed_fields!r}"
        )

    @pytest.mark.asyncio
    async def test_update_asset_canonical_equivalent_is_a_noop(
        self, db_session, seed_data
    ) -> None:
        """A PATCH that only re-spells the same value MUST NOT report a change.

        Companion of JD-002: canonicalizing BEFORE the comparison keeps
        ``changed_fields`` truthful for logically identical values.
        """
        from app.core.database import set_tenant_context
        from app.modules.assets import service
        from app.modules.assets.models import Asset
        from app.modules.assets.schemas import AssetUpdate

        tenant_a = seed_data["tenant_a"]
        await set_tenant_context(db_session, tenant_a.id, is_superadmin=False)
        asset = Asset(
            tenant_id=tenant_a.id,
            asset_type="ip",
            value="2001:db8::1",
        )
        db_session.add(asset)
        await db_session.flush()
        await db_session.commit()

        event_bus = MagicMock()
        event_bus.publish = AsyncMock(return_value=b"stream-id")

        updated = await service.update_asset(
            asset_id=asset.id,
            tenant_id=tenant_a.id,
            data=AssetUpdate(value="2001:0db8:0:0:0:0:0:1"),
            db=db_session,
            event_bus=event_bus,
        )

        assert updated is not None
        assert updated.value == "2001:db8::1"
        evt = event_bus.publish.await_args.args[0]
        assert evt.changed_fields == [], (
            "a logically identical value MUST NOT be reported as changed; "
            f"got {evt.changed_fields!r}"
        )

    @pytest.mark.asyncio
    async def test_delete_asset_returns_false_when_asset_not_found(self) -> None:
        """delete_asset MUST return ``False`` when no row matches the scope.

        The router maps ``False`` to HTTP 404. Returning ``True`` or
        raising on miss would either leak existence (204 even when the
        resource was never visible) or break the documented contract.
        """
        from app.modules.assets import service

        db = MagicMock()
        db.execute = AsyncMock(
            return_value=MagicMock(scalar_one_or_none=MagicMock(return_value=None))
        )
        db.delete = AsyncMock()
        db.commit = AsyncMock()
        event_bus = MagicMock()
        event_bus.publish = AsyncMock()

        ok = await service.delete_asset(
            asset_id=uuid.uuid4(),
            tenant_id=uuid.uuid4(),
            db=db,
            event_bus=event_bus,
        )
        assert ok is False, "delete_asset MUST return False on miss"
        # No commit / no publish when the asset is not in scope.
        db.commit.assert_not_awaited()
        event_bus.publish.assert_not_awaited()
