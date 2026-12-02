"""Pydantic schemas for F08 declared incidents API."""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

IncidentCategory = Literal[
    "data_breach",
    "ransomware",
    "unauthorized_access",
    "service_disruption",
    "supply_chain",
    "other",
]


def _reject_html_brackets(value: str) -> str:
    stripped = value.strip()
    if "<" in stripped or ">" in stripped:
        raise ValueError("Plain text only: '<' and '>' are not allowed")
    return stripped


class IncidentCreateRequest(BaseModel):
    """Payload to declare an incident."""

    category: IncidentCategory
    affects_personal_data: bool = False
    chile_applies: bool = False
    summary_for_customers: str = Field(min_length=10, max_length=500)

    @field_validator("summary_for_customers")
    @classmethod
    def _validate_summary(cls, v: str) -> str:
        return _reject_html_brackets(v)


class IncidentCloseRequest(BaseModel):
    """Payload to close an incident with reason (never deleted)."""

    reason: str = Field(min_length=5, max_length=500)

    @field_validator("reason")
    @classmethod
    def _validate_reason(cls, v: str) -> str:
        return _reject_html_brackets(v)


class IncidentDeadlineResponse(BaseModel):
    """Orientative regulatory deadline item."""

    model_config = ConfigDict(from_attributes=True)

    key: str
    framework: str
    title: str
    due_at: datetime
    remaining_seconds: int
    is_overdue: bool
    informational_note: str
    source_url: str


class IncidentResponse(BaseModel):
    """Declared incident with orientative deadlines."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    category: str
    affects_personal_data: bool
    chile_applies: bool
    summary_for_customers: str
    status: str
    declared_at: datetime
    closed_at: datetime | None
    closed_reason: str | None
    deadlines: list[IncidentDeadlineResponse]


class IncidentListResponse(BaseModel):
    """Paginated list of tenant incidents."""

    items: list[IncidentResponse]
    total: int
    limit: int
    offset: int
