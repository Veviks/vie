from datetime import UTC, date, datetime
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.models import Category, User
from app.schemas.user import SettingsUpdate
from app.services import cycles, history, money, pace, user_settings
from tests.conftest import make_user

IL = ZoneInfo("Asia/Jerusalem")


@pytest.mark.parametrize(
    ("day", "start_day", "start", "last"),
    [
        (date(2026, 10, 6), 10, date(2026, 9, 10), date(2026, 10, 9)),
        (date(2026, 10, 10), 10, date(2026, 10, 10), date(2026, 11, 9)),
        (date(2026, 10, 9), 10, date(2026, 9, 10), date(2026, 10, 9)),
        (date(2027, 1, 5), 10, date(2026, 12, 10), date(2027, 1, 9)),  # across the new year
        (date(2027, 2, 27), 28, date(2027, 1, 28), date(2027, 2, 27)),
        (date(2026, 10, 6), 1, date(2026, 10, 1), date(2026, 10, 31)),  # plain calendar month
    ],
)
def test_cycle_dates(day: date, start_day: int, start: date, last: date) -> None:
    cycle = cycles.containing(day, start_day)
    assert (cycle.start, cycle.last_day) == (start, last)


def test_cycle_counts() -> None:
    cycle = cycles.containing(date(2026, 10, 6), 10)  # Sep 10 - Oct 9
    assert cycle.days == 30
    assert cycle.day_index(date(2026, 10, 6)) == 27
    assert cycle.days_left(date(2026, 10, 6)) == 4  # Oct 6, 7, 8, 9
    assert cycle.shifted(-1).start == date(2026, 8, 10)


def at(y: int, m: int, d: int) -> datetime:
    return datetime(y, m, d, 12, tzinfo=IL).astimezone(UTC)


def setup(
    db: Any, start_day: int = 10, email: str = "eva@example.com"
) -> tuple[User, dict[str, str]]:
    user, headers = make_user(db, email, "Eva")
    money.seed_default_categories(db, user)
    user_settings.update_for_user(db, user, SettingsUpdate(budget_cycle_day=start_day))
    return user, headers


def spend(db: Any, user: User, text: str, when: datetime, category: str | None = None) -> None:
    e = money.log_expense(db, user, text)
    e.occurred_at = when
    if category:
        e.category_id = db.scalar(
            select(Category.id).where(Category.user_id == user.id, Category.name == category)
        )
    db.commit()


def test_pace_follows_the_cycle(db: Any) -> None:
    user, _ = setup(db)
    for c in db.scalars(select(Category).where(Category.user_id == user.id)):
        c.monthly_budget = 60000 if c.name == "Eating out" else 0
    db.commit()
    spend(db, user, "wolt 100", at(2026, 9, 9), "Eating out")  # previous cycle: not counted
    spend(db, user, "wolt 300", at(2026, 9, 12), "Eating out")
    spend(db, user, "pizza 90", at(2026, 10, 1), "Eating out")

    p = pace.compute(db, user, date(2026, 10, 6))
    assert (p.cycle.start, p.cycle.last_day) == (date(2026, 9, 10), date(2026, 10, 9))
    assert (p.day, p.days_left) == (27, 4)
    assert p.spent_month == 39000
    # (600 - 390) / 4 days left = ₪52.50 -> about ₪52 a day
    assert p.daily_line == 5200
    eating_out = next(c for c in p.categories if c.name == "Eating out")
    assert eating_out.projection == 39000 * 30 // 27 // 100 * 100


def test_same_point_last_cycle(db: Any) -> None:
    user, _ = setup(db)
    spend(db, user, "coffee 20", at(2026, 8, 12))  # day 3 of Aug 10 - Sep 9
    spend(db, user, "coffee 30", at(2026, 8, 20))  # day 11: after "the same point"
    spend(db, user, "coffee 50", at(2026, 9, 11))  # day 2 of the current cycle
    p = pace.compute(db, user, date(2026, 9, 14))  # day 5
    assert p.last_cycle_same_point == 2000


def test_no_comparison_without_history(db: Any) -> None:
    user, _ = setup(db)
    spend(db, user, "coffee 50", at(2026, 9, 11))
    assert pace.compute(db, user, date(2026, 9, 14)).last_cycle_same_point is None


def test_history_months_and_changes(db: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    user, _ = setup(db)
    monkeypatch.setattr(
        money,
        "local_today",
        lambda u, now=None: date(2026, 10, 6) if now is None else now.astimezone(IL).date(),
    )
    spend(db, user, "shufersal 400", at(2026, 8, 15), "Groceries")
    spend(db, user, "wolt 100", at(2026, 8, 20), "Eating out")
    spend(db, user, "shufersal 300", at(2026, 9, 15), "Groceries")
    spend(db, user, "zara 200", at(2026, 9, 20), "Shopping")

    months = history.months(db, user)
    assert [(m.cycle.start, m.current) for m in months] == [
        (date(2026, 9, 10), True),
        (date(2026, 8, 10), False),
    ]
    current, previous = months
    assert (previous.total, previous.change) == (50000, None)  # nothing before it to compare with
    lines = {c.name: (c.spent, c.change) for c in current.categories}
    assert current.total == 50000
    # Day 27 of the cycle vs the first 27 days of the previous one: both ₪500.
    assert current.change == 0
    assert lines == {
        "Groceries": (30000, -10000),
        "Shopping": (20000, 20000),
        "Eating out": (0, -10000),
    }


def test_cycle_day_setting_is_validated(client: TestClient, db: Any) -> None:
    _, headers = setup(db, start_day=1)
    assert (
        client.patch("/api/settings", headers=headers, json={"budget_cycle_day": 29}).status_code
        == 422
    )
    assert (
        client.patch("/api/settings", headers=headers, json={"budget_cycle_day": 10}).json()[
            "budget_cycle_day"
        ]
        == 10
    )


def test_api_shows_cycle_dates(client: TestClient, db: Any) -> None:
    user, headers = setup(db)
    body = client.get("/api/money/pace", headers=headers).json()
    today = money.local_today(user)
    cycle = cycles.containing(today, 10)
    assert (body["cycle_start"], body["cycle_end"]) == (
        cycle.start.isoformat(),
        cycle.last_day.isoformat(),
    )
    listing = client.get("/api/expenses", headers=headers).json()
    assert (listing["start"], listing["end"], listing["has_earlier"]) == (
        cycle.start.isoformat(),
        cycle.last_day.isoformat(),
        False,
    )


def test_history_is_per_user(client: TestClient, db: Any) -> None:
    eva, eva_headers = setup(db)
    noa, noa_headers = setup(db, email="noa@example.com")
    spend(db, noa, "zara 200", datetime.now(UTC))
    assert client.get("/api/money/history", headers=eva_headers).json()["months"] == []
    assert (
        client.get("/api/money/history", headers=noa_headers).json()["months"][0]["total"] == 20000
    )
