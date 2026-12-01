"""Bcrypt shim and async password-hashing wrappers."""

# fmt: off
from __future__ import annotations

import asyncio

import pytest


class TestBcryptShim:
    """Coverage for password hashing with 72-byte limit (now built-in)."""

    @pytest.mark.parametrize("password_length", [71, 72])
    def test_hashes_up_to_72_byte_password(self, password_length):
        from app.core.security import hash_password, verify_password

        password = "a" * password_length
        hashed = hash_password(password)

        assert verify_password(password, hashed) is True

    @pytest.mark.parametrize("password_length", [73, 200])
    def test_passwords_over_72_bytes_are_truncated(
        self,
        password_length: int,
    ):
        from app.core.security import hash_password, verify_password

        password = "a" * password_length
        truncated = "a" * 72

        # Full password and truncated must both be hashable
        hashed = hash_password(password)

        # Verify with truncated version must succeed
        assert verify_password(truncated, hashed) is True
        # Verify with full version must also succeed (verify also truncates)
        assert verify_password(password, hashed) is True


class TestBcryptAsyncWrappers:
    """Verify async wrappers offload bcrypt to threadpool (issue #195)."""

    @pytest.mark.asyncio
    async def test_hash_password_async_produces_valid_hash(self):
        """hash_password_async must return a bcrypt hash string."""
        from app.core.security import hash_password_async

        result = await hash_password_async("testpassword123")

        assert result.startswith("$2")
        assert len(result) > 0

    @pytest.mark.asyncio
    async def test_verify_password_async_correct(self):
        """verify_password_async returns True for matching passwords."""
        from app.core.security import hash_password, verify_password_async

        h = hash_password("testpassword123")

        assert await verify_password_async("testpassword123", h) is True

    @pytest.mark.asyncio
    async def test_verify_password_async_wrong(self):
        """verify_password_async returns False for mismatched passwords."""
        from app.core.security import hash_password, verify_password_async

        h = hash_password("testpassword123")

        assert await verify_password_async("wrongpassword", h) is False

    @pytest.mark.asyncio
    async def test_concurrent_bcrypt_does_not_block_event_loop(self):
        """10 concurrent verifications must complete faster than sequential."""
        from app.core.security import hash_password, verify_password_async

        h = hash_password("testpassword123")
        tasks = [verify_password_async("testpassword123", h) for _ in range(10)]

        # If these run sequentially: ~10 × 200 ms = 2 s+
        # If offloaded to threadpool: all run in parallel < 1 s
        results = await asyncio.wait_for(
            asyncio.gather(*tasks), timeout=1.5
        )
        assert all(results)
