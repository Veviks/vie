from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.models import Task
from tests.conftest import make_user


def add(client: TestClient, headers: dict[str, str], text: str) -> dict[str, Any]:
    return client.post("/api/tasks", headers=headers, json={"text": text}).json()


def test_add_tick_and_untick(client: TestClient, db: Any) -> None:
    _, headers = make_user(db, "eva@example.com")
    task = add(client, headers, "  call   mom ")
    assert (task["text"], task["done_at"]) == ("call mom", None)

    done = client.patch(f"/api/tasks/{task['id']}", headers=headers, json={"done": True}).json()
    assert done["done_at"] is not None
    # Ticking again keeps the original time.
    again = client.patch(f"/api/tasks/{task['id']}", headers=headers, json={"done": True}).json()
    assert again["done_at"] == done["done_at"]

    undone = client.patch(f"/api/tasks/{task['id']}", headers=headers, json={"done": False}).json()
    assert undone["done_at"] is None


def test_open_tasks_first_then_done_today(client: TestClient, db: Any) -> None:
    _, headers = make_user(db, "eva@example.com")
    first, second, third = (
        add(client, headers, t) for t in ("pay arnona", "call mom", "buy stamps")
    )
    client.patch(f"/api/tasks/{first['id']}", headers=headers, json={"done": True})
    texts = [t["text"] for t in client.get("/api/tasks", headers=headers).json()]
    assert texts == ["call mom", "buy stamps", "pay arnona"]


def test_tasks_done_before_today_drop_off(client: TestClient, db: Any) -> None:
    _, headers = make_user(db, "eva@example.com")
    old = add(client, headers, "done last week")
    add(client, headers, "still open")
    task = db.get(Task, old["id"])
    task.done_at = datetime.now(UTC) - timedelta(days=2)
    db.commit()
    assert [t["text"] for t in client.get("/api/tasks", headers=headers).json()] == ["still open"]
    assert db.scalar(select(Task).where(Task.id == old["id"])) is not None  # kept for history


def test_rename_delete_and_validation(client: TestClient, db: Any) -> None:
    _, headers = make_user(db, "eva@example.com")
    task = add(client, headers, "cal mom")
    assert (
        client.patch(f"/api/tasks/{task['id']}", headers=headers, json={"text": "call mom"}).json()[
            "text"
        ]
        == "call mom"
    )
    assert client.post("/api/tasks", headers=headers, json={"text": "   "}).status_code == 422
    assert client.delete(f"/api/tasks/{task['id']}", headers=headers).status_code == 204
    assert client.get("/api/tasks", headers=headers).json() == []


def test_users_never_see_or_change_each_others_tasks(client: TestClient, db: Any) -> None:
    _, eva = make_user(db, "eva@example.com")
    _, noa = make_user(db, "noa@example.com")
    theirs = add(client, noa, "noa's task")
    assert client.get("/api/tasks", headers=eva).json() == []
    assert (
        client.patch(f"/api/tasks/{theirs['id']}", headers=eva, json={"done": True}).status_code
        == 404
    )
    assert client.delete(f"/api/tasks/{theirs['id']}", headers=eva).status_code == 404
    assert client.get("/api/tasks", headers=noa).json()[0]["done_at"] is None
