"""Pydantic schemas for evidence listing, export, and key lifecycle (F04)."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class EvidenceRecordResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    tenant_id: UUID
    seq: int
    kind: str
    subject: str
    observed_at: datetime
    valid_until: datetime | None = None
    schema_version: int
    payload: dict[str, Any]
    payload_hash: str
    prev_hash: str
    record_hash: str
    signature: str
    key_id: str
    supersedes_id: UUID | None = None
    created_at: datetime


class EvidenceListResponse(BaseModel):
    items: list[EvidenceRecordResponse]
    total: int
    limit: int
    offset: int


class SigningKeyPublicResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    key_id: str
    public_key: str
    status: str
    activated_at: datetime
    retired_at: datetime | None = None
    revoked_at: datetime | None = None
    revocation_reason: str | None = None


class EvidenceExportBundleResponse(BaseModel):
    spec_version: str
    exported_at: datetime
    tenant_id: str
    records: list[EvidenceRecordResponse]
    keys: list[SigningKeyPublicResponse]


class SigningKeyRevokeRequest(BaseModel):
    reason: str = Field(min_length=3, max_length=255)
