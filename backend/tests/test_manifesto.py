import json
from datetime import UTC, date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.config import get_settings
from app.models import Manifesto, Notification, Pillar, User
from app.schemas.user import SettingsUpdate
from app.services import agent, money, pillars, reminders, user_settings
from tests.conftest import make_user

TEXT = (
    "I want to know where my money goes and stop buying things to fix a bad mood. "
    "I want to move because it feels good. I want more time with the people I love, "
    "and to love myself the way I love them."
)


class FakeClaude:
    def __init__(self) -> None:
        self.replies: list[Any] = []
        self.calls: list[dict[str, Any]] = []

    def send(
        self, model: str, system: str, content: str, max_tokens: int, schema: Any
    ) -> agent.Reply:
        self.calls.append({"model": model, "system": system, "content": content, "schema": schema})
        reply = self.replies.pop(0) if self.replies else {"pillars": []}
        return agent.Reply(json.dumps(reply), "end_turn", 500, 120)


@pytest.fixture
def claude(monkeypatch: pytest.MonkeyPatch) -> FakeClaude:
    fake = FakeClaude()
    monkeypatch.setattr(agent, "_send", fake.send)
    monkeypatch.setattr(get_settings(), "anthropic_api_key", "test")
    return fake


GOOD = {
    "pillars": [
        {
            "name": "Love",
            "today_line": "Be as kind to yourself today as you are to others.",
            "source_quote": "love myself the way I love them",
            "reason": "",
        },
        {
            "name": "Money",
            "today_line": "Before you buy, ask: do I want this, or a better mood?",
            "source_quote": "",
            "reason": "₪86 spent so far today",
        },
        {
            "name": "Body",
            "today_line": "Move because it feels good, not because you must.",
            "source_quote": "I want to move because it feels good",
            "reason": "",
        },
    ]
}


def test_save_versions_and_history(client: TestClient, db: Any, claude: FakeClaude) -> None:
    _, headers = make_user(db, "eva@example.com", "Eva")
    assert client.get("/api/manifesto", headers=headers).json()["version"] == 0

    claude.replies.append(GOOD)
    saved = client.put("/api/manifesto", headers=headers, json={"text": TEXT}).json()
    assert saved["manifesto"]["version"] == 1
    assert saved["manifesto"]["word_count"] == len(TEXT.split())
    assert [p["name"] for p in saved["pillars"]] == ["Love", "Money", "Body"]

    # Saving the same text again isn't a new version and doesn't call Claude.
    client.put("/api/manifesto", headers=headers, json={"text": TEXT + "  "})
    assert len(claude.calls) == 1

    claude.replies.append(GOOD)
    assert (
        client.put(
            "/api/manifesto", headers=headers, json={"text": TEXT + " I finish what I start."}
        ).json()["manifesto"]["version"]
        == 2
    )
    assert db.scalar(select(func.count()).select_from(Manifesto)) == 2  # history kept


def test_blank_and_too_long_are_refused(client: TestClient, db: Any) -> None:
    _, headers = make_user(db, "eva@example.com", "Eva")
    assert client.put("/api/manifesto", headers=headers, json={"text": "   "}).status_code == 422
    assert (
        client.put("/api/manifesto", headers=headers, json={"text": "word " * 1501}).status_code
        == 422
    )


def test_pillar_rules_are_enforced(claude: FakeClaude) -> None:
    raw = {
        "pillars": [
            {
                "name": "love",
                "today_line": "Call your mom tonight.",
                "source_quote": "people I love",
                "reason": "",
            },
            {
                "name": "Mind",
                "today_line": " ".join(["word"] * 15),
                "source_quote": "",
                "reason": "x",
            },
            {
                "name": "Money",
                "today_line": "Spend on purpose.",
                "source_quote": "never waste a shekel",
                "reason": "",
            },
            {"name": "Love", "today_line": "A duplicate pillar.", "source_quote": "", "reason": ""},
        ]
    }
    drafts = pillars.validate(raw, TEXT)
    assert [d.name for d in drafts] == ["Love", "Money"]  # 15 words dropped, duplicate dropped
    assert drafts[0].source_quote == "people I love"
    assert drafts[1].source_quote is None  # not their words, so not shown as a quote


def test_pillars_are_made_once_a_day(client: TestClient, db: Any, claude: FakeClaude) -> None:
    _, headers = make_user(db, "eva@example.com", "Eva")
    claude.replies.append(GOOD)
    client.put("/api/manifesto", headers=headers, json={"text": TEXT})
    client.get("/api/pillars/today", headers=headers)
    client.get("/api/pillars/today", headers=headers)
    assert len(claude.calls) == 1
    assert claude.calls[0]["model"] == "claude-opus-5-5"
    assert "Manifesto:\n" + TEXT in claude.calls[0]["content"]


