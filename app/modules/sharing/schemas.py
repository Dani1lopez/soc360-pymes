"""Pydantic schemas for F06 consented sharing."""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

InvitationDirection = Literal["as_supplier", "as_customer"]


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
