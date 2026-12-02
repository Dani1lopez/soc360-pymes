"""Pydantic schemas for F12 questionnaires."""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class QuestionnaireOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    tenant_id: UUID
    name: str
    source_format: str
    question_column: str
    status: str
    total_questions: int
    processed_questions: int
    llm_calls_used: int
    retention_expires_at: datetime
    created_at: datetime


class QuestionnaireListOut(BaseModel):
    items: list[QuestionnaireOut]
    total: int
    limit: int
    offset: int


class QuestionnaireItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    questionnaire_id: UUID
    row_index: int
    question_text: str
    control_ids: list[str]
    answer_draft: str
    evidence_ids: list[UUID]
    confidence: str
    approval_status: str
    approved_answer: str | None = None
    approved_at: datetime | None = None
    warnings: list[str]


class QuestionnaireDetailOut(BaseModel):
    questionnaire: QuestionnaireOut
    items: list[QuestionnaireItemOut]


class QuestionnaireItemApproveRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: Literal["approve", "edit"]
    approved_answer: str | None = Field(default=None, max_length=4000)


class CopilotQuotaOut(BaseModel):
    daily_limit: int
    used_today: int
    remaining_today: int
    llm_enabled: bool
