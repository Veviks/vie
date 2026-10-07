from datetime import datetime

from pydantic import BaseModel


class EventOut(BaseModel):
    id: str
    title: str
    start: datetime | None
    end: datetime | None
    all_day: bool
    location: str | None
    is_workout: bool
    is_next: bool


class CalendarToday(BaseModel):
    connected: bool
    available: bool  # False when Google couldn't be reached right now
    events: list[EventOut]
