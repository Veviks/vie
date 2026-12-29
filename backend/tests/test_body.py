from datetime import UTC, date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.config import get_settings
from app.models import MealType, Notification, NotificationType, User
from app.services import agent, body, calendar, pillars, push, workouts
from tests.conftest import make_user
from tests.test_calendar import FakeGoogle, connect, timed
from tests.test_calendar import google as google  # noqa: F401  (fixture)

IL = ZoneInfo("Asia/Jerusalem")
MONDAY = date(2026, 10, 5)

LOWER = {
    "weekday": 0,
    "workout_type": "Lower body",
    "time": "18:00",
    "duration_min": 45,
    "exercises": [
        {"name": "Squats", "sets": 3, "reps": "12"},
        {"name": "Glute bridge", "sets": 3, "reps": "15"},
    ],
}


def add(db: Any, user: User, weekday: int, name: str, at: time | None = time(18)) -> Any:
    return body.save_item(
        db,
        user,
        weekday=weekday,
        workout_type=name,
        at=at,
        duration_min=45,
        exercises=[{"name": "Squats", "sets": 3, "reps": "12"}],
    )


def test_routine_crud_and_validation(client: TestClient, db: Any) -> None:
    make_user(db, "eva@example.com", "Eva")
    _, headers = make_user(db, "eva2@example.com", "Eva")
    made = client.post("/api/body/routine", headers=headers, json=LOWER)
    assert made.status_code == 201
    item = made.json()
    assert item["time"] == "18:00:00" and len(item["exercises"]) == 2

    changed = client.put(
        f"/api/body/routine/{item['id']}",
        headers=headers,
        json={**LOWER, "workout_type": "  Legs   and glutes ", "exercises": []},
    ).json()
    assert changed["workout_type"] == "Legs and glutes" and changed["exercises"] == []

    bad = [
        {**LOWER, "weekday": 7},
        {**LOWER, "duration_min": 2},
        {**LOWER, "workout_type": "   "},
        {**LOWER, "exercises": [{"name": "Squats", "sets": 50}]},
    ]
    for payload in bad:
        assert client.post("/api/body/routine", headers=headers, json=payload).status_code == 422

    # Saved workouts are templates: two on one day, or none with a day, are fine.
    run = client.post("/api/body/routine", headers=headers, json={**LOWER, "workout_type": "Run"})
    assert run.status_code == 201
    anyday = client.post(
        "/api/body/routine",
        headers=headers,
        json={**LOWER, "weekday": None, "workout_type": "Yoga"},
    ).json()
    assert (anyday["weekday"], anyday["time"]) == (None, None)  # no usual time without a day
    assert len(client.get("/api/body/routine", headers=headers).json()) == 3
    assert client.delete(f"/api/body/routine/{item['id']}", headers=headers).status_code == 204
    assert len(client.get("/api/body/routine", headers=headers).json()) == 2


def test_log_any_workout_any_time(client: TestClient, db: Any) -> None:
    user, headers = make_user(db, "eva@example.com", "Eva")
    today = datetime.now(IL).date()
    lower = add(db, user, (today.weekday() + 3) % 7, "Lower body")

    # From a saved workout: its name and length come along.
    a = client.post(
        "/api/body/workouts",
        headers=headers,
        json={"date": today.isoformat(), "routine_item_id": lower.id},
    ).json()
    assert (a["workout_type"], a["duration_min"]) == ("Lower body", 45)
    # Typed freely, twice in one day, with a note; and one from yesterday.
    b = client.post(
        "/api/body/workouts",
        headers=headers,
        json={"date": today.isoformat(), "workout_type": " pilates ", "notes": "reformer"},
    ).json()
    assert (b["workout_type"], b["duration_min"], b["notes"]) == ("pilates", None, "reformer")
    yesterday = (today - timedelta(days=1)).isoformat()
    client.post(
        "/api/body/workouts", headers=headers, json={"date": yesterday, "workout_type": "Run"}
    )

    bad = [
        {"date": (today + timedelta(days=1)).isoformat(), "workout_type": "Run"},
        {"date": today.isoformat(), "workout_type": "   "},
        {"date": today.isoformat(), "workout_type": "Run", "duration_min": 2},
        {"date": (today - timedelta(days=90)).isoformat(), "workout_type": "Run"},
    ]
    for payload in bad:
        assert client.post("/api/body/workouts", headers=headers, json=payload).status_code == 422

    changed = client.put(
        f"/api/body/workouts/{b['id']}",
        headers=headers,
        json={"date": today.isoformat(), "workout_type": "Reformer pilates", "duration_min": 50},
    ).json()
    assert (changed["workout_type"], changed["duration_min"], changed["notes"]) == (
        "Reformer pilates",
        50,
        None,
    )
    listed = client.get("/api/body/workouts", headers=headers).json()
    assert [w["workout_type"] for w in listed][-1] == "Run"  # newest first
    assert client.delete(f"/api/body/workouts/{a['id']}", headers=headers).status_code == 204
    assert len(client.get("/api/body/workouts", headers=headers).json()) == 2


