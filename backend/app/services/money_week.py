"""The weekly money insight: last week (Sunday to Saturday) in numbers, and what stands out.

Code computes every number; Claude phrases them once (kept in `insights`, kind "money_week",
until the facts change). It goes out on Sunday at 8 AM and shows on Money all week.
"""

import hashlib
import logging
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from statistics import median
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app.models import Insight, NotificationType, User, UserSettings, WorkoutLog
from app.services import agent, money, notifications, pace, prompts, user_settings
from app.services.food_insights import WEEK_SEND_FROM, WEEK_SEND_UNTIL, last_sunday
from app.services.money_format import format_shekels
from app.services.month_review import (
    LATE_FROM,
    LATE_UNTIL,
    NOT_SORTED,
    WEEKDAYS,
    _avg,
    _by_category,
    _first_day,
    _versus,
)

logger = logging.getLogger(__name__)

KIND = "money_week"
PAST_WEEKS = 4  # "your usual week" is the average of up to this many
MIN_PAST_WEEKS = 2
MIN_EXPENSES = 3  # fewer than this, and the week has no pattern to speak of
HABIT_DAYS = 28  # for workout days against the other days
MIN_HABIT_DAYS = 5  # of each kind, before comparing them
MIN_HABIT_GAP = 2000  # agorot; a smaller difference is noise


@dataclass(frozen=True)
class CategoryWeek:
    name: str
    spent: int
    usual: int | None


@dataclass(frozen=True)
class WeekFacts:
    start: date
    last_day: date
    spent: int
    budget: int  # about a week's share of the month's budgets; 0 without budgets
    usual: int | None
    usual_weeks: int
    categories: list[CategoryWeek]
    top_place: tuple[str, int, int]  # name, total, times
    biggest_day: tuple[str, int]
    no_spend_days: int
    late_total: int  # spent 10 PM - 5 AM
    late_count: int
    # A typical (median) day's spending over the last 4 weeks, when they clearly differ.
    workout_day: int | None
    other_day: int | None


