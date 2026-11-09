from datetime import date
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.models import BudgetPlan, Category
from app.services import budget_plans, cycles, pace
from tests.test_pace import BUDGETS, setup


def _ids(db: Any, user_id: int) -> dict[str, int]:
    return {c.name: c.id for c in db.scalars(select(Category).where(Category.user_id == user_id))}


def test_plan_next_month_and_it_switches_in_when_the_month_starts(
    client: TestClient, db: Any
) -> None:
    user, headers = setup(db, budgets=BUDGETS)
    ids = _ids(db, user.id)

    empty = client.get("/api/budgets/next", headers=headers).json()
    assert empty["planned"] is False
    assert all(r["planned"] is None for r in empty["rows"])
    nxt = cycles.current(db, user).shifted(1)
    assert empty["start"] == nxt.start.isoformat()
    assert client.get("/api/money/pace", headers=headers).json()["next_total"] is None

    saved = client.put(
        "/api/budgets/next",
        headers=headers,
        json={
            "budgets": [
                {"category_id": ids["Eating out"], "amount": "₪450"},
                {"category_id": ids["Shopping"], "amount": ""},
            ]
        },
    ).json()
    assert saved["planned"] is True
    rows = {r["name"]: r for r in saved["rows"]}
    assert rows["Eating out"]["planned"] == 45000
    assert rows["Eating out"]["budget"] == 60000  # this month is untouched
    assert rows["Shopping"]["planned"] == 0
    assert rows["Groceries"]["planned"] is None

    # Next month's total: planned where planned, today's budgets elsewhere.
    total = sum(BUDGETS.values()) - 60000 + 45000 - 50000
    assert client.get("/api/money/pace", headers=headers).json()["next_total"] == total
    assert pace.compute(db, user).total_budget == sum(BUDGETS.values())

    # The first day of next month: the plan becomes the budgets, and is gone.
    switched = pace.compute(db, user, nxt.start)
    assert switched.total_budget == total
    assert {c.name: c.budget for c in switched.categories}["Eating out"] == 45000
    assert db.scalar(select(func.count()).select_from(BudgetPlan)) == 0


def test_saving_again_replaces_the_plan_and_clear_removes_it(client: TestClient, db: Any) -> None:
    user, headers = setup(db, budgets=BUDGETS)
    ids = _ids(db, user.id)
    put = lambda amounts: client.put(  # noqa: E731
        "/api/budgets/next",
        headers=headers,
        json={"budgets": [{"category_id": ids[n], "amount": a} for n, a in amounts.items()]},
    )
    put({"Eating out": "450", "Groceries": "1,000"})
    rows = {r["name"]: r["planned"] for r in put({"Eating out": "500"}).json()["rows"]}
    assert rows["Eating out"] == 50000 and rows["Groceries"] is None

    cleared = client.delete("/api/budgets/next", headers=headers).json()
    assert cleared["planned"] is False
    assert db.scalar(select(func.count()).select_from(BudgetPlan)) == 0


def test_deleting_a_category_drops_it_from_the_plan(client: TestClient, db: Any) -> None:
    user, headers = setup(db, budgets=BUDGETS)
    ids = _ids(db, user.id)
    budget_plans.save_next(db, user, {ids["Shopping"]: 10000, ids["Transport"]: 20000})
    client.delete(f"/api/categories/{ids['Shopping']}", headers=headers)
    assert budget_plans.next_month(db, user).planned == {ids["Transport"]: 20000}


def test_a_user_cant_plan_someone_elses_categories(client: TestClient, db: Any) -> None:
    eva, _ = setup(db, budgets=BUDGETS)
    _, tahel = setup(db, "tahel@example.com")
    category_id = _ids(db, eva.id)["Groceries"]
    response = client.put(
        "/api/budgets/next",
        headers=tahel,
        json={"budgets": [{"category_id": category_id, "amount": "1"}]},
    )
    assert response.status_code == 404
    assert db.scalar(select(func.count()).select_from(BudgetPlan)) == 0
    assert client.get("/api/budgets/next", headers=tahel).json()["planned"] is False


def test_plans_only_switch_in_on_their_month(db: Any) -> None:
    user, _ = setup(db, budgets=BUDGETS)
    ids = _ids(db, user.id)
    current = cycles.current(db, user)
    budget_plans.save_next(db, user, {ids["Coffee and cafés"]: 0})
    assert budget_plans.roll_over(db, user, current.last_day) == 0
    assert budget_plans.roll_over(db, user, current.shifted(1).start) == 1
    assert budget_plans.roll_over(db, user, date.max.replace(year=9000)) == 0
