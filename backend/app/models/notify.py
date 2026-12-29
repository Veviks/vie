import enum
from datetime import datetime

from sqlalchemy import DateTime, Enum, ForeignKey, Integer, String, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class NotificationType(enum.StrEnum):
    scheduled_reminder = "scheduled_reminder"
    before_workout = "before_workout"
    after_purchase = "after_purchase"
    ahead_of_pace = "ahead_of_pace"
    late_night = "late_night"
    weekly_insight = "weekly_insight"
    month_review = "month_review"
    food_gap = "food_gap"
    food_summary = "food_summary"
    food_over = "food_over"
    task_due = "task_due"
    mail_summary = "mail_summary"
    sit_on_it = "sit_on_it"
    day_recap = "day_recap"
    problem = "problem"
    test = "test"


class Feedback(enum.StrEnum):
    ok = "ok"
    planned = "planned"


class Notification(Base):
    """Everything Vie tells the user. Feeds the inbox; pushed when it's due."""

    __tablename__ = "notifications"
    __table_args__ = (UniqueConstraint("user_id", "dedupe_key"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    type: Mapped[NotificationType] = mapped_column(Enum(NotificationType, name="notification_type"))
    title: Mapped[str] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(Text)
    deep_link: Mapped[str | None] = mapped_column(String(200))
    dedupe_key: Mapped[str] = mapped_column(String(200))
    scheduled_for: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    feedback: Mapped[Feedback | None] = mapped_column(Enum(Feedback, name="notification_feedback"))
    # The expense a money alert is about, so "It was planned" can be traced back to it.
    expense_id: Mapped[int | None] = mapped_column(ForeignKey("expenses.id", ondelete="SET NULL"))
    # What a reminder was about ("task:12"), so the next one is about something else.
    topic: Mapped[str | None] = mapped_column(String(80))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class PushSubscription(Base):
    __tablename__ = "push_subscriptions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    endpoint: Mapped[str] = mapped_column(Text, unique=True)
    p256dh: Mapped[str] = mapped_column(String(200))
    auth: Mapped[str] = mapped_column(String(100))
    user_agent: Mapped[str | None] = mapped_column(String(400))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
