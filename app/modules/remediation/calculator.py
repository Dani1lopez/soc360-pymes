"""Pure SLA & MTTR calculation engine for F10 remediation agreements.

Rules:
- All timestamps are normalized to UTC before comparison.
- Clock start: ``max(first_observed_at, effective_from)``.
- Reopened vulnerabilities: the clock continues from ``first_observed_at`` (never
  reset on reopen), clamped by ``effective_from`` if the agreement started later.
- ``accepted_risk`` and ``false_positive`` leave the SLA/MTTR calculation only when
  a non-empty ``exclusion_reason`` is provided; without justification they remain
  subject to SLA evaluation.
- If ``completed_scans_in_period == 0`` (failed or absent scans), no breach is
  recorded and ``status_label`` is ``"sin datos suficientes"``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Literal

AgreementMatch = Literal[
    "kev",
    "severity:critical",
    "severity:high",
    "severity:medium",
    "severity:low",
]

DEFAULT_KEV_DAYS = 14  # CISA BOD 22-01 baseline for post-2021 CVEs


@dataclass(frozen=True)
class AgreementRuleInput:
    """Single SLA rule within a remediation agreement."""

    match: AgreementMatch
    days: int


@dataclass(frozen=True)
class RemediationItemInput:
    """Normalized vulnerability input for pure SLA/MTTR calculation."""

    vulnerability_id: str
    severity: str
    is_kev: bool
    status: str
    first_observed_at: datetime
    fixed_at: datetime | None = None
    reopened: bool = False
    exclusion_reason: str | None = None
    exclusion_id: str | None = None


@dataclass(frozen=True)
class ExcludedItemSummary:
    """Anonymized summary of an excluded vulnerability visible to the customer."""

    exclusion_id: str | None
    category: str
    status: str
    reason: str


@dataclass(frozen=True)
class RemediationMetricsResult:
    """Aggregated SLA compliance counts and MTTR by category."""

    has_sufficient_data: bool
    status_label: str
    fixed_in_sla: int = 0
    fixed_out_of_sla: int = 0
    open_in_sla: int = 0
    open_overdue: int = 0
    excluded_count: int = 0
    overall_mttr_days: float | None = None
    mttr_by_category: dict[str, float | None] = field(default_factory=dict)
    excluded_items: list[ExcludedItemSummary] = field(default_factory=list)


def _to_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def _match_rule(
    item: RemediationItemInput,
    rule_map: dict[str, int],
) -> tuple[str, int] | None:
    if item.is_kev and "kev" in rule_map:
        return "kev", rule_map["kev"]
    sev_key = f"severity:{item.severity}"
    if sev_key in rule_map:
        return item.severity, rule_map[sev_key]
    return None


def calculate_remediation_metrics(
    *,
    items: list[RemediationItemInput],
    rules: list[AgreementRuleInput],
    effective_from: datetime,
    as_of: datetime,
    completed_scans_in_period: int,
) -> RemediationMetricsResult:
    """Compute aggregated SLA compliance and MTTR without exposing CVEs or assets."""
    if completed_scans_in_period <= 0:
        return RemediationMetricsResult(
            has_sufficient_data=False,
            status_label="sin datos suficientes",
        )

    eff_utc = _to_utc(effective_from)
    as_of_utc = _to_utc(as_of)
    rule_map: dict[str, int] = {str(r.match): r.days for r in rules}

    fixed_in_sla = 0
    fixed_out_of_sla = 0
    open_in_sla = 0
    open_overdue = 0
    excluded_items: list[ExcludedItemSummary] = []

    durations_by_cat: dict[str, list[float]] = {}
    all_durations: list[float] = []

    for item in items:
        matched = _match_rule(item, rule_map)
        if matched is None:
            continue
        category, sla_days = matched

        reason = (item.exclusion_reason or "").strip()
        if item.status in ("accepted_risk", "false_positive") and reason:
            excluded_items.append(
                ExcludedItemSummary(
                    exclusion_id=item.exclusion_id,
                    category=category,
                    status=item.status,
                    reason=reason,
                )
            )
            continue

        observed_utc = _to_utc(item.first_observed_at)
        # Reopened vulnerabilities keep their first_observed_at clock;
        # agreements effective after detection start counting at effective_from.
        clock_start = max(observed_utc, eff_utc)
        deadline = clock_start + timedelta(days=sla_days)

        if item.status == "fixed" and item.fixed_at is not None:
            fixed_utc = _to_utc(item.fixed_at)
            duration_days = max(0.0, (fixed_utc - clock_start).total_seconds()) / 86400.0
            durations_by_cat.setdefault(category, []).append(duration_days)
            all_durations.append(duration_days)
            if fixed_utc <= deadline:
                fixed_in_sla += 1
            else:
                fixed_out_of_sla += 1
        else:
            if as_of_utc <= deadline:
                open_in_sla += 1
            else:
                open_overdue += 1

    mttr_by_category: dict[str, float | None] = {
        cat: sum(vals) / len(vals) for cat, vals in durations_by_cat.items()
    }
    overall_mttr = (
        sum(all_durations) / len(all_durations) if all_durations else None
    )

    return RemediationMetricsResult(
        has_sufficient_data=True,
        status_label="ok",
        fixed_in_sla=fixed_in_sla,
        fixed_out_of_sla=fixed_out_of_sla,
        open_in_sla=open_in_sla,
        open_overdue=open_overdue,
        excluded_count=len(excluded_items),
        overall_mttr_days=overall_mttr,
        mttr_by_category=mttr_by_category,
        excluded_items=excluded_items,
    )
