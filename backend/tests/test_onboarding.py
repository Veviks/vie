import json
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.config import get_settings
from app.models import Category, Manifesto, RoutineItem, User, UserSettings
from app.services import agent, onboarding
from app.services import questionnaire as q
from tests.conftest import make_user

ANSWERS: dict[str, Any] = {
    "name": "Noa",
    "focus_areas": ["Money", "Body", "Love"],
    "wake_time": "7:00 AM",
    "sleep_time": "11:00 PM",
    "work_schedule": "Sun to Thu, 9 to 6",
    "fixed_bills": "Rent 4,200, phone 60",
    "money_goes": ["Groceries", "Eating out", "Shopping"],
    "impulse_triggers": ["Late at night", "When I'm bored"],
    "savings_goal": "₪20,000 for a trip",
    "income": "12,000",
    "harshness": "brutal",
    "fitness_goal": "Feel stronger",
    "fitness_level": "Getting back into it",
    "workout_days": "Sunday and Tuesday evenings",
    "workout_location": ["Home"],
    "equipment": "A mat",
    "enjoy": ["Pilates", "Walking"],
    "limitations": "Nothing",
    "meals_pattern": "Three meals",
    "food_likes": "Shakshuka",
    "food_avoids": "Nothing",
    "food_change": "Cook more",
    "hard_now": "Work is a lot",
    "want_more": "Calm mornings",
    "people": "My sister",
    "self_talk": "Like a friend",
}


def walk(client: TestClient, headers: dict[str, str], until: str | None = None) -> dict[str, Any]:
    state = client.get("/api/onboarding", headers=headers).json()
    while state["step"] == "chat":
        key = state["question"]["key"]
        if key == until:
            return state
        value = ANSWERS.get(key, "More detail")
        state = client.post(
            "/api/onboarding/answer", headers=headers, json={"key": key, "value": value}
        ).json()
    return state


def fake_claude(monkeypatch: pytest.MonkeyPatch, replies: dict[str, Any]) -> list[str]:
    """Answers each job by which system prompt it got."""
    seen: list[str] = []

    def send(model: str, system: str, content: str, max_tokens: int, schema: Any) -> agent.Reply:
        seen.append(content)
        for marker, reply in replies.items():
            if marker in system:
                return agent.Reply(json.dumps(reply), "end_turn", 100, 50)
        raise AssertionError("unexpected prompt")

    monkeypatch.setattr(agent, "_send", send)
    monkeypatch.setattr(get_settings(), "anthropic_api_key", "test")
    return seen


def test_the_chat_walks_the_checklist(client: TestClient, db: Any) -> None:
    user, headers = make_user(db, "noa@example.com", "Noa Levi")
    state = client.get("/api/onboarding", headers=headers).json()
    assert (state["step"], state["section"], state["question"]["key"]) == ("chat", 0, "name")
    assert state["transcript"][0]["text"] == "Let's start with you."
    assert state["sections"][-1] == "Connect"

    state = walk(client, headers, until="harshness")
    assert state["section"] == 1
    assert state["question"]["samples"]["brutal"].startswith("No.")
    shown = [m["text"] for m in state["transcript"] if m["role"] == "me"]
    assert "7:00 AM" in shown and "₪12,000" in shown
    assert "Late at night and when I'm bored" in shown

    state = walk(client, headers)
    assert (state["step"], state["section"], state["question"]) == ("manifesto", 5, None)
    stored = onboarding.get(db, user).answers
    assert stored["wake_time"] == "07:00" and stored["income"] == 1_200_000
    db.refresh(user)
    assert user.name == "Noa"


@pytest.mark.parametrize(
    ("key", "value", "message"),
    [
        ("wake_time", "whenever", "Write a time"),
        ("wake_time", "25:00", "Write a time"),
        ("income", "lots", "Write an amount"),
        ("harshness", "mean", "Pick one"),
        ("focus_areas", [], "Pick at least one"),
    ],
)
def test_answers_are_validated(
    client: TestClient, db: Any, key: str, value: Any, message: str
) -> None:
    _, headers = make_user(db, "noa@example.com", "Noa")
    walk(client, headers, until=key)
    bad = client.post("/api/onboarding/answer", headers=headers, json={"key": key, "value": value})
    assert bad.status_code == 422
    assert bad.json()["message"].startswith(message)


