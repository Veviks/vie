from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.models import OAuthToken, Task, User
from app.services import calendar, crypto
from tests.conftest import make_user

IL = ZoneInfo("Asia/Jerusalem")
EDIT = "openid email https://www.googleapis.com/auth/calendar.events"
READ = "openid email https://www.googleapis.com/auth/calendar.readonly"


class FakeGoogle:
    def __init__(self) -> None:
        self.items: list[dict[str, Any]] = []
        self.writes: list[tuple[str, str, dict | None]] = []
        self.next_id = 0
        self.missing = False

    def post(self, url: str, data: dict[str, str], timeout: float) -> httpx.Response:
        return httpx.Response(
            200, json={"access_token": "access-123"}, request=httpx.Request("POST", url)
        )

    def get(self, url: str, headers: dict, params: dict, timeout: float) -> httpx.Response:
        return httpx.Response(200, json={"items": self.items}, request=httpx.Request("GET", url))

    def request(
        self, method: str, url: str, headers: dict, json: dict | None, timeout: float
    ) -> httpx.Response:
        self.writes.append((method, url.rsplit("/", 1)[-1], json))
        req = httpx.Request(method, url)
        if method == "DELETE":
            return httpx.Response(404 if self.missing else 204, request=req)
        self.next_id += 1
        return httpx.Response(200, json={"id": f"ev{self.next_id}", **(json or {})}, request=req)


@pytest.fixture
def google(monkeypatch: pytest.MonkeyPatch) -> FakeGoogle:
    fake = FakeGoogle()
    for name in ("post", "get", "request"):
        monkeypatch.setattr(calendar.httpx, name, getattr(fake, name))
    calendar.clear_cache()
    yield fake
    calendar.clear_cache()


def connect(db: Any, user: User, scopes: str = EDIT) -> None:
    db.add(
        OAuthToken(
            user_id=user.id,
            provider="google",
            encrypted_refresh_token=crypto.encrypt("r"),
            scopes=scopes,
        )
    )
    db.commit()


def test_add_a_timed_event(client: TestClient, db: Any, google: FakeGoogle) -> None:
    user, headers = make_user(db, "eva@example.com", "Eva")
    connect(db, user)
    response = client.post(
        "/api/calendar/events",
        headers=headers,
        json={
            "title": " Pilates  with Noa",
            "date": "2026-10-08",
            "start": "18:00",
            "end": "19:00",
        },
    )
    assert response.status_code == 201
    method, _, body = google.writes[0]
    assert method == "POST"
    assert body == {
        "summary": "Pilates with Noa",
        "start": {"dateTime": "2026-10-08T18:00:00+03:00", "timeZone": "Asia/Jerusalem"},
        "end": {"dateTime": "2026-10-08T19:00:00+03:00", "timeZone": "Asia/Jerusalem"},
    }
    assert response.json()["title"] == "Pilates with Noa"


def test_all_day_and_default_hour(client: TestClient, db: Any, google: FakeGoogle) -> None:
    user, headers = make_user(db, "eva@example.com", "Eva")
    connect(db, user)
    client.post(
        "/api/calendar/events",
        headers=headers,
        json={"title": "Trip", "date": "2026-10-08", "all_day": True},
    )
    client.post(
        "/api/calendar/events",
        headers=headers,
        json={"title": "Call", "date": "2026-10-08", "start": "09:30"},
    )
    assert google.writes[0][2]["start"] == {"date": "2026-10-08"} and google.writes[0][2][
        "end"
    ] == {"date": "2026-10-09"}
    assert (
        google.writes[1][2]["end"]["dateTime"] == "2026-10-08T10:30:00+03:00"
    )  # an hour by default


def test_invalid_events_are_explained(client: TestClient, db: Any, google: FakeGoogle) -> None:
    user, headers = make_user(db, "eva@example.com", "Eva")
    connect(db, user)
    backwards = client.post(
        "/api/calendar/events",
        headers=headers,
        json={"title": "x", "date": "2026-10-08", "start": "19:00", "end": "18:00"},
    )
    assert (backwards.status_code, backwards.json()["message"]) == (
        422,
        "The end has to be after the start.",
    )
    no_time = client.post(
        "/api/calendar/events", headers=headers, json={"title": "x", "date": "2026-10-08"}
    )
    assert no_time.json()["message"] == "Pick a start time, or make it all day."
    assert google.writes == []


