"""Pydantic schemas for F12 controls catalog and declarations."""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator


class ControlOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    title_es: str
    description_es: str
    mappings: dict[str, list[str]]
    evidence_kinds: list[str]
    declarable: bool
    keywords: list[str]


class ControlListOut(BaseModel):
    items: list[ControlOut]
    total: int
    limit: int
    offset: int


class ControlDeclareRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    statement: str = Field(min_length=10, max_length=1000)
    valid_days: int = Field(default=365, ge=30, le=365)

    @field_validator("statement")
    @classmethod
    def _strip_statement(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 10:
            raise ValueError("La declaración debe tener al menos 10 caracteres")
        return cleaned


class ControlDeclarationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    tenant_id: UUID
    control_id: str
    statement: str
    status: str
    evidence_id: UUID | None = None
    badge_label: Literal["Declarado"] = "Declarado"
    declared_at: datetime
    valid_until: datetime


class ControlDeclarationListOut(BaseModel):
    items: list[ControlDeclarationOut]
    total: int
    limit: int
    offset: int
