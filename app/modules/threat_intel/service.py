from __future__ import annotations

import io
from dataclasses import dataclass
from datetime import date, datetime, timezone
from typing import Literal

import httpx
from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.modules.threat_intel.client import (
    DEFAULT_TIMEOUT_SECONDS,
    ThreatIntelFetchError,
    fetch_feed,
)
from app.modules.threat_intel.models import EpssScore, KevEntry, ThreatIntelSync
from app.modules.threat_intel.parser import (
    EpssRecord,
    KevRecord,
    iter_epss_gzip_stream,
    parse_kev_json,
)

DEFAULT_BATCH_SIZE = 5000
ASYNCPG_MAX_BIND_PARAMS = 32767
_KEV_UPSERT_COLUMNS = 9
KEV_MAX_BATCH_SIZE = ASYNCPG_MAX_BIND_PARAMS // _KEV_UPSERT_COLUMNS
KEV_DEFAULT_BATCH_SIZE = min(2000, KEV_MAX_BATCH_SIZE)
EPSS_MIN_RETENTION_RATIO = 0.5


@dataclass(frozen=True, slots=True)
class SyncOutcome:
    source: Literal["kev", "epss"]
    status: Literal["updated", "not_modified", "rejected", "error"]
    row_count: int = 0
    skipped: int = 0
    detail: str | None = None
    added_cves: tuple[str, ...] = ()


async def _get_or_create_sync(
    session: AsyncSession, source: str
) -> ThreatIntelSync:
    row = await session.get(ThreatIntelSync, source)
    if row is None:
        row = ThreatIntelSync(source=source, row_count=0)
        session.add(row)
        await session.flush()
    return row


async def _upsert_kev_batch(session: AsyncSession, batch: list[KevRecord]) -> None:
    now = datetime.now(timezone.utc)
    values = [
        {
            "cve_id": r.cve_id,
            "vendor": r.vendor,
            "product": r.product,
            "date_added": r.date_added,
            "due_date": r.due_date,
            "known_ransomware": r.known_ransomware,
            "is_active": True,
            "removed_at": None,
            "updated_at": now,
        }
        for r in batch
    ]
    stmt = pg_insert(KevEntry).values(values)
    stmt = stmt.on_conflict_do_update(
        index_elements=[KevEntry.cve_id],
        set_={
            "vendor": stmt.excluded.vendor,
            "product": stmt.excluded.product,
            "date_added": stmt.excluded.date_added,
            "due_date": stmt.excluded.due_date,
            "known_ransomware": stmt.excluded.known_ransomware,
            "is_active": True,
            "removed_at": None,
            "updated_at": stmt.excluded.updated_at,
        },
    )
    await session.execute(stmt)


async def _upsert_epss_batch(
    session: AsyncSession, batch: list[EpssRecord], score_date: date
) -> None:
    values = [
        {
            "cve_id": r.cve_id,
            "score": r.score,
            "percentile": r.percentile,
            "score_date": score_date,
        }
        for r in batch
    ]
    stmt = pg_insert(EpssScore).values(values)
    stmt = stmt.on_conflict_do_update(
        index_elements=[EpssScore.cve_id],
        set_={
            "score": stmt.excluded.score,
            "percentile": stmt.excluded.percentile,
            "score_date": stmt.excluded.score_date,
        },
    )
    await session.execute(stmt)


async def sync_kev(
    session: AsyncSession,
    *,
    url: str,
    timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
    transport: httpx.AsyncBaseTransport | None = None,
    backoff_base_seconds: float = 0.5,
    batch_size: int = KEV_DEFAULT_BATCH_SIZE,
) -> SyncOutcome:
    """Sync CISA KEV catalog atomically, rejecting empty loads and soft-marking removals."""
    sync_row = await _get_or_create_sync(session, "kev")
    try:
        fetched = await fetch_feed(
            url,
            allowed_hosts=settings.THREAT_INTEL_ALLOWED_HOSTS,
            etag=sync_row.etag,
            last_modified=sync_row.last_modified,
            timeout_seconds=timeout_seconds,
            backoff_base_seconds=backoff_base_seconds,
            transport=transport,
        )
    except (ThreatIntelFetchError, ValueError) as exc:
        sync_row.last_error = str(exc)[:1000]
        await session.flush()
        return SyncOutcome(source="kev", status="error", detail=str(exc))

    now = datetime.now(timezone.utc)
    if fetched.not_modified:
        sync_row.last_success_at = now
        sync_row.last_error = None
        await session.flush()
        return SyncOutcome(
            source="kev", status="not_modified", row_count=sync_row.row_count
        )

    try:
        parsed = parse_kev_json(fetched.content)
    except Exception as exc:
        sync_row.last_error = f"KEV parse error: {exc}"[:1000]
        await session.flush()
        return SyncOutcome(source="kev", status="error", detail=str(exc))

    if len(parsed.entries) == 0:
        msg = "Rejected KEV load: 0 valid entries"
        sync_row.last_error = msg
        await session.flush()
        return SyncOutcome(
            source="kev", status="rejected", skipped=parsed.skipped, detail=msg
        )

    try:
        async with session.begin_nested():
            existing_active = (
                await session.execute(
                    select(KevEntry.cve_id).where(KevEntry.is_active.is_(True))
                )
            ).scalars().all()
            existing_active_set = set(existing_active)
            added_cves = tuple(
                r.cve_id for r in parsed.entries if r.cve_id not in existing_active_set
            )
            effective_batch_size = max(1, min(batch_size, KEV_MAX_BATCH_SIZE))
            for i in range(0, len(parsed.entries), effective_batch_size):
                await _upsert_kev_batch(
                    session, parsed.entries[i : i + effective_batch_size]
                )
            active_cves = {r.cve_id for r in parsed.entries}
            removed_cves = [c for c in existing_active if c not in active_cves]
            for i in range(0, len(removed_cves), effective_batch_size):
                chunk = removed_cves[i : i + effective_batch_size]
                await session.execute(
                    update(KevEntry)
                    .where(KevEntry.cve_id.in_(chunk))
                    .values(is_active=False, removed_at=now, updated_at=now)
                )
    except Exception as exc:
        sync_row.last_error = f"KEV DB error: {exc}"[:1000]
        await session.flush()
        return SyncOutcome(source="kev", status="error", detail=str(exc))

    sync_row.last_success_at = now
    sync_row.last_error = None
    sync_row.etag = fetched.etag
    sync_row.last_modified = fetched.last_modified
    sync_row.row_count = len(parsed.entries)
    sync_row.data_date = now.date()
    await session.flush()
    return SyncOutcome(
        source="kev",
        status="updated",
        row_count=len(parsed.entries),
        skipped=parsed.skipped,
        added_cves=added_cves,
    )


