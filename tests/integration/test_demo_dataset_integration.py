"""The demo dataset passes the real schema (constraints, foreign keys, RLS)."""

from __future__ import annotations

from datetime import datetime, timezone
from uuid import UUID

import pytest
from sqlalchemy import func, select

from app.core.database import set_tenant_context
from app.modules.vulnerabilities.models import Vulnerability
from scripts.demo_dataset import build_demo_dataset, insert_demo_dataset
from tests.conftest import TENANT_A_ID

pytestmark = pytest.mark.integration


async def test_inserts_every_row_once_under_tenant_rls(db_session, seed_data) -> None:
    tenant = UUID(TENANT_A_ID)
    await set_tenant_context(db_session, tenant, False)
    dataset = build_demo_dataset(
        tenant_id=tenant,
        now=datetime.now(timezone.utc),
        declared_by_user_id=None,
        approved_by_user_id=None,
    )
    total = sum(
        len(rows)
        for rows in (
            dataset.assets,
            dataset.declarations,
            dataset.scans,
            dataset.vulnerabilities,
        )
    )

    assert await insert_demo_dataset(db_session, dataset) == total
    assert await insert_demo_dataset(db_session, dataset) == 0

    stored = await db_session.scalar(
        select(func.count())
        .select_from(Vulnerability)
        .where(Vulnerability.id.in_([v["id"] for v in dataset.vulnerabilities]))
    )
    assert stored == len(dataset.vulnerabilities)
