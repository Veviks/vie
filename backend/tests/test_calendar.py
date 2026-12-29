from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.config import get_settings
from app.models import Notification, NotificationType, OAuthToken, Pillar, User
from app.services import calendar, crypto, money, push, workouts
from tests.conftest import make_user

IL = ZoneInfo("Asia/Jerusalem")


class FakeGoogle:
    """Answers the token and events endpoints like Google does."""

    def __init__(self) -> None:
        self.items: list[dict[str, Any]] = []
        self.revoked = False
        self.token_calls = 0
        self.event_calls: list[dict[str, Any]] = []
        self.refresh_tokens: list[str] = []

    def post(self, url: str, data: dict[str, str], timeout: float) -> httpx.Response:
        self.token_calls += 1
        self.refresh_tokens.append(data["refresh_token"])
        request = httpx.Request("POST", url)
        if self.revoked:
            return httpx.Response(400, json={"error": "invalid_grant"}, request=request)
        return httpx.Response(
            200, json={"access_token": "access-123", "expires_in": 3600}, request=request
        )

    def get(
        self, url: str, headers: dict[str, str], params: dict[str, Any], timeout: float
    ) -> httpx.Response:
        self.event_calls.append(params)
        assert headers["Authorization"] == "Bearer access-123"
        return httpx.Response(200, json={"items": self.items}, request=httpx.Request("GET", url))


@pytest.fixture
def google(monkeypatch: pytest.MonkeyPatch) -> FakeGoogle:
    fake = FakeGoogle()
    monkeypatch.setattr(calendar.httpx, "post", fake.post)
    monkeypatch.setattr(calendar.httpx, "get", fake.get)
    calendar.clear_cache()
    yield fake
    calendar.clear_cache()


def connect(db: Any, user: User, refresh: str = "refresh-eva") -> None:
    db.add(
        OAuthToken(
            user_id=user.id,
            provider="google",
            encrypted_refresh_token=crypto.encrypt(refresh),
            scopes="openid email https://www.googleapis.com/auth/calendar.readonly",
        )
    )
    db.commit()


def timed(id: str, title: str, start: datetime, minutes: int = 60) -> dict[str, Any]:
    return {
        "id": id,
        "summary": title,
        "start": {"dateTime": start.isoformat()},
        "end": {"dateTime": (start + timedelta(minutes=minutes)).isoformat()},
    }


def at(hour: int, minute: int = 0, day: int | None = None) -> datetime:
    today = datetime.now(IL).date()
    return datetime(today.year, today.month, day or today.day, hour, minute, tzinfo=IL)


def test_todays_events_in_order_with_the_next_one(
    client: TestClient, db: Any, google: FakeGoogle
) -> None:
    user, headers = make_user(db, "eva@example.com", "Eva")
    connect(db, user)
    google.items = [
        timed("b", "Lower body workout", at(18)),
        {
            "id": "a",
            "summary": "Mom's birthday",
            "start": {"date": datetime.now(IL).date().isoformat()},
            "end": {"date": (datetime.now(IL).date() + timedelta(days=1)).isoformat()},
        },
        timed("c", "Team sync", at(0, 10)),  # early, already over
        timed("d", "Late dinner", at(23, 50), minutes=5),
        {"id": "x", "status": "cancelled", "start": {}, "end": {}},
    ]
    body = client.get("/api/calendar/today", headers=headers).json()
    assert body["connected"] is True
    assert [e["title"] for e in body["events"]] == [
        "Mom's birthday",
        "Team sync",
        "Lower body workout",
        "Late dinner",
    ]
    assert body["events"][0]["all_day"] is True
    assert [e["is_workout"] for e in body["events"]] == [False, False, True, False]
    assert sum(e["is_next"] for e in body["events"]) == 1
    # Asked for the user's local day.
    assert google.event_calls[0]["timeMin"].startswith(datetime.now(IL).date().isoformat())


def test_events_are_cached(client: TestClient, db: Any, google: FakeGoogle) -> None:
    user, headers = make_user(db, "eva@example.com", "Eva")
    connect(db, user)
    client.get("/api/calendar/today", headers=headers)
    client.get("/api/calendar/today", headers=headers)
    assert len(google.event_calls) == 1


def test_not_connected(client: TestClient, db: Any, google: FakeGoogle) -> None:
    _, headers = make_user(db, "eva@example.com", "Eva")
    assert client.get("/api/calendar/today", headers=headers).json() == {
        "connected": False,
        "available": True,
        "can_edit": False,
        "events": [],
    }
    assert google.token_calls == 0


def test_revoked_access_is_forgotten(client: TestClient, db: Any, google: FakeGoogle) -> None:
    user, headers = make_user(db, "eva@example.com", "Eva")
    connect(db, user)
    google.revoked = True
    assert client.get("/api/calendar/today", headers=headers).json()["connected"] is False
    assert db.scalar(select(OAuthToken)) is None
    assert client.get("/api/me", headers=headers).json()["calendar_connected"] is False


