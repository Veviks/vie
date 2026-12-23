"""Events in the Google calendars the user chose: reading, and (with permission) editing.

The user picks which calendars Vie reads (default: just the primary one) and which one new
events go to. The stored refresh token is exchanged for a short-lived access token. Reads are
cached for a few minutes so the before-workout job doesn't call Google on every run; any edit,
or a change of calendars, clears the user's cache.
"""

import logging
import re
import threading
import time as clock
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from urllib.parse import quote
from zoneinfo import ZoneInfo

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app.config import get_settings
from app.models import OAuthToken, User, UserSettings
from app.services import crypto, demo_calendar

logger = logging.getLogger(__name__)

TOKEN_URL = "https://oauth2.googleapis.com/token"
API = "https://www.googleapis.com/calendar/v3"
CALENDAR_LIST_URL = f"{API}/users/me/calendarList"
PRIMARY = "primary"


def events_url(calendar_id: str) -> str:
    return f"{API}/calendars/{quote(calendar_id, safe='')}/events"


EVENTS_URL = events_url(PRIMARY)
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
    calendar_id: str = PRIMARY
    color: str | None = None  # the calendar's color, e.g. "#9fc6e7"

    @property
    def is_workout(self) -> bool:
        return not self.all_day and bool(WORKOUT_WORDS.search(self.title))


@dataclass(frozen=True)
class Calendar:
    id: str
    name: str
    color: str | None
    primary: bool
    writable: bool


_cache: dict[tuple, tuple[float, list]] = {}
_cache_lock = threading.Lock()


def _token_row(db: DbSession, user: User) -> OAuthToken | None:
    return db.scalar(
        select(OAuthToken).where(OAuthToken.user_id == user.id, OAuthToken.provider == "google")
    )


def is_connected(db: DbSession, user: User) -> bool:
    if user.is_demo:
        return True
    row = _token_row(db, user)
    return row is not None and "calendar" in row.scopes


def _scopes(db: DbSession, user: User) -> list[str]:
    row = _token_row(db, user)
    return row.scopes.split() if row else []


def can_edit(db: DbSession, user: User) -> bool:
    return user.is_demo or any(s.endswith("/calendar.events") for s in _scopes(db, user))


def can_list(db: DbSession, user: User) -> bool:
    """Listing the user's calendars needs calendar.readonly (granted at first sign-in)."""
    return user.is_demo or any(s.endswith("/calendar.readonly") for s in _scopes(db, user))


def chosen(db: DbSession, user: User) -> tuple[list[str], str]:
    """(calendars to read, calendar new events go to)."""
    row = db.scalar(select(UserSettings).where(UserSettings.user_id == user.id))
    read = list(row.calendar_ids) if row and row.calendar_ids else [PRIMARY]
    write = row.write_calendar_id if row and row.write_calendar_id else PRIMARY
    return read, write


def list_calendars(db: DbSession, user: User) -> list[Calendar]:
    """The user's calendars, primary first. Without list access, just the primary one."""
    if user.is_demo:
        return [
            Calendar(id_, name, demo_calendar.COLORS[id_], id_ == demo_calendar.PERSONAL, True)
            for id_, name in demo_calendar.NAMES.items()
        ]
    if not can_list(db, user):
        return [Calendar(PRIMARY, "Your calendar", None, True, can_edit(db, user))]
    key = ("list", user.id)
    with _cache_lock:
        cached = _cache.get(key)
    if cached and clock.monotonic() - cached[0] < CACHE_SECONDS:
        return cached[1]
    response = httpx.get(
        CALENDAR_LIST_URL,
        headers={"Authorization": f"Bearer {_access_token(db, user)}"},
        params={"minAccessRole": "reader"},
        timeout=10,
    )
    response.raise_for_status()
    calendars = [
        Calendar(
            id=item["id"],
            name=item.get("summaryOverride") or item.get("summary") or item["id"],
            color=item.get("backgroundColor"),
            primary=bool(item.get("primary")),
            writable=item.get("accessRole") in ("owner", "writer"),
        )
        for item in response.json().get("items", [])
        if not item.get("deleted")
    ]
    calendars.sort(key=lambda c: (not c.primary, c.name.lower()))
    with _cache_lock:
        _cache[key] = (clock.monotonic(), calendars)
    return calendars


def same_calendar(a: str, b: str, calendars: list[Calendar]) -> bool:
    """'primary' is Google's alias for the user's main calendar, whose real id is their email."""
    if a == b:
        return True
    primary_id = next((c.id for c in calendars if c.primary), None)
    return {a, b} == {PRIMARY, primary_id}


def access_token(db: DbSession, user: User) -> str:
    """A fresh Google access token for other Google APIs on the same sign-in (Gmail)."""
    return _access_token(db, user)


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


def _parse(
    item: dict, tz: ZoneInfo, calendar_id: str = PRIMARY, color: str | None = None
) -> Event | None:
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
            item["id"],
            title,
            begins,
            ends,
            False,
            item.get("location"),
            begins.date(),
            last,
            calendar_id,
            color,
        )
    first = date.fromisoformat(start["date"])
    last = date.fromisoformat(end["date"]) - timedelta(days=1) if "date" in end else first
    return Event(
        item["id"],
        title,
        None,
        None,
        True,
        item.get("location"),
        first,
        max(first, last),
        calendar_id,
        color,
    )


