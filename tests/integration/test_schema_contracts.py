"""PostgreSQL schema contracts: migration head, index definitions, and column types."""

from __future__ import annotations

from alembic.script import ScriptDirectory
import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.scans.models import Scan

INDEX_CASES = [
    pytest.param(
        "vulnerabilities",
        "ix_vulnerabilities_tenant_status_severity",
        "(tenant_id, status, severity)",
        None,
        id="vulnerabilities-tenant-status-severity",
    ),
    pytest.param(
        "vulnerabilities",
        "ix_vulnerabilities_tenant_created_at",
        "(tenant_id, created_at)",
        None,
        id="vulnerabilities-tenant-created-at",
    ),
    pytest.param(
        "vulnerabilities",
        "ix_vulnerabilities_tenant_closed_at",
        "(tenant_id, closed_at)",
        "closed_at IS NOT NULL",
        id="vulnerabilities-tenant-closed-at",
    ),
    pytest.param(
        "scans",
        "ix_scans_tenant_completed_at",
        "(tenant_id, completed_at)",
        None,
        id="scans-tenant-completed-at",
    ),
    pytest.param(
        "scans",
        "ix_scans_tenant_dispatched_at",
        "(tenant_id, dispatched_at)",
        None,
        id="scans-tenant-dispatched-at",
    ),
]

COLUMN_CASES = [
    pytest.param("scans", "dispatched_at", id="scans-dispatched-at"),
    pytest.param("vulnerabilities", "closed_at", id="vulnerabilities-closed-at"),
]


def test_migration_chain_has_single_head() -> None:
    scripts = ScriptDirectory("migrations")
    assert len(scripts.get_heads()) == 1


@pytest.mark.parametrize("table,index_name,columns,predicate", INDEX_CASES)
async def test_btree_index_definition(
    db_session: AsyncSession,
    table: str,
    index_name: str,
    columns: str,
    predicate: str | None,
) -> None:
    indexdef = (
        await db_session.execute(
            text(
                "SELECT indexdef FROM pg_indexes WHERE schemaname = 'public' "
                "AND tablename = :table AND indexname = :index_name"
            ),
            {"table": table, "index_name": index_name},
        )
    ).scalar_one_or_none()
    assert indexdef is not None, f"Missing index: {index_name}"
    assert f"USING btree {columns}" in indexdef
    assert "UNIQUE" not in indexdef
    if predicate is None:
        assert "WHERE" not in indexdef
    else:
        assert indexdef.split("WHERE", 1)[-1].strip() == f"({predicate})"


async def test_scans_ready_partial_index(db_session: AsyncSession) -> None:
    indexdef = (
        await db_session.execute(
            text(
                "SELECT indexdef FROM pg_indexes WHERE schemaname = 'public' "
                "AND tablename = 'scans' AND indexname = 'ix_scans_ready'"
            )
        )
    ).scalar_one()
    assert "(dispatched_at, id)" in indexdef
    assert "WHERE" in indexdef
    assert "status" in indexdef and "'pending'" in indexdef
    assert "dispatched_at IS NOT NULL" in indexdef
    model_index = next(i for i in Scan.__table__.indexes if i.name == "ix_scans_ready")
    assert str(model_index.dialect_options["postgresql"]["where"]) == (
        "status = 'pending' AND dispatched_at IS NOT NULL"
    )


@pytest.mark.parametrize("table,column_name", COLUMN_CASES)
async def test_nullable_timestamp_column_has_no_default(
    db_session: AsyncSession,
    table: str,
    column_name: str,
) -> None:
    column = (
        await db_session.execute(
            text(
                "SELECT data_type, is_nullable, column_default "
                "FROM information_schema.columns "
                "WHERE table_schema = 'public' AND table_name = :table "
                "AND column_name = :column_name"
            ),
            {"table": table, "column_name": column_name},
        )
    ).one()
    assert column.data_type == "timestamp with time zone"
    assert column.is_nullable == "YES"
    assert column.column_default is None
