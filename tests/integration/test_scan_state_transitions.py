"""DB-backed tests for the atomic scan state machine — F2 slice 5, PR 5a.

Two test shapes:

- Savepoint tests use the standard ``db_session`` + ``seed_data`` fixtures
  and re-read plain COLUMN values from the cursor, so a stale identity-map
  object can never fake a pass.
- Race tests use ``isolated_db_session`` (pooled engine, real connections,
  real commits): two sessions really contend for the same row and the
  conditional UPDATE — not shared-session serialization — decides the winner.
"""

from __future__ import annotations

import asyncio
import uuid

import pytest
from sqlalchemy import select

from app.modules.scans.models import Scan
from app.modules.scans.state import cancel_scan, transition_scan
from tests.helpers.seed import (
    cleanup_committed_scan,
    enable_superadmin,
    seed_committed_scan,
    seed_pending_scan,
)

_SCAN_COLUMNS = (
    Scan.status,
    Scan.started_at,
    Scan.completed_at,
    Scan.failure_reason,
)


async def _reread(db_session, scan_id: uuid.UUID):
    """Re-read raw column values from the cursor — bypasses the identity map."""
    result = await db_session.execute(select(*_SCAN_COLUMNS).where(Scan.id == scan_id))
    return result.one()


# ---------------------------------------------------------------------------
# Savepoint tests — timestamps and failure_reason persistence
# ---------------------------------------------------------------------------


async def test_undispatched_pending_cannot_run(db_session, seed_data) -> None:
    scan = await seed_pending_scan(db_session, dispatched=False)

    assert await transition_scan(db_session, scan.id, to="running") is False

    row = await _reread(db_session, scan.id)
    assert row.status == "pending"
    assert row.started_at is None


async def test_undispatched_pending_can_cancel(db_session, seed_data) -> None:
    scan = await seed_pending_scan(db_session, dispatched=False)

    assert await transition_scan(db_session, scan.id, to="cancelled") is True
    row = await _reread(db_session, scan.id)
    assert row.status == "cancelled"
    assert row.started_at is None


async def test_pending_to_running_sets_started_at(db_session, seed_data) -> None:
    scan = await seed_pending_scan(db_session)

    assert await transition_scan(db_session, scan.id, to="running") is True

    row = await _reread(db_session, scan.id)
    assert row.status == "running"
    assert row.started_at is not None
    assert row.completed_at is None
    assert row.failure_reason is None


async def test_running_to_completed_sets_completed_at(db_session, seed_data) -> None:
    scan = await seed_pending_scan(db_session)
    assert await transition_scan(db_session, scan.id, to="running") is True

    assert await transition_scan(db_session, scan.id, to="completed") is True

    row = await _reread(db_session, scan.id)
    assert row.status == "completed"
    assert row.started_at is not None
    assert row.completed_at is not None
    assert row.failure_reason is None


@pytest.mark.parametrize(
    ("dispatched", "started_first", "reason"),
    [
        pytest.param(False, False, "dispatch_lost", id="dispatch-lost-without-start"),
        pytest.param(True, True, "timeout", id="timeout-after-running"),
    ],
)
async def test_failed_transition_stores_reason_and_is_terminal(
    db_session, seed_data, dispatched: bool, started_first: bool, reason: str
) -> None:
    scan = await seed_pending_scan(db_session, dispatched=dispatched)
    if started_first:
        assert await transition_scan(db_session, scan.id, to="running") is True

    assert (
        await transition_scan(db_session, scan.id, to="failed", failure_reason=reason)
        is True
    )

    row = await _reread(db_session, scan.id)
    assert row.status == "failed"
    assert row.completed_at is not None
    assert row.failure_reason == reason
    assert (row.started_at is not None) is started_first
    assert (
        await transition_scan(db_session, scan.id, to="failed", failure_reason=reason)
        is False
    )


async def test_transition_from_terminal_returns_false_and_leaves_row_unchanged(
    db_session, seed_data
) -> None:
    scan = await seed_pending_scan(db_session)
    assert await transition_scan(db_session, scan.id, to="running") is True
    assert await transition_scan(db_session, scan.id, to="completed") is True
    before = await _reread(db_session, scan.id)

    assert await transition_scan(db_session, scan.id, to="cancelled") is False
    assert (
        await transition_scan(
            db_session, scan.id, to="failed", failure_reason="timeout"
        )
        is False
    )

    after = await _reread(db_session, scan.id)
    assert (
        after.status,
        after.started_at,
        after.completed_at,
        after.failure_reason,
    ) == (
        before.status,
        before.started_at,
        before.completed_at,
        before.failure_reason,
    )


# ---------------------------------------------------------------------------
# Race tests — real connections, real commits
# ---------------------------------------------------------------------------


async def test_concurrent_claims_pending_running_exactly_one_wins(
    isolated_db_session,
) -> None:
    scan_id, asset_id = await seed_committed_scan(isolated_db_session, status="pending")
    try:
        session_a = isolated_db_session()
        session_b = isolated_db_session()
        await enable_superadmin(session_a)
        await enable_superadmin(session_b)

        results = await asyncio.gather(
            transition_scan(session_a, scan_id, to="running"),
            transition_scan(session_b, scan_id, to="running"),
        )

        assert results.count(True) == 1, f"exactly one claim must win, got {results}"
        assert results.count(False) == 1, f"exactly one claim must lose, got {results}"

        reader = isolated_db_session()
        await enable_superadmin(reader)
        row = (
            await reader.execute(select(*_SCAN_COLUMNS).where(Scan.id == scan_id))
        ).one()
        assert row.status == "running"
        assert row.started_at is not None
        await reader.close()
    finally:
        await cleanup_committed_scan(isolated_db_session, scan_id, asset_id)


async def test_cancel_vs_complete_first_wins_other_returns_false(
    isolated_db_session,
) -> None:
    scan_id, asset_id = await seed_committed_scan(isolated_db_session, status="running")
    try:
        session_a = isolated_db_session()
        session_b = isolated_db_session()
        await enable_superadmin(session_a)
        await enable_superadmin(session_b)

        completed_first, cancelled_second = await asyncio.gather(
            transition_scan(session_a, scan_id, to="completed"),
            cancel_scan(session_b, scan_id),
        )

        assert sorted([completed_first, cancelled_second]) == [False, True], (
            "exactly one of complete/cancel must win, "
            f"got completed={completed_first} cancelled={cancelled_second}"
        )

        reader = isolated_db_session()
        await enable_superadmin(reader)
        row = (
            await reader.execute(select(*_SCAN_COLUMNS).where(Scan.id == scan_id))
        ).one()
        expected = "completed" if completed_first else "cancelled"
        assert row.status == expected
        assert row.completed_at is not None
        await reader.close()
    finally:
        await cleanup_committed_scan(isolated_db_session, scan_id, asset_id)
