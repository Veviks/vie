"""The four friends on Home: how Money, Body, Mind and Love are doing right now.

Code decides the face. `level` runs from 0 (having a hard day) to 4 (delighted), and compares
what's done with what the hour, or the day of the week, would expect. Early in the day nobody
is behind.
"""

from dataclasses import dataclass
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session as DbSession

from app.models import User
from app.services import body, pace, small_things
from app.services.money_format import format_shekels

DEFAULT_WORKOUT_GOAL = 3  # what the face goes by when no weekly goal is set
DAY_STARTS, DAY_LENGTH = 8, 13  # 8 AM to 9 PM, the hours small things usually happen in


@dataclass(frozen=True)
class Friend:
    area: str
    percent: int  # 0-100
    level: int  # 0-4
    value: str  # "₪54", "2 of 4"
    label: str  # "left today", "this week"
    line: str  # what it says when today's pillars have nothing for it
    empty: bool = False  # nothing set up to follow yet


def level(done: float, expected: float, elapsed: float) -> int:
    """`done` and `expected` are shares of the whole (0-1); `elapsed` is how much time has gone."""
    if done >= 1:
        return 4
    if done <= 0:
        return 2 if elapsed < 0.25 else 1 if elapsed < 0.55 else 0
    ratio = done / max(0.15, expected)
    return 0 if ratio < 0.35 else 1 if ratio < 0.62 else 2 if ratio < 0.86 else 3


def _money(db: DbSession, user: User, local: datetime, day: float) -> Friend:
    now = pace.compute(db, user, local.date())
    if not now.has_budgets:
        return Friend(
            "money", 50, 3, format_shekels(now.spent_today), "spent today",
            "Set a budget, and I'll tell you how much a day is yours.", True,
        )  # fmt: skip
    left = now.today_left
    if left < 0:
        return Friend(
            "money", 0, 0 if left * 2 < -now.daily_line else 1, format_shekels(-left),
            "over today", "That's enough for today. Close the app with me.",
        )  # fmt: skip
    if now.daily_line == 0:  # the month's budget is used up, but nothing was spent today
        return Friend("money", 0, 1, "₪0", "left today", "Nothing extra until the month turns.")
    share = left / now.daily_line
    # An empty day so far is a full purse, and a full purse is only something to cheer at night.
    face = 3 if share >= 1 and day < 1 else level(share, 1 - 0.9 * day, day)
    return Friend(
        "money", round(share * 100), face, format_shekels(left), "left today",
        "What's left is yours. No need to use it.",
    )  # fmt: skip


def _body(db: DbSession, user: User, local: datetime) -> Friend:
    today = local.date()
    done = len(body.logs_between(db, user, body.monday_of(today), today))
    goal = body.weekly_goal(db, user)
    target = goal or DEFAULT_WORKOUT_GOAL
    week = today.weekday() / 7
    line = (
        "You did what you said you would. Rest is allowed."
        if done >= target
        else "Move a little today, any way you like."
    )
    return Friend(
        "body", min(100, round(done * 100 / target)), level(done / target, week, week),
        f"{done} of {goal}" if goal else str(done),
        "this week" if goal else "workout this week" if done == 1 else "workouts this week", line,
    )  # fmt: skip


def _small(db: DbSession, user: User, area: str, local: datetime, day: float) -> Friend:
    rows = small_things.things(db, user, area)
    if not rows:
        return Friend(
            area, 0, 2, "Add one", "small thing",
            "What helps your head? Give me one small thing."
            if area == "mind"
            else "Who do you want to be there for? Give me one name.",
            True,
        )  # fmt: skip
    finished = small_things.done_on(db, user, local.date())
    left = [t for t in rows if t.id not in finished]
    done = len(rows) - len(left)
    line = f"{left[0].name}. Shall we?" if left else (
        "Your head got what it needed today." if area == "mind"
        else "You were there for your people today."
    )  # fmt: skip
    return Friend(
        area, round(done * 100 / len(rows)), level(done / len(rows), day, day),
        f"{done} of {len(rows)}", "today", line,
    )  # fmt: skip


def friends(db: DbSession, user: User, now: datetime | None = None) -> list[Friend]:
    local = (now or datetime.now(UTC)).astimezone(ZoneInfo(user.timezone))
    hour = local.hour + local.minute / 60
    day = max(0.0, min(1.0, (hour - DAY_STARTS) / DAY_LENGTH))
    return [
        _money(db, user, local, day),
        _body(db, user, local),
        _small(db, user, "mind", local, day),
        _small(db, user, "love", local, day),
    ]
