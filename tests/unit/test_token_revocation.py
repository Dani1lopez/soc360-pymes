"""Bulk and per-user access-token revocation through Redis."""

# fmt: off
from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fakeredis.aioredis import FakeRedis
from redis.exceptions import ConnectionError as RedisConnectionError

from app.core.security import (
    get_active_jtis,
    is_token_revoked,
    revoke_access_token,
    revoke_all_user_access_tokens,
    revoke_tokens_by_jtis,
    track_jti,
    untrack_jti,
)


class TestBulkRevocation:
    """Unit coverage for bulk token revocation with fakeredis."""

    @pytest.mark.asyncio
    async def test_revoke_all_zero_success_is_typed_and_retains_tracking_set(self):
        """A first SET failure must classify the outage and preserve active JTIs."""
        class FailingRedis(FakeRedis):
            async def set(self, key: str, *args, **kwargs):  # type: ignore[override]
                raise RedisConnectionError("raw-redis-transport-detail")
        redis = FailingRedis()
        try:
            await redis.sadd("active_jtis:user-zero", "jti-zero")
            with patch("app.core.security.logger.warning") as warning:
                from app.core.exceptions import RedisUnreachableError

                with pytest.raises(RedisUnreachableError):
                    await revoke_all_user_access_tokens(
                        "user-zero", redis, ttl_seconds=60
                    )

            assert await redis.smembers("active_jtis:user-zero") == {b"jti-zero"}
            assert await redis.keys("revoked:*") == []
            assert "raw-redis-transport-detail" not in repr(warning.call_args)
        finally:
            await redis.aclose()
    @pytest.mark.asyncio
    async def test_revoke_all_partial_failure_stops_and_retains_tracking_set(self):
        """A later SET failure must not delete the tracking set or continue writes."""
        class FailingRedis(FakeRedis):
            def __init__(self) -> None:
                super().__init__()
                self.set_calls: list[str] = []
                self.delete_calls: list[str] = []

            async def smembers(self, key: str):  # type: ignore[override]
                if key == "active_jtis:user-partial":
                    return [b"jti-a", b"jti-b", b"jti-c"]
                return await super().smembers(key)

            async def set(self, key: str, *args, **kwargs):  # type: ignore[override]
                self.set_calls.append(key)
                if key == "revoked:jti-b":
                    raise RedisConnectionError("partial transport failure")
                return await super().set(key, *args, **kwargs)

            async def delete(self, key: str, *args, **kwargs):  # type: ignore[override]
                self.delete_calls.append(key)
                return await super().delete(key, *args, **kwargs)
        redis = FailingRedis()
        try:
            await redis.sadd("active_jtis:user-partial", "jti-a", "jti-b", "jti-c")
            from app.core.exceptions import RedisUnreachableError
            with pytest.raises(RedisUnreachableError):
                await revoke_all_user_access_tokens(
                    "user-partial", redis, ttl_seconds=60
                )

            assert redis.set_calls == ["revoked:jti-a", "revoked:jti-b"]
            assert redis.delete_calls == []
            assert set(await redis.smembers("active_jtis:user-partial")) == {
                b"jti-a",
                b"jti-b",
                b"jti-c",
            }
            assert await redis.exists("revoked:jti-a") == 1
            assert await redis.exists("revoked:jti-c") == 0
        finally:
            await redis.aclose()
    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "operation",
        [
            "revoke_access_token",
            "is_token_revoked",
            "track_jti",
            "untrack_jti",
            "get_active_jtis",
        ],
    )
    async def test_revocation_primitive_transport_errors_are_typed(
        self, operation: str
    ):
        """Direct revocation Redis failures must expose RedisOutageError subclasses."""
        redis = MagicMock()
        failure = RedisConnectionError("transport unavailable")
        for method_name in ("set", "exists", "sadd", "srem", "smembers"):
            setattr(redis, method_name, AsyncMock(side_effect=failure))
        from app.core.exceptions import RedisOutageError
        operations = {
            "revoke_access_token": lambda: revoke_access_token(
                "jti-primitive", 60, redis
            ),
            "is_token_revoked": lambda: is_token_revoked("jti-primitive", redis),
            "track_jti": lambda: track_jti("user-primitive", "jti-primitive", redis),
            "untrack_jti": lambda: untrack_jti(
                "user-primitive", "jti-primitive", redis
            ),
            "get_active_jtis": lambda: get_active_jtis("user-primitive", redis),
        }
        with pytest.raises(RedisOutageError):
            await operations[operation]()

    @pytest.mark.asyncio
    async def test_empty_jti_list_is_noop(self):
        redis = FakeRedis()
        try:
            await revoke_tokens_by_jtis([], redis, ttl_seconds=60)

            assert await redis.keys("revoked:*") == []
        finally:
            await redis.aclose()

    @pytest.mark.asyncio
    async def test_single_jti_is_revoked_with_ttl(self):
        redis = FakeRedis()
        try:
            await revoke_tokens_by_jtis(["jti-1"], redis, ttl_seconds=60)

            assert await is_token_revoked("jti-1", redis) is True
            assert await redis.ttl("revoked:jti-1") > 0
        finally:
            await redis.aclose()

    @pytest.mark.asyncio
    async def test_many_jtis_are_revoked(self):
        redis = FakeRedis()
        try:
            jtis = [f"jti-{index}" for index in range(100)]
            await revoke_tokens_by_jtis(jtis, redis, ttl_seconds=60)

            assert await redis.exists(*(f"revoked:{jti}" for jti in jtis)) == len(jtis)
        finally:
            await redis.aclose()

    @pytest.mark.asyncio
    async def test_arbitrary_jti_format_is_revoked(self):
        redis = FakeRedis()
        try:
            jti = "not-a-uuid"
            await revoke_tokens_by_jtis([jti], redis, ttl_seconds=60)

            assert await is_token_revoked(jti, redis) is True
        finally:
            await redis.aclose()


