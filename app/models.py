"""SQLAlchemy 2.0 models for the SAI lead assessment service."""
from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import (
    JSON,
    BigInteger,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    String,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base
from app.util import utcnow

# S5-GW review-queue task type naming: one model task for one lead assessment.
TASK_TYPE_LEAD_ASSESS = "lead_assess"


class AuditMixin:
    """Columns required on every business table by the platform convention."""

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    org_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), nullable=False, index=True
    )
    site_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), nullable=True
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )
    deleted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class CrmLead(Base, AuditMixin):
    """CRM lead row. In production this table is owned by S2-CRM; here the
    CRM stub (app.crm) is the system of record and is swapped for the CRM
    HTTP client without changing the SAI service."""

    __tablename__ = "crm_leads"

    name: Mapped[str] = mapped_column(String(120), nullable=False)
    industry: Mapped[str] = mapped_column(String(60), nullable=False, default="")
    region: Mapped[str] = mapped_column(String(60), nullable=False, default="")
    employee_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    annual_revenue_cents: Mapped[int] = mapped_column(
        BigInteger, nullable=False, default=0
    )
    intent_level: Mapped[str] = mapped_column(
        String(16), nullable=False, default="unknown"
    )
    source_channel: Mapped[str] = mapped_column(
        String(32), nullable=False, default="unknown"
    )
    contact_title: Mapped[str] = mapped_column(String(40), nullable=False, default="")
    owner_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), nullable=True
    )
    enrichment: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    ai_grade: Mapped[str | None] = mapped_column(String(8), nullable=True)
    ai_score: Mapped[int | None] = mapped_column(Integer, nullable=True)
    ai_assessed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    external_ref: Mapped[str | None] = mapped_column(String(64), nullable=True)


class AssessmentTask(Base, AuditMixin):
    """One assessment run for one lead, however it was triggered."""

    __tablename__ = "sai_assessment_tasks"

    lead_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("crm_leads.id"), nullable=False, index=True
    )
    task_type: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default=TASK_TYPE_LEAD_ASSESS,
        server_default=TASK_TYPE_LEAD_ASSESS,
    )
    trigger_type: Mapped[str] = mapped_column(String(32), nullable=False)
    trigger_ref: Mapped[str | None] = mapped_column(String(64), nullable=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="queued")
    error_code: Mapped[str | None] = mapped_column(String(40), nullable=True)
    error_message: Mapped[str | None] = mapped_column(String(500), nullable=True)
    scorecard_version: Mapped[str] = mapped_column(String(32), nullable=False)
    requested_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), nullable=True
    )
    started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    finished_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class AssessmentVersion(Base, AuditMixin):
    """An immutable output version; confirm-with-edit appends a human_edit version."""

    __tablename__ = "sai_assessment_versions"
    __table_args__ = (UniqueConstraint("lead_id", "version_no", name="uq_sai_version_lead_no"),)

    task_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("sai_assessment_tasks.id"), nullable=False, index=True
    )
    lead_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("crm_leads.id"), nullable=False, index=True
    )
    version_no: Mapped[int] = mapped_column(Integer, nullable=False)
    source: Mapped[str] = mapped_column(String(16), nullable=False, default="ai")
    score: Mapped[int] = mapped_column(Integer, nullable=False)
    grade: Mapped[str] = mapped_column(String(4), nullable=False)
    scorecard_version: Mapped[str] = mapped_column(String(32), nullable=False)
    dimensions: Mapped[list] = mapped_column(JSON, nullable=False)
    gateway: Mapped[dict] = mapped_column(JSON, nullable=False)
    base_version_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), nullable=True
    )
    edit_reason: Mapped[str | None] = mapped_column(String(100), nullable=True)
    computed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )


class ReviewQueueItem(Base, AuditMixin):
    """L1 review queue entry: reviewer is the lead owner, else the BD supervisor."""

    __tablename__ = "sai_review_queue"

    task_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("sai_assessment_tasks.id"), nullable=False, index=True
    )
    lead_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("crm_leads.id"), nullable=False, index=True
    )
    version_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("sai_assessment_versions.id"), nullable=False
    )
    level: Mapped[str] = mapped_column(String(8), nullable=False, default="L1")
    reviewer_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    reviewer_role: Mapped[str] = mapped_column(String(24), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="pending")
    queued_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    confirmed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    confirmed_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), nullable=True
    )
    confirm_reason: Mapped[str | None] = mapped_column(String(100), nullable=True)


class WritebackLog(Base, AuditMixin):
    """One row per CRM field write, grouped by batch_id."""

    __tablename__ = "sai_writeback_log"

    batch_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False, index=True)
    lead_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("crm_leads.id"), nullable=False, index=True
    )
    task_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("sai_assessment_tasks.id"), nullable=False
    )
    version_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("sai_assessment_versions.id"), nullable=False
    )
    target: Mapped[str] = mapped_column(String(40), nullable=False, default="crm.lead")
    field: Mapped[str] = mapped_column(String(32), nullable=False)
    old_value: Mapped[str | None] = mapped_column(String(64), nullable=True)
    new_value: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="succeeded")
    detail: Mapped[dict | None] = mapped_column(JSON, nullable=True)


class AutoTriggerCounter(Base, AuditMixin):
    """Per-org, per-day counter for automatic triggers."""

    __tablename__ = "sai_auto_trigger_counters"
    __table_args__ = (
        UniqueConstraint("org_id", "stat_date", name="uq_sai_counter_org_day"),
    )

    stat_date: Mapped[date] = mapped_column(Date, nullable=False)
    used: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class EventInbox(Base, AuditMixin):
    """Idempotent inbox for CRM webhook deliveries."""

    __tablename__ = "sai_event_inbox"

    event_id: Mapped[str] = mapped_column(String(64), nullable=False, unique=True, index=True)
    event_type: Mapped[str] = mapped_column(String(64), nullable=False)
    event_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    producer: Mapped[str] = mapped_column(String(32), nullable=False, default="crm")
    occurred_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    payload: Mapped[dict] = mapped_column(JSON, nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="received")
    detail: Mapped[str | None] = mapped_column(String(500), nullable=True)
    processed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
