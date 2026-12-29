"""The hours at night when this user tends to buy things, and what they've spent in them.

For the first three weeks it's the onboarding answer ("Late at night" -> from 10 PM). After that
it's learned: the window opens at the earliest night hour in which they bought something on at
least 3 different nights of the last 60 days, and always closes at 5 AM. Purchases they marked
"It was planned" don't count.
"""

from dataclasses import dataclass
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.orm import Session as DbSession

from app.models import Expense, Feedback, Notification, OnboardingState, User
from app.services import money, pace

NIGHT_HOURS = (22, 23, 0, 1, 2, 3, 4)
DEFAULT_START, END = time(22), time(5)
LEARN_AFTER_DAYS = 21
LOOKBACK_DAYS = 60
MIN_NIGHTS = 3
RECENT_DAYS = 30  # "₪410 after 10 PM in the last 30 days"
ANSWER = "Late at night"  # the onboarding option (questionnaire.impulse_triggers)


@dataclass(frozen=True)
class RiskyHours:
    start: time | None  # None: no risky hours (yet)
    learned: bool

    def include(self, at: time) -> bool:
        if self.start is None:
            return False
        if self.start < END:  # opens after midnight
            return self.start <= at < END
        return at >= self.start or at < END


@dataclass(frozen=True)
class LatePurchase:
    at: time
    since: time  # when the window opens
    count: int  # purchases in the window over the last 30 days, this one included
    total: int


def _answered_late(db: DbSession, user: User) -> bool:
    answers = db.scalar(select(OnboardingState.answers).where(OnboardingState.user_id == user.id))
    return ANSWER in ((answers or {}).get("impulse_triggers") or [])


def _unplanned(db: DbSession, user: User, now: datetime, days: int) -> list[Expense]:
    planned = pace.planned_expense_ids(db, user)
    window = money.Window(now - timedelta(days=days), now + timedelta(microseconds=1))
    return [e for e in money.list_expenses(db, user, window) if e.id not in planned]


def risky_hours(db: DbSession, user: User, now: datetime) -> RiskyHours:
    first = db.scalar(select(func.min(Expense.occurred_at)).where(Expense.user_id == user.id))
    days = (money.local_today(user, now) - money.local_today(user, first)).days if first else 0
    if days < LEARN_AFTER_DAYS:
        return RiskyHours(DEFAULT_START if _answered_late(db, user) else None, learned=False)

    tz = ZoneInfo(user.timezone)
    nights: dict[int, set[object]] = {h: set() for h in NIGHT_HOURS}
    for e in _unplanned(db, user, now, LOOKBACK_DAYS):
        local = e.occurred_at.astimezone(tz)
        if local.hour in nights:
            # 1 AM belongs to the night that began the day before.
            night = local.date() - timedelta(days=1 if local.hour < END.hour else 0)
            nights[local.hour].add(night)
    for hour in NIGHT_HOURS:
        if len(nights[hour]) >= MIN_NIGHTS:
            return RiskyHours(time(hour), learned=True)
    return RiskyHours(None, learned=True)


def _planned_before(db: DbSession, user: User, name: str) -> bool:
    """They already told Vie that this one, by name, is planned: don't nag about it again."""
    return (
        db.scalar(
            select(Notification.id)
            .join(Expense, Expense.id == Notification.expense_id)
            .where(
                Notification.user_id == user.id,
                Expense.user_id == user.id,
                Notification.feedback == Feedback.planned,
                func.lower(Expense.clean_name) == name.lower(),
            )
            .limit(1)
        )
        is not None
    )


def check(db: DbSession, user: User, expense: Expense) -> LatePurchase | None:
    """What to say about a purchase made in the user's risky hours; None if it wasn't one."""
    tz = ZoneInfo(user.timezone)
    at = expense.occurred_at.astimezone(tz).time()
    if END <= at < DEFAULT_START:
        return None
    hours = risky_hours(db, user, expense.occurred_at)
    if not hours.include(at) or _planned_before(db, user, expense.clean_name):
        return None
    assert hours.start is not None
    late = [
        e
        for e in _unplanned(db, user, expense.occurred_at, RECENT_DAYS)
        if hours.include(e.occurred_at.astimezone(tz).time())
    ]
    return LatePurchase(
        at=at, since=hours.start, count=len(late), total=sum(e.amount for e in late)
    )


def clock(at: time) -> str:
    """'11:40 PM', or '10 PM' on the hour."""
    return f"{at:%-I:%M %p}" if at.minute else f"{at:%-I %p}"
