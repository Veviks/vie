import re
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, text

from app.config import get_settings
from app.db import Base
from app.models import AIUsage, DemoEvent, Expense, User, UserSettings
from app.services import (
    agent,
    calendar,
    cycles,
    demo,
    demo_answers,
    demo_limits,
    mail,
    pace,
    pillars,
    push,
    reminders,
    users,
)
from tests.conftest import make_user

SCREENS = [
    "/api/me", "/api/settings", "/api/alerts", "/api/alerts/unread", "/api/mail",
    "/api/calendar/today", "/api/calendar/week", "/api/calendar/month", "/api/calendar/calendars",
    "/api/reminders/today", "/api/push", "/api/whatsapp",
]  # fmt: skip


@pytest.fixture(autouse=True)
def fresh_limits() -> None:
    demo_limits.reset()


@pytest.fixture(autouse=True)
def no_outside_world(monkeypatch: pytest.MonkeyPatch) -> None:
    """The demo must never reach Claude, Google or a push service, even when they're set up."""

    def refuse(*args: Any, **kwargs: Any) -> None:
        raise AssertionError("The demo called an outside service")

    monkeypatch.setattr(get_settings(), "anthropic_api_key", "sk-test")
    monkeypatch.setattr(agent, "_send", refuse)
    monkeypatch.setattr(agent, "_send_turn", refuse)
    for name in ("get", "post", "request"):
        monkeypatch.setattr(calendar.httpx, name, refuse)
    monkeypatch.setattr(push, "webpush", refuse)
    monkeypatch.setattr(mail, "fetch", refuse)


def open_demo(client: TestClient, timezone: str = "Asia/Jerusalem") -> dict[str, str]:
    response = client.post("/api/auth/demo", json={"timezone": timezone})
    assert response.status_code == 201, response.text
    return {"Authorization": f"Bearer {response.json()['token']}"}


def test_every_get_screen_loads(client: TestClient) -> None:
    headers = open_demo(client)
    spec = client.get("/openapi.json").json()["paths"]
    paths = {p for p, methods in spec.items() if "get" in methods and "{" not in p}
    paths = {p for p in paths if p.startswith("/api/") and not p.startswith("/api/auth/")}
    assert set(SCREENS) <= paths
    for path in sorted(paths):
        assert client.get(path, headers=headers).status_code == 200, path


def test_the_demo_has_a_life_in_it(client: TestClient, db: Any) -> None:
    headers = open_demo(client)
    me = client.get("/api/me", headers=headers).json()
    assert me["is_demo"] and me["calendar_connected"] and not me["needs_onboarding"]
    assert not me["is_admin"]

    user = db.get(User, me["id"])
    current = pace.compute(db, user)
    assert [c.name for c in current.ahead()] == [demo.COFFEE]
    assert 18 <= current.day <= 21
    assert 0 < current.daily_line

    month = client.get("/api/calendar/month", headers=headers).json()
    titles = {i["title"] for d in month["days"] for i in d["items"]}
    assert {"Team standup", "Book club", "Call mom"} <= titles
    assert month["can_edit"]

    names = [p.name for p in pillars.today(db, user)]
    assert names == ["Money", "Love", "Body", "Mind"]
    letter = client.get("/api/mail", headers=headers).json()
    assert letter["connected"] and len(letter["items"]) == 3


@pytest.mark.parametrize(
    "moment",
    [
        datetime(2026, 1, 1, 0, 5),  # just after midnight, New Year
        datetime(2026, 2, 28, 23, 55),
        datetime(2026, 3, 1, 12, 0),
        datetime(2026, 3, 27, 9, 0),  # the clocks change in Israel
        datetime(2026, 12, 31, 18, 0),
        datetime(2028, 2, 29, 7, 0),
    ],
)
def test_it_fills_in_on_any_date(db: Any, moment: datetime) -> None:
    now = moment.replace(tzinfo=ZoneInfo("Asia/Jerusalem")).astimezone(UTC)
    user = User(email="x@demo.invalid", name="Maya", demo_expires_at=now + timedelta(days=1))
    db.add(user)
    db.flush()
    demo.fill(db, user, now)
    latest = db.scalar(select(func.max(Expense.occurred_at)).where(Expense.user_id == user.id))
    assert latest <= now
    today = now.astimezone(ZoneInfo(user.timezone)).date()
    current = pace.compute(db, user, today)
    assert demo.COFFEE in [c.name for c in current.ahead()]
    assert cycles.current(db, user, today).day_index(today) >= 18


