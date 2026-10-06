"""Budgets and pace. Deterministic: code computes every number, Claude only phrases them.

All amounts are integer agorot. "Today" is the user's local day.
"""

import calendar
from dataclasses import dataclass
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app.models import Category, Expense, Feedback, Notification, NotificationType, User
from app.services import money

AHEAD_FROM_DAY = 3  # too noisy before that: one coffee on the 1st isn't a trend
AHEAD_MARGIN_PERCENT = 110  # projection must exceed the budget by more than 10%


def _whole_shekels(agorot: int) -> int:
    """Round down to a whole shekel, for 'about ₪82 a day'."""
    return max(agorot, 0) // 100 * 100


@dataclass(frozen=True)
class CategoryPace:
    id: int
    name: str
    sort_order: int
    budget: int
    spent: int
    projection: int  # where the month ends at this pace
    expected_by_now: int  # what an even pace would have spent by today

    @property
    def over(self) -> bool:
        return self.budget > 0 and self.spent > self.budget

    def is_ahead(self, day: int) -> bool:
        return (
            self.budget > 0
            and day >= AHEAD_FROM_DAY
            and self.projection * 100 > self.budget * AHEAD_MARGIN_PERCENT
        )


@dataclass(frozen=True)
class Pace:
    today: date
    days_in_month: int
    days_left: int  # including today
    total_budget: int
    spent_month: int
    spent_before_today: int
    spent_today: int
    spent_week: int
    uncategorized: int
    categories: list[CategoryPace]

    @property
    def has_budgets(self) -> bool:
        return self.total_budget > 0

    @property
    def left(self) -> int:
        return self.total_budget - self.spent_month

    @property
    def daily_line(self) -> int:
        """What's left per day from today on, fixed for the whole day."""
        return _whole_shekels((self.total_budget - self.spent_before_today) // self.days_left)

    @property
    def today_left(self) -> int:
        return self.daily_line - self.spent_today

    @property
    def week_budget(self) -> int:
        return _whole_shekels(self.total_budget * 7 // self.days_in_month)

    def ahead(self) -> list[CategoryPace]:
        return [c for c in self.categories if c.is_ahead(self.today.day)]

    def ordered(self) -> list[CategoryPace]:
        """Ahead-of-pace categories first, most over first; then the rest in the user's order."""
        day = self.today.day
        ahead = sorted(self.ahead(), key=lambda c: c.budget - c.projection)
        rest = [c for c in self.categories if not c.is_ahead(day)]
        return ahead + rest


def planned_expense_ids(db: DbSession, user: User) -> set[int]:
    """Purchases the user marked 'It was planned' on their after-purchase alert."""
    return set(
        db.scalars(
            select(Notification.expense_id).where(
                Notification.user_id == user.id,
                Notification.type == NotificationType.after_purchase,
                Notification.feedback == Feedback.planned,
                Notification.expense_id.is_not(None),
            )
        )
    )


def compute(
    db: DbSession, user: User, today: date | None = None, *, skip_planned: bool = False
) -> Pace:
    today = today or money.local_today(user)
    days_in_month = calendar.monthrange(today.year, today.month)[1]
    month = money.month_window(user, today.year, today.month)
    day = money.day_window(user, today)
    week = money.week_window(user, today)

    expenses = money.list_expenses(db, user, month)
    week_expenses = money.list_expenses(db, user, week)
    skip = planned_expense_ids(db, user) if skip_planned else set()

    def in_today(e: Expense) -> bool:
        return day.start <= e.occurred_at < day.end

    by_category: dict[int | None, int] = {}
    for e in expenses:
        if e.id not in skip:
            by_category[e.category_id] = by_category.get(e.category_id, 0) + e.amount

    categories = db.scalars(
        select(Category)
        .where(Category.user_id == user.id, Category.archived.is_(False))
        .order_by(Category.sort_order, Category.id)
    ).all()
    paces = []
    for c in categories:
        spent = by_category.get(c.id, 0)
        paces.append(
            CategoryPace(
                id=c.id,
                name=c.name,
                sort_order=c.sort_order,
                budget=c.monthly_budget,
                spent=spent,
                projection=_whole_shekels(spent * days_in_month // today.day),
                expected_by_now=c.monthly_budget * today.day // days_in_month,
            )
        )

    return Pace(
        today=today,
        days_in_month=days_in_month,
        days_left=days_in_month - today.day + 1,
        total_budget=sum(c.monthly_budget for c in categories),
        spent_month=sum(e.amount for e in expenses),
        spent_before_today=sum(e.amount for e in expenses if e.occurred_at < day.start),
        spent_today=sum(e.amount for e in expenses if in_today(e)),
        spent_week=sum(e.amount for e in week_expenses),
        uncategorized=by_category.get(None, 0),
        categories=paces,
    )


def data_days(db: DbSession, user: User) -> int:
    """How many days of real spending Vie has seen, for 'suggestions after three weeks'."""
    first = db.scalar(
        select(Expense.occurred_at)
        .where(Expense.user_id == user.id)
        .order_by(Expense.occurred_at)
        .limit(1)
    )
    if first is None:
        return 0
    return (money.local_today(user) - money.local_today(user, first)).days + 1
