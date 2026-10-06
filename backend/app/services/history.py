"""Past budget months, and how each compares with the one before. All numbers from code."""

from dataclasses import dataclass
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app.models import Category, Expense, User
from app.services import cycles, money

NOT_SORTED = "Not sorted"


@dataclass(frozen=True)
class CategoryLine:
    name: str
    spent: int
    change: int | None  # vs the previous month; None if there's nothing to compare with


@dataclass(frozen=True)
class MonthSummary:
    cycle: cycles.Cycle
    current: bool
    total: int
    change: int | None  # current month: vs the previous month at the same point
    categories: list[CategoryLine]


def _spent_by_category(db: DbSession, user: User, window: money.Window) -> dict[str, int]:
    names = {c.id: c.name for c in db.scalars(select(Category).where(Category.user_id == user.id))}
    totals: dict[str, int] = {}
    for category_id, amount in money.totals_by_category(db, user, window):
        name = names.get(category_id, NOT_SORTED) if category_id else NOT_SORTED
        totals[name] = totals.get(name, 0) + amount
    return totals


def months(db: DbSession, user: User, count: int = 6) -> list[MonthSummary]:
    """Newest first: this month so far, then complete past months that have any spending."""
    first = db.scalar(
        select(Expense.occurred_at)
        .where(Expense.user_id == user.id)
        .order_by(Expense.occurred_at)
        .limit(1)
    )
    if first is None:
        return []
    first_day = money.local_today(user, first)
    today = money.local_today(user)
    this = cycles.current(db, user, today)

    summaries = []
    for back in range(count):
        cycle = this.shifted(-back)
        if cycle.end <= first_day:
            break
        previous = cycle.shifted(-1)
        has_previous = previous.end > first_day
        if back == 0:
            # Compare like with like: the same number of days into the previous month.
            end = min(today + timedelta(days=1), cycle.end)
            window = money._local_window(user, cycle.start, end)
            same_day = previous.start + timedelta(days=(end - cycle.start).days)
            previous_window = money._local_window(user, previous.start, same_day)
        else:
            window = cycle.window(user)
            previous_window = previous.window(user)

        spent = _spent_by_category(db, user, window)
        before = _spent_by_category(db, user, previous_window) if has_previous else {}
        lines = [
            CategoryLine(name, amount, amount - before.get(name, 0) if has_previous else None)
            for name, amount in sorted(spent.items(), key=lambda kv: -kv[1])
        ]
        # Categories that had spending before but none now still count as a change.
        if has_previous:
            lines += [CategoryLine(n, 0, -a) for n, a in before.items() if n not in spent]
        total = sum(spent.values())
        summaries.append(
            MonthSummary(
                cycle=cycle,
                current=back == 0,
                total=total,
                change=total - sum(before.values()) if has_previous else None,
                categories=lines,
            )
        )
    return summaries
