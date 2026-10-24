from datetime import UTC, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from pywebpush import WebPushException
from sqlalchemy import select

from app.config import get_settings
from app.models import Notification, NotificationType, PushSubscription, ReminderTone, User
from app.schemas.user import SettingsUpdate
from app.services import money, notifications, push, reminders, user_settings
from tests.conftest import make_user


def _last_8am() -> datetime:
    """The most recent 08:00:30 in Israel, so the inbox (which hides future alerts) shows it."""
    tz = ZoneInfo("Asia/Jerusalem")
    now = datetime.now(tz)
    at = now.replace(hour=8, minute=0, second=30, microsecond=0)
    return (at if at <= now else at - timedelta(days=1)).astimezone(UTC)


MORNING = _last_8am()


class Pushes:
    def __init__(self) -> None:
        self.sent: list[tuple[str, str]] = []
        self.fail_with: int | None = None

    def __call__(self, sub: PushSubscription, payload: str) -> None:
        if self.fail_with:
            response = type("R", (), {"status_code": self.fail_with})()
            raise WebPushException("gone", response=response)
        self.sent.append((sub.endpoint, payload))


@pytest.fixture
def pushes(monkeypatch: pytest.MonkeyPatch) -> Pushes:
    fake = Pushes()
    monkeypatch.setattr(push, "_send_one", fake)
    monkeypatch.setattr(get_settings(), "vapid_public_key", "pub")
    monkeypatch.setattr(get_settings(), "vapid_private_key", "priv")
    return fake


def with_reminders(
    db: Any, email: str = "eva@example.com", **changes: Any
) -> tuple[User, dict[str, str]]:
    user, headers = make_user(db, email, "Eva")
    money.seed_default_categories(db, user)
    user_settings.update_for_user(
        db, user, SettingsUpdate(reminder_times=[time(8, 0), time(21, 30)], **changes)
    )
    push.subscribe(db, user, f"https://push.test/{email}", "p256", "auth", "iPhone")
    return user, headers


def test_reminder_goes_out_once_at_its_time(db: Any, pushes: Pushes) -> None:
    with_reminders(db)
    assert reminders.send_due(db, MORNING) == 1
    assert reminders.send_due(db, MORNING.replace(minute=1)) == 0  # same reminder, a minute later
    assert len(pushes.sent) == 1
    n = db.scalar(select(Notification))
    assert (n.type, n.title, n.deep_link) == (
        NotificationType.scheduled_reminder,
        "Morning check-in",
        "/manifesto",
    )
    assert n.sent_at is not None


def test_reminder_not_sent_early_and_caught_up_late(db: Any, pushes: Pushes) -> None:
    with_reminders(db)
    assert reminders.send_due(db, MORNING.replace(hour=4, minute=59)) == 0  # 07:59 local
    assert reminders.send_due(db, MORNING.replace(minute=8)) == 1  # 08:08, server was down at 08:00
    assert (
        reminders.send_due(db, MORNING.replace(minute=30)) == 0
    )  # too late to be useful, and already sent


def test_reminder_text_follows_tone_and_today_total(
    client: TestClient, db: Any, pushes: Pushes
) -> None:
    user, headers = with_reminders(db, reminder_tone=ReminderTone.tough_love)
    client.post("/api/expenses/quick", headers=headers, json={"text": "coffee 18"})
    title, body = reminders.text_for(db, user, ReminderTone.tough_love, time(21, 30))
    assert (title, body) == ("End of day", "₪18 today. Log the rest, then close the shopping apps.")


def test_quiet_hours_skip_reminders(db: Any, pushes: Pushes) -> None:
    with_reminders(db, quiet_hours_start=time(22, 0), quiet_hours_end=time(8, 30))
    assert reminders.send_due(db, MORNING) == 0
    assert pushes.sent == []


def test_quiet_hours_wrap_midnight() -> None:
    s = type("S", (), {"quiet_hours_start": time(22, 30), "quiet_hours_end": time(7, 0)})()
    assert notifications.in_quiet_hours(s, time(23, 0))  # type: ignore[arg-type]
    assert notifications.in_quiet_hours(s, time(6, 59))  # type: ignore[arg-type]
    assert not notifications.in_quiet_hours(s, time(7, 0))  # type: ignore[arg-type]


def test_daily_push_cap(db: Any, pushes: Pushes, monkeypatch: pytest.MonkeyPatch) -> None:
    user, _ = with_reminders(db)
    monkeypatch.setattr(get_settings(), "daily_push_cap", 1)
    for key in ("a", "b"):
        n = notifications.create(
            db, user, NotificationType.scheduled_reminder, title="t", body="b", dedupe_key=key
        )
        notifications.deliver(db, user, n, MORNING)  # type: ignore[arg-type]
    assert len(pushes.sent) == 1
    # The held one is still in the inbox.
    assert len(notifications.inbox(db, user)) == 2


def test_expired_devices_are_removed(db: Any, pushes: Pushes) -> None:
    with_reminders(db)
    pushes.fail_with = 410
    reminders.send_due(db, MORNING)
    assert db.scalar(select(PushSubscription)) is None


