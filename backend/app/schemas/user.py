from datetime import time

from pydantic import BaseModel, ConfigDict, Field

from app.models import MoneyHarshness, ReminderTone


class MeResponse(BaseModel):
    id: int
    email: str
    name: str
    is_admin: bool
    timezone: str
    needs_onboarding: bool
    calendar_connected: bool


class SettingsResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    wake_time: time | None
    sleep_time: time | None
    quiet_hours_start: time | None
    quiet_hours_end: time | None
    reminder_times: list[time]
    reminder_tone: ReminderTone
    money_harshness: MoneyHarshness
    smart_before_workouts: bool
    smart_after_purchase: bool
    smart_ahead_of_pace: bool
    smart_late_night: bool
    smart_weekly_insight: bool
    budget_cycle_day: int


class SettingsUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    wake_time: time | None = None
    sleep_time: time | None = None
    quiet_hours_start: time | None = None
    quiet_hours_end: time | None = None
    reminder_times: list[time] | None = Field(default=None, max_length=12)
    reminder_tone: ReminderTone | None = None
    money_harshness: MoneyHarshness | None = None
    smart_before_workouts: bool | None = None
    smart_after_purchase: bool | None = None
    smart_ahead_of_pace: bool | None = None
    smart_late_night: bool | None = None
    smart_weekly_insight: bool | None = None
    budget_cycle_day: int | None = Field(default=None, ge=1, le=28)
