"""How this month compares with past months, and the review of each month once it ends.

Code computes every number; Claude only phrases the review. A month's facts are kept in
`insights` (kind "money_month", period = the cycle's first day) when the next month starts,
before planned budgets switch in, so the review compares with the budgets that month had.
"""

import hashlib
import logging
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app.models import Category, Expense, Insight, NotificationType, User, UserSettings
from app.services import agent, cycles, money, notifications, prompts, user_settings
from app.services.money_format import format_shekels

logger = logging.getLogger(__name__)

KIND = "money_month"
PAST_MONTHS = 3  # "your usual" is the average of up to this many past months
GRACE_DAYS = 7  # a month counts as past data if spending started within its first week
MIN_EXPENSES = 5  # fewer than this in a month, and there's nothing to review
SEND_FROM, SEND_UNTIL = time(9), time(21)
SEND_WITHIN_DAYS = 3  # the review goes out on one of the new month's first days
LATE_FROM, LATE_UNTIL = time(22), time(5)
NOT_SORTED = "Not sorted"
WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")


def _avg(total: int, months: int) -> int:
    """An average in whole shekels, so "usually ₪737" never shows agorot."""
    return round(total / months / 100) * 100


def _first_day(db: DbSession, user: User) -> date | None:
    first = db.scalar(
        select(Expense.occurred_at)
        .where(Expense.user_id == user.id)
        .order_by(Expense.occurred_at)
        .limit(1)
    )
    return money.local_today(user, first) if first else None


def _past_cycles(cycle: cycles.Cycle, first_day: date | None) -> list[cycles.Cycle]:
    """Up to PAST_MONTHS months before `cycle` that Vie has (nearly) whole data for."""
    if first_day is None:
        return []
    past = []
    for back in range(1, PAST_MONTHS + 1):
        c = cycle.shifted(-back)
        if first_day >= c.start + timedelta(days=GRACE_DAYS):
            break
        past.append(c)
    return past


def _by_category(db: DbSession, user: User, start: date, end: date) -> dict[int | None, int]:
    window = money._local_window(user, start, end)
    return dict(money.totals_by_category(db, user, window))


def _categories(db: DbSession, user: User) -> list[Category]:
    return list(
        db.scalars(
            select(Category)
            .where(Category.user_id == user.id, Category.archived.is_(False))
            .order_by(Category.sort_order, Category.id)
        )
    )


# This month against the usual


@dataclass(frozen=True)
class CategoryCompare:
    id: int | None  # None for spending that isn't sorted
    name: str
    spent: int
    usual: int | None  # average of past months by the same day; None without past months


@dataclass(frozen=True)
class Compare:
    day: int  # day of this month
    months: int  # past months in "usual"
    spent: int
    usual: int | None
    categories: list[CategoryCompare]


def compare(db: DbSession, user: User, today: date | None = None) -> Compare:
    today = today or money.local_today(user)
    cycle = cycles.current(db, user, today)
    day = cycle.day_index(today)
    now = _by_category(db, user, cycle.start, today + timedelta(days=1))
    past = [
        _by_category(db, user, c.start, c.start + timedelta(days=min(day, c.days)))
        for c in _past_cycles(cycle, _first_day(db, user))
    ]

    def usual(category_id: int | None) -> int | None:
        if not past:
            return None
        return _avg(sum(p.get(category_id, 0) for p in past), len(past))

    rows = [
        CategoryCompare(c.id, c.name, now.get(c.id, 0), usual(c.id)) for c in _categories(db, user)
    ]
    if now.get(None) or any(p.get(None) for p in past):
        rows.append(CategoryCompare(None, NOT_SORTED, now.get(None, 0), usual(None)))
    # Only what has spending now or usually does; the biggest first.
    rows = [r for r in rows if r.spent or r.usual]
    rows.sort(key=lambda r: -max(r.spent, r.usual or 0))
    return Compare(
        day=day,
        months=len(past),
        spent=sum(now.values()),
        usual=_avg(sum(sum(p.values()) for p in past), len(past)) if past else None,
        categories=rows,
    )


# The review of a month that ended


@dataclass(frozen=True)
class CategoryMonth:
    name: str
    spent: int
    budget: int
    previous: int | None  # the month before
    usual: int | None  # average of up to 3 months before


@dataclass(frozen=True)
class MonthFacts:
    start: date
    last_day: date
    spent: int
    budget: int
    previous: int | None
    usual: int | None
    usual_months: int
    expenses: int
    no_spend_days: int
    days: int
    top_places: list[tuple[str, int, int]]  # name, total, times
    busiest_weekday: tuple[str, int] | None  # name, total
    late_night: int  # spent 10 PM - 5 AM
    categories: list[CategoryMonth]


