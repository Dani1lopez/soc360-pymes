from __future__ import annotations

from typing import Any

from sqlalchemy import ForeignKeyConstraint, Numeric, UniqueConstraint

from app.modules.assets.models import Asset
from app.modules.reports.models import Report
from app.modules.scans.models import Scan
from app.modules.tenants.models import Tenant
from app.modules.vulnerabilities.models import Vulnerability


# ---------------------------------------------------------------------------
# Helpers for model inspection (DB-free — no session needed)
# ---------------------------------------------------------------------------


def _nullable_columns(model_cls: Any) -> set[str]:
    return {str(c.name) for c in model_cls.__mapper__.columns if c.nullable}


def _column_default(table: Any, col_name: str) -> Any:
    """Return the Python-side ColumnDefault arg or None."""
    col = getattr(table.c, col_name)
    if col.default is not None:
        return col.default.arg
    return None


def _unique_constraint_names(model_cls: Any) -> set[str]:
    return {
        str(c.name)
        for c in model_cls.__table__.constraints
        if isinstance(c, UniqueConstraint) and c.name is not None
    }


def _fk_constraint_names(model_cls: Any) -> set[str]:
    return {
        str(c.name)
        for c in model_cls.__table__.constraints
        if isinstance(c, ForeignKeyConstraint) and c.name is not None
    }


# ---------------------------------------------------------------------------
# Asset
# ---------------------------------------------------------------------------


class TestAssetModel:
    """DB-free inspection tests for the Asset model."""

    def test_unique_constraint_for_composite_fk_target(self) -> None:
        names = _unique_constraint_names(Asset)
        assert "uq_assets_id_tenant_id" in names

# ---------------------------------------------------------------------------
# Scan
# ---------------------------------------------------------------------------


class TestScanModel:
    """DB-free inspection tests for the Scan model."""

    def test_unique_constraint_for_composite_fk_target(self) -> None:
        names = _unique_constraint_names(Scan)
        assert "uq_scans_id_tenant_id" in names

    def test_composite_fk_constraint_exists(self) -> None:
        constraint = next(
            c for c in Scan.__table__.constraints
            if isinstance(c, ForeignKeyConstraint)
            and c.name == "fk_scans_asset_tenant"
        )
        assert [column.name for column in constraint.columns] == ["asset_id", "tenant_id"]
        assert [element.target_fullname for element in constraint.elements] == [
            "assets.id", "assets.tenant_id"
        ]
        assert constraint.ondelete == "CASCADE"

    def test_composite_asset_index_exists(self) -> None:
        index = next(i for i in Scan.__table__.indexes if i.name == "ix_scans_asset_tenant")
        assert [column.name for column in index.columns] == ["asset_id", "tenant_id"]

# ---------------------------------------------------------------------------
# Tenant plan extension
# ---------------------------------------------------------------------------


class TestTenantPlanExtension:
    """DB-free inspection tests for the tenant plan-extension columns."""

    def test_report_types_is_nullable(self) -> None:
        n = _nullable_columns(Tenant)
        assert "report_types" in n

    def test_scans_per_day_server_default(self) -> None:
        col = getattr(Tenant.__table__.c, "scans_per_day")
        assert col.server_default is not None
        assert "1" in str(col.server_default.arg)
        assert _column_default(Tenant.__table__, "scans_per_day") == 1

    def test_ai_enrichment_level_server_default(self) -> None:
        col = getattr(Tenant.__table__.c, "ai_enrichment_level")
        assert col.server_default is not None
        assert "basic" in str(col.server_default.arg)
        assert _column_default(Tenant.__table__, "ai_enrichment_level") == "basic"

    def test_report_types_server_default(self) -> None:
        col = getattr(Tenant.__table__.c, "report_types")
        assert col.server_default is not None
        assert "vulnerability" in str(col.server_default.arg)
        default_factory = _column_default(Tenant.__table__, "report_types")
        assert default_factory is not None
        assert default_factory(None) == ["vulnerability"]


# ---------------------------------------------------------------------------
# Vulnerability
# ---------------------------------------------------------------------------


class TestVulnerabilityModel:
    """DB-free inspection tests for the Vulnerability model."""

    def test_cvss_score_is_numeric(self) -> None:
        cvss_type = getattr(Vulnerability.__table__.c, "cvss_score").type
        assert isinstance(cvss_type, Numeric)
        assert cvss_type.precision == 4
        assert cvss_type.scale == 1

    def test_composite_fk_constraint_exists(self) -> None:
        names = _fk_constraint_names(Vulnerability)
        assert "fk_vulnerabilities_scan_tenant" in names

# ---------------------------------------------------------------------------
# Report
# ---------------------------------------------------------------------------


class TestReportModel:
    """DB-free inspection tests for the Report model."""

    def test_composite_fk_constraint_exists(self) -> None:
        names = _fk_constraint_names(Report)
        assert "fk_reports_asset_tenant" in names
