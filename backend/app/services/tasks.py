"""The to-do checklist. Every query filters on the current user's id."""

from datetime import UTC, datetime

from sqlalchemy import or_, select
from sqlalchemy.orm import Session as DbSession

from app.models import Task, User
from app.services import money


class NotFound(Exception):
    pass


def visible(db: DbSession, user: User) -> list[Task]:
    """Open tasks, oldest first, then the ones finished today (local time)."""
    today = money.day_window(user, money.local_today(user))
    tasks = db.scalars(
        select(Task).where(
            Task.user_id == user.id,
            or_(Task.done_at.is_(None), Task.done_at >= today.start),
        )
    ).all()
    return sorted(tasks, key=lambda t: (t.done_at is not None, t.done_at or t.created_at, t.id))


def add(db: DbSession, user: User, text: str) -> Task:
    task = Task(user_id=user.id, text=" ".join(text.split()))
    db.add(task)
    db.commit()
    db.refresh(task)
    return task


def get(db: DbSession, user: User, task_id: int) -> Task:
    task = db.scalar(select(Task).where(Task.id == task_id, Task.user_id == user.id))
    if task is None:
        raise NotFound("That task doesn't exist.")
    return task


def update(
    db: DbSession, user: User, task_id: int, *, text: str | None = None, done: bool | None = None
) -> Task:
    task = get(db, user, task_id)
    if text is not None:
        task.text = " ".join(text.split())
    if done is not None:
        task.done_at = (task.done_at or datetime.now(UTC)) if done else None
    db.commit()
    db.refresh(task)
    return task


def remove(db: DbSession, user: User, task_id: int) -> None:
    db.delete(get(db, user, task_id))
    db.commit()