def month_facts(db: DbSession, user: User, cycle: cycles.Cycle) -> MonthFacts | None:
    """Computed from the expenses, with today's category budgets. None if too little was logged."""
    tz = ZoneInfo(user.timezone)
    expenses = money.list_expenses(db, user, cycle.window(user))
    if len(expenses) < MIN_EXPENSES:
        return None
    past = _past_cycles(cycle, _first_day(db, user))
    past_totals = [_by_category(db, user, c.start, c.end) for c in past]
    previous = past_totals[0] if past_totals else None

    spent: dict[int | None, int] = {}
    places: dict[str, list[int]] = {}
    weekdays = [0] * 7
    days_with_spending: set[date] = set()
    late = 0
    for e in expenses:
        spent[e.category_id] = spent.get(e.category_id, 0) + e.amount
        name = (e.clean_name or e.description).strip()
        places.setdefault(name.lower(), [0, 0])
        places[name.lower()][0] += e.amount
        places[name.lower()][1] += 1
        local = e.occurred_at.astimezone(tz)
        weekdays[local.weekday()] += e.amount
        days_with_spending.add(local.date())
        if local.time() >= LATE_FROM or local.time() < LATE_UNTIL:
            late += e.amount
    names = {e.clean_name.strip().lower(): e.clean_name.strip() for e in expenses if e.clean_name}

    def usual(category_id: int | None) -> int | None:
        if not past_totals:
            return None
        return _avg(sum(p.get(category_id, 0) for p in past_totals), len(past_totals))

    rows = [
        CategoryMonth(
            c.name,
            spent.get(c.id, 0),
            c.monthly_budget,
            previous.get(c.id, 0) if previous is not None else None,
            usual(c.id),
        )
        for c in _categories(db, user)
    ]
    if spent.get(None):
        rows.append(
            CategoryMonth(
                NOT_SORTED,
                spent[None],
                0,
                previous.get(None, 0) if previous is not None else None,
                usual(None),
            )
        )
    rows = [r for r in rows if r.spent or r.budget or r.previous]
    top = sorted(places.items(), key=lambda kv: -kv[1][0])[:3]
    busiest = max(range(7), key=lambda i: weekdays[i])
    return MonthFacts(
        start=cycle.start,
        last_day=cycle.last_day,
        spent=sum(spent.values()),
        budget=sum(r.budget for r in rows),
        previous=sum(previous.values()) if previous is not None else None,
        usual=(
            _avg(sum(sum(p.values()) for p in past_totals), len(past_totals))
            if past_totals
            else None
        ),
        usual_months=len(past_totals),
        expenses=len(expenses),
        no_spend_days=cycle.days - len(days_with_spending),
        days=cycle.days,
        top_places=[(names.get(k, k), v[0], v[1]) for k, v in top],
        busiest_weekday=(WEEKDAYS[busiest], weekdays[busiest]) if weekdays[busiest] else None,
        late_night=late,
        categories=rows,
    )


def _versus(amount: int, other: int, what: str) -> str:
    if amount == other:
        return f"the same as {what}"
    diff = format_shekels(abs(amount - other))
    return f"{diff} {'more' if amount > other else 'less'} than {what}"


def facts_text(f: MonthFacts) -> str:
    s = format_shekels
    lines = [f"The month: {f.start:%B %-d} to {f.last_day:%B %-d} ({f.days} days)."]
    total = f"Spent: {s(f.spent)}"
    if f.budget:
        total += f" of a {s(f.budget)} budget ({_versus(f.spent, f.budget, 'the budget')})"
    lines.append(total + ".")
    if f.previous is not None:
        lines.append(f"The month before: {s(f.previous)} ({_versus(f.spent, f.previous, 'it')}).")
    if f.usual is not None and f.usual_months > 1:
        lines.append(
            f"Their usual (average of the {f.usual_months} months before): {s(f.usual)} "
            f"({_versus(f.spent, f.usual, 'usual')})."
        )
    lines.append("By category (spent; budget; the month before; usual):")
    for c in f.categories:
        parts = [s(c.spent), f"budget {s(c.budget)}" if c.budget else "no budget"]
        if c.previous is not None:
            parts.append(f"month before {s(c.previous)}")
        if c.usual is not None and f.usual_months > 1:
            parts.append(f"usual {s(c.usual)}")
        lines.append(f"- {c.name}: " + "; ".join(parts))
    lines.append(
        f"Expenses logged: {f.expenses}. Days with no spending: {f.no_spend_days} of {f.days}."
    )
    if f.top_places:
        lines.append(
            "Where most of it went: "
            + ", ".join(
                f"{n} {s(t)} ({'once' if k == 1 else f'{k} times'})" for n, t, k in f.top_places
            )
            + "."
        )
    if f.busiest_weekday:
        name, amount = f.busiest_weekday
        lines.append(f"Biggest spending weekday: {name}s, {s(amount)} in all.")
    if f.late_night:
        lines.append(f"Spent between 10 PM and 5 AM: {s(f.late_night)}.")
    return "\n".join(lines)


