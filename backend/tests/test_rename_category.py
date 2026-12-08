from typing import Any

from fastapi.testclient import TestClient

from app.models import Category
from app.services import money
from tests.conftest import make_user


def test_rename_keeps_everything_and_refuses_clashes(client: TestClient, db: Any) -> None:
    user, headers = make_user(db, "eva@example.com")
    food = money.create_category(db, user, "Food", 120000)
    money.create_category(db, user, "Fun")

    renamed = client.patch(
        f"/api/categories/{food.id}", headers=headers, json={"name": "  Food   & coffee "}
    )
    assert renamed.status_code == 200
    assert renamed.json()["name"] == "Food & coffee"
    db.refresh(food)
    assert (food.name, food.monthly_budget) == ("Food & coffee", 120000)

    clash = client.patch(f"/api/categories/{food.id}", headers=headers, json={"name": "fun"})
    assert clash.status_code == 409
    # Changing only the case of its own name is fine.
    same = client.patch(
        f"/api/categories/{food.id}", headers=headers, json={"name": "food & Coffee"}
    )
    assert same.status_code == 200


def test_cannot_rename_someone_elses_category(client: TestClient, db: Any) -> None:
    eva, _ = make_user(db, "eva@example.com")
    _, noa_headers = make_user(db, "noa@example.com")
    food = money.create_category(db, eva, "Food")
    response = client.patch(
        f"/api/categories/{food.id}", headers=noa_headers, json={"name": "Mine"}
    )
    assert response.status_code == 404
    assert db.get(Category, food.id).name == "Food"
