"""Assessment lifecycle: task creation, scoring, versioning and L1 confirmation."""
from __future__ import annotations

import uuid
from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import Settings
from app.errors import ApiError
from app.model_gateway import ModelGatewayStub
from app.models import (
    TASK_TYPE_LEAD_ASSESS,
    AssessmentTask,
    AssessmentVersion,
    CrmLead,
    ReviewQueueItem,
)
from app.scorecard import (
    DIMENSIONS,
    DIMENSION_BY_KEY,
    LEVEL_POINTS,
    SCORECARD_VERSION,
    band_for,
    score_for,
)
from app.services import review as review_service
from app.services.writeback import WritebackResult, write_back
from app.util import utcnow

TRIGGER_MANUAL = "manual"
TRIGGER_LEAD_CREATED = "lead_created"
TRIGGER_ENRICHMENT_ACCEPTED = "enrichment_accepted"


@dataclass(frozen=True)
class AssessmentRun:
    task: AssessmentTask
    version: AssessmentVersion
    review: ReviewQueueItem


@dataclass(frozen=True)
class ConfirmOutcome:
    task: AssessmentTask
    version: AssessmentVersion
    review: ReviewQueueItem
    writeback: WritebackResult
    human_edit_created: bool


class AssessmentService:
    def __init__(self, session: Session, settings: Settings, gateway=None) -> None:
        self.session = session
        self.settings = settings
        self.gateway = gateway or ModelGatewayStub()

    # ---------------------------------------------------------------- lookups
    def ensure_lead(self, org_id: uuid.UUID, lead_id: uuid.UUID) -> CrmLead:
        lead = self.session.scalar(
            select(CrmLead).where(
                CrmLead.id == lead_id,
                CrmLead.org_id == org_id,
                CrmLead.deleted_at.is_(None),
            )
        )
        if lead is None:
            raise ApiError(404, "lead_not_found", "线索不存在或不在当前组织数据范围内")
        return lead

    def get_task(self, task_id: uuid.UUID) -> AssessmentTask:
        task = self.session.scalar(
            select(AssessmentTask).where(
                AssessmentTask.id == task_id,
                AssessmentTask.deleted_at.is_(None),
            )
        )
        if task is None:
            raise ApiError(404, "task_not_found", "评估任务不存在")
        return task

    def latest_version_for_lead(self, lead_id: uuid.UUID) -> AssessmentVersion | None:
        return self.session.scalar(
            select(AssessmentVersion)
            .where(
                AssessmentVersion.lead_id == lead_id,
                AssessmentVersion.deleted_at.is_(None),
            )
            .order_by(AssessmentVersion.version_no.desc())
            .limit(1)
        )

    def latest_version_for_task(self, task_id: uuid.UUID) -> AssessmentVersion | None:
        return self.session.scalar(
            select(AssessmentVersion)
            .where(
                AssessmentVersion.task_id == task_id,
                AssessmentVersion.deleted_at.is_(None),
            )
            .order_by(AssessmentVersion.version_no.desc())
            .limit(1)
        )

    def versions_for_lead(self, lead_id: uuid.UUID) -> list[AssessmentVersion]:
        return list(
            self.session.scalars(
                select(AssessmentVersion)
                .where(
                    AssessmentVersion.lead_id == lead_id,
                    AssessmentVersion.deleted_at.is_(None),
                )
                .order_by(AssessmentVersion.version_no.asc())
            )
        )

    def review_for_task(self, task_id: uuid.UUID) -> ReviewQueueItem | None:
        return self.session.scalar(
            select(ReviewQueueItem).where(
                ReviewQueueItem.task_id == task_id,
                ReviewQueueItem.deleted_at.is_(None),
            )
        )

    # -------------------------------------------------------------- lifecycle
    def create_task(
        self,
        lead: CrmLead,
        trigger_type: str,
        trigger_ref: str | None,
        actor_id: uuid.UUID | None,
    ) -> AssessmentTask:
        task = AssessmentTask(
            org_id=lead.org_id,
            site_id=lead.site_id,
            lead_id=lead.id,
            task_type=TASK_TYPE_LEAD_ASSESS,
            trigger_type=trigger_type,
            trigger_ref=trigger_ref,
            status="queued",
            scorecard_version=SCORECARD_VERSION,
            requested_by=actor_id,
            created_by=actor_id,
        )
        self.session.add(task)
        self.session.flush()
        return task

    def _fail_task(self, task: AssessmentTask, code: str, message: str) -> None:
        task.status = "failed"
        task.error_code = code
        task.error_message = message[:500]
        task.finished_at = utcnow()
        self.session.flush()

    def run(self, task: AssessmentTask, lead: CrmLead) -> AssessmentRun:
        task.status = "running"
        task.started_at = utcnow()
        self.session.flush()
        try:
            result = self.gateway.assess(lead, lead.enrichment or None)
        except Exception as exc:
            self._fail_task(task, "gateway_error", f"模型网关调用失败: {exc}")
            raise ApiError(
                502,
                "gateway_unavailable",
                "模型网关调用失败，评估任务已标记为 failed",
            ) from exc

        levels: dict[str, str] = {}
        for dimension in DIMENSIONS:
            assessed = result.dimensions.get(dimension.key)
            if assessed is None or assessed.level not in LEVEL_POINTS:
                self._fail_task(
                    task,
                    "gateway_incomplete",
                    f"模型网关未返回维度 {dimension.key} 的合法等级",
                )
                raise ApiError(
                    502,
                    "gateway_incomplete",
                    "模型网关返回的维度不完整，评估任务已标记为 failed",
                )
            levels[dimension.key] = assessed.level

        score = score_for(levels)
        band = band_for(score)
        dimensions = []
        for dimension in DIMENSIONS:
            assessed = result.dimensions[dimension.key]
            dimensions.append(
                {
                    "key": dimension.key,
                    "label": dimension.label,
                    "level": assessed.level,
                    "weight": dimension.weight,
                    "points": LEVEL_POINTS[assessed.level],
                    "evidence": list(assessed.evidence),
                }
            )

        max_no = self.session.scalar(
            select(func.max(AssessmentVersion.version_no)).where(
                AssessmentVersion.lead_id == lead.id,
                AssessmentVersion.deleted_at.is_(None),
            )
        )
        version = AssessmentVersion(
            org_id=lead.org_id,
            site_id=lead.site_id,
            lead_id=lead.id,
            task_id=task.id,
            version_no=int(max_no or 0) + 1,
            source="ai",
            score=score,
            grade=band.grade,
            scorecard_version=SCORECARD_VERSION,
            dimensions=dimensions,
            gateway={
                "provider": result.provider,
                "model": result.model,
                "rules_version": result.rules_version,
            },
            computed_at=utcnow(),
            created_by=task.requested_by,
        )
        self.session.add(version)
        self.session.flush()

        review = review_service.enqueue(
            self.session, task, version, lead, self.settings
        )
        task.status = "succeeded"
        task.finished_at = utcnow()
        self.session.flush()
        return AssessmentRun(task=task, version=version, review=review)

    # ------------------------------------------------------------- confirmation
    def confirm(
        self,
        lead_id: uuid.UUID,
        task_id: uuid.UUID,
        actor,
        reason: str,
        edits: list,
    ) -> ConfirmOutcome:
        lead = self.ensure_lead(actor.org_id, lead_id)
        task = self.session.scalar(
            select(AssessmentTask).where(
                AssessmentTask.id == task_id,
                AssessmentTask.lead_id == lead.id,
                AssessmentTask.org_id == actor.org_id,
                AssessmentTask.deleted_at.is_(None),
            )
        )
        if task is None:
            raise ApiError(404, "task_not_found", "评估任务不存在或不属于该线索")
        if task.status != "succeeded":
            raise ApiError(409, "task_not_succeeded", "只有成功的评估任务可以确认")

        review = self.review_for_task(task.id)
        if review is None:
            raise ApiError(409, "review_missing", "该评估任务没有 L1 复核记录")
        if review.status == "confirmed":
            raise ApiError(409, "already_confirmed", "该评估已确认，不能重复确认")
        if (
            actor.role not in ("admin", "bd_supervisor")
            and actor.actor_id != review.reviewer_id
        ):
            raise ApiError(
                403,
                "reviewer_only",
                "只有 L1 复核人（线索负责人或招商主管）可以确认本评估",
            )

        current = self.latest_version_for_task(task.id)
        if current is None:
            raise ApiError(409, "version_missing", "评估任务缺少输出版本")

        edit_map: dict[str, str] = {}
        for edit in edits:
            key = getattr(edit, "key", None)
            level = getattr(edit, "level", None)
            if key not in DIMENSION_BY_KEY:
                raise ApiError(422, "unknown_dimension", f"未知维度: {key}")
            if key in edit_map:
                raise ApiError(422, "duplicate_dimension", f"维度重复: {key}")
            if level not in LEVEL_POINTS:
                raise ApiError(422, "invalid_level", f"维度 {key} 的等级非法: {level}")
            edit_map[key] = level

        current_levels = {item["key"]: item["level"] for item in current.dimensions}
        changed = {
            key: level for key, level in edit_map.items() if current_levels.get(key) != level
        }

        human_edit_created = bool(changed)
        version = current
        if changed:
            new_levels = dict(current_levels)
            new_levels.update(changed)
            score = score_for(new_levels)
            band = band_for(score)
            dimensions = []
            for item in current.dimensions:
                level = new_levels[item["key"]]
                evidence = list(item.get("evidence", []))
                if item["key"] in changed:
                    evidence.append(
                        {
                            "kind": "human_edit",
                            "ref": "sai.confirm.reason",
                            "value": reason,
                            "note": f"业务员将等级由 {item['level']} 调整为 {level}",
                        }
                    )
                dimensions.append(
                    {
                        "key": item["key"],
                        "label": item["label"],
                        "level": level,
                        "weight": item["weight"],
                        "points": LEVEL_POINTS[level],
                        "evidence": evidence,
                    }
                )
            version = AssessmentVersion(
                org_id=lead.org_id,
                site_id=lead.site_id,
                lead_id=lead.id,
                task_id=task.id,
                version_no=current.version_no + 1,
                source="human_edit",
                score=score,
                grade=band.grade,
                scorecard_version=current.scorecard_version,
                dimensions=dimensions,
                gateway={
                    "provider": "human-review",
                    "model": "l1-confirm-edit",
                    "rules_version": (current.gateway or {}).get("rules_version", ""),
                },
                base_version_id=current.id,
                edit_reason=reason,
                computed_at=utcnow(),
                created_by=actor.actor_id,
            )
            self.session.add(version)
            self.session.flush()
            review.version_id = version.id

        review.status = "confirmed"
        review.confirmed_at = utcnow()
        review.confirmed_by = actor.actor_id
        review.confirm_reason = reason
        self.session.flush()

        writeback = write_back(
            self.session, lead, version, task, actor.actor_id
        )
        return ConfirmOutcome(
            task=task,
            version=version,
            review=review,
            writeback=writeback,
            human_edit_created=human_edit_created,
        )
