from datetime import date, datetime, time
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.models import Feedback, NotificationType


class AlertOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    type: NotificationType
    kind: Literal["money", "reminders", "insights", "food"]
    title: str
    body: str
    deep_link: str | None
    at: datetime
    read: bool
    feedback: Feedback | None
    wants_feedback: bool


class AlertDay(BaseModel):
    date: date
    alerts: list[AlertOut]


class Inbox(BaseModel):
    unread: int
    days: list[AlertDay]


class FeedbackIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    feedback: Feedback


class PushKeys(BaseModel):
    p256dh: str = Field(max_length=200)
    auth: str = Field(max_length=100)


class SubscriptionIn(BaseModel):
    endpoint: str = Field(max_length=2000, pattern=r"^https://")
    keys: PushKeys


class EndpointIn(BaseModel):
    endpoint: str = Field(max_length=2000)


class PushStatus(BaseModel):
    public_key: str | None
    devices: int


class TestResult(BaseModel):
    devices: int


class ReminderSlot(BaseModel):
    at: time
    sent: bool
    upcoming: bool
    title: str | None
    body: str | None


class UnreadCount(BaseModel):
    unread: int