def test_logging_an_expense_gets_a_saved_reply_with_real_numbers(
    client: TestClient, db: Any
) -> None:
    headers = open_demo(client)
    before = client.get("/api/money/today", headers=headers).json()["today_total"]
    logged = client.post("/api/expenses/quick", headers=headers, json={"text": "coffee 18"})
    assert logged.status_code == 201, logged.text
    expense = logged.json()
    assert expense["category_name"] == demo.COFFEE
    said = client.post(f"/api/expenses/{expense['id']}/reaction", headers=headers).json()
    assert said["source"] == "claude" and "of your ₪350 for coffee" in said["text"]
    after = client.get("/api/money/today", headers=headers).json()["today_total"]
    assert after == before + 1800
    assert db.scalar(select(func.count()).select_from(AIUsage)) == 0


def test_reactions_quote_the_facts() -> None:
    user = User(
        name="Maya", email="x@demo.invalid", settings=UserSettings(money_harshness="brutal")
    )
    facts = (
        "Purchase: Boots, ₪1,250.50\nCategory: Shopping\n"
        "Spent today, including this: ₪1,268.50 across 2 purchases\nSpent this week: ₪1,400\n"
        "Spent on Shopping this month: ₪1,503.50\n"
        "Today's daily line (what keeps the month on budget): ₪90\n"
        "Compared with the line: ₪1,178.50 over today's line\n"
    )
    said = demo_answers.reply(user, "reaction", facts)
    assert said == (
        "₪1,268.50 today, ₪1,178.50 over today's line. Close the app. Nothing else today."
    )
    said = demo_answers.reply(user, "reaction", facts + "Monthly budget for Shopping: ₪600")
    assert said is not None
    assert said.startswith("That's ₪1,503.50 of your ₪600 for shopping this month.")


def test_a_rewritten_manifesto_gets_its_own_words(client: TestClient, db: Any) -> None:
    headers = open_demo(client)
    user = db.get(User, client.get("/api/me", headers=headers).json()["id"])
    client.put("/api/manifesto", headers=headers, json={"text": "I sing every day. I call my mom."})
    db.expire_all()
    assert [p.name for p in pillars.today(db, user)] == ["Love"]


def test_calendar_edits_stay_in_the_demo(client: TestClient, db: Any) -> None:
    mine, other = open_demo(client), open_demo(client)
    event = {"title": "Pottery class", "date": "2026-12-24", "start": "18:00", "end": "19:00"}
    made = client.post("/api/calendar/events", headers=mine, json=event)
    assert made.status_code == 201, made.text
    url = f"/api/calendar/events/{made.json()['id']}"

    moved = {**event, "title": "Pottery"}
    assert client.patch(url, headers=other, json=moved).status_code == 422
    client.delete(url, headers=other)
    assert client.patch(url, headers=mine, json=moved).json()["title"] == "Pottery"

    assert client.delete(url, headers=mine).status_code == 204
    assert db.get(DemoEvent, int(made.json()["id"])) is None


def test_it_cannot_be_tied_to_a_real_phone(client: TestClient) -> None:
    headers = open_demo(client)
    sub = {"endpoint": "https://push.test/1", "keys": {"p256dh": "a", "auth": "b"}}
    assert client.post("/api/push/subscriptions", headers=headers, json=sub).status_code == 403
    assert client.post("/api/whatsapp/code", headers=headers).status_code == 403
    assert client.get("/api/push", headers=headers).json()["public_key"] is None


def _rows_of(db: Any, user_id: int) -> dict[str, int]:
    return {
        t.name: n
        for t in Base.metadata.sorted_tables
        if "user_id" in t.c
        and (n := db.scalar(select(func.count()).select_from(t).where(t.c.user_id == user_id)))
    }


def test_leaving_deletes_everything_and_nobody_else(client: TestClient, db: Any) -> None:
    eva, eva_headers = make_user(db, "eva@example.com", "Eva")
    headers = open_demo(client)
    demo_id = client.get("/api/me", headers=headers).json()["id"]
    assert _rows_of(db, demo_id)

    assert client.post("/api/auth/logout", headers=headers).status_code == 204
    db.expire_all()
    assert db.get(User, demo_id) is None
    assert _rows_of(db, demo_id) == {}
    assert client.get("/api/me", headers=headers).status_code == 401
    assert client.get("/api/me", headers=eva_headers).status_code == 200


def test_remove_refuses_a_real_person(db: Any) -> None:
    eva, _ = make_user(db, "eva@example.com", "Eva")
    with pytest.raises(ValueError):
        demo.remove(db, eva)


