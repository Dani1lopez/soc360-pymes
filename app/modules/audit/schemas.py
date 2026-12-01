from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class AuditEventResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    tenant_id: UUID | None
    actor_user_id: UUID | None
    actor_type: Literal["user", "system", "share_grantee"]
    action: str
    target_type: str
    target_id: str | None
    metadata: dict[str, Any] = Field(validation_alias="event_metadata")
    ip_hash: str | None
    created_at: datetime


class AuditEventPageResponse(BaseModel):
    items: list[AuditEventResponse]
    next_cursor: str | None = None
    has_more: bool = False
