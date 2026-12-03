"""Unit tests for threat-intel Celery task event-loop resource isolation."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

from app.modules.threat_intel import tasks as ti_tasks
from app.modules.threat_intel.service import SyncOutcome


def _make_fake_engine_and_session(
    engines_created: list[MagicMock],
) -> tuple[Any, Any]:
    def _build_engine() -> MagicMock:
        eng = MagicMock()
        eng.dispose = AsyncMock()
        engines_created.append(eng)
        return eng

    class _FakeBegin:
        async def __aenter__(self) -> None:
            return None

        async def __aexit__(self, *_args: object) -> None:
            return None

    class _FakeSession:
        def begin(self) -> _FakeBegin:
            return _FakeBegin()

        async def execute(self, *_args: object, **_kwargs: object) -> MagicMock:
            res = MagicMock()
            res.scalars.return_value.all.return_value = []
            return res

    @asynccontextmanager
    async def _fake_session_cm() -> Any:
        yield _FakeSession()

    def _make_session_maker(_engine: Any, **_kwargs: Any) -> Any:
        return _fake_session_cm

    return _build_engine, _make_session_maker


def test_sync_kev_task_creates_and_disposes_engine_and_redis_per_run() -> None:
    engines_created: list[MagicMock] = []
    redis_clients: list[MagicMock] = []
    redis_kwargs: list[dict[str, Any]] = []
    loops_seen: list[asyncio.AbstractEventLoop] = []

    build_engine, session_maker_factory = _make_fake_engine_and_session(engines_created)

    def _make_redis(**kwargs: Any) -> MagicMock:
        redis_kwargs.append(kwargs)
        client = MagicMock()
        client.aclose = AsyncMock()
        redis_clients.append(client)
        return client

    async def _fake_sync_kev(*_args: object, **_kwargs: object) -> SyncOutcome:
        loops_seen.append(asyncio.get_running_loop())
        return SyncOutcome(
            source="kev",
            status="updated",
            row_count=1,
            added_cves=("CVE-2026-0001",),
        )

    fake_bus = MagicMock()
    fake_bus.publish = AsyncMock()

    with (
        patch.object(ti_tasks, "build_task_engine", side_effect=build_engine),
        patch.object(ti_tasks, "async_sessionmaker", side_effect=session_maker_factory),
        patch.object(ti_tasks, "Redis", side_effect=_make_redis),
        patch.object(ti_tasks, "EventBus", return_value=fake_bus),
        patch.object(ti_tasks, "sync_kev", side_effect=_fake_sync_kev),
        patch.object(ti_tasks, "enqueue_kev_sweep", new=AsyncMock(return_value=True)),
        patch.object(
            ti_tasks, "enqueue_kev_cascade_batch", new=AsyncMock(return_value=True)
        ),
    ):
        assert ti_tasks.sync_kev_task() == "updated"
        assert ti_tasks.sync_kev_task() == "updated"

    assert len(loops_seen) == 2
    assert loops_seen[0] is not loops_seen[1]
    assert len(engines_created) == 2
    for eng in engines_created:
        eng.dispose.assert_awaited_once()
    assert len(redis_clients) == 2
    for client in redis_clients:
        client.aclose.assert_awaited_once()
    for kwargs in redis_kwargs:
        assert kwargs["socket_connect_timeout"] == 5.0
        assert kwargs["socket_timeout"] == 5.0
    assert fake_bus.publish.await_count == 2


def test_sync_epss_task_creates_and_disposes_engine_per_run() -> None:
    engines_created: list[MagicMock] = []
    loops_seen: list[asyncio.AbstractEventLoop] = []

    build_engine, session_maker_factory = _make_fake_engine_and_session(engines_created)

    async def _fake_sync_epss(*_args: object, **_kwargs: object) -> SyncOutcome:
        loops_seen.append(asyncio.get_running_loop())
        return SyncOutcome(source="epss", status="updated", row_count=5)

    with (
        patch.object(ti_tasks, "build_task_engine", side_effect=build_engine),
        patch.object(ti_tasks, "async_sessionmaker", side_effect=session_maker_factory),
        patch.object(ti_tasks, "sync_epss", side_effect=_fake_sync_epss),
    ):
        assert ti_tasks.sync_epss_task() == "updated"
        assert ti_tasks.sync_epss_task() == "updated"

    assert len(loops_seen) == 2
    assert loops_seen[0] is not loops_seen[1]
    assert len(engines_created) == 2
    for eng in engines_created:
        eng.dispose.assert_awaited_once()
