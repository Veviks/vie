"""The 2027 redesign: friends, small things, good night, Sit on it, Tell Vie, and the year."""

import json
from datetime import UTC, date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.models import (
    Category,
    CheckIn,
    Expense,
    Meal,
    Notification,
    Pause,
    SmallThing,
    SmallThingLog,
    Task,
    User,
    UserSettings,
    WishItem,
    WorkoutLog,
    YearGoal,
)
from app.services import agent, check_ins, crew, money, pauses, small_things, tell, year
from tests.conftest import make_user

TZ = ZoneInfo("Asia/Jerusalem")


def at(*parts: int) -> datetime:
    return datetime(*parts, tzinfo=TZ).astimezone(UTC)  # type: ignore[misc]


def person(db: Any, email: str = "eva@example.com", budget: int = 310000) -> tuple[User, dict]:
    user, headers = make_user(db, email, "Eva")
    money.seed_default_categories(db, user)
    row = db.scalar(
        select(Category).where(Category.user_id == user.id, Category.name == "Shopping")
    )
    row.monthly_budget = budget
    if user.settings is None:
        user.settings = UserSettings()
    db.commit()
    return user, headers


def said_by_claude(monkeypatch: pytest.MonkeyPatch, reply: Any) -> list[dict[str, Any]]:
    asked: list[dict[str, Any]] = []

    def fake(db: Any, user: User, job: str, **kwargs: Any) -> Any:
        asked.append({"job": job, **kwargs})
        return reply

    monkeypatch.setattr(agent, "ask_json", fake)
    return asked


# The friends


@pytest.mark.parametrize(
    ("done", "expected", "elapsed", "face"),
    [(1, 0.5, 0.5, 4), (0, 0, 0.1, 2), (0, 0.4, 0.4, 1), (0, 0.9, 0.9, 0), (0.5, 0.5, 0.5, 3)],
)
def test_faces(done: float, expected: float, elapsed: float, face: int) -> None:
    assert crew.level(done, expected, elapsed) == face


def test_friends_follow_the_day(client: TestClient, db: Any) -> None:
    user, headers = person(db)
    friends = {f["area"]: f for f in client.get("/api/crew", headers=headers).json()}
    assert list(friends) == ["money", "body", "mind", "love"]
    assert friends["mind"]["empty"] and friends["love"]["empty"]
    assert friends["money"]["label"] == "left today"

    for name in ("20 pages", "Ten quiet minutes", "20 PAGES"):  # the same one twice is one
        rows = client.post(
            "/api/small-things", headers=headers, json={"area": "mind", "name": name}
        ).json()
    mind = rows[2]
    assert [t["name"] for t in mind["things"]] == ["20 pages", "Ten quiet minutes"]
    assert (mind["value"], mind["percent"]) == ("0 of 2", 0)
    url = f"/api/small-things/{mind['things'][0]['id']}"
    for _ in range(2):  # ticking twice counts once
        mind = client.put(f"{url}/today", headers=headers, json={"done": True}).json()[2]
    assert (mind["value"], mind["percent"]) == ("1 of 2", 50)
    mind = client.put(f"{url}/today", headers=headers, json={"done": False}).json()[2]
    assert mind["value"] == "0 of 2"
    assert client.delete(url, headers=headers).status_code == 204
    assert client.put(f"{url}/today", headers=headers, json={"done": True}).status_code == 404


def test_money_over_todays_line_is_a_sad_friend(db: Any) -> None:
    user, _ = person(db)
    money.log_expense(db, user, "boots 1900")
    friend = crew.friends(db, user)[0]
    assert friend.label == "over today" and friend.level == 0 and friend.percent == 0


def test_no_budgets_shows_what_was_spent(db: Any) -> None:
    user, _ = person(db, budget=0)
    money.log_expense(db, user, "coffee 18")
    friend = crew.friends(db, user)[0]
    assert (friend.value, friend.label, friend.empty) == ("₪18", "spent today", True)


# Good night


def test_after_midnight_is_still_last_night(db: Any) -> None:
    user, _ = person(db)
    assert check_ins.night_of(user, at(2026, 12, 29, 21, 0)) == (date(2026, 12, 29), True)
    assert check_ins.night_of(user, at(2026, 12, 30, 1, 0)) == (date(2026, 12, 29), True)
    assert check_ins.night_of(user, at(2026, 12, 30, 9, 0)) == (date(2026, 12, 30), False)


