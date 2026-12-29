from datetime import UTC, datetime, time, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.models import (
    Expense,
    Feedback,
    MoneyHarshness,
    Notification,
    NotificationType,
    OnboardingState,
    User,
)
from app.services import agent, late_night, notifications, reaction, user_settings
from tests.test_pace import IL, setup, spend


def when(month: int, day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(2026, month, day, hour, minute, tzinfo=IL).astimezone(UTC)


NOW = when(12, 20, 23, 40)


def says_late(db: Any, user: User) -> None:
    db.add(
        OnboardingState(
            user_id=user.id, answers={"impulse_triggers": ["Late at night"]}, step="done"
        )
    )
    db.commit()


def three_late_nights(db: Any, user: User) -> list[Expense]:
    spend(db, user, "bread 10", when(11, 1, 9))  # over three weeks of data
    return [spend(db, user, "wolt 100", when(12, day, 23, 15)) for day in (1, 5, 9)]


def last_alert(db: Any, user: User) -> Notification:
    return db.scalars(
        select(Notification).where(Notification.user_id == user.id).order_by(Notification.id.desc())
    ).first()


def test_a_new_user_starts_from_their_onboarding_answer(db: Any) -> None:
    user, _ = setup(db)
    assert late_night.risky_hours(db, user, NOW) == late_night.RiskyHours(None, False)
    says_late(db, user)
    assert late_night.risky_hours(db, user, NOW) == late_night.RiskyHours(time(22), False)


def test_hours_are_learned_after_three_weeks(db: Any) -> None:
    user, _ = setup(db)
    says_late(db, user)
    three_late_nights(db, user)
    assert late_night.risky_hours(db, user, NOW) == late_night.RiskyHours(time(23), True)


def test_someone_who_never_buys_late_has_no_risky_hours(db: Any) -> None:
    user, _ = setup(db)
    says_late(db, user)
    spend(db, user, "bread 10", when(11, 1, 9))
    # Three purchases on one night, and evenings, aren't a habit.
    for minute in (0, 10, 20):
        spend(db, user, "wolt 100", when(12, 5, 23, minute))
    for day in (1, 2, 3, 4):
        spend(db, user, "dinner 100", when(12, day, 21))
    assert late_night.risky_hours(db, user, NOW).start is None


def test_after_midnight_is_the_same_night(db: Any) -> None:
    user, _ = setup(db)
    spend(db, user, "bread 10", when(11, 1, 9))
    for day in (2, 6, 10):
        spend(db, user, "shein 90", when(12, day, 1))
    hours = late_night.risky_hours(db, user, NOW)
    assert hours.start == time(1)
    assert hours.include(time(4, 59)) and not hours.include(time(5))
    assert not hours.include(time(23, 30))
    assert late_night.RiskyHours(time(22), True).include(time(2))


def test_planned_purchases_dont_teach_it(db: Any) -> None:
    user, _ = setup(db)
    first, *_ = three_late_nights(db, user)
    db.add(
        Notification(
            user_id=user.id, type=NotificationType.late_night, title="t", body="b",
            dedupe_key="x", scheduled_for=NOW, feedback=Feedback.planned, expense_id=first.id,
        )
    )  # fmt: skip
    db.commit()
    assert late_night.risky_hours(db, user, NOW).start is None


def test_a_late_purchase_gets_its_own_alert(db: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    user, _ = setup(db)
    three_late_nights(db, user)
    asked: dict[str, Any] = {}

    def ask(*_: Any, **kw: Any) -> str:
        asked.update(kw)
        return "Close the app."

    monkeypatch.setattr(agent, "ask", ask)
    e = spend(db, user, "candles 74", NOW)
    assert reaction.react(db, user, e.id).text == "Close the app."
    assert "Bought at 11:40 PM, in their risky hours." in asked["content"]
    assert "after 11 PM in the last 30 days, including this: ₪374 across 4" in asked["content"]
    assert "late at night" in asked["system"]
    alert = last_alert(db, user)
    assert alert.type == NotificationType.late_night
    assert alert.title == "₪74 on candles at 11:40 PM."
    assert alert.type in notifications.MONEY  # so it has the feedback buttons


def test_the_switch_turns_it_off(db: Any) -> None:
    user, _ = setup(db)
    three_late_nights(db, user)
    user_settings.get_for_user(db, user).smart_late_night = False
    db.commit()
    e = spend(db, user, "candles 74", NOW)
    reaction.react(db, user, e.id)
    assert last_alert(db, user).type == NotificationType.after_purchase


def test_it_still_speaks_up_when_every_purchase_alerts_are_off(db: Any) -> None:
    user, _ = setup(db)
    three_late_nights(db, user)
    user_settings.get_for_user(db, user).smart_after_purchase = False
    db.commit()
    day = spend(db, user, "lunch 50", when(12, 20, 13))
    reaction.react(db, user, day.id)
    assert last_alert(db, user) is None
    night = spend(db, user, "candles 74", NOW)
    reaction.react(db, user, night.id)
    assert last_alert(db, user).type == NotificationType.late_night


def test_planned_once_means_no_nag_about_that_one_again(db: Any) -> None:
    user, _ = setup(db)
    three_late_nights(db, user)
    taxi = spend(db, user, "taxi 40", when(12, 18, 23, 30))
    reaction.react(db, user, taxi.id)
    notifications.give_feedback(db, user, last_alert(db, user).id, Feedback.planned)
    again = spend(db, user, "taxi 45", NOW)
    assert late_night.check(db, user, again) is None
    assert late_night.check(db, user, spend(db, user, "shein 90", NOW)) is not None


@pytest.mark.parametrize("tone", list(MoneyHarshness))
def test_the_template_has_the_hour(db: Any, tone: MoneyHarshness) -> None:
    user, _ = setup(db)
    three_late_nights(db, user)
    user_settings.get_for_user(db, user).money_harshness = tone
    db.commit()
    e = spend(db, user, "candles 74", NOW)
    said = reaction.react(db, user, e.id)
    assert said.source == "template" and "11:40 PM" in said.text


def test_the_api_only_shows_your_own_hours(client: TestClient, db: Any) -> None:
    eva, eva_headers = setup(db)
    _, noa_headers = setup(db, "noa@example.com")
    now = datetime.now(IL)
    spend(db, eva, "bread 10", now - timedelta(days=40))
    for days in (3, 6, 9):
        night = (now - timedelta(days=days)).replace(hour=22, minute=30)
        spend(db, eva, "wolt 100", night)
    url = "/api/money/risky-hours"
    assert client.get(url, headers=eva_headers).json() == {"start": "22:00:00", "learned": True}
    assert client.get(url, headers=noa_headers).json() == {"start": None, "learned": False}
    assert client.get(url).status_code == 401
