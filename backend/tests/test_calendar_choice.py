from datetime import datetime, timedelta
from typing import Any
from urllib.parse import unquote
from zoneinfo import ZoneInfo

import httpx
import pytest
from fastapi.testclient import TestClient

from app.models import OAuthToken, User
from app.services import calendar, crypto
from tests.conftest import make_user

IL = ZoneInfo("Asia/Jerusalem")
SCOPES = "openid https://www.googleapis.com/auth/calendar.readonly https://www.googleapis.com/auth/calendar.events"
EVA = "eva@example.com"


def timed(id: str, title: str, hour: int, uid: str | None = None) -> dict[str, Any]:
    start = datetime.now(IL).replace(hour=hour, minute=0, second=0, microsecond=0)
    item = {
        "id": id,
        "summary": title,
        "start": {"dateTime": start.isoformat()},
        "end": {"dateTime": (start + timedelta(hours=1)).isoformat()},
    }
    if uid:
        item["iCalUID"] = uid
    return item


class FakeGoogle:
    def __init__(self) -> None:
        self.calendars = [
            {
                "id": EVA,
                "summary": EVA,
                "primary": True,
                "backgroundColor": "#f8e4e8",
                "accessRole": "owner",
            },
            {
                "id": "work@group",
                "summary": "Work",
                "backgroundColor": "#9fc6e7",
                "accessRole": "writer",
            },
            {
                "id": "holidays@import",
                "summary": "Holidays in Israel",
                "backgroundColor": "#16a765",
                "accessRole": "reader",
            },
        ]
        self.events: dict[str, list[dict[str, Any]]] = {
            "primary": [timed("p1", "Pilates", 18), timed("shared", "Dinner", 20, uid="dinner@x")],
            EVA: [timed("p1", "Pilates", 18)],
            "work@group": [
                timed("w1", "Team sync", 10),
                timed("shared2", "Dinner", 20, uid="dinner@x"),
            ],
            "holidays@import": [],
        }
        self.read_calendars: list[str] = []
        self.writes: list[tuple[str, str, str]] = []

    def post(self, url: str, data: dict, timeout: float) -> httpx.Response:
        return httpx.Response(200, json={"access_token": "a"}, request=httpx.Request("POST", url))

    def get(self, url: str, headers: dict, params: dict, timeout: float) -> httpx.Response:
        req = httpx.Request("GET", url)
        if url.endswith("/calendarList"):
            return httpx.Response(200, json={"items": self.calendars}, request=req)
        cal = unquote(url.split("/calendars/")[1].split("/events")[0])
        self.read_calendars.append(cal)
        if cal not in self.events:
            return httpx.Response(404, request=req)
        return httpx.Response(200, json={"items": self.events[cal]}, request=req)

    def request(
        self, method: str, url: str, headers: dict, json: dict | None, timeout: float
    ) -> httpx.Response:
        cal = unquote(url.split("/calendars/")[1].split("/events")[0])
        self.writes.append((method, cal, url.rsplit("/", 1)[-1]))
        req = httpx.Request(method, url)
        if method == "DELETE":
            return httpx.Response(204, request=req)
        return httpx.Response(200, json={"id": "new1", **(json or {})}, request=req)


@pytest.fixture
def google(monkeypatch: pytest.MonkeyPatch) -> FakeGoogle:
    fake = FakeGoogle()
    for name in ("post", "get", "request"):
        monkeypatch.setattr(calendar.httpx, name, getattr(fake, name))
    calendar.clear_cache()
    yield fake
    calendar.clear_cache()


def connect(db: Any, user: User, scopes: str = SCOPES) -> None:
    db.add(
        OAuthToken(
            user_id=user.id,
            provider="google",
            encrypted_refresh_token=crypto.encrypt("r"),
            scopes=scopes,
        )
    )
    db.commit()


def test_lists_calendars_with_primary_chosen_by_default(
    client: TestClient, db: Any, google: FakeGoogle
) -> None:
    user, headers = make_user(db, EVA, "Eva")
    connect(db, user)
    body = client.get("/api/calendar/calendars", headers=headers).json()
    assert body["can_list"] is True
    rows = [(c["name"], c["selected"], c["receives_new"], c["writable"]) for c in body["calendars"]]
    assert rows == [
        (EVA, True, True, True),
        ("Holidays in Israel", False, False, False),
        ("Work", False, False, True),
    ]


