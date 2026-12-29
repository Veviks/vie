"""Reminders are about something real in the person's own day."""

from datetime import UTC, date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from app.models import CheckIn, Notification, NotificationType, ReminderTone, SmallThingLog, User
from app.schemas.user import SettingsUpdate
from app.services import (
    agent,
    body,
    manifesto,
    moments,
    money,
    pauses,
    reminders,
    small_things,
    tasks,
    user_settings,
    wishes,
)
from tests.conftest import make_user

TZ = ZoneInfo("Asia/Jerusalem")
TONE = ReminderTone.balanced


def today_at(hour: int, minute: int = 0) -> datetime:
    return datetime.combine(datetime.now(TZ).date(), time(hour, minute), TZ).astimezone(UTC)


@pytest.fixture
def eva(db: Any) -> User:
    user, _ = make_user(db, "eva@example.com", "Eva")
    money.seed_default_categories(db, user)
    user_settings.update_for_user(db, user, SettingsUpdate(reminder_times=[time(17, 0)]))
    return user


def says(monkeypatch: pytest.MonkeyPatch, reply: Any) -> list[dict[str, Any]]:
    asked: list[dict[str, Any]] = []

    def fake(db: Any, user: User, job: str, **kwargs: Any) -> Any:
        asked.append({"job": job, **kwargs})
        return reply

    monkeypatch.setattr(agent, "ask_json", fake)
    return asked


def old_task(db: Any, user: User, text: str, days: int) -> Any:
    task = tasks.add(db, user, text)
    task.created_at = today_at(12) - timedelta(days=days)
    db.commit()
    return task


def test_without_claude_it_names_the_thing(db: Any, eva: User) -> None:
    task = old_task(db, eva, "Return the parcel", 3)
    text = reminders.text_for(db, eva, TONE, today_at(17))
    since = (datetime.now(TZ).date() - timedelta(days=3)).strftime("%A")
    assert (text.title, text.body) == (
        "Return the parcel",
        f"It's been on your list since {since}.",
    )
    assert (text.link, text.topic) == ("/", f"task:{task.id}")


def test_a_small_thing_knows_the_last_time(db: Any, eva: User) -> None:
    thing = small_things.add(db, eva, "love", "Call mom")
    db.add(
        SmallThingLog(
            user_id=eva.id, thing_id=thing.id, date=datetime.now(TZ).date() - timedelta(days=1)
        )
    )
    db.commit()
    text = reminders.text_for(db, eva, TONE, today_at(17))
    assert (text.title, text.body) == ("Call mom", "Last time was yesterday.")
    small_things.mark(db, eva, thing.id, True, datetime.now(TZ).date())
    assert reminders.text_for(db, eva, TONE, today_at(17)).topic is None  # done, so not mentioned


def test_claude_words_a_real_moment(db: Any, eva: User, monkeypatch: pytest.MonkeyPatch) -> None:
    task = old_task(db, eva, "Return the parcel", 3)
    manifesto.save(db, eva, "I want to finish what I start.")
    asked = says(
        monkeypatch,
        {"about": f"task:{task.id}", "title": "That parcel", "body": "Free until 6?"},
    )  # fmt: skip
    # "6" isn't in the facts, so it's made up: the plain words go out.
    assert reminders.text_for(db, eva, TONE, today_at(17)).title == "Return the parcel"
    assert asked[0]["job"] == "reminder"
    assert "Their name: Eva" in asked[0]["content"] and "Return the parcel" in asked[0]["content"]
    assert "I want to finish what I start." in asked[0]["content"]
    assert asked[0]["schema"]["properties"]["about"]["enum"] == [f"task:{task.id}"]

    wording = {"title": "That parcel.", "body": "It's still waiting for you."}
    says(monkeypatch, {"about": f"task:{task.id}", **wording})
    text = reminders.text_for(db, eva, TONE, today_at(17))
    assert (text.title, text.body, text.link) == ("That parcel", "It's still waiting for you.", "/")


@pytest.mark.parametrize(
    "body_text",
    [
        "You've got this.",
        "Every step counts.",
        "It's not about the parcel.",
        "Take a moment for you.",
    ],
)
def test_slogans_never_go_out(
    db: Any, eva: User, monkeypatch: pytest.MonkeyPatch, body_text: str
) -> None:
    task = old_task(db, eva, "Return the parcel", 3)
    says(monkeypatch, {"about": f"task:{task.id}", "title": "The parcel", "body": body_text})
    assert reminders.text_for(db, eva, TONE, today_at(17)).title == "Return the parcel"


def test_the_next_reminder_is_about_something_else(db: Any, eva: User) -> None:
    old_task(db, eva, "Return the parcel", 3)
    second = old_task(db, eva, "Book the dentist", 2)
    assert reminders.send_due(db, today_at(17)) == 1
    assert reminders.send_due(db, today_at(17, 1)) == 0
    first = db.query(Notification).one()
    assert first.type == NotificationType.scheduled_reminder and first.topic.startswith("task:")
    assert reminders.text_for(db, eva, TONE, today_at(20)).topic == f"task:{second.id}"


def test_a_quiet_day_uses_their_own_words(db: Any, eva: User) -> None:
    manifesto.save(db, eva, "I want to finish what I start. Yes.")
    text = reminders.text_for(db, eva, TONE, today_at(17))
    assert (text.title, text.body) == ("You wrote this", "I want to finish what I start.")
    assert text.link == "/manifesto"


def test_the_check_in_is_never_in_what_claude_gets(
    db: Any, eva: User, monkeypatch: pytest.MonkeyPatch
) -> None:
    old_task(db, eva, "Return the parcel", 3)
    db.add(CheckIn(user_id=eva.id, date=datetime.now(TZ).date(), mood=0, line="A secret line"))
    db.commit()
    asked = says(monkeypatch, None)
    reminders.text_for(db, eva, TONE, today_at(17))
    assert asked and "secret" not in str(asked)


def test_every_kind_of_moment(db: Any, eva: User) -> None:
    today = datetime.now(TZ).date()
    body.save_item(
        db, eva, weekday=today.weekday(), workout_type="Lower body", at=time(18, 0),
        duration_min=45, exercises=[],
    )  # fmt: skip
    pauses.add(db, eva, "Running shoes 480")
    wish = wishes.add(db, eva, "Lisbon", 200000)
    wishes.put_aside(db, eva, wish.id, 50000)
    found = {m.topic.split(":")[0]: m for m in moments.now_for(db, eva, today_at(17))}
    assert found["workout"].title == "Lower body at 6 PM"
    assert found["pause"].link.startswith("/sit/")
    assert found["wish"].title == "₪1,500 to go for Lisbon"
    assert all(m.body and m.facts for m in found.values())


def test_moments_belong_to_one_person(db: Any, eva: User) -> None:
    other, _ = make_user(db, "noa@example.com", "Noa")
    old_task(db, other, "Noa's secret", 3)
    small_things.add(db, other, "mind", "Noa's pages")
    assert not [m for m in moments.now_for(db, eva, today_at(17)) if "Noa" in m.facts]


def test_ago() -> None:
    d = date(2026, 12, 29)
    assert [moments.ago(d - timedelta(days=n), d) for n in (0, 1, 4, 9)] == [
        "today", "yesterday", "Friday", "9 days ago",
    ]  # fmt: skip
