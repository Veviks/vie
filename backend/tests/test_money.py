from datetime import UTC, datetime
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.models import Expense, User
from app.services import money
from tests.conftest import make_user


def setup_user(db: Any, email: str = "eva@example.com") -> tuple[User, dict[str, str]]:
    user, headers = make_user(db, email, "Eva")
    money.seed_default_categories(db, user)
    return user, headers


def category_id(client: TestClient, headers: dict[str, str], name: str) -> int:
    return next(
        c["id"] for c in client.get("/api/categories", headers=headers).json() if c["name"] == name
    )


def test_seeded_categories_have_no_budgets(client: TestClient, db: Any) -> None:
    _, headers = setup_user(db)
    categories = client.get("/api/categories", headers=headers).json()
    assert [c["name"] for c in categories] == money.DEFAULT_CATEGORIES
    assert all(c["monthly_budget"] == 0 for c in categories)


def test_seeding_twice_adds_nothing(db: Any) -> None:
    user, _ = setup_user(db)
    assert money.seed_default_categories(db, user) == []


def test_quick_log_sorts_by_category_name(client: TestClient, db: Any) -> None:
    _, headers = setup_user(db)
    response = client.post("/api/expenses/quick", headers=headers, json={"text": "coffee 18"})
    assert response.status_code == 201
    body = response.json()
    assert (body["name"], body["amount"], body["category_name"]) == (
        "Coffee",
        1800,
        "Coffee and cafés",
    )
    assert body["needs_review"] is False


def test_unknown_expense_gets_the_check_tag(client: TestClient, db: Any) -> None:
    _, headers = setup_user(db)
    body = client.post(
        "/api/expenses/quick", headers=headers, json={"text": "nail polish 40"}
    ).json()
    assert body["category_id"] is None
    assert body["needs_review"] is True


def test_bad_quick_log_explains_why(client: TestClient, db: Any) -> None:
    _, headers = setup_user(db)
    response = client.post("/api/expenses/quick", headers=headers, json={"text": "coffee"})
    assert response.status_code == 422
    assert response.json()["message"] == 'Add an amount, like "coffee 18".'


def test_always_sort_here_creates_a_rule_used_next_time(client: TestClient, db: Any) -> None:
    _, headers = setup_user(db)
    shopping = category_id(client, headers, "Shopping")
    expense = client.post(
        "/api/expenses/quick", headers=headers, json={"text": "nail polish 40"}
    ).json()

    edited = client.patch(
        f"/api/expenses/{expense['id']}",
        headers=headers,
        json={"category_id": shopping, "always_sort_here": True},
    ).json()
    assert edited["category_name"] == "Shopping"
    assert edited["needs_review"] is False
    assert edited["always_sort_here"] is True

    again = client.post(
        "/api/expenses/quick", headers=headers, json={"text": "Nail polish 35"}
    ).json()
    assert again["category_name"] == "Shopping"
    assert again["needs_review"] is False


def test_rules_win_over_category_names(client: TestClient, db: Any) -> None:
    _, headers = setup_user(db)
    groceries = category_id(client, headers, "Groceries")
    expense = client.post(
        "/api/expenses/quick", headers=headers, json={"text": "coffee beans 45"}
    ).json()
    client.patch(
        f"/api/expenses/{expense['id']}",
        headers=headers,
        json={"category_id": groceries, "always_sort_here": True},
    )
    again = client.post(
        "/api/expenses/quick", headers=headers, json={"text": "coffee beans 50"}
    ).json()
    assert again["category_name"] == "Groceries"


def test_edit_name_and_amount(client: TestClient, db: Any) -> None:
    _, headers = setup_user(db)
    expense = client.post("/api/expenses/quick", headers=headers, json={"text": "bus 6"}).json()
    edited = client.patch(
        f"/api/expenses/{expense['id']}",
        headers=headers,
        json={"name": "Bus to work", "amount": "₪5.90"},
    ).json()
    assert (edited["name"], edited["amount"]) == ("Bus to work", 590)

    bad = client.patch(f"/api/expenses/{expense['id']}", headers=headers, json={"amount": "lots"})
    assert bad.status_code == 422


