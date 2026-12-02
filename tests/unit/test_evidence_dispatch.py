"""Best-effort evidence publishing never leaks broker failures (F04)."""

from importlib import import_module
from unittest.mock import MagicMock
import uuid

import pytest

from app.core.config import settings
from app.worker.celery_app import celery_app

TENANT = uuid.UUID("11111111-1111-1111-1111-111111111111")


@pytest.mark.parametrize("outcome", ["success", "error", "timeout", "disabled"])
async def test_enqueue_evidence_event(monkeypatch, outcome):
    dispatch = import_module("app.modules.evidence.dispatch")
    import_module("app.modules.evidence.tasks")
    publish = MagicMock(side_effect=RuntimeError("broker unavailable") if outcome == "error" else None)
    monkeypatch.setattr(celery_app.tasks["evidence.collect"], "apply_async", publish)
    monkeypatch.setattr(settings, "EVIDENCE_ENABLED", outcome != "disabled")
    if outcome == "timeout":
        async def timeout(awaitable, *, timeout):
            assert timeout == 3
            awaitable.close()
            raise TimeoutError
        monkeypatch.setattr(dispatch.asyncio, "wait_for", timeout)
    result = await dispatch.enqueue_evidence_event(
        "ownership.verified", TENANT, {"declaration_id": "d-1"}
    )
    assert result is (outcome == "success")
    if outcome in {"disabled", "timeout"}:
        publish.assert_not_called()
    else:
        publish.assert_called_once()
        assert publish.call_args.kwargs["args"] == [
            "ownership.verified",
            str(TENANT),
            {"declaration_id": "d-1"},
        ]
        assert publish.call_args.kwargs["queue"] == "maintenance"
        assert publish.call_args.kwargs["retry_policy"]["max_retries"] == 2


@pytest.mark.parametrize("outcome", ["success", "error", "timeout", "disabled", "empty"])
async def test_enqueue_kev_sweep(monkeypatch, outcome):
    dispatch = import_module("app.modules.evidence.dispatch")
    import_module("app.modules.evidence.tasks")
    publish = MagicMock(side_effect=RuntimeError("broker unavailable") if outcome == "error" else None)
    monkeypatch.setattr(celery_app.tasks["evidence.kev_sweep"], "apply_async", publish)
    monkeypatch.setattr(settings, "EVIDENCE_ENABLED", outcome not in {"disabled"})
    if outcome == "timeout":
        async def timeout(awaitable, *, timeout):
            awaitable.close()
            raise TimeoutError
        monkeypatch.setattr(dispatch.asyncio, "wait_for", timeout)
    cves = [] if outcome == "empty" else ["CVE-2026-0001", " ", "CVE-2026-0001", "CVE-2026-0002"]
    result = await dispatch.enqueue_kev_sweep(cves)
    assert result is (outcome == "success")
    if outcome in {"disabled", "timeout", "empty"}:
        publish.assert_not_called()
    else:
        publish.assert_called_once()
        assert publish.call_args.kwargs["args"] == [["CVE-2026-0001", "CVE-2026-0002"]]
        assert publish.call_args.kwargs["queue"] == "maintenance"
