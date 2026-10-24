"""The wish list: things to buy, money put aside toward them, and 'Bought it' as an expense.

Numbers are computed here (code computes): how far along each item is, and what it means in
days of the user's daily line.
"""

import logging
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session as DbSession

from app.models import Expense, ExpenseSource, User, WishItem
from app.services import categorize, pace
from app.services.money import local_today
from app.services.money_format import MAX_AGOROT, clean_name

logger = logging.getLogger(__name__)

MAX_ITEMS = 30


class NotFound(Exception):
    pass


class Invalid(ValueError):
    pass


@dataclass(frozen=True)
class WishView:
    item: WishItem
    left: int  # agorot still to put aside
    percent: int  # 0-100
    days_of_line: int | None  # the price in days of today's daily line, when there are budgets


def _clean(name: str, price: int, link: str | None) -> tuple[str, int, str | None]:
    name = " ".join(name.split())[:80]
    if not name:
        raise Invalid("Name the thing you want.")
    if not 0 < price <= MAX_AGOROT:
        raise Invalid("Give it a price, like 450.")
    link = (link or "").strip() or None
    if link and not link.startswith(("http://", "https://")):
        link = "https://" + link
    return name, price, link


def _view(item: WishItem, daily_line: int) -> WishView:
    left = max(0, item.price - item.saved)
    percent = min(100, item.saved * 100 // item.price) if item.price else 0
    days = -(-item.price // daily_line) if daily_line > 0 else None  # rounded up
    return WishView(item, left, percent, days)


def wishes(db: DbSession, user: User) -> list[WishView]:
    items = db.scalars(
        select(WishItem)
        .where(WishItem.user_id == user.id, WishItem.bought_at.is_(None))
        .order_by(WishItem.sort_order, WishItem.id)
    ).all()
    current = pace.compute(db, user, local_today(user))
    line = current.daily_line if current.has_budgets else 0
    return [_view(i, line) for i in items]


def get(db: DbSession, user: User, item_id: int) -> WishItem:
    item = db.scalar(select(WishItem).where(WishItem.id == item_id, WishItem.user_id == user.id))
    if item is None or item.bought_at is not None:
        raise NotFound("That wish isn't on your list.")
    return item


def add(db: DbSession, user: User, name: str, price: int, link: str | None = None) -> WishItem:
    count = db.scalar(
        select(func.count())
        .select_from(WishItem)
        .where(WishItem.user_id == user.id, WishItem.bought_at.is_(None))
    )
    if (count or 0) >= MAX_ITEMS:
        raise Invalid(f"That's {MAX_ITEMS} wishes. Buy or remove one first.")
    name, price, link = _clean(name, price, link)
    last = db.scalar(select(func.max(WishItem.sort_order)).where(WishItem.user_id == user.id))
    item = WishItem(user_id=user.id, name=name, price=price, link=link, sort_order=(last or 0) + 1)
    db.add(item)
    db.commit()
    db.refresh(item)
    logger.info("User %s added wish %s", user.id, item.id)
    return item


def update(
    db: DbSession, user: User, item_id: int, name: str, price: int, link: str | None
) -> WishItem:
    item = get(db, user, item_id)
    item.name, item.price, item.link = _clean(name, price, link)
    item.saved = min(item.saved, item.price)
    db.commit()
    db.refresh(item)
    return item


def put_aside(db: DbSession, user: User, item_id: int, amount: int) -> WishItem:
    """Add to (or, with a negative amount, take back from) what's put aside. Capped at the price."""
    item = get(db, user, item_id)
    if amount == 0 or abs(amount) > MAX_AGOROT:
        raise Invalid("Enter an amount, like 100.")
    item.saved = max(0, min(item.price, item.saved + amount))
    db.commit()
    db.refresh(item)
    return item


def bought(db: DbSession, user: User, item_id: int) -> Expense:
    """Log it as a real expense, at its price, and take it off the list."""
    item = get(db, user, item_id)
    guess = categorize.guess(db, user, item.name)
    expense = Expense(
        user_id=user.id,
        description=item.name,
        clean_name=guess.clean_name or clean_name(item.name),
        amount=item.price,
        category_id=guess.category.id if guess.category else None,
        category_confidence=guess.confidence,
        needs_review=guess.needs_review,
        occurred_at=datetime.now(UTC),
        source=ExpenseSource.quick_log,
    )
    db.add(expense)
    db.flush()
    item.bought_at = datetime.now(UTC)
    item.expense_id = expense.id
    db.commit()
    db.refresh(expense)
    logger.info("User %s bought wish %s as expense %s", user.id, item.id, expense.id)
    return expense


def remove(db: DbSession, user: User, item_id: int) -> None:
    db.delete(get(db, user, item_id))
    db.commit()
