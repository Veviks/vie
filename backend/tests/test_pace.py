from datetime import UTC, date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.config import get_settings
from app.models import (
    Category,
    Expense,
    Feedback,
    MoneyHarshness,
    Notification,
    NotificationType,
    User,
)
from app.schemas.user import SettingsUpdate
from app.services import agent, ahead, money, notifications, pace, push, user_settings
from tests.conftest import make_user

IL = ZoneInfo("Asia/Jerusalem")


def at(day: int, hour: int = 12, month: int = 10) -> datetime:
    return datetime(2026, month, day, hour, 0, tzinfo=IL).astimezone(UTC)


def setup(
    db: Any, email: str = "eva@example.com", budgets: dict[str, int] | None = None
) -> tuple[User, dict[str, str]]:
    user, headers = make_user(db, email, "Eva")
    money.seed_default_categories(db, user)
    for c in db.scalars(select(Category).where(Category.user_id == user.id)):
        c.monthly_budget = (budgets or {}).get(c.name, 0)
    db.commit()
    return user, headers


def spend(db: Any, user: User, text: str, when: datetime) -> Expense:
    expense = money.log_expense(db, user, text)
    expense.occurred_at = when
    db.commit()
    return expense


BUDGETS = {
    "Eating out": 60000,
    "Groceries": 120000,
    "Coffee and cafés": 25000,
    "Transport": 30000,
    "Shopping": 50000,
}


def test_daily_line_and_month_numbers(db: Any) -> None:
    user, _ = setup(db, budgets=BUDGETS)  # ₪2,850 a month
    spend(db, user, "coffee 18", at(1))
    spend(db, user, "supermarket 232", at(5))
    spend(db, user, "coffee 40", at(10, 9))  # today

    p = pace.compute(db, user, date(2026, 10, 10))
    assert (p.total_budget, p.spent_month, p.spent_today, p.spent_before_today) == (
        285000,
        29000,
        4000,
        25000,
    )
    assert p.days_left == 22  # Oct 10 to Oct 31, including today
    # (2,850 - 250) / 22 = 118.18 -> about ₪118 a day
    assert p.daily_line == 11800
    assert p.today_left == 7800
    assert p.left == 256000
    assert p.week_budget == 285000 * 7 // 31 // 100 * 100


def test_daily_line_never_negative(db: Any) -> None:
    user, _ = setup(db, budgets={"Shopping": 10000})
    spend(db, user, "zara 320", at(2))
    assert pace.compute(db, user, date(2026, 10, 3)).daily_line == 0


def test_projection_and_ahead_of_pace_like_the_design(db: Any) -> None:
    user, _ = setup(db, budgets=BUDGETS)
    spend(db, user, "pizza with friends 260", at(2))
    eating_out = db.scalar(select(Category).where(Category.name == "Eating out"))
    db.scalar(select(Expense)).category_id = eating_out.id
    db.commit()

    p = pace.compute(db, user, date(2026, 10, 4))
    c = next(c for c in p.categories if c.name == "Eating out")
    assert (c.spent, c.projection) == (26000, 201500)  # ₪260 in 4 days -> ₪2,015 by month end
    assert c.is_ahead(4)
    assert [x.name for x in p.ordered()][0] == "Eating out"
    # Too early in the month to call it a trend:
    assert not pace.compute(db, user, date(2026, 10, 2)).ahead()


def test_no_budgets(db: Any) -> None:
    user, _ = setup(db)
    spend(db, user, "coffee 18", at(5))
    p = pace.compute(db, user, date(2026, 10, 5))
    assert not p.has_budgets
    assert p.ahead() == []


