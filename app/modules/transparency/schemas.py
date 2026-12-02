"""Pydantic schemas for public transparency log endpoints (F05)."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict


class SignedTreeHeadResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    tree_size: int
    root_hash: str
    signed_at: datetime
    signature: str
    key_id: str
    public_key: str | None = None


class InclusionProofResponse(BaseModel):
    record_hash: str
    tree_size: int
    leaf_index: int
    hashes: list[str]
    root_hash: str


class ConsistencyProofResponse(BaseModel):
    first: int
    second: int
    first_root: str
    second_root: str
    hashes: list[str]
