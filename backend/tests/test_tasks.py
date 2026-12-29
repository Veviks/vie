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


def test_named_lists(client: TestClient, db: Any) -> None:
    _, headers = make_user(db, "eva@example.com")
    first = client.get("/api/task-lists", headers=headers).json()
    assert [(row["name"], row["open_count"]) for row in first] == [("To do", 0)]
    todo = first[0]["id"]

    rows = client.post("/api/task-lists", headers=headers, json={"name": "  Work  "}).json()
    work = next(row["id"] for row in rows if row["name"] == "Work")
    dup = client.post("/api/task-lists", headers=headers, json={"name": "work"})
    assert (
        dup.status_code == 422 and dup.json()["message"] == 'You already have a list called "Work".'
    )

    add(client, headers, "buy milk")  # no list -> the first one
    report = client.post(
        "/api/tasks", headers=headers, json={"text": "send report", "list_id": work}
    ).json()
    assert report["list_id"] == work
    assert [
        t["text"] for t in client.get(f"/api/tasks?list_id={work}", headers=headers).json()
    ] == ["send report"]
    assert [
        t["text"] for t in client.get(f"/api/tasks?list_id={todo}", headers=headers).json()
    ] == ["buy milk"]
    counts = {
        r["name"]: r["open_count"] for r in client.get("/api/task-lists", headers=headers).json()
    }
    assert counts == {"To do": 1, "Work": 1}

    # Move a task, rename a list
    moved = client.patch(
        f"/api/tasks/{report['id']}", headers=headers, json={"list_id": todo}
    ).json()
    assert moved["list_id"] == todo
    renamed = client.patch(f"/api/task-lists/{todo}", headers=headers, json={"name": "Personal"})
    assert [r["name"] for r in renamed.json()] == ["Personal", "Work"]

    # Deleting a list deletes its tasks; the last list stays
    assert client.delete(f"/api/task-lists/{todo}", headers=headers).status_code == 200
    assert client.get("/api/tasks", headers=headers).json() == []
    last = client.delete(f"/api/task-lists/{work}", headers=headers)
    assert last.status_code == 422 and last.json()["message"].startswith("Keep at least one list")


def test_users_never_touch_each_others_lists(client: TestClient, db: Any) -> None:
    _, eva = make_user(db, "eva@example.com")
    _, noa = make_user(db, "noa@example.com")
    noa_work = client.post("/api/task-lists", headers=noa, json={"name": "Work"}).json()
    noa_id = next(r["id"] for r in noa_work if r["name"] == "Work")
    assert client.get(f"/api/tasks?list_id={noa_id}", headers=eva).status_code == 404
    bad = client.post("/api/tasks", headers=eva, json={"text": "x", "list_id": noa_id})
    assert bad.status_code == 404
    assert (
        client.patch(f"/api/task-lists/{noa_id}", headers=eva, json={"name": "Mine"}).status_code
        == 404
    )
    assert client.delete(f"/api/task-lists/{noa_id}", headers=eva).status_code == 404
    mine = add(client, eva, "my task")
    moved = client.patch(f"/api/tasks/{mine['id']}", headers=eva, json={"list_id": noa_id})
    assert moved.status_code == 404
    assert [r["name"] for r in client.get("/api/task-lists", headers=eva).json()] == ["To do"]


def test_timed_task_reminds_once_at_its_time(client: TestClient, db: Any) -> None:
    from app.models import Notification, NotificationType
    from app.services import tasks

    user, headers = make_user(db, "eva@example.com")
    other, _ = make_user(db, "noa@example.com")
    due = datetime(2026, 11, 23, 15, 0, tzinfo=UTC)
    task = tasks.add(db, user, "call mom", due_at=due)
    tasks.add(db, other, "no time")

    assert tasks.send_due(db, due - timedelta(minutes=1)) == 0
    assert tasks.send_due(db, due + timedelta(minutes=2)) == 1
    assert tasks.send_due(db, due + timedelta(minutes=3)) == 0  # once
    sent = db.scalars(select(Notification)).all()
    assert [(n.user_id, n.type, n.title, n.body) for n in sent] == [
        (user.id, NotificationType.task_due, "Call mom", "You wanted to do this at 5 PM.")
    ]

    # Moved to a new time: it reminds again then. Done tasks stay quiet.
    later = due + timedelta(hours=2)
    tasks.update(db, user, task.id, due_at=later)
    assert tasks.send_due(db, later) == 1
    tasks.update(db, user, task.id, due_at=later + timedelta(hours=1), done=True)
    assert tasks.send_due(db, later + timedelta(hours=1)) == 0


def test_task_reminder_missed_by_a_long_outage_is_skipped(db: Any) -> None:
    from app.services import tasks

    user, _ = make_user(db, "eva@example.com")
    due = datetime(2026, 11, 23, 15, 0, tzinfo=UTC)
    tasks.add(db, user, "call mom", due_at=due)
    assert tasks.send_due(db, due + timedelta(minutes=30)) == 0
