"""Events in the user's primary Google Calendar: reading, and (with permission) editing.

The stored refresh token is exchanged for a short-lived access token. Reads are cached for a
few minutes so the before-workout job doesn't call Google on every run; any edit clears the
user's cache.
"""

import logging
import re
import threading
import time as clock
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app.config import get_settings
from app.models import OAuthToken, User
from app.services import crypto

logger = logging.getLogger(__name__)

TOKEN_URL = "https://oauth2.googleapis.com/token"
EVENTS_URL = "https://www.googleapis.com/calendar/v3/calendars/primary/events"
CACHE_SECONDS = 600

# Words that mark an event as a workout, in English and Hebrew.
WORKOUT_WORDS = re.compile(
    r"\b(gym|workout|work out|training|train|pilates|yoga|run|running|jog|spin|cycling|"
    r"crossfit|hiit|lift|lifting|swim|swimming|boxing|barre|strength|cardio|legs|lower body|"
    r"upper body|full body)\b|אימון|יוגה|פילאטיס|ריצה|חדר כושר|שחייה|ספינינג",
    re.IGNORECASE,
)


class NotConnected(Exception):
    """No usable Google Calendar access: never granted, or revoked/expired."""


class NeedsPermission(Exception):
    """Connected for reading only; editing needs the calendar.events scope."""


class InvalidEvent(ValueError):
    pass


@dataclass(frozen=True)
class Event:
    id: str
    title: str
    start: datetime | None  # None for all-day events
    end: datetime | None
    all_day: bool
    location: str | None
    first_day: date  # local date it starts (for all-day: the date)
    last_day: date  # local date it ends, inclusive

    @property
    def is_workout(self) -> bool:
        return not self.all_day and bool(WORKOUT_WORDS.search(self.title))


_cache: dict[tuple[int, date, date], tuple[float, list[Event]]] = {}
_cache_lock = threading.Lock()


def _token_row(db: DbSession, user: User) -> OAuthToken | None:
    return db.scalar(
        select(OAuthToken).where(OAuthToken.user_id == user.id, OAuthToken.provider == "google")
    )


def is_connected(db: DbSession, user: User) -> bool:
    row = _token_row(db, user)
    return row is not None and "calendar" in row.scopes


def can_edit(db: DbSession, user: User) -> bool:
    row = _token_row(db, user)
    return row is not None and any(s.endswith("/calendar.events") for s in row.scopes.split())


def _access_token(db: DbSession, user: User) -> str:
    row = _token_row(db, user)
    if row is None or "calendar" not in row.scopes:
        raise NotConnected
    settings = get_settings()
    response = httpx.post(
        TOKEN_URL,
        data={
            "client_id": settings.google_client_id,
            "client_secret": settings.google_client_secret,
            "refresh_token": crypto.decrypt(row.encrypted_refresh_token),
            "grant_type": "refresh_token",
        },
        timeout=10,
    )
    if response.status_code == 400 and response.json().get("error") == "invalid_grant":
        # Revoked or expired: forget it so the app shows "Reconnect" instead of failing forever.
        logger.info("Google access for user %s was revoked or expired", user.id)
        db.delete(row)
        db.commit()
        raise NotConnected
    response.raise_for_status()
    return str(response.json()["access_token"])


def _parse(item: dict, tz: ZoneInfo) -> Event | None:
    if item.get("status") == "cancelled":
        return None
    start, end = item.get("start", {}), item.get("end", {})
    title = (item.get("summary") or "Busy").strip()
    if "dateTime" in start:
        begins = datetime.fromisoformat(start["dateTime"]).astimezone(tz)
        ends = datetime.fromisoformat(end["dateTime"]).astimezone(tz) if "dateTime" in end else None
        last = (
            (ends - timedelta(microseconds=1)).date() if ends and ends > begins else begins.date()
        )
        return Event(
            item["id"], title, begins, ends, False, item.get("location"), begins.date(), last
        )
    first = date.fromisoformat(start["date"])
    last = date.fromisoformat(end["date"]) - timedelta(days=1) if "date" in end else first
    return Event(item["id"], title, None, None, True, item.get("location"), first, max(first, last))


