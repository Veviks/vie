"""The evening summary: its switch and its notification type

Revision ID: a3c81f5e7d20
Revises: d17e5a904c3b
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "a3c81f5e7d20"
down_revision: str | None = "d17e5a904c3b"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "user_settings",
        sa.Column("smart_day_recap", sa.Boolean(), server_default="true", nullable=False),
    )
    op.execute("ALTER TYPE notification_type ADD VALUE IF NOT EXISTS 'day_recap'")


def downgrade() -> None:
    op.drop_column("user_settings", "smart_day_recap")
    # Postgres can't drop enum values; day_recap stays (unused) on downgrade.
    op.execute("DELETE FROM notifications WHERE type = 'day_recap'")
    op.execute("DELETE FROM insights WHERE kind = 'day'")
