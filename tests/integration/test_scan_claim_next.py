"""Postgres queue claims with committed rows and forced lock interleaving."""

import asyncio

from sqlalchemy import func, select

from app.core.database import set_tenant_context
from app.modules.scans.models import Scan
from app.modules.scans.state import SCAN_TRANSITIONS, claim_next_scan


async def test_fifo_and_database_clock(queue_rows, isolated_db_session):
    older = await queue_rows(age=0)
    newer = await queue_rows(age=1, tenant_id=older[1])
    assert "running" in SCAN_TRANSITIONS["pending"]
    async with isolated_db_session() as session:
        db_time = (await session.execute(select(func.now()))).scalar_one()
        assert await claim_next_scan(session) == older
        await set_tenant_context(session, None, is_superadmin=True)
        row = (
            await session.execute(
                select(Scan.status, Scan.started_at).where(Scan.id == older[0])
            )
        ).one()
        assert row.status == "running"
        assert row.started_at == db_time
        assert await claim_next_scan(session) == newer
        assert await claim_next_scan(session) is None


async def test_ignored_rows(queue_rows, isolated_db_session):
    await queue_rows(dispatched=False)
    for status in ("cancelled", "running", "completed", "failed"):
        await queue_rows(status=status)
    async with isolated_db_session() as session:
        assert await claim_next_scan(session) is None


async def test_cross_tenant(queue_rows, isolated_db_session):
    first = await queue_rows(age=0)
    second = await queue_rows(age=1)
    assert first[1] != second[1]
    async with isolated_db_session() as session:
        await set_tenant_context(session, first[1])
        assert await claim_next_scan(session) == first
        assert await claim_next_scan(session) == second


async def test_skip_locked_forced_interleaving(queue_rows, isolated_db_session):
    oldest = await queue_rows(age=0)
    second = await queue_rows(age=1)
    async with isolated_db_session() as holder:
        await set_tenant_context(holder, None, is_superadmin=True)
        await holder.execute(
            select(Scan.id).where(Scan.id == oldest[0]).with_for_update()
        )
        try:
            async with isolated_db_session() as contender:
                assert await asyncio.wait_for(claim_next_scan(contender), 3) == second
        finally:
            await holder.rollback()
    async with isolated_db_session() as session:
        assert await claim_next_scan(session) == oldest

