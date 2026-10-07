"""The to-do checklist. Every query filters on the current user's id.

A task can have a time. Then it also gets a 30-minute event in the user's Google Calendar
(when Vie may edit it). Ticking it off keeps the event; deleting the task removes it.
"""

import logging
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import httpx
from sqlalchemy import or_, select
from sqlalchemy.orm import Session as DbSession

from app.models import Task, User
from app.services import calendar, money

logger = logging.getLogger(__name__)

EVENT_MINUTES = 30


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


def _sync_event(db: DbSession, user: User, task: Task) -> None:
    """Make the task's calendar event match its time. Best effort: the task is saved anyway."""
    try:
        where = task.calendar_id or calendar.PRIMARY
        if task.due_at is None:
            if task.calendar_event_id:
                calendar.delete_event(db, user, task.calendar_event_id, where)
                task.calendar_event_id = task.calendar_id = None
            return
        local = task.due_at.astimezone(ZoneInfo(user.timezone))
        ends = (local + timedelta(minutes=EVENT_MINUTES)).time()
        if task.calendar_event_id:
            calendar.update_event(
                db,
                user,
                task.calendar_event_id,
                task.text,
                local.date(),
                local.time(),
                ends,
                False,
                where,
            )
        else:
            event = calendar.create_event(db, user, task.text, local.date(), local.time(), ends)
            task.calendar_event_id, task.calendar_id = event.id, event.calendar_id
    except (calendar.NotConnected, calendar.NeedsPermission):
        pass  # stays a timed to-do in Vie; the app offers to connect the calendar
    except httpx.HTTPError as exc:
        logger.warning("Couldn't sync task %s to the calendar: %s", task.id, type(exc).__name__)


def add(db: DbSession, user: User, text: str, due_at: datetime | None = None) -> Task:
    task = Task(user_id=user.id, text=" ".join(text.split()), due_at=due_at)
    db.add(task)
    db.commit()
    if due_at is not None:
        _sync_event(db, user, task)
        db.commit()
    db.refresh(task)
    return task


def get(db: DbSession, user: User, task_id: int) -> Task:
    task = db.scalar(select(Task).where(Task.id == task_id, Task.user_id == user.id))
    if task is None:
        raise NotFound("That task doesn't exist.")
    return task


_KEEP = object()


def update(
    db: DbSession,
    user: User,
    task_id: int,
    *,
    text: str | None = None,
    done: bool | None = None,
    due_at: datetime | None | object = _KEEP,
) -> Task:
    task = get(db, user, task_id)
    resync = False
    if text is not None:
        task.text = " ".join(text.split())
        resync = task.due_at is not None
    if done is not None:
        task.done_at = (task.done_at or datetime.now(UTC)) if done else None
    if due_at is not _KEEP:
        task.due_at = due_at  # type: ignore[assignment]
        resync = True
    if resync:
        _sync_event(db, user, task)
    db.commit()
    db.refresh(task)
    return task


def remove(db: DbSession, user: User, task_id: int) -> None:
    task = get(db, user, task_id)
    if task.calendar_event_id:
        task.due_at = None
        _sync_event(db, user, task)
    db.delete(task)
    db.commit()


def timed_between(db: DbSession, user: User, start: datetime, end: datetime) -> list[Task]:
    return list(
        db.scalars(
            select(Task)
            .where(Task.user_id == user.id, Task.due_at >= start, Task.due_at < end)
            .order_by(Task.due_at)
        )
    )
