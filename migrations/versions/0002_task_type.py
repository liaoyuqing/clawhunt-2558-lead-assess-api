"""Add task_type to assessment tasks; model tasks are lead_assess."""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0002_task_type"
down_revision: Union[str, None] = "0001_initial"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TASK_TYPE_DEFAULT = "lead_assess"


def upgrade() -> None:
    # Existing task rows are backfilled with the server default; trigger_type is kept.
    op.add_column(
        "sai_assessment_tasks",
        sa.Column(
            "task_type",
            sa.String(length=32),
            nullable=False,
            server_default=TASK_TYPE_DEFAULT,
        ),
    )


def downgrade() -> None:
    op.drop_column("sai_assessment_tasks", "task_type")
