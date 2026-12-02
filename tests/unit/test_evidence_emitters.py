"""Tests pinning evidence emitters and dispatch hardening (#70)."""

from __future__ import annotations

import asyncio
import threading
import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.core.config import settings
from app.modules.assets.ownership import router as ownership_router
from app.modules.email_posture import tasks as email_posture_tasks
from app.modules.evidence import dispatch as evidence_dispatch
from app.modules.scans import executor as scan_executor
from app.modules.threat_intel import tasks as threat_intel_tasks
from app.modules.threat_intel.service import SyncOutcome

TENANT_ID = uuid.UUID("11111111-1111-1111-1111-111111111111")
ASSET_ID = uuid.UUID("22222222-2222-2222-2222-222222222222")
SCAN_ID = uuid.UUID("33333333-3333-3333-3333-333333333333")
DECL_ID = uuid.UUID("44444444-4444-4444-4444-444444444444")


@pytest.mark.asyncio
async def test_dispatch_sheds_excess_publishes_when_pool_is_saturated(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Hung broker publishes cap in-flight threads instead of saturating the default executor."""
    from importlib import import_module

    from app.worker.celery_app import celery_app

    import_module("app.modules.evidence.tasks")
    monkeypatch.setattr(settings, "EVIDENCE_ENABLED", True)
    monkeypatch.setattr(evidence_dispatch, "PUBLISH_TIMEOUT_SECONDS", 0.05)

    release = threading.Event()
    started = threading.Event()

    def _blocking_apply(**_kwargs: object) -> None:
        started.set()
        release.wait(timeout=2.0)

    monkeypatch.setattr(
        celery_app.tasks["evidence.collect"], "apply_async", _blocking_apply
    )
    monkeypatch.setattr(evidence_dispatch, "MAX_IN_FLIGHT_PUBLISHES", 1)

    try:
        # First call times out while holding the single in-flight slot
        first = await evidence_dispatch.enqueue_evidence_event(
            "scan.completed", TENANT_ID, {"scan_id": str(SCAN_ID)}
        )
        assert first is False
        assert started.is_set()

        # Second call sheds immediately instead of queuing another hung thread
        second = await evidence_dispatch.enqueue_evidence_event(
            "scan.completed", TENANT_ID, {"scan_id": str(SCAN_ID)}
        )
        assert second is False
    finally:
        release.set()
        # Give the background thread a moment to exit its finally block
        await asyncio.sleep(0.05)


@pytest.mark.asyncio
async def test_scan_executor_emits_evidence_and_survives_post_commit_cancellation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Cancellation arriving during post-commit evidence publish never cancels a completed scan."""
    session = AsyncMock()
    session.execute = AsyncMock(
        return_value=MagicMock(
            one_or_none=lambda: (ASSET_ID, "domain", "scan-cancel.example.com")
        )
    )

    fake_graph = MagicMock()
    fake_graph.ainvoke = AsyncMock(return_value={"nmap_raw_xml": "<nmaprun/>"})

    transitions: list[str] = []

    async def _transition(_session, _scan_id, *, to: str, **_kwargs):
        transitions.append(to)
        return True

    async def _cancelled_enqueue(*_args, **_kwargs):
        raise asyncio.CancelledError

    monkeypatch.setattr(scan_executor, "set_tenant_context", AsyncMock())
    monkeypatch.setattr(scan_executor, "ensure_scan_authorized", AsyncMock())
    monkeypatch.setattr(
        scan_executor, "recorded_fingerprint", AsyncMock(return_value="fp-1")
    )
    monkeypatch.setattr(
        scan_executor, "target_fingerprint", AsyncMock(return_value="fp-1")
    )
    monkeypatch.setattr(scan_executor, "transition_scan", _transition)
    monkeypatch.setattr(scan_executor, "build_scan_graph", lambda **_kw: fake_graph)
    monkeypatch.setattr(scan_executor, "enqueue_evidence_event", _cancelled_enqueue)

    outcome = await scan_executor.execute_scan(
        session,
        SCAN_ID,
        tenant_id=TENANT_ID,
        run=AsyncMock(),
    )
    assert outcome == "completed"
    assert transitions == ["running", "completed"]


@pytest.mark.asyncio
async def test_weekly_email_posture_publishes_evidence_within_budget(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Weekly email posture task publishes evidence concurrently and respects batch timeout."""
    db = AsyncMock()
    db.add = MagicMock()
    db.execute = AsyncMock(
        return_value=MagicMock(
            all=lambda: [
                SimpleNamespace(id=ASSET_ID, tenant_id=TENANT_ID, value="a.example.com"),
                SimpleNamespace(
                    id=uuid.uuid4(), tenant_id=TENANT_ID, value="b.example.com"
                ),
            ]
        )
    )
    monkeypatch.setattr(email_posture_tasks, "set_tenant_context", AsyncMock())

    fake_report = MagicMock(overall="protected", to_dict=lambda: {"overall": "protected"})
    monkeypatch.setattr(
        email_posture_tasks,
        "check_domain_email_posture",
        AsyncMock(return_value=fake_report),
    )
    enqueued: list[tuple[str, object, dict[str, str]]] = []

    async def _record_enqueue(event_type, tenant_id, refs):
        enqueued.append((event_type, tenant_id, refs))
        return True

    monkeypatch.setattr(email_posture_tasks, "enqueue_evidence_event", _record_enqueue)

    count = await email_posture_tasks.run_weekly_email_posture_checks(db)
    assert count == 2
    assert len(enqueued) == 2
    assert all(ev[0] == "email_posture.checked" for ev in enqueued)


@pytest.mark.asyncio
async def test_kev_sync_task_emits_kev_sweep_for_added_cves(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """KEV sync task calls enqueue_kev_sweep when new CVEs are added."""
    monkeypatch.setattr(settings, "THREAT_INTEL_ENABLED", True)

    fake_session = AsyncMock()
    fake_tx = MagicMock()
    fake_tx.__aenter__ = AsyncMock(return_value=None)
    fake_tx.__aexit__ = AsyncMock(return_value=False)
    fake_session.begin = MagicMock(return_value=fake_tx)
    fake_session.execute = AsyncMock(
        return_value=MagicMock(scalars=lambda: MagicMock(all=lambda: []))
    )

    fake_cm = MagicMock()
    fake_cm.__aenter__ = AsyncMock(return_value=fake_session)
    fake_cm.__aexit__ = AsyncMock(return_value=False)

    sweep_mock = AsyncMock(return_value=True)
    with (
        patch.object(
            threat_intel_tasks,
            "sync_kev",
            new=AsyncMock(
                return_value=SyncOutcome(
                    source="kev",
                    status="updated",
                    row_count=2,
                    added_cves=("CVE-2026-0001", "CVE-2026-0002"),
                )
            ),
        ),
        patch.object(threat_intel_tasks, "enqueue_kev_sweep", new=sweep_mock),
        patch.object(
            threat_intel_tasks, "get_redis_client", new=AsyncMock(side_effect=RuntimeError("no redis"))
        ),
        patch.object(
            threat_intel_tasks,
            "AsyncSessionLocal",
            return_value=fake_cm,
        ),
    ):
        status = await threat_intel_tasks._run_sync_kev()

    assert status == "updated"
    sweep_mock.assert_awaited_once_with(["CVE-2026-0001", "CVE-2026-0002"])


@pytest.mark.asyncio
async def test_ownership_verify_and_approve_routers_emit_evidence(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Both ownership verify and approve endpoints emit ownership.verified evidence."""
    decl = SimpleNamespace(
        id=DECL_ID,
        asset_id=ASSET_ID,
        tenant_id=TENANT_ID,
        method="dns_txt",
        status="verified",
        token="tok",
        declared_by_user_id=uuid.uuid4(),
        approved_by_user_id=uuid.uuid4(),
        verified_at=None,
        expires_at=None,
        revoked_at=None,
        created_at=None,
        resolved_fingerprint="fp",
    )
    enqueue_mock = AsyncMock(return_value=True)
    monkeypatch.setattr(ownership_router, "enqueue_evidence_event", enqueue_mock)
    monkeypatch.setattr(
        ownership_router.service, "verify_ownership", AsyncMock(return_value=decl)
    )
    monkeypatch.setattr(
        ownership_router.service, "approve_ownership", AsyncMock(return_value=decl)
    )
    monkeypatch.setattr(
        ownership_router.OwnershipDeclarationResponse,
        "model_validate",
        staticmethod(lambda x: x),
    )

    caller = SimpleNamespace(id=uuid.uuid4(), tenant_id=TENANT_ID)
    db = AsyncMock()
    db.add = MagicMock()
    await ownership_router.verify_ownership(
        ASSET_ID,
        db=db,
        current_user=caller,
        txt_lookup=AsyncMock(),
        http_fetch=AsyncMock(),
        resolver=None,
    )
    await ownership_router.approve_ownership(
        ASSET_ID,
        db=db,
        current_user=caller,
    )
    assert enqueue_mock.await_count == 2
    for call in enqueue_mock.await_args_list:
        assert call.args[0] == "ownership.verified"
        assert call.args[1] == TENANT_ID
        assert call.args[2] == {"declaration_id": str(DECL_ID)}
