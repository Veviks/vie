"""Small things for Mind and Love: a short list the user picks, ticked off day by day."""

import logging
from datetime import date

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session as DbSession

from app.models import SmallThing, SmallThingLog, User
from app.services.money import local_today

logger = logging.getLogger(__name__)

AREAS = ("mind", "love")
MAX_PER_AREA = 6


class NotFound(Exception):
    pass


class Invalid(ValueError):
    pass


def things(db: DbSession, user: User, area: str | None = None) -> list[SmallThing]:
    query = select(SmallThing).where(SmallThing.user_id == user.id, SmallThing.archived.is_(False))
    if area:
        query = query.where(SmallThing.area == area)
    return list(db.scalars(query.order_by(SmallThing.sort_order, SmallThing.id)))


def done_on(db: DbSession, user: User, day: date) -> set[int]:
    return set(
        db.scalars(
            select(SmallThingLog.thing_id).where(
                SmallThingLog.user_id == user.id, SmallThingLog.date == day
            )
        )
    )


def get(db: DbSession, user: User, thing_id: int) -> SmallThing:
    row = db.scalar(
        select(SmallThing).where(
            SmallThing.id == thing_id,
            SmallThing.user_id == user.id,
            SmallThing.archived.is_(False),
        )
    )
    if row is None:
        raise NotFound("That isn't on your list.")
    return row


def add(db: DbSession, user: User, area: str, name: str) -> SmallThing:
    """Adding a name that's already there gives back the one that exists."""
    if area not in AREAS:
        raise Invalid("Small things are for Mind and Love.")
    name = " ".join(name.split())[:40]
    if not name:
        raise Invalid('Name it, like "20 pages" or "Call mom".')
    existing = things(db, user, area)
    for row in existing:
        if row.name.lower() == name.lower():
            return row
    if len(existing) >= MAX_PER_AREA:
        raise Invalid(f"That's {MAX_PER_AREA} already. Remove one first, small is the point.")
    last = db.scalar(select(func.max(SmallThing.sort_order)).where(SmallThing.user_id == user.id))
    row = SmallThing(user_id=user.id, area=area, name=name, sort_order=(last or 0) + 1)
    db.add(row)
    db.commit()
    db.refresh(row)
    logger.info("User %s added small thing %s", user.id, row.id)
    return row


def remove(db: DbSession, user: User, thing_id: int) -> None:
    """Off the list, but the days it was done stay in the year."""
    get(db, user, thing_id).archived = True
    db.commit()


def mark(db: DbSession, user: User, thing_id: int, done: bool, day: date | None = None) -> None:
    row = get(db, user, thing_id)
    day = day or local_today(user)
    if done:
        db.execute(
            insert(SmallThingLog)
            .values(user_id=user.id, thing_id=row.id, date=day)
            .on_conflict_do_nothing(index_elements=["thing_id", "date"])
        )
    else:
        db.execute(
            delete(SmallThingLog).where(
                SmallThingLog.user_id == user.id,
                SmallThingLog.thing_id == row.id,
                SmallThingLog.date == day,
            )
        )
    db.commit()
