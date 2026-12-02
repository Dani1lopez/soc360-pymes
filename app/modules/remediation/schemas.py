"""Pydantic schemas for F10 remediation agreements, metrics, exclusions, and disputes."""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

AgreementMatch = Literal[
    "kev",
    "severity:critical",
    "severity:high",
    "severity:medium",
    "severity:low",
]


class AgreementRuleSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")

    match: AgreementMatch
    days: int = Field(..., ge=1, le=3650)


class RemediationAgreementProposeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rules: list[AgreementRuleSchema] = Field(..., min_length=1, max_length=5)
    effective_from: datetime

    @field_validator("rules")
    @classmethod
    def _unique_matches(
        cls, rules: list[AgreementRuleSchema]
    ) -> list[AgreementRuleSchema]:
        seen = [r.match for r in rules]
        if len(seen) != len(set(seen)):
            raise ValueError("Duplicate rule match targets are not allowed")
        return rules


class RemediationAgreementResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    relationship_id: UUID
    supplier_tenant_id: UUID
    customer_tenant_id: UUID
    proposed_by_tenant_id: UUID
    accepted_by_tenant_id: UUID | None
    rules: list[AgreementRuleSchema]
    effective_from: datetime
    status: str
    created_at: datetime
    accepted_at: datetime | None


class RemediationAgreementListResponse(BaseModel):
    items: list[RemediationAgreementResponse]


class RemediationExclusionUpsertRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str = Field(..., min_length=3, max_length=500)

    @field_validator("reason")
    @classmethod
    def _strip_non_empty(cls, v: str) -> str:
        cleaned = v.strip()
        if len(cleaned) < 3:
            raise ValueError("Justification must be at least 3 characters")
        return cleaned


class RemediationExclusionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    vulnerability_id: UUID
    status_at_exclusion: str
    category: str
    reason: str
    created_at: datetime
    updated_at: datetime


class SharedExcludedItemResponse(BaseModel):
    """Anonymized exclusion visible to the customer (never exposes CVE or asset)."""

    exclusion_id: UUID
    category: str
    status: str
    reason: str
    disputed: bool = False
    dispute_comment: str | None = None
    dispute_created_at: datetime | None = None


class RemediationDisputeCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    comment: str = Field(..., min_length=3, max_length=1000)

    @field_validator("comment")
    @classmethod
    def _strip_non_empty(cls, v: str) -> str:
        cleaned = v.strip()
        if len(cleaned) < 3:
            raise ValueError("Comment must be at least 3 characters")
        return cleaned


class RemediationDisputeResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    relationship_id: UUID
    exclusion_id: UUID
    status: str
    comment: str
    created_at: datetime


class RemediationMetricsResponse(BaseModel):
    relationship_id: UUID
    agreement_id: UUID | None = None
    has_sufficient_data: bool
    status_label: str
    fixed_in_sla: int = 0
    fixed_out_of_sla: int = 0
    open_in_sla: int = 0
    open_overdue: int = 0
    excluded_count: int = 0
    overall_mttr_days: float | None = None
    mttr_by_category: dict[str, float | None] = Field(default_factory=dict)
    excluded_items: list[SharedExcludedItemResponse] = Field(default_factory=list)
    computed_at: datetime | None = None
