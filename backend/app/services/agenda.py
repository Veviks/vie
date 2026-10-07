"""A week of the user's days: Google events and timed to-dos in one list per day.

A to-do with a time also has a calendar event; it's shown once, as the to-do (so it can be
ticked off), not twice.
"""

from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from typing import Literal
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session as DbSession

from app.models import User
from app.services import calendar, tasks


@dataclass(frozen=True)
class Item:
    kind: Literal["event", "task"]
    id: str  # Google event id, or the task id
    title: str
    start: datetime | None
    end: datetime | None
    all_day: bool
    done: bool = False
    calendar_id: str | None = None
    color: str | None = None


@dataclass(frozen=True)
class Day:
    date: date
    items: list[Item]


@dataclass(frozen=True)
class Week:
    connected: bool
    available: bool
    can_edit: bool
    days: list[Day]


def week(db: DbSession, user: User, first: date) -> Week:
    tz = ZoneInfo(user.timezone)
    last = first + timedelta(days=6)
    connected = calendar.is_connected(db, user)
    available = True
    events: list[calendar.Event] = []
    if connected:
        try:
            events = calendar.events_between(db, user, first, last)
        except calendar.NotConnected:
            connected = False
        except calendar.httpx.HTTPError:
            available = False
    timed = tasks.timed_between(
        db,
        user,
        datetime.combine(first, time.min, tz).astimezone(UTC),
        datetime.combine(last + timedelta(days=1), time.min, tz).astimezone(UTC),
    )
    task_event_ids = {t.calendar_event_id for t in timed if t.calendar_event_id}

    days = []
    for offset in range(7):
        day = first + timedelta(days=offset)
        items = [
            Item("event", e.id, e.title, e.start, e.end, e.all_day, False, e.calendar_id, e.color)
            for e in calendar.on_day(events, day)
            if e.id not in task_event_ids
        ]
        for t in timed:
            assert t.due_at is not None
            local = t.due_at.astimezone(tz)
            if local.date() == day:
                items.append(
                    Item(
                        "task",
                        str(t.id),
                        t.text,
                        local,
                        local + timedelta(minutes=tasks.EVENT_MINUTES),
                        False,
                        t.done_at is not None,
                    )
                )
        items.sort(key=lambda i: (not i.all_day, i.start or datetime.min.replace(tzinfo=tz)))
        days.append(Day(day, items))
    return Week(connected, available, connected and calendar.can_edit(db, user), days)
