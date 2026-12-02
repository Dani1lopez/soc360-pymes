"""Pydantic schemas for F06 consented sharing."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

InvitationDirection = Literal["as_supplier", "as_customer"]
ShareScope = Literal[
    "email_posture",
    "vulnerability_summary",
    "kev_exposure",
    "scan_activity",
    "ownership",
    "impersonation_alerts",
    "remediation_metrics",
]


class InvitationCreateRequest(BaseModel):
    direction: InvitationDirection


class InvitationCreateResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    direction: str
    token: str
    expires_at: datetime
    created_at: datetime


class InvitationAcceptRequest(BaseModel):
    token: str = Field(min_length=16, max_length=128)


class RelationshipResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    supplier_tenant_id: UUID
    customer_tenant_id: UUID
    status: str
    created_at: datetime
    activated_at: datetime | None = None
    revoked_at: datetime | None = None
    revoked_by_tenant_id: UUID | None = None


class RelationshipListResponse(BaseModel):
    items: list[RelationshipResponse]
    total: int
    limit: int
    offset: int


class ShareGrantCreateRequest(BaseModel):
    scopes: list[ShareScope] = Field(min_length=1, max_length=7)
    expires_at: datetime | None = None


class ShareGrantResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    relationship_id: UUID
    scopes: list[str]
    expires_at: datetime | None = None
    revoked_at: datetime | None = None
    created_by_user_id: UUID | None = None
    created_at: datetime


class SharedProfileItemResponse(BaseModel):
    id: UUID
    scope: str
    summary: dict[str, Any]
    evidence_id: UUID | None = None
    record_hash: str | None = None
    observed_at: datetime
    valid_until: datetime | None = None
    updated_at: datetime
    is_expired: bool = False
    status_label: str = "vigente"


class SupplierProfileResponse(BaseModel):
    relationship_id: UUID
    supplier_tenant_id: UUID
    items: list[SharedProfileItemResponse]