def test_times_and_money_are_read_loosely() -> None:
    assert q.parse_time("7").strftime("%H:%M") == "07:00"
    assert q.parse_time("6:30 pm").strftime("%H:%M") == "18:30"
    assert q.parse_time("12 AM").strftime("%H:%M") == "00:00"
    assert q.parse_time("19.45").strftime("%H:%M") == "19:45"
    assert q.parse_money("12k") == 1_200_000
    assert q.parse_money("₪12,000") == 1_200_000


def test_stale_answers_skip_and_back(client: TestClient, db: Any) -> None:
    user, headers = make_user(db, "noa@example.com", "Noa")
    walk(client, headers, until="fixed_bills")
    stale = client.post(
        "/api/onboarding/answer", headers=headers, json={"key": "name", "value": "X"}
    )
    assert stale.status_code == 409

    state = client.post("/api/onboarding/skip", headers=headers, json={"key": "fixed_bills"}).json()
    assert state["question"]["key"] == "money_goes"
    assert state["transcript"][-2] == {"role": "me", "text": "Skipped", "skipped": True}

    state = client.post("/api/onboarding/back", headers=headers).json()
    assert state["question"]["key"] == "fixed_bills"
    state = client.post("/api/onboarding/back", headers=headers).json()
    assert state["question"]["key"] == "work_schedule"
    assert "work_schedule" not in onboarding.get(db, user).answers
    assert state["transcript"][-1]["text"] == q.BY_KEY["work_schedule"].prompt