def test_check_in_and_tomorrows_one_thing(client: TestClient, db: Any) -> None:
    user, headers = person(db)
    day, _ = check_ins.night_of(user)
    db.add(CheckIn(user_id=user.id, date=day - timedelta(days=1), mood=4))
    db.commit()
    assert client.get("/api/check-in", headers=headers).json()["notes"][3] == (
        "Second good day in a row."
    )
    body = {"mood": 3, "line": "  The  sea. ", "tomorrow": "Call the bank"}
    saved = client.put("/api/check-in", headers=headers, json=body).json()["saved"]
    assert saved["line"] == "The sea." and saved["mood"] == 3
    assert [t.text for t in db.scalars(select(Task))] == ["Call the bank"]

    # Changing it changes the same to-do; clearing it takes the to-do away.
    client.put("/api/check-in", headers=headers, json={**body, "tomorrow": "Call the vet"})
    db.expire_all()
    assert [t.text for t in db.scalars(select(Task))] == ["Call the vet"]
    client.put("/api/check-in", headers=headers, json={"mood": 0})
    db.expire_all()
    assert db.scalars(select(Task)).all() == []
    assert db.scalar(select(func.count()).select_from(CheckIn)) == 2
    assert client.put("/api/check-in", headers=headers, json={"mood": 5}).status_code == 422


def test_a_ticked_off_to_do_is_left_alone(client: TestClient, db: Any) -> None:
    from app.services import tasks

    user, headers = person(db)
    client.put("/api/check-in", headers=headers, json={"mood": 3, "tomorrow": "Call the bank"})
    task = db.scalar(select(Task))
    tasks.update(db, user, task.id, done=True)
    client.put("/api/check-in", headers=headers, json={"mood": 3})
    db.expire_all()
    assert db.scalar(select(func.count()).select_from(Task)) == 1


# Sit on it


def test_vie_asks_once_the_next_morning(db: Any) -> None:
    user, _ = person(db)
    pauses.add(db, user, "running shoes 480", at(2026, 12, 29, 23, 0))
    row = db.scalar(select(Pause))
    assert (row.name, row.price, row.ask_at) == ("Running shoes", 48000, at(2026, 12, 30, 10, 0))
    assert pauses.send_due(db, at(2026, 12, 30, 9, 59)) == 0
    assert pauses.send_due(db, at(2026, 12, 30, 10, 0)) == 1
    assert pauses.send_due(db, at(2026, 12, 30, 10, 1)) == 0
    sent = db.scalar(select(Notification))
    assert sent.deep_link == f"/sit/{row.id}" and "₪480" in sent.title


def test_decided_ones_are_not_asked_about(db: Any) -> None:
    user, _ = person(db)
    view = pauses.add(db, user, "lamp 300", at(2026, 12, 29, 12, 0))
    pauses.decide(db, user, view.pause.id, "drop")
    assert pauses.send_due(db, at(2026, 12, 30, 10, 0)) == 0


def test_the_three_answers(client: TestClient, db: Any) -> None:
    user, headers = person(db)

    def sit(text: str) -> str:
        made = client.post("/api/pauses", headers=headers, json={"text": text})
        assert made.status_code == 201, made.text
        assert client.get(f"/api/pauses/{made.json()['id']}", headers=headers).status_code == 200
        return f"/api/pauses/{made.json()['id']}/decide"

    drop, wish, buy = sit("candle 120"), sit("iPhone 15 3,200"), sit("lamp 99.90")
    left = client.post(drop, headers=headers, json={"choice": "drop"}).json()
    assert left["let_go"] == 12000 and len(left["waiting"]) == 2
    client.post(wish, headers=headers, json={"choice": "wish"})
    item = db.scalar(select(WishItem))
    assert (item.name, item.price) == ("IPhone 15", 320000)
    assert db.scalar(select(func.count()).select_from(Expense)) == 0
    client.post(buy, headers=headers, json={"choice": "buy"})
    assert db.scalar(select(Expense)).amount == 9990
    assert client.post(buy, headers=headers, json={"choice": "buy"}).status_code == 404
    assert db.scalar(select(func.count()).select_from(Expense)) == 1
    assert client.post("/api/pauses", headers=headers, json={"text": "lamp"}).status_code == 422

    # Bought after all: it leaves the wish list too.
    client.post(sit("iphone 15 3,000"), headers=headers, json={"choice": "buy"})
    assert client.get("/api/wishes", headers=headers).json() == []
    assert db.scalar(select(func.max(Expense.amount))) == 300000


