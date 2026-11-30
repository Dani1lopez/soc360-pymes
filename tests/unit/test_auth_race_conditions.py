from __future__ import annotations

from datetime import datetime, timezone, timedelta
from unittest.mock import AsyncMock, MagicMock
from uuid import UUID

import pytest

from app.modules.auth.models import RefreshToken
from app.modules.auth.service import (
    MAX_ACTIVE_SESSIONS,
    _ADVISORY_LOCK_SQL,
    _acquire_session_cap_lock,
    _create_refresh_token,
)


class TestSessionCapLock:
    """Tests for advisory lock serialization of session cap checks."""

    @pytest.mark.asyncio
    async def test_lock_requires_active_transaction(self):
        """_acquire_session_cap_lock raises RuntimeError without active tx."""
        mock_db = MagicMock()
        mock_db.in_transaction.return_value = False

        with pytest.raises(RuntimeError, match="requires an active transaction"):
            await _acquire_session_cap_lock(
                UUID("12345678-1234-1234-1234-123456789abc"), mock_db
            )

    def test_create_refresh_token_query_includes_advisory_lock(self):
        """Structural check: advisory lock SQL contains pg_advisory_xact_lock."""
        sql_str = str(_ADVISORY_LOCK_SQL).lower()
        assert "pg_advisory_xact_lock" in sql_str

    @pytest.mark.asyncio
    async def test_create_refresh_token_revokes_oldest_when_at_cap(self):
        """At MAX_ACTIVE_SESSIONS, oldest token is revoked and a new one added."""
        mock_db = MagicMock()
        # in_transaction is SYNC on AsyncSession — must NOT be an AsyncMock.
        mock_db.in_transaction = MagicMock(return_value=True)
        # execute is async — must be an AsyncMock.
        mock_db.execute = AsyncMock()

        oldest = MagicMock()
        oldest.revoked_at = None
        oldest.created_at = datetime.now(timezone.utc) - timedelta(hours=1)

        # First scalar call = count (returns MAX_ACTIVE_SESSIONS)
        # Second scalar call = oldest token
        mock_db.scalar = AsyncMock(side_effect=[MAX_ACTIVE_SESSIONS, oldest])

        result = await _create_refresh_token(
            UUID("12345678-1234-1234-1234-123456789abc"),
            mock_db,
        )

        assert isinstance(result, str)
        assert len(result) > 0
        assert oldest.revoked_at is not None
        mock_db.add.assert_called_once()
        added = mock_db.add.call_args[0][0]
        assert isinstance(added, RefreshToken)

    @pytest.mark.asyncio
    async def test_create_refresh_token_allows_new_token_when_under_cap(self):
        """Under cap, no revocation happens and a new token is added."""
        mock_db = MagicMock()
        # in_transaction is SYNC on AsyncSession — must NOT be an AsyncMock.
        mock_db.in_transaction = MagicMock(return_value=True)
        # execute is async — must be an AsyncMock.
        mock_db.execute = AsyncMock()

        # Return count < MAX_ACTIVE_SESSIONS (no oldest query needed)
        mock_db.scalar = AsyncMock(return_value=MAX_ACTIVE_SESSIONS - 2)

        result = await _create_refresh_token(
            UUID("12345678-1234-1234-1234-123456789abc"),
            mock_db,
        )

        assert isinstance(result, str)
        assert len(result) > 0
        # scalar called once for count only (no oldest query)
        assert mock_db.scalar.call_count == 1
        mock_db.add.assert_called_once()
        added = mock_db.add.call_args[0][0]
        assert isinstance(added, RefreshToken)
