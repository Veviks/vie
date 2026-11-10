"""Budgets planned ahead for next month. They switch in on the day that month starts.

The plan is kept per category for the next cycle. Once a planned cycle has started (checked
whenever pace is computed, which every money screen and job does), its amounts become the
categories' budgets and the plan rows are removed.
"""

from dataclasses import dataclass
from datetime import date

from sqlalchemy import delete, select
from sqlalchemy.orm import Session as DbSession

from app.models import BudgetPlan, Category, User
from app.services import cycles, money, month_review


class NotFound(Exception):
    pass


def roll_over(db: DbSession, user: User, today: date | None = None) -> int:
    """Apply plans whose month has started. Returns how many budgets changed."""
    today = today or money.local_today(user)
    month_review.close_previous(db, user, today)  # first, with the budgets that month had
    start = cycles.current(db, user, today).start
    due = db.scalars(
        select(BudgetPlan)
        .where(BudgetPlan.user_id == user.id, BudgetPlan.cycle_start <= start)
        .order_by(BudgetPlan.cycle_start)
    ).all()
    if not due:
        return 0
    categories = {
        c.id: c
        for c in db.scalars(
            select(Category).where(
                Category.user_id == user.id,
                Category.id.in_({p.category_id for p in due}),
                Category.archived.is_(False),
            )
        )
    }
    changed = 0
    for plan in due:  # oldest first, so the latest plan wins
        if plan.category_id in categories:
            categories[plan.category_id].monthly_budget = plan.amount
            changed += 1
        db.delete(plan)
    db.commit()
    return changed


@dataclass(frozen=True)
class NextMonth:
    start: date
    last_day: date
    planned: dict[int, int]  # category id -> amount, only for categories in the plan


def next_month(db: DbSession, user: User) -> NextMonth:
    roll_over(db, user)
    current = cycles.current(db, user)
    nxt = current.shifted(1)
    rows = db.scalars(
        select(BudgetPlan).where(
            BudgetPlan.user_id == user.id, BudgetPlan.cycle_start > current.start
        )
    ).all()
    return NextMonth(nxt.start, nxt.last_day, {p.category_id: p.amount for p in rows})


def save_next(db: DbSession, user: User, amounts: dict[int, int]) -> None:
    """Replace the plan for next month."""
    owned = set(
        db.scalars(
            select(Category.id).where(
                Category.user_id == user.id,
                Category.id.in_(amounts),
                Category.archived.is_(False),
            )
        )
    )
    if set(amounts) - owned:
        raise NotFound("One of those categories doesn't exist.")
    clear_next(db, user, commit=False)
    start = cycles.current(db, user).shifted(1).start
    db.add_all(
        BudgetPlan(user_id=user.id, cycle_start=start, category_id=category_id, amount=amount)
        for category_id, amount in amounts.items()
    )
    db.commit()


def clear_next(db: DbSession, user: User, *, commit: bool = True) -> None:
    current = cycles.current(db, user).start
    db.execute(
        delete(BudgetPlan).where(BudgetPlan.user_id == user.id, BudgetPlan.cycle_start > current)
    )
    if commit:
        db.commit()


def planned_total(db: DbSession, user: User) -> int | None:
    """Next month's total budget if a plan exists: planned amounts, current ones elsewhere."""
    plan = next_month(db, user).planned
    if not plan:
        return None
    budgets = db.execute(
        select(Category.id, Category.monthly_budget).where(
            Category.user_id == user.id, Category.archived.is_(False)
        )
    ).all()
    return sum(plan.get(cid, amount) for cid, amount in budgets)
