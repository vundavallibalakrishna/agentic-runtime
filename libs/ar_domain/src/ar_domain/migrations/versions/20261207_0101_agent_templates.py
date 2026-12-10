"""An agent may be a template.

Revision ID: 0101
Revises: 0100
Create Date: 2026-12-07

A template is an ordinary agent, with its ordinary versions, that people copy to
start their own. One column says so; there is no table of its own, so a template
follows every change to the agent's design.
"""

from typing import TYPE_CHECKING

import sqlalchemy as sa
from alembic import op

if TYPE_CHECKING:
    from collections.abc import Sequence

revision: str = "0101"
down_revision: str | None = "0100"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "agents",
        sa.Column("is_template", sa.Boolean(), server_default=sa.text("false"), nullable=False),
    )


def downgrade() -> None:
    op.drop_column("agents", "is_template")