class _RejectedLoadError(Exception):
    """Internal control-flow exception to roll back a savepoint on rejected load."""


async def sync_epss(
    session: AsyncSession,
    *,
    url: str,
    timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
    transport: httpx.AsyncBaseTransport | None = None,
    backoff_base_seconds: float = 0.5,
    batch_size: int = DEFAULT_BATCH_SIZE,
) -> SyncOutcome:
    """Stream-sync FIRST EPSS gzipped CSV atomically with >=50% row retention guard."""
    sync_row = await _get_or_create_sync(session, "epss")
    prev_row_count = sync_row.row_count
    try:
        fetched = await fetch_feed(
            url,
            allowed_hosts=settings.THREAT_INTEL_ALLOWED_HOSTS,
            etag=sync_row.etag,
            last_modified=sync_row.last_modified,
            timeout_seconds=timeout_seconds,
            backoff_base_seconds=backoff_base_seconds,
            transport=transport,
        )
    except (ThreatIntelFetchError, ValueError) as exc:
        sync_row.last_error = str(exc)[:1000]
        await session.flush()
        return SyncOutcome(source="epss", status="error", detail=str(exc))

    now = datetime.now(timezone.utc)
    if fetched.not_modified:
        sync_row.last_success_at = now
        sync_row.last_error = None
        await session.flush()
        return SyncOutcome(
            source="epss", status="not_modified", row_count=sync_row.row_count
        )

    total_valid = 0
    total_skipped = 0
    score_date: date | None = None
    try:
        async with session.begin_nested():
            parsed_date, iterator = iter_epss_gzip_stream(io.BytesIO(fetched.content))
            score_date = parsed_date or now.date()
            batch: list[EpssRecord] = []
            for record, is_skipped in iterator:
                if is_skipped or record is None:
                    total_skipped += 1
                    continue
                batch.append(record)
                total_valid += 1
                if len(batch) >= batch_size:
                    await _upsert_epss_batch(session, batch, score_date)
                    batch = []
            if batch:
                await _upsert_epss_batch(session, batch, score_date)

            if total_valid == 0 or (
                prev_row_count > 0
                and total_valid < int(prev_row_count * EPSS_MIN_RETENTION_RATIO)
            ):
                raise _RejectedLoadError(
                    f"Rejected EPSS load: {total_valid} valid rows "
                    f"(previous: {prev_row_count})"
                )
    except _RejectedLoadError as exc:
        sync_row.last_error = str(exc)
        await session.flush()
        return SyncOutcome(
            source="epss",
            status="rejected",
            row_count=total_valid,
            skipped=total_skipped,
            detail=str(exc),
        )
    except Exception as exc:
        sync_row.last_error = f"EPSS sync error: {exc}"[:1000]
        await session.flush()
        return SyncOutcome(source="epss", status="error", detail=str(exc))

    sync_row.last_success_at = now
    sync_row.last_error = None
    sync_row.etag = fetched.etag
    sync_row.last_modified = fetched.last_modified
    sync_row.row_count = total_valid
    sync_row.data_date = score_date
    await session.flush()
    return SyncOutcome(
        source="epss",
        status="updated",
        row_count=total_valid,
        skipped=total_skipped,
    )


async def get_threat_intel_last_updated(session: AsyncSession) -> datetime | None:
    """Return the oldest successful sync timestamp across KEV and EPSS.

    Using MIN instead of MAX ensures a stale EPSS feed is not hidden by a
    more frequently synced KEV feed (and vice versa).
    """
    stmt = select(func.min(ThreatIntelSync.last_success_at)).where(
        ThreatIntelSync.source.in_(("kev", "epss")),
        ThreatIntelSync.last_success_at.is_not(None),
    )
    return (await session.execute(stmt)).scalar_one_or_none()
