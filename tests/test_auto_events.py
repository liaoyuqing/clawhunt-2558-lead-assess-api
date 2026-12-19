"""CRM event stub -> signed subscription -> automatic assessment."""
from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.crm.events import ENRICHMENT_ACCEPTED, LEAD_CREATED, sign_body
from app.models import AssessmentTask, AssessmentVersion, EventInbox
from app.util import ensure_utc, utcnow
from tests.helpers import (
    ORG_A,
    SALES_A,
    assess,
    create_lead,
    get_assessment,
    headers,
    post_signed_event,
)


def _event(event_type: str, lead_id: str, payload: dict | None = None, event_id=None) -> dict:
    return {
        "event_id": event_id or str(uuid.uuid4()),
        "event_type": event_type,
        "event_version": 1,
        "occurred_at": datetime.now(tz=timezone.utc).isoformat(),
        "org_id": str(ORG_A),
        "site_id": None,
        "producer": "crm",
        "payload": payload if payload is not None else {"lead_id": lead_id},
    }


def test_lead_created_triggers_ai_assessment(client, app):
    """lead.created -> a lead_assess task within 60 s; ModelGatewayStub is the FakeLLM."""
    created = create_lead(client)
    lead = created["lead"]
    assert created["delivery"]["status_code"] == 202
    assert created["delivery"]["result"] == "assessed"
    assert lead["ai_grade"] is None
    assert lead["ai_score"] is None

    view = get_assessment(client, lead["lead_id"])
    assert view["has_assessment"] is True
    assessment = view["assessment"]
    assert assessment["trigger_type"] == "lead_created"
    assert assessment["trigger_ref"] == created["event_id"]
    assert assessment["review"]["reviewer_id"] == str(SALES_A)
    assert view["quota"]["used"] == 1

    # The model task carries the S5-GW review-queue task type and was created
    # inside the one-minute window measured from the event timestamp.
    with app.state.session_factory() as session:
        inbox = session.scalar(
            select(EventInbox).where(EventInbox.event_id == created["event_id"])
        )
        task = session.scalar(
            select(AssessmentTask).where(
                AssessmentTask.lead_id == uuid.UUID(lead["lead_id"])
            )
        )
    assert inbox is not None and inbox.status == "processed"
    assert task is not None
    assert str(task.id) == assessment["task_id"]
    assert task.task_type == "lead_assess"
    assert task.trigger_type == "lead_created"
    assert task.trigger_ref == created["event_id"]
    assert task.status == "succeeded"
    event_at = ensure_utc(inbox.occurred_at)
    task_created_at = ensure_utc(task.created_at)
    task_finished_at = ensure_utc(task.finished_at)
    assert event_at is not None
    assert task_created_at is not None and task_finished_at is not None
    assert event_at <= task_created_at <= task_finished_at
    assert task_created_at - event_at <= timedelta(minutes=1)
    assert task_finished_at - event_at <= timedelta(minutes=1)
    # The task creation time also agrees with the wall clock at assertion time.
    assert abs(utcnow() - task_created_at) <= timedelta(minutes=1)


def test_event_without_signature_rejected(client):
    created = create_lead(client)
    envelope = _event(LEAD_CREATED, created["lead"]["lead_id"])
    response = post_signed_event(
        client, "test-signing-secret", envelope, signature=""
    )
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "invalid_signature"


def test_event_with_wrong_signature_rejected(client):
    created = create_lead(client)
    envelope = _event(LEAD_CREATED, created["lead"]["lead_id"])
    response = post_signed_event(
        client, "test-signing-secret", envelope, signature="sha256=deadbeef"
    )
    assert response.status_code == 401


def test_duplicate_event_is_idempotent(client, app):
    created = create_lead(client)
    with app.state.session_factory() as session:
        inbox = session.scalar(
            select(EventInbox).where(EventInbox.event_id == created["event_id"])
        )
        assert inbox is not None
        envelope = {
            "event_id": inbox.event_id,
            "event_type": inbox.event_type,
            "event_version": inbox.event_version,
            "occurred_at": inbox.occurred_at.isoformat(),
            "org_id": str(inbox.org_id),
            "site_id": None,
            "producer": inbox.producer,
            "payload": inbox.payload,
        }
        versions_before = len(
            session.scalars(
                select(AssessmentVersion).where(
                    AssessmentVersion.lead_id == uuid.UUID(created["lead"]["lead_id"])
                )
            ).all()
        )
    signature = sign_body(
        app.state.settings.event_signing_secret,
        json.dumps(envelope, ensure_ascii=False).encode("utf-8"),
    )
    response = post_signed_event(
        client, app.state.settings.event_signing_secret, envelope, signature=signature
    )
    assert response.status_code == 202
    body = response.json()
    assert body["result"] == "duplicate"
    with app.state.session_factory() as session:
        versions_after = len(
            session.scalars(
                select(AssessmentVersion).where(
                    AssessmentVersion.lead_id == uuid.UUID(created["lead"]["lead_id"])
                )
            ).all()
        )
    assert versions_after == versions_before


