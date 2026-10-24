import base64
import json
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.config import get_settings
from app.models import Meal, Notification, NotificationType, User
from app.services import agent, body, food, push
from tests.conftest import make_user

IL = ZoneInfo("Asia/Jerusalem")
PNG = base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"0" * 100).decode()


class FakeClaude:
    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []
        self.estimate: dict[str, Any] = {"items": [], "total": 500, "confidence": 0.8}
        self.photo: dict[str, Any] = {
            "is_food": True,
            "description": "chicken schnitzel, rice and salad",
            "items": [{"name": "schnitzel", "calories": 450}, {"name": "rice", "calories": 250}],
            "total": 700,
            "confidence": 0.6,
        }

    def __call__(
        self, model: str, system: str, content: Any, max_tokens: int, schema: Any
    ) -> agent.Reply:
        self.calls.append({"model": model, "system": system, "content": content})
        if "estimate the calories" in system:
            return agent.Reply(json.dumps(self.estimate), "end_turn", 100, 50)
        if "photo of a meal" in system:
            return agent.Reply(json.dumps(self.photo), "end_turn", 1000, 80)
        return agent.Reply("Plain note from Claude.", "end_turn", 100, 20)


@pytest.fixture
def claude(monkeypatch: pytest.MonkeyPatch) -> FakeClaude:
    fake = FakeClaude()
    monkeypatch.setattr(agent, "_send", fake)
    monkeypatch.setattr(get_settings(), "anthropic_api_key", "test")
    return fake


