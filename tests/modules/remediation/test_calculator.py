"""Unit tests for pure remediation SLA & MTTR calculation (F10 T1)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta, timezone

import pytest

from app.modules.remediation.calculator import (
    AgreementRuleInput,
    RemediationItemInput,
    calculate_remediation_metrics,
)

pytestmark = pytest.mark.unit

BASE = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)
RULES = [
    AgreementRuleInput(match="kev", days=15),
    AgreementRuleInput(match="severity:critical", days=30),
    AgreementRuleInput(match="severity:high", days=45),
]


def test_fixed_within_sla_and_mttr() -> None:
    items = [
        RemediationItemInput(
            vulnerability_id="v1",
            severity="critical",
            is_kev=True,
            status="fixed",
            first_observed_at=BASE,
            fixed_at=BASE + timedelta(days=10),
        ),
        RemediationItemInput(
            vulnerability_id="v2",
            severity="critical",
            is_kev=False,
            status="fixed",
            first_observed_at=BASE,
            fixed_at=BASE + timedelta(days=20),
        ),
    ]
    result = calculate_remediation_metrics(
        items=items,
        rules=RULES,
        effective_from=BASE - timedelta(days=30),
        as_of=BASE + timedelta(days=25),
        completed_scans_in_period=3,
    )
    assert result.has_sufficient_data is True
    assert result.status_label == "ok"
    assert result.fixed_in_sla == 2
    assert result.fixed_out_of_sla == 0
    assert result.open_in_sla == 0
    assert result.open_overdue == 0
    assert result.mttr_by_category["kev"] == pytest.approx(10.0)
    assert result.mttr_by_category["critical"] == pytest.approx(20.0)
    assert result.overall_mttr_days == pytest.approx(15.0)


def test_fixed_out_of_sla() -> None:
    items = [
        RemediationItemInput(
            vulnerability_id="v1",
            severity="high",
            is_kev=True,  # KEV rule (15 days) takes precedence over high (45 days)
            status="fixed",
            first_observed_at=BASE,
            fixed_at=BASE + timedelta(days=18),
        ),
    ]
    result = calculate_remediation_metrics(
        items=items,
        rules=RULES,
        effective_from=BASE - timedelta(days=10),
        as_of=BASE + timedelta(days=20),
        completed_scans_in_period=2,
    )
    assert result.fixed_in_sla == 0
    assert result.fixed_out_of_sla == 1
    assert result.mttr_by_category["kev"] == pytest.approx(18.0)


def test_open_overdue_and_open_in_sla() -> None:
    items = [
        RemediationItemInput(
            vulnerability_id="v-overdue",
            severity="critical",
            is_kev=False,
            status="open",
            first_observed_at=BASE,
            fixed_at=None,
        ),
        RemediationItemInput(
            vulnerability_id="v-in-sla",
            severity="high",
            is_kev=False,
            status="open",
            first_observed_at=BASE + timedelta(days=20),
            fixed_at=None,
        ),
    ]
    result = calculate_remediation_metrics(
        items=items,
        rules=RULES,
        effective_from=BASE - timedelta(days=5),
        as_of=BASE + timedelta(days=35),
        completed_scans_in_period=1,
    )
    assert result.open_overdue == 1
    assert result.open_in_sla == 1
    assert result.overall_mttr_days is None


def test_excluded_with_reason_vs_without_reason() -> None:
    items = [
        RemediationItemInput(
            vulnerability_id="v-exc",
            severity="critical",
            is_kev=False,
            status="accepted_risk",
            first_observed_at=BASE,
            fixed_at=None,
            exclusion_reason="Mitigado con WAF y regla virtual",
        ),
        RemediationItemInput(
            vulnerability_id="v-no-reason",
            severity="critical",
            is_kev=False,
            status="false_positive",
            first_observed_at=BASE,
            fixed_at=None,
            exclusion_reason="   ",
        ),
    ]
    result = calculate_remediation_metrics(
        items=items,
        rules=RULES,
        effective_from=BASE,
        as_of=BASE + timedelta(days=40),
        completed_scans_in_period=2,
    )
    assert result.excluded_count == 1
    assert len(result.excluded_items) == 1
    assert result.excluded_items[0].reason == "Mitigado con WAF y regla virtual"
    assert result.excluded_items[0].status == "accepted_risk"
    # Without justification, it does NOT leave the calculation and counts as overdue
    assert result.open_overdue == 1


def test_reopened_vulnerability_keeps_clock_from_first_observation() -> None:
    # Detected at BASE, closed & reopened later: clock still runs from BASE, not reopen time.
    items = [
        RemediationItemInput(
            vulnerability_id="v-reopened",
            severity="critical",
            is_kev=False,
            status="open",
            first_observed_at=BASE,
            fixed_at=None,
            reopened=True,
        ),
    ]
    result = calculate_remediation_metrics(
        items=items,
        rules=RULES,
        effective_from=BASE - timedelta(days=1),
        as_of=BASE + timedelta(days=31),
        completed_scans_in_period=2,
    )
    assert result.open_overdue == 1
    assert result.open_in_sla == 0


def test_effective_from_after_detection_starts_clock_at_effective_from() -> None:
    # Detected 20 days before agreement effective_from; 15-day KEV SLA starts at effective_from.
    items = [
        RemediationItemInput(
            vulnerability_id="v-pre-existing",
            severity="critical",
            is_kev=True,
            status="fixed",
            first_observed_at=BASE - timedelta(days=20),
            fixed_at=BASE + timedelta(days=10),
        ),
    ]
    result = calculate_remediation_metrics(
        items=items,
        rules=RULES,
        effective_from=BASE,
        as_of=BASE + timedelta(days=12),
        completed_scans_in_period=1,
    )
    assert result.fixed_in_sla == 1
    assert result.fixed_out_of_sla == 0
    assert result.mttr_by_category["kev"] == pytest.approx(10.0)


def test_no_completed_scans_returns_insufficient_data_without_breaches() -> None:
    items = [
        RemediationItemInput(
            vulnerability_id="v1",
            severity="critical",
            is_kev=True,
            status="open",
            first_observed_at=BASE,
            fixed_at=None,
        ),
    ]
    result = calculate_remediation_metrics(
        items=items,
        rules=RULES,
        effective_from=BASE,
        as_of=BASE + timedelta(days=60),
        completed_scans_in_period=0,
    )
    assert result.has_sufficient_data is False
    assert result.status_label == "sin datos suficientes"
    assert result.open_overdue == 0
    assert result.fixed_out_of_sla == 0


def test_non_utc_datetimes_are_normalized_to_utc() -> None:
    madrid_tz = timezone(timedelta(hours=2))
    observed_madrid = datetime(2026, 1, 1, 14, 0, tzinfo=madrid_tz)  # 12:00 UTC
    fixed_utc = datetime(2026, 1, 16, 12, 0, tzinfo=UTC)  # exactly 15 days later
    items = [
        RemediationItemInput(
            vulnerability_id="v-tz",
            severity="critical",
            is_kev=True,
            status="fixed",
            first_observed_at=observed_madrid,
            fixed_at=fixed_utc,
        ),
    ]
    result = calculate_remediation_metrics(
        items=items,
        rules=RULES,
        effective_from=datetime(2026, 1, 1, 12, 0, tzinfo=UTC),
        as_of=fixed_utc,
        completed_scans_in_period=1,
    )
    assert result.fixed_in_sla == 1
    assert result.mttr_by_category["kev"] == pytest.approx(15.0)
