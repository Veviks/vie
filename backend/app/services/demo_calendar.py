"""The calendar behind a demo account: rows in our database instead of Google.

services/calendar.py calls this for demo users, so every screen and edit works as usual and
nothing is ever sent to Google. Visitors can add, change and delete events freely.
"""

from datetime import date, timedelta
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session as DbSession

from app.models import DemoEvent, User

PERSONAL, WORK = "demo-personal", "demo-work"
COLORS = {PERSONAL: "#f4b6c2", WORK: "#9fc6e7"}
NAMES = {PERSONAL: "Personal", WORK: "Work"}
LONGEST = timedelta(days=31)  # how far back an event that's still running may have started


def _view(row: DemoEvent) -> dict[str, Any]:
    return {**row.item, "id": str(row.id)}


def _row(db: DbSession, user: User, event_id: str) -> DemoEvent | None:
    if not event_id.isdigit() or len(event_id) > 9:
        return None
    return db.scalar(
        select(DemoEvent).where(DemoEvent.id == int(event_id), DemoEvent.user_id == user.id)
    )


def items(db: DbSession, user: User, first: date, last: date) -> list[tuple[str, dict[str, Any]]]:
    """(calendar id, event) for events that may touch first..last; the caller trims by day."""
    rows = db.scalars(
        select(DemoEvent)
        .where(
            DemoEvent.user_id == user.id,
            DemoEvent.first_day >= first - LONGEST,
            DemoEvent.first_day <= last,
        )
        .order_by(DemoEvent.id)
    )
    return [(r.calendar_id, _view(r)) for r in rows]


def _first_day(body: dict[str, Any]) -> date:
    return date.fromisoformat((body["start"].get("date") or body["start"]["dateTime"])[:10])


def build(user: User, calendar_id: str, body: dict[str, Any]) -> DemoEvent:
    return DemoEvent(
        user_id=user.id,
        calendar_id=calendar_id if calendar_id in NAMES else PERSONAL,
        first_day=_first_day(body),
        item=body,
    )


def create(
    db: DbSession, user: User, calendar_id: str, body: dict[str, Any]
) -> tuple[str, dict[str, Any]]:
    row = build(user, calendar_id, body)
    db.add(row)
    db.commit()
    return row.calendar_id, _view(row)


def update(
    db: DbSession, user: User, event_id: str, body: dict[str, Any]
) -> tuple[str, dict[str, Any]] | None:
    row = _row(db, user, event_id)
    if row is None:
        return None
    row.item, row.first_day = {**row.item, **body}, _first_day(body)
    db.commit()
    return row.calendar_id, _view(row)


def remove(db: DbSession, user: User, event_id: str) -> None:
    if event_id.isdigit() and len(event_id) <= 9:
        db.execute(
            delete(DemoEvent).where(DemoEvent.id == int(event_id), DemoEvent.user_id == user.id)
        )
        db.commit()
