"""Pydantic schemas for F11 provider delegations and multi-client console."""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

DelegationPermission = Literal["read", "manage_assets", "run_scans", "triage"]


class DelegationInvitationCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    permissions: list[DelegationPermission] = Field(min_length=1, max_length=4)
    delegation_days: int = Field(default=90, ge=1, le=365)
    invitation_days: int = Field(default=7, ge=1, le=30)

    @field_validator("permissions")
    @classmethod
    def _dedupe_permissions(
        cls, value: list[DelegationPermission]
    ) -> list[DelegationPermission]:
        seen: list[DelegationPermission] = []
        for perm in value:
            if perm not in seen:
                seen.append(perm)
        if not seen:
            raise ValueError("At least one permission is required")
        return seen


class DelegationInvitationCreatedOut(BaseModel):
    id: UUID
    token: str
    permissions: list[str]
    expires_at: datetime
    delegation_expires_at: datetime


class DelegationInvitationAccept(BaseModel):
    model_config = ConfigDict(extra="forbid")

    token: str = Field(min_length=16, max_length=256)


class ProviderDelegationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    provider_tenant_id: UUID
    client_tenant_id: UUID
    provider_name: str | None = None
    client_name: str | None = None
    permissions: list[str]
    status: str
    expires_at: datetime
    revoked_at: datetime | None = None
    created_at: datetime


class ProviderDelegationListOut(BaseModel):
    items: list[ProviderDelegationOut]
    total: int
    limit: int
    offset: int


class ProviderClientSummaryOut(BaseModel):
    client_tenant_id: UUID
    client_name: str
    delegation_id: UUID
    permissions: list[str]
    expires_at: datetime
    asset_count: int
    open_kev_count: int
    email_posture_status: str | None = None
    last_evidence_at: datetime | None = None


class ProviderClientListOut(BaseModel):
    items: list[ProviderClientSummaryOut]
    total: int
    limit: int
    offset: int
