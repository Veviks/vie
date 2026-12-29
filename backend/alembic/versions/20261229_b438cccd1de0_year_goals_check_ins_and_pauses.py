"""year goals check ins and pauses

Revision ID: b438cccd1de0
Revises: 4c7a9e1b6d02
Create Date: 2026-12-29 11:27:18.155899
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "b438cccd1de0"
down_revision: str | None = "4c7a9e1b6d02"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "small_things",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("area", sa.String(length=10), nullable=False),
        sa.Column("name", sa.String(length=40), nullable=False),
        sa.Column("sort_order", sa.Integer(), server_default="0", nullable=False),
        sa.Column("archived", sa.Boolean(), server_default="false", nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_small_things_user_id"), "small_things", ["user_id"], unique=False)
    op.create_table(
        "year_talks",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("year", sa.Integer(), nullable=False),
        sa.Column(
            "state", postgresql.JSONB(astext_type=sa.Text()), server_default="{}", nullable=False
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "year"),
    )
    op.create_index(op.f("ix_year_talks_user_id"), "year_talks", ["user_id"], unique=False)
    op.create_table(
        "small_thing_logs",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("thing_id", sa.Integer(), nullable=False),
        sa.Column("date", sa.Date(), nullable=False),
        sa.ForeignKeyConstraint(["thing_id"], ["small_things.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("thing_id", "date"),
    )
    op.create_index(
        "ix_small_thing_logs_user_date", "small_thing_logs", ["user_id", "date"], unique=False
    )
    op.create_index(
        op.f("ix_small_thing_logs_user_id"), "small_thing_logs", ["user_id"], unique=False
    )
    op.create_table(
        "year_goals",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("year", sa.Integer(), nullable=False),
        sa.Column("area", sa.String(length=10), nullable=False),
        sa.Column("title", sa.String(length=80), nullable=False),
        sa.Column("measure", sa.String(length=10), nullable=False),
        sa.Column("target", sa.Integer(), nullable=False),
        sa.Column("how", sa.String(length=120), nullable=True),
        sa.Column("said", sa.String(length=300), nullable=True),
        sa.Column("starts_on", sa.Date(), nullable=False),
        sa.Column("thing_id", sa.Integer(), nullable=True),
        sa.Column("sort_order", sa.Integer(), server_default="0", nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["thing_id"], ["small_things.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_year_goals_user_id"), "year_goals", ["user_id"], unique=False)
    op.create_index("ix_year_goals_user_year", "year_goals", ["user_id", "year"], unique=False)
    op.create_table(
        "check_ins",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("mood", sa.Integer(), nullable=False),
        sa.Column("line", sa.String(length=300), nullable=True),
        sa.Column("tomorrow", sa.String(length=200), nullable=True),
        sa.Column("task_id", sa.Integer(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["task_id"], ["tasks.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "date"),
    )
    op.create_index(op.f("ix_check_ins_user_id"), "check_ins", ["user_id"], unique=False)
    op.create_table(
        "pauses",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=80), nullable=False),
        sa.Column("price", sa.Integer(), nullable=False),
        sa.Column("ask_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(length=10), server_default="waiting", nullable=False),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("expense_id", sa.Integer(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["expense_id"], ["expenses.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_pauses_user_id"), "pauses", ["user_id"], unique=False)
    op.create_table(
        "year_goal_logs",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("goal_id", sa.Integer(), nullable=False),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("amount", sa.Integer(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["goal_id"], ["year_goals.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_year_goal_logs_goal_id"), "year_goal_logs", ["goal_id"], unique=False)
    op.create_index(op.f("ix_year_goal_logs_user_id"), "year_goal_logs", ["user_id"], unique=False)
    op.execute("ALTER TYPE notification_type ADD VALUE IF NOT EXISTS 'sit_on_it'")


def downgrade() -> None:
    op.drop_index(op.f("ix_year_goal_logs_user_id"), table_name="year_goal_logs")
    op.drop_index(op.f("ix_year_goal_logs_goal_id"), table_name="year_goal_logs")
    op.drop_table("year_goal_logs")
    op.drop_index(op.f("ix_pauses_user_id"), table_name="pauses")
    op.drop_table("pauses")
    op.drop_index(op.f("ix_check_ins_user_id"), table_name="check_ins")
    op.drop_table("check_ins")
    op.drop_index("ix_year_goals_user_year", table_name="year_goals")
    op.drop_index(op.f("ix_year_goals_user_id"), table_name="year_goals")
    op.drop_table("year_goals")
    op.drop_index(op.f("ix_small_thing_logs_user_id"), table_name="small_thing_logs")
    op.drop_index("ix_small_thing_logs_user_date", table_name="small_thing_logs")
    op.drop_table("small_thing_logs")
    op.drop_index(op.f("ix_year_talks_user_id"), table_name="year_talks")
    op.drop_table("year_talks")
    op.drop_index(op.f("ix_small_things_user_id"), table_name="small_things")
    op.drop_table("small_things")
    # Postgres can't drop enum values; sit_on_it stays (unused) on downgrade.
    op.execute("DELETE FROM notifications WHERE type = 'sit_on_it'")
