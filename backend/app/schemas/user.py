from datetime import time
from typing import Literal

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
    is_demo: bool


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
    smart_month_review: bool
    smart_mail_summary: bool
    smart_day_recap: bool
    budget_cycle_day: int
    track_calories: bool
    calorie_target: int | None
    food_gap_alerts: bool
    food_summary_alerts: bool
    food_over_alerts: bool
    calorie_mode: str
    sex: str | None
    age: int | None
    height_cm: int | None
    weight_kg: float | None
    goal: str | None
    goal_pace: str | None
    palette: str
    weekly_workout_goal: int | None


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
    smart_month_review: bool | None = None
    smart_mail_summary: bool | None = None
    smart_day_recap: bool | None = None
    budget_cycle_day: int | None = Field(default=None, ge=1, le=28)
    track_calories: bool | None = None
    calorie_target: int | None = Field(default=None, ge=800, le=6000)
    food_gap_alerts: bool | None = None
    food_summary_alerts: bool | None = None
    food_over_alerts: bool | None = None
    calorie_mode: Literal["manual", "calculated"] | None = None
    sex: Literal["female", "male"] | None = None
    age: int | None = Field(default=None, ge=16, le=100)
    height_cm: int | None = Field(default=None, ge=120, le=230)
    weight_kg: float | None = Field(default=None, ge=35, le=250)
    goal: Literal["lose", "maintain", "gain"] | None = None
    goal_pace: Literal["gentle", "steady"] | None = None
    palette: Literal["pearl", "paper", "ink", "pop", "ocean", "sage", "night"] | None = None
    weekly_workout_goal: int | None = Field(default=None, ge=1, le=14)
