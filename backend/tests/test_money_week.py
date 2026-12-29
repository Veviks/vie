from datetime import UTC, date, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.models import Category, Expense, Notification, NotificationType, User, WorkoutLog
from app.services import agent, money, money_week, prompts, user_settings
from tests.test_pace import BUDGETS, IL, setup, spend

SUNDAY = date(2026, 12, 20)  # the insight covers December 13 to 19
SEND_AT = datetime(2026, 12, 20, 8, 1, tzinfo=IL).astimezone(UTC)


def log(db: Any, user: User, text: str, category: str, day: date, hour: int = 12) -> Expense:
    e = spend(db, user, text, datetime(day.year, day.month, day.day, hour, tzinfo=IL))
    e.category_id = db.scalar(
        select(Category.id).where(Category.user_id == user.id, Category.name == category)
    )
    db.commit()
    return e


def a_month(db: Any, user: User) -> None:
    """Four ordinary weeks (₪200 each), then one with too much takeaway."""
    for back in range(1, 5):
        week = SUNDAY - timedelta(days=7 * (back + 1))
        log(db, user, "shufersal 150", "Groceries", week)
        log(db, user, "wolt 50", "Eating out", week + timedelta(days=2))
    log(db, user, "shufersal 150", "Groceries", date(2026, 12, 13))
    log(db, user, "wolt 120", "Eating out", date(2026, 12, 15))
    log(db, user, "wolt 90", "Eating out", date(2026, 12, 17), hour=23)
    log(db, user, "wolt 999", "Eating out", SUNDAY)  # this week, not last


