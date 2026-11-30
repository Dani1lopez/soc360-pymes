"""Real PostgreSQL integration test for auth session-cap advisory lock timeout."""

from uuid import uuid4

import pytest

from app.core.exceptions import ServiceUnavailableError
from app.modules.auth import service as auth_service


@pytest.mark.integration
@pytest.mark.asyncio
async def test_real_lock_timeout_converts_to_service_unavailable(
    isolated_db_session,
    monkeypatch: pytest.MonkeyPatch,
):
    """Contended _acquire_session_cap_lock raises ServiceUnavailableError (503) on PG 55P03."""
    monkeypatch.setattr(auth_service, "_ADVISORY_LOCK_TIMEOUT_MS", "50")
    user_id = uuid4()

    async with isolated_db_session() as holder:
        async with holder.begin():
            await auth_service._acquire_session_cap_lock(user_id, holder)

            async with isolated_db_session() as contender:
                async with contender.begin():
                    with pytest.raises(ServiceUnavailableError):
                        await auth_service._acquire_session_cap_lock(user_id, contender)