# Tell Vie anything


def test_one_line_becomes_three_things_without_claude(db: Any) -> None:
    user, _ = person(db)
    small_things.add(db, user, "love", "Call mom")
    now = at(2026, 12, 29, 12, 0)
    told = tell.handle(db, user, "coffee 18, ran 5k, call Noa at 7, Call mom, boots 1,200", now)
    assert [x.kind for x in told.logged] == [
        "expense", "workout", "task", "small_thing", "expense",
    ]  # fmt: skip
    assert not told.missed
    assert db.scalars(select(Expense.amount).order_by(Expense.id)).all() == [1800, 120000]
    assert db.scalar(select(WorkoutLog)).workout_type == "Ran 5k"
    task = db.scalar(select(Task))
    assert (task.text, task.due_at) == ("call Noa", at(2026, 12, 29, 19, 0))
    assert db.scalar(select(func.count()).select_from(SmallThingLog)) == 1


@pytest.mark.parametrize(
    ("text", "due"),
    [
        ("dentist at 9:30am", (2026, 12, 30, 9, 30)),  # this morning is over
        ("dentist tomorrow at 4", (2026, 12, 30, 16, 0)),
        ("dentist at 20", (2026, 12, 29, 20, 0)),
        ("dentist at 12am", (2026, 12, 30, 0, 0)),
    ],
)
def test_times(text: str, due: tuple[int, ...]) -> None:
    parts = tell._plain(text, datetime(2026, 12, 29, 12, 0, tzinfo=TZ), set())
    assert [(p.kind, p.text, p.due) for p in parts] == [("task", "dentist", at(*due))]