@pytest.fixture
def pushes(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    sent: list[str] = []
    monkeypatch.setattr(push, "_send_one", lambda sub, payload: sent.append(payload))
    monkeypatch.setattr(get_settings(), "vapid_public_key", "pub")
    monkeypatch.setattr(get_settings(), "vapid_private_key", "priv")
    return sent


def tracker(client: TestClient, db: Any, target: int | None = 1800) -> tuple[User, dict[str, str]]:
    user, headers = make_user(db, "eva@example.com", "Eva")
    res = client.patch(
        "/api/settings",
        headers=headers,
        json={"track_calories": True, **({"calorie_target": target} if target else {})},
    )
    assert res.status_code == 200, res.json()
    db.expire_all()  # the API changed the settings in its own session
    return user, headers


def test_off_by_default_and_never_estimated(
    client: TestClient, db: Any, claude: FakeClaude
) -> None:
    _, headers = make_user(db, "eva@example.com", "Eva")
    assert client.get("/api/settings", headers=headers).json()["track_calories"] is False
    meal = client.post("/api/body/meals", headers=headers, json={"description": "pasta"}).json()
    assert meal["calories"] is None
    assert claude.calls == []
    today = client.get("/api/body/today", headers=headers).json()["calories"]
    assert today == {"tracking": False, "target": None, "eaten": 0, "unknown": 1}


def test_estimates_and_totals(client: TestClient, db: Any, claude: FakeClaude) -> None:
    _, headers = tracker(client, db)
    claude.estimate = {
        "items": [{"name": "shakshuka", "calories": 400}],
        "total": 400,
        "confidence": 0.8,
    }
    meal = client.post("/api/body/meals", headers=headers, json={"description": "shakshuka"}).json()
    assert (meal["calories"], meal["calories_source"]) == (400, "estimate")
    assert claude.calls[-1]["model"] == get_settings().ai_model_food
    assert "Israeli portions" in claude.calls[-1]["system"]

    # Items win over a mis-added total; absurd totals are dropped
    claude.estimate = {
        "items": [{"name": "a", "calories": 300}, {"name": "b", "calories": 300}],
        "total": 1200,
        "confidence": 0.7,
    }
    second = client.post("/api/body/meals", headers=headers, json={"description": "sabich"}).json()
    assert second["calories"] == 600
    claude.estimate = {"items": [], "total": 99999, "confidence": 0.9}
    third = client.post("/api/body/meals", headers=headers, json={"description": "?"}).json()
    assert third["calories"] is None

    today = client.get("/api/body/today", headers=headers).json()["calories"]
    assert today == {"tracking": True, "target": 1800, "eaten": 1000, "unknown": 1}


def test_manual_calories_win(client: TestClient, db: Any, claude: FakeClaude) -> None:
    _, headers = tracker(client, db)
    meal = client.post("/api/body/meals", headers=headers, json={"description": "toast"}).json()
    mine = client.patch(
        f"/api/body/meals/{meal['id']}", headers=headers, json={"calories": 320}
    ).json()
    assert (mine["calories"], mine["calories_source"]) == (320, "manual")
    renamed = client.patch(
        f"/api/body/meals/{meal['id']}", headers=headers, json={"description": "toast with jam"}
    ).json()
    assert renamed["calories"] == 320  # the user's own number is never re-estimated
    cleared = client.patch(
        f"/api/body/meals/{meal['id']}", headers=headers, json={"clear_calories": True}
    ).json()
    assert cleared["calories"] is None
    estimate = client.patch(
        f"/api/body/meals/{meal['id']}", headers=headers, json={"description": "two toasts"}
    ).json()
    assert (estimate["calories"], estimate["calories_source"]) == (500, "estimate")


def test_plate_photo(client: TestClient, db: Any, claude: FakeClaude) -> None:
    _, headers = tracker(client, db)
    meal = client.post(
        "/api/body/meals/photo",
        headers=headers,
        json={"image": PNG, "media_type": "image/png", "note": "lunch"},
    ).json()
    assert (meal["description"], meal["calories"], meal["calories_source"]) == (
        "chicken schnitzel, rice and salad",
        700,
        "photo",
    )
    sent = claude.calls[-1]
    assert sent["model"] == get_settings().ai_model_food_photo
    assert sent["content"][0]["type"] == "image"
    assert sent["content"][1]["text"] == "Their note: lunch"

    claude.photo = {**claude.photo, "is_food": False}
    not_food = client.post(
        "/api/body/meals/photo", headers=headers, json={"image": PNG, "media_type": "image/png"}
    )
    assert not_food.status_code == 422
    assert not_food.json()["message"].startswith("That doesn't look like food")
    for image, kind in (("not base64!!", "image/png"), (PNG, "application/pdf")):
        bad = client.post(
            "/api/body/meals/photo", headers=headers, json={"image": image, "media_type": kind}
        )
        assert bad.status_code == 422
    assert db.scalar(select(Meal).where(Meal.description == "lunch")) is None


def test_over_target_note_once_a_day(
    client: TestClient, db: Any, claude: FakeClaude, pushes: list[str]
) -> None:
    user, headers = tracker(client, db, target=1800)
    push.subscribe(db, user, "https://push.test/eva", "k", "a", None)
    claude.estimate = {"items": [], "total": 1500, "confidence": 0.8}
    client.post("/api/body/meals", headers=headers, json={"description": "big lunch"})
    assert (
        db.scalar(select(Notification).where(Notification.type == NotificationType.food_over))
        is None
    )
    claude.estimate = {"items": [], "total": 600, "confidence": 0.8}
    client.post("/api/body/meals", headers=headers, json={"description": "dinner"})
    claude.estimate = {"items": [], "total": 300, "confidence": 0.8}
    client.post("/api/body/meals", headers=headers, json={"description": "dessert"})
    over = db.scalars(
        select(Notification).where(Notification.type == NotificationType.food_over)
    ).all()
    assert len(over) == 1
    assert over[0].title == "2,100 kcal today"
    alert_call = next(c for c in claude.calls if "one food notification" in c["system"])
    assert "Over by: 300 kcal" in alert_call["content"]
    assert "Never suggest skipping meals" in alert_call["system"]
    inbox = client.get("/api/alerts?kind=food", headers=headers).json()
    kinds = [a["kind"] for d in inbox["days"] for a in d["alerts"]]
    assert kinds == ["food"]


def _at(hour: int, minute: int = 0) -> datetime:
    """A time yesterday, so it's always in the past whenever the tests run."""
    yesterday = datetime.now(IL) - timedelta(days=1)
    return yesterday.replace(hour=hour, minute=minute, second=0, microsecond=0)


def test_gap_and_summary_alerts(client: TestClient, db: Any, claude: FakeClaude) -> None:
    user, headers = tracker(client, db, target=1800)
    claude.estimate = {"items": [], "total": 500, "confidence": 0.8}
    body.add_meal(db, user, "breakfast", eaten_at=_at(8).astimezone(UTC))
    meal = db.scalar(select(Meal))
    meal.calories = 500
    db.commit()

    assert food.check_user(db, user, _at(12).astimezone(UTC)) == 0  # not lunch time yet
    assert food.check_user(db, user, _at(13, 30).astimezone(UTC)) == 1  # lunch time, no lunch
    assert food.check_user(db, user, _at(14).astimezone(UTC)) == 0  # once per meal
    gap = db.scalar(select(Notification).where(Notification.type == NotificationType.food_gap))
    assert gap.title == "Lunch time"

    assert food.check_user(db, user, _at(20, 45).astimezone(UTC)) == 1  # the summary
    assert food.check_user(db, user, _at(21).astimezone(UTC)) == 0
    summary_call = [c for c in claude.calls if "one food notification" in c["system"]][-1]
    assert "Eaten today: 500 kcal." in summary_call["content"]
    assert "well under target" in summary_call["content"]


def test_food_alert_switches(client: TestClient, db: Any, claude: FakeClaude) -> None:
    user, headers = tracker(client, db)
    client.patch(
        "/api/settings",
        headers=headers,
        json={"food_gap_alerts": False, "food_summary_alerts": False},
    )
    db.expire_all()
    body.add_meal(db, user, "breakfast", eaten_at=_at(8).astimezone(UTC))
    assert food.check_user(db, user, _at(14).astimezone(UTC)) == 0
    assert food.check_user(db, user, _at(20, 45).astimezone(UTC)) == 0
    client.patch("/api/settings", headers=headers, json={"track_calories": False})
    db.expire_all()
    assert food.run(db, _at(20, 45).astimezone(UTC)) == 0


def test_target_is_validated(client: TestClient, db: Any) -> None:
    _, headers = make_user(db, "eva@example.com", "Eva")
    for target in (100, 20000):
        res = client.patch("/api/settings", headers=headers, json={"calorie_target": target})
        assert res.status_code == 422


def test_users_never_touch_each_others_meals(
    client: TestClient, db: Any, claude: FakeClaude
) -> None:
    _, eva = tracker(client, db)
    _, noa = make_user(db, "noa@example.com", "Noa")
    meal = client.post("/api/body/meals", headers=noa, json={"description": "salad"}).json()
    res = client.patch(f"/api/body/meals/{meal['id']}", headers=eva, json={"calories": 100})
    assert res.status_code == 404
    assert client.get("/api/body/today", headers=eva).json()["meals"] == []


def test_calorie_formula() -> None:
    from app.services.calorie_plan import calculate

    # Female, 30, 165 cm, 60 kg: resting 10*60 + 6.25*165 - 5*30 - 161 = 1,320
    steady = calculate(
        sex="female",
        age=30,
        height_cm=165,
        weight_kg=60,
        goal="lose",
        goal_pace="steady",
        workouts_per_week=4,
    )
    assert (steady.resting, steady.activity_factor, steady.maintenance) == (1320, 1.55, 2046)
    assert (steady.adjustment, steady.target, steady.floored) == (-500, 1550, False)
    gentle = calculate(
        sex="female",
        age=30,
        height_cm=165,
        weight_kg=60,
        goal="lose",
        goal_pace="gentle",
        workouts_per_week=4,
    )
    assert gentle.target == 1800
    # Male, 35, 180 cm, 80 kg, no workouts, maintain: 1,755 x 1.2 = 2,106 -> 2,100
    keep = calculate(
        sex="male",
        age=35,
        height_cm=180,
        weight_kg=80,
        goal="maintain",
        goal_pace=None,
        workouts_per_week=0,
    )
    assert (keep.resting, keep.target) == (1755, 2100)
    # Never below the safety floor
    low = calculate(
        sex="female",
        age=50,
        height_cm=155,
        weight_kg=50,
        goal="lose",
        goal_pace="steady",
        workouts_per_week=0,
    )
    assert (low.target, low.floored) == (1200, True)


def test_calculated_target_follows_the_routine(
    client: TestClient, db: Any, claude: FakeClaude
) -> None:
    user, headers = tracker(client, db, target=None)
    details = {
        "sex": "female",
        "age": 30,
        "height_cm": 165,
        "weight_kg": 60,
        "goal": "lose",
        "goal_pace": "steady",
    }
    preview = client.post("/api/body/calorie-plan/preview", headers=headers, json=details).json()
    # 1,320 x 1.2 - 500 = 1,084, under her resting 1,320, so the floor holds it at 1,300
    assert (preview["workouts_per_week"], preview["target"], preview["floored"]) == (0, 1300, True)
    assert client.get("/api/body/calorie-plan", headers=headers).json() is None

    client.patch("/api/settings", headers=headers, json={"calorie_mode": "calculated", **details})
    assert client.get("/api/body/today", headers=headers).json()["calories"]["target"] == 1300
    for day in (0, 2, 4):
        client.post(
            "/api/body/routine",
            headers=headers,
            json={"weekday": day, "workout_type": "Strength", "time": "18:00"},
        )
    plan = client.get("/api/body/calorie-plan", headers=headers).json()
    assert (plan["workouts_per_week"], plan["activity_factor"], plan["target"]) == (3, 1.55, 1550)
    assert client.get("/api/body/today", headers=headers).json()["calories"]["target"] == 1550

    bad = client.post("/api/body/calorie-plan/preview", headers=headers, json={**details, "age": 5})
    assert bad.status_code == 422


def test_a_coffee_is_not_lunch(client: TestClient, db: Any, claude: FakeClaude) -> None:
    user, _ = tracker(client, db)
    coffee = body.add_meal(db, user, "coffee", eaten_at=_at(10, 51).astimezone(UTC))
    coffee.calories = 90
    db.commit()
    assert food.check_user(db, user, _at(13, 20).astimezone(UTC)) == 1
    alert = db.scalar(select(Notification).where(Notification.type == NotificationType.food_gap))
    call = [c for c in claude.calls if "one food notification" in c["system"]][-1]
    assert alert.title == "Lunch time"
    assert "Last thing logged: 10:51 AM." in call["content"]
    # A real lunch at 1:30 means no dinner nag until dinner time, and none at all after dinner
    lunch = body.add_meal(db, user, "chicken and rice", eaten_at=_at(13, 30).astimezone(UTC))
    lunch.calories = 650
    db.commit()
    assert food.check_user(db, user, _at(14, 30).astimezone(UTC)) == 0
    assert food.check_user(db, user, _at(19, 50).astimezone(UTC)) == 1  # dinner time


def test_meal_reminders_without_calorie_tracking(db: Any, claude: FakeClaude) -> None:
    logger, _ = make_user(db, "eva@example.com", "Eva")
    quiet, _ = make_user(db, "noa@example.com", "Noa")
    body.add_meal(db, logger, "toast", eaten_at=_at(8).astimezone(UTC))
    # Eva logs meals, so she gets the lunch nudge; Noa never logs, so she gets nothing.
    assert food.run(db, _at(13, 20).astimezone(UTC)) == 1
    to = db.scalars(select(Notification.user_id)).all()
    assert to == [logger.id]


def test_estimates_for_meals_logged_before_tracking(
    client: TestClient, db: Any, claude: FakeClaude
) -> None:
    _, headers = make_user(db, "eva@example.com", "Eva")
    early = client.post("/api/body/meals", headers=headers, json={"description": "coffee"}).json()
    assert early["calories"] is None
    claude.estimate = {"items": [], "total": 90, "confidence": 0.8}
    client.patch("/api/settings", headers=headers, json={"track_calories": True})
    meals = client.get("/api/body/today", headers=headers).json()["meals"]
    assert meals[0]["calories"] == 90
    # And one at a time
    client.patch(f"/api/body/meals/{early['id']}", headers=headers, json={"clear_calories": True})
    again = client.post(f"/api/body/meals/{early['id']}/estimate", headers=headers).json()
    assert (again["calories"], again["calories_source"]) == (90, "estimate")


def test_a_non_english_reply_falls_back_to_english(
    client: TestClient, db: Any, claude: FakeClaude, monkeypatch: pytest.MonkeyPatch
) -> None:
    user, _ = tracker(client, db)
    original = claude.__call__

    def vietnamese(
        model: str, system: str, content: Any, max_tokens: int, schema: Any
    ) -> agent.Reply:
        if "one food notification" in system:
            return agent.Reply(
                "Đã 7:30 tối rồi, đi ăn một bữa tối ra trò ngay!", "end_turn", 10, 10
            )
        return original(model, system, content, max_tokens, schema)

    monkeypatch.setattr(agent, "_send", vietnamese)
    assert (
        "Always write in English" in __import__("app.services.prompts", fromlist=["x"]).FOOD_ALERT
    )
    assert food.check_user(db, user, _at(13, 20).astimezone(UTC)) == 1
    body_text = db.scalar(select(Notification.body))
    assert body_text == "Nothing logged yet today. Eat something, or log it if you already did."