@pytest.fixture
def asked(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    calls: list[dict[str, Any]] = []

    def ask(db: Any, user: User, job: str, **kw: Any) -> str | None:
        if job != "money_insight":
            return None  # sorting the test's expenses
        calls.append({"job": job, **kw})
        return "Wolt took ₪210.  Cook twice."

    monkeypatch.setattr(agent, "ask", ask)
    return calls


def test_the_facts(db: Any) -> None:
    user, _ = setup(db, budgets=BUDGETS)
    a_month(db, user)
    f = money_week.week_facts(db, user, SUNDAY)
    assert f is not None
    assert (f.start, f.last_day) == (date(2026, 12, 13), date(2026, 12, 19))
    assert (f.spent, f.usual, f.usual_weeks) == (36000, 20000, 4)
    assert [(c.name, c.spent, c.usual) for c in f.categories] == [
        ("Eating out", 21000, 5000),
        ("Groceries", 15000, 15000),
    ]
    assert f.top_place == ("Wolt", 21000, 2)
    assert f.biggest_day == ("Sunday", 15000)
    assert (f.no_spend_days, f.late_total, f.late_count) == (4, 9000, 1)
    text = money_week.facts_text(f)
    assert "₪360" in text and "₪160 more than usual" in text and "After 10 PM: ₪90 (once)" in text


def test_nothing_to_say_without_enough_data(db: Any) -> None:
    user, _ = setup(db)
    assert money_week.week_facts(db, user, SUNDAY) is None
    # Started on Tuesday: not a whole week.
    for day in (15, 16, 17):
        log(db, user, "wolt 50", "Eating out", date(2026, 12, day))
    assert money_week.week_facts(db, user, SUNDAY) is None


def test_the_first_whole_week_has_no_usual(db: Any) -> None:
    user, _ = setup(db)
    log(db, user, "wolt 50", "Eating out", date(2026, 12, 12))
    for day in (14, 15, 16):
        log(db, user, "wolt 50", "Eating out", date(2026, 12, day))
    f = money_week.week_facts(db, user, SUNDAY)
    assert f is not None and f.usual is None
    assert "usual" not in money_week.facts_text(f).replace("usual week):", "")
    assert money_week.template(f) == (
        "You spent ₪150 last week. Monday was the biggest day, with ₪50."
    )


def _habit(db: Any, user: User, on: int, off: int) -> None:
    for i in range(1, 29):
        day = SUNDAY - timedelta(days=i)
        moved = i % 3 == 0
        if moved:
            db.add(WorkoutLog(user_id=user.id, date=day, workout_type="Run"))
        log(db, user, f"wolt {on if moved else off}", "Eating out", day)


def test_workout_days_against_other_days(db: Any) -> None:
    user, _ = setup(db)
    _habit(db, user, on=30, off=80)
    log(db, user, "rent 4000", "Shopping", date(2026, 12, 14))  # one huge day changes nothing
    f = money_week.week_facts(db, user, SUNDAY)
    assert f is not None and (f.workout_day, f.other_day) == (3000, 8000)


def test_a_small_difference_isnt_a_pattern(db: Any) -> None:
    user, _ = setup(db)
    _habit(db, user, on=75, off=80)
    f = money_week.week_facts(db, user, SUNDAY)
    assert f is not None and f.workout_day is None
    assert "workout" not in money_week.facts_text(f)


def test_claude_is_asked_once_per_week_of_facts(db: Any, asked: list[dict[str, Any]]) -> None:
    user, _ = setup(db)
    a_month(db, user)
    for _ in range(2):
        week = money_week.last_week(db, user, SEND_AT)
        assert week is not None and week[1] == "Wolt took ₪210. Cook twice."
    assert len(asked) == 1 and asked[0]["job"] == "money_insight"
    harshness = user_settings.get_for_user(db, user).money_harshness.value
    assert prompts.HARSHNESS[harshness] in asked[0]["system"]
    # Correcting last week's expense changes the facts, so it's written again.
    log(db, user, "wolt 30", "Eating out", date(2026, 12, 18))
    money_week.last_week(db, user, SEND_AT)
    assert len(asked) == 2


def test_without_claude_the_template_isnt_kept(db: Any) -> None:
    user, _ = setup(db)
    a_month(db, user)
    week = money_week.last_week(db, user, SEND_AT)
    assert week is not None and week[1].startswith("You spent ₪360 last week, ₪160 more than")


def _sent(db: Any) -> int:
    return db.scalar(
        select(func.count())
        .select_from(Notification)
        .where(Notification.type == NotificationType.weekly_insight)
    )


def test_it_goes_out_once_on_sunday_morning(db: Any, asked: list[dict[str, Any]]) -> None:
    user, _ = setup(db)
    a_month(db, user)
    assert money_week.run(db, SEND_AT - timedelta(hours=1)) == 0  # 7 AM
    assert money_week.run(db, SEND_AT + timedelta(days=1)) == 0  # Monday
    assert not asked
    assert money_week.run(db, SEND_AT) == 1
    assert money_week.run(db, SEND_AT + timedelta(hours=1)) == 0
    assert _sent(db) == 1
    n = db.scalar(select(Notification))
    assert (n.title, n.deep_link) == ("Your week in money", "/money")


def test_the_switch_and_demos_are_left_out(db: Any, asked: list[dict[str, Any]]) -> None:
    off, _ = setup(db)
    a_month(db, off)
    user_settings.get_for_user(db, off).smart_weekly_insight = False
    demo, _ = setup(db, "x@demo.invalid")
    a_month(db, demo)
    demo.demo_expires_at = SEND_AT + timedelta(days=1)
    db.commit()
    assert money_week.run(db, SEND_AT) == 0 and not asked


def test_the_api_shows_only_your_own_week(client: TestClient, db: Any) -> None:
    eva, eva_headers = setup(db)
    _, noa_headers = setup(db, "noa@example.com")
    sunday = money_week.last_sunday(money.local_today(eva))
    log(db, eva, "wolt 10", "Eating out", sunday - timedelta(days=9))
    for days in (2, 3, 4):
        log(db, eva, "wolt 50", "Eating out", sunday - timedelta(days=days))
    body = client.get("/api/money/week", headers=eva_headers).json()
    assert body["spent"] == 15000 and body["text"]
    assert client.get("/api/money/week", headers=noa_headers).json() is None
    assert client.get("/api/money/week").status_code == 401
