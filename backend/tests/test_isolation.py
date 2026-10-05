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
