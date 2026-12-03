"""EventBus (publisher) class.

Wraps Redis Streams primitives with typed Pydantic event schemas.
"""

# fmt: off
from __future__ import annotations

import asyncio
from datetime import datetime, timezone

from redis.asyncio import Redis
from redis.typing import EncodableT, FieldT

from app.core.config import settings
from app.core.logging import get_logger
from app.core.metrics import METRIC_CANCELLATION, METRIC_OUTAGES
from app.core.outage import classify_redis_error
from app.event_bus._helpers import (
    _RETRY_COUNT_KEY,
    _RETRY_HASH_FIELD,
    _retry_key,
)
from app.event_bus.consumer import EventConsumer
from app.event_schemas import BaseEvent

logger = get_logger(__name__)


class EventBus:
    """Publisher abstraction over Redis Streams XADD.

    Publishes typed events to streams named: {EVENT_STREAM_PREFIX}:{event_type}
    e.g. events:auth.login
    """

    def __init__(self, redis_client: Redis) -> None:
        """Initialize with a Redis client instance.

        Args:
            redis_client: An async Redis client (e.g. from get_redis_client()).
        """
        self._redis = redis_client

    def stream_name(self, event_type: str) -> str:
        """Return the full Redis key for a given event type.

        Args:
            event_type: Dot-namespaced event type, e.g. "auth.login".

        Returns:
            Full stream key, e.g. "events:auth.login".
        """
        return f"{settings.EVENT_STREAM_PREFIX}:{event_type}"

    async def publish(
            self,
            event: BaseEvent,
            *,
            flow: str | None = None,
            stream: str | None = None,
) -> bytes:
        """Publish a typed event to its corresponding stream.

        Args:
            event: A BaseEvent subclass (e.g. AuthLoginEvent).
            flow: Optional canonical FlowId used for observability labels.
            stream: Optional explicit Redis stream key. When provided, the
                event is XADD'd to this stream directly, bypassing the
                default ``stream_name(event.event_type)`` derivation.
                F1 callers omit ``stream`` to keep the historical default
                of ``{EVENT_STREAM_PREFIX}:{event_type}``.

        Returns:
            The Redis XADD message ID (bytes), e.g. b"1734567890123-0".

        Raises:
            RedisError: If the Redis write fails.
        """
        stream_key = (
            stream if stream is not None else self.stream_name(event.event_type)
        )
        # Serialize event to dict, converting UUID and datetime to strings
        # so Redis can handle them as string values.
        raw = event.model_dump()
        payload: dict[FieldT, EncodableT] = {
            k: str(v) if hasattr(v, "__str__") else v
            for k, v in raw.items()
            if v is not None
        }
        # XADD with bounded stream length (approximate)
        try:
            msg_id = await self._redis.xadd(
                stream_key,
                payload,
                maxlen=settings.EVENT_STREAM_MAXLEN,
                approximate=True,
            )
        except asyncio.CancelledError:
            if flow is not None:
                METRIC_CANCELLATION.labels(flow=flow).inc()
            raise
        except Exception as exc:
            if flow is not None:
                METRIC_OUTAGES.labels(flow=flow).inc()
            raise classify_redis_error(exc) from exc
        if flow is not None:
            logger.debug(
                "event_published",
                extra={"event_type": event.event_type, "flow": flow},
            )
        return msg_id

    @staticmethod
    async def _append_to_dlq(
        redis_client: Redis,
        stream: str,
        payload: dict,
    ) -> None:
        """Persist one DLQ record before the caller is allowed to ACK."""
        try:
            await redis_client.xadd(stream, payload)
        except Exception as exc:
            raise classify_redis_error(exc) from exc

    def get_consumer(self, consumer_name: str, event_type: str) -> EventConsumer:
        """Create a consumer for a specific event type.

        Args:
            consumer_name: Unique name for this consumer instance,
                           e.g. "worker-1", "consumer-abc".
            event_type: The event type to consume, e.g. "auth.login".

        Returns:
            An EventConsumer instance bound to this event type
            and the configured consumer group.
        """
        return EventConsumer(
            redis_client=self._redis,
            event_type=event_type,
            consumer_name=consumer_name,
            group_name=settings.EVENT_CONSUMER_GROUP,
        )

    @staticmethod
    async def _dispatch_event(
        event_type: str,
        data: dict,
        redis_client: Redis | None = None,
        message_id: str | None = None,
    ) -> bool:
        """Dispatch a consumed event to the appropriate handler by event_type.

        This method is idempotent, non-throwing, and extensible.
        Malformed events are logged and skipped without breaking the consumer loop.

        Retry logic: If handler raises an exception, retries up to EVENT_MAX_RETRIES times.
        After retry exhaustion, moves event to Dead Letter Queue (DLQ) stream.

        Issue #127: the retry count is persisted to a Redis hash keyed by
        `event_retry:{event_type}:{message_id}` so it survives consumer
        restarts, fail-overs, and rebalances. If `message_id` is not provided
        (e.g. unit tests), the function falls back to the in-memory data dict
        for backward compatibility.

        Args:
            event_type: The dot-namespaced event type, e.g. "auth.login".
            data: The event payload dict as read from Redis stream.
            redis_client: Optional Redis client for DLQ operations and the
                persistent retry counter.
            message_id: Optional Redis stream message id (e.g. "1234-0").
                When provided with a redis_client, the retry count is read
                from and written to a persistent Redis hash instead of the
                local data dict.

        Returns:
            True if handler succeeded (or no handler exists), False if moved to DLQ.
        """
        # Resolve the source of truth for the retry count. When we have a
        # message_id and a redis_client, read the persisted counter so it
        # survives consumer restarts. Otherwise fall back to the in-memory
        # data dict (backward compat for tests that don't provide message_id).
        # Both are needed for the persistent counter; bind them once so the
        # type checker sees them as non-None in the persistent path.
        persist_client = redis_client if message_id else None
        retry_key = _retry_key(event_type, message_id) if message_id else ""
        if persist_client is not None:
            try:
                persisted = await persist_client.hget(  # type: ignore[misc]  # redis-py async stubs
                    retry_key, _RETRY_HASH_FIELD
                )
                retry_count = int(persisted) if persisted is not None else 0
            except Exception:
                logger.warning(
                    "retry_count_read_failed_fallback_in_memory",
                    event_type=event_type,
                    reason="redis_error",
                )
                retry_count = int(data.get(_RETRY_COUNT_KEY, 0))
        else:
            retry_count = int(data.get(_RETRY_COUNT_KEY, 0))

        async def _cleanup_retry_key() -> None:
            """Best-effort DEL of the persistent retry counter."""
            if persist_client is None:
                return
            try:
                await persist_client.delete(retry_key)
            except Exception:
                logger.warning(
                    "retry_count_cleanup_failed",
                    event_type=event_type,
                    reason="redis_error",
                )

        try:
            if event_type in ("auth.login", "system.auth.login"):
                EventBus._handle_auth_login(data)
            else:
                logger.debug("no_handler_for_event_type", event_type=event_type)
            # Success: clear the persistent counter so a recycled message_id
            # starts fresh.
            await _cleanup_retry_key()
            return True
        except Exception as exc:
            if retry_count < settings.EVENT_MAX_RETRIES:
                # Retry: persist the incremented counter so it survives a
                # consumer restart. Fall back to in-memory if Redis is down.
                if persist_client is not None:
                    try:
                        # HINCRBY is atomic; refresh TTL on each increment.
                        new_count = await persist_client.hincrby(  # type: ignore[misc]  # redis-py async stubs
                            retry_key, _RETRY_HASH_FIELD, 1
                        )
                        await persist_client.expire(
                            retry_key, settings.EVENT_RETRY_TTL_SECONDS
                        )
                        retry_count = new_count
                    except Exception:
                        logger.warning(
                            "retry_count_write_failed_fallback_in_memory",
                            event_type=event_type,
                            reason="redis_error",
                        )
                        retry_count += 1
                        data[_RETRY_COUNT_KEY] = retry_count
                else:
                    retry_count += 1
                    data[_RETRY_COUNT_KEY] = retry_count
                logger.warning(
                    "event_handler_retry",
                    event_type=event_type,
                    retry_count=retry_count,
                    max_retries=settings.EVENT_MAX_RETRIES,
                    reason="handler_error",
                )
                raise  # Re-raise to trigger retry in consumer loop
            else:
                # Exhausted retries — move to DLQ
                logger.error(
                    "event_exhausted_retries_moving_to_dlq",
                    event_type=event_type,
                    retry_count=retry_count,
                    reason="handler_error",
                )
                if redis_client is None:
                    # No Redis client available — the DLQ entry would be lost
                    # forever. Surface this as a CRITICAL so ops can alert.
                    logger.critical(
                        "dlq_skipped_no_redis_client",
                        event_type=event_type,
                        retry_count=retry_count,
                    )
                    return False
                dlq_stream = f"{settings.EVENT_STREAM_PREFIX}:dlq:{event_type}"
                dlq_payload = {
                    **data,
                    "_dlq_reason": str(exc),
                    "_dlq_timestamp": str(datetime.now(timezone.utc)),
                }
                # Convert all values to strings for Redis
                dlq_payload = {
                    k: str(v) if hasattr(v, "__str__") else v
                    for k, v in dlq_payload.items()
                }
                await EventBus._append_to_dlq(
                    redis_client,
                    dlq_stream,
                    dlq_payload,
                )
                # Clear the counter only after durable DLQ persistence. If the
                # append fails, the PEL retry must still observe exhaustion.
                await _cleanup_retry_key()
                return True

    @staticmethod
    def _handle_auth_login(data: dict) -> None:
        """Handle a consumed auth.login event.

        Logs the event payload in structured form. This handler is
        idempotent and non-throwing.

        Args:
            data: The event payload dict with fields:
                  event_id, event_type, tenant_id, user_id, email_hash,
                  ip_prefix, user_agent, timestamp.
        """
        user_id = data.get("user_id", "unknown")
        email_hash = data.get("email_hash")
        ip_prefix = data.get("ip_prefix")
        user_agent = data.get("user_agent")
        tenant_id = data.get("tenant_id")

        user_agent_short = user_agent[:64] if user_agent else user_agent

        logger.info(
            "auth.login_event_consumed",
            user_id=user_id,
            email_hash=email_hash,
            ip_prefix=ip_prefix,
            user_agent=user_agent_short,
            tenant_id=tenant_id,
        )
