"""Keep which cases an eval run was asked to run.

Revision ID: 0076
Revises: 0075
Create Date: 2026-11-30

A run could be limited to cases with some tags, but not to named cases, so checking one
answer again ran the whole suite. A run now names the cases it runs when it is limited
to them; an empty list runs every case, as before.

Expand only: one column with a default. Downgrade drops it.
"""

from typing import TYPE_CHECKING

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

if TYPE_CHECKING:
    from collections.abc import Sequence

revision: str = "0076"
down_revision: str | None = "0075"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "eval_runs",
        sa.Column(
            "case_ids",
            postgresql.ARRAY(postgresql.UUID(as_uuid=True)),
            server_default=sa.text("'{}'::uuid[]"),
            nullable=False,
        ),
    )


def downgrade() -> None:
    op.drop_column("eval_runs", "case_ids")