def _row(db: DbSession, user: User, start: date) -> Insight | None:
    return db.scalar(
        select(Insight).where(
            Insight.user_id == user.id, Insight.kind == KIND, Insight.period == start.isoformat()
        )
    )


def close_previous(db: DbSession, user: User, today: date) -> None:
    """Keep last month's facts once a new month starts. Called before planned budgets switch in."""
    cycle = cycles.current(db, user, today).shifted(-1)
    if _row(db, user, cycle.start) is not None:
        return
    f = month_facts(db, user, cycle)
    data: dict[str, Any] = {"empty": True}
    if f:
        numbers = {"last_day": f.last_day.isoformat(), "spent": f.spent, "budget": f.budget}
        data = {"facts": facts_text(f), "numbers": numbers}
    db.add(
        Insight(
            user_id=user.id, kind=KIND, period=cycle.start.isoformat(), text="", key="", data=data
        )
    )
    db.commit()


@dataclass(frozen=True)
class Review:
    start: date
    last_day: date
    spent: int
    budget: int
    text: str | None


def review(db: DbSession, user: User, start: date, *, write: bool = True) -> Review | None:
    """The kept review of the month starting on `start`, phrased by Claude once (if `write`)."""
    row = _row(db, user, start)
    if row is None or "facts" not in row.data:
        return None
    numbers = row.data["numbers"]
    facts = row.data["facts"]
    key = hashlib.sha256(facts.encode()).hexdigest()
    if row.key != key and write:
        settings = user_settings.get_for_user(db, user)
        text = agent.ask(
            db,
            user,
            "money_insight",
            system=prompts.MONEY_MONTH.format(
                harshness=prompts.HARSHNESS[settings.money_harshness.value]
            ),
            content=facts,
            max_tokens=1500,
        )
        if text:
            row.text, row.key = " ".join(text.split()), key
            db.commit()
    return Review(
        start=start,
        last_day=date.fromisoformat(numbers["last_day"]),
        spent=numbers["spent"],
        budget=numbers["budget"],
        text=row.text or None,
    )


def last_review(db: DbSession, user: User) -> Review | None:
    """Last month's review, written now if it wasn't yet."""
    today = money.local_today(user)
    close_previous(db, user, today)
    return review(db, user, cycles.current(db, user, today).shifted(-1).start)


def kept_reviews(db: DbSession, user: User) -> dict[date, Review]:
    """Every review already written, for the past months screen. Never asks Claude."""
    rows = db.scalars(select(Insight).where(Insight.user_id == user.id, Insight.kind == KIND))
    reviews = {}
    for row in rows:
        r = review(db, user, date.fromisoformat(row.period), write=False)
        if r:
            reviews[r.start] = r
    return reviews


def _template(r: Review) -> str:
    if r.budget:
        return f"You spent {format_shekels(r.spent)} of your {format_shekels(r.budget)} budget."
    return f"You spent {format_shekels(r.spent)}."


def send_due(db: DbSession, user: User, now: datetime) -> bool:
    """On one of the new month's first days, during the day: last month's review."""
    local = now.astimezone(ZoneInfo(user.timezone))
    today = local.date()
    cycle = cycles.current(db, user, today)
    if cycle.day_index(today) > SEND_WITHIN_DAYS or not SEND_FROM <= local.time() < SEND_UNTIL:
        return False
    start = cycle.shifted(-1).start
    key = f"{KIND}:{start.isoformat()}"
    if notifications.exists(db, user, key):
        return False
    close_previous(db, user, today)
    r = review(db, user, start)
    if r is None:
        return False
    created = notifications.create(
        db,
        user,
        NotificationType.month_review,
        title=f"Your {start:%B} in money",
        body=r.text or _template(r),
        dedupe_key=key,
        deep_link="/money/history",
        scheduled_for=now,
    )
    if created is None:
        return False
    notifications.deliver(db, user, created, now)
    logger.info("Sent the month review to user %s", user.id)
    return True


def run(db: DbSession, now: datetime | None = None) -> int:
    """Hourly."""
    now = now or datetime.now(UTC)
    rows = db.execute(
        select(User)
        .join(UserSettings, UserSettings.user_id == User.id)
        .where(User.is_active.is_(True), UserSettings.smart_month_review.is_(True))
    ).scalars()
    sent = 0
    for user in rows:
        try:
            sent += send_due(db, user, now)
        except Exception:
            logger.exception("Month review failed for user %s", user.id)
            db.rollback()
    return sent
