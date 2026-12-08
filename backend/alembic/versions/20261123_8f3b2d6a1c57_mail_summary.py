"""mail summary

Revision ID: 8f3b2d6a1c57
Revises: 5d1e7a2c9b40
Create Date: 2026-11-23 11:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "8f3b2d6a1c57"
down_revision: str | None = "5d1e7a2c9b40"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "user_settings",
        sa.Column("smart_mail_summary", sa.Boolean(), server_default="true", nullable=False),
    )
    op.execute("ALTER TYPE notification_type ADD VALUE IF NOT EXISTS 'mail_summary'")


def downgrade() -> None:
    op.drop_column("user_settings", "smart_mail_summary")
    # Postgres can't drop enum values; mail_summary stays (unused) on downgrade.
    op.execute("DELETE FROM notifications WHERE type = 'mail_summary'")
    op.execute("DELETE FROM insights WHERE kind = 'mail_day'")
