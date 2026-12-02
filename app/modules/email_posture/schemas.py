"""Pydantic v2 schemas for the email posture API."""

from __future__ import annotations

import re
import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.modules.email_posture.checker import OverallPosture

_SELECTOR_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")


class EmailPostureCheckRequest(BaseModel):
    """Optional request body when triggering an on-demand email posture check."""

    model_config = ConfigDict(extra="forbid")

    dkim_selectors: list[str] = Field(default_factory=list, max_length=10)

    @field_validator("dkim_selectors")
    @classmethod
    def validate_selectors(cls, values: list[str]) -> list[str]:
        cleaned: list[str] = []
        for raw in values:
            sel = raw.strip().lower()
            if not sel or not _SELECTOR_RE.match(sel):
                raise ValueError(f"Invalid DKIM selector: {raw!r}")
            if sel not in cleaned:
                cleaned.append(sel)
        return cleaned


class MxResultSchema(BaseModel):
    status: Literal["present", "null_mx", "missing", "unknown"]
    hosts: list[str] = Field(default_factory=list)
    has_mx: bool = False
    error: str | None = None


class SpfResultSchema(BaseModel):
    status: Literal[
        "valid",
        "softfail_all",
        "weak_all",
        "missing",
        "multiple_records",
        "too_many_lookups",
        "invalid",
        "unknown",
    ]
    record: str | None = None
    all_qualifier: str | None = None
    lookup_count: int = 0
    mechanisms: list[str] = Field(default_factory=list)
    error: str | None = None


class DmarcResultSchema(BaseModel):
    status: Literal[
        "enforced",
        "monitoring",
        "partial_enforcement",
        "missing",
        "invalid",
        "unknown",
    ]
    policy: str | None = None
    subdomain_policy: str | None = None
    pct: int = 100
    rua: list[str] = Field(default_factory=list)
    adkim: str = "r"
    aspf: str = "r"
    record: str | None = None
    inherited_from: str | None = None
    error: str | None = None


class DkimSelectorResultSchema(BaseModel):
    selector: str
    status: Literal["found", "revoked", "not_found", "invalid", "unknown"]
    record: str | None = None
    key_type: str | None = None


class DkimResultSchema(BaseModel):
    status: Literal["found", "not_found_in_tested_selectors", "revoked", "unknown"]
    tested_selectors: list[str] = Field(default_factory=list)
    found_selectors: list[str] = Field(default_factory=list)
    records: list[DkimSelectorResultSchema] = Field(default_factory=list)


class MtaStsResultSchema(BaseModel):
    status: Literal["present", "missing", "invalid", "unknown"]
    record: str | None = None
    policy_id: str | None = None
    error: str | None = None


class EmailPostureResultsSchema(BaseModel):
    schema_version: int = 1
    domain: str
    overall: OverallPosture
    mx: MxResultSchema
    spf: SpfResultSchema
    dmarc: DmarcResultSchema
    dkim: DkimResultSchema
    mta_sts: MtaStsResultSchema
    queries_used: int


class EmailPostureGuidanceItem(BaseModel):
    code: str
    protocol: Literal["spf", "dmarc", "dkim", "mta_sts", "general"]
    severity: Literal["high", "medium", "info"]
    title: str
    what_it_means: str
    steps: list[str]
    suggested_record: str | None = None
    suggested_record_host: str | None = None
    reference_url: str


class EmailPostureCheckResponse(BaseModel):
    id: uuid.UUID
    asset_id: uuid.UUID
    domain: str
    checked_at: datetime
    overall: OverallPosture
    results: EmailPostureResultsSchema
    guidance: list[EmailPostureGuidanceItem]


class EmailPostureDomainSummary(BaseModel):
    asset_id: uuid.UUID
    domain: str
    verified: bool
    latest_check_id: uuid.UUID | None = None
    latest_checked_at: datetime | None = None
    latest_overall: OverallPosture | None = None
    latest_results: EmailPostureResultsSchema | dict[str, Any] | None = None
    latest_guidance: list[EmailPostureGuidanceItem] = Field(default_factory=list)


class EmailPostureDomainListResponse(BaseModel):
    items: list[EmailPostureDomainSummary]
    total: int
    limit: int
    offset: int


class EmailPostureHistoryItem(BaseModel):
    id: uuid.UUID
    asset_id: uuid.UUID
    checked_at: datetime
    overall: OverallPosture
    results: EmailPostureResultsSchema | dict[str, Any]


class EmailPostureHistoryResponse(BaseModel):
    items: list[EmailPostureHistoryItem]
    total: int
    limit: int
    offset: int
