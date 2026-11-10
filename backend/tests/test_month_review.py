from datetime import UTC, date, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.config import get_settings
from app.models import BudgetPlan, Category, Notification, NotificationType, User
from app.services import agent, budget_plans, money, month_review, push
from tests.test_pace import BUDGETS, IL, Sent, setup, spend


@pytest.fixture
def pushes(monkeypatch: pytest.MonkeyPatch) -> Sent:
    sent = Sent()
    monkeypatch.setattr(push, "_send_one", sent)
    monkeypatch.setattr(get_settings(), "vapid_public_key", "pub")
    monkeypatch.setattr(get_settings(), "vapid_private_key", "priv")
    return sent


def when(month: int, day: int, hour: int = 12) -> datetime:
    return datetime(2026, month, day, hour, 0, tzinfo=IL).astimezone(UTC)


def _ids(db: Any, user: User) -> dict[str, int]:
    return {c.name: c.id for c in db.scalars(select(Category).where(Category.user_id == user.id))}


def log(db: Any, user: User, category: str, text: str, at: datetime) -> None:
    e = spend(db, user, text, at)
    e.category_id = _ids(db, user)[category]
    db.commit()


def test_this_month_against_the_usual_by_the_same_day(db: Any) -> None:
    user, _ = setup(db, budgets=BUDGETS)
    # August, September and October: by the 10th, eating out was 300, 200 and 100.
    for month, amount in ((8, 300), (9, 200), (10, 100)):
        log(db, user, "Eating out", f"wolt {amount}", when(month, 2))
        log(db, user, "Groceries", "shufersal 500", when(month, 20))  # after the 10th
    log(db, user, "Eating out", "wolt 450", when(11, 3))
    log(db, user, "Groceries", "shufersal 80", when(11, 9))

    c = month_review.compare(db, user, date(2026, 11, 10))
    assert (c.day, c.months) == (10, 3)
    assert c.spent == 53000 and c.usual == 20000
    rows = {r.name: r for r in c.categories}
    assert rows["Eating out"].spent == 45000 and rows["Eating out"].usual == 20000
    assert rows["Groceries"].spent == 8000 and rows["Groceries"].usual == 0
    assert "Shopping" not in rows  # nothing then or now
    assert c.categories[0].name == "Eating out"  # the biggest first


def test_a_month_that_started_without_data_isnt_the_usual(db: Any) -> None:
    user, _ = setup(db, budgets=BUDGETS)
    log(db, user, "Eating out", "wolt 100", when(10, 20))  # Vie started mid-October
    log(db, user, "Eating out", "wolt 50", when(11, 2))
    c = month_review.compare(db, user, date(2026, 11, 10))
    assert c.months == 0 and c.usual is None
    assert c.categories[0].usual is None


def _october(db: Any, user: User) -> None:
    for day in (1, 4, 8, 15):
        log(db, user, "Eating out", "wolt 150", when(10, day))
    log(db, user, "Groceries", "shufersal 700", when(10, 5))
    log(db, user, "Coffee and cafés", "aroma 20", when(10, 6, hour=23))
    log(db, user, "Eating out", "wolt 80", when(9, 2))  # September, for "the month before"


def test_the_month_is_kept_with_the_budgets_it_had(db: Any) -> None:
    user, _ = setup(db, budgets=BUDGETS)
    _october(db, user)
    # A plan for November lowers eating out; it switches in on November 1.
    db.add(
        BudgetPlan(
            user_id=user.id,
            cycle_start=date(2026, 11, 1),
            category_id=_ids(db, user)["Eating out"],
            amount=10000,
        )
    )
    db.commit()
    budget_plans.roll_over(db, user, date(2026, 11, 1))
    assert db.get(Category, _ids(db, user)["Eating out"]).monthly_budget == 10000

    r = month_review.review(db, user, date(2026, 10, 1), write=False)
    assert r is not None
    assert r.spent == 4 * 15000 + 70000 + 2000
    assert r.budget == sum(BUDGETS.values())  # October's budgets, not November's
    facts = month_review.month_facts(
        db, user, month_review.cycles.Cycle(date(2026, 10, 1), date(2026, 11, 1))
    )
    assert facts is not None
    text = month_review.facts_text(facts)
    assert "Spent: ₪1,320" in text
    assert "The month before: ₪80 (₪1,240 more than it)." in text
    assert "Wolt ₪600 (4 times)" in text
    assert "Spent between 10 PM and 5 AM: ₪20." in text


