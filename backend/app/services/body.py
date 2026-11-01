"""Saved workouts, logged workouts, meals and the pre-workout tip. Scoped to the user.

Workouts are flexible: the user logs whatever they did, whenever, toward a weekly goal. Saved
workouts are one-tap templates; a usual day on one only makes it that day's suggestion.

Weeks run Monday to Sunday here, as in the Body design. No calories or weight, ever.
"""

import hashlib
import logging
import re
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from typing import Any, Literal
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app.models import (
    Meal,
    MealType,
    RoutineItem,
    SessionStatus,
    User,
    UserSettings,
    WorkoutLog,
    WorkoutSession,
)
from app.services import agent, calendar, money, prompts
from app.services.questionnaire import parse_time

logger = logging.getLogger(__name__)

FEELINGS = ("energized", "steady", "heavy", "tired", "hungry")
WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")


class NotFound(Exception):
    pass


class Invalid(ValueError):
    pass


# Routine


def routine(db: DbSession, user: User) -> list[RoutineItem]:
    return list(
        db.scalars(
            select(RoutineItem)
            .where(RoutineItem.user_id == user.id)
            .order_by(
                RoutineItem.weekday.nulls_last(), RoutineItem.time.nulls_last(), RoutineItem.id
            )
        )
    )


def _clean_exercises(raw: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if len(raw) > 20:
        raise Invalid("Keep it to 20 exercises or fewer.")
    cleaned = []
    for ex in raw:
        name = " ".join(str(ex.get("name", "")).split())[:60]
        if not name:
            continue
        try:
            sets = int(ex.get("sets") or 1)
        except (TypeError, ValueError) as exc:
            raise Invalid(f"Sets for {name} should be a number.") from exc
        if not 1 <= sets <= 20:
            raise Invalid(f"Sets for {name} should be between 1 and 20.")
        reps = " ".join(str(ex.get("reps") or "").split())[:20]
        cleaned.append({"name": name, "sets": sets, "reps": reps})
    return cleaned


def _validate(weekday: int | None, workout_type: str, duration_min: int) -> str:
    name = " ".join(workout_type.split())[:80]
    if not name:
        raise Invalid("Give the workout a name, like Lower body or Pilates.")
    if weekday is not None and not 0 <= weekday <= 6:
        raise Invalid("Pick a day of the week.")
    if not 5 <= duration_min <= 300:
        raise Invalid("Length should be between 5 and 300 minutes.")
    return name


def get_item(db: DbSession, user: User, item_id: int) -> RoutineItem:
    item = db.scalar(
        select(RoutineItem).where(RoutineItem.id == item_id, RoutineItem.user_id == user.id)
    )
    if item is None:
        raise NotFound("That workout isn't in your saved workouts.")
    return item


def save_item(
    db: DbSession,
    user: User,
    *,
    weekday: int | None,
    workout_type: str,
    at: time | None,
    duration_min: int,
    exercises: list[dict[str, Any]],
    item_id: int | None = None,
) -> RoutineItem:
    name = _validate(weekday, workout_type, duration_min)
    item = get_item(db, user, item_id) if item_id else RoutineItem(user_id=user.id)
    item.weekday, item.workout_type = weekday, name
    item.time = at if weekday is not None else None  # a usual time only comes with a usual day
    item.duration_min, item.exercises = duration_min, _clean_exercises(exercises)
    db.add(item)
    db.commit()
    db.refresh(item)
    return item


def delete_item(db: DbSession, user: User, item_id: int) -> None:
    db.delete(get_item(db, user, item_id))
    db.commit()


# Logged workouts


def logs_between(db: DbSession, user: User, start: date, end: date) -> list[WorkoutLog]:
    """Workouts done from start to end, inclusive."""
    return list(
        db.scalars(
            select(WorkoutLog)
            .where(WorkoutLog.user_id == user.id, WorkoutLog.date >= start, WorkoutLog.date <= end)
            .order_by(WorkoutLog.date, WorkoutLog.at.nulls_last(), WorkoutLog.id)
        )
    )


def get_log(db: DbSession, user: User, log_id: int) -> WorkoutLog:
    log = db.scalar(
        select(WorkoutLog).where(WorkoutLog.id == log_id, WorkoutLog.user_id == user.id)
    )
    if log is None:
        raise NotFound("That workout isn't in your log.")
    return log


def _check_log(user: User, day: date, at: time | None, duration_min: int | None) -> None:
    now = datetime.now(UTC).astimezone(ZoneInfo(user.timezone))
    if day > now.date() or (day == now.date() and at is not None and at > now.time()):
        raise Invalid("That's still ahead. Log it once you've done it.")
    if day < now.date() - timedelta(days=60):
        raise Invalid("Pick a day in the last two months.")
    if duration_min is not None and not 5 <= duration_min <= 300:
        raise Invalid("Length should be between 5 and 300 minutes.")


def log_workout(
    db: DbSession,
    user: User,
    *,
    day: date,
    workout_type: str | None = None,
    routine_item_id: int | None = None,
    at: time | None = None,
    duration_min: int | None = None,
    notes: str | None = None,
) -> WorkoutLog:
    """Log any workout, from a saved one (its name and length by default) or typed freely."""
    item = get_item(db, user, routine_item_id) if routine_item_id else None
    name = " ".join((workout_type or (item.workout_type if item else "")).split())[:80]
    if not name:
        raise Invalid("What did you do? Pilates, a run, lower body...")
    if duration_min is None and item is not None:
        duration_min = item.duration_min
    _check_log(user, day, at, duration_min)
    log = WorkoutLog(
        user_id=user.id,
        date=day,
        at=at,
        workout_type=name,
        duration_min=duration_min,
        routine_item_id=item.id if item else None,
        notes=" ".join((notes or "").split())[:300] or None,
    )
    db.add(log)
    db.commit()
    db.refresh(log)
    logger.info("User %s logged a workout", user.id)
    return log


def update_log(
    db: DbSession,
    user: User,
    log_id: int,
    *,
    day: date,
    workout_type: str,
    at: time | None,
    duration_min: int | None,
    notes: str | None,
) -> WorkoutLog:
    log = get_log(db, user, log_id)
    name = " ".join(workout_type.split())[:80]
    if not name:
        raise Invalid("What did you do? Pilates, a run, lower body...")
    _check_log(user, day, at, duration_min)
    log.date, log.at, log.workout_type, log.duration_min = day, at, name, duration_min
    log.notes = " ".join((notes or "").split())[:300] or None
    db.commit()
    db.refresh(log)
    return log


def delete_log(db: DbSession, user: User, log_id: int) -> None:
    db.delete(get_log(db, user, log_id))
    db.commit()


def weekly_goal(db: DbSession, user: User) -> int | None:
    settings = db.scalar(select(UserSettings).where(UserSettings.user_id == user.id))
    return settings.weekly_workout_goal if settings else None


def monday_of(day: date) -> date:
    return day - timedelta(days=day.weekday())


# What's suggested for a day: a saved workout whose usual day it is, until something is logged.


@dataclass(frozen=True)
class Plan:
    day: date
    item: RoutineItem | None  # the saved workout usually done this weekday, if any
    status: Literal["planned", "done", "rest"]  # done = any workout logged that day


def _usual_for(items: list[RoutineItem], day: date) -> RoutineItem | None:
    return next((i for i in items if i.weekday == day.weekday()), None)


def plan_for(db: DbSession, user: User, day: date, items: list[RoutineItem] | None = None) -> Plan:
    items = routine(db, user) if items is None else items
    item = _usual_for(items, day)
    if logs_between(db, user, day, day):
        return Plan(day, item, "done")
    return Plan(day, item, "planned" if item else "rest")


def _ensure_session(db: DbSession, user: User, day: date) -> WorkoutSession:
    """The day's row that caches the before-workout tip."""
    session = db.scalar(
        select(WorkoutSession).where(WorkoutSession.user_id == user.id, WorkoutSession.date == day)
    )
    if session is None:
        session = WorkoutSession(user_id=user.id, date=day, status=SessionStatus.planned)
        db.add(session)
        db.flush()
    return session


def starts_at(user: User, plan: Plan) -> datetime | None:
    if plan.item is None or plan.item.time is None:
        return None
    return datetime.combine(plan.day, plan.item.time, ZoneInfo(user.timezone))


# Meals


def _infer_type(
    local: datetime, logged: set[MealType] | frozenset[MealType] = frozenset()
) -> MealType:
    """By the clock; a second meal in the same slot is a snack."""
    if local.hour < 11:
        guess = MealType.breakfast
    elif local.hour < 16:
        guess = MealType.lunch
    elif local.hour < 22:
        guess = MealType.dinner
    else:
        guess = MealType.snack
    return MealType.snack if guess in logged else guess


_TIME = r"(\d{1,2}(?:[:.]\d{2})?\s*(?:am|pm|a\.m\.|p\.m\.)?)"
_LEADING_AT = re.compile(rf"^\s*at\s+{_TIME}(?![\d])[\s,:-]*", re.I)
_LEADING_CLOCK = re.compile(r"^\s*(\d{1,2}[:.]\d{2}\s*(?:am|pm)?)(?![\d])[\s,:-]*", re.I)
_TRAILING_AT = re.compile(rf"[\s,]+at\s+{_TIME}\s*$", re.I)


def meal_time(text: str, user: User, now: datetime | None = None) -> tuple[str, datetime]:
    """'at 10 eggs', '10:30 yogurt', 'pasta at 21' -> the food, and when it was eaten.

    No time means now. A time later than now means last night ('at 22 pasta' typed at 1 AM).
    """
    now = now or datetime.now(UTC)
    for pattern in (_LEADING_AT, _LEADING_CLOCK, _TRAILING_AT):
        match = pattern.search(text)
        if not match:
            continue
        try:
            at = parse_time(match.group(1))
        except ValueError:
            continue
        tz = ZoneInfo(user.timezone)
        local_now = now.astimezone(tz)
        when = datetime.combine(local_now.date(), at, tz)
        if when > local_now + timedelta(minutes=5):
            when -= timedelta(days=1)
        rest = (text[: match.start()] + " " + text[match.end() :]).strip(" ,-")
        return " ".join(rest.split()), when.astimezone(UTC)
    return text, now


def _not_future(eaten_at: datetime) -> None:
    if eaten_at > datetime.now(UTC) + timedelta(minutes=5):
        raise Invalid("That time hasn't happened yet. Log meals after you eat them.")


def meals_on(db: DbSession, user: User, day: date) -> list[Meal]:
    window = money.day_window(user, day)
    return list(
        db.scalars(
            select(Meal)
            .where(
                Meal.user_id == user.id, Meal.eaten_at >= window.start, Meal.eaten_at < window.end
            )
            .order_by(Meal.eaten_at)
        )
    )


def _types_on(db: DbSession, user: User, day: date) -> set[MealType]:
    return {m.meal_type for m in meals_on(db, user, day)}


def get_meal(db: DbSession, user: User, meal_id: int) -> Meal:
    meal = db.scalar(select(Meal).where(Meal.id == meal_id, Meal.user_id == user.id))
    if meal is None:
        raise NotFound("That meal doesn't exist.")
    return meal


def _feeling(value: str | None) -> str | None:
    if value is None:
        return None
    value = value.strip().lower()
    if value not in FEELINGS:
        raise Invalid("Pick how it felt: energized, steady, heavy, tired or hungry.")
    return value


def add_meal(
    db: DbSession,
    user: User,
    description: str,
    *,
    meal_type: MealType | None = None,
    eaten_at: datetime | None = None,
    feeling: str | None = None,
) -> Meal:
    text = " ".join(description.split())[:300]
    if eaten_at is None:
        text, eaten_at = meal_time(text, user)
    if not text:
        raise Invalid("Write what you ate.")
    _not_future(eaten_at)
    local = eaten_at.astimezone(ZoneInfo(user.timezone))
    meal = Meal(
        user_id=user.id,
        description=text,
        meal_type=meal_type or _infer_type(local, _types_on(db, user, local.date())),
        eaten_at=eaten_at,
        feeling=_feeling(feeling),
    )
    db.add(meal)
    db.commit()
    db.refresh(meal)
    logger.info("User %s logged a meal", user.id)  # never the description
    return meal


def update_meal(
    db: DbSession,
    user: User,
    meal_id: int,
    *,
    eaten_at: datetime | None = None,
    description: str | None = None,
    meal_type: MealType | None = None,
    feeling: str | None = None,
    clear_feeling: bool = False,
) -> Meal:
    meal = get_meal(db, user, meal_id)
    if description is not None:
        text = " ".join(description.split())[:300]
        if not text:
            raise Invalid("Write what you ate.")
        meal.description = text
    if eaten_at is not None:
        _not_future(eaten_at)
        meal.eaten_at = eaten_at
    if meal_type is not None:
        meal.meal_type = meal_type
    if clear_feeling:
        meal.feeling = None
    elif feeling is not None:
        meal.feeling = _feeling(feeling)
    db.commit()
    db.refresh(meal)
    return meal


def delete_meal(db: DbSession, user: User, meal_id: int) -> None:
    db.delete(get_meal(db, user, meal_id))
    db.commit()


# The "Before your workout" tip


def _fmt(dt: datetime) -> str:
    return dt.strftime("%-I:%M %p")


def tip_facts(db: DbSession, user: User, plan: Plan, starts: datetime) -> str:
    tz = ZoneInfo(user.timezone)
    assert plan.item is not None
    lines = [
        f"Workout: {plan.item.workout_type} at {_fmt(starts)}, {plan.item.duration_min} minutes."
    ]
    meals = meals_on(db, user, plan.day)
    if meals:
        for m in meals:
            feel = f", felt {m.feeling}" if m.feeling else ""
            lines.append(f"{m.meal_type.value.title()} at {_fmt(m.eaten_at.astimezone(tz))}{feel}.")
    else:
        lines.append("No meals logged yet today.")
    events = calendar.safe_events_on(db, user, plan.day) or []
    before = [e for e in events if e.start and e.start < starts and not e.is_workout]
    if before:
        listed = "; ".join(f"{_fmt(e.start)} {e.title}" for e in before[-3:] if e.start)
        lines.append(f"Earlier on the calendar: {listed}.")
    return "\n".join(lines)


def _template(db: DbSession, user: User, plan: Plan, starts: datetime) -> str:
    meals = meals_on(db, user, plan.day)
    if not meals:
        return f"Eat something light a couple of hours before {_fmt(starts)}, and bring water."
    last = meals[-1].eaten_at.astimezone(ZoneInfo(user.timezone))
    gap = starts - last
    if gap > timedelta(hours=3):
        snack = starts - timedelta(minutes=90)
        return f"Your last meal was at {_fmt(last)}. A small snack around {_fmt(snack)} will help."
    return f"You ate at {_fmt(last)}, so you're fueled for {_fmt(starts)}. Bring water."


def tip(
    db: DbSession, user: User, day: date | None = None, now: datetime | None = None
) -> str | None:
    """Only before today's workout starts. Remade when meals or the calendar change."""
    now = now or datetime.now(UTC)
    day = day or money.local_today(user, now)
    plan = plan_for(db, user, day)
    starts = starts_at(user, plan)
    if plan.status != "planned" or starts is None or starts <= now:
        return None
    facts = tip_facts(db, user, plan, starts)
    key = hashlib.sha256(facts.encode()).hexdigest()
    session = _ensure_session(db, user, day)
    if session.tip and session.tip_key == key:
        db.commit()
        return session.tip
    text = agent.ask(db, user, "tip", system=prompts.TIP, content=facts, max_tokens=1500)
    session.tip = text or _template(db, user, plan, starts)
    session.tip_key = key
    db.commit()
    return session.tip
