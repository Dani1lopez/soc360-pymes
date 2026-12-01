"""Asset event schemas and the EventBus stream override for asset events."""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone

import pytest
from fakeredis.aioredis import FakeRedis


class TestAssetEventSchemas:
    """RED tests asserting each Asset* event in app/event_schemas.py carries
    the correct ``event_type`` literal and required payload fields."""

    def test_asset_created_event_serializes_with_event_type_literal(self) -> None:
        from app.event_schemas import AssetCreatedEvent

        tenant_id = uuid.uuid4()
        asset_id = uuid.uuid4()
        created_at = datetime.now(timezone.utc)
        evt = AssetCreatedEvent(
            event_id=uuid.uuid4(),
            tenant_id=tenant_id,
            asset_id=asset_id,
            type="ip",
            value="192.0.2.42",
            created_at=created_at,
        )
        assert evt.event_type == "asset.created"
        payload = json.loads(evt.model_dump_json())
        assert payload["event_type"] == "asset.created"
        assert payload["asset_id"] == str(asset_id)
        assert payload["type"] == "ip"
        assert payload["value"] == "192.0.2.42"
        assert payload["tenant_id"] == str(tenant_id)
        # created_at field is required and round-trips
        assert "created_at" in payload

    def test_asset_updated_event_carries_changed_fields_list(self) -> None:
        from app.event_schemas import AssetUpdatedEvent

        evt = AssetUpdatedEvent(
            event_id=uuid.uuid4(),
            tenant_id=uuid.uuid4(),
            asset_id=uuid.uuid4(),
            changed_fields=["type", "value"],
        )
        assert evt.event_type == "asset.updated"
        payload = json.loads(evt.model_dump_json())
        assert payload["event_type"] == "asset.updated"
        assert payload["changed_fields"] == ["type", "value"]

    def test_asset_deleted_event_carries_asset_id(self) -> None:
        from app.event_schemas import AssetDeletedEvent

        evt = AssetDeletedEvent(
            event_id=uuid.uuid4(),
            tenant_id=uuid.uuid4(),
            asset_id=uuid.uuid4(),
        )
        assert evt.event_type == "asset.deleted"
        payload = json.loads(evt.model_dump_json())
        assert payload["event_type"] == "asset.deleted"
        assert "asset_id" in payload
        # No spurious payload fields are emitted by the model:
        assert set(payload.keys()) >= {
            "event_id",
            "event_type",
            "tenant_id",
            "asset_id",
            "timestamp",
        }

    def test_asset_events_inherit_base_envelope(self) -> None:
        """Asset* events MUST inherit from BaseEvent (event_id + tenant_id)."""
        from app.event_schemas import (
            AssetCreatedEvent,
            AssetDeletedEvent,
            AssetUpdatedEvent,
            BaseEvent,
        )

        assert issubclass(AssetCreatedEvent, BaseEvent)
        assert issubclass(AssetUpdatedEvent, BaseEvent)
        assert issubclass(AssetDeletedEvent, BaseEvent)


# ---------------------------------------------------------------------------
# T7.2 — EventBus.publish stream override tests (RED → GREEN)
# ---------------------------------------------------------------------------
class TestEventBusPublishStreamOverride:
    """RED tests for EventBus.publish(event, stream=...)."""

    @pytest.mark.asyncio
    async def test_publish_with_stream_override_writes_to_named_stream(self) -> None:
        from app.event_bus import EventBus
        from app.event_schemas import AssetCreatedEvent

        client = FakeRedis(decode_responses=False)
        bus = EventBus(redis_client=client)
        try:
            evt = AssetCreatedEvent(
                event_id=uuid.uuid4(),
                tenant_id=uuid.uuid4(),
                asset_id=uuid.uuid4(),
                type="ip",
                value="192.0.2.10",
                created_at=datetime.now(timezone.utc),
            )
            msg_id = await bus.publish(evt, stream="asset.events")
            assert msg_id is not None

            # Override stream holds the entry; default stream does not.
            override_len = await client.xlen("asset.events")
            default_len = await client.xlen("events:asset.created")
            assert (
                override_len == 1
            ), f"stream= override MUST write to 'asset.events', got len={override_len}."
            assert default_len == 0, (
                "Publishing with stream= override MUST NOT write to the default "
                "F1 stream 'events:asset.created'."
            )
        finally:
            await client.aclose()

    @pytest.mark.asyncio
    async def test_publish_without_stream_override_uses_default_stream(self) -> None:
        from app.event_bus import EventBus
        from app.event_schemas import AssetCreatedEvent

        client = FakeRedis(decode_responses=False)
        bus = EventBus(redis_client=client)
        try:
            evt = AssetCreatedEvent(
                event_id=uuid.uuid4(),
                tenant_id=uuid.uuid4(),
                asset_id=uuid.uuid4(),
                type="ip",
                value="192.0.2.11",
                created_at=datetime.now(timezone.utc),
            )
            msg_id = await bus.publish(evt)  # no stream= override
            assert msg_id is not None
            default_len = await client.xlen("events:asset.created")
            override_len = await client.xlen("asset.events")
            assert default_len == 1, (
                f"Without stream= override, MUST use F1 default stream, "
                f"got len={default_len}."
            )
            assert (
                override_len == 0
            ), "Without stream= override, MUST NOT auto-publish to 'asset.events'."
        finally:
            await client.aclose()

    @pytest.mark.asyncio
    async def test_publish_with_stream_override_persists_event_type_field(self) -> None:
        from app.event_bus import EventBus
        from app.event_schemas import AssetCreatedEvent

        client = FakeRedis(decode_responses=False)
        bus = EventBus(redis_client=client)
        try:
            evt = AssetCreatedEvent(
                event_id=uuid.uuid4(),
                tenant_id=uuid.uuid4(),
                asset_id=uuid.uuid4(),
                type="hostname",
                value="app.example.com",
                created_at=datetime.now(timezone.utc),
            )
            await bus.publish(evt, stream="asset.events")

            entries = await client.xrange("asset.events")
            assert entries, "asset.events stream MUST contain the published entry."
            _msg_id, fields = entries[0]

            def _decode(value: object) -> str:
                return value.decode() if isinstance(value, bytes) else value  # type: ignore[union-attr]

            decoded = {_decode(k): _decode(v) for k, v in fields.items()}
            assert decoded["event_type"] == "asset.created"
            assert decoded["type"] == "hostname"
            assert decoded["value"] == "app.example.com"
            assert decoded["asset_id"] == str(evt.asset_id)
        finally:
            await client.aclose()


# ---------------------------------------------------------------------------
# T10.1 — Validator helper (subset) and T3 schemas tests (RED → GREEN)
# ---------------------------------------------------------------------------