def test_unsupported_event_type_is_ignored(client):
    created = create_lead(client)
    envelope = _event("lead.updated", created["lead"]["lead_id"])
    response = post_signed_event(
        client, "test-signing-secret", envelope
    )
    assert response.status_code == 202
    assert response.json()["result"] == "ignored_event_type"


def test_event_for_missing_lead_is_ignored(client):
    envelope = _event(LEAD_CREATED, str(uuid.uuid4()))
    response = post_signed_event(client, "test-signing-secret", envelope)
    assert response.status_code == 202
    assert response.json()["result"] == "lead_not_found"


def test_payload_without_lead_id_fails_loudly(client, app):
    envelope = _event(LEAD_CREATED, "", payload={"company": {"name": "示例"}})
    response = post_signed_event(client, "test-signing-secret", envelope)
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "invalid_event_payload"
    with app.state.session_factory() as session:
        inbox = session.scalar(
            select(EventInbox).where(EventInbox.event_id == envelope["event_id"])
        )
        assert inbox.status == "failed"


def test_malformed_json_rejected(client):
    body = b"{"
    response = client.post(
        "/api/sai/events/crm",
        content=body,
        headers={
            "Content-Type": "application/json",
            "X-CRM-Signature": sign_body("test-signing-secret", body),
        },
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_event"


def test_unassigned_lead_goes_to_bd_supervisor(client):
    created = create_lead(client, owner_id=None)
    view = get_assessment(client, created["lead"]["lead_id"])
    review = view["assessment"]["review"]
    assert review["reviewer_role"] == "bd_supervisor"
    assert review["reviewer_id"] != str(SALES_A)


def test_daily_limit_blocks_only_automatic_runs(client, app_factory):
    application = app_factory(daily_limit=1)
    with TestClient(application) as limited:
        first = create_lead(limited)
        assert first["delivery"]["result"] == "assessed"
        second = create_lead(limited, name="云衡新能源科技有限公司")
        assert second["delivery"]["status_code"] == 202
        assert second["delivery"]["result"] == "daily_limit_reached"
        assert "手动触发" in second["delivery"]["detail"]
        view = get_assessment(limited, second["lead"]["lead_id"])
        assert view["has_assessment"] is False
        assert view["quota"]["used"] == 1
        assert view["quota"]["auto_allowed"] is False
        assert view["quota"]["manual_allowed"] is True
        manual = assess(limited, second["lead"]["lead_id"])
        assert manual["task_status"] == "succeeded"
        assert manual["quota"]["used"] == 1


def test_enrichment_acceptance_reruns_assessment(client):
    created = create_lead(
        client,
        industry="通用设备",
        intent_level="unknown",
        employee_count=20,
        annual_revenue_cents=1_000_000,
    )
    lead_id = created["lead"]["lead_id"]
    before = get_assessment(client, lead_id)["assessment"]

    response = client.post(
        f"/api/crm/leads/{lead_id}/enrichment/accept",
        json={
            "enrichment": {
                "industry": "生物医药",
                "employee_count": 800,
                "annual_revenue_cents": 8_000_000_000,
            },
            "risk_flags": [],
            "site_visits": 5,
        },
        headers=headers(),
    )
    assert response.status_code == 200, response.text
    assert response.json()["delivery"]["result"] == "assessed"

    after = get_assessment(client, lead_id)["assessment"]
    assert after["trigger_type"] == "enrichment_accepted"
    assert after["trigger_ref"] == response.json()["event_id"]
    assert after["version_no"] > before["version_no"]
    levels = {item["key"]: item["level"] for item in after["dimensions"]}
    assert before["score"] < after["score"]
    assert levels["industry_fit"] == "A"
    assert levels["scale_fit"] == "A"
    assert levels["risk_control"] == "A"
    lead = client.get(f"/api/crm/leads/{lead_id}", headers=headers()).json()
    assert lead["industry"] == "生物医药"
    assert lead["employee_count"] == 800
    assert lead["enrichment"]["site_visits"] == 5


def test_enrichment_risk_flags_lower_risk_dimension(client):
    lead_id = create_lead(client)["lead"]["lead_id"]
    response = client.post(
        f"/api/crm/leads/{lead_id}/enrichment/accept",
        json={
            "enrichment": {"industry": "智能制造"},
            "risk_flags": ["经营异常"],
            "site_visits": 0,
        },
        headers=headers(),
    )
    assert response.status_code == 200
    assessment = get_assessment(client, lead_id)["assessment"]
    levels = {item["key"]: item["level"] for item in assessment["dimensions"]}
    assert levels["risk_control"] == "D"
    evidence = next(
        item for item in assessment["dimensions"] if item["key"] == "risk_control"
    )["evidence"]
    assert any("经营异常" in (item.get("note") or item.get("value") or "") for item in evidence)
