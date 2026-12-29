import enum
from datetime import datetime, time
from decimal import Decimal

from sqlalchemy import (
    ARRAY,
    Boolean,
    ColumnElement,
    DateTime,
    Enum,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Time,
    and_,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base


class ReminderTone(enum.StrEnum):
    gentle = "gentle"
    balanced = "balanced"
    tough_love = "tough_love"


class MoneyHarshness(enum.StrEnum):
    soft = "soft"
    direct = "direct"
    brutal = "brutal"


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    email: Mapped[str] = mapped_column(String(320), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(200))
    is_admin: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    timezone: Mapped[str] = mapped_column(
        String(64), default="Asia/Jerusalem", server_default="Asia/Jerusalem"
    )
    onboarding_completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    # WhatsApp Q&A: the linked number in E.164 (+972...), set once they send their code.
    whatsapp_number: Mapped[str | None] = mapped_column(String(20), unique=True)
    whatsapp_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # The pending one-time code (only its hash is kept) and when it stops working.
    whatsapp_code_hash: Mapped[str | None] = mapped_column(String(64), index=True)
    whatsapp_code_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    # Set only on a demo account (services/demo.py): made-up data, deleted once this passes.
    demo_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)

    settings: Mapped["UserSettings | None"] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )

    @property
    def is_demo(self) -> bool:
        return self.demo_expires_at is not None

    @classmethod
    def gets_jobs(cls) -> ColumnElement[bool]:
        """Who the scheduled jobs run for: active people, not demo accounts."""
        return and_(cls.is_active.is_(True), cls.demo_expires_at.is_(None))


class UserSettings(Base):
    __tablename__ = "user_settings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), unique=True, index=True
    )
    wake_time: Mapped[time | None] = mapped_column(Time)
    sleep_time: Mapped[time | None] = mapped_column(Time)
    quiet_hours_start: Mapped[time | None] = mapped_column(Time)
    quiet_hours_end: Mapped[time | None] = mapped_column(Time)
    reminder_times: Mapped[list[time]] = mapped_column(
        ARRAY(Time), default=list, server_default="{}"
    )
    reminder_tone: Mapped[ReminderTone] = mapped_column(
        Enum(ReminderTone, name="reminder_tone"),
        default=ReminderTone.balanced,
        server_default=ReminderTone.balanced.value,
    )
    money_harshness: Mapped[MoneyHarshness] = mapped_column(
        Enum(MoneyHarshness, name="money_harshness"),
        default=MoneyHarshness.direct,
        server_default=MoneyHarshness.direct.value,
    )
    smart_before_workouts: Mapped[bool] = mapped_column(Boolean, server_default="true")
    smart_after_purchase: Mapped[bool] = mapped_column(Boolean, server_default="true")
    smart_ahead_of_pace: Mapped[bool] = mapped_column(Boolean, server_default="true")
    smart_late_night: Mapped[bool] = mapped_column(Boolean, server_default="true")
    smart_weekly_insight: Mapped[bool] = mapped_column(Boolean, server_default="true")
    smart_month_review: Mapped[bool] = mapped_column(Boolean, server_default="true")
    smart_mail_summary: Mapped[bool] = mapped_column(Boolean, server_default="true")
    smart_day_recap: Mapped[bool] = mapped_column(Boolean, server_default="true")
    # The day each budget "month" starts (1-28), e.g. 10 for a cycle from the 10th to the 9th.
    budget_cycle_day: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    # Which Google calendars Vie reads (empty = just the primary one), and where new events go.
    calendar_ids: Mapped[list[str]] = mapped_column(
        ARRAY(String(300)), default=list, server_default="{}"
    )
    write_calendar_id: Mapped[str | None] = mapped_column(String(300))
    # Calories are opt-in (Vie's default is no calorie talk). The target is the user's own number.
    track_calories: Mapped[bool] = mapped_column(Boolean, server_default="false")
    calorie_target: Mapped[int | None] = mapped_column(Integer)
    food_gap_alerts: Mapped[bool] = mapped_column(Boolean, server_default="true")
    food_summary_alerts: Mapped[bool] = mapped_column(Boolean, server_default="true")
    food_over_alerts: Mapped[bool] = mapped_column(Boolean, server_default="true")
    # A calculated target (calorie_mode "calculated") comes from these, the goal and the routine.
    calorie_mode: Mapped[str] = mapped_column(String(10), server_default="manual")
    sex: Mapped[str | None] = mapped_column(String(10))  # female, male
    age: Mapped[int | None] = mapped_column(Integer)
    height_cm: Mapped[int | None] = mapped_column(Integer)
    weight_kg: Mapped[Decimal | None] = mapped_column(Numeric(5, 1))
    goal: Mapped[str | None] = mapped_column(String(10))  # lose, maintain, gain
    goal_pace: Mapped[str | None] = mapped_column(String(10))  # gentle, steady
    # The color theme the user picked (frontend palettes: pearl, paper, ink, pop, ocean, ...).
    palette: Mapped[str] = mapped_column(String(12), server_default="pearl")
    # Workouts a week they aim for; any workout logged counts toward it.
    weekly_workout_goal: Mapped[int | None] = mapped_column(Integer, nullable=True)

    user: Mapped[User] = relationship(back_populates="settings")
