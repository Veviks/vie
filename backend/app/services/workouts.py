"""The before-workout reminder, about 30 minutes before a workout.

Workouts come from the calendar (by name) and from the routine. When both describe the same
session (within 45 minutes of each other), only the calendar one sends.
"""

import logging
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app.models import NotificationType, Pillar, User, UserSettings
from app.services import body, calendar, notifications

logger = logging.getLogger(__name__)

# The job runs every 5 minutes, so a 10-minute window catches each workout once.
LEAD_FROM = timedelta(minutes=25)
LEAD_TO = timedelta(minutes=35)
SAME_SESSION = timedelta(minutes=45)


def _time(dt: datetime) -> str:
    return dt.strftime("%-I:%M %p").replace(":00 ", " ")


def _so_far(db: DbSession, user: User, starts: datetime) -> str:
    """Where their own week stands, when there's a goal to count toward."""
    goal = body.weekly_goal(db, user)
    if not goal:
        return "Half an hour to go. Water, shoes, go."
    day = starts.date()
    n = len(body.logs_between(db, user, body.monday_of(day), day)) + 1
    return f"Half an hour to go. This one makes it {n} of {goal} this week."


def body_for(db: DbSession, user: User, event: calendar.Event) -> str:
    """The Body pillar's line when there is one today; otherwise a short, practical nudge."""
    assert event.start is not None
    body_pillar = db.scalar(
        select(Pillar).where(
            Pillar.user_id == user.id,
            Pillar.date == event.start.date(),
            Pillar.name.ilike("body"),
        )
    )
    if body_pillar:
        return body_pillar.today_line
    return _so_far(db, user, event.start)


def check_user(db: DbSession, user: User, now: datetime) -> int:
    local_now = now.astimezone(ZoneInfo(user.timezone))
    events = calendar.safe_events_on(db, user, local_now.date()) or []
    sent = 0
    for event in events:
        if not event.is_workout or event.start is None:
            continue
        if not (LEAD_FROM <= event.start - local_now <= LEAD_TO):
            continue
        key = f"before_workout:{event.id}:{event.start.date().isoformat()}"
        if notifications.exists(db, user, key):
            continue
        created = notifications.create(
            db,
            user,
            NotificationType.before_workout,
            title=f"{event.title[:60]} at {_time(event.start)}",
            body=body_for(db, user, event),
            dedupe_key=key,
            deep_link="/body",
            scheduled_for=now,
        )
        if created:
            notifications.deliver(db, user, created, now)
            sent += 1

    plan = body.plan_for(db, user, local_now.date())
    starts = body.starts_at(user, plan)
    if (
        plan.status == "planned"
        and plan.item
        and starts
        and LEAD_FROM <= starts - local_now <= LEAD_TO
    ):
        covered = any(
            e.is_workout and e.start and abs(e.start - starts) <= SAME_SESSION for e in events
        )
        key = f"before_workout:routine:{plan.item.id}:{plan.day.isoformat()}"
        if not covered and not notifications.exists(db, user, key):
            created = notifications.create(
                db,
                user,
                NotificationType.before_workout,
                title=f"{plan.item.workout_type[:60]} at {_time(starts)}",
                body=body.tip(db, user, plan.day, now)
                or _pillar_or_default(db, user, plan, starts),
                dedupe_key=key,
                deep_link="/body",
                scheduled_for=now,
            )
            if created:
                notifications.deliver(db, user, created, now)
                sent += 1
    return sent


def _pillar_or_default(db: DbSession, user: User, plan: body.Plan, starts: datetime) -> str:
    line = db.scalar(
        select(Pillar.today_line).where(
            Pillar.user_id == user.id, Pillar.date == plan.day, Pillar.name.ilike("body")
        )
    )
    return line or _so_far(db, user, starts)


def run(db: DbSession, now: datetime | None = None) -> int:
    now = now or datetime.now(UTC)
    users = db.scalars(
        select(User)
        .join(UserSettings, UserSettings.user_id == User.id)
        .where(User.gets_jobs(), UserSettings.smart_before_workouts.is_(True))
    ).all()
    sent = 0
    for user in users:
        try:
            sent += check_user(db, user, now)
        except Exception:
            logger.exception("Before-workout check failed for user %s", user.id)
            db.rollback()
    if sent:
        logger.info("Sent %s before-workout reminders", sent)
    return sent