def test_delete_expense(client: TestClient, db: Any) -> None:
    _, headers = setup_user(db)
    expense = client.post("/api/expenses/quick", headers=headers, json={"text": "bus 6"}).json()
    assert client.delete(f"/api/expenses/{expense['id']}", headers=headers).status_code == 204
    assert client.get("/api/expenses", headers=headers).json()["count"] == 0


def test_new_category_and_duplicates(client: TestClient, db: Any) -> None:
    _, headers = setup_user(db)
    created = client.post("/api/categories", headers=headers, json={"name": "Beauty"})
    assert created.status_code == 201
    duplicate = client.post("/api/categories", headers=headers, json={"name": "beauty"})
    assert duplicate.status_code == 409
    assert duplicate.json()["message"] == 'You already have "Beauty".'


def test_month_list_groups_by_local_day_with_search_and_filter(client: TestClient, db: Any) -> None:
    user, headers = setup_user(db)
    coffee = category_id(client, headers, "Coffee and cafés")
    # 22:30 UTC on Oct 1 is already Oct 2 in Israel.
    for text, when in (
        ("coffee 22", datetime(2026, 10, 1, 6, 0, tzinfo=UTC)),
        ("coffee 24", datetime(2026, 10, 1, 22, 30, tzinfo=UTC)),
        ("100%_sale 30", datetime(2026, 10, 2, 9, 0, tzinfo=UTC)),
    ):
        expense = money.log_expense(db, user, text)
        expense.occurred_at = when
    db.commit()

    # The data is in October 2026; find how many budget months back that is from today.
    today = money.local_today(user)
    off = (today.year * 12 + today.month) - (2026 * 12 + 10)
    month = client.get(f"/api/expenses?offset={off}", headers=headers).json()
    assert month["total"] == 7600
    assert month["count"] == 3
    assert [(d["date"], d["total"]) for d in month["days"]] == [
        ("2026-10-02", 5400),
        ("2026-10-01", 2200),
    ]

    only_coffee = client.get(
        f"/api/expenses?offset={off}&category_id={coffee}", headers=headers
    ).json()
    assert only_coffee["count"] == 2

    # % and _ are searched literally, not as wildcards.
    assert (
        client.get(f"/api/expenses?offset={off}&search=0%_s", headers=headers).json()["count"] == 1
    )
    assert (
        client.get(f"/api/expenses?offset={off}&search=COFFEE", headers=headers).json()["count"]
        == 2
    )
    assert client.get(f"/api/expenses?offset={off + 1}", headers=headers).json()["count"] == 0


def test_money_today(client: TestClient, db: Any) -> None:
    _, headers = setup_user(db)
    for text in ("coffee 18", "supermarket 54", "nail polish 40"):
        client.post("/api/expenses/quick", headers=headers, json={"text": text})
    today = client.get("/api/money/today", headers=headers).json()
    assert today["today_total"] == 11200
    assert today["week_total"] >= 11200
    assert [(c["name"], c["amount"]) for c in today["by_category"]] == [
        ("To sort", 5400 + 4000),
        ("Coffee and cafés", 1800),
    ]
    assert len(today["expenses"]) == 3


def test_amounts_are_stored_as_integer_agorot(client: TestClient, db: Any) -> None:
    _, headers = setup_user(db)
    client.post("/api/expenses/quick", headers=headers, json={"text": "coffee 18.50"})
    assert db.scalar(select(Expense.amount)) == 1850


def test_turning_always_sort_off_removes_the_rule(client: TestClient, db: Any) -> None:
    _, headers = setup_user(db)
    shopping = category_id(client, headers, "Shopping")
    expense = client.post(
        "/api/expenses/quick", headers=headers, json={"text": "lipstick 60"}
    ).json()
    url = f"/api/expenses/{expense['id']}"
    client.patch(url, headers=headers, json={"category_id": shopping, "always_sort_here": True})

    # An edit that doesn't mention the switch keeps the rule.
    assert (
        client.patch(url, headers=headers, json={"amount": "55"}).json()["always_sort_here"] is True
    )

    assert (
        client.patch(url, headers=headers, json={"always_sort_here": False}).json()[
            "always_sort_here"
        ]
        is False
    )
    again = client.post("/api/expenses/quick", headers=headers, json={"text": "lipstick 50"}).json()
    assert again["needs_review"] is True
