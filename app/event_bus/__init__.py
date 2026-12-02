"""Event bus abstraction for Redis Streams.

Provides EventBus (publisher) and EventConsumer (consumer group) classes
that wrap Redis Streams primitives with typed Pydantic event schemas.
"""
from __future__ import annotations

from app.event_bus._helpers import (  # noqa: F401
    _INFLIGHT_DLQ,
    _RETRY_COUNT_KEY,
    _RETRY_HASH_FIELD,
    _retry_key,
    drain_dlq_tasks,
)
from app.event_bus.bus import (  # noqa: F401
    EventBus,
)
from app.event_bus.consumer import (  # noqa: F401
    EventConsumer,
)

EVIDENCE_CONSUMER_GROUP = "evidence-collectors"
EVIDENCE_SUBSCRIBED_EVENTS: tuple[str, ...] = (
    "ownership.verified",
    "scan.completed",
    "vulnerability.status_changed",
    "email_posture.checked",
    "threat_intel.kev_exposure",
)

SHARING_CONSUMER_GROUP = "sharing-projections"
SHARING_SUBSCRIBED_EVENTS: tuple[str, ...] = (
    "evidence.recorded",
    "asset.deleted",
)

NOTIFICATIONS_CONSUMER_GROUP = "notifications-cascade"
NOTIFICATIONS_SUBSCRIBED_EVENTS: tuple[str, ...] = (
    "kev.entry_added",
    "vulnerability.created",
)