def test_claudes_split_is_used_and_checked(db: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    user, _ = person(db)
    asked = said_by_claude(
        monkeypatch,
        {
            "parts": [
                {"kind": "meal", "text": "shakshuka", "due": None},
                {"kind": "task", "text": "book flights", "due": "2026-12-30T09:00"},
                {"kind": "transfer", "text": "send money", "due": None},  # not a thing Vie does
                {"kind": "expense", "text": "no amount here", "due": None},
            ]
        },
    )
    told = tell.handle(db, user, "had shakshuka and need to book flights")
    assert [x.kind for x in told.logged] == ["meal", "task"]
    assert told.missed == ["no amount here"]
    assert db.scalar(select(Meal)).description == "shakshuka"
    assert db.scalar(select(Task)).due_at == at(2026, 12, 30, 9, 0)
    assert asked[0]["job"] == "tell"


def test_questions_are_answered_and_log_nothing(
    client: TestClient, db: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.services import whatsapp_chat

    _, headers = person(db)
    monkeypatch.setattr(whatsapp_chat, "answer", lambda *a, **k: "₪82 left today.")
    for text in ("how much can I spend today", "do I have plans at 7", "boots 300?"):
        told = client.post("/api/tell", headers=headers, json={"text": text}).json()
        assert told == {"logged": [], "missed": [], "answer": "₪82 left today."}
    told = client.post("/api/tell", headers=headers, json={"text": "do laundry"}).json()
    assert told["answer"] is None and told["logged"][0]["what"] == "Do laundry"


# The year


@pytest.mark.parametrize(
    ("day", "n", "is_open"),
    [
        (date(2026, 12, 25), 2027, False),
        (date(2026, 12, 26), 2027, True),
        (date(2027, 1, 31), 2027, True),
        (date(2027, 2, 1), 2027, False),
        (date(2027, 11, 30), 2027, False),
    ],
)
def test_the_tab(day: date, n: int, is_open: bool) -> None:
    assert (year.the_year(day), year.tab_is_open(day)) == (n, is_open)


def test_tapped_answers_never_call_claude(db: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    user, _ = person(db)
    asked = said_by_claude(monkeypatch, None)
    answers = [
        year.Answer("money", "Take a real trip", "I never put it aside"),
        year.Answer("body", "Strong", None),
    ]
    trip, strong = year.build(db, user, "", answers, 1)
    assert not asked
    assert (trip.title, trip.target, trip.how) == (
        "Save {n} for a real trip", 6000, "Money moves on the 1st, first",
    )  # fmt: skip
    assert (strong.measure, strong.said) == ("workouts", "“Strong”")


def test_own_words_go_to_claude_and_bad_goals_fall_back(
    db: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    user, _ = person(db)

    def goal(**changes: Any) -> dict[str, Any]:
        return {
            "area": "mind", "title": "Paint {n} pictures", "measure": "count", "target": 24,
            "how": "Paints stay out on the table", "small_thing": "", **changes,
        }  # fmt: skip

    answer = [year.Answer("mind", "i want to paint again", "no space at home")]
    said_by_claude(monkeypatch, {"goals": [goal()]})
    assert year.build(db, user, "", answer, 1)[0].title == "Paint {n} pictures"
    for bad in (
        goal(title="Paint 24 pictures"), goal(target=0), goal(target=99999),
        goal(measure="workouts"), goal(measure="thing"), goal(how=""),
    ):  # fmt: skip
        said_by_claude(monkeypatch, {"goals": [bad]})
        made = year.build(db, user, "", answer, 1)[0]
        assert (made.title, made.target) == ("I want to paint again", 52), bad


def test_hearing_a_dream(client: TestClient, db: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    _, headers = person(db)
    dream = {"dream": "I went to Lisbon and saw my mom more"}
    heard = client.post("/api/year/hear", headers=headers, json=dream).json()["areas"]
    assert heard == ["money", "love"]  # by plain words, without Claude
    said_by_claude(monkeypatch, {"areas": ["love", "love", "crypto"]})
    assert client.post("/api/year/hear", headers=headers, json=dream).json()["areas"] == ["love"]


def draft(**changes: Any) -> dict[str, Any]:
    return {
        "area": "body", "title": "{n} workouts", "measure": "workouts", "target": 150, "step": 10,
        "how": "Short ones count", "said": "“Strong”", "small_thing": "", **changes,
    }  # fmt: skip


def test_approving_counting_and_removing(
    client: TestClient, db: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    user, headers = person(db)
    monkeypatch.setattr(money, "local_today", lambda *a, **k: date(2027, 1, 20))
    goals = [
        draft(),
        draft(area="money", title="Save {n} for Lisbon", measure="money", target=6000),
        draft(
            area="love", title="{n} calls home", measure="thing", target=52,
            small_thing="Call home",
        ),
    ]  # fmt: skip
    made = client.post("/api/year/goals", headers=headers, json={"goals": goals, "room": 0})
    assert made.status_code == 201, made.text
    rows = made.json()["goals"]
    assert [g["title"] for g in rows] == ["150 workouts", "Save ₪6,000 for Lisbon", "52 calls home"]
    assert rows[1]["target"] == 600000
    assert "February 1" in rows[1]["note"]  # very little room: one now, the rest later

    # Workouts and small things count themselves; last year's don't.
    thing = db.scalar(select(SmallThing))
    assert thing.name == "Call home"
    for day in (date(2026, 12, 31), date(2027, 1, 5), date(2027, 1, 6)):
        db.add(WorkoutLog(user_id=user.id, date=day, workout_type="Run"))
        db.add(SmallThingLog(user_id=user.id, thing_id=thing.id, date=day))
    db.commit()
    seen = client.get("/api/year", headers=headers).json()
    assert [g["done"] for g in seen["goals"]] == [2, 0, 2]
    assert len(seen["days"]) == seen["day"] == 20
    assert seen["days"][4] == "love" and seen["days"][0] is None

    url = f"/api/year/goals/{rows[1]['id']}"
    add = client.post(f"{url}/progress", headers=headers, json={"amount": "₪300"}).json()
    assert (add["goals"][1]["done"], add["goals"][1]["percent"]) == (30000, 5)
    too_much = {"amount": "500", "take_back": True}
    assert client.post(f"{url}/progress", headers=headers, json=too_much).status_code == 422
    auto = f"/api/year/goals/{rows[0]['id']}/progress"
    assert client.post(auto, headers=headers, json={"amount": "1"}).status_code == 422
    assert len(client.delete(url, headers=headers).json()["goals"]) == 2


def test_no_spend_days_count_only_finished_empty_days(
    db: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    user, _ = person(db)
    goal = YearGoal(
        user_id=user.id, year=2027, area="money", title="120 no-spend days", measure="no_spend",
        target=120, starts_on=date(2027, 1, 1),
    )  # fmt: skip
    db.add(goal)
    money.log_expense(db, user, "coffee 18")
    expense = db.scalar(select(Expense))
    expense.occurred_at = at(2027, 1, 2, 0, 30)  # January 2 here, January 1 in UTC
    db.commit()
    assert year.progress(db, user, goal, date(2027, 1, 1)) == 0
    assert year.progress(db, user, goal, date(2027, 1, 2)) == 1
    assert year.progress(db, user, goal, date(2027, 1, 4)) == 2


def test_too_many_goals_or_a_wrong_measure(client: TestClient, db: Any) -> None:
    _, headers = person(db)
    wrong = {"goals": [draft(measure="money")]}
    assert client.post("/api/year/goals", headers=headers, json=wrong).status_code == 422
    three = {"goals": [draft(), draft(), draft()]}
    for code in (201, 201, 422):
        assert client.post("/api/year/goals", headers=headers, json=three).status_code == code


def test_the_talk_can_wait(client: TestClient, db: Any) -> None:
    _, headers = person(db)
    state = {
        "step": "ask", "dream": "Lisbon", "areas": ["money"], "at": 0,
        "answers": {"money": ["Take a real trip", None]}, "room": None,
    }  # fmt: skip
    assert client.put("/api/year/talk", headers=headers, json=state).status_code == 204
    kept = client.get("/api/year", headers=headers).json()["talk"]
    assert json.loads(json.dumps(kept))["answers"] == {"money": ["Take a real trip", None]}
    bad = {**state, "step": "elsewhere"}
    assert client.put("/api/year/talk", headers=headers, json=bad).status_code == 422


# One user can never reach another's


def test_everything_here_is_private(client: TestClient, db: Any) -> None:
    _, eva = person(db)
    noa_user, noa = person(db, "noa@example.com")
    thing = client.post(
        "/api/small-things", headers=noa, json={"area": "love", "name": "Call Eva"}
    ).json()[3]["things"][0]["id"]
    pause = client.post("/api/pauses", headers=noa, json={"text": "lamp 300"}).json()["id"]
    goal = client.post("/api/year/goals", headers=noa, json={"goals": [draft(
        area="money", measure="money", title="Save {n}")]}).json()["goals"][0]["id"]  # fmt: skip
    client.put("/api/check-in", headers=noa, json={"mood": 1, "line": "private"})
    client.put("/api/year/talk", headers=noa, json={"step": "dream", "dream": "private"})

    tries = [
        client.put(f"/api/small-things/{thing}/today", headers=eva, json={"done": True}),
        client.delete(f"/api/small-things/{thing}", headers=eva),
        client.get(f"/api/pauses/{pause}", headers=eva),
        client.post(f"/api/pauses/{pause}/decide", headers=eva, json={"choice": "buy"}),
        client.post(f"/api/year/goals/{goal}/progress", headers=eva, json={"amount": "5"}),
        client.delete(f"/api/year/goals/{goal}", headers=eva),
    ]
    assert [r.status_code for r in tries] == [404] * 6
    tonight = client.get("/api/check-in", headers=eva).json()
    assert tonight["saved"] is None and tonight["recent"] == []
    mine = client.get("/api/year", headers=eva).json()
    assert mine["goals"] == [] and mine["talk"] == {}
    assert client.get("/api/pauses", headers=eva).json() == {"waiting": [], "let_go": 0}
    assert all(f["things"] == [] for f in client.get("/api/crew", headers=eva).json())
    for path in ("crew", "check-in", "pauses", "year", "year/tab"):
        assert client.get(f"/api/{path}").status_code == 401
    assert db.scalar(select(func.count()).select_from(SmallThingLog)) == 0
