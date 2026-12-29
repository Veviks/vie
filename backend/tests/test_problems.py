"""Alerts to the admin when something breaks: what they say, who gets them, and how often."""

import logging
from collections.abc import Iterator
from concurrent.futures import Future
from datetime import UTC, datetime, time, timedelta
from typing import Any

import anthropic
import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.main import app
from app.models import Notification, NotificationType, User, UserSettings
from app.services import agent, notifications, problems, push
from tests.conftest import make_user

NOW = datetime(2026, 12, 29, 12, 0, tzinfo=UTC)


class Now:
    """Runs the worker's job at once instead of on its thread."""

    def submit(self, job: Any, *args: Any) -> Future[None]:
        job(*args)
        return Future()


@pytest.fixture
def watching(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setattr(problems, "_worker", Now())
    problems._told.clear()
    problems.watch()
    problems.watch()  # twice is still one
    yield
    for name in ("app", "apscheduler"):
        log = logging.getLogger(name)
        log.handlers = [h for h in log.handlers if not isinstance(h, problems.Watcher)]
    problems._told.clear()


def admin_and_friend(db: Any) -> tuple[User, User, dict[str, str]]:
    admin, _ = make_user(db, "admin@x.test")
    admin.is_admin = True
    db.commit()
    friend, headers = make_user(db, "friend@x.test")
    return admin, friend, headers


def told(db: Any) -> list[Notification]:
    db.expire_all()
    return list(
        db.scalars(
            select(Notification)
            .where(Notification.type == NotificationType.problem)
            .order_by(Notification.id)
        )
    )


def test_a_crash_reaches_only_the_admin_and_quotes_nobody(
    db: Any, watching: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    admin, _, headers = admin_and_friend(db)

    def broken(*a: Any, **k: Any) -> None:
        raise ValueError("coffee with Dana 18")

    monkeypatch.setattr(notifications, "unread_count", broken)
    client = TestClient(app, raise_server_exceptions=False)
    for _ in range(3):
        assert client.get("/api/alerts/unread", headers=headers).status_code == 500
    (n,) = told(db)
    assert n.user_id == admin.id
    assert n.body.startswith("Unhandled error on /api/alerts/unread. ValueError in alerts.py, line")
    assert "Dana" not in n.body and "coffee" not in n.body


def test_a_job_failing_for_two_people_is_one_problem(db: Any, watching: None) -> None:
    admin_and_friend(db)
    log = logging.getLogger("app.services.day_recap")
    for user_id in (1, 2):
        log.error("Evening summary failed for user %s", user_id)
    log.warning("Just a warning")
    logging.getLogger("uvicorn.error").error("The same crash again, from the server")
    assert [n.body for n in told(db)] == ["Evening summary failed for user 1."]


def test_a_bad_day_stops_at_the_limit(db: Any, watching: None) -> None:
    admin_and_friend(db)
    for i in range(12):
        logging.getLogger("app.x").error(f"Part {i} failed")
    assert len(told(db)) == problems.DAILY


def test_the_same_problem_tomorrow_is_told_again(db: Any) -> None:
    admin_and_friend(db)
    assert problems.store(db, "server", "a", "A broke.", NOW) == 1
    assert problems.store(db, "server", "a", "A broke.", NOW) == 0
    assert problems.store(db, "server", "a", "A broke.", NOW + timedelta(days=1)) == 1


def test_a_broken_database_is_tried_again(
    db: Any, watching: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    admin_and_friend(db)
    real = problems.SessionLocal

    def down() -> None:
        raise RuntimeError

    monkeypatch.setattr(problems, "SessionLocal", down)
    logging.getLogger("app.x").error("It failed")
    monkeypatch.setattr(problems, "SessionLocal", real)
    assert told(db) == []
    logging.getLogger("app.x").error("It failed")
    assert len(told(db)) == 1


def test_quiet_hours_hold_it_until_morning(db: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    admin, _, _ = admin_and_friend(db)
    pushed: list[int] = []
    monkeypatch.setattr(push, "send", lambda db, n: pushed.append(n.id) or 1)
    row = db.scalar(select(UserSettings).where(UserSettings.user_id == admin.id))
    if row is None:
        row = UserSettings(user_id=admin.id)
        db.add(row)
    row.quiet_hours_start, row.quiet_hours_end = time(22, 30), time(7, 0)
    db.commit()
    night = datetime(2026, 12, 29, 1, 0, tzinfo=UTC)  # 3 AM in Jerusalem
    problems.store(db, "server", "a", "A broke.", night)
    assert problems.send_due(db, night) == 0 and pushed == []
    assert problems.send_due(db, night + timedelta(hours=5)) == 1
    assert problems.send_due(db, night + timedelta(hours=5)) == 0 and len(pushed) == 1
    # It doesn't use up the day's own notifications.
    assert notifications.pushed_today(db, admin, night + timedelta(hours=5)) == 0


@pytest.mark.parametrize(
    ("status", "error", "alerts"),
    [(401, anthropic.AuthenticationError, 1), (529, anthropic.InternalServerError, 0)],
)
def test_a_dead_claude_key_is_a_problem_but_a_busy_claude_is_not(
    db: Any,
    watching: None,
    monkeypatch: pytest.MonkeyPatch,
    status: int,
    error: type[anthropic.APIStatusError],
    alerts: int,
) -> None:
    _, friend, _ = admin_and_friend(db)
    response = httpx.Response(status, request=httpx.Request("POST", "https://claude.test"))

    def refuse(*a: Any, **k: Any) -> None:
        raise error("no", response=response, body=None)

    monkeypatch.setattr(agent, "_send", refuse)
    monkeypatch.setattr(agent.get_settings(), "anthropic_api_key", "test")
    for job in ("reminder", "reaction"):
        assert agent.ask(db, friend, job, system="s", content="c", max_tokens=9) is None
    found = told(db)
    assert len(found) == alerts
    assert all("key" in n.body and "AuthenticationError" in n.body for n in found)


def test_a_crashed_screen(db: Any, client: TestClient) -> None:
    admin, friend, headers = admin_and_friend(db)
    url = "/api/problems/screen"
    good = {"path": "/sit/12", "error": "TypeError", "where": "index-Ab_1.js:3:4567"}
    assert client.post(url, json=good).status_code == 401
    assert client.post(url, json=good, headers=headers).status_code == 204
    bad = {"path": "/x?<b>call 050", "error": "Buy this now!", "where": "http://evil.test"}
    assert client.post(url, json=bad, headers=headers).status_code == 204
    third = {"path": "/money", "error": "TypeError", "where": ""}
    assert client.post(url, json=third, headers=headers).status_code == 204
    assert [n.body for n in told(db)] == [
        f"The screen /sit/… crashed for user {friend.id}. TypeError in index-Ab_1.js:3:4567.",
        f"The screen unknown crashed for user {friend.id}. Error.",
    ]
    assert {n.user_id for n in told(db)} == {admin.id}
