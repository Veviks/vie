from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, date, datetime, timedelta

import httpx
from fastapi import APIRouter, HTTPException, Response, status

from app.db import DbSession
from app.deps import CurrentUser
from app.schemas.calendar import (
    AgendaDayOut,
    AgendaItemOut,
    CalendarChoice,
    CalendarChoiceIn,
    CalendarOut,
    CalendarToday,
    EventIn,
    EventOut,
    WeekOut,
)
from app.services import agenda, calendar, money

router = APIRouter(prefix="/api/calendar", tags=["calendar"])

NEEDS_PERMISSION = "Allow Vie to edit your calendar first."


@router.get("/today", response_model=CalendarToday)
def today(user: CurrentUser, db: DbSession) -> CalendarToday:
    can_edit = calendar.can_edit(db, user)
    try:
        events = calendar.events_on(db, user, money.local_today(user))
    except calendar.NotConnected:
        return CalendarToday(connected=False, available=True, can_edit=False, events=[])
    except httpx.HTTPError:
        return CalendarToday(connected=True, available=False, can_edit=can_edit, events=[])
    upcoming = calendar.next_event(events, datetime.now(UTC))
    return CalendarToday(
        connected=True,
        available=True,
        can_edit=can_edit,
        events=[
            EventOut(
                id=e.id,
                title=e.title,
                start=e.start,
                end=e.end,
                all_day=e.all_day,
                location=e.location,
                is_workout=e.is_workout,
                is_next=upcoming is not None and e.id == upcoming.id,
                calendar_id=e.calendar_id,
                color=e.color,
            )
            for e in events
        ],
    )


@router.get("/week", response_model=WeekOut)
def week(user: CurrentUser, db: DbSession, start: date | None = None) -> WeekOut:
    """Seven days from `start` (default: this week's Sunday)."""
    today = money.local_today(user)
    first = start or today - timedelta(days=(today.weekday() + 1) % 7)
    return _agenda_out(agenda.week(db, user, first))


@router.get("/month", response_model=WeekOut)
def month(user: CurrentUser, db: DbSession, month: str | None = None) -> WeekOut:
    """The month view: whole weeks (Sunday to Saturday) covering `month` (YYYY-MM, default
    this month)."""
    today = money.local_today(user)
    try:
        year, number = (int(x) for x in month.split("-")) if month else (today.year, today.month)
        first, count = agenda.month_grid(year, number)
    except ValueError as exc:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY, "Use a month like 2026-12."
        ) from exc
    return _agenda_out(agenda.days_from(db, user, first, count))


def _agenda_out(result: agenda.Week) -> WeekOut:
    now = datetime.now(UTC)
    upcoming = next(
        (
            i
            for d in result.days
            for i in d.items
            if not i.all_day and not i.done and i.end and i.end > now
        ),
        None,
    )
    return WeekOut(
        connected=result.connected,
        available=result.available,
        can_edit=result.can_edit,
        days=[
            AgendaDayOut(
                date=d.date,
                items=[
                    AgendaItemOut(
                        kind=i.kind,
                        id=i.id,
                        title=i.title,
                        start=i.start,
                        end=i.end,
                        all_day=i.all_day,
                        done=i.done,
                        is_next=i is upcoming,
                        calendar_id=i.calendar_id,
                        color=i.color,
                    )
                    for i in d.items
                ],
            )
            for d in result.days
        ],
    )


@contextmanager
def _google_errors() -> Iterator[None]:
    try:
        yield
    except calendar.InvalidEvent as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc)) from exc
    except (calendar.NeedsPermission, calendar.NotConnected) as exc:
        raise HTTPException(status.HTTP_403_FORBIDDEN, NEEDS_PERMISSION) from exc
    except httpx.HTTPError as exc:
        raise HTTPException(
            status.HTTP_502_BAD_GATEWAY, "Google Calendar didn't answer. Try again."
        ) from exc


def _event_out(e: calendar.Event) -> EventOut:
    return EventOut(
        id=e.id,
        title=e.title,
        start=e.start,
        end=e.end,
        all_day=e.all_day,
        location=e.location,
        is_workout=e.is_workout,
        is_next=False,
        calendar_id=e.calendar_id,
        color=e.color,
    )


@router.post("/events", response_model=EventOut, status_code=status.HTTP_201_CREATED)
def add_event(body: EventIn, user: CurrentUser, db: DbSession) -> EventOut:
    with _google_errors():
        e = calendar.create_event(
            db, user, body.title, body.date, body.start, body.end, body.all_day
        )
    return _event_out(e)


@router.patch("/events/{event_id}", response_model=EventOut)
def change_event(
    event_id: str, body: EventIn, user: CurrentUser, db: DbSession, calendar_id: str = "primary"
) -> EventOut:
    with _google_errors():
        e = calendar.update_event(
            db,
            user,
            event_id,
            body.title,
            body.date,
            body.start,
            body.end,
            body.all_day,
            calendar_id,
        )
    return _event_out(e)


@router.delete("/events/{event_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_event(
    event_id: str, user: CurrentUser, db: DbSession, calendar_id: str = "primary"
) -> Response:
    with _google_errors():
        calendar.delete_event(db, user, event_id, calendar_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


def _choice(user: CurrentUser, db: DbSession) -> CalendarChoice:
    with _google_errors():
        calendars = calendar.list_calendars(db, user)
    read, write = calendar.chosen(db, user)
    return CalendarChoice(
        can_list=calendar.can_list(db, user),
        calendars=[
            CalendarOut(
                id=c.id,
                name=c.name,
                color=c.color,
                primary=c.primary,
                writable=c.writable,
                selected=any(calendar.same_calendar(c.id, r, calendars) for r in read),
                receives_new=calendar.same_calendar(c.id, write, calendars),
            )
            for c in calendars
        ],
    )


@router.get("/calendars", response_model=CalendarChoice)
def calendars(user: CurrentUser, db: DbSession) -> CalendarChoice:
    """The user's Google calendars, which ones Vie reads, and where new events go."""
    return _choice(user, db)


@router.put("/calendars", response_model=CalendarChoice)
def choose_calendars(body: CalendarChoiceIn, user: CurrentUser, db: DbSession) -> CalendarChoice:
    with _google_errors():
        calendar.choose(db, user, body.read, body.write)
    return _choice(user, db)