class TestRevokeAllUserAccessTokensBatch:
    """Tests for batch token revocation (issue #104)."""

    @pytest.mark.asyncio
    async def test_batch_revokes_multiple_users(self):
        """Batch revocation must revoke all JTIs for all users in O(1) pipelines."""
        from app.core.security import revoke_all_user_access_tokens_batch

        redis = FakeRedis()
        try:
            # Setup: add JTIs for 3 users (note: prefix is "active_jtis:" with 's')
            await redis.sadd("active_jtis:user-1", "jti-1", "jti-2")
            await redis.sadd("active_jtis:user-2", "jti-3")
            await redis.sadd("active_jtis:user-3", "jti-4", "jti-5", "jti-6")

            # Execute batch revocation
            await revoke_all_user_access_tokens_batch(
                user_ids=["user-1", "user-2", "user-3"],
                redis=redis,
                ttl_seconds=3600,
            )

            # Verify all JTIs are in denylist
            for jti in ["jti-1", "jti-2", "jti-3", "jti-4", "jti-5", "jti-6"]:
                assert await is_token_revoked(jti, redis) is True

            # Verify all active_jtis sets are deleted
            for uid in ["user-1", "user-2", "user-3"]:
                assert await redis.exists(f"active_jtis:{uid}") == 0
        finally:
            await redis.aclose()

    @pytest.mark.asyncio
    async def test_batch_with_empty_user_list(self):
        """Batch revocation with empty user list must be a no-op."""
        from app.core.security import revoke_all_user_access_tokens_batch

        redis = FakeRedis()
        try:
            # Should not raise
            await revoke_all_user_access_tokens_batch(
                user_ids=[],
                redis=redis,
                ttl_seconds=3600,
            )
        finally:
            await redis.aclose()

    @pytest.mark.asyncio
    async def test_batch_with_users_without_jtis(self):
        """Batch revocation must handle users with no active JTIs gracefully."""
        from app.core.security import revoke_all_user_access_tokens_batch

        redis = FakeRedis()
        try:
            # user-1 has JTIs, user-2 has none (note: prefix is "active_jtis:" with 's')
            await redis.sadd("active_jtis:user-1", "jti-1")

            await revoke_all_user_access_tokens_batch(
                user_ids=["user-1", "user-2"],
                redis=redis,
                ttl_seconds=3600,
            )

            # user-1's JTI should be revoked
            assert await is_token_revoked("jti-1", redis) is True
            # user-2 should not cause any errors
            assert await redis.exists("active_jtis:user-2") == 0
        finally:
            await redis.aclose()


