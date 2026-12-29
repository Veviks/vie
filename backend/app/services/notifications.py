"""Creating, delivering and listing notifications. Every query is scoped to the user."""

import logging
from datetime import UTC, datetime, time
from zoneinfo import ZoneInfo

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session as DbSession

from app.config import get_settings
from app.models import Feedback, Notification, NotificationType, User, UserSettings
from app.services import push

logger = logging.getLogger(__name__)

T = NotificationType
FILTERS: dict[str, set[NotificationType]] = {
    "money": {T.after_purchase, T.ahead_of_pace, T.late_night},
    "reminders": {T.scheduled_reminder, T.before_workout, T.task_due, T.sit_on_it, T.test},
    "insights": {T.weekly_insight, T.month_review, T.mail_summary, T.day_recap},
    "food": {T.food_gap, T.food_summary, T.food_over},
}
MONEY = FILTERS["money"]


class NotFound(Exception):
    pass


class NotAllowed(Exception):
    pass


def exists(db: DbSession, user: User, dedupe_key: str) -> bool:
    """Already stored? Jobs check this before asking Claude for text they'd throw away."""
    return (
        db.scalar(
            select(Notification.id).where(
                Notification.user_id == user.id, Notification.dedupe_key == dedupe_key
            )
        )
        is not None
    )


def create(
    db: DbSession,
    user: User,
    type: NotificationType,
    *,
    title: str,
    body: str,
    dedupe_key: str,
    deep_link: str | None = None,
    scheduled_for: datetime | None = None,
    expense_id: int | None = None,
    topic: str | None = None,
    read: bool = False,
) -> Notification | None:
    """Store a notification once. Returns None if one with this dedupe key already exists."""
    now = datetime.now(UTC)
    new_id = db.scalar(
        insert(Notification)
        .values(
            user_id=user.id,
            type=type,
            title=title,
            body=body,
            dedupe_key=dedupe_key,
            deep_link=deep_link,
            scheduled_for=scheduled_for or now,
            expense_id=expense_id,
            topic=topic,
            read_at=now if read else None,
        )
        .on_conflict_do_nothing(index_elements=["user_id", "dedupe_key"])
        .returning(Notification.id)
    )
    db.commit()
    return db.get(Notification, new_id) if new_id else None


def in_quiet_hours(settings: UserSettings | None, local: time) -> bool:
    if settings is None or settings.quiet_hours_start is None or settings.quiet_hours_end is None:
        return False
    start, end = settings.quiet_hours_start, settings.quiet_hours_end
    if start <= end:
        return start <= local < end
    return local >= start or local < end  # wraps past midnight, e.g. 22:30-07:00


def pushed_today(db: DbSession, user: User, now: datetime) -> int:
    tz = ZoneInfo(user.timezone)
    start = datetime.combine(now.astimezone(tz).date(), time.min, tz)
    return db.scalar(
        select(func.count())
        .select_from(Notification)
        .where(
            Notification.user_id == user.id,
            Notification.sent_at >= start,
            Notification.type != T.problem,
        )
    )


def deliver(
    db: DbSession, user: User, notification: Notification, now: datetime | None = None
) -> int:
    """Push it now unless it's quiet hours or the daily cap is reached. It stays in the inbox.
    Reminders the user timed themselves always go: they chose that minute. So do problem alerts,
    which wait out quiet hours on their own (services/problems.py)."""
    now = now or datetime.now(UTC)
    settings = db.scalar(select(UserSettings).where(UserSettings.user_id == user.id))
    local = now.astimezone(ZoneInfo(user.timezone)).time()
    if notification.type not in (T.test, T.task_due, T.problem):
        if in_quiet_hours(settings, local):
            logger.info("Held notification %s for quiet hours", notification.id)
            return 0
        if pushed_today(db, user, now) >= get_settings().daily_push_cap:
            logger.info("Daily push cap reached for user %s", user.id)
            return 0
    notification.sent_at = now
    db.commit()
    return push.send(db, notification)


def get(db: DbSession, user: User, notification_id: int) -> Notification:
    n = db.scalar(
        select(Notification).where(
            Notification.id == notification_id, Notification.user_id == user.id
        )
    )
    if n is None:
        raise NotFound("That alert doesn't exist.")
    return n


def inbox(db: DbSession, user: User, kind: str = "all", limit: int = 100) -> list[Notification]:
    query = select(Notification).where(
        Notification.user_id == user.id, Notification.scheduled_for <= datetime.now(UTC)
    )
    if kind in FILTERS:
        query = query.where(Notification.type.in_(FILTERS[kind]))
    return list(
        db.scalars(
            query.order_by(Notification.scheduled_for.desc(), Notification.id.desc()).limit(limit)
        )
    )


def unread_count(db: DbSession, user: User) -> int:
    return db.scalar(
        select(func.count())
        .select_from(Notification)
        .where(
            Notification.user_id == user.id,
            Notification.read_at.is_(None),
            Notification.scheduled_for <= datetime.now(UTC),
        )
    )


def mark_read(db: DbSession, user: User, notification_id: int) -> Notification:
    n = get(db, user, notification_id)
    if n.read_at is None:
        n.read_at = datetime.now(UTC)
        db.commit()
    return n


def mark_all_read(db: DbSession, user: User) -> None:
    db.execute(
        update(Notification)
        .where(Notification.user_id == user.id, Notification.read_at.is_(None))
        .values(read_at=datetime.now(UTC))
    )
    db.commit()


def give_feedback(
    db: DbSession, user: User, notification_id: int, feedback: Feedback
) -> Notification:
    """'OK, closing it' or 'It was planned'. Stored to tune later money alerts."""
    n = get(db, user, notification_id)
    if n.type not in MONEY:
        raise NotAllowed("Feedback is only for money alerts.")
    n.feedback = feedback
    n.read_at = n.read_at or datetime.now(UTC)
    db.commit()
    return n
