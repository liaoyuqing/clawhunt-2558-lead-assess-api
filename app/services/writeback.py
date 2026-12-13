"""CRM write-back port and sai_writeback_log recording."""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Protocol

from sqlalchemy.orm import Session

from app.errors import ApiError
from app.models import AssessmentTask, AssessmentVersion, CrmLead, WritebackLog
from app.util import utcnow


class CrmWritePort(Protocol):
    """Replacement point for the S2-CRM write API."""

    def update_ai_fields(
        self, session: Session, lead: CrmLead, grade: str, score: int
    ) -> None:
        ...


class StubCrmWritePort:
    """Writes the two AI fields on the CRM stub row in the same transaction."""

    def update_ai_fields(
        self, session: Session, lead: CrmLead, grade: str, score: int
    ) -> None:
        lead.ai_grade = grade
        lead.ai_score = score
        lead.ai_assessed_at = utcnow()
        session.flush()


@dataclass(frozen=True)
class WritebackFieldResult:
    field: str
    old_value: str | None
    new_value: str
    status: str


@dataclass(frozen=True)
class WritebackResult:
    batch_id: uuid.UUID
    status: str
    fields: tuple[WritebackFieldResult, ...]


def write_back(
    session: Session,
    lead: CrmLead,
    version: AssessmentVersion,
    task: AssessmentTask,
    actor_id: uuid.UUID | None,
    port: CrmWritePort | None = None,
) -> WritebackResult:
    """Write grade and score to CRM, then log both field writes.

    The port call happens inside the caller transaction: a CRM failure rolls
    the whole confirmation back, so no partial write or log row survives.
    """
    writer = port or StubCrmWritePort()
    batch_id = uuid.uuid4()
    old_grade = lead.ai_grade
    old_score = lead.ai_score
    try:
        writer.update_ai_fields(session, lead, version.grade, version.score)
    except ApiError:
        raise
    except Exception as exc:
        raise ApiError(
            502,
            "crm_writeback_failed",
            "CRM 写回失败，本次确认未生效，请稍后重试",
        ) from exc

    fields: list[WritebackFieldResult] = []
    pairs = (
        ("ai_grade", old_grade, version.grade),
        ("ai_score", old_score, version.score),
    )
    for field, old, new in pairs:
        new_text = str(new)
        old_text = None if old is None else str(old)
        session.add(
            WritebackLog(
                org_id=lead.org_id,
                site_id=lead.site_id,
                lead_id=lead.id,
                task_id=task.id,
                version_id=version.id,
                batch_id=batch_id,
                target="crm.lead",
                field=field,
                old_value=old_text,
                new_value=new_text,
                status="succeeded",
                detail={"transport": "crm-stub/v1", "source": version.source},
                created_by=actor_id,
            )
        )
        fields.append(
            WritebackFieldResult(
                field=field,
                old_value=old_text,
                new_value=new_text,
                status="succeeded",
            )
        )
    session.flush()
    return WritebackResult(batch_id=batch_id, status="succeeded", fields=tuple(fields))
