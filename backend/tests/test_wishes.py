from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.models import Category, Expense, User
from app.services import money, pace
from tests.conftest import make_user


def setup(db: Any, email: str = "eva@example.com") -> dict[str, str]:
    user, headers = make_user(db, email, "Eva")
    money.seed_default_categories(db, user)
    shopping = db.scalar(
        select(Category).where(Category.user_id == user.id, Category.name == "Shopping")
    )
    shopping.monthly_budget = 310000
    db.commit()
    return headers


def test_wish_list_flow(client: TestClient, db: Any) -> None:
    headers = setup(db)
    rows = client.post(
        "/api/wishes",
        headers=headers,
        json={"name": "  Linen   dress ", "price": "₪450", "link": "zara.com/dress"},
    ).json()
    assert len(rows) == 1
    dress = rows[0]
    assert (dress["name"], dress["price"], dress["saved"], dress["left"]) == (
        "Linen dress",
        45000,
        0,
        45000,
    )
    assert dress["link"] == "https://zara.com/dress"
    user = db.scalar(select(User).where(User.email == "eva@example.com"))
    line = pace.compute(db, user, money.local_today(user)).daily_line
    assert dress["days_of_line"] == -(-45000 // line)  # the price in days of the line, rounded up

    rows = client.post(
        f"/api/wishes/{dress['id']}/aside", headers=headers, json={"amount": "100"}
    ).json()
    assert (rows[0]["saved"], rows[0]["left"], rows[0]["percent"]) == (10000, 35000, 22)
    rows = client.post(
        f"/api/wishes/{dress['id']}/aside", headers=headers, json={"amount": "999"}
    ).json()
    assert rows[0]["saved"] == 45000  # capped at the price
    rows = client.post(
        f"/api/wishes/{dress['id']}/aside",
        headers=headers,
        json={"amount": "50", "take_back": True},
    ).json()
    assert rows[0]["saved"] == 40000

    bad = client.post("/api/wishes", headers=headers, json={"name": "x", "price": "lots"})
    assert bad.status_code == 422

    bought = client.post(f"/api/wishes/{dress['id']}/bought", headers=headers).json()
    assert bought["amount"] == 45000
    expense = db.scalar(select(Expense).where(Expense.id == bought["expense_id"]))
    assert (expense.description, expense.amount) == ("Linen dress", 45000)
    assert client.get("/api/wishes", headers=headers).json() == []
    again = client.post(f"/api/wishes/{dress['id']}/bought", headers=headers)
    assert again.status_code == 404  # bought once only


def test_edit_and_remove(client: TestClient, db: Any) -> None:
    headers = setup(db)
    item = client.post("/api/wishes", headers=headers, json={"name": "Bag", "price": "800"}).json()[
        0
    ]
    client.post(f"/api/wishes/{item['id']}/aside", headers=headers, json={"amount": "500"})
    rows = client.put(
        f"/api/wishes/{item['id']}", headers=headers, json={"name": "Small bag", "price": "300"}
    ).json()
    assert (rows[0]["name"], rows[0]["price"], rows[0]["saved"]) == ("Small bag", 30000, 30000)
    assert client.delete(f"/api/wishes/{item['id']}", headers=headers).status_code == 204
    assert client.get("/api/wishes", headers=headers).json() == []


def test_users_never_touch_each_others_wishes(client: TestClient, db: Any) -> None:
    eva = setup(db)
    noa = setup(db, "noa@example.com")
    item = client.post("/api/wishes", headers=noa, json={"name": "Bike", "price": "2000"}).json()[0]
    assert client.get("/api/wishes", headers=eva).json() == []
    for method, path, body in (
        ("put", f"/api/wishes/{item['id']}", {"name": "Mine", "price": "1"}),
        ("post", f"/api/wishes/{item['id']}/aside", {"amount": "10"}),
        ("post", f"/api/wishes/{item['id']}/bought", None),
        ("delete", f"/api/wishes/{item['id']}", None),
    ):
        res = client.request(method.upper(), path, headers=eva, json=body)
        assert res.status_code == 404, path
    assert client.get("/api/wishes", headers=noa).json()[0]["saved"] == 0
