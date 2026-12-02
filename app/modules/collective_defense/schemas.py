"""Pydantic v2 schemas for F09 collective defense."""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


# --- Lookalike domains (Slice A) ---


class LookalikeFindingResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    base_domain: str
    candidate: str
    technique: str
    has_mx: bool
    has_a: bool
    source: Literal["dns", "ct_log", "both"]
    first_seen: datetime
    last_seen: datetime
    status: Literal["new", "dismissed", "reported", "own_defensive"]


class LookalikeListResponse(BaseModel):
    items: list[LookalikeFindingResponse]
    total: int
    limit: int
    offset: int


class LookalikeStatusUpdateRequest(BaseModel):
    status: Literal["dismissed", "reported", "own_defensive"]


class LookalikeCheckRequest(BaseModel):
    domain: str = Field(..., min_length=3, max_length=253)
    include_ct_logs: bool = True


class LookalikeCheckResponse(BaseModel):
    base_domain: str
    checked_candidates: int
    wildcard_detected: bool
    ct_degraded: bool
    new_findings: int
    findings: list[LookalikeFindingResponse]


# --- Verified IBANs & Invoice check (Slice B) ---


class VerifiedIBANCreateRequest(BaseModel):
    iban: str = Field(..., min_length=15, max_length=42)
    label: str | None = Field(default=None, max_length=100)


class VerifiedIBANResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    last4: str
    country_code: str
    key_version: int
    label: str | None
    created_at: datetime
    retired_at: datetime | None


class VerifiedIBANListResponse(BaseModel):
    items: list[VerifiedIBANResponse]
    total: int


class InvoiceCheckRequest(BaseModel):
    supplier_tenant_id: UUID | None = None
    iban: str | None = Field(default=None, min_length=15, max_length=42)
    sender_domain: str | None = Field(default=None, min_length=3, max_length=253)


class InvoiceCheckSignal(BaseModel):
    code: str
    severity: Literal["ok", "info", "warning"]
    title: str
    why: str
    what_to_do: str


class InvoiceCheckResponse(BaseModel):
    supplier_tenant_id: UUID | None
    supplier_name: str | None
    iban_status: Literal["matched", "mismatch", "no_reference", "not_checked"]
    signals: list[InvoiceCheckSignal]


# --- Fraud indicators & disputes (Slice C) ---


class FraudIndicatorCreateRequest(BaseModel):
    kind: Literal["domain", "iban_hmac"]
    value: str = Field(..., min_length=3, max_length=253)
    target_tenant_id: UUID | None = None
    reason: str = Field(..., min_length=10, max_length=1000)


class FraudIndicatorDisputeRequest(BaseModel):
    reason: str = Field(..., min_length=10, max_length=1000)


class FraudIndicatorResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    kind: Literal["domain", "iban_hmac"]
    value: str
    reported_by_tenant_id: UUID
    target_tenant_id: UUID | None
    reason: str
    weight: float
    status: Literal["suspected", "disputed", "dismissed"]
    dispute_reason: str | None
    disputed_at: datetime | None
    created_at: datetime
    expires_at: datetime


class FraudIndicatorListResponse(BaseModel):
    items: list[FraudIndicatorResponse]
    total: int
    limit: int
    offset: int
