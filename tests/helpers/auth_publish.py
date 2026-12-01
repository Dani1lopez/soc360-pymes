"""Shared auth.login publish-path helper for unit tests."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

from sqlalchemy.ext.asyncio import AsyncSession


async def login_with_publish_side_effect(publish_side_effect):
    from app.modules.auth import service
    from app.event_bus import EventBus

    mock_user = MagicMock()
    mock_user.id = uuid4()
    mock_user.email = "publish-retry@test.com"
    mock_user.hashed_password = "hashed_password"
    mock_user.tenant_id = uuid4()
    mock_user.role = "admin"
    mock_user.is_superadmin = False
    mock_user.is_active = True
    mock_tenant = MagicMock()
    mock_tenant.is_active = True
    mock_db = MagicMock(spec=AsyncSession)
    mock_db.execute = AsyncMock()
    mock_redis = AsyncMock()
    mock_event_bus = AsyncMock(spec=EventBus)
    mock_event_bus.publish.side_effect = publish_side_effect

    with patch.multiple(
        service,
        _get_active_user=AsyncMock(return_value=(mock_user, mock_tenant)),
        verify_password_async=AsyncMock(return_value=True),
        _check_tenant_active=AsyncMock(),
        create_access_token=MagicMock(return_value=("access_token", "jti-retry")),
        _create_refresh_token=AsyncMock(return_value="refresh_token"),
        get_event_bus=AsyncMock(return_value=mock_event_bus),
    ):
        result = await service.login(
            email="publish-retry@test.com",
            password="password",
            db=mock_db,
            redis=mock_redis,
            request_ip="10.0.0.1",
        )

    return result, mock_event_bus
