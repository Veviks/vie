from datetime import UTC, datetime

import httpx
from fastapi import APIRouter

from app.db import DbSession
from app.deps import CurrentUser
from app.schemas.calendar import CalendarToday, EventOut
from app.services import calendar, money

router = APIRouter(prefix="/api/calendar", tags=["calendar"])


@router.get("/today", response_model=CalendarToday)
def today(user: CurrentUser, db: DbSession) -> CalendarToday:
    try:
        events = calendar.events_on(db, user, money.local_today(user))
    except calendar.NotConnected:
        return CalendarToday(connected=False, available=True, events=[])
    except httpx.HTTPError:
        return CalendarToday(connected=True, available=False, events=[])
    upcoming = calendar.next_event(events, datetime.now(UTC))
    return CalendarToday(
        connected=True,
        available=True,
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
            )
            for e in events
        ],
    )
