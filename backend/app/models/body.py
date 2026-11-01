import enum
from datetime import date, datetime, time
from decimal import Decimal

from sqlalchemy import (
    Date,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    Time,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base


class RoutineItem(Base):
    """A saved workout, e.g. Lower body, to log in one tap.

    A usual day and time are optional: they suggest it that day and time the before-workout
    reminder, but nothing is "missed" when it doesn't happen.
    """

    __tablename__ = "routine_items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    weekday: Mapped[int | None] = mapped_column(Integer, nullable=True)  # 0 = Monday; None = any
    workout_type: Mapped[str] = mapped_column(String(80))
    time: Mapped[time | None] = mapped_column(Time, nullable=True)
    duration_min: Mapped[int] = mapped_column(Integer, default=45, server_default="45")
    # [{"name": "Squats", "sets": 4, "reps": "10"}]; reps is text so "10 each" works.
    exercises: Mapped[list[dict]] = mapped_column(JSONB, default=list, server_default="[]")


class SessionStatus(enum.StrEnum):
    planned = "planned"
    done = "done"
    skipped = "skipped"
    swapped = "swapped"


class WorkoutLog(Base):
    """A workout the user did: any kind, any time, as many a day as they like."""

    __tablename__ = "workout_logs"
    __table_args__ = (Index("ix_workout_logs_user_date", "user_id", "date"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    date: Mapped[date] = mapped_column(Date)  # the user's local date
    at: Mapped[time | None] = mapped_column(Time, nullable=True)
    workout_type: Mapped[str] = mapped_column(String(80))
    duration_min: Mapped[int | None] = mapped_column(Integer, nullable=True)
    routine_item_id: Mapped[int | None] = mapped_column(
        ForeignKey("routine_items.id", ondelete="SET NULL")
    )
    notes: Mapped[str | None] = mapped_column(String(300))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class WorkoutSession(Base):
    """Per-day cache of the "Before your workout" tip. (It once tracked done, skipped and swapped;
    workouts done now live in WorkoutLog.)"""

    __tablename__ = "workout_sessions"
    __table_args__ = (UniqueConstraint("user_id", "date"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    date: Mapped[date] = mapped_column(Date)
    routine_item_id: Mapped[int | None] = mapped_column(
        ForeignKey("routine_items.id", ondelete="SET NULL")
    )
    status: Mapped[SessionStatus] = mapped_column(
        Enum(SessionStatus, name="session_status"), default=SessionStatus.planned
    )
    # Set when today's workout was swapped for another one from the routine.
    swapped_from_id: Mapped[int | None] = mapped_column(
        ForeignKey("routine_items.id", ondelete="SET NULL")
    )
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # The "Before your workout" tip, remade only when the facts behind it change.
    tip: Mapped[str | None] = mapped_column(Text)
    tip_key: Mapped[str | None] = mapped_column(String(64))

    routine_item: Mapped[RoutineItem | None] = relationship(foreign_keys=[routine_item_id])


class MealType(enum.StrEnum):
    breakfast = "breakfast"
    lunch = "lunch"
    dinner = "dinner"
    snack = "snack"


class Meal(Base):
    """A meal in free text, with how it felt. No calories, ever, unless asked."""

    __tablename__ = "meals"
    __table_args__ = (Index("ix_meals_user_eaten", "user_id", "eaten_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    meal_type: Mapped[MealType] = mapped_column(Enum(MealType, name="meal_type"))
    description: Mapped[str] = mapped_column(String(300))
    eaten_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # Only when the user tracks calories. source: estimate (from the text), photo, or manual.
    calories: Mapped[int | None] = mapped_column(Integer)
    calories_source: Mapped[str | None] = mapped_column(String(10))
    # Estimated with the calories (Claude reads each item; code adds them up). Grams; veg in
    # servings of about 80 g.
    protein_g: Mapped[int | None] = mapped_column(Integer)
    carbs_g: Mapped[int | None] = mapped_column(Integer)
    fat_g: Mapped[int | None] = mapped_column(Integer)
    veg_servings: Mapped[Decimal | None] = mapped_column(Numeric(3, 1))
    feeling: Mapped[str | None] = mapped_column(String(30))  # energized, steady, heavy, tired...
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
