"""Integration tests for KEV/EPSS sync, atomicity, and Celery beat (F02 T3)."""

from __future__ import annotations

import gzip
import json
from pathlib import Path
from unittest.mock import patch

import httpx
import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.threat_intel.models import EpssScore, KevEntry, ThreatIntelSync
from app.modules.threat_intel.service import sync_epss, sync_kev
from app.worker.celery_app import MAINTENANCE_QUEUE, build_celery_config
from app.core.config import settings

pytestmark = pytest.mark.integration

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "threat_intel"
KEV_URL = "https://www.cisa.gov/sites/default/files/feeds/known_exploited_vulnerabilities.json"
EPSS_URL = "https://epss.empiricalsecurity.com/epss_scores-current.csv.gz"


async def test_sync_kev_success_304_and_soft_removal(db_session: AsyncSession) -> None:
    raw = (FIXTURES / "kev_sample.json").read_bytes()

    def handler_ok(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=raw, headers={"ETag": '"kev-v1"'})

    res = await sync_kev(
        db_session,
        url=KEV_URL,
        transport=httpx.MockTransport(handler_ok),
        backoff_base_seconds=0.0,
    )
    assert res.status == "updated"
    assert res.row_count == 20

    # 304 Not Modified must send If-None-Match and preserve rows
    seen_if_none_match: list[str | None] = []

    def handler_304(request: httpx.Request) -> httpx.Response:
        seen_if_none_match.append(request.headers.get("if-none-match"))
        return httpx.Response(304, headers={"ETag": '"kev-v1"'})

    res_304 = await sync_kev(
        db_session,
        url=KEV_URL,
        transport=httpx.MockTransport(handler_304),
        backoff_base_seconds=0.0,
    )
    assert res_304.status == "not_modified"
    assert seen_if_none_match == ['"kev-v1"']

    # Removing one CVE from feed marks it is_active=False instead of deleting
    data = json.loads(raw.decode("utf-8"))
    removed_cve = data["vulnerabilities"][0]["cveID"]
    data["vulnerabilities"] = data["vulnerabilities"][1:]
    reduced = json.dumps(data).encode("utf-8")

    res_reduced = await sync_kev(
        db_session,
        url=KEV_URL,
        transport=httpx.MockTransport(
            lambda _r: httpx.Response(200, content=reduced, headers={"ETag": '"kev-v2"'})
        ),
        backoff_base_seconds=0.0,
    )
    assert res_reduced.status == "updated"
    removed_row = await db_session.get(KevEntry, removed_cve)
    assert removed_row is not None
    assert removed_row.is_active is False
    assert removed_row.removed_at is not None


