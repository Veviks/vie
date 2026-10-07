from datetime import date, datetime, time

from pydantic import BaseModel, ConfigDict, Field


class EventOut(BaseModel):
    id: str
    title: str
    start: datetime | None
    end: datetime | None
    all_day: bool
    location: str | None
    is_workout: bool
    is_next: bool
    calendar_id: str
    color: str | None


class CalendarToday(BaseModel):
    connected: bool
    available: bool  # False when Google couldn't be reached right now
    can_edit: bool
    events: list[EventOut]


class AgendaItemOut(BaseModel):
    kind: str  # "event" or "task"
    id: str
    title: str
    start: datetime | None
    end: datetime | None
    all_day: bool
    done: bool
    is_next: bool
    calendar_id: str | None
    color: str | None


class AgendaDayOut(BaseModel):
    date: date
    items: list[AgendaItemOut]


class WeekOut(BaseModel):
    connected: bool
    available: bool
    can_edit: bool
    days: list[AgendaDayOut]


class EventIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=200)
    date: date
    start: time | None = None
    end: time | None = None
    all_day: bool = False


class CalendarOut(BaseModel):
    id: str
    name: str
    color: str | None
    primary: bool
    writable: bool
    selected: bool
    receives_new: bool  # new events go here


class CalendarChoice(BaseModel):
    can_list: bool
    calendars: list[CalendarOut]


class CalendarChoiceIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    read: list[str] = Field(min_length=1, max_length=30)
    write: str = Field(max_length=300)
