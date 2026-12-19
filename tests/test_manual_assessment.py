"""Manual trigger, assessment read model and identity guards."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import select, update

from app.models import AssessmentTask, CrmLead
from tests.helpers import (
    ORG_A,
    ORG_B,
    SALES_A,
    SITE_A,
    assess,
    create_lead,
    get_assessment,
    headers,
)


def test_manual_assessment_creates_version_and_review(client):
    created = create_lead(client)
    lead_id = created["lead"]["lead_id"]
    quota_before = client.get(
        "/api/sai/assess-quota", headers=headers()
    ).json()

    response = client.post(
        f"/api/sai/leads/{lead_id}/assess", headers=headers()
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["task_status"] == "succeeded"
    assert body["trigger_type"] == "manual"
    assessment = body["assessment"]
    assert assessment["scorecard_version"] == "SAI-LEAD-V1"
    assert assessment["source"] == "ai"
    assert len(assessment["dimensions"]) == 5
    for dimension in assessment["dimensions"]:
        assert dimension["level"] in {"A", "B", "C", "D"}
        assert dimension["evidence"], dimension["key"]
    assert assessment["grade"] in {"S", "A", "B", "C"}
    assert 30 <= assessment["score"] <= 100
    assert body["review"]["level"] == "L1"
    assert body["review"]["status"] == "pending"
    assert body["review"]["reviewer_id"] == str(SALES_A)
    assert body["review"]["reviewer_role"] == "lead_owner"
    # Manual triggering never consumes the automatic-trigger quota.
    assert body["quota"]["used"] == quota_before["used"]
    assert body["quota"]["manual_allowed"] is True


def test_manual_task_is_lead_assess_type(client, app):
    """Manual model tasks carry the same lead_assess type as event-driven ones."""
    created = create_lead(client)
    manual = assess(client, created["lead"]["lead_id"])
    with app.state.session_factory() as session:
        task = session.get(AssessmentTask, uuid.UUID(manual["task_id"]))
    assert task is not None
    assert task.task_type == "lead_assess"
    assert task.trigger_type == "manual"
    assert task.status == "succeeded"


def test_assessment_read_model_lists_versions(client):
    created = create_lead(client, site_id=str(SITE_A))
    lead_id = created["lead"]["lead_id"]
    manual = assess(client, lead_id)

    view = get_assessment(client, lead_id)
    assert view["has_assessment"] is True
    assessment = view["assessment"]
    assert assessment["trigger_type"] == "manual"
    assert [item["source"] for item in assessment["versions"]] == ["ai", "ai"]
    assert [item["version_no"] for item in assessment["versions"]] == [1, 2]
    assert assessment["version_no"] == 2
    assert assessment["review"]["status"] == "pending"
    assert view["quota"]["limit"] == 300
    assert assessment["task_id"] == manual["task_id"]


def test_second_manual_run_appends_version(client):
    lead_id = create_lead(client)["lead"]["lead_id"]
    assess(client, lead_id)
    second = assess(client, lead_id)
    view = get_assessment(client, lead_id)
    assert second["assessment"]["version_no"] == 3
    assert view["assessment"]["version_no"] == 3
    assert len(view["assessment"]["versions"]) == 3


def test_assessment_without_run_reports_empty(client):
    application = client.app
    lead_id = uuid.uuid4()
    with application.state.session_factory() as session:
        session.add(
            CrmLead(
                id=lead_id,
                org_id=ORG_A,
                name="青禾数字服务有限公司",
                industry="数字服务",
                intent_level="medium",
                contact_title="经理",
                owner_id=SALES_A,
            )
        )
        session.commit()
    view = get_assessment(client, str(lead_id))
    assert view["has_assessment"] is False
    assert view["assessment"] is None
    assert view["quota"]["used"] == 0


def test_unknown_lead_returns_404(client):
    response = client.post(
        f"/api/sai/leads/{uuid.uuid4()}/assess", headers=headers()
    )
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "lead_not_found"


def test_cross_org_lead_is_invisible(client):
    lead_id = create_lead(client)["lead"]["lead_id"]
    response = client.post(
        f"/api/sai/leads/{lead_id}/assess",
        headers=headers(org_id=ORG_B),
    )
    assert response.status_code == 404
    view = client.get(
        f"/api/sai/leads/{lead_id}/assessment",
        headers=headers(org_id=ORG_B),
    )
    assert view.status_code == 404


def test_soft_deleted_lead_is_invisible(client):
    application = client.app
    lead_id = create_lead(client)["lead"]["lead_id"]
    with application.state.session_factory() as session:
        session.execute(
            update(CrmLead)
            .where(CrmLead.id == uuid.UUID(lead_id))
            .values(deleted_at=datetime.now(tz=timezone.utc))
        )
        session.commit()
    response = client.post(
        f"/api/sai/leads/{lead_id}/assess", headers=headers()
    )
    assert response.status_code == 404


def test_identity_guards(client):
    lead_id = create_lead(client)["lead"]["lead_id"]
    path = f"/api/sai/leads/{lead_id}/assess"
    assert client.post(path).status_code == 401
    no_actor = headers()
    del no_actor["X-Actor-Id"]
    assert client.post(path, headers=no_actor).status_code == 401
    bad_role = headers()
    bad_role["X-Actor-Role"] = "visitor"
    assert client.post(path, headers=bad_role).status_code == 400
    bad_org = headers()
    bad_org["X-Org-Id"] = "not-a-uuid"
    assert client.post(path, headers=bad_org).status_code == 400


def test_health_and_scorecard_endpoints(client):
    health = client.get("/healthz")
    assert health.status_code == 200
    assert health.json()["database"] == "ok"
    assert health.json()["scorecard_version"] == "SAI-LEAD-V1"
    scorecard = client.get("/api/sai/scorecard")
    assert scorecard.status_code == 200
    payload = scorecard.json()
    assert sum(item["weight"] for item in payload["dimensions"]) == 100
    assert [band["grade"] for band in payload["bands"]] == ["S", "A", "B", "C"]
    openapi = client.get("/openapi.json")
    assert openapi.status_code == 200
    paths = openapi.json()["paths"]
    assert "/api/sai/leads/{lead_id}/assess" in paths
    assert "/api/sai/leads/{lead_id}/assessment" in paths
    assert "/api/sai/leads/{lead_id}/assessment/{task_id}/confirm" in paths
    assert "/api/sai/events/crm" in paths


def test_quota_endpoint_requires_org_header(client):
    assert client.get("/api/sai/assess-quota").status_code == 401
    response = client.get("/api/sai/assess-quota", headers=headers())
    assert response.status_code == 200
    body = response.json()
    assert body["limit"] == 300
    assert body["stat_date"].count("-") == 2
