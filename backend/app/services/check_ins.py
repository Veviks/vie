"""The good night check-in: how the day felt, one line about it, and tomorrow's one thing.

The words stay here: they're never sent to Claude and never logged.
"""

import logging
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app.models import CheckIn, User
from app.services import tasks

logger = logging.getLogger(__name__)

EVENING = 20  # Home offers it from 8 PM
NIGHT_ENDS = 5  # until 5 AM it's still the day before
NOTES = (
    "Heavy days count too.",
    "Some days are just days.",
    "Okay is a good place to land.",
    "A good one. Keep it.",
    "Keep this one.",
)
ORDINALS = ("", "", "Second", "Third", "Fourth", "Fifth", "Sixth", "Seventh")


def night_of(user: User, now: datetime | None = None) -> tuple[date, bool]:
    """The day a check-in is about, and whether it's evening enough to offer one."""
    local = (now or datetime.now(UTC)).astimezone(ZoneInfo(user.timezone))
    if local.hour < NIGHT_ENDS:
        return local.date() - timedelta(days=1), True
    return local.date(), local.hour >= EVENING


def on(db: DbSession, user: User, day: date) -> CheckIn | None:
    return db.scalar(select(CheckIn).where(CheckIn.user_id == user.id, CheckIn.date == day))


def recent(db: DbSession, user: User, limit: int = 14) -> list[CheckIn]:
    return list(
        db.scalars(
            select(CheckIn)
            .where(CheckIn.user_id == user.id)
            .order_by(CheckIn.date.desc())
            .limit(limit)
        )
    )


def notes(db: DbSession, user: User, day: date) -> list[str]:
    """What to say for each mood tonight. Good days in a row are counted."""
    moods = {c.date: c.mood for c in recent(db, user, 8)}
    run = 1
    while moods.get(day - timedelta(days=run), 0) >= 3:
        run += 1
    said = list(NOTES)
    if 2 <= run < len(ORDINALS):
        said[3] = f"{ORDINALS[run]} good day in a row."
    return said


def _plan_tomorrow(db: DbSession, user: User, row: CheckIn, text: str | None) -> None:
    """Keep the to-do in step with the check-in. One that's already ticked off is left alone."""
    task = None
    if row.task_id is not None:
        try:
            task = tasks.get(db, user, row.task_id)
        except tasks.NotFound:
            row.task_id = None
    if task is not None and task.done_at is None:
        if text is None:
            row.task_id = None
            db.flush()
            tasks.remove(db, user, task.id)
        elif text != task.text:
            tasks.update(db, user, task.id, text=text)
    elif text and task is None:
        row.task_id = tasks.add(db, user, text).id


def save(
    db: DbSession,
    user: User,
    mood: int,
    line: str | None,
    tomorrow: str | None,
    now: datetime | None = None,
) -> CheckIn:
    day, _ = night_of(user, now)
    row = on(db, user, day)
    if row is None:
        row = CheckIn(user_id=user.id, date=day, mood=mood)
        db.add(row)
    row.mood = mood
    row.line = " ".join((line or "").split())[:300] or None
    row.tomorrow = " ".join((tomorrow or "").split())[:200] or None
    db.flush()
    _plan_tomorrow(db, user, row, row.tomorrow)
    db.commit()
    db.refresh(row)
    logger.info("User %s checked in for the night", user.id)
    return row
