"""What each reminder was about

Revision ID: d17e5a904c3b
Revises: b438cccd1de0
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "d17e5a904c3b"
down_revision: str | None = "b438cccd1de0"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("notifications", sa.Column("topic", sa.String(length=80), nullable=True))


def downgrade() -> None:
    op.drop_column("notifications", "topic")
