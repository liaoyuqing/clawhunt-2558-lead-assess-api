"""CRM stub endpoints: lead intake, enrichment acceptance, event production.

These endpoints stand in for S2-CRM during development. The SAI service only
depends on the event contract and the lead fields it reads, so replacing this
router with the real CRM does not touch the assessment code.
"""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app.crm.events import (
    build_enrichment_accepted_event,
    build_lead_created_event,
    sign_body,
)
from app.crm.publisher import CrmEventPublisher
from app.crm.repository import get_lead
from app.deps import Actor, get_actor, get_session
from app.errors import ApiError
from app.models import CrmLead
from app.presenters import delivery_out, lead_out
from app.schemas import (
    EnrichmentAcceptRequest,
    EnrichmentAcceptResponse,
    LeadCreateRequest,
    LeadCreateResponse,
    LeadOut,
)
from app.util import utcnow

router = APIRouter(prefix="/api/crm", tags=["crm-stub"])


def _publisher(request: Request) -> CrmEventPublisher:
    return request.app.state.event_publisher


@router.post("/leads", response_model=LeadCreateResponse, status_code=201)
async def create_lead(
    payload: LeadCreateRequest,
    request: Request,
    actor: Actor = Depends(get_actor),
    session: Session = Depends(get_session),
) -> LeadCreateResponse:
    lead = CrmLead(
        org_id=actor.org_id,
        site_id=payload.site_id or actor.site_id,
        name=payload.name,
        industry=payload.industry,
        region=payload.region,
        employee_count=payload.employee_count,
        annual_revenue_cents=payload.annual_revenue_cents,
        intent_level=payload.intent_level,
        source_channel=payload.source_channel,
        contact_title=payload.contact_title,
        owner_id=payload.owner_id,
        external_ref=payload.external_ref,
        created_by=actor.actor_id,
    )
    session.add(lead)
    session.flush()
    event = build_lead_created_event(lead)
    session.commit()
    delivery = await _publisher(request).publish(event)
    return LeadCreateResponse(
        lead=lead_out(lead),
        event_id=event["event_id"],
        delivery=delivery_out(delivery),
    )


@router.post(
    "/leads/{lead_id}/enrichment/accept",
    response_model=EnrichmentAcceptResponse,
)
async def accept_enrichment(
    lead_id: uuid.UUID,
    payload: EnrichmentAcceptRequest,
    request: Request,
    actor: Actor = Depends(get_actor),
    session: Session = Depends(get_session),
) -> EnrichmentAcceptResponse:
    lead = get_lead(session, actor.org_id, lead_id)
    if lead is None:
        raise ApiError(404, "lead_not_found", "线索不存在或不在当前组织数据范围内")

    enrichment = dict(lead.enrichment or {})
    enrichment.update(payload.enrichment)
    enrichment["risk_flags"] = payload.risk_flags
    enrichment["site_visits"] = payload.site_visits
    enrichment["accepted_by"] = str(actor.actor_id)
    enrichment["accepted_at"] = utcnow().isoformat()

    industry = enrichment.get("industry")
    if isinstance(industry, str) and industry.strip():
        lead.industry = industry.strip()
    employees = enrichment.get("employee_count")
    if isinstance(employees, int) and employees >= 0:
        lead.employee_count = employees
    revenue = enrichment.get("annual_revenue_cents")
    if isinstance(revenue, int) and revenue >= 0:
        lead.annual_revenue_cents = revenue

    lead.enrichment = enrichment
    lead.updated_at = utcnow()
    session.flush()
    event = build_enrichment_accepted_event(lead, actor.actor_id)
    session.commit()
    delivery = await _publisher(request).publish(event)
    return EnrichmentAcceptResponse(
        lead=lead_out(lead),
        event_id=event["event_id"],
        delivery=delivery_out(delivery),
    )


@router.get("/leads/{lead_id}", response_model=LeadOut)
def read_lead(
    lead_id: uuid.UUID,
    actor: Actor = Depends(get_actor),
    session: Session = Depends(get_session),
) -> LeadOut:
    lead = get_lead(session, actor.org_id, lead_id)
    if lead is None:
        raise ApiError(404, "lead_not_found", "线索不存在或不在当前组织数据范围内")
    return lead_out(lead)
