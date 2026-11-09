"""Editing budgets, with tough-love pushback and (after three weeks) suggestions."""

from dataclasses import dataclass
from datetime import timedelta

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session as DbSession

from app.models import BudgetPlan, Category, CategoryRule, Expense, MoneyHarshness, User
from app.services import cycles, money, pace, user_settings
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
    cycle_days = cycles.current(db, user, today).days
    result = {}
    for category_id, spent in money.totals_by_category(db, user, window):
        if category_id is not None:
            monthly = spent * cycle_days // SUGGEST_LOOKBACK_DAYS
            result[category_id] = max(round(monthly / 5000) * 5000, 5000)
    return result


def rows(db: DbSession, user: User) -> list[BudgetRow]:
    current = pace.compute(db, user)
    harshness = user_settings.get_for_user(db, user).money_harshness
    suggestions = _suggestions(db, user)
    day = current.day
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


def delete_category(db: DbSession, user: User, category_id: int) -> int:
    """Remove a category from budgets and sorting. Returns how many expenses moved.

    This month's expenses in it go to "Not sorted" (with the Check tag) so they still count
    and can be re-sorted. Past months keep the category, so their history stays true.
    It's archived rather than deleted: adding a category with the same name brings it back.
    """
    category = db.scalar(
        select(Category).where(
            Category.id == category_id, Category.user_id == user.id, Category.archived.is_(False)
        )
    )
    if category is None:
        raise NotFound("That category doesn't exist.")
    window = cycles.current(db, user).window(user)
    moved = db.execute(
        update(Expense)
        .where(
            Expense.user_id == user.id,
            Expense.category_id == category.id,
            Expense.occurred_at >= window.start,
        )
        .values(category_id=None, needs_review=True, category_confidence=0.0)
    ).rowcount
    db.execute(
        delete(CategoryRule).where(
            CategoryRule.user_id == user.id, CategoryRule.category_id == category.id
        )
    )
    db.execute(
        delete(BudgetPlan).where(
            BudgetPlan.user_id == user.id, BudgetPlan.category_id == category.id
        )
    )
    category.archived = True
    category.monthly_budget = 0
    db.commit()
    return moved
