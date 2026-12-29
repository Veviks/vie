"""Sit on it: say what you nearly bought, and Vie asks again tomorrow at 10 AM.

Nothing is spent or set aside until the user decides: let it go, put it on the wish list, or
buy it (which logs the expense).
"""

import logging
from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.orm import Session as DbSession

from app.models import NotificationType, Pause, User, WishItem
from app.services import cycles, money, notifications, pace, wishes
from app.services.money_format import clean_name, format_shekels, parse_quick_log

logger = logging.getLogger(__name__)

ASK_AT = time(10, 0)
CATCH_UP = timedelta(hours=6)  # if the server was down at 10
MAX_WAITING = 20


class NotFound(Exception):
    pass


class Invalid(ValueError):
    pass


@dataclass(frozen=True)
class PauseView:
    pause: Pause
    put_aside: int  # agorot already saved for it, when it's on the wish list too
    days_of_line: int | None  # what's still to pay, in days of the daily line


def _views(db: DbSession, user: User, rows: list[Pause]) -> list[PauseView]:
    if not rows:
        return []
    current = pace.compute(db, user)
    line = current.daily_line if current.has_budgets else 0
    saved = {
        name.lower(): amount
        for name, amount in db.execute(
            select(WishItem.name, WishItem.saved).where(
                WishItem.user_id == user.id, WishItem.bought_at.is_(None)
            )
        )
    }
    views = []
    for row in rows:
        aside = min(row.price, saved.get(row.name.lower(), 0))
        days = -(-(row.price - aside) // line) if line > 0 else None
        views.append(PauseView(row, aside, days))
    return views


def waiting(db: DbSession, user: User) -> list[PauseView]:
    rows = db.scalars(
        select(Pause)
        .where(Pause.user_id == user.id, Pause.status == "waiting")
        .order_by(Pause.created_at.desc(), Pause.id.desc())
    )
    return _views(db, user, list(rows))


def let_go_total(db: DbSession, user: User) -> int:
    """What this budget month didn't cost, because it waited a night."""
    window = cycles.current(db, user).window(user)
    return (
        db.scalar(
            select(func.sum(Pause.price)).where(
                Pause.user_id == user.id,
                Pause.status == "dropped",
                Pause.decided_at >= window.start,
                Pause.decided_at < window.end,
            )
        )
        or 0
    )


def get(db: DbSession, user: User, pause_id: int) -> Pause:
    row = db.scalar(select(Pause).where(Pause.id == pause_id, Pause.user_id == user.id))
    if row is None or row.status != "waiting":
        raise NotFound("You've already decided about that one.")
    return row


def view(db: DbSession, user: User, pause_id: int) -> PauseView:
    return _views(db, user, [get(db, user, pause_id)])[0]


def add(db: DbSession, user: User, text: str, now: datetime | None = None) -> PauseView:
    """'running shoes 480'. Raises ParseError when there's no name or no price."""
    parsed = parse_quick_log(text)
    if len(waiting(db, user)) >= MAX_WAITING:
        raise Invalid("That's a lot to sit on. Decide about one of them first.")
    zone = ZoneInfo(user.timezone)
    tomorrow = (now or datetime.now(UTC)).astimezone(zone).date() + timedelta(days=1)
    row = Pause(
        user_id=user.id,
        name=clean_name(parsed.description)[:80],
        price=parsed.amount,
        ask_at=datetime.combine(tomorrow, ASK_AT, zone).astimezone(UTC),
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    logger.info("User %s is sitting on %s", user.id, row.id)
    return _views(db, user, [row])[0]


def decide(db: DbSession, user: User, pause_id: int, choice: str) -> Pause:
    """drop (let it go), wish (keep wanting it, on the wish list) or buy (log it as spent)."""
    row = get(db, user, pause_id)
    wished = next(
        (v.item for v in wishes.wishes(db, user) if v.item.name.lower() == row.name.lower()), None
    )
    if choice == "wish":
        if wished is None:
            wishes.add(db, user, row.name, row.price)
        row.status = "wished"
    elif choice == "buy":
        if wished is not None:  # it leaves the wish list too, at the price they decided on
            wished.price = row.price
            row.expense_id = wishes.bought(db, user, wished.id).id
        else:
            whole, cents = divmod(row.price, 100)
            row.expense_id = money.log_expense(db, user, f"{row.name} {whole}.{cents:02d}").id
        row.status = "bought"
    elif choice == "drop":
        row.status = "dropped"
    else:
        raise Invalid("Let it go, keep it on your wish list, or buy it.")
    row.decided_at = datetime.now(UTC)
    db.commit()
    db.refresh(row)
    logger.info("User %s decided on %s: %s", user.id, row.id, row.status)
    return row


def send_due(db: DbSession, now: datetime | None = None) -> int:
    """Every minute: ask about the ones whose morning has come."""
    now = now or datetime.now(UTC)
    rows = db.execute(
        select(Pause, User)
        .join(User, User.id == Pause.user_id)
        .where(
            User.gets_jobs(),
            Pause.status == "waiting",
            Pause.ask_at <= now,
            Pause.ask_at > now - CATCH_UP,
        )
    ).all()
    sent = 0
    for row, user in rows:
        created = notifications.create(
            db,
            user,
            NotificationType.sit_on_it,
            title=f"{row.name}, {format_shekels(row.price)}",
            body="You slept on it. Do you still want it?",
            dedupe_key=f"pause:{row.id}",
            deep_link=f"/sit/{row.id}",
            scheduled_for=row.ask_at,
        )
        if created is not None:
            notifications.deliver(db, user, created, now)
            sent += 1
    if sent:
        logger.info("Asked about %s paused purchases", sent)
    return sent
