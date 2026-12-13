"""Mapping helpers from ORM rows to API response models."""
from __future__ import annotations

from app.models import AssessmentTask, AssessmentVersion, CrmLead, ReviewQueueItem
from app.schemas import (
    AssessmentOut,
    DimensionOut,
    EventDeliveryOut,
    LeadOut,
    QuotaOut,
    ReviewOut,
    VersionSummaryOut,
    WritebackFieldOut,
    WritebackOut,
)
from app.scorecard import band_for
from app.services.quota import QuotaSnapshot
from app.services.writeback import WritebackResult
from app.util import iso_utc


def review_out(item: ReviewQueueItem | None) -> ReviewOut | None:
    if item is None:
        return None
    return ReviewOut(
        level=item.level,
        status=item.status,
        reviewer_id=item.reviewer_id,
        reviewer_role=item.reviewer_role,
        queued_at=iso_utc(item.queued_at),
        confirmed_at=iso_utc(item.confirmed_at),
        confirmed_by=item.confirmed_by,
        reason=item.confirm_reason,
    )


def quota_out(snapshot: QuotaSnapshot) -> QuotaOut:
    return QuotaOut(
        limit=snapshot.limit,
        used=snapshot.used,
        remaining=snapshot.remaining,
        auto_allowed=snapshot.auto_allowed,
        manual_allowed=snapshot.manual_allowed,
        stat_date=snapshot.stat_date.isoformat(),
        hint=snapshot.hint,
    )


def version_summary(version: AssessmentVersion) -> VersionSummaryOut:
    return VersionSummaryOut(
        version_id=version.id,
        version_no=version.version_no,
        source=version.source,
        score=version.score,
        grade=version.grade,
        scorecard_version=version.scorecard_version,
        created_at=iso_utc(version.computed_at) or "",
        edit_reason=version.edit_reason,
    )


def assessment_out(
    version: AssessmentVersion,
    task: AssessmentTask,
    review: ReviewQueueItem | None,
    versions: list[AssessmentVersion] | None = None,
) -> AssessmentOut:
    return AssessmentOut(
        task_id=task.id,
        version_id=version.id,
        version_no=version.version_no,
        source=version.source,
        trigger_type=task.trigger_type,
        trigger_ref=task.trigger_ref,
        scorecard_version=version.scorecard_version,
        score=version.score,
        grade=version.grade,
        grade_label=band_for(version.score).label,
        dimensions=[DimensionOut(**item) for item in version.dimensions],
        computed_at=iso_utc(version.computed_at) or "",
        gateway=dict(version.gateway or {}),
        review=review_out(review),
        versions=[version_summary(item) for item in (versions or [])],
    )


def writeback_out(result: WritebackResult) -> WritebackOut:
    return WritebackOut(
        batch_id=result.batch_id,
        status=result.status,
        fields=[
            WritebackFieldOut(
                field=item.field,
                old_value=item.old_value,
                new_value=item.new_value,
                status=item.status,
            )
            for item in result.fields
        ],
    )


def lead_out(lead: CrmLead) -> LeadOut:
    return LeadOut(
        lead_id=lead.id,
        org_id=lead.org_id,
        name=lead.name,
        industry=lead.industry,
        region=lead.region,
        employee_count=lead.employee_count,
        annual_revenue_cents=lead.annual_revenue_cents,
        intent_level=lead.intent_level,
        source_channel=lead.source_channel,
        contact_title=lead.contact_title,
        owner_id=lead.owner_id,
        enrichment=lead.enrichment,
        ai_grade=lead.ai_grade,
        ai_score=lead.ai_score,
        ai_assessed_at=iso_utc(lead.ai_assessed_at),
        created_at=iso_utc(lead.created_at) or "",
    )


def delivery_out(delivery) -> EventDeliveryOut:
    return EventDeliveryOut(
        status_code=delivery.status_code,
        result=delivery.result,
        detail=delivery.detail,
    )