def test_today_facts_come_from_code(client: TestClient, db: Any, claude: FakeClaude) -> None:
    user, headers = make_user(db, "eva@example.com", "Eva")
    money.seed_default_categories(db, user)
    client.post("/api/expenses/quick", headers=headers, json={"text": "coffee 18"})
    client.post("/api/tasks", headers=headers, json={"text": "call mom"})
    facts = pillars.today_facts(db, user, money.local_today(user))
    assert "Spent so far today: ₪18." in facts
    assert "Things still on their to-do list: 1." in facts


def test_without_claude_the_manifesto_speaks_for_itself(client: TestClient, db: Any) -> None:
    _, headers = make_user(db, "eva@example.com", "Eva")
    saved = client.put("/api/manifesto", headers=headers, json={"text": TEXT}).json()
    lines = [p["today_line"] for p in saved["pillars"]]
    assert lines == [
        "I want to move because it feels good."
    ]  # the only sentence of 14 words or fewer
    assert saved["pillars"][0]["source_quote"] is None


def test_im_on_it(client: TestClient, db: Any, claude: FakeClaude) -> None:
    _, eva = make_user(db, "eva@example.com", "Eva")
    _, noa = make_user(db, "noa@example.com", "Noa")
    claude.replies.append(GOOD)
    pillar = client.put("/api/manifesto", headers=eva, json={"text": TEXT}).json()["pillars"][0]
    assert client.post(f"/api/pillars/{pillar['id']}/commit", headers=noa).status_code == 404
    assert (
        client.post(f"/api/pillars/{pillar['id']}/commit", headers=eva).json()["committed"] is True
    )


def test_manifestos_are_private(client: TestClient, db: Any, claude: FakeClaude) -> None:
    _, eva = make_user(db, "eva@example.com", "Eva")
    _, noa = make_user(db, "noa@example.com", "Noa")
    claude.replies.append(GOOD)
    client.put("/api/manifesto", headers=eva, json={"text": TEXT})
    assert client.get("/api/manifesto", headers=noa).json()["text"] == ""
    assert client.get("/api/pillars/today", headers=noa).json() == []


# Reminders from pillars


def _with_pillars(client: TestClient, db: Any, claude: FakeClaude) -> User:
    user, headers = make_user(db, "eva@example.com", "Eva")
    user_settings.update_for_user(
        db, user, SettingsUpdate(reminder_times=[time(8, 0), time(13, 0)])
    )
    claude.replies.append(GOOD)
    client.put("/api/manifesto", headers=headers, json={"text": TEXT})
    return user


def test_claude_picks_the_pillar_for_a_reminder(
    client: TestClient, db: Any, claude: FakeClaude, monkeypatch: pytest.MonkeyPatch
) -> None:
    user = _with_pillars(client, db, claude)
    monkeypatch.setattr(reminders, "style_for", lambda day, slot: "me")
    claude.replies.append({"pillar": "Money", "body": "One question before any purchase today."})
    title, body = reminders.pillar_text(db, user, user.settings.reminder_tone, time(13, 0), 1)  # type: ignore[misc, union-attr]
    assert (title, body) == ("From your Money pillar", "One question before any purchase today.")
    sent = claude.calls[-1]
    assert sent["schema"]["properties"]["pillar"]["enum"] == ["Love", "Money", "Body"]
    assert f"Their manifesto:\n{TEXT}" in sent["content"]
    assert "Reminders already sent today:\n- none" in sent["content"]
    assert "Inspire, don't instruct" in sent["system"]
    assert sent["content"].endswith("Style: me")


def test_a_reminder_asks_claude_once_in_its_catch_up_window(
    client: TestClient, db: Any, claude: FakeClaude, monkeypatch: pytest.MonkeyPatch
) -> None:
    user = _with_pillars(client, db, claude)
    monkeypatch.setattr(reminders, "style_for", lambda day, slot: "me")
    claude.replies.append({"pillar": "Love", "body": "I make room for the people I love."})
    before = len(claude.calls)
    tz = ZoneInfo(user.timezone)
    one_pm = datetime.combine(money.local_today(user), time(13, 0), tz).astimezone(UTC)
    assert reminders.send_due(db, one_pm) == 1
    for minute in (1, 2, 5, 9):  # the scheduler runs every minute
        assert reminders.send_due(db, one_pm + timedelta(minutes=minute)) == 0
    assert len(claude.calls) == before + 1


