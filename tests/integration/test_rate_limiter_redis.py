"""RateLimiter against a Redis backend (FakeRedis, bytes and str decoding)."""

from __future__ import annotations

import time

import pytest
import pytest_asyncio
from fakeredis.aioredis import FakeRedis

from app.core.config import settings
from app.core.rate_limit import RateLimiter


@pytest.mark.integration
@pytest.mark.parametrize("decode_responses", [False, True], ids=["bytes", "str"])
class TestRateLimiterIntegration:
    """Test RateLimiter with FakeRedis."""

    @pytest_asyncio.fixture(autouse=True)
    async def _cleanup_redis(self, decode_responses: bool):
        """Clean up rate limit keys after each test."""
        self.redis = FakeRedis(decode_responses=decode_responses)
        yield
        await self.redis.flushall()
        await self.redis.aclose()

    @pytest_asyncio.fixture
    async def limiter(self) -> RateLimiter:
        return RateLimiter(self.redis)

    async def test_string_mode_active_lock_detected(self):
        """Production text responses preserve active lock state."""
        await self.redis.hset(
            "ratelimit:ip:10.0.0.1",
            mapping={"failures": "6", "locked_until": str(time.time() + 60)},
        )

        status = await RateLimiter(self.redis).check("10.0.0.1", "user@test.com")

        assert status.is_locked is True
        assert status.failures == 6
        assert status.retry_after is not None
        assert status.retry_after > 0

    async def test_expired_lock_retains_failures(self, limiter: RateLimiter):
        """Expired locks remain unlocked while retaining failure counts."""
        await self.redis.hset(
            "ratelimit:ip:10.0.0.1",
            mapping={"failures": "3", "locked_until": str(time.time() - 1)},
        )

        status = await limiter.check("10.0.0.1", "user@test.com")

        assert status.is_locked is False
        assert status.failures == 3

    async def test_check_returns_not_locked_initially(self, limiter: RateLimiter):
        """Fresh IP+email should not be locked."""
        status = await limiter.check("10.0.0.1", "new@test.com")
        assert status.is_locked is False
        assert status.failures == 0

    async def test_record_failure_increments_counter(self, limiter: RateLimiter):
        """Recording failures increments the failure count."""
        await limiter.record_failure("10.0.0.1", "user@test.com")
        status = await limiter.check("10.0.0.1", "user@test.com")
        assert status.failures == 1

    async def test_lockout_after_exceeding_threshold(self, limiter: RateLimiter):
        """Lockout applies after exceeding the first threshold (5 failures)."""
        # 5 failures: at threshold, no lockout yet
        for _ in range(5):
            await limiter.record_failure("10.0.0.1", "user@test.com")

        status = await limiter.check("10.0.0.1", "user@test.com")
        assert status.is_locked is False, "At threshold: no lockout yet"

        # 6th failure: exceeds threshold, lockout applies
        await limiter.record_failure("10.0.0.1", "user@test.com")
        status = await limiter.check("10.0.0.1", "user@test.com")
        assert status.is_locked is True
        assert status.retry_after is not None
        assert status.retry_after > 0

    async def test_success_resets_counters(self, limiter: RateLimiter):
        """Successful login resets both IP and email failure counters."""
        # Build up some failures
        for _ in range(3):
            await limiter.record_failure("10.0.0.1", "user@test.com")

        # Verify failures are tracked
        status = await limiter.check("10.0.0.1", "user@test.com")
        assert status.failures == 3

        # Success resets
        await limiter.record_success("10.0.0.1", "user@test.com")
        status = await limiter.check("10.0.0.1", "user@test.com")
        assert status.is_locked is False
        assert status.failures == 0

    async def test_dual_key_ip_and_email(self, limiter: RateLimiter):
        """Lockout triggers on EITHER IP or email being locked."""
        # Lock the IP by failing with different emails
        for i in range(6):
            await limiter.record_failure("10.0.0.1", f"user{i}@test.com")

        # IP should be locked even though each email has only 1 failure
        status = await limiter.check("10.0.0.1", "any@test.com")
        assert status.is_locked is True

    async def test_dual_key_email_locked_from_different_ips(self, limiter: RateLimiter):
        """Email lockout persists even from different IPs."""
        # Lock the email from multiple IPs
        for i in range(6):
            await limiter.record_failure(f"10.0.0.{i}", "victim@test.com")

        # Email should be locked from any IP
        status = await limiter.check("10.99.99.99", "victim@test.com")
        assert status.is_locked is True

    async def test_lockout_extends_on_repeated_failures(self, limiter: RateLimiter):
        """If already locked, repeated failures extend the lockout window."""
        # Trigger initial lockout
        for _ in range(6):
            await limiter.record_failure("10.0.0.1", "user@test.com")

        status1 = await limiter.check("10.0.0.1", "user@test.com")
        assert status1.is_locked is True
        initial_retry = status1.retry_after

        # Another failure should extend the lockout
        await limiter.record_failure("10.0.0.1", "user@test.com")
        status2 = await limiter.check("10.0.0.1", "user@test.com")
        assert status2.is_locked is True
        # The lockout should be extended (or at least not shorter)
        assert status2.retry_after >= initial_retry - 1  # -1 for timing tolerance

    async def test_per_ip_throttle_is_short_and_never_escalates(
        self, limiter: RateLimiter
    ):
        """A shared IP is throttled for a short fixed window, never hard-locked.

        One account-spraying attacker from one IP must not lock out every other
        user of that IP (office NAT, carrier CGNAT): the per-IP bucket stays a
        bounded, temporary throttle instead of the escalating account lockout.
        """
        for i in range(30):
            await limiter.record_failure("10.0.0.1", f"spray{i}@test.com")

        status = await limiter.check("10.0.0.1", "legit@test.com")

        assert status.is_locked is True
        assert status.retry_after is not None
        assert 0 < status.retry_after <= settings.RATE_LIMIT_IP_THROTTLE_SECONDS

    async def test_per_ip_throttle_does_not_extend_while_active(
        self, limiter: RateLimiter
    ):
        """Sustained failures cannot stretch the IP throttle beyond one window."""
        for i in range(6):
            await limiter.record_failure("10.0.0.1", f"spray{i}@test.com")
        first = await limiter.check("10.0.0.1", "legit@test.com")
        assert first.retry_after is not None

        for i in range(6, 40):
            await limiter.record_failure("10.0.0.1", f"spray{i}@test.com")
        second = await limiter.check("10.0.0.1", "legit@test.com")

        assert second.is_locked is True
        assert second.retry_after is not None
        assert second.retry_after <= first.retry_after
        assert second.retry_after <= settings.RATE_LIMIT_IP_THROTTLE_SECONDS

    async def test_per_account_lockout_escalation_unchanged(self, limiter: RateLimiter):
        """The canonical per-account lockout still escalates as before."""
        for i in range(6):
            await limiter.record_failure(f"10.0.1.{i}", "victim@test.com")

        first = await limiter.check("10.0.1.250", "victim@test.com")
        assert first.is_locked is True
        assert first.retry_after is not None
        assert 170 <= first.retry_after <= 3 * 60

        for i in range(5):
            await limiter.record_failure(f"10.0.2.{i}", "victim@test.com")

        escalated = await limiter.check("10.0.2.250", "victim@test.com")
        assert escalated.is_locked is True
        assert escalated.retry_after is not None
        assert escalated.retry_after > first.retry_after
        # Escalated into the 15-minute tier (extended from the active lock),
        # still capped by the 24h table maximum.
        assert 15 * 60 <= escalated.retry_after <= 24 * 60 * 60
