"""Today's events from the user's primary Google Calendar (read-only).

The stored refresh token is exchanged for a short-lived access token. Events are cached
for a few minutes so the before-workout job doesn't call Google on every run.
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


@dataclass(frozen=True)
class Event:
    id: str
    title: str
    start: datetime | None  # None for all-day events
    end: datetime | None
    all_day: bool
    location: str | None

    @property
    def is_workout(self) -> bool:
        return not self.all_day and bool(WORKOUT_WORDS.search(self.title))


_cache: dict[tuple[int, date], tuple[float, list[Event]]] = {}
_cache_lock = threading.Lock()


def _token_row(db: DbSession, user: User) -> OAuthToken | None:
    return db.scalar(
        select(OAuthToken).where(OAuthToken.user_id == user.id, OAuthToken.provider == "google")
    )


def is_connected(db: DbSession, user: User) -> bool:
    row = _token_row(db, user)
    return row is not None and "calendar" in row.scopes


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
        return Event(
            id=item["id"],
            title=title,
            start=datetime.fromisoformat(start["dateTime"]).astimezone(tz),
            end=datetime.fromisoformat(end["dateTime"]).astimezone(tz)
            if "dateTime" in end
            else None,
            all_day=False,
            location=item.get("location"),
        )
    return Event(item["id"], title, None, None, True, item.get("location"))


def events_on(db: DbSession, user: User, day: date, *, fresh: bool = False) -> list[Event]:
    """The day's events in the user's timezone: all-day first, then by start time."""
    key = (user.id, day)
    with _cache_lock:
        cached = _cache.get(key)
    if cached and not fresh and clock.monotonic() - cached[0] < CACHE_SECONDS:
        return cached[1]

    tz = ZoneInfo(user.timezone)
    start = datetime.combine(day, time.min, tz)
    response = httpx.get(
        EVENTS_URL,
        headers={"Authorization": f"Bearer {_access_token(db, user)}"},
        params={
            "timeMin": start.isoformat(),
            "timeMax": (start + timedelta(days=1)).isoformat(),
            "singleEvents": "true",
            "orderBy": "startTime",
            "maxResults": 50,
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


def clear_cache() -> None:
    with _cache_lock:
        _cache.clear()