def _workout_days(
    db: DbSession, user: User, end: date, first_day: date
) -> tuple[int, int] | tuple[None, None]:
    """Typical spending on days with a workout and without. The median: rent day can't tilt it."""
    start = max(end - timedelta(days=HABIT_DAYS), first_day)
    spent = {start + timedelta(days=i): 0 for i in range((end - start).days)}
    for e in money.list_expenses(db, user, money._local_window(user, start, end)):
        spent[money.local_today(user, e.occurred_at)] += e.amount
    moved = set(
        db.scalars(
            select(WorkoutLog.date).where(
                WorkoutLog.user_id == user.id, WorkoutLog.date >= start, WorkoutLog.date < end
            )
        )
    )
    on = [amount for day, amount in spent.items() if day in moved]
    off = [amount for day, amount in spent.items() if day not in moved]
    if min(len(on), len(off)) < MIN_HABIT_DAYS:
        return None, None
    a, b = (round(median(x) / 100) * 100 for x in (on, off))
    if abs(a - b) < max(MIN_HABIT_GAP, max(a, b) // 4):
        return None, None
    return a, b


def week_facts(db: DbSession, user: User, sunday: date) -> WeekFacts | None:
    """The 7 days before `sunday`. None if too little was logged, or Vie started mid-week."""
    start = sunday - timedelta(days=7)
    first_day = _first_day(db, user)
    expenses = money.list_expenses(db, user, money._local_window(user, start, sunday))
    if first_day is None or first_day > start or len(expenses) < MIN_EXPENSES:
        return None

    past = []
    for back in range(1, PAST_WEEKS + 1):
        week = start - timedelta(days=7 * back)
        if first_day > week:
            break
        past.append(_by_category(db, user, week, week + timedelta(days=7)))
    if len(past) < MIN_PAST_WEEKS:
        past = []

    def usual(category_id: int | None) -> int | None:
        return _avg(sum(p.get(category_id, 0) for p in past), len(past)) if past else None

    tz = ZoneInfo(user.timezone)
    spent: dict[int | None, int] = {}
    days: dict[date, int] = {}
    places: dict[str, list[int]] = {}
    names: dict[str, str] = {}
    late = []
    for e in expenses:
        local = e.occurred_at.astimezone(tz)
        spent[e.category_id] = spent.get(e.category_id, 0) + e.amount
        days[local.date()] = days.get(local.date(), 0) + e.amount
        name = (e.clean_name or e.description).strip()
        names.setdefault(name.lower(), name)
        place = places.setdefault(name.lower(), [0, 0])
        place[0] += e.amount
        place[1] += 1
        if local.time() >= LATE_FROM or local.time() < LATE_UNTIL:
            late.append(e.amount)

    rows = [
        CategoryWeek(c.name, spent.get(c.id, 0), usual(c.id))
        for c in money.list_categories(db, user)
    ]
    if spent.get(None):
        rows.append(CategoryWeek(NOT_SORTED, spent[None], usual(None)))
    rows = sorted((r for r in rows if r.spent or r.usual), key=lambda r: -r.spent)
    # On a tie, the first by name and the earliest day: the same facts every time.
    top = max(sorted(places), key=lambda k: places[k][0])
    biggest = max(sorted(days), key=lambda d: days[d])
    workout_day, other_day = _workout_days(db, user, sunday, first_day)
    return WeekFacts(
        start=start,
        last_day=sunday - timedelta(days=1),
        spent=sum(spent.values()),
        budget=pace.compute(db, user).week_budget,
        usual=_avg(sum(sum(p.values()) for p in past), len(past)) if past else None,
        usual_weeks=len(past),
        categories=rows,
        top_place=(names[top], places[top][0], places[top][1]),
        biggest_day=(WEEKDAYS[biggest.weekday()], days[biggest]),
        no_spend_days=7 - len(days),
        late_total=sum(late),
        late_count=len(late),
        workout_day=workout_day,
        other_day=other_day,
    )


def _times(n: int) -> str:
    return "once" if n == 1 else f"{n} times"


def facts_text(f: WeekFacts) -> str:
    s = format_shekels
    lines = [f"The week: {f.start:%A, %B %-d} to {f.last_day:%A, %B %-d}."]
    lines.append(f"Spent: {s(f.spent)}.")
    if f.usual is not None:
        lines.append(
            f"Their usual week (average of the {f.usual_weeks} before): {s(f.usual)} "
            f"({_versus(f.spent, f.usual, 'usual')})."
        )
    if f.budget:
        lines.append(f"A week's share of the budget: about {s(f.budget)}.")
    lines.append("By category (spent; usual week):")
    for c in f.categories:
        usual = f"; usual {s(c.usual)}" if c.usual is not None else ""
        lines.append(f"- {c.name}: {s(c.spent)}{usual}")
    name, total, times = f.top_place
    lines.append(f"Where most of it went: {name}, {s(total)} ({_times(times)}).")
    day, amount = f.biggest_day
    lines.append(f"Biggest day: {day}, {s(amount)}. Days with no spending: {f.no_spend_days} of 7.")
    if f.late_count:
        lines.append(f"After 10 PM: {s(f.late_total)} ({_times(f.late_count)}).")
    if f.workout_day is not None and f.other_day is not None:
        lines.append(
            f"Over the last 4 weeks, a typical day with a workout: {s(f.workout_day)}. "
            f"A typical day without one: {s(f.other_day)}."
        )
    return "\n".join(lines)


def template(f: WeekFacts) -> str:
    text = f"You spent {format_shekels(f.spent)} last week"
    if f.usual is not None:
        text += f", {_versus(f.spent, f.usual, 'your usual')}"
    day, amount = f.biggest_day
    return f"{text}. {day} was the biggest day, with {format_shekels(amount)}."


def _phrase(db: DbSession, user: User, f: WeekFacts) -> str:
    """Claude's words for these facts, asked for once. The template if Claude can't."""
    facts = facts_text(f)
    settings = user_settings.get_for_user(db, user)
    harshness = settings.money_harshness.value
    key = hashlib.sha256(f"{harshness}\n{facts}".encode()).hexdigest()
    period = f.start.isoformat()
    row = db.scalar(
        select(Insight).where(
            Insight.user_id == user.id, Insight.kind == KIND, Insight.period == period
        )
    )
    if row is not None and row.key == key:
        return row.text
    text = agent.ask(
        db,
        user,
        "money_insight",
        system=prompts.MONEY_WEEK.format(harshness=prompts.HARSHNESS[harshness]),
        content=facts,
        max_tokens=1500,
    )
    if not text:
        return template(f)
    text = " ".join(text.split())
    if row is None:
        row = Insight(user_id=user.id, kind=KIND, period=period, text="", key="", data={})
        db.add(row)
    row.text, row.key = text, key
    db.commit()
    return text


def last_week(
    db: DbSession, user: User, now: datetime | None = None
) -> tuple[WeekFacts, str] | None:
    f = week_facts(db, user, last_sunday(money.local_today(user, now)))
    return (f, _phrase(db, user, f)) if f else None


def send_due(db: DbSession, user: User, now: datetime) -> bool:
    """Sunday morning: last week as a notification."""
    local = now.astimezone(ZoneInfo(user.timezone))
    if local.weekday() != 6 or not WEEK_SEND_FROM <= local.time() < WEEK_SEND_UNTIL:
        return False
    key = f"{KIND}:{local.date().isoformat()}"
    if notifications.exists(db, user, key):
        return False
    week = last_week(db, user, now)
    if week is None:
        return False
    created = notifications.create(
        db,
        user,
        NotificationType.weekly_insight,
        title=f"{format_shekels(week[0].spent)} last week",
        body=week[1],
        dedupe_key=key,
        deep_link="/money",
        scheduled_for=now,
    )
    if created is None:
        return False
    notifications.deliver(db, user, created, now)
    logger.info("Sent the weekly money insight to user %s", user.id)
    return True


def run(db: DbSession, now: datetime | None = None) -> int:
    """Hourly."""
    now = now or datetime.now(UTC)
    users = db.scalars(
        select(User)
        .join(UserSettings, UserSettings.user_id == User.id)
        .where(User.gets_jobs(), UserSettings.smart_weekly_insight.is_(True))
    ).all()
    sent = 0
    for user in users:
        try:
            sent += send_due(db, user, now)
        except Exception:
            logger.exception("Weekly money insight failed for user %s", user.id)
            db.rollback()
    return sent
