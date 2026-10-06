"""The evening ahead-of-pace check: one alert per category, at most every few days."""

import logging
from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.orm import Session as DbSession

from app.models import (
    Feedback,
    MoneyHarshness,
    Notification,
    NotificationType,
    User,
    UserSettings,
)
from app.services import agent, money, notifications, pace, prompts
from app.services.money_format import format_shekels

logger = logging.getLogger(__name__)

CHECK_AT = time(20, 0)
QUIET_DAYS = 3  # don't nag about the same category more often than this


def _key(category_id: int) -> str:
    return f"ahead:{category_id}"


def _recently_alerted(db: DbSession, user: User, category_id: int, now: datetime) -> bool:
    return (
        db.scalar(
            select(func.count())
            .select_from(Notification)
            .where(
                Notification.user_id == user.id,
                Notification.type == NotificationType.ahead_of_pace,
                Notification.dedupe_key.like(_key(category_id) + ":%"),
                Notification.scheduled_for > now - timedelta(days=QUIET_DAYS),
            )
        )
        > 0
    )


def _marked_planned_this_month(
    db: DbSession, user: User, category_id: int, month_start: datetime
) -> bool:
    return (
        db.scalar(
            select(func.count())
            .select_from(Notification)
            .where(
                Notification.user_id == user.id,
                Notification.type == NotificationType.ahead_of_pace,
                Notification.dedupe_key.like(_key(category_id) + ":%"),
                Notification.feedback == Feedback.planned,
                Notification.scheduled_for >= month_start,
            )
        )
        > 0
    )


def template(name: str, budget: int, projection: int, harshness: MoneyHarshness) -> str:
    b, p, what = format_shekels(budget), format_shekels(projection), name.lower()
    if harshness == MoneyHarshness.soft:
        return (
            f"Your {what} budget is {b} this month, and you're heading for about {p}. "
            "A slower week would help."
        )
    if harshness == MoneyHarshness.direct:
        return f"Your budget is {b} for the month. At this pace you'll reach {p}. Ease off {what}."
    return (
        f"Your budget was {b} for the whole month. At this pace you hit {p}. "
        f"Nothing more on {what} this week."
    )


def check_user(db: DbSession, user: User, settings: UserSettings, now: datetime) -> int:
    current = pace.compute(db, user, money.local_today(user, now), skip_planned=True)
    tz = ZoneInfo(user.timezone)
    month_start = datetime.combine(current.today.replace(day=1), time.min, tz)
    sent = 0
    for c in current.ahead():
        if _recently_alerted(db, user, c.id, now) or _marked_planned_this_month(
            db, user, c.id, month_start
        ):
            continue
        facts = (
            f"Category: {c.name}\n"
            f"Spent on it this month: {format_shekels(c.spent)} in {current.today.day} days\n"
            f"Monthly budget for it: {format_shekels(c.budget)}\n"
            f"At this pace the month ends at: {format_shekels(c.projection)}"
        )
        body = agent.ask(
            db,
            user,
            "reaction",
            system=prompts.AHEAD.format(
                harshness=prompts.HARSHNESS[settings.money_harshness.value]
            ),
            content=facts,
            max_tokens=1500,
        ) or template(c.name, c.budget, c.projection, settings.money_harshness)
        created = notifications.create(
            db,
            user,
            NotificationType.ahead_of_pace,
            title=f"{format_shekels(c.spent)} on {c.name.lower()}. In {current.today.day} days.",
            body=body,
            dedupe_key=f"{_key(c.id)}:{current.today.isoformat()}",
            deep_link="/money",
            scheduled_for=now,
        )
        if created:
            notifications.deliver(db, user, created, now)
            sent += 1
    return sent


def run(db: DbSession, now: datetime | None = None) -> int:
    """Called hourly. Checks each user whose local time is in the 8 PM hour."""
    now = now or datetime.now(UTC)
    rows = db.execute(
        select(User, UserSettings)
        .join(UserSettings, UserSettings.user_id == User.id)
        .where(User.is_active.is_(True), UserSettings.smart_ahead_of_pace.is_(True))
    ).all()
    sent = 0
    for user, settings in rows:
        if now.astimezone(ZoneInfo(user.timezone)).hour == CHECK_AT.hour:
            try:
                sent += check_user(db, user, settings, now)
            except Exception:
                logger.exception("Ahead-of-pace check failed for user %s", user.id)
                db.rollback()
    if sent:
        logger.info("Sent %s ahead-of-pace alerts", sent)
    return sent
