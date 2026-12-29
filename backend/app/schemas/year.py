from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

AreaKey = Literal["money", "body", "mind", "love", "work", "home"]


class _In(BaseModel):
    model_config = ConfigDict(extra="forbid")


# The friends on Home


class SmallThingOut(BaseModel):
    id: int
    area: str
    name: str
    done: bool


class FriendOut(BaseModel):
    area: str
    percent: int
    level: int
    value: str
    label: str
    line: str
    empty: bool
    things: list[SmallThingOut]


class SmallThingIn(_In):
    area: Literal["mind", "love"]
    name: str = Field(min_length=1, max_length=40)


class DoneIn(_In):
    done: bool


# Tell Vie anything


class TellIn(_In):
    text: str = Field(min_length=1, max_length=300)


class LoggedOut(BaseModel):
    kind: str
    id: int
    area: str
    what: str
    where: str


class TellOut(BaseModel):
    logged: list[LoggedOut]
    missed: list[str]
    answer: str | None


# Good night


class CheckInIn(_In):
    mood: int = Field(ge=0, le=4)
    line: str | None = Field(default=None, max_length=300)
    tomorrow: str | None = Field(default=None, max_length=200)


class CheckInOut(BaseModel):
    date: date
    mood: int
    line: str | None
    tomorrow: str | None


class TonightOut(BaseModel):
    date: date
    evening: bool  # time to offer it on Home
    saved: CheckInOut | None
    notes: list[str]  # what Vie says for each mood
    recent: list[CheckInOut]


class RecapRow(BaseModel):
    area: str  # money, body, mind, love, todo
    level: int
    title: str
    note: str


class RecapOut(BaseModel):
    date: date
    text: str
    rows: list[RecapRow]


# Sit on it


class PauseIn(_In):
    text: str = Field(min_length=1, max_length=200)  # "running shoes 480"


class PauseOut(BaseModel):
    id: int
    name: str
    price: int
    put_aside: int
    days_of_line: int | None
    ask_at: datetime


class PausesOut(BaseModel):
    waiting: list[PauseOut]
    let_go: int  # agorot this budget month


class DecideIn(_In):
    choice: Literal["drop", "wish", "buy"]


# The year


class OptionOut(BaseModel):
    text: str
    react: str


class AreaOut(BaseModel):
    key: str
    question: str
    options: list[OptionOut]
    follow: str
    follow_options: list[OptionOut]


class YearGoalOut(BaseModel):
    id: int
    area: str
    title: str
    measure: str
    target: int
    done: int
    percent: int
    level: int
    note: str
    how: str | None
    said: str | None


class YearOut(BaseModel):
    year: int
    tab_open: bool
    day: int  # 0 before the year starts
    days_in_year: int
    days: list[str | None]
    goals: list[YearGoalOut]
    talk: dict[str, Any]
    areas: list[AreaOut]
    sparks: list[str]
    room: list[OptionOut]


class YearTabOut(BaseModel):
    year: int
    open: bool


class CustomFollow(_In):
    follow: str = Field(max_length=120)
    options: list[str] = Field(max_length=4)


class TalkIn(_In):
    step: Literal["hello", "dream", "areas", "ask", "room", "plan"]
    dream: str = Field(default="", max_length=1000)
    areas: list[AreaKey] = Field(default_factory=list, max_length=3)
    at: int = Field(default=0, ge=0, le=6)
    answers: dict[AreaKey, list[str | None]] = Field(default_factory=dict)
    follows: dict[AreaKey, CustomFollow] = Field(default_factory=dict)
    room: int | None = Field(default=None, ge=0, le=2)


class HearIn(_In):
    dream: str = Field(min_length=1, max_length=1000)


class HearOut(BaseModel):
    areas: list[str]


class ReactIn(_In):
    area: AreaKey
    question: Literal["main", "follow"]
    text: str = Field(min_length=1, max_length=300)


class ReactOut(BaseModel):
    react: str
    follow: str | None
    options: list[str]


class AnswerIn(_In):
    area: AreaKey
    main: str = Field(min_length=1, max_length=300)
    follow: str | None = Field(default=None, max_length=300)


class BuildIn(_In):
    dream: str = Field(default="", max_length=1000)
    answers: list[AnswerIn] = Field(min_length=1, max_length=3)
    room: int | None = Field(default=None, ge=0, le=2)


class DraftIO(_In):
    area: AreaKey
    title: str = Field(min_length=1, max_length=80)
    measure: Literal["count", "money", "workouts", "no_spend", "thing"]
    target: int = Field(ge=1, le=500_000)
    step: int = Field(ge=1, le=100_000)
    how: str = Field(max_length=120)
    said: str = Field(max_length=700)
    small_thing: str = Field(default="", max_length=40)


class ApproveIn(_In):
    goals: list[DraftIO] = Field(min_length=1, max_length=3)
    room: int | None = Field(default=None, ge=0, le=2)


class ProgressIn(_In):
    amount: str = Field(max_length=20)  # "1", or "₪200" for money
    take_back: bool = False
