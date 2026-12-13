"""SAI assessment endpoints."""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Request
from fastapi.encoders import jsonable_encoder
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.config import Settings
from app.crm.events import verify_signature
from app.deps import Actor, get_actor, get_org_id, get_session, get_settings
from app.errors import ApiError
from app.presenters import (
    assessment_out,
    quota_out,
    review_out,
    writeback_out,
)
from app.schemas import (
    AssessResponse,
    AssessmentView,
    ConfirmRequest,
    ConfirmResponse,
    EventAckResponse,
    EventEnvelope,
    QuotaOut,
    ScorecardResponse,
)
from app.scorecard import scorecard_payload
from app.services import quota as quota_service
from app.services.assessment import AssessmentService, TRIGGER_MANUAL
from app.services.events import CrmEventService

router = APIRouter(prefix="/api/sai", tags=["sai"])


@router.get("/scorecard", response_model=ScorecardResponse)
def get_scorecard() -> ScorecardResponse:
    return ScorecardResponse(**scorecard_payload())


@router.get("/assess-quota", response_model=QuotaOut)
def get_assess_quota(
    org_id: uuid.UUID = Depends(get_org_id),
    session: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> QuotaOut:
    return quota_out(quota_service.snapshot(session, org_id, settings))


@router.post("/leads/{lead_id}/assess", response_model=AssessResponse)
def assess_lead(
    lead_id: uuid.UUID,
    actor: Actor = Depends(get_actor),
    session: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> AssessResponse:
    service = AssessmentService(session, settings)
    lead = service.ensure_lead(actor.org_id, lead_id)
    task = service.create_task(
        lead, TRIGGER_MANUAL, None, actor.actor_id
    )
    run = service.run(task, lead)
    quota = quota_service.snapshot(session, actor.org_id, settings)
    response = AssessResponse(
        lead_id=lead.id,
        task_id=task.id,
        task_status=task.status,
        trigger_type=task.trigger_type,
        assessment=assessment_out(run.version, task, run.review),
        review=review_out(run.review),
        quota=quota_out(quota),
    )
    session.commit()
    return response


@router.get("/leads/{lead_id}/assessment", response_model=AssessmentView)
def get_lead_assessment(
    lead_id: uuid.UUID,
    org_id: uuid.UUID = Depends(get_org_id),
    session: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> AssessmentView:
    service = AssessmentService(session, settings)
    lead = service.ensure_lead(org_id, lead_id)
    quota = quota_service.snapshot(session, org_id, settings)
    version = service.latest_version_for_lead(lead.id)
    if version is None:
        return AssessmentView(
            lead_id=lead.id,
            has_assessment=False,
            assessment=None,
            quota=quota_out(quota),
        )
    task = service.get_task(version.task_id)
    review = service.review_for_task(task.id)
    versions = service.versions_for_lead(lead.id)
    return AssessmentView(
        lead_id=lead.id,
        has_assessment=True,
        assessment=assessment_out(version, task, review, versions=versions),
        quota=quota_out(quota),
    )


@router.post(
    "/leads/{lead_id}/assessment/{task_id}/confirm",
    response_model=ConfirmResponse,
)
def confirm_assessment(
    lead_id: uuid.UUID,
    task_id: uuid.UUID,
    payload: ConfirmRequest,
    actor: Actor = Depends(get_actor),
    session: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> ConfirmResponse:
    service = AssessmentService(session, settings)
    outcome = service.confirm(
        lead_id, task_id, actor, payload.reason, payload.dimensions
    )
    versions = service.versions_for_lead(lead_id)
    quota = quota_service.snapshot(session, actor.org_id, settings)
    response = ConfirmResponse(
        lead_id=lead_id,
        task_id=outcome.task.id,
        human_edit_version_created=outcome.human_edit_created,
        assessment=assessment_out(
            outcome.version, outcome.task, outcome.review, versions=versions
        ),
        review=review_out(outcome.review),
        writeback=writeback_out(outcome.writeback),
        quota=quota_out(quota),
    )
    session.commit()
    return response


@router.post("/events/crm", response_model=EventAckResponse, status_code=202)
async def receive_crm_event(
    request: Request,
    session: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> EventAckResponse:
    raw = await request.body()
    signature = request.headers.get("X-CRM-Signature")
    if not verify_signature(settings.event_signing_secret, raw, signature):
        raise ApiError(401, "invalid_signature", "CRM 事件签名校验失败")
    try:
        envelope = EventEnvelope.model_validate_json(raw)
    except ValidationError as exc:
        raise ApiError(
            422,
            "invalid_event",
            "CRM 事件载荷未通过校验",
            detail=jsonable_encoder(exc.errors())[:5],
        ) from exc

    service = CrmEventService(session, settings)
    try:
        outcome = service.handle(envelope)
    except ApiError:
        session.commit()
        raise
    quota = quota_service.snapshot(session, envelope.org_id, settings)
    session.commit()
    return EventAckResponse(
        accepted=True,
        event_id=outcome.event_id,
        result=outcome.result,
        detail=outcome.detail,
        task_id=outcome.task_id,
        quota=quota_out(quota),
    )
