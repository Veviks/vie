"""task reminders

Revision ID: 5d1e7a2c9b40
Revises: c299faf1e9a4
Create Date: 2026-11-23 10:00:00.000000
"""

from collections.abc import Sequence

from alembic import op

revision: str = "5d1e7a2c9b40"
down_revision: str | None = "c299faf1e9a4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("ALTER TYPE notification_type ADD VALUE IF NOT EXISTS 'task_due'")


def downgrade() -> None:
    # Postgres can't drop enum values; task_due stays (unused) on downgrade.
    op.execute("DELETE FROM notifications WHERE type = 'task_due'")