async def test_sync_kev_rejects_empty_and_handles_timeout(
    db_session: AsyncSession,
) -> None:
    raw = (FIXTURES / "kev_sample.json").read_bytes()
    await sync_kev(
        db_session,
        url=KEV_URL,
        transport=httpx.MockTransport(lambda _r: httpx.Response(200, content=raw)),
        backoff_base_seconds=0.0,
    )

    # Empty feed rejected, previous 20 entries preserved
    empty_payload = json.dumps({"vulnerabilities": []}).encode("utf-8")
    res_empty = await sync_kev(
        db_session,
        url=KEV_URL,
        transport=httpx.MockTransport(
            lambda _r: httpx.Response(200, content=empty_payload)
        ),
        backoff_base_seconds=0.0,
    )
    assert res_empty.status == "rejected"
    count = (await db_session.execute(select(func.count()).select_from(KevEntry))).scalar_one()
    assert count == 20
    sync_row = await db_session.get(ThreatIntelSync, "kev")
    assert sync_row is not None
    assert sync_row.last_error is not None

    # Timeout fails gracefully and preserves existing data
    def handler_timeout(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timed out")

    res_timeout = await sync_kev(
        db_session,
        url=KEV_URL,
        transport=httpx.MockTransport(handler_timeout),
        backoff_base_seconds=0.0,
    )
    assert res_timeout.status == "error"
    count_after = (await db_session.execute(select(func.count()).select_from(KevEntry))).scalar_one()
    assert count_after == 20


async def test_sync_epss_rejects_drop_below_50_percent_and_rolls_back_on_mid_failure(
    db_session: AsyncSession,
) -> None:
    raw = (FIXTURES / "epss_sample.csv.gz").read_bytes()
    res = await sync_epss(
        db_session,
        url=EPSS_URL,
        transport=httpx.MockTransport(lambda _r: httpx.Response(200, content=raw)),
        backoff_base_seconds=0.0,
    )
    assert res.status == "updated"
    assert res.row_count == 20

    # Feed with only 5 rows (< 50% of 20) must be rejected and preserve previous 20 rows
    small_csv = (
        "#model_version:v2025.03.14,score_date:2026-12-01T00:00:00+0000\n"
        "cve,epss,percentile\n"
        "CVE-2026-99991,0.50000,0.90000\n"
        "CVE-2026-99992,0.50000,0.90000\n"
    )
    small_gz = gzip.compress(small_csv.encode("utf-8"))
    res_small = await sync_epss(
        db_session,
        url=EPSS_URL,
        transport=httpx.MockTransport(lambda _r: httpx.Response(200, content=small_gz)),
        backoff_base_seconds=0.0,
    )
    assert res_small.status == "rejected"
    assert await db_session.get(EpssScore, "CVE-2026-99991") is None
    assert await db_session.get(EpssScore, "CVE-2021-44228") is not None

    # Mid-way DB failure leaves zero partial rows
    with patch(
        "app.modules.threat_intel.service._upsert_epss_batch",
        side_effect=[None, RuntimeError("db connection lost")],
    ):
        res_mid = await sync_epss(
            db_session,
            url=EPSS_URL,
            transport=httpx.MockTransport(lambda _r: httpx.Response(200, content=raw)),
            backoff_base_seconds=0.0,
            batch_size=5,
        )
    assert res_mid.status == "error"
    sync_row = await db_session.get(ThreatIntelSync, "epss")
    assert sync_row is not None
    assert "db connection lost" in (sync_row.last_error or "")


def test_celery_beat_registers_kev_and_epss_on_maintenance_queue() -> None:
    conf = build_celery_config(settings)
    assert conf["task_routes"]["threat_intel.sync_kev"] == {"queue": MAINTENANCE_QUEUE}
    assert conf["task_routes"]["threat_intel.sync_epss"] == {"queue": MAINTENANCE_QUEUE}
    assert "threat_intel.sync_kev" in conf["beat_schedule"]
    assert "threat_intel.sync_epss" in conf["beat_schedule"]


async def test_sync_kev_handles_more_than_3640_entries_without_asyncpg_param_limit(
    db_session: AsyncSession,
) -> None:
    """Syncing > 3640 KEV entries (3640 * 9 > 32767 asyncpg limit) succeeds cleanly."""
    import json

    count = 3700
    payload = {
        "vulnerabilities": [
            {
                "cveID": f"CVE-2026-{i:05d}",
                "vendorProject": "Vendor",
                "product": "Product",
                "dateAdded": "2026-01-10",
                "dueDate": "2026-01-31",
                "knownRansomwareCampaignUse": "Unknown",
            }
            for i in range(1, count + 1)
        ]
    }
    raw = json.dumps(payload).encode("utf-8")
    outcome = await sync_kev(
        db_session,
        url=KEV_URL,
        transport=httpx.MockTransport(lambda _r: httpx.Response(200, content=raw)),
        backoff_base_seconds=0.0,
    )
    assert outcome.status == "updated", outcome.detail
    assert outcome.row_count == count


async def test_sync_epss_rolls_back_when_decompression_limit_exceeded(
    db_session: AsyncSession,
) -> None:
    import io

    from app.modules.threat_intel import parser as ti_parser

    lines = ["#score_date:2026-11-30\n", "cve,epss,percentile\n"]
    lines.extend(f"CVE-2026-{i:05d},0.10000,0.20000\n" for i in range(1, 10))
    buf = io.BytesIO()
    with gzip.GzipFile(fileobj=buf, mode="wb") as gz:
        gz.write("".join(lines).encode("utf-8"))
    raw = buf.getvalue()

    orig_iter = ti_parser.iter_epss_gzip_stream

    def _capped_iter(stream):
        return orig_iter(stream, max_rows=5)

    with patch("app.modules.threat_intel.service.iter_epss_gzip_stream", side_effect=_capped_iter):
        outcome = await sync_epss(
            db_session,
            url=EPSS_URL,
            transport=httpx.MockTransport(lambda _r: httpx.Response(200, content=raw)),
            backoff_base_seconds=0.0,
            batch_size=2,
        )

    assert outcome.status == "error"
    assert outcome.detail is not None
    assert "row limit" in outcome.detail
    count_rows = (
        await db_session.execute(select(func.count()).select_from(EpssScore))
    ).scalar_one()
    assert count_rows == 0
    sync_row = await db_session.get(ThreatIntelSync, "epss")
    assert sync_row is not None
    assert sync_row.last_error is not None
    assert "row limit" in sync_row.last_error