def test_reading_the_chosen_calendars(client: TestClient, db: Any, google: FakeGoogle) -> None:
    user, headers = make_user(db, EVA, "Eva")
    connect(db, user)
    saved = client.put(
        "/api/calendar/calendars",
        headers=headers,
        json={"read": ["primary", "work@group"], "write": "work@group"},
    ).json()
    assert [c["name"] for c in saved["calendars"] if c["selected"]] == [EVA, "Work"]
    assert next(c for c in saved["calendars"] if c["receives_new"])["name"] == "Work"

    today = client.get("/api/calendar/today", headers=headers).json()
    titles = [(e["title"], e["calendar_id"], e["color"]) for e in today["events"]]
    assert titles == [
        ("Team sync", "work@group", "#9fc6e7"),
        ("Pilates", "primary", "#f8e4e8"),
        ("Dinner", "primary", "#f8e4e8"),
    ]
    # The same invite in two chosen calendars shows once.
    assert [t for t, _, _ in titles].count("Dinner") == 1
    assert sorted(set(google.read_calendars)) == ["primary", "work@group"]


def test_a_removed_calendar_is_skipped(client: TestClient, db: Any, google: FakeGoogle) -> None:
    user, headers = make_user(db, EVA, "Eva")
    connect(db, user)
    client.put(
        "/api/calendar/calendars",
        headers=headers,
        json={"read": ["primary", "work@group"], "write": "primary"},
    )
    del google.events["work@group"]  # unsubscribed in Google since
    calendar.clear_cache()
    titles = [
        e["title"] for e in client.get("/api/calendar/today", headers=headers).json()["events"]
    ]
    assert titles == ["Pilates", "Dinner"]


def test_new_events_go_to_the_chosen_calendar(
    client: TestClient, db: Any, google: FakeGoogle
) -> None:
    user, headers = make_user(db, EVA, "Eva")
    connect(db, user)
    client.put(
        "/api/calendar/calendars",
        headers=headers,
        json={"read": ["primary", "work@group"], "write": "work@group"},
    )
    client.post(
        "/api/calendar/events",
        headers=headers,
        json={"title": "1:1", "date": "2026-10-08", "start": "11:00"},
    )
    task = client.post(
        "/api/tasks",
        headers=headers,
        json={"text": "Send report", "due_at": (datetime.now(IL) + timedelta(hours=3)).isoformat()},
    ).json()
    assert google.writes[:2] == [("POST", "work@group", "events"), ("POST", "work@group", "events")]
    # The task's event is removed from the calendar it went to, even after the choice changes.
    client.put(
        "/api/calendar/calendars", headers=headers, json={"read": ["primary"], "write": "primary"}
    )
    client.delete(f"/api/tasks/{task['id']}", headers=headers)
    assert google.writes[-1][:2] == ("DELETE", "work@group")


def test_edits_go_to_the_events_own_calendar(
    client: TestClient, db: Any, google: FakeGoogle
) -> None:
    user, headers = make_user(db, EVA, "Eva")
    connect(db, user)
    client.patch(
        "/api/calendar/events/w1?calendar_id=work@group",
        headers=headers,
        json={"title": "Team sync", "date": "2026-10-08", "start": "10:30"},
    )
    client.delete("/api/calendar/events/w1?calendar_id=work@group", headers=headers)
    assert google.writes == [("PATCH", "work@group", "w1"), ("DELETE", "work@group", "w1")]


def test_choices_are_validated(client: TestClient, db: Any, google: FakeGoogle) -> None:
    user, headers = make_user(db, EVA, "Eva")
    connect(db, user)
    read_only = client.put(
        "/api/calendar/calendars",
        headers=headers,
        json={"read": ["primary"], "write": "holidays@import"},
    )
    assert (read_only.status_code, read_only.json()["message"]) == (
        422,
        "New events can only go to a calendar you can edit.",
    )
    unknown = client.put(
        "/api/calendar/calendars",
        headers=headers,
        json={"read": ["someone-else@x"], "write": "primary"},
    )
    assert unknown.json()["message"] == "Pick at least one calendar."


def test_without_list_access_only_the_primary_calendar(
    client: TestClient, db: Any, google: FakeGoogle
) -> None:
    user, headers = make_user(db, EVA, "Eva")
    connect(db, user, "openid https://www.googleapis.com/auth/calendar.events")
    body = client.get("/api/calendar/calendars", headers=headers).json()
    assert body["can_list"] is False
    assert [c["id"] for c in body["calendars"]] == ["primary"]


def test_each_user_has_their_own_choice(client: TestClient, db: Any, google: FakeGoogle) -> None:
    eva, eva_headers = make_user(db, EVA, "Eva")
    noa, noa_headers = make_user(db, "noa@example.com", "Noa")
    connect(db, eva)
    connect(db, noa)
    client.put(
        "/api/calendar/calendars",
        headers=eva_headers,
        json={"read": ["primary", "work@group"], "write": "primary"},
    )
    noa_selected = [
        c["id"]
        for c in client.get("/api/calendar/calendars", headers=noa_headers).json()["calendars"]
        if c["selected"]
    ]
    assert noa_selected == [
        EVA
    ]  # Noa still has only her primary (the fake returns the same list to both)
