"""To-do lists. Every query filters on the current user's id.

A user has one or more named lists (Work, Personal...). Each task belongs to one list.

A task can have a time. Then it also gets a 30-minute event in the user's Google Calendar
(when Vie may edit it). Ticking it off keeps the event; deleting the task removes it. At its
time, an open timed task sends a "task_due" notification: Vie's way of reminding you.
"""

import logging
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import httpx
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session as DbSession

from app.models import NotificationType, Task, TaskList, User
from app.services import calendar, money, notifications

logger = logging.getLogger(__name__)

EVENT_MINUTES = 30
# A reminder still goes out if the server was briefly down at its exact minute.
CATCH_UP = timedelta(minutes=10)


DEFAULT_LIST = "To do"
MAX_LISTS = 12


class NotFound(Exception):
    pass


class Invalid(ValueError):
    pass


# Lists


def lists(db: DbSession, user: User) -> list[TaskList]:
    """The user's lists in order. A first "To do" list is made if they have none."""
    rows = list(
        db.scalars(
            select(TaskList)
            .where(TaskList.user_id == user.id)
            .order_by(TaskList.sort_order, TaskList.id)
        )
    )
    if not rows:
        first = TaskList(user_id=user.id, name=DEFAULT_LIST, sort_order=0)
        db.add(first)
        db.commit()
        db.refresh(first)
        rows = [first]
    return rows


def open_counts(db: DbSession, user: User) -> dict[int, int]:
    return dict(
        db.execute(
            select(Task.list_id, func.count())
            .where(Task.user_id == user.id, Task.done_at.is_(None))
            .group_by(Task.list_id)
        ).all()
    )


def get_list(db: DbSession, user: User, list_id: int) -> TaskList:
    row = db.scalar(select(TaskList).where(TaskList.id == list_id, TaskList.user_id == user.id))
    if row is None:
        raise NotFound("That list doesn't exist.")
    return row


def _list_name(db: DbSession, user: User, name: str, keep_id: int | None = None) -> str:
    name = " ".join(name.split())[:40]
    if not name:
        raise Invalid("Give the list a name, like Work or Personal.")
    taken = db.scalar(
        select(TaskList).where(
            TaskList.user_id == user.id,
            func.lower(TaskList.name) == name.lower(),
            TaskList.id != (keep_id or 0),
        )
    )
    if taken:
        raise Invalid(f'You already have a list called "{taken.name}".')
    return name


def create_list(db: DbSession, user: User, name: str) -> TaskList:
    existing = lists(db, user)
    if len(existing) >= MAX_LISTS:
        raise Invalid(f"That's {MAX_LISTS} lists. Remove one before adding another.")
    row = TaskList(
        user_id=user.id,
        name=_list_name(db, user, name),
        sort_order=max(r.sort_order for r in existing) + 1,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


def rename_list(db: DbSession, user: User, list_id: int, name: str) -> TaskList:
    row = get_list(db, user, list_id)
    row.name = _list_name(db, user, name, keep_id=row.id)
    db.commit()
    db.refresh(row)
    return row


def delete_list(db: DbSession, user: User, list_id: int) -> None:
    """Delete a list and its tasks (and their calendar events). The last list stays."""
    row = get_list(db, user, list_id)
    if len(lists(db, user)) == 1:
        raise Invalid("Keep at least one list. You can rename this one instead.")
    for task in db.scalars(select(Task).where(Task.list_id == row.id)).all():
        if task.calendar_event_id:
            task.due_at = None
            _sync_event(db, user, task)
    db.delete(row)
    db.commit()


# Tasks


def visible(db: DbSession, user: User, list_id: int | None = None) -> list[Task]:
    """Open tasks, oldest first, then the ones finished today (local time)."""
    today = money.day_window(user, money.local_today(user))
    query = select(Task).where(
        Task.user_id == user.id,
        or_(Task.done_at.is_(None), Task.done_at >= today.start),
    )
    if list_id is not None:
        query = query.where(Task.list_id == get_list(db, user, list_id).id)
    tasks = db.scalars(query).all()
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


def add(
    db: DbSession,
    user: User,
    text: str,
    due_at: datetime | None = None,
    list_id: int | None = None,
) -> Task:
    target = get_list(db, user, list_id) if list_id is not None else lists(db, user)[0]
    task = Task(user_id=user.id, list_id=target.id, text=" ".join(text.split()), due_at=due_at)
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
    list_id: int | None = None,
) -> Task:
    task = get(db, user, task_id)
    resync = False
    if list_id is not None:
        task.list_id = get_list(db, user, list_id).id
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


def reminder_key(task: Task) -> str:
    """Includes the time, so moving a task to a new time reminds again."""
    assert task.due_at is not None
    return f"task:{task.id}:{task.due_at.astimezone(UTC).isoformat()}"


def _clock(at: datetime, user: User) -> str:
    local = at.astimezone(ZoneInfo(user.timezone))
    return local.strftime("%-I:%M %p").replace(":00 ", " ")


def send_due(db: DbSession, now: datetime | None = None) -> int:
    """Run every minute by the scheduler: a notification for each open task that's due now."""
    now = now or datetime.now(UTC)
    rows = db.execute(
        select(Task, User)
        .join(User, User.id == Task.user_id)
        .where(
            User.gets_jobs(),
            Task.done_at.is_(None),
            Task.due_at <= now,
            Task.due_at > now - CATCH_UP,
        )
        .order_by(Task.due_at, Task.id)
    ).all()
    sent = 0
    for task, user in rows:
        created = notifications.create(
            db,
            user,
            NotificationType.task_due,
            title=task.text[:1].upper() + task.text[1:],
            body=f"You wanted to do this at {_clock(task.due_at, user)}.",
            dedupe_key=reminder_key(task),
            deep_link="/",
            scheduled_for=task.due_at,
        )
        if created is not None:
            notifications.deliver(db, user, created, now)
            sent += 1
    if sent:
        logger.info("Sent %s task reminders", sent)
    return sent
