"""L1 confirmation: reviewer rights, human edit versioning, CRM write-back."""
from __future__ import annotations

import uuid

from sqlalchemy import select

from app.models import AssessmentVersion, ReviewQueueItem, WritebackLog
from app.scorecard import score_for
from tests.helpers import (
    ORG_B,
    SALES_A,
    SALES_B,
    confirm,
    create_lead,
    get_assessment,
    headers,
)


def _levels(assessment: dict) -> dict:
    return {item["key"]: item["level"] for item in assessment["dimensions"]}


def test_confirm_without_edit_writes_grade_and_score(client, app):
    created = create_lead(client)
    lead_id = created["lead"]["lead_id"]
    view = get_assessment(client, lead_id)
    assessment = view["assessment"]
    task_id = assessment["task_id"]

    body = confirm(client, lead_id, task_id, "资料已核对，同意 AI 初判结果")
    assert body["human_edit_version_created"] is False
    assert body["assessment"]["source"] == "ai"
    assert body["assessment"]["version_no"] == 1
    assert body["review"]["status"] == "confirmed"
    assert body["review"]["confirmed_by"] == str(SALES_A)
    assert body["review"]["reason"] == "资料已核对，同意 AI 初判结果"
    assert body["writeback"]["status"] == "succeeded"
    fields = {item["field"]: item for item in body["writeback"]["fields"]}
    assert set(fields) == {"ai_grade", "ai_score"}
    assert fields["ai_grade"]["new_value"] == assessment["grade"]
    assert fields["ai_score"]["new_value"] == str(assessment["score"])
    assert fields["ai_grade"]["old_value"] is None

    lead = client.get(f"/api/crm/leads/{lead_id}", headers=headers()).json()
    assert lead["ai_grade"] == assessment["grade"]
    assert lead["ai_score"] == assessment["score"]
    assert lead["ai_assessed_at"] is not None

    with app.state.session_factory() as session:
        logs = session.scalars(select(WritebackLog)).all()
        assert len(logs) == 2
        assert len({log.batch_id for log in logs}) == 1
        assert {log.field for log in logs} == {"ai_grade", "ai_score"}
        assert all(log.target == "crm.lead" for log in logs)
        assert all(log.status == "succeeded" for log in logs)
        queue = session.scalars(select(ReviewQueueItem)).all()
        assert len(queue) == 1
        assert queue[0].status == "confirmed"
        assert queue[0].confirmed_by == SALES_A


def test_confirm_with_edit_creates_human_edit_version(client, app):
    lead_id = create_lead(client)["lead"]["lead_id"]
    before = get_assessment(client, lead_id)["assessment"]
    levels = _levels(before)
    target_key = "risk_control" if levels["risk_control"] != "A" else "intent_signal"
    new_level = "A" if levels[target_key] != "A" else "B"
    reason = "现场核实经营与涉诉情况正常，风险可控"

    body = confirm(
        client,
        lead_id,
        before["task_id"],
        reason,
        dimensions=[{"key": target_key, "level": new_level}],
    )
    after = body["assessment"]
    assert body["human_edit_version_created"] is True
    assert after["source"] == "human_edit"
    assert after["version_no"] == before["version_no"] + 1
    assert after["versions"][-1]["edit_reason"] == reason
    assert len(after["dimensions"]) == 5
    changed_levels = _levels(after)
    assert changed_levels[target_key] == new_level
    for key, level in levels.items():
        if key != target_key:
            assert changed_levels[key] == level
    assert after["score"] == score_for(changed_levels)
    if new_level == "A":
        assert after["score"] >= before["score"]
    target_dimension = next(
        item for item in after["dimensions"] if item["key"] == target_key
    )
    assert target_dimension["evidence"][-1]["kind"] == "human_edit"
    assert target_dimension["evidence"][-1]["value"] == reason

    with app.state.session_factory() as session:
        queue = session.scalar(select(ReviewQueueItem))
        version_id = uuid.UUID(after["version_id"])
        version = session.get(AssessmentVersion, version_id)
        assert version.base_version_id == uuid.UUID(before["version_id"])
        assert queue.version_id == version_id
        assert queue.status == "confirmed"
    lead = client.get(f"/api/crm/leads/{lead_id}", headers=headers()).json()
    assert lead["ai_grade"] == after["grade"]
    assert lead["ai_score"] == after["score"]


def test_confirm_rejects_non_reviewer(client):
    lead_id = create_lead(client)["lead"]["lead_id"]
    assessment = get_assessment(client, lead_id)["assessment"]
    response = client.post(
        f"/api/sai/leads/{lead_id}/assessment/{assessment['task_id']}/confirm",
        json={"reason": "越权确认", "dimensions": []},
        headers=headers(actor_id=SALES_B),
    )
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "reviewer_only"


