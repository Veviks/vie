"""Alerts to the admin when something breaks

Revision ID: c94e07b2d6f1
Revises: a3c81f5e7d20
"""

from collections.abc import Sequence

from alembic import op

revision: str = "c94e07b2d6f1"
down_revision: str | None = "a3c81f5e7d20"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("ALTER TYPE notification_type ADD VALUE IF NOT EXISTS 'problem'")


def downgrade() -> None:
    # Postgres can't drop enum values; problem stays (unused) on downgrade.
    op.execute("DELETE FROM notifications WHERE type = 'problem'")
