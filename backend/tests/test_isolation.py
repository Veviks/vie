"""One user can never read or write another user's data."""

from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import inspect

from app.db import Base
from tests.conftest import make_user


def test_each_user_reads_only_their_own_settings(client: TestClient, db: Any) -> None:
    _, eva = make_user(db, "eva@example.com", "Eva")
    _, noa = make_user(db, "noa@example.com", "Noa")
    client.patch("/api/settings", headers=eva, json={"money_harshness": "brutal"})
    client.patch("/api/settings", headers=noa, json={"money_harshness": "soft"})

    assert client.get("/api/settings", headers=eva).json()["money_harshness"] == "brutal"
    assert client.get("/api/settings", headers=noa).json()["money_harshness"] == "soft"


def test_a_user_cannot_write_another_users_settings(client: TestClient, db: Any) -> None:
    _, eva = make_user(db, "eva@example.com", "Eva")
    _, noa = make_user(db, "noa@example.com", "Noa")
    before = client.get("/api/settings", headers=noa).json()

    # There is no user id to point at, and extra fields are refused.
    response = client.patch(
        "/api/settings", headers=eva, json={"user_id": 2, "reminder_tone": "gentle"}
    )
    assert response.status_code == 422
    client.patch("/api/settings", headers=eva, json={"reminder_tone": "tough_love"})

    assert client.get("/api/settings", headers=noa).json() == before


def test_me_returns_the_caller_only(client: TestClient, db: Any) -> None:
    _, eva = make_user(db, "eva@example.com", "Eva")
    _, noa = make_user(db, "noa@example.com", "Noa")
    assert client.get("/api/me", headers=eva).json()["email"] == "eva@example.com"
    assert client.get("/api/me", headers=noa).json()["email"] == "noa@example.com"


def test_every_table_with_user_data_has_an_indexed_user_id() -> None:
    for table in Base.metadata.sorted_tables:
        if table.name == "users":
            continue
        assert "user_id" in table.columns, f"{table.name} has no user_id"
        indexed = any("user_id" in idx.columns for idx in table.indexes) or any(
            "user_id" in c.columns for c in table.constraints if hasattr(c, "columns")
        )
        assert indexed, f"{table.name}.user_id has no index"


def test_database_matches_models(db: Any) -> None:
    # The migrations create exactly the tables the models declare.
    actual = set(inspect(db.get_bind()).get_table_names()) - {"alembic_version"}
    assert actual == set(Base.metadata.tables)


def _two_users_with_money(
    client: TestClient, db: Any
) -> tuple[dict[str, str], dict[str, str], dict[str, Any]]:
    from app.services import money

    eva_user, eva = make_user(db, "eva@example.com", "Eva")
    noa_user, noa = make_user(db, "noa@example.com", "Noa")
    money.seed_default_categories(db, eva_user)
    money.seed_default_categories(db, noa_user)
    noa_expense = client.post(
        "/api/expenses/quick", headers=noa, json={"text": "nail polish 40"}
    ).json()
    noa_category = client.get("/api/categories", headers=noa).json()[0]
    return eva, noa, {"expense": noa_expense, "category": noa_category}


def test_a_user_never_sees_another_users_expenses(client: TestClient, db: Any) -> None:
    eva, noa, _ = _two_users_with_money(client, db)
    assert client.get("/api/expenses", headers=eva).json()["count"] == 0
    assert client.get("/api/money/today", headers=eva).json()["today_total"] == 0
    eva_ids = {c["id"] for c in client.get("/api/categories", headers=eva).json()}
    noa_ids = {c["id"] for c in client.get("/api/categories", headers=noa).json()}
    assert len(eva_ids) == 5 and len(noa_ids) == 5
    assert eva_ids.isdisjoint(noa_ids)


def test_a_user_cannot_edit_or_delete_another_users_expense(client: TestClient, db: Any) -> None:
    eva, noa, theirs = _two_users_with_money(client, db)
    expense_id = theirs["expense"]["id"]
    assert (
        client.patch(f"/api/expenses/{expense_id}", headers=eva, json={"name": "x"}).status_code
        == 404
    )
    assert client.delete(f"/api/expenses/{expense_id}", headers=eva).status_code == 404
    assert (
        client.get("/api/expenses", headers=noa).json()["days"][0]["expenses"][0]["name"]
        == "Nail polish"
    )


def test_a_user_cannot_use_another_users_category(client: TestClient, db: Any) -> None:
    eva, noa, theirs = _two_users_with_money(client, db)
    mine = client.post("/api/expenses/quick", headers=eva, json={"text": "lipstick 60"}).json()
    response = client.patch(
        f"/api/expenses/{mine['id']}",
        headers=eva,
        json={"category_id": theirs["category"]["id"], "always_sort_here": True},
    )
    assert response.status_code == 404
    # And no rule leaked into the other user's sorting.
    assert client.post("/api/expenses/quick", headers=noa, json={"text": "lipstick 60"}).json()[
        "needs_review"
    ]


def test_rules_only_apply_to_their_owner(client: TestClient, db: Any) -> None:
    eva, noa, _ = _two_users_with_money(client, db)
    shopping = next(
        c["id"]
        for c in client.get("/api/categories", headers=eva).json()
        if c["name"] == "Shopping"
    )
    mine = client.post("/api/expenses/quick", headers=eva, json={"text": "lipstick 60"}).json()
    client.patch(
        f"/api/expenses/{mine['id']}",
        headers=eva,
        json={"category_id": shopping, "always_sort_here": True},
    )

    assert (
        client.post("/api/expenses/quick", headers=eva, json={"text": "lipstick 55"}).json()[
            "category_name"
        ]
        == "Shopping"
    )
    assert (
        client.post("/api/expenses/quick", headers=noa, json={"text": "lipstick 55"}).json()[
            "category_id"
        ]
        is None
    )
