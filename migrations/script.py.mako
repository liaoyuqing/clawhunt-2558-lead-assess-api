"""${message}"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "${up_revision}"
down_revision: Union[str, None] = ${down_revision | comma,n}
branch_labels: Union[str, Sequence[str], None] = ${branch_labels | comma,n}
depends_on: Union[str, Sequence[str], None] = ${depends_on | comma,n}


def upgrade() -> None:
    ${upgrades if upgrades else "pass"}


def downgrade() -> None:
    ${downgrades if downgrades else "pass"}
