"""Editing budgets, with tough-love pushback and (after three weeks) suggestions."""

import calendar
from dataclasses import dataclass
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app.models import Category, MoneyHarshness, User
from app.services import money, pace, user_settings
from app.services.money_format import format_shekels

SUGGEST_AFTER_DAYS = 21
SUGGEST_LOOKBACK_DAYS = 28


class NotFound(Exception):
    pass


@dataclass(frozen=True)
class BudgetRow:
    id: int
    name: str
    budget: int
    spent: int
    ahead: bool
    projection: int
    pushback: str | None  # shown if the user tries to raise an ahead-of-pace budget
    suggestion: int | None


def pushback_text(name: str, projection: int, budget: int, harshness: MoneyHarshness) -> str:
    need, keep = format_shekels(projection), format_shekels(budget)
    if harshness == MoneyHarshness.soft:
        return (
            f"At this pace {name.lower()} lands near {need}. A bigger budget is fine, "
            f"but a slower week might be enough. Keep {keep}?"
        )
    if harshness == MoneyHarshness.direct:
        return f"At your pace you'd need {need} here. Raising it hides the problem. Keep {keep}."
    return (
        f"At your pace you'd need {need} here. Raising the budget won't fix the habit. Keep {keep}."
    )


def _suggestions(db: DbSession, user: User) -> dict[int, int]:
    """Average monthly spend per category over the last four weeks, rounded to ₪50."""
    if pace.data_days(db, user) < SUGGEST_AFTER_DAYS:
        return {}
    today = money.local_today(user)
    window = money._local_window(user, today - timedelta(days=SUGGEST_LOOKBACK_DAYS), today)
    days_in_month = calendar.monthrange(today.year, today.month)[1]
    result = {}
    for category_id, spent in money.totals_by_category(db, user, window):
        if category_id is not None:
            monthly = spent * days_in_month // SUGGEST_LOOKBACK_DAYS
            result[category_id] = max(round(monthly / 5000) * 5000, 5000)
    return result


def rows(db: DbSession, user: User) -> list[BudgetRow]:
    current = pace.compute(db, user)
    harshness = user_settings.get_for_user(db, user).money_harshness
    suggestions = _suggestions(db, user)
    day = current.today.day
    return [
        BudgetRow(
            id=c.id,
            name=c.name,
            budget=c.budget,
            spent=c.spent,
            ahead=c.is_ahead(day),
            projection=c.projection,
            pushback=pushback_text(c.name, c.projection, c.budget, harshness)
            if c.is_ahead(day)
            else None,
            suggestion=suggestions.get(c.id),
        )
        for c in current.categories
    ]


def save(db: DbSession, user: User, budgets: dict[int, int]) -> None:
    categories = {
        c.id: c
        for c in db.scalars(
            select(Category).where(Category.user_id == user.id, Category.id.in_(budgets))
        )
    }
    missing = set(budgets) - set(categories)
    if missing:
        raise NotFound("One of those categories doesn't exist.")
    for category_id, amount in budgets.items():
        categories[category_id].monthly_budget = amount
    db.commit()