def test_edit_and_delete(client: TestClient, db: Any, google: FakeGoogle) -> None:
    user, headers = make_user(db, "eva@example.com", "Eva")
    connect(db, user)
    changed = client.patch(
        "/api/calendar/events/abc",
        headers=headers,
        json={"title": "Pilates", "date": "2026-10-08", "start": "18:30", "end": "19:30"},
    )
    assert changed.status_code == 200
    assert google.writes[0][:2] == ("PATCH", "abc")
    assert client.delete("/api/calendar/events/abc", headers=headers).status_code == 204
    google.missing = True  # deleted elsewhere already: still fine
    assert client.delete("/api/calendar/events/abc", headers=headers).status_code == 204


def test_read_only_access_asks_for_permission(
    client: TestClient, db: Any, google: FakeGoogle
) -> None:
    user, headers = make_user(db, "eva@example.com", "Eva")
    connect(db, user, READ)
    response = client.post(
        "/api/calendar/events",
        headers=headers,
        json={"title": "x", "date": "2026-10-08", "all_day": True},
    )
    assert (response.status_code, response.json()["message"]) == (
        403,
        "Allow Vie to edit your calendar first.",
    )
    assert client.get("/api/calendar/week", headers=headers).json()["can_edit"] is False
    assert google.writes == []


def test_writes_refresh_the_cache(client: TestClient, db: Any, google: FakeGoogle) -> None:
    user, headers = make_user(db, "eva@example.com", "Eva")
    connect(db, user)
    calendar.events_on(db, user, date(2026, 10, 8))
    assert calendar._cache
    client.post(
        "/api/calendar/events",
        headers=headers,
        json={"title": "x", "date": "2026-10-08", "all_day": True},
    )
    assert not calendar._cache


# To-dos with a time


def due(hours: int = 3) -> str:
    return (
        datetime.now(IL).replace(minute=0, second=0, microsecond=0) + timedelta(hours=hours)
    ).isoformat()


def test_task_with_a_time_goes_into_the_calendar(
    client: TestClient, db: Any, google: FakeGoogle
) -> None:
    user, headers = make_user(db, "eva@example.com", "Eva")
    connect(db, user)
    task = client.post(
        "/api/tasks", headers=headers, json={"text": "Pay arnona", "due_at": due()}
    ).json()
    assert task["in_calendar"] is True
    method, _, body = google.writes[0]
    start = datetime.fromisoformat(body["start"]["dateTime"])
    end = datetime.fromisoformat(body["end"]["dateTime"])
    assert (method, body["summary"], end - start) == ("POST", "Pay arnona", timedelta(minutes=30))

    # Ticking it off keeps the event; removing the task removes it.
    client.patch(f"/api/tasks/{task['id']}", headers=headers, json={"done": True})
    assert len(google.writes) == 1
    client.delete(f"/api/tasks/{task['id']}", headers=headers)
    assert google.writes[-1][:2] == ("DELETE", "ev1")


def test_changing_or_clearing_the_time(client: TestClient, db: Any, google: FakeGoogle) -> None:
    user, headers = make_user(db, "eva@example.com", "Eva")
    connect(db, user)
    task = client.post(
        "/api/tasks", headers=headers, json={"text": "Call mom", "due_at": due()}
    ).json()
    client.patch(f"/api/tasks/{task['id']}", headers=headers, json={"due_at": due(5)})
    assert google.writes[-1][:2] == ("PATCH", "ev1")
    cleared = client.patch(
        f"/api/tasks/{task['id']}", headers=headers, json={"clear_time": True}
    ).json()
    assert (cleared["due_at"], cleared["in_calendar"]) == (None, False)
    assert google.writes[-1][:2] == ("DELETE", "ev1")


def test_without_edit_access_the_task_keeps_its_time(
    client: TestClient, db: Any, google: FakeGoogle
) -> None:
    user, headers = make_user(db, "eva@example.com", "Eva")
    connect(db, user, READ)
    task = client.post(
        "/api/tasks", headers=headers, json={"text": "Call mom", "due_at": due()}
    ).json()
    assert task["due_at"] is not None and task["in_calendar"] is False
    assert google.writes == []