def events_between(
    db: DbSession, user: User, first: date, last: date, *, fresh: bool = False
) -> list[Event]:
    """Events touching the days first..last (inclusive), all-day first, then by start time."""
    key = (user.id, first, last)
    with _cache_lock:
        cached = _cache.get(key)
    if cached and not fresh and clock.monotonic() - cached[0] < CACHE_SECONDS:
        return cached[1]

    tz = ZoneInfo(user.timezone)
    start = datetime.combine(first, time.min, tz)
    end = datetime.combine(last + timedelta(days=1), time.min, tz)
    response = httpx.get(
        EVENTS_URL,
        headers={"Authorization": f"Bearer {_access_token(db, user)}"},
        params={
            "timeMin": start.isoformat(),
            "timeMax": end.isoformat(),
            "singleEvents": "true",
            "orderBy": "startTime",
            "maxResults": 250,
        },
        timeout=10,
    )
    response.raise_for_status()
    events = [e for e in (_parse(i, tz) for i in response.json().get("items", [])) if e]
    events.sort(key=lambda e: (not e.all_day, e.start or start))
    with _cache_lock:
        _cache[key] = (clock.monotonic(), events)
    logger.info("Fetched %s calendar events for user %s", len(events), user.id)
    return events


def on_day(events: list[Event], day: date) -> list[Event]:
    return [e for e in events if e.first_day <= day <= e.last_day]


def events_on(db: DbSession, user: User, day: date, *, fresh: bool = False) -> list[Event]:
    """The day's events in the user's timezone: all-day first, then by start time."""
    return on_day(events_between(db, user, day, day, fresh=fresh), day)


def safe_events_on(db: DbSession, user: User, day: date) -> list[Event] | None:
    """Like events_on, but None when not connected or Google is unreachable."""
    try:
        return events_on(db, user, day)
    except NotConnected:
        return None
    except httpx.HTTPError as exc:
        logger.warning("Calendar fetch failed for user %s: %s", user.id, type(exc).__name__)
        return None


def next_event(events: list[Event], now: datetime) -> Event | None:
    """The event happening now or coming up next."""
    for e in events:
        if not e.all_day and e.end and e.end > now:
            return e
    return None


def clear_cache(user_id: int | None = None) -> None:
    with _cache_lock:
        for key in [k for k in _cache if user_id is None or k[0] == user_id]:
            del _cache[key]


# Editing


def _body(
    user: User, title: str, day: date, starts: time | None, ends: time | None, all_day: bool
) -> dict:
    title = " ".join(title.split())
    if not title:
        raise InvalidEvent("Give the event a name.")
    if all_day:
        return {
            "summary": title,
            "start": {"date": day.isoformat()},
            "end": {"date": (day + timedelta(days=1)).isoformat()},
        }
    if starts is None:
        raise InvalidEvent("Pick a start time, or make it all day.")
    tz = ZoneInfo(user.timezone)
    begin = datetime.combine(day, starts, tz)
    finish = datetime.combine(day, ends, tz) if ends else begin + timedelta(hours=1)
    if finish <= begin:
        raise InvalidEvent("The end has to be after the start.")
    return {
        "summary": title,
        "start": {"dateTime": begin.isoformat(), "timeZone": user.timezone},
        "end": {"dateTime": finish.isoformat(), "timeZone": user.timezone},
    }


def _write(db: DbSession, user: User, method: str, url: str, body: dict | None = None) -> dict:
    if not can_edit(db, user):
        raise NeedsPermission
    response = httpx.request(
        method,
        url,
        headers={"Authorization": f"Bearer {_access_token(db, user)}"},
        json=body,
        timeout=10,
    )
    clear_cache(user.id)
    if response.status_code == 403:
        raise NeedsPermission
    if method == "DELETE" and response.status_code in (404, 410):
        return {}  # already gone
    response.raise_for_status()
    return response.json() if response.content else {}


def create_event(
    db: DbSession,
    user: User,
    title: str,
    day: date,
    starts: time | None,
    ends: time | None = None,
    all_day: bool = False,
) -> Event:
    item = _write(db, user, "POST", EVENTS_URL, _body(user, title, day, starts, ends, all_day))
    logger.info("User %s added a calendar event", user.id)
    event = _parse(item, ZoneInfo(user.timezone))
    assert event is not None
    return event


def update_event(
    db: DbSession,
    user: User,
    event_id: str,
    title: str,
    day: date,
    starts: time | None,
    ends: time | None = None,
    all_day: bool = False,
) -> Event:
    url = f"{EVENTS_URL}/{event_id}"
    item = _write(db, user, "PATCH", url, _body(user, title, day, starts, ends, all_day))
    logger.info("User %s changed a calendar event", user.id)
    event = _parse(item, ZoneInfo(user.timezone))
    assert event is not None
    return event


def delete_event(db: DbSession, user: User, event_id: str) -> None:
    _write(db, user, "DELETE", f"{EVENTS_URL}/{event_id}")
    logger.info("User %s deleted a calendar event", user.id)