def test_claude_replies_and_follows_up_only_where_setup_needs_it(
    client: TestClient, db: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, headers = make_user(db, "noa@example.com", "Noa")
    seen = fake_claude(
        monkeypatch,
        {"onboarding chat": {"reply": "Nice to meet you, Noa.", "follow_up": "Which days?"}},
    )
    state = client.post(
        "/api/onboarding/answer", headers=headers, json={"key": "name", "value": "Noa"}
    ).json()
    assert state["transcript"][-2]["text"] == "Nice to meet you, Noa."
    assert state["question"]["key"] == "focus_areas"  # no follow-up on a name
    assert "Their answer: Noa" in seen[0] and "Follow-up allowed: no" in seen[0]

    state = walk(client, headers, until="workout_days")
    state = client.post(
        "/api/onboarding/answer",
        headers=headers,
        json={"key": "workout_days", "value": "evenings"},
    ).json()
    assert "Follow-up allowed: yes" in seen[-1]
    assert state["question"]["key"] == "workout_days:more"
    assert state["transcript"][-1]["text"] == "Which days?"

    state = client.post(
        "/api/onboarding/answer",
        headers=headers,
        json={"key": "workout_days:more", "value": "Sun and Tue after 7"},
    ).json()
    assert state["question"]["key"] == "workout_location"  # chips: no Claude call
    assert "Sun and Tue after 7" in onboarding._summary(onboarding.get(db, _user(db)), _user(db))


def _user(db: Any) -> User:
    return db.scalar(select(User).where(User.email == "noa@example.com"))


def test_claude_down_still_works(
    client: TestClient, db: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, headers = make_user(db, "noa@example.com", "Noa")
    monkeypatch.setattr(get_settings(), "anthropic_api_key", "test")

    def down(*a: Any, **k: Any) -> agent.Reply:
        import anthropic
        import httpx

        raise anthropic.APIConnectionError(request=httpx.Request("POST", "https://x"))

    monkeypatch.setattr(agent, "_send", down)
    state = walk(client, headers)
    assert state["step"] == "manifesto"
    draft = client.post("/api/onboarding/draft", headers=headers, json={}).json()["draft"]
    assert draft["text"].startswith(
        "I want to know where my money goes, "
        "and stop buying things late at night or when I'm bored."
    )
    assert "My sister" in draft["text"]
    assert [p["name"] for p in draft["pillars"]][0] == "Love"


DRAFT = {
    "manifesto": "I want to know where my money goes and stop shopping late at night. "
    "I want to feel strong in my body. I want calm mornings and more time with my sister. "
    "On hard days I talk to myself like a friend would.",
    "pillars": [
        {"name": "money", "line": "Want it, or need it?"},
        {"name": "Body", "line": "Feel strong, one Pilates class at a time."},
        {"name": "Mind", "line": "This line is far too long to ever fit on the card at all"},
    ],
}

SETUP = {
    "budgets": [
        {"category": "Groceries", "shekels": 2030},
        {"category": "Eating out", "shekels": 6000},
        {"category": "Shopping", "shekels": 4000},
        {"category": "groceries", "shekels": 100},
    ],
    "routine": [
        {"weekday": "Sunday", "name": "Pilates", "time": "19:00", "minutes": 50, "exercises": []},
        {"weekday": "Tuesday", "name": "Walk", "time": "6:30 PM", "minutes": 40, "exercises": []},
        {"weekday": "Tuesday", "name": "Again", "time": "8:00", "minutes": 40, "exercises": []},
        {"weekday": "Funday", "name": "Nope", "time": "8:00", "minutes": 40, "exercises": []},
    ],
    "reminder_tone": "tough_love",
}


def test_draft_setup_and_approval(
    client: TestClient, db: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    user, headers = make_user(db, "noa@example.com", "Noa")
    seen = fake_claude(
        monkeypatch,
        {
            "onboarding chat": {"reply": "", "follow_up": ""},
            "first draft": DRAFT,
            "starting setup": SETUP,
        },
    )
    walk(client, headers)
    state = client.post("/api/onboarding/draft", headers=headers, json={}).json()
    draft = state["draft"]
    assert draft["number"] == 1
    assert [p["name"] for p in draft["pillars"]] == ["Money", "Body", "Love"]  # long line dropped
    assert "Income" not in seen[-1] and "₪12,000 a month" in seen[-1]

    again = client.post("/api/onboarding/draft", headers=headers, json={"note": "Shorter"}).json()
    assert again["draft"]["number"] == 2
    assert "previous draft" in seen[-1] and "What they want changed: Shorter" in seen[-1]

    state = client.post(
        "/api/onboarding/manifesto", headers=headers, json={"text": DRAFT["manifesto"]}
    ).json()
    assert state["step"] == "setup" and state["section"] == 6
    setup = state["setup"]
    # ₪12,000 income caps budgets at ₪10,200; ₪12,000 proposed gets scaled down.
    assert sum(b["amount"] for b in setup["budgets"]) <= 1_020_000
    assert [b["name"] for b in setup["budgets"]] == ["Groceries", "Eating out", "Shopping"]
    assert all(b["amount"] % 5000 == 0 for b in setup["budgets"])
    assert [(r["weekday"], r["time"]) for r in setup["routine"]] == [(1, "18:30"), (6, "19:00")]
    assert setup["reminders"] == {
        "times": ["08:00", "13:00", "21:30"],
        "tone": "balanced",  # "Like a friend" beats Claude's guess
        "harshness": "brutal",
        "quiet_start": "23:00",
        "quiet_end": "07:00",
    }
    assert setup["pillars"] == ["Money", "Body", "Love"]
    assert db.scalar(select(Manifesto.text).where(Manifesto.user_id == user.id)).startswith(
        "I want to know"
    )
    # Nothing is written until it's approved
    assert db.scalar(select(RoutineItem).where(RoutineItem.user_id == user.id)) is None

    edited = [{"name": "Groceries", "amount": 123400}, {"name": "Books", "amount": 20000}]
    state = client.post(
        "/api/onboarding/setup/budgets", headers=headers, json={"value": edited}
    ).json()
    assert state["setup"]["approved"]["budgets"] is True
    budgets = {
        c.name: c.monthly_budget
        for c in db.scalars(select(Category).where(Category.user_id == user.id))
    }
    assert budgets == {"Groceries": 123400, "Books": 20000}

    client.post("/api/onboarding/setup/routine", headers=headers, json={})
    routine = db.scalars(select(RoutineItem).where(RoutineItem.user_id == user.id)).all()
    assert sorted(r.workout_type for r in routine) == ["Pilates", "Walk"]

    approved = client.post("/api/onboarding/setup/reminders", headers=headers, json={})
    assert approved.status_code == 200, approved.json()
    db.expire_all()
    settings = db.scalar(select(UserSettings).where(UserSettings.user_id == user.id))
    assert [t.strftime("%H:%M") for t in settings.reminder_times] == ["08:00", "13:00", "21:30"]
    assert settings.money_harshness.value == "brutal"
    assert settings.quiet_hours_start.strftime("%H:%M") == "23:00"
    assert settings.wake_time.strftime("%H:%M") == "07:00"

    assert client.get("/api/me", headers=headers).json()["needs_onboarding"] is True
    done = client.post("/api/onboarding/complete", headers=headers).json()
    assert done["step"] == "done"
    assert client.get("/api/me", headers=headers).json()["needs_onboarding"] is False


def test_bad_edits_are_refused(
    client: TestClient, db: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, headers = make_user(db, "noa@example.com", "Noa")
    fake_claude(
        monkeypatch,
        {
            "onboarding chat": {"reply": "", "follow_up": ""},
            "first draft": DRAFT,
            "starting setup": SETUP,
        },
    )
    walk(client, headers)
    client.post("/api/onboarding/draft", headers=headers, json={})
    assert client.post("/api/onboarding/setup/budgets", headers=headers, json={}).status_code == 409
    client.post("/api/onboarding/manifesto", headers=headers, json={"text": DRAFT["manifesto"]})
    twice = [
        {"weekday": 0, "workout_type": "A", "time": "8:00", "duration_min": 30, "exercises": []},
        {"weekday": 0, "workout_type": "B", "time": "9:00", "duration_min": 30, "exercises": []},
    ]
    res = client.post("/api/onboarding/setup/routine", headers=headers, json={"value": twice})
    assert res.status_code == 422 and res.json()["message"] == "Keep it to one workout a day."
    nameless = [{"weekday": 0, "workout_type": " ", "time": "", "duration_min": 30}]
    res = client.post("/api/onboarding/setup/routine", headers=headers, json={"value": nameless})
    assert res.status_code == 422 and res.json()["message"].startswith("Give the workout a name")
    assert client.post("/api/onboarding/setup/money", headers=headers, json={}).status_code == 422
    assert (
        client.post("/api/onboarding/manifesto", headers=headers, json={"text": "hi"}).status_code
        == 422
    )


def test_late_sleepers_get_sensible_reminders() -> None:
    r = onboarding.reminders_for({"wake_time": "09:00", "sleep_time": "01:00"}, None)
    assert r["times"] == ["10:00", "13:00", "23:30"]
    assert (r["quiet_start"], r["quiet_end"]) == ("01:00", "09:00")


def test_users_never_see_each_others_onboarding(client: TestClient, db: Any) -> None:
    _, noa = make_user(db, "noa@example.com", "Noa")
    _, dana = make_user(db, "dana@example.com", "Dana")
    walk(client, noa, until="income")
    dana_state = client.get("/api/onboarding", headers=dana).json()
    assert dana_state["question"]["key"] == "name"
    assert all("Noa" not in m["text"] for m in dana_state["transcript"])
    stale = client.post(
        "/api/onboarding/answer", headers=dana, json={"key": "income", "value": "5"}
    )
    assert stale.status_code == 409
    assert client.get("/api/onboarding", headers=noa).json()["question"]["key"] == "income"
    assert db.scalar(select(User.name).where(User.email == "dana@example.com")) == "Dana"