def test_test_push(client: TestClient, db: Any, pushes: Pushes) -> None:
    _, headers = with_reminders(db)
    assert client.post("/api/push/test", headers=headers).json() == {"devices": 1}
    assert client.get("/api/push", headers=headers).json() == {"public_key": "pub", "devices": 1}


def test_subscribing_a_device_moves_it_to_whoever_signed_in(client: TestClient, db: Any) -> None:
    _, eva = make_user(db, "eva@example.com")
    noa_user, noa = make_user(db, "noa@example.com")
    sub = {"endpoint": "https://push.test/phone", "keys": {"p256dh": "k", "auth": "a"}}
    client.post("/api/push/subscriptions", headers=eva, json=sub)
    client.post("/api/push/subscriptions", headers=noa, json=sub)
    assert db.scalar(select(PushSubscription.user_id)) == noa_user.id
    assert client.get("/api/push", headers=eva).json()["devices"] == 0


def test_inbox_filters_unread_and_feedback(client: TestClient, db: Any, pushes: Pushes) -> None:
    user, headers = with_reminders(db)
    reminders.send_due(db, MORNING)
    expense = client.post("/api/expenses/quick", headers=headers, json={"text": "wolt 100"}).json()
    client.post(f"/api/expenses/{expense['id']}/reaction", headers=headers)

    inbox = client.get("/api/alerts", headers=headers).json()
    alerts = [a for d in inbox["days"] for a in d["alerts"]]
    assert inbox["unread"] == 1  # the reminder; the purchase alert was already seen on screen
    money_alert = next(a for a in alerts if a["kind"] == "money")
    assert money_alert["title"] == "₪100 on wolt. Logged."
    assert money_alert["wants_feedback"] is True

    only_money = client.get("/api/alerts?kind=money", headers=headers).json()
    assert [a["kind"] for d in only_money["days"] for a in d["alerts"]] == ["money"]

    answered = client.post(
        f"/api/alerts/{money_alert['id']}/feedback", headers=headers, json={"feedback": "planned"}
    ).json()
    assert (answered["feedback"], answered["wants_feedback"]) == ("planned", False)

    reminder = next(a for a in alerts if a["kind"] == "reminders")
    assert (
        client.post(
            f"/api/alerts/{reminder['id']}/feedback", headers=headers, json={"feedback": "ok"}
        ).status_code
        == 422
    )
    client.post(f"/api/alerts/{reminder['id']}/read", headers=headers)
    assert client.get("/api/alerts/unread", headers=headers).json() == {"unread": 0}


def test_turning_off_after_purchase_skips_the_inbox_entry(client: TestClient, db: Any) -> None:
    user, headers = with_reminders(db, smart_after_purchase=False)
    expense = client.post("/api/expenses/quick", headers=headers, json={"text": "wolt 100"}).json()
    client.post(f"/api/expenses/{expense['id']}/reaction", headers=headers)
    assert client.get("/api/alerts?kind=money", headers=headers).json()["days"] == []


def test_reminders_today(client: TestClient, db: Any, pushes: Pushes) -> None:
    _, headers = with_reminders(db)
    reminders.send_due(db, datetime.now(UTC).replace(second=0) - timedelta(minutes=1))
    slots = client.get("/api/reminders/today", headers=headers).json()
    assert [s["at"] for s in slots] == ["08:00:00", "21:30:00"]
    morning_sent = MORNING.astimezone(ZoneInfo("Asia/Jerusalem")).date() == money.local_today(
        db.scalar(select(User))
    )
    if morning_sent:
        reminders.send_due(db, MORNING)
        slots = client.get("/api/reminders/today", headers=headers).json()
        assert slots[0]["sent"] is True
        assert slots[0]["title"] == "Morning check-in"


def test_users_never_see_each_others_alerts(client: TestClient, db: Any, pushes: Pushes) -> None:
    eva_user, eva = with_reminders(db)
    noa_user, noa = with_reminders(db, "noa@example.com")
    reminders.send_due(db, MORNING)  # one for each
    noa_alert = client.get("/api/alerts", headers=noa).json()["days"][0]["alerts"][0]

    eva_alerts = [
        a["id"] for d in client.get("/api/alerts", headers=eva).json()["days"] for a in d["alerts"]
    ]
    assert noa_alert["id"] not in eva_alerts
    assert client.post(f"/api/alerts/{noa_alert['id']}/read", headers=eva).status_code == 404
    client.post("/api/alerts/read-all", headers=eva)
    assert client.get("/api/alerts/unread", headers=noa).json() == {"unread": 1}
    # Each user's push went only to their own device.
    assert sorted(e for e, _ in pushes.sent) == [
        "https://push.test/eva@example.com",
        "https://push.test/noa@example.com",
    ]


def test_color_theme_is_saved(client: TestClient, db: Any) -> None:
    _, headers = make_user(db, "eva@example.com", "Eva")
    assert client.get("/api/settings", headers=headers).json()["palette"] == "pearl"
    saved = client.patch("/api/settings", headers=headers, json={"palette": "ink"}).json()
    assert saved["palette"] == "ink"
    bad = client.patch("/api/settings", headers=headers, json={"palette": "rainbow"})
    assert bad.status_code == 422
