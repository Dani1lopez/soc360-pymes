"""Integration test for the multiprocess-safe metrics registry.

Real worker processes import the application's metrics from
``app.core.metrics``, increment them and call ``mark_process_dead`` (as
Gunicorn's ``child_exit`` hook does). The aggregated registry must expose the
exact values contributed by every worker.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from prometheus_client import CollectorRegistry, multiprocess

_REPO_ROOT = Path(__file__).resolve().parents[2]

_WORKER_SCRIPT = """\
import os

from prometheus_client import multiprocess

from app.core.metrics import METRIC_OUTAGES

METRIC_OUTAGES.labels(flow={flow!r}).inc({count!r})
multiprocess.mark_process_dead(os.getpid())
"""


def _run_worker(multiproc_dir: Path, flow: str, count: int) -> None:
    """Run one OS process that increments the app's outage counter."""
    env = {**os.environ, "PROMETHEUS_MULTIPROC_DIR": str(multiproc_dir)}
    result = subprocess.run(
        [sys.executable, "-c", _WORKER_SCRIPT.format(flow=flow, count=count)],
        capture_output=True,
        text=True,
        timeout=30,
        cwd=_REPO_ROOT,
        env=env,
    )
    assert result.returncode == 0, result.stderr


def test_app_counter_values_survive_dead_workers(tmp_path: Path) -> None:
    """Values from dead workers are summed per flow in the aggregated registry."""
    _run_worker(tmp_path, "auth_login_service", 2)
    _run_worker(tmp_path, "auth_login_service", 1)
    _run_worker(tmp_path, "auth_refresh_service", 5)

    registry = CollectorRegistry()
    multiprocess.MultiProcessCollector(registry, path=str(tmp_path))

    def sample(flow: str) -> float | None:
        return registry.get_sample_value(
            "soc360_redis_outages_total", {"flow": flow}
        )

    assert sample("auth_login_service") == 3.0
    assert sample("auth_refresh_service") == 5.0
