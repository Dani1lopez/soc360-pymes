"""Invariants of the demo dataset the seed adds for the read-only demo."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

import pytest

from scripts.demo_dataset import RESERVED_ASSET_VALUES, build_demo_dataset

TENANT = uuid.UUID("00000000-0000-0000-0000-000000000001")
ADMIN = uuid.UUID("00000000-0000-0000-0000-000000000011")
SUPERADMIN = uuid.UUID("00000000-0000-0000-0000-000000000010")
NOW = datetime(2026, 12, 1, 18, 0, tzinfo=timezone.utc)


def _dataset():
    return build_demo_dataset(
        tenant_id=TENANT,
        now=NOW,
        declared_by_user_id=ADMIN,
        approved_by_user_id=SUPERADMIN,
    )


def test_is_deterministic_so_a_second_seed_inserts_nothing() -> None:
    assert _dataset() == _dataset()


def test_every_row_belongs_to_the_seeded_tenant() -> None:
    data = _dataset()
    rows = [*data.assets, *data.declarations, *data.scans, *data.vulnerabilities]
    assert {row["tenant_id"] for row in rows} == {TENANT}
    ids = [row["id"] for row in rows]
    assert len(ids) == len(set(ids))


def test_values_satisfy_the_check_constraints() -> None:
    data = _dataset()
    assert {a["asset_type"] for a in data.assets} <= {
        "hostname",
        "domain",
        "ip",
        "web_app",
        "subnet",
        "cloud_resource",
    }
    assert {a["status"] for a in data.assets} <= {"active", "inactive", "archived"}
    assert {s["scan_type"] for s in data.scans} <= {
        "discovery",
        "vulnerability",
        "web",
        "full",
    }
    assert {s["status"] for s in data.scans} <= {"completed", "failed"}
    assert {v["severity"] for v in data.vulnerabilities} == {
        "critical",
        "high",
        "medium",
        "low",
        "info",
    }
    assert {v["status"] for v in data.vulnerabilities} == {
        "open",
        "fixed",
        "accepted_risk",
        "false_positive",
    }


def test_fits_the_starter_plan_and_leaves_the_guided_target_free() -> None:
    data = _dataset()
    assert len(data.assets) <= 20
    assert not {a["value"] for a in data.assets} & RESERVED_ASSET_VALUES


def test_no_scan_is_dispatched_today_so_the_daily_quota_stays_free() -> None:
    for scan in _dataset().scans:
        assert scan["dispatched_at"].date() < NOW.date()
        assert scan["dispatched_at"] < scan["started_at"] < scan["completed_at"] < NOW


def test_only_a_failed_scan_has_a_failure_reason() -> None:
    for scan in _dataset().scans:
        assert (scan["failure_reason"] is not None) == (scan["status"] == "failed")


def test_every_scanned_asset_has_a_verified_declaration() -> None:
    data = _dataset()
    declared = {d["asset_id"] for d in data.declarations if d["status"] == "verified"}
    assert {s["asset_id"] for s in data.scans} <= declared
    values = {a["id"]: a["value"] for a in data.assets}
    for declaration in data.declarations:
        assert declaration["declared_value"] == values[declaration["asset_id"]]
        assert declaration["approved_by_user_id"] == SUPERADMIN


def test_findings_point_at_completed_scans_and_close_consistently() -> None:
    data = _dataset()
    completed = {s["id"]: s for s in data.scans if s["status"] == "completed"}
    for vuln in data.vulnerabilities:
        scan = completed[vuln["scan_id"]]
        assert vuln["created_at"] == scan["completed_at"]
        assert (vuln["closed_at"] is None) == (vuln["status"] == "open")
        if vuln["closed_at"] is not None:
            assert vuln["created_at"] < vuln["closed_at"] < NOW


def test_hosts_are_reserved_names_or_private_addresses() -> None:
    for asset in _dataset().assets:
        value = asset["value"]
        assert value.startswith("192.168.") or value.rstrip("/").endswith(
            ".example"
        ), value


def test_rejects_a_naive_now() -> None:
    with pytest.raises(ValueError):
        build_demo_dataset(
            tenant_id=TENANT,
            now=NOW.replace(tzinfo=None),
            declared_by_user_id=None,
            approved_by_user_id=None,
        )


def test_dates_follow_now() -> None:
    later = build_demo_dataset(
        tenant_id=TENANT,
        now=NOW + timedelta(days=10),
        declared_by_user_id=None,
        approved_by_user_id=None,
    )
    assert later.scans[0]["dispatched_at"] == _dataset().scans[0][
        "dispatched_at"
    ] + timedelta(days=10)