def test_today_endpoint(client: TestClient, db: Any) -> None:
    user, headers = make_user(db, "eva@example.com", "Eva")
    today = datetime.now(IL).date()
    add(db, user, today.weekday(), "Lower body", at=None)
    assert (
        client.patch("/api/settings", headers=headers, json={"weekly_workout_goal": 4}).status_code
        == 200
    )
    data = client.get("/api/body/today", headers=headers).json()
    assert data["suggestion"]["workout_type"] == "Lower body"
    assert (data["done_this_week"], data["goal"]) == (0, 4)
    assert data["week"][today.weekday()]["usual"]["workout_type"] == "Lower body"
    assert data["tip"] is None  # no time, so no "before your workout" tip

    # Doing something else counts too, and the suggestion steps aside.
    client.post(
        "/api/body/workouts",
        headers=headers,
        json={"date": today.isoformat(), "workout_type": "Long walk"},
    )
    data = client.get("/api/body/today", headers=headers).json()
    assert (data["done_this_week"], data["suggestion"]) == (1, None)
    assert data["week"][today.weekday()]["workouts"][0]["workout_type"] == "Long walk"


def test_old_done_sessions_become_logs_and_goal_comes_from_routine(db: Any) -> None:
    """The migration's SQL, run against today's tables."""
    import importlib.util
    from pathlib import Path

    from sqlalchemy import text

    from app.models import SessionStatus, WorkoutSession

    user, _ = make_user(db, "eva@example.com", "Eva")
    lower = add(db, user, 0, "Lower body")
    add(db, user, 2, "Upper body")
    db.add(
        WorkoutSession(
            user_id=user.id, date=MONDAY, routine_item_id=lower.id, status=SessionStatus.done
        )
    )
    db.add(
        WorkoutSession(
            user_id=user.id,
            date=MONDAY + timedelta(days=2),
            routine_item_id=lower.id,
            status=SessionStatus.skipped,
        )
    )
    db.commit()
    path = next(Path("alembic/versions").glob("*_flexible_workouts.py"))
    spec = importlib.util.spec_from_file_location("m", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    statements: list[str] = []

    class Op:
        def __getattr__(self, name: str) -> Any:
            return (
                (lambda sql: statements.append(sql))
                if name == "execute"
                else (lambda *a, **k: None)
            )

    spec.loader.exec_module(module)
    module.op = Op()
    module.upgrade()
    for sql in statements:
        db.execute(text(sql))
    db.commit()
    logs = body.logs_between(db, user, MONDAY, MONDAY + timedelta(days=6))
    assert [(w.date, w.workout_type) for w in logs] == [(MONDAY, "Lower body")]
    assert body.weekly_goal(db, user) == 2


def test_meals(client: TestClient, db: Any) -> None:
    _, headers = make_user(db, "eva@example.com", "Eva")
    breakfast = datetime(2026, 10, 7, 8, 30, tzinfo=IL).isoformat()
    late = datetime(2026, 10, 7, 23, 0, tzinfo=IL).isoformat()
    m = client.post(
        "/api/body/meals",
        headers=headers,
        json={"description": "yogurt, granola", "eaten_at": breakfast, "feeling": "Energized"},
    ).json()
    assert (m["meal_type"], m["feeling"]) == ("breakfast", "energized")
    snack = client.post(
        "/api/body/meals", headers=headers, json={"description": "toast", "eaten_at": late}
    ).json()
    assert snack["meal_type"] == "snack"

    bad = client.post(
        "/api/body/meals", headers=headers, json={"description": "pasta", "feeling": "guilty"}
    )
    assert bad.status_code == 422

    changed = client.patch(
        f"/api/body/meals/{m['id']}",
        headers=headers,
        json={"meal_type": "lunch", "clear_feeling": True},
    ).json()
    assert (changed["meal_type"], changed["feeling"]) == ("lunch", None)
    assert client.delete(f"/api/body/meals/{m['id']}", headers=headers).status_code == 204


def test_meal_type_by_time() -> None:
    assert body._infer_type(datetime(2026, 10, 7, 7, tzinfo=IL)) == MealType.breakfast
    assert body._infer_type(datetime(2026, 10, 7, 13, tzinfo=IL)) == MealType.lunch
    assert body._infer_type(datetime(2026, 10, 7, 19, tzinfo=IL)) == MealType.dinner
    assert body._infer_type(datetime(2026, 10, 7, 23, tzinfo=IL)) == MealType.snack
    lunch_done = {MealType.lunch}
    assert body._infer_type(datetime(2026, 10, 7, 15, tzinfo=IL), lunch_done) == MealType.snack


def _calls(monkeypatch: pytest.MonkeyPatch, reply: str = "Eat a banana at 4:30.") -> list[str]:
    seen: list[str] = []

    def fake_send(
        model: str, system: str, content: str, max_tokens: int, schema: Any
    ) -> agent.Reply:
        seen.append(content)
        return agent.Reply(reply, "end_turn", 100, 20)

    monkeypatch.setattr(agent, "_send", fake_send)
    monkeypatch.setattr(get_settings(), "anthropic_api_key", "test")
    return seen


def test_tip_is_cached_until_meals_change(db: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    user, _ = make_user(db, "eva@example.com", "Eva")
    add(db, user, MONDAY.weekday(), "Lower body")
    seen = _calls(monkeypatch)
    morning = datetime(2026, 10, 5, 9, tzinfo=IL).astimezone(UTC)

    assert body.tip(db, user, MONDAY, morning) == "Eat a banana at 4:30."
    assert body.tip(db, user, MONDAY, morning) == "Eat a banana at 4:30."
    assert len(seen) == 1
    assert "Lower body at 6:00 PM, 45 minutes" in seen[0]
    assert "calor" not in seen[0].lower()

    body.add_meal(db, user, "pasta", eaten_at=datetime(2026, 10, 5, 13, tzinfo=IL), feeling="heavy")
    body.tip(db, user, MONDAY, morning)
    assert len(seen) == 2
    assert "Lunch at 1:00 PM, felt heavy." in seen[1]
    assert "pasta" not in seen[1]  # only times and feelings go to Claude

    # After it starts, no tip
    assert body.tip(db, user, MONDAY, datetime(2026, 10, 5, 18, 5, tzinfo=IL)) is None


def test_tip_without_claude_is_a_template(db: Any) -> None:
    user, _ = make_user(db, "eva@example.com", "Eva")
    add(db, user, MONDAY.weekday(), "Lower body")
    body.add_meal(db, user, "salad", eaten_at=datetime(2026, 10, 5, 12, tzinfo=IL))
    text = body.tip(db, user, MONDAY, datetime(2026, 10, 5, 13, tzinfo=IL))
    assert text == "Your last meal was at 12:00 PM. A small snack around 4:30 PM will help."


@pytest.fixture
def pushes(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    sent: list[str] = []
    monkeypatch.setattr(push, "_send_one", lambda sub, payload: sent.append(payload))
    monkeypatch.setattr(get_settings(), "vapid_public_key", "pub")
    monkeypatch.setattr(get_settings(), "vapid_private_key", "priv")
    return sent


def test_routine_workout_reminder(db: Any, pushes: list[str]) -> None:
    user, _ = make_user(db, "eva@example.com", "Eva")
    push.subscribe(db, user, "https://push.test/eva", "k", "a", None)
    add(db, user, MONDAY.weekday(), "Lower body")
    start = datetime(2026, 10, 5, 18, tzinfo=IL)
    assert workouts.run(db, (start - timedelta(minutes=45)).astimezone(UTC)) == 0
    assert workouts.run(db, (start - timedelta(minutes=30)).astimezone(UTC)) == 1
    assert workouts.run(db, (start - timedelta(minutes=27)).astimezone(UTC)) == 0
    n = db.scalar(select(Notification).where(Notification.type == NotificationType.before_workout))
    assert n.title == "Lower body at 6 PM"
    assert n.deep_link == "/body"
    assert len(pushes) == 1

    # Once a workout is logged that day, no reminder
    db.add(body.WorkoutLog(user_id=user.id, date=MONDAY + timedelta(days=7), workout_type="Run"))
    db.commit()
    later = datetime(2026, 10, 12, 17, 30, tzinfo=IL).astimezone(UTC)
    assert workouts.run(db, later) == 0


def test_calendar_and_routine_send_once(
    db: Any,
    google: FakeGoogle,  # noqa: F811
    pushes: list[str],
) -> None:
    user, _ = make_user(db, "eva@example.com", "Eva")
    connect(db, user)
    start = datetime.now(IL).replace(second=0, microsecond=0) + timedelta(hours=2)
    add(db, user, start.weekday(), "Lower body", at=(start + timedelta(minutes=15)).time())
    google.items = [timed("w1", "Gym", start)]
    assert workouts.run(db, (start - timedelta(minutes=30)).astimezone(UTC)) == 1
    assert workouts.run(db, (start - timedelta(minutes=15)).astimezone(UTC)) == 0
    titles = list(db.scalars(select(Notification.title)))
    assert titles == [f"Gym at {workouts._time(start)}"]


def test_pillars_see_todays_workout(db: Any) -> None:
    user, _ = make_user(db, "eva@example.com", "Eva")
    add(db, user, MONDAY.weekday(), "Lower body")
    facts = pillars.today_facts(db, user, MONDAY)
    assert "usual workout today, if they feel like it: Lower body at 6:00 PM." in facts
    db.add(body.WorkoutLog(user_id=user.id, date=MONDAY, workout_type="Pilates"))
    db.commit()
    assert "Workouts done today: Pilates." in pillars.today_facts(db, user, MONDAY)


def test_users_never_touch_each_others_body(client: TestClient, db: Any) -> None:
    calendar.clear_cache()
    _, eva = make_user(db, "eva@example.com", "Eva")
    _, noa = make_user(db, "noa@example.com", "Noa")
    item = client.post("/api/body/routine", headers=noa, json=LOWER).json()
    meal = client.post("/api/body/meals", headers=noa, json={"description": "shakshuka"}).json()

    assert client.get("/api/body/routine", headers=eva).json() == []
    assert client.get("/api/body/today", headers=eva).json()["meals"] == []
    assert client.put(f"/api/body/routine/{item['id']}", headers=eva, json=LOWER).status_code == 404
    assert client.delete(f"/api/body/routine/{item['id']}", headers=eva).status_code == 404
    today = datetime.now(IL).date().isoformat()
    log = client.post(
        "/api/body/workouts", headers=noa, json={"date": today, "workout_type": "Run"}
    ).json()
    from_noas = {"date": today, "routine_item_id": item["id"]}
    assert client.post("/api/body/workouts", headers=eva, json=from_noas).status_code == 404
    assert client.get("/api/body/workouts", headers=eva).json() == []
    put = {"date": today, "workout_type": "x"}
    assert client.put(f"/api/body/workouts/{log['id']}", headers=eva, json=put).status_code == 404
    assert client.delete(f"/api/body/workouts/{log['id']}", headers=eva).status_code == 404
    assert (
        client.patch(
            f"/api/body/meals/{meal['id']}", headers=eva, json={"description": "x"}
        ).status_code
        == 404
    )
    assert client.delete(f"/api/body/meals/{meal['id']}", headers=eva).status_code == 404
    assert len(client.get("/api/body/routine", headers=noa).json()) == 1
    assert len(client.get("/api/body/today", headers=noa).json()["meals"]) == 1


@pytest.mark.parametrize(
    ("text", "food", "local"),
    [
        ("at 10 eggs and toast", "eggs and toast", datetime(2026, 10, 24, 10, 0)),
        ("10:30 yogurt", "yogurt", datetime(2026, 10, 24, 10, 30)),
        ("pasta at 21", "pasta", datetime(2026, 10, 23, 21, 0)),  # later than now -> last night
        ("At 7:15am, coffee", "coffee", datetime(2026, 10, 24, 7, 15)),
        ("2 eggs", "2 eggs", datetime(2026, 10, 24, 14, 0)),  # no time -> now
        ("rice bowl", "rice bowl", datetime(2026, 10, 24, 14, 0)),
    ],
)
def test_meal_time_from_text(db: Any, text: str, food: str, local: datetime) -> None:
    user, _ = make_user(db, "eva@example.com", "Eva")
    now = datetime(2026, 10, 24, 14, 0, tzinfo=IL).astimezone(UTC)
    got_food, when = body.meal_time(text, user, now)
    assert got_food == food
    assert when.astimezone(IL).replace(tzinfo=None) == local


def test_meal_time_can_be_set_and_changed(client: TestClient, db: Any) -> None:
    _, headers = make_user(db, "eva@example.com", "Eva")
    m = client.post("/api/body/meals", headers=headers, json={"description": "at 8 oatmeal"}).json()
    assert m["description"] == "oatmeal"
    assert m["meal_type"] == "breakfast"
    later = datetime.now(IL).replace(hour=0, minute=5, second=0, microsecond=0)
    changed = client.patch(
        f"/api/body/meals/{m['id']}", headers=headers, json={"eaten_at": later.isoformat()}
    ).json()
    assert datetime.fromisoformat(changed["eaten_at"]) == later
    future = (datetime.now(UTC) + timedelta(hours=2)).isoformat()
    res = client.patch(f"/api/body/meals/{m['id']}", headers=headers, json={"eaten_at": future})
    assert res.status_code == 422
    assert res.json()["message"].startswith("That time hasn't happened yet")