def test_plain_tasks_never_touch_the_calendar(
    client: TestClient, db: Any, google: FakeGoogle
) -> None:
    user, headers = make_user(db, "eva@example.com", "Eva")
    connect(db, user)
    client.post("/api/tasks", headers=headers, json={"text": "Buy stamps"})
    assert google.writes == []


# The week view


def test_week_merges_events_and_timed_tasks(
    client: TestClient, db: Any, google: FakeGoogle
) -> None:
    user, headers = make_user(db, "eva@example.com", "Eva")
    connect(db, user)
    today = datetime.now(IL).date()
    task = client.post(
        "/api/tasks", headers=headers, json={"text": "Pay arnona", "due_at": due(1)}
    ).json()
    task_day = datetime.fromisoformat(due(1)).date()
    google.items = [
        {
            "id": "ev1",
            "summary": "Pay arnona",  # the task's own event: shown once, as the task
            "start": {"dateTime": due(1)},
            "end": {"dateTime": due(2)},
        },
        {
            "id": "trip",
            "summary": "Eilat",
            "start": {"date": today.isoformat()},
            "end": {"date": (today + timedelta(days=2)).isoformat()},
        },
    ]
    calendar.clear_cache()
    start = today - timedelta(days=(today.weekday() + 1) % 7)
    week = client.get(f"/api/calendar/week?start={start.isoformat()}", headers=headers).json()
    assert week["can_edit"] is True and len(week["days"]) == 7
    by_day = {d["date"]: d["items"] for d in week["days"]}
    titles_today = [(i["kind"], i["title"]) for i in by_day[task_day.isoformat()]]
    assert titles_today.count(("task", "Pay arnona")) == 1
    assert ("event", "Pay arnona") not in titles_today
    trip_days = [d for d, items in by_day.items() if any(i["title"] == "Eilat" for i in items)]
    assert today.isoformat() in trip_days
    assert task["id"] == int(
        next(i["id"] for i in by_day[task_day.isoformat()] if i["kind"] == "task")
    )


def test_week_shows_only_your_own_tasks(client: TestClient, db: Any, google: FakeGoogle) -> None:
    eva, eva_headers = make_user(db, "eva@example.com", "Eva")
    noa, noa_headers = make_user(db, "noa@example.com", "Noa")
    client.post("/api/tasks", headers=noa_headers, json={"text": "Noa's thing", "due_at": due()})
    week = client.get("/api/calendar/week", headers=eva_headers).json()
    assert all(not d["items"] for d in week["days"])
    assert db.scalar(select(Task.user_id)) == noa.id


# The month view


def test_month_grid_is_whole_weeks_from_sunday() -> None:
    from datetime import date

    from app.services import agenda

    # December 2026 starts on a Tuesday and ends on a Thursday: Nov 29 to Jan 2.
    assert agenda.month_grid(2026, 12) == (date(2026, 11, 29), 35)
    # August 2026 starts on a Saturday: six rows.
    assert agenda.month_grid(2026, 8) == (date(2026, 7, 26), 42)
    # February 2026 starts on a Sunday and has 28 days: four rows.
    assert agenda.month_grid(2026, 2) == (date(2026, 2, 1), 28)


def test_month_view_has_events_and_tasks(client: TestClient, db: Any, google: FakeGoogle) -> None:
    user, headers = make_user(db, "eva@example.com", "Eva")
    connect(db, user)
    client.post("/api/tasks", headers=headers, json={"text": "Pay arnona", "due_at": due(1)})
    day = datetime.fromisoformat(due(1)).date()
    google.items = [
        {
            "id": "trip",
            "summary": "Eilat",
            "start": {"date": day.isoformat()},
            "end": {"date": (day + timedelta(days=1)).isoformat()},
        },
    ]
    calendar.clear_cache()
    month = client.get(f"/api/calendar/month?month={day:%Y-%m}", headers=headers).json()
    assert len(month["days"]) % 7 == 0
    items = {d["date"]: [i["title"] for i in d["items"]] for d in month["days"]}
    assert items[day.isoformat()] == ["Eilat", "Pay arnona"]
    bad = client.get("/api/calendar/month?month=2026-13", headers=headers)
    assert bad.status_code == 422