def test_google_down_is_not_disconnected(
    client: TestClient, db: Any, google: FakeGoogle, monkeypatch: pytest.MonkeyPatch
) -> None:
    user, headers = make_user(db, "eva@example.com", "Eva")
    connect(db, user)

    def down(*a: Any, **k: Any) -> httpx.Response:
        raise httpx.ConnectError("down")

    monkeypatch.setattr(calendar.httpx, "get", down)
    assert client.get("/api/calendar/today", headers=headers).json() == {
        "connected": True,
        "available": False,
        "can_edit": False,
        "events": [],
    }


@pytest.mark.parametrize(
    ("title", "workout"),
    [
        ("Pilates", True),
        ("Lower body", True),
        ("Gym with Noa", True),
        ("אימון כוח", True),
        ("Running late call", True),
        ("Team sync", False),
        ("Dinner", False),
        ("Gymnastics recital", False),
    ],
)
def test_workout_detection(title: str, workout: bool) -> None:
    now = datetime.now(UTC)
    event = calendar.Event("1", title, now, None, False, None, now.date(), now.date())
    assert event.is_workout is workout


# Before-workout reminder


@pytest.fixture
def pushes(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    sent: list[str] = []
    monkeypatch.setattr(push, "_send_one", lambda sub, payload: sent.append(payload))
    monkeypatch.setattr(get_settings(), "vapid_public_key", "pub")
    monkeypatch.setattr(get_settings(), "vapid_private_key", "priv")
    return sent


def test_reminder_30_minutes_before_a_workout(
    db: Any, google: FakeGoogle, pushes: list[str]
) -> None:
    user, _ = make_user(db, "eva@example.com", "Eva")
    connect(db, user)
    push.subscribe(db, user, "https://push.test/eva", "k", "a", None)
    start = datetime.now(IL).replace(second=0, microsecond=0) + timedelta(hours=2)
    google.items = [timed("w1", "Pilates", start), timed("m1", "Team sync", start)]

    assert workouts.run(db, (start - timedelta(minutes=45)).astimezone(UTC)) == 0  # too early
    assert workouts.run(db, (start - timedelta(minutes=30)).astimezone(UTC)) == 1
    assert workouts.run(db, (start - timedelta(minutes=27)).astimezone(UTC)) == 0  # once only
    n = db.scalar(select(Notification).where(Notification.type == NotificationType.before_workout))
    assert n.title == f"Pilates at {workouts._time(start)}"
    assert n.body.startswith("Half an hour to go")
    assert n.deep_link == "/body"
    assert len(pushes) == 1


def test_reminder_uses_the_body_pillar(db: Any, google: FakeGoogle, pushes: list[str]) -> None:
    user, _ = make_user(db, "eva@example.com", "Eva")
    connect(db, user)
    start = datetime.now(IL).replace(second=0, microsecond=0) + timedelta(hours=2)
    db.add(
        Pillar(
            user_id=user.id,
            date=start.date(),
            name="Body",
            today_line="Go because it feels good.",
            sort_order=0,
            manifesto_version=1,
        )
    )
    db.commit()
    google.items = [timed("w1", "Lower body workout", start)]
    workouts.run(db, (start - timedelta(minutes=30)).astimezone(UTC))
    assert db.scalar(select(Notification.body)) == "Go because it feels good."


def test_switch_off_means_no_workout_reminder(
    client: TestClient, db: Any, google: FakeGoogle, pushes: list[str]
) -> None:
    user, headers = make_user(db, "eva@example.com", "Eva")
    connect(db, user)
    client.patch("/api/settings", headers=headers, json={"smart_before_workouts": False})
    start = datetime.now(IL) + timedelta(hours=2)
    google.items = [timed("w1", "Pilates", start)]
    assert workouts.run(db, (start - timedelta(minutes=30)).astimezone(UTC)) == 0
    assert google.token_calls == 0


def test_each_user_reads_only_their_own_calendar(
    client: TestClient, db: Any, google: FakeGoogle
) -> None:
    eva, eva_headers = make_user(db, "eva@example.com", "Eva")
    noa, noa_headers = make_user(db, "noa@example.com", "Noa")
    connect(db, noa, refresh="refresh-noa")
    assert client.get("/api/calendar/today", headers=eva_headers).json()["connected"] is False
    client.get("/api/calendar/today", headers=noa_headers)
    assert google.refresh_tokens == ["refresh-noa"]


def test_pillars_see_the_calendar(db: Any, google: FakeGoogle) -> None:
    from app.services import pillars

    user, _ = make_user(db, "eva@example.com", "Eva")
    connect(db, user)
    google.items = [timed("w1", "Lower body workout", at(18))]
    facts = pillars.today_facts(db, user, money.local_today(user))
    assert "On their calendar today: 6:00 PM Lower body workout." in facts
