"""The 2027 redesign: small things, the good night check-in, Sit on it, and the year's goals."""

from datetime import date, datetime

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class SmallThing(Base):
    """Something small the user wants most days for Mind or Love: "20 pages", "Call mom"."""

    __tablename__ = "small_things"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    area: Mapped[str] = mapped_column(String(10))  # mind, love
    name: Mapped[str] = mapped_column(String(40))
    sort_order: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    archived: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class SmallThingLog(Base):
    """One small thing, done on one day."""

    __tablename__ = "small_thing_logs"
    __table_args__ = (
        UniqueConstraint("thing_id", "date"),
        Index("ix_small_thing_logs_user_date", "user_id", "date"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    thing_id: Mapped[int] = mapped_column(ForeignKey("small_things.id", ondelete="CASCADE"))
    date: Mapped[date] = mapped_column(Date)  # the user's local date


class CheckIn(Base):
    """The good night check-in: how the day felt, a line about it, and tomorrow's one thing."""

    __tablename__ = "check_ins"
    __table_args__ = (UniqueConstraint("user_id", "date"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    date: Mapped[date] = mapped_column(Date)
    mood: Mapped[int] = mapped_column(Integer)  # 0 heavy, 1 meh, 2 okay, 3 good, 4 lovely
    line: Mapped[str | None] = mapped_column(String(300))
    tomorrow: Mapped[str | None] = mapped_column(String(200))
    # Tomorrow's one thing is also a to-do, so it's waiting on Home in the morning.
    task_id: Mapped[int | None] = mapped_column(ForeignKey("tasks.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Pause(Base):
    """Sit on it: something the user nearly bought. Vie asks again the next morning."""

    __tablename__ = "pauses"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(80))
    price: Mapped[int] = mapped_column(Integer)  # agorot
    ask_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # waiting, dropped (let it go), wished (moved to the wish list), bought
    status: Mapped[str] = mapped_column(String(10), default="waiting", server_default="waiting")
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    expense_id: Mapped[int | None] = mapped_column(ForeignKey("expenses.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class YearTalk(Base):
    """Where the user is in the conversation about their year, so they can stop and come back."""

    __tablename__ = "year_talks"
    __table_args__ = (UniqueConstraint("user_id", "year"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    year: Mapped[int] = mapped_column(Integer)
    state: Mapped[dict] = mapped_column(JSONB, default=dict, server_default="{}")
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class YearGoal(Base):
    """A goal for the year, built from the user's own answers and approved by them."""

    __tablename__ = "year_goals"
    __table_args__ = (Index("ix_year_goals_user_year", "user_id", "year"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    year: Mapped[int] = mapped_column(Integer)
    area: Mapped[str] = mapped_column(String(10))  # money, body, mind, love, work, home
    title: Mapped[str] = mapped_column(String(80))
    # How progress is counted: "count" and "money" by the user (money in agorot); "workouts",
    # "no_spend" and "thing" by Vie, from what they already log.
    measure: Mapped[str] = mapped_column(String(10))
    target: Mapped[int] = mapped_column(Integer)
    how: Mapped[str | None] = mapped_column(String(120))
    said: Mapped[str | None] = mapped_column(String(300))
    starts_on: Mapped[date] = mapped_column(Date)
    thing_id: Mapped[int | None] = mapped_column(ForeignKey("small_things.id", ondelete="SET NULL"))
    sort_order: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class YearGoalLog(Base):
    """Progress the user added themselves. A correction is a negative amount."""

    __tablename__ = "year_goal_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    goal_id: Mapped[int] = mapped_column(
        ForeignKey("year_goals.id", ondelete="CASCADE"), index=True
    )
    date: Mapped[date] = mapped_column(Date)
    amount: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
