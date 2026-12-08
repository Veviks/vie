"""Categories and expenses. Every query here filters on the current user's id."""

import logging
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session as DbSession

from app.models import Category, CategoryRule, Expense, ExpenseSource, User
from app.services import categorize
from app.services.money_format import clean_name, parse_quick_log

logger = logging.getLogger(__name__)

DEFAULT_CATEGORIES = ["Eating out", "Groceries", "Coffee and cafés", "Transport", "Shopping"]


class NotFound(Exception):
    pass


class Conflict(Exception):
    pass


# Categories


def list_categories(db: DbSession, user: User) -> list[Category]:
    return list(
        db.scalars(
            select(Category)
            .where(Category.user_id == user.id, Category.archived.is_(False))
            .order_by(Category.sort_order, Category.id)
        )
    )


def get_category(db: DbSession, user: User, category_id: int) -> Category:
    category = db.scalar(
        select(Category).where(Category.id == category_id, Category.user_id == user.id)
    )
    if category is None:
        raise NotFound("That category doesn't exist.")
    return category


def create_category(db: DbSession, user: User, name: str, monthly_budget: int = 0) -> Category:
    name = " ".join(name.split())
    exists = db.scalar(
        select(Category).where(
            Category.user_id == user.id, func.lower(Category.name) == name.lower()
        )
    )
    if exists and not exists.archived:
        raise Conflict(f'You already have "{exists.name}".')
    if exists:
        exists.archived = False
        db.commit()
        return exists
    next_order = db.scalar(
        select(func.coalesce(func.max(Category.sort_order), -1) + 1).where(
            Category.user_id == user.id
        )
    )
    category = Category(
        user_id=user.id, name=name, monthly_budget=monthly_budget, sort_order=next_order
    )
    db.add(category)
    db.commit()
    return category


def rename_category(db: DbSession, user: User, category_id: int, name: str) -> Category:
    """Expenses, rules, budgets and plans follow by id, so a rename changes nothing else."""
    category = get_category(db, user, category_id)
    if category.archived:
        raise NotFound("That category doesn't exist.")
    name = " ".join(name.split())
    clash = db.scalar(
        select(Category).where(
            Category.user_id == user.id,
            Category.id != category.id,
            Category.archived.is_(False),
            func.lower(Category.name) == name.lower(),
        )
    )
    if clash:
        raise Conflict(f'You already have "{clash.name}".')
    category.name = name
    db.commit()
    return category


def seed_default_categories(db: DbSession, user: User) -> list[Category]:
    """Give a user the starter categories, with no budgets yet. Skips ones they have."""
    have = {c.name.lower() for c in list_categories(db, user)}
    return [create_category(db, user, n) for n in DEFAULT_CATEGORIES if n.lower() not in have]


# Expenses


@dataclass(frozen=True)
class Window:
    start: datetime
    end: datetime


def local_today(user: User, now: datetime | None = None) -> date:
    return (now or datetime.now(UTC)).astimezone(ZoneInfo(user.timezone)).date()


def _local_window(user: User, first: date, last_exclusive: date) -> Window:
    tz = ZoneInfo(user.timezone)
    return Window(
        datetime.combine(first, time.min, tz).astimezone(UTC),
        datetime.combine(last_exclusive, time.min, tz).astimezone(UTC),
    )


def day_window(user: User, day: date) -> Window:
    return _local_window(user, day, day + timedelta(days=1))


def week_window(user: User, day: date) -> Window:
    # Weeks start on Sunday, as in Israel.
    start = day - timedelta(days=(day.weekday() + 1) % 7)
    return _local_window(user, start, start + timedelta(days=7))


def has_expenses_before(db: DbSession, user: User, moment: datetime) -> bool:
    return (
        db.scalar(
            select(Expense.id)
            .where(Expense.user_id == user.id, Expense.occurred_at < moment)
            .limit(1)
        )
        is not None
    )