def test_budgets_api_saves_and_explains(client: TestClient, db: Any) -> None:
    user, headers = setup(db)
    rows = client.get("/api/budgets", headers=headers).json()
    assert rows["suggestions_after_days"] == 21
    ids = {r["name"]: r["id"] for r in rows["rows"]}

    saved = client.put(
        "/api/budgets",
        headers=headers,
        json={
            "budgets": [
                {"category_id": ids["Groceries"], "amount": "₪1,200"},
                {"category_id": ids["Shopping"], "amount": ""},
            ]
        },
    ).json()
    by_name = {r["name"]: r for r in saved["rows"]}
    assert (by_name["Groceries"]["budget"], by_name["Shopping"]["budget"]) == (120000, 0)
    assert all(r["suggestion"] is None for r in saved["rows"])  # not three weeks of data yet

    bad = client.put(
        "/api/budgets",
        headers=headers,
        json={"budgets": [{"category_id": ids["Groceries"], "amount": "lots"}]},
    )
    assert bad.status_code == 422


def test_pushback_for_an_ahead_category(client: TestClient, db: Any) -> None:
    user, headers = setup(db, budgets=BUDGETS)
    user_settings.update_for_user(db, user, SettingsUpdate(money_harshness=MoneyHarshness.brutal))
    today = money.local_today(user)
    if today.day < pace.AHEAD_FROM_DAY:
        pytest.skip("pushback needs day 3 of the month or later")
    spend(db, user, "wolt sushi 900", datetime.now(UTC) - timedelta(minutes=5))
    eating_out = db.scalar(
        select(Category).where(Category.name == "Eating out", Category.user_id == user.id)
    )
    db.scalar(select(Expense)).category_id = eating_out.id
    db.commit()

    row = next(
        r
        for r in client.get("/api/budgets", headers=headers).json()["rows"]
        if r["name"] == "Eating out"
    )
    assert row["ahead"] is True
    assert row["pushback"].startswith("At your pace you'd need ₪")
    assert row["pushback"].endswith("Keep ₪600.")


def test_suggestions_after_three_weeks(client: TestClient, db: Any) -> None:
    user, headers = setup(db)
    now = datetime.now(UTC)
    for days_ago in (25, 18, 11, 4):
        spend(db, user, "coffee 50", now - timedelta(days=days_ago))
    rows = client.get("/api/budgets", headers=headers).json()
    assert rows["data_days"] >= 21
    coffee = next(r for r in rows["rows"] if r["name"] == "Coffee and cafés")
    assert coffee["suggestion"] is not None and coffee["suggestion"] % 5000 == 0


def test_pace_endpoint(client: TestClient, db: Any) -> None:
    _, headers = setup(db, budgets=BUDGETS)
    body = client.get("/api/money/pace", headers=headers).json()
    assert body["has_budgets"] is True
    assert body["total_budget"] == 285000
    assert len(body["categories"]) == 5


# The evening ahead-of-pace check


class Sent:
    def __init__(self) -> None:
        self.payloads: list[str] = []

    def __call__(self, sub: Any, payload: str) -> None:
        self.payloads.append(payload)


@pytest.fixture
def pushes(monkeypatch: pytest.MonkeyPatch) -> Sent:
    sent = Sent()
    monkeypatch.setattr(push, "_send_one", sent)
    monkeypatch.setattr(get_settings(), "vapid_public_key", "pub")
    monkeypatch.setattr(get_settings(), "vapid_private_key", "priv")
    return sent


def eating_out_heavy(db: Any) -> User:
    user, _ = setup(db, budgets=BUDGETS)
    push.subscribe(db, user, "https://push.test/eva", "k", "a", None)
    eating_out = db.scalar(
        select(Category).where(Category.name == "Eating out", Category.user_id == user.id)
    )
    for day in (1, 2, 3):
        e = spend(db, user, "wolt 90", at(day))
        e.category_id = eating_out.id
    db.commit()
    return user


def test_ahead_alert_goes_out_at_8pm_once(db: Any, pushes: Sent) -> None:
    eating_out_heavy(db)
    assert ahead.run(db, at(4, hour=19)) == 0  # not the 8 PM hour yet
    assert ahead.run(db, at(4, hour=20)) == 1
    assert ahead.run(db, at(5, hour=20)) == 0  # quiet for a few days
    assert ahead.run(db, at(7, hour=20)) == 1  # three days later, still ahead
    n = db.scalar(select(Notification).where(Notification.type == NotificationType.ahead_of_pace))
    assert n.title == "₪270 on eating out. In 4 days."
    assert n.body == (
        "Your budget is ₪600 for the month. At this pace you'll reach ₪2,092. Ease off eating out."
    )
    assert len(pushes.payloads) == 2


