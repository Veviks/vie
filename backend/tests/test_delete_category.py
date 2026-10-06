from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.models import Category, CategoryRule, Expense, User
from app.services import cycles, history, money
from tests.conftest import make_user


def setup(db: Any, email: str = "eva@example.com") -> tuple[User, dict[str, str]]:
    user, headers = make_user(db, email, "Eva")
    money.seed_default_categories(db, user)
    return user, headers


def category(db: Any, user: User, name: str) -> Category:
    return db.scalar(select(Category).where(Category.user_id == user.id, Category.name == name))


def test_delete_moves_this_months_expenses_and_keeps_history(client: TestClient, db: Any) -> None:
    user, headers = setup(db)
    shopping = category(db, user, "Shopping")
    shopping.monthly_budget = 50000
    this_month = money.log_expense(db, user, "zara 200")
    last_month = money.log_expense(db, user, "zara 150")
    this_month.category_id = last_month.category_id = shopping.id
    last_month.occurred_at = datetime.combine(
        cycles.current(db, user).start - timedelta(days=3), datetime.min.time(), UTC
    )
    db.add(CategoryRule(user_id=user.id, pattern="zara", category_id=shopping.id))
    db.commit()

    response = client.delete(f"/api/categories/{shopping.id}", headers=headers)
    assert response.json() == {"moved": 1}

    db.expire_all()
    assert (this_month.category_id, this_month.needs_review) == (None, True)
    assert last_month.category_id == shopping.id  # past months keep their category
    assert db.scalar(select(CategoryRule)) is None
    names = [c["name"] for c in client.get("/api/categories", headers=headers).json()]
    assert "Shopping" not in names
    pace = client.get("/api/money/pace", headers=headers).json()
    assert pace["total_budget"] == 0
    assert pace["uncategorized"] == 20000  # still counted, waiting to be sorted
    past = history.months(db, user)[-1]
    assert any(c.name == "Shopping" for c in past.categories)


def test_adding_it_again_brings_it_back(client: TestClient, db: Any) -> None:
    user, headers = setup(db)
    shopping = category(db, user, "Shopping")
    client.delete(f"/api/categories/{shopping.id}", headers=headers)
    again = client.post("/api/categories", headers=headers, json={"name": "shopping"})
    assert again.status_code == 201
    assert again.json()["id"] == shopping.id


def test_deleting_twice_or_someone_elses_is_not_found(client: TestClient, db: Any) -> None:
    eva, eva_headers = setup(db)
    noa, noa_headers = setup(db, "noa@example.com")
    noa_coffee = category(db, noa, "Coffee and cafés")
    assert client.delete(f"/api/categories/{noa_coffee.id}", headers=eva_headers).status_code == 404
    assert "Coffee and cafés" in [
        c["name"] for c in client.get("/api/categories", headers=noa_headers).json()
    ]

    mine = category(db, eva, "Transport")
    assert client.delete(f"/api/categories/{mine.id}", headers=eva_headers).status_code == 200
    assert client.delete(f"/api/categories/{mine.id}", headers=eva_headers).status_code == 404


def test_deleted_category_is_not_offered_to_claude_or_name_matching(
    client: TestClient, db: Any
) -> None:
    user, headers = setup(db)
    client.delete(f"/api/categories/{category(db, user, 'Coffee and cafés').id}", headers=headers)
    body = client.post("/api/expenses/quick", headers=headers, json={"text": "coffee 18"}).json()
    assert body["category_id"] is None
    assert db.scalar(select(Expense.needs_review)) is True