def test_background_jobs_leave_room_for_what_the_user_does(
    client: TestClient, db: Any, claude: FakeClaude, monkeypatch: pytest.MonkeyPatch
) -> None:
    user, _ = make_user(db, "eva@example.com", "Eva")
    monkeypatch.setattr(get_settings(), "daily_ai_call_limit", 6)
    ask = lambda job: agent.ask(db, user, job, system="s", content="c", max_tokens=10)  # noqa: E731
    claude.replies.extend([{"ok": 1}] * 10)
    assert all(ask("reminder") for _ in range(4))
    assert ask("reminder") is None  # background stops at two thirds
    assert ask("food_photo") and ask("food")  # the rest is for the user
    assert ask("food_photo") is None
    assert agent.limit_reached(db, user)


def test_reminders_take_turns_between_styles() -> None:
    day = date(2026, 11, 1)
    assert {reminders.style_for(day, slot) for slot in range(3)} == {"me", "why", "quote"}


def test_a_quote_reminder_is_a_real_quote_claude_only_picks(
    client: TestClient, db: Any, claude: FakeClaude, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.services import quotes

    user = _with_pillars(client, db, claude)
    monkeypatch.setattr(reminders, "style_for", lambda day, slot: "quote")
    claude.replies.append({"pillar": "Love", "quote_id": "lorde-care"})
    title, body = reminders.pillar_text(db, user, user.settings.reminder_tone, time(13, 0), 1)  # type: ignore[misc, union-attr]
    assert title == "From your Love pillar"
    assert body == quotes.as_body(quotes.BY_ID["lorde-care"])
    assert "Audre Lorde" in body
    enum = claude.calls[-1]["schema"]["properties"]["quote_id"]["enum"]
    assert set(enum) == {q.id for q in quotes.QUOTES}


def test_without_claude_a_quote_reminder_is_still_a_real_quote(
    client: TestClient, db: Any, claude: FakeClaude, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.services import quotes

    user = _with_pillars(client, db, claude)
    monkeypatch.setattr(reminders, "style_for", lambda day, slot: "quote")
    monkeypatch.setattr(get_settings(), "anthropic_api_key", "")
    _, body = reminders.pillar_text(db, user, user.settings.reminder_tone, time(8, 0), 0)  # type: ignore[misc, union-attr]
    assert body in {quotes.as_body(q) for q in quotes.QUOTES}


def test_without_claude_reminders_take_turns(
    client: TestClient, db: Any, claude: FakeClaude, monkeypatch: pytest.MonkeyPatch
) -> None:
    user = _with_pillars(client, db, claude)
    monkeypatch.setattr(get_settings(), "anthropic_api_key", "")
    monkeypatch.setattr(reminders, "style_for", lambda day, slot: "me")
    tz = ZoneInfo(user.timezone)
    eight = datetime.combine(money.local_today(user), time(8, 0, 30), tz).astimezone(UTC)
    if eight > datetime.now(UTC):
        pytest.skip("needs 8 AM to have passed today")
    reminders.send_due(db, eight)
    n = db.scalar(select(Notification))
    # Without Claude, the body is one of their own manifesto sentences, not a task-like line.
    assert n.title == "From your Love pillar"
    assert n.body in reminders._manifesto_lines(TEXT)


def test_morning_job_makes_pillars_at_six(client: TestClient, db: Any, claude: FakeClaude) -> None:
    user, headers = make_user(db, "eva@example.com", "Eva")
    claude.replies.append(GOOD)
    client.put("/api/manifesto", headers=headers, json={"text": TEXT})
    tomorrow = money.local_today(user) + timedelta(days=1)
    tz = ZoneInfo(user.timezone)
    claude.replies.append(GOOD)
    assert pillars.run_morning(db, datetime.combine(tomorrow, time(5, 30), tz).astimezone(UTC)) == 0
    assert pillars.run_morning(db, datetime.combine(tomorrow, time(6, 1), tz).astimezone(UTC)) == 1
    assert db.scalar(select(func.count()).select_from(Pillar).where(Pillar.date == tomorrow)) == 3


def test_two_requests_at_once_make_one_set(db: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    import threading
    import time as clock

    from app.db import SessionLocal
    from app.services import manifesto

    user, _ = make_user(db, "eva@example.com", "Eva")
    manifesto.save(db, user, TEXT)
    calls: list[int] = []

    def slow_send(
        model: str, system: str, content: str, max_tokens: int, schema: Any
    ) -> agent.Reply:
        calls.append(1)
        clock.sleep(0.3)
        return agent.Reply(json.dumps(GOOD), "end_turn", 10, 10)

    monkeypatch.setattr(agent, "_send", slow_send)
    monkeypatch.setattr(get_settings(), "anthropic_api_key", "test")

    def ask() -> None:
        with SessionLocal() as session:
            pillars.today(session, session.get(User, user.id))  # type: ignore[arg-type]

    threads = [threading.Thread(target=ask) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(calls) == 1
    assert db.scalar(select(func.count()).select_from(Pillar)) == 3