class TestRevokeAllUserAccessTokensOrdered:
    """REQ-140-R05: Ordered token revocation with fail-closed cleanup."""

    @pytest.mark.asyncio
    async def test_success_path(self):
        """All JTIs denylisted, active set deleted on success."""
        from app.core.security import revoke_all_user_access_tokens

        redis = FakeRedis()
        try:
            await redis.sadd("active_jtis:user-1", "jti-a", "jti-b", "jti-c")

            await revoke_all_user_access_tokens(
                user_id="user-1",
                redis=redis,
                ttl_seconds=3600,
            )

            # All JTIs in denylist
            assert await is_token_revoked("jti-a", redis) is True
            assert await is_token_revoked("jti-b", redis) is True
            assert await is_token_revoked("jti-c", redis) is True

            # Active set deleted
            assert await redis.exists("active_jtis:user-1") == 0
        finally:
            await redis.aclose()

    @pytest.mark.asyncio
    async def test_no_jtis_is_noop(self):
        """No active JTIs → no-op, no error."""
        from app.core.security import revoke_all_user_access_tokens

        redis = FakeRedis()
        try:
            await revoke_all_user_access_tokens(
                user_id="user-empty",
                redis=redis,
                ttl_seconds=3600,
            )
            # No keys should have been created
            assert await redis.keys("revoked:*") == []
        finally:
            await redis.aclose()

    @pytest.mark.asyncio
    async def test_delete_failure_is_typed_and_logs(self):
        """DELETE failure after successful denylist must remain recoverable."""
        from app.core.exceptions import RedisUnreachableError
        from app.core.security import revoke_all_user_access_tokens

        redis = AsyncMock()
        redis.smembers = AsyncMock(return_value={b"jti-1", b"jti-2"})
        redis.set = AsyncMock(return_value=True)
        redis.delete = AsyncMock(side_effect=ConnectionError("Delete failed"))

        with patch("app.core.security.logger") as mock_logger:
            with pytest.raises(RedisUnreachableError):
                await revoke_all_user_access_tokens(
                    user_id="user-del-fail",
                    redis=redis,
                    ttl_seconds=3600,
                )

        # Denylist entries written
        assert redis.set.await_count == 2

        # DELETE was attempted (and failed)
        redis.delete.assert_awaited_once_with("active_jtis:user-del-fail")

        # Warning logged for cleanup failure
        mock_logger.warning.assert_any_call(
            "redis_active_jtis_cleanup_failed",
            extra={"user_id": "user-del-fail"},
        )

    @pytest.mark.asyncio
    async def test_command_order_denylist_before_delete(self):
        """Denylist SET commands MUST precede DELETE (recorded order)."""
        from app.core.security import revoke_all_user_access_tokens

        redis = AsyncMock()
        redis.smembers = AsyncMock(return_value=[b"jti-second", b"jti-first"])

        command_log: list[str] = []

        async def logged_set(key, value, ex):
            command_log.append(f"SET {key}")
            return True

        async def logged_delete(key):
            command_log.append(f"DELETE {key}")
            return 1

        redis.set = logged_set
        redis.delete = logged_delete

        await revoke_all_user_access_tokens(
            user_id="user-order",
            redis=redis,
            ttl_seconds=3600,
        )

        # All SETs must come before DELETE
        set_indices = [i for i, cmd in enumerate(command_log) if cmd.startswith("SET")]
        delete_indices = [i for i, cmd in enumerate(command_log) if cmd.startswith("DELETE")]

        assert len(set_indices) == 2
        assert len(delete_indices) == 1
        assert set_indices[-1] < delete_indices[0], f"SET indices {set_indices} must all be before DELETE at {delete_indices}"
        assert command_log[:2] == [
            "SET revoked:jti-first",
            "SET revoked:jti-second",
        ]
