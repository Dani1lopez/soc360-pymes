import subprocess
import shutil
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


def test_uv_run_celery_help_runs():
    if shutil.which("uv") is None:
        pytest.skip(
            "uv CLI is unavailable; this runtime smoke is covered by the test-uv CI job"
        )

    result = subprocess.run(
        ["uv", "run", "celery", "--help"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, f"uv run celery --help failed: {result.stderr}"
    assert (
        "Celery command entrypoint" in result.stdout
    ), "Celery CLI usage must be printed"