def test_unassigned_lead_confirm_rights_belong_to_supervisor(client):
    lead_id = create_lead(client, owner_id=None)["lead"]["lead_id"]
    assessment = get_assessment(client, lead_id)["assessment"]
    reviewer_id = assessment["review"]["reviewer_id"]
    task_id = assessment["task_id"]
    denied = client.post(
        f"/api/sai/leads/{lead_id}/assessment/{task_id}/confirm",
        json={"reason": "业务员确认", "dimensions": []},
        headers=headers(),
    )
    assert denied.status_code == 403
    response = client.post(
        f"/api/sai/leads/{lead_id}/assessment/{task_id}/confirm",
        json={"reason": "主管确认未分配线索评分", "dimensions": []},
        headers=headers(actor_id=uuid.UUID(reviewer_id), role="bd_supervisor"),
    )
    assert response.status_code == 200, response.text
    assert response.json()["review"]["reviewer_role"] == "bd_supervisor"


def test_reason_validation(client):
    lead_id = create_lead(client)["lead"]["lead_id"]
    task_id = get_assessment(client, lead_id)["assessment"]["task_id"]
    path = f"/api/sai/leads/{lead_id}/assessment/{task_id}/confirm"
    blank = client.post(
        path, json={"reason": "   ", "dimensions": []}, headers=headers()
    )
    assert blank.status_code == 422
    too_long = client.post(
        path, json={"reason": "长" * 101, "dimensions": []}, headers=headers()
    )
    assert too_long.status_code == 422
    exact = client.post(
        path, json={"reason": "长" * 100, "dimensions": []}, headers=headers()
    )
    assert exact.status_code == 200, exact.text


def test_dimension_validation(client):
    lead_id = create_lead(client)["lead"]["lead_id"]
    task_id = get_assessment(client, lead_id)["assessment"]["task_id"]
    path = f"/api/sai/leads/{lead_id}/assessment/{task_id}/confirm"

    unknown = client.post(
        path,
        json={"reason": "未知维度", "dimensions": [{"key": "brand_fit", "level": "A"}]},
        headers=headers(),
    )
    assert unknown.status_code == 422
    assert unknown.json()["error"]["code"] == "unknown_dimension"

    duplicate = client.post(
        path,
        json={
            "reason": "重复维度",
            "dimensions": [
                {"key": "risk_control", "level": "A"},
                {"key": "risk_control", "level": "B"},
            ],
        },
        headers=headers(),
    )
    assert duplicate.status_code == 422
    assert duplicate.json()["error"]["code"] == "duplicate_dimension"

    invalid_level = client.post(
        path,
        json={"reason": "等级非法", "dimensions": [{"key": "risk_control", "level": "E"}]},
        headers=headers(),
    )
    assert invalid_level.status_code == 422
    assert client.get(
        f"/api/sai/leads/{lead_id}/assessment", headers=headers()
    ).json()["assessment"]["review"]["status"] == "pending"


def test_confirm_unknown_task_or_cross_org(client):
    lead_id = create_lead(client)["lead"]["lead_id"]
    task_id = get_assessment(client, lead_id)["assessment"]["task_id"]
    unknown = client.post(
        f"/api/sai/leads/{lead_id}/assessment/{uuid.uuid4()}/confirm",
        json={"reason": "任务不存在", "dimensions": []},
        headers=headers(),
    )
    assert unknown.status_code == 404
    assert unknown.json()["error"]["code"] == "task_not_found"
    cross_org = client.post(
        f"/api/sai/leads/{lead_id}/assessment/{task_id}/confirm",
        json={"reason": "跨组织确认", "dimensions": []},
        headers=headers(org_id=ORG_B),
    )
    assert cross_org.status_code == 404


def test_double_confirm_rejected(client):
    lead_id = create_lead(client)["lead"]["lead_id"]
    task_id = get_assessment(client, lead_id)["assessment"]["task_id"]
    path = f"/api/sai/leads/{lead_id}/assessment/{task_id}/confirm"
    first = client.post(
        path, json={"reason": "首次确认", "dimensions": []}, headers=headers()
    )
    assert first.status_code == 200
    second = client.post(
        path, json={"reason": "重复确认", "dimensions": []}, headers=headers()
    )
    assert second.status_code == 409
    assert second.json()["error"]["code"] == "already_confirmed"


def test_writeback_failure_rolls_back_confirmation(client, app, monkeypatch):
    from app.services import writeback as writeback_module

    def _boom(self, session, lead, grade, score):
        raise RuntimeError("crm transport unavailable")

    monkeypatch.setattr(
        writeback_module.StubCrmWritePort, "update_ai_fields", _boom
    )
    lead_id = create_lead(client)["lead"]["lead_id"]
    before = get_assessment(client, lead_id)["assessment"]
    response = client.post(
        f"/api/sai/leads/{lead_id}/assessment/{before['task_id']}/confirm",
        json={
            "reason": "写回失败回滚验证",
            "dimensions": [{"key": "risk_control", "level": "A"}],
        },
        headers=headers(),
    )
    assert response.status_code == 502
    assert response.json()["error"]["code"] == "crm_writeback_failed"

    after = get_assessment(client, lead_id)["assessment"]
    assert after["version_no"] == before["version_no"]
    assert after["source"] == "ai"
    assert after["review"]["status"] == "pending"
    lead = client.get(f"/api/crm/leads/{lead_id}", headers=headers()).json()
    assert lead["ai_grade"] is None
    assert lead["ai_score"] is None
    with app.state.session_factory() as session:
        assert session.scalars(select(WritebackLog)).all() == []