def test_a_quiet_month_has_no_review(db: Any) -> None:
    user, _ = setup(db, budgets=BUDGETS)
    log(db, user, "Eating out", "wolt 150", when(10, 3))
    month_review.close_previous(db, user, date(2026, 11, 2))
    assert month_review.review(db, user, date(2026, 10, 1)) is None


def test_the_review_goes_out_once_on_the_new_month(
    db: Any, pushes: Sent, monkeypatch: pytest.MonkeyPatch
) -> None:
    user, _ = setup(db, budgets=BUDGETS)
    push.subscribe(db, user, "https://push.test/eva", "k", "a", None)
    _october(db, user)
    seen: list[str] = []

    def fake_send(model: str, system: str, content: str, max_tokens: int, schema: Any) -> Any:
        seen.append(content)
        return agent.Reply("You spent ₪1,320 of ₪2,850. Eating out led.", "end_turn", 400, 30)

    monkeypatch.setattr(agent, "_send", fake_send)
    monkeypatch.setattr(get_settings(), "anthropic_api_key", "test")

    assert month_review.run(db, when(11, 1, hour=7)) == 0  # too early in the day
    assert month_review.run(db, when(11, 1, hour=10)) == 1
    assert month_review.run(db, when(11, 1, hour=11)) == 0
    assert month_review.run(db, when(11, 2, hour=10)) == 0
    assert len(seen) == 1 and "Spent: ₪1,320 of a ₪2,850 budget" in seen[0]
    n = db.scalar(select(Notification))
    assert n.type == NotificationType.month_review
    assert n.title == "Your October in money"
    assert n.body == "You spent ₪1,320 of ₪2,850. Eating out led."
    assert n.deep_link == "/money/history"
    assert len(pushes.payloads) == 1
    # Kept: asking again doesn't call Claude.
    assert month_review.review(db, user, date(2026, 10, 1)).text == n.body  # type: ignore[union-attr]
    assert len(seen) == 1


def test_switched_off_means_no_review(db: Any, pushes: Sent) -> None:
    user, headers = setup(db, budgets=BUDGETS)
    _october(db, user)
    settings = month_review.user_settings.get_for_user(db, user)
    settings.smart_month_review = False
    db.commit()
    assert month_review.run(db, when(11, 1, hour=10)) == 0


def test_without_claude_the_review_is_plain_numbers(db: Any, pushes: Sent) -> None:
    user, _ = setup(db, budgets=BUDGETS)
    _october(db, user)
    assert month_review.run(db, when(11, 1, hour=10)) == 1
    assert db.scalar(select(Notification.body)) == "You spent ₪1,320 of your ₪2,850 budget."


def test_compare_and_history_are_per_user(client: TestClient, db: Any) -> None:
    eva, eva_headers = setup(db, budgets=BUDGETS)
    _, noa_headers = setup(db, "noa@example.com")
    today = money.local_today(eva)
    for back in range(1, 70, 7):
        log(db, eva, "Eating out", "wolt 100", datetime.now(UTC) - timedelta(days=back))
    assert today  # the endpoints use the real today

    eva_view = client.get("/api/money/compare", headers=eva_headers).json()
    noa_view = client.get("/api/money/compare", headers=noa_headers).json()
    assert noa_view["spent"] == 0 and noa_view["categories"] == []
    assert noa_view["last_month"] is None
    assert eva_view["categories"]
    assert client.get("/api/money/history", headers=noa_headers).json()["months"] == []
    assert db.scalar(select(func.count()).select_from(Notification)) == 0
