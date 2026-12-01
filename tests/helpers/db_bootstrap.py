"""Database bootstrap helpers for the test suite.

Pure helpers used by tests/conftest.py. Every input is passed explicitly, so
importing this module reads no environment and has no side effects. Fixtures
and the worker bootstrap orchestration stay in tests/conftest.py.
"""

from __future__ import annotations

import os
import re
import subprocess
from collections.abc import Sequence
from pathlib import Path

from sqlalchemy import make_url

SAFE_IDENTIFIER = re.compile(r"^[A-Za-z0-9_]+$")


def worker_scoped_db_url(url: str, worker_id: str) -> str:
    """Append the xdist worker id to the URL's database name.

    Every pytest-xdist worker is a separate process running the full suite
    against the SAME Postgres instance. Without a distinct database per
    worker, two workers would concurrently ``alembic downgrade base`` /
    ``upgrade head`` the same physical database, corrupting each other's
    schema and data mid-test-run.
    """
    if not worker_id:
        return url
    parsed = make_url(url)
    if (parsed.database or "").endswith(f"_{worker_id}"):
        # Already scoped (e.g. the env was exported by this module and the
        # module is evaluated again in the same process): never double-scope.
        return url
    if not parsed.database or not SAFE_IDENTIFIER.match(worker_id):
        raise RuntimeError(
            "Cannot derive a worker-scoped database name from "
            f"{parsed.render_as_string(hide_password=True)!r} and worker id "
            f"{worker_id!r}."
        )
    # render_as_string(hide_password=False) is required: str(url) masks the
    # password as "***" by default, which would silently break every
    # connection made with this worker-scoped URL.
    return parsed.set(database=f"{parsed.database}_{worker_id}").render_as_string(
        hide_password=False
    )


def assert_safe_test_database(environment: str, migration_database_url: str) -> None:
    """Fail closed before any destructive migration reset.

    Guards against a misconfigured MIGRATION_DATABASE_URL wiping a real
    database: the environment must not be production/staging and the target
    DB name must look like a test database.
    """
    env = environment.lower()
    if env in {"production", "prod", "staging"}:
        raise RuntimeError(f"Refusing destructive DB reset in ENVIRONMENT={env!r}")
    db_name = (make_url(migration_database_url).database or "").lower()
    if "test" not in db_name:
        raise RuntimeError(
            f"Refusing 'alembic downgrade base': database {db_name!r} does not "
            "look like a test database (name must contain 'test')."
        )


def run_alembic(args: Sequence[str], *, database_url: str, project_root: Path) -> None:
    """Run an alembic command with the migration database URL in its env."""
    env = {
        **os.environ,
        "DATABASE_URL_MIGRATION": database_url,
    }
    result = subprocess.run(
        ["uv", "run", "alembic", *args],
        cwd=project_root,
        capture_output=True,
        text=True,
        timeout=120,
        env=env,
    )
    if result.returncode != 0:
        raise RuntimeError(
            f"alembic {' '.join(args)} failed:\n"
            f"stdout: {result.stdout}\n"
            f"stderr: {result.stderr}"
        )
