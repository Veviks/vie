from datetime import date, datetime
from datetime import time as Time

from pydantic import BaseModel, ConfigDict, Field

from app.models import MealType


class ExerciseIn(BaseModel):
    name: str = Field(max_length=60)
    sets: int = Field(default=3, ge=1, le=20)
    reps: str = Field(default="", max_length=20)


class RoutineItemOut(BaseModel):
    id: int
    weekday: int | None  # usual day, 0 = Monday; None = any day
    workout_type: str
    time: Time | None
    duration_min: int
    exercises: list[ExerciseIn]


class RoutineItemIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    weekday: int | None = Field(default=None, ge=0, le=6)
    workout_type: str = Field(min_length=1, max_length=80)
    time: Time | None = None
    duration_min: int = Field(default=45, ge=5, le=300)
    exercises: list[ExerciseIn] = Field(default_factory=list, max_length=20)


class WorkoutLogOut(BaseModel):
    id: int
    date: date
    at: Time | None
    workout_type: str
    duration_min: int | None
    routine_item_id: int | None
    notes: str | None


class WorkoutLogIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    date: date
    workout_type: str | None = Field(default=None, max_length=80)
    routine_item_id: int | None = None
    at: Time | None = None
    duration_min: int | None = Field(default=None, ge=5, le=300)
    notes: str | None = Field(default=None, max_length=300)


class WorkoutLogUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    date: date
    workout_type: str = Field(min_length=1, max_length=80)
    at: Time | None = None
    duration_min: int | None = Field(default=None, ge=5, le=300)
    notes: str | None = Field(default=None, max_length=300)


class DayOut(BaseModel):
    date: date
    workouts: list[WorkoutLogOut]
    usual: RoutineItemOut | None  # a saved workout usually done this weekday


class MealOut(BaseModel):
    id: int
    meal_type: MealType
    description: str
    eaten_at: datetime
    feeling: str | None
    calories: int | None
    calories_source: str | None  # estimate, photo, manual


class MealIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    description: str = Field(min_length=1, max_length=300)
    meal_type: MealType | None = None
    eaten_at: datetime | None = None
    feeling: str | None = None


class MealUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    description: str | None = Field(default=None, min_length=1, max_length=300)
    meal_type: MealType | None = None
    eaten_at: datetime | None = None
    feeling: str | None = None
    clear_feeling: bool = False
    calories: int | None = Field(default=None, ge=0, le=5000)
    clear_calories: bool = False


class CaloriesToday(BaseModel):
    tracking: bool
    target: int | None
    eaten: int
    unknown: int  # meals without an estimate


class MealPhotoIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    image: str = Field(max_length=7_500_000)  # base64, about 5 MB
    media_type: str = Field(max_length=20)
    note: str | None = Field(default=None, max_length=200)
    eaten_at: datetime | None = None


class BodyToday(BaseModel):
    today: date
    week: list[DayOut]  # Monday to Sunday
    done_this_week: int  # workouts logged this week
    goal: int | None  # workouts a week they aim for
    suggestion: RoutineItemOut | None  # today's usual workout, until something is logged
    body_line: str | None  # today's Body pillar line
    meals: list[MealOut]
    tip: str | None
    calories: CaloriesToday


class CaloriePlanIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sex: str
    age: int
    height_cm: int
    weight_kg: float
    goal: str
    goal_pace: str | None = None


class CaloriePlanOut(BaseModel):
    resting: int
    workouts_per_week: int
    activity_factor: float
    activity_label: str
    maintenance: int
    adjustment: int
    target: int
    floored: bool
