"""The evening summary: the day's facts, its words, and when it goes out."""

from datetime import date, datetime, time, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.models import CheckIn, Notification, NotificationType, User, UserSettings
from app.schemas.user import SettingsUpdate
from app.services import agent, body, day_recap, money, small_things, tasks, user_settings
from tests.conftest import make_user
from tests.test_year import at, person

DAY = date(2026, 12, 28)
NIGHT = at(2026, 12, 28, 21, 31)


@pytest.fixture
def asked(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    calls: list[dict[str, Any]] = []

    def ask(db: Any, user: User, job: str, **kw: Any) -> str | None:
        if job != "day":
            return None
        calls.append(kw)
        return "You ran,  and the boots can wait."

    monkeypatch.setattr(agent, "ask", ask)
    return calls


def a_day(db: Any, user: User) -> None:
    for text, hour in (("coffee 18", 9), ("wolt 90", 20)):
        money.log_expense(db, user, text).occurred_at = at(2026, 12, 28, hour, 0)
    money.log_expense(db, user, "boots 700").occurred_at = at(2026, 12, 29, 0, 30)  # the next day
    body.log_workout(db, user, day=DAY, workout_type="Run", duration_min=30)
    thing = next(t for t in [small_things.add(db, user, "love", "Call mom")])
    small_things.mark(db, user, thing.id, True, DAY)
    done, late = tasks.add(db, user, "Pay the bill"), tasks.add(db, user, "Call the vet")
    done.done_at, late.due_at = at(2026, 12, 28, 12, 0), at(2026, 12, 28, 16, 0)
    db.commit()


def test_the_day_in_facts(db: Any) -> None:
    user, _ = person(db)
    a_day(db, user)
    d = day_recap.gather(db, user, DAY)
    rows = {r.area: r for r in d.rows}
    assert rows["money"].title == "₪108 spent" and "the day's line" in rows["money"].note
    assert rows["body"].title == "Run, 30 min"
    assert "mind" not in rows  # nothing set up for it, so nothing to say
    assert (rows["love"].title, rows["love"].note) == ("Call mom", "1 of 1")
    assert (rows["todo"].title, rows["todo"].note) == ("1 finished", "Still open: Call the vet")
    text = day_recap.facts_text(d)
    assert "The biggest: wolt, ₪90." in text.replace("Wolt", "wolt")
    assert "boots" not in text


def test_a_quiet_day_is_never_a_failure(db: Any, asked: list[dict[str, Any]]) -> None:
    user, _ = person(db)
    small_things.add(db, user, "mind", "20 pages")
    d = day_recap.gather(db, user, DAY)
    said = " ".join(f"{r.title} {r.note}" for r in d.rows).lower()
    assert "rest day" in said and "missed" not in said and "skipped" not in said
    assert day_recap.words(db, user, d) == "A quiet day in here. That's allowed."
    assert not asked
    assert not day_recap.send_due(db, user, NIGHT)


def test_claude_is_asked_once_until_the_day_changes(db: Any, asked: list[dict[str, Any]]) -> None:
    user, _ = person(db)
    a_day(db, user)
    for _ in range(2):
        said = day_recap.words(db, user, day_recap.gather(db, user, DAY))
        assert said == "You ran, and the boots can wait."
    assert len(asked) == 1
    money.log_expense(db, user, "tea 9").occurred_at = at(2026, 12, 28, 21, 0)
    db.commit()
    day_recap.words(db, user, day_recap.gather(db, user, DAY))
    assert len(asked) == 2


def test_two_askers_at_once(db: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    user, _ = person(db)
    a_day(db, user)
    d = day_recap.gather(db, user, DAY)

    def slow(db: Any, user: User, job: str, **kw: Any) -> str:
        monkeypatch.setattr(agent, "ask", lambda *a, **k: "First.")
        day_recap.words(db, user, d)  # the other request finishes while this one waits
        return "Second."

    monkeypatch.setattr(agent, "ask", slow)
    assert day_recap.words(db, user, d) == "Second."
    db.expire_all()
    assert day_recap.words(db, user, d) == "Second."


def test_what_they_write_at_night_stays_here(db: Any, asked: list[dict[str, Any]]) -> None:
    user, _ = person(db)
    a_day(db, user)
    db.add(CheckIn(user_id=user.id, date=DAY, mood=0, line="Cried in the car", tomorrow=None))
    db.commit()
    day_recap.words(db, user, day_recap.gather(db, user, DAY))
    assert "Cried" not in str(asked) and "heavy" not in asked[0]["content"].lower()


def test_without_claude_the_facts_go_out(db: Any) -> None:
    user, _ = person(db)
    a_day(db, user)
    text = day_recap.words(db, user, day_recap.gather(db, user, DAY))
    assert text.startswith("₪108 spent today") and "You moved: Run, 30 min." in text


@pytest.mark.parametrize(
    ("sleep", "quiet", "expected"),
    [
        (None, None, time(21, 30)),
        (time(23), None, time(22)),
        (time(0, 30), None, time(23, 30)),
        (time(2), None, time(23, 30)),
        (time(23), time(22), time(21, 45)),
        (time(23), time(0), time(22)),
        (time(20), None, time(20)),
    ],
)
def test_when_it_goes_out(sleep: time | None, quiet: time | None, expected: time) -> None:
    settings = UserSettings(sleep_time=sleep, quiet_hours_start=quiet)
    assert day_recap.send_at(settings) == expected


def test_it_goes_out_once_before_bed(db: Any, asked: list[dict[str, Any]]) -> None:
    user, _ = person(db)
    a_day(db, user)
    assert day_recap.run(db, NIGHT - timedelta(minutes=5)) == 0
    assert day_recap.run(db, NIGHT) == 1
    assert day_recap.run(db, NIGHT + timedelta(minutes=5)) == 0
    sent = db.scalar(select(Notification).where(Notification.type == NotificationType.day_recap))
    assert (sent.title, sent.deep_link) == ("Your Monday", "/goodnight")
    assert sent.sent_at is not None


def test_not_after_good_night_and_not_when_switched_off(
    db: Any, asked: list[dict[str, Any]]
) -> None:
    user, _ = person(db)
    a_day(db, user)
    user_settings.update_for_user(db, user, SettingsUpdate(smart_day_recap=False))
    assert day_recap.run(db, NIGHT) == 0
    user_settings.update_for_user(db, user, SettingsUpdate(smart_day_recap=True))
    db.add(CheckIn(user_id=user.id, date=DAY, mood=3))
    db.commit()
    assert day_recap.run(db, NIGHT) == 0


def test_only_your_own_day(client: TestClient, db: Any) -> None:
    user, _ = person(db)
    today = datetime.now().astimezone()
    money.log_expense(db, user, "coffee 18").occurred_at = today
    db.commit()
    _, other = make_user(db, "friend@example.com", "Friend")
    out = client.get("/api/check-in/recap", headers=other).json()
    assert out["rows"][0]["title"] == "No spending logged"
    assert client.get("/api/check-in/recap").status_code == 401
