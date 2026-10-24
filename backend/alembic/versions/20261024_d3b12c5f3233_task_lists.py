"""task lists

Revision ID: d3b12c5f3233
Revises: 9b228feb1e27
Create Date: 2026-10-24 12:33:02.830337
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "d3b12c5f3233"
down_revision: str | None = "9b228feb1e27"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "task_lists",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=40), nullable=False),
        sa.Column("sort_order", sa.Integer(), server_default="0", nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_task_lists_user_id"), "task_lists", ["user_id"], unique=False)

    op.add_column("tasks", sa.Column("list_id", sa.Integer(), nullable=True))
    # Everyone's existing to-dos move into a first list called "To do".
    op.execute(
        "INSERT INTO task_lists (user_id, name, sort_order) "
        "SELECT DISTINCT user_id, 'To do', 0 FROM tasks"
    )
    op.execute(
        "UPDATE tasks SET list_id = task_lists.id FROM task_lists "
        "WHERE task_lists.user_id = tasks.user_id"
    )
    op.alter_column("tasks", "list_id", nullable=False)
    op.create_foreign_key(
        "tasks_list_id_fkey", "tasks", "task_lists", ["list_id"], ["id"], ondelete="CASCADE"
    )
    op.create_index(op.f("ix_tasks_list_id"), "tasks", ["list_id"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_tasks_list_id"), table_name="tasks")
    op.drop_constraint("tasks_list_id_fkey", "tasks", type_="foreignkey")
    op.drop_column("tasks", "list_id")
    op.drop_index(op.f("ix_task_lists_user_id"), table_name="task_lists")
    op.drop_table("task_lists")
