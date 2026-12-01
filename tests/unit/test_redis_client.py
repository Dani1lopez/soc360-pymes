"""Tests for the Redis client factory."""
from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest


@pytest.mark.asyncio
async def test_get_redis_client_uses_the_shared_connection_pool() -> None:
    """get_redis_client() MUST build the client on the shared connection pool."""
    from app.core.redis import get_redis_client

    mock_pool = MagicMock(connection_kwargs={})
    with (
        patch("app.core.redis.get_pool", return_value=mock_pool),
        patch("app.core.redis.Redis") as MockRedis,
    ):
        client = await get_redis_client()

    MockRedis.assert_called_once_with(connection_pool=mock_pool)
    assert client is MockRedis.return_value