def test_expired_demos_stop_working_and_are_cleaned_up(client: TestClient, db: Any) -> None:
    eva, _ = make_user(db, "eva@example.com", "Eva")
    old, live = open_demo(client), open_demo(client)
    old_id = client.get("/api/me", headers=old).json()["id"]
    db.get(User, old_id).demo_expires_at = datetime.now(UTC) - timedelta(seconds=1)
    db.commit()
    assert client.get("/api/me", headers=old).status_code == 401
    assert demo.clean_up(db) == 1
    assert client.get("/api/me", headers=live).status_code == 200
    assert db.get(User, eva.id) is not None


def test_limits(client: TestClient, db: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "demo_per_visitor_hour", 2)
    monkeypatch.setattr(settings, "demo_max_changes", 1)
    headers = open_demo(client)
    assert client.post("/api/alerts/read-all", headers=headers).status_code == 204
    assert client.post("/api/alerts/read-all", headers=headers).status_code == 429
    assert client.get("/api/me", headers=headers).status_code == 200
    open_demo(client)
    assert client.post("/api/auth/demo", json={}).status_code == 429

    demo_limits.reset()
    monkeypatch.setattr(settings, "demo_max_live", 2)
    assert client.post("/api/auth/demo", json={}).status_code == 503
    monkeypatch.setattr(settings, "demo_enabled", False)
    demo_limits.reset()
    assert client.post("/api/auth/demo", json={}).status_code == 503


def test_an_unknown_timezone_is_fine(client: TestClient) -> None:
    for name in ("Mars/Olympus", "../../etc/passwd", "", "America/New_York"):
        headers = open_demo(client, name)
        zone = client.get("/api/me", headers=headers).json()["timezone"]
        assert zone == ("America/New_York" if name == "America/New_York" else "Asia/Jerusalem")


def test_jobs_and_the_user_list_skip_demos(client: TestClient, db: Any) -> None:
    open_demo(client)
    assert users.list_users(db) == []
    due = datetime.now(ZoneInfo("Asia/Jerusalem")).replace(hour=14, minute=0, second=0)
    assert reminders.send_due(db, due.astimezone(UTC)) == 0
    assert pillars.run_morning(db, due.replace(hour=6).astimezone(UTC)) == 0


def test_every_user_table_is_deleted_with_its_user(db: Any) -> None:
    """remove() relies on it."""
    rules = db.execute(
        text(
            "SELECT conrelid::regclass::text, confdeltype FROM pg_constraint "
            "WHERE contype = 'f' AND confrelid = 'users'::regclass"
        )
    ).all()
    kinds = {name: re.sub(r"\W", "", str(kind)) for name, kind in rules}
    assert kinds and all(k in ("c", "bc") for k in kinds.values()), kinds


def test_the_demo_has_the_weekly_insight_and_a_late_night_alert(client: TestClient) -> None:
    headers = open_demo(client)
    week = client.get("/api/money/week", headers=headers).json()
    assert "last week" in week["text"]
    hours = client.get("/api/money/risky-hours", headers=headers).json()
    assert hours == {"start": "22:00:00", "learned": True}
    inbox = client.get("/api/alerts", headers=headers).json()
    titles = [a["title"] for d in inbox["days"] for a in d["alerts"]]
    assert any(t.endswith(" last week") for t in titles)
    assert "₪164 on sweater, online at 11:40 PM." in titles


def test_the_demo_has_friends_goals_and_answers(client: TestClient, db: Any) -> None:
    headers = open_demo(client)
    friends = client.get("/api/crew", headers=headers).json()
    assert not any(f["empty"] for f in friends)
    assert len(client.get("/api/year", headers=headers).json()["goals"]) == 3
    sitting = client.get("/api/pauses", headers=headers).json()
    assert [p["name"] for p in sitting["waiting"]] == ["Running shoes"]
    assert client.get("/api/check-in", headers=headers).json()["recent"]
    told = client.post("/api/tell", headers=headers, json={"text": "coffee 18, ran 5k"}).json()
    assert [x["area"] for x in told["logged"]] == ["money", "body"]
    asked = client.post("/api/tell", headers=headers, json={"text": "how am I doing?"}).json()
    assert "today" in asked["answer"] and not asked["logged"]
    own = {"area": "mind", "question": "main", "text": "to paint again"}
    assert client.post("/api/year/react", headers=headers, json=own).json()["react"]
    body = {"answers": [{"area": "mind", "main": "to paint again"}]}
    built = client.post("/api/year/build", headers=headers, json=body).json()
    assert built[0]["title"] == "To paint again"
    assert db.scalar(select(func.count()).select_from(AIUsage)) == 0
