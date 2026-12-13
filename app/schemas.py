"""Pydantic request and response models."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

Level = Literal["A", "B", "C", "D"]


class ApiModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class EvidenceOut(BaseModel):
    kind: str
    ref: str
    value: str | None = None
    note: str | None = None


class DimensionOut(BaseModel):
    key: str
    label: str
    level: str
    weight: int
    points: int
    evidence: list[EvidenceOut]


class ReviewOut(BaseModel):
    level: str
    status: str
    reviewer_id: uuid.UUID
    reviewer_role: str
    queued_at: str | None = None
    confirmed_at: str | None = None
    confirmed_by: uuid.UUID | None = None
    reason: str | None = None


class VersionSummaryOut(BaseModel):
    version_id: uuid.UUID
    version_no: int
    source: str
    score: int
    grade: str
    scorecard_version: str
    created_at: str
    edit_reason: str | None = None


class AssessmentOut(BaseModel):
    task_id: uuid.UUID
    version_id: uuid.UUID
    version_no: int
    source: str
    trigger_type: str
    trigger_ref: str | None = None
    scorecard_version: str
    score: int
    grade: str
    grade_label: str
    dimensions: list[DimensionOut]
    computed_at: str
    gateway: dict[str, Any]
    review: ReviewOut | None = None
    versions: list[VersionSummaryOut] = Field(default_factory=list)


class QuotaOut(BaseModel):
    limit: int
    used: int
    remaining: int
    auto_allowed: bool
    manual_allowed: bool
    stat_date: str
    hint: str


class AssessmentView(BaseModel):
    lead_id: uuid.UUID
    has_assessment: bool
    assessment: AssessmentOut | None = None
    quota: QuotaOut


class AssessResponse(BaseModel):
    lead_id: uuid.UUID
    task_id: uuid.UUID
    task_status: str
    trigger_type: str
    assessment: AssessmentOut
    review: ReviewOut
    quota: QuotaOut


class WritebackFieldOut(BaseModel):
    field: str
    old_value: str | None = None
    new_value: str
    status: str


class WritebackOut(BaseModel):
    batch_id: uuid.UUID
    status: str
    fields: list[WritebackFieldOut]


class ConfirmResponse(BaseModel):
    lead_id: uuid.UUID
    task_id: uuid.UUID
    human_edit_version_created: bool
    assessment: AssessmentOut
    review: ReviewOut
    writeback: WritebackOut
    quota: QuotaOut


class EventAckResponse(BaseModel):
    accepted: bool
    event_id: str
    result: str
    detail: str | None = None
    task_id: uuid.UUID | None = None
    quota: QuotaOut | None = None


class DimensionEdit(BaseModel):
    key: str = Field(min_length=1, max_length=64)
    level: Level


class ConfirmRequest(BaseModel):
    reason: str = Field(
        min_length=1,
        max_length=100,
        description="修改原因，必填，最多 100 字",
    )
    dimensions: list[DimensionEdit] = Field(default_factory=list)

    @field_validator("reason")
    @classmethod
    def _normalize_reason(cls, value: str) -> str:
        text = value.strip()
        if not text:
            raise ValueError("修改原因不能为空")
        return text


class LeadCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    industry: str = Field(default="", max_length=60)
    region: str = Field(default="", max_length=60)
    employee_count: int = Field(default=0, ge=0, le=2_000_000)
    annual_revenue_cents: int = Field(default=0, ge=0)
    intent_level: Literal["high", "medium", "low", "unknown"] = "unknown"
    source_channel: str = Field(default="unknown", max_length=32)
    contact_title: str = Field(default="", max_length=40)
    owner_id: uuid.UUID | None = None
    site_id: uuid.UUID | None = None
    external_ref: str | None = Field(default=None, max_length=64)


class LeadOut(BaseModel):
    lead_id: uuid.UUID
    org_id: uuid.UUID
    name: str
    industry: str
    region: str
    employee_count: int
    annual_revenue_cents: int
    intent_level: str
    source_channel: str
    contact_title: str
    owner_id: uuid.UUID | None = None
    enrichment: dict[str, Any] | None = None
    ai_grade: str | None = None
    ai_score: int | None = None
    ai_assessed_at: str | None = None
    created_at: str


class EventDeliveryOut(BaseModel):
    status_code: int
    result: str
    detail: str | None = None


class LeadCreateResponse(BaseModel):
    lead: LeadOut
    event_id: str
    delivery: EventDeliveryOut


class EnrichmentAcceptRequest(BaseModel):
    enrichment: dict[str, Any] = Field(default_factory=dict)
    risk_flags: list[str] = Field(default_factory=list, max_length=20)
    site_visits: int = Field(default=0, ge=0, le=1000)


class EnrichmentAcceptResponse(BaseModel):
    lead: LeadOut
    event_id: str
    delivery: EventDeliveryOut


class EventEnvelope(BaseModel):
    event_id: str = Field(min_length=8, max_length=64)
    event_type: str = Field(min_length=3, max_length=64)
    event_version: int = 1
    occurred_at: datetime
    org_id: uuid.UUID
    site_id: uuid.UUID | None = None
    producer: str = "crm"
    payload: dict[str, Any]


class ScorecardLevelOut(BaseModel):
    level: str
    points: int
    label: str


class ScorecardDimensionOut(BaseModel):
    key: str
    label: str
    weight: int
    description: str
    level_rule: str


class ScorecardBandOut(BaseModel):
    grade: str
    min_score: int
    label: str


class ScorecardResponse(BaseModel):
    version: str
    dimensions: list[ScorecardDimensionOut]
    bands: list[ScorecardBandOut]
    level_points: list[ScorecardLevelOut]
    reviewer_policy: str