def test_marking_an_ahead_alert_planned_silences_the_category(db: Any, pushes: Sent) -> None:
    user = eating_out_heavy(db)
    ahead.run(db, at(4, hour=20))
    alert = db.scalar(
        select(Notification).where(Notification.type == NotificationType.ahead_of_pace)
    )
    notifications.give_feedback(db, user, alert.id, Feedback.planned)
    assert ahead.run(db, at(8, hour=20)) == 0


def test_planned_purchases_dont_count_toward_the_alert(db: Any, pushes: Sent) -> None:
    user = eating_out_heavy(db)
    for e in db.scalars(select(Expense)):
        n = notifications.create(
            db,
            user,
            NotificationType.after_purchase,
            title="t",
            body="b",
            dedupe_key=f"after_purchase:{e.id}",
            expense_id=e.id,
            read=True,
        )
        notifications.give_feedback(db, user, n.id, Feedback.planned)  # type: ignore[union-attr]
    assert ahead.run(db, at(4, hour=20)) == 0


def test_switch_off_means_no_alert(db: Any, pushes: Sent) -> None:
    user = eating_out_heavy(db)
    user_settings.update_for_user(db, user, SettingsUpdate(smart_ahead_of_pace=False))
    assert ahead.run(db, at(4, hour=20)) == 0


def test_claude_writes_the_body_from_computed_numbers(
    db: Any, pushes: Sent, monkeypatch: pytest.MonkeyPatch
) -> None:
    eating_out_heavy(db)
    seen: list[str] = []

    def fake_send(
        model: str, system: str, content: str, max_tokens: int, schema: Any
    ) -> agent.Reply:
        seen.append(content)
        return agent.Reply("₪2,092 at this pace. Cook tonight.", "end_turn", 300, 20)

    monkeypatch.setattr(agent, "_send", fake_send)
    monkeypatch.setattr(get_settings(), "anthropic_api_key", "test")
    ahead.run(db, at(4, hour=20))
    assert "At this pace the month ends at: ₪2,092" in seen[0]
    assert db.scalar(select(Notification.body)) == "₪2,092 at this pace. Cook tonight."


def test_users_never_touch_each_others_budgets(client: TestClient, db: Any) -> None:
    _, eva = setup(db)
    _, noa = setup(db, "noa@example.com", budgets={"Shopping": 99900})
    noa_shopping = next(
        r["id"]
        for r in client.get("/api/budgets", headers=noa).json()["rows"]
        if r["name"] == "Shopping"
    )
    assert (
        client.put(
            "/api/budgets",
            headers=eva,
            json={"budgets": [{"category_id": noa_shopping, "amount": "1"}]},
        ).status_code
        == 404
    )
    assert client.get("/api/money/pace", headers=eva).json()["total_budget"] == 0
    assert client.get("/api/money/pace", headers=noa).json()["total_budget"] == 99900


def test_reaction_gets_the_daily_line(
    client: TestClient, db: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, headers = setup(db, budgets=BUDGETS)
    seen: list[str] = []

    def fake_send(
        model: str, system: str, content: str, max_tokens: int, schema: Any
    ) -> agent.Reply:
        seen.append(content)
        return agent.Reply("ok", "end_turn", 10, 5)

    monkeypatch.setattr(agent, "_send", fake_send)
    monkeypatch.setattr(get_settings(), "anthropic_api_key", "test")
    expense = client.post("/api/expenses/quick", headers=headers, json={"text": "zara 320"}).json()
    seen.clear()
    client.post(f"/api/expenses/{expense['id']}/reaction", headers=headers)
    assert "Today's daily line (what keeps the month on budget): ₪" in seen[0]
    assert "over today's line" in seen[0] or "left under today's line" in seen[0]
    assert "No budgets are set yet" not in seen[0]