def log_expense(db: DbSession, user: User, text: str) -> Expense:
    parsed = parse_quick_log(text)
    guess = categorize.guess(db, user, parsed.description)
    expense = Expense(
        user_id=user.id,
        description=parsed.description,
        clean_name=guess.clean_name or clean_name(parsed.description),
        amount=parsed.amount,
        category_id=guess.category.id if guess.category else None,
        category_confidence=guess.confidence,
        needs_review=guess.needs_review,
        occurred_at=datetime.now(UTC),
        source=ExpenseSource.quick_log,
    )
    db.add(expense)
    db.commit()
    db.refresh(expense)
    logger.info("User %s logged expense %s", user.id, expense.id)
    return expense


def get_expense(db: DbSession, user: User, expense_id: int) -> Expense:
    expense = db.scalar(select(Expense).where(Expense.id == expense_id, Expense.user_id == user.id))
    if expense is None:
        raise NotFound("That expense doesn't exist.")
    return expense


def list_expenses(
    db: DbSession,
    user: User,
    window: Window,
    *,
    search: str | None = None,
    category_id: int | None = None,
) -> list[Expense]:
    query = select(Expense).where(
        Expense.user_id == user.id,
        Expense.occurred_at >= window.start,
        Expense.occurred_at < window.end,
    )
    if category_id is not None:
        query = query.where(Expense.category_id == category_id)
    if search and search.strip():
        escaped = search.strip().replace("\\", "\\\\").replace("%", r"\%").replace("_", r"\_")
        pattern = f"%{escaped}%"
        query = query.where(
            or_(Expense.clean_name.ilike(pattern), Expense.description.ilike(pattern))
        )
    return list(db.scalars(query.order_by(Expense.occurred_at.desc(), Expense.id.desc())))


def total(db: DbSession, user: User, window: Window) -> int:
    return db.scalar(
        select(func.coalesce(func.sum(Expense.amount), 0)).where(
            Expense.user_id == user.id,
            Expense.occurred_at >= window.start,
            Expense.occurred_at < window.end,
        )
    )


def totals_by_category(db: DbSession, user: User, window: Window) -> list[tuple[int | None, int]]:
    rows = db.execute(
        select(Expense.category_id, func.sum(Expense.amount))
        .where(
            Expense.user_id == user.id,
            Expense.occurred_at >= window.start,
            Expense.occurred_at < window.end,
        )
        .group_by(Expense.category_id)
        .order_by(func.sum(Expense.amount).desc())
    ).all()
    return [(category_id, int(amount)) for category_id, amount in rows]


def update_expense(
    db: DbSession,
    user: User,
    expense_id: int,
    *,
    name: str | None = None,
    amount: int | None = None,
    category_id: int | None = None,
    always_sort_here: bool | None = None,
) -> Expense:
    expense = get_expense(db, user, expense_id)
    if name is not None:
        expense.clean_name = " ".join(name.split())
    if amount is not None:
        expense.amount = amount
    if category_id is not None:
        category = get_category(db, user, category_id)
        expense.category_id = category.id
        # The user chose it, so it's certain.
        expense.category_confidence = 1.0
        expense.needs_review = False
    expense.source = ExpenseSource.edit

    pattern = categorize.rule_pattern(expense.clean_name)
    rule = db.scalar(
        select(CategoryRule).where(CategoryRule.user_id == user.id, CategoryRule.pattern == pattern)
    )
    if always_sort_here and expense.category_id is not None:
        if rule is None:
            db.add(CategoryRule(user_id=user.id, pattern=pattern, category_id=expense.category_id))
        else:
            rule.category_id = expense.category_id
    elif always_sort_here is False and rule is not None:
        db.delete(rule)
    db.commit()
    db.refresh(expense)
    return expense


def delete_expense(db: DbSession, user: User, expense_id: int) -> None:
    db.delete(get_expense(db, user, expense_id))
    db.commit()


def has_rule(db: DbSession, user: User, name: str, category_id: int | None) -> bool:
    if category_id is None:
        return False
    return (
        db.scalar(
            select(CategoryRule.id).where(
                CategoryRule.user_id == user.id,
                CategoryRule.pattern == categorize.rule_pattern(name),
                CategoryRule.category_id == category_id,
            )
        )
        is not None
    )