def events_between(
    db: DbSession, user: User, first: date, last: date, *, fresh: bool = False
) -> list[Event]:
    """Events in the chosen calendars touching first..last (inclusive), all-day first."""
    read, _ = chosen(db, user)
    if user.is_demo:
        return _demo_events(db, user, first, last, read)
    key = (user.id, first, last, tuple(read))
    with _cache_lock:
        cached = _cache.get(key)
    if cached and not fresh and clock.monotonic() - cached[0] < CACHE_SECONDS:
        return cached[1]

    tz = ZoneInfo(user.timezone)
    start = datetime.combine(first, time.min, tz)
    end = datetime.combine(last + timedelta(days=1), time.min, tz)
    token = _access_token(db, user)
    colors: dict[str, str | None] = {}
    if len(read) > 1:  # colors only matter when calendars are mixed
        try:
            for c in list_calendars(db, user):
                colors[c.id] = c.color
                if c.primary:
                    colors[PRIMARY] = c.color
        except httpx.HTTPError:
            pass
    events: list[Event] = []
    seen: set[str] = set()
    for calendar_id in read:
        response = httpx.get(
            events_url(calendar_id),
            headers={"Authorization": f"Bearer {token}"},
            params={
                "timeMin": start.isoformat(),
                "timeMax": end.isoformat(),
                "singleEvents": "true",
                "orderBy": "startTime",
                "maxResults": 250,
            },
            timeout=10,
        )
        if response.status_code in (403, 404):
            logger.info("Skipped a calendar user %s can no longer read", user.id)
            continue
        response.raise_for_status()
        for item in response.json().get("items", []):
            uid = item.get("iCalUID") or item.get("id")
            event = _parse(item, tz, calendar_id, colors.get(calendar_id))
            if event and uid not in seen:  # an invite can sit in two chosen calendars
                seen.add(uid)
                events.append(event)
    events.sort(key=lambda e: (not e.all_day, e.start or start))
    with _cache_lock:
        _cache[key] = (clock.monotonic(), events)
    logger.info(
        "Fetched %s calendar events for user %s from %s calendars", len(events), user.id, len(read)
    )
    return events


def _demo_events(
    db: DbSession, user: User, first: date, last: date, read: list[str]
) -> list[Event]:
    tz = ZoneInfo(user.timezone)
    calendars = list_calendars(db, user)
    events = [
        event
        for calendar_id, item in demo_calendar.items(db, user, first, last)
        if any(same_calendar(calendar_id, r, calendars) for r in read)
        and (event := _parse(item, tz, calendar_id, demo_calendar.COLORS[calendar_id]))
        and event.last_day >= first
    ]
    earliest = datetime.combine(first, time.min, tz)
    return sorted(events, key=lambda e: (not e.all_day, e.start or earliest))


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
    calendar_id: str | None = None,
) -> Event:
    """Adds to calendar_id, or to the user's 'new events go to' calendar."""
    target = calendar_id or chosen(db, user)[1]
    body = _body(user, title, day, starts, ends, all_day)
    if user.is_demo:
        target, item = demo_calendar.create(db, user, target, body)
    else:
        item = _write(db, user, "POST", events_url(target), body)
    logger.info("User %s added a calendar event", user.id)
    event = _parse(item, ZoneInfo(user.timezone), target)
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
    calendar_id: str = PRIMARY,
) -> Event:
    body = _body(user, title, day, starts, ends, all_day)
    if user.is_demo:
        changed = demo_calendar.update(db, user, event_id, body)
        if changed is None:
            raise InvalidEvent("That event is gone.")
        calendar_id, item = changed
    else:
        url = f"{events_url(calendar_id)}/{quote(event_id, safe='')}"
        item = _write(db, user, "PATCH", url, body)
    logger.info("User %s changed a calendar event", user.id)
    event = _parse(item, ZoneInfo(user.timezone), calendar_id)
    assert event is not None
    return event


def delete_event(db: DbSession, user: User, event_id: str, calendar_id: str = PRIMARY) -> None:
    if user.is_demo:
        demo_calendar.remove(db, user, event_id)
        return
    _write(db, user, "DELETE", f"{events_url(calendar_id)}/{quote(event_id, safe='')}")
    logger.info("User %s deleted a calendar event", user.id)


def choose(db: DbSession, user: User, read: list[str], write: str) -> None:
    """Save which calendars Vie reads and where new events go."""
    calendars = list_calendars(db, user)
    known = {c.id: c for c in calendars}
    read = [c for c in dict.fromkeys(read) if c in known or c == PRIMARY]
    if not read:
        raise InvalidEvent("Pick at least one calendar.")
    target = known.get(write)
    if write != PRIMARY and (target is None or not target.writable):
        raise InvalidEvent("New events can only go to a calendar you can edit.")
    row = db.scalar(select(UserSettings).where(UserSettings.user_id == user.id))
    if row is None:
        row = UserSettings(user_id=user.id)
        db.add(row)
    row.calendar_ids = read
    row.write_calendar_id = write
    db.commit()
    clear_cache(user.id)
    logger.info("User %s now reads %s calendars", user.id, len(read))
