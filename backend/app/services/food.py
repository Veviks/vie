"""Calories and food alerts. Opt-in: nothing here runs unless the user turned on tracking.

Claude estimates calories (from the meal's text or a photo) and phrases the alerts; code adds
up the day, compares it with the user's own target and decides when an alert is due.
"""

import base64
import binascii
import logging
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app.models import Meal, NotificationType, User, UserSettings
from app.services import agent, body, calorie_plan, money, notifications, prompts, user_settings

logger = logging.getLogger(__name__)

MAX_MEAL_KCAL = 5000
MAX_PHOTO_BYTES = 5 * 1024 * 1024
PHOTO_TYPES = {"image/jpeg", "image/png", "image/webp", "image/heic"}
GAP = timedelta(hours=5)  # no food for this long during the day gets a nudge
OVER = 1.10  # 10% over the target
SUMMARY_AT = time(20, 30)
TONES = prompts.REMINDER_TONES


class Invalid(ValueError):
    pass


def tracking(settings: UserSettings) -> bool:
    return bool(settings.track_calories)


# Estimates

ESTIMATE_SCHEMA = {
    "type": "object",
    "properties": {
        "items": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"name": {"type": "string"}, "calories": {"type": "integer"}},
                "required": ["name", "calories"],
                "additionalProperties": False,
            },
        },
        "total": {"type": "integer"},
        "confidence": {"type": "number"},
    },
    "required": ["items", "total", "confidence"],
    "additionalProperties": False,
}

PHOTO_SCHEMA = {
    "type": "object",
    "properties": {
        "is_food": {"type": "boolean"},
        "description": {"type": "string"},
        **ESTIMATE_SCHEMA["properties"],
    },
    "required": ["is_food", "description", "items", "total", "confidence"],
    "additionalProperties": False,
}


def _total(data: dict[str, Any] | None) -> int | None:
    """The estimate, checked: the items must roughly add up, and nothing absurd."""
    if not data:
        return None
    try:
        total = int(data.get("total", 0))
        items = sum(int(i.get("calories", 0)) for i in data.get("items", []))
    except (TypeError, ValueError):
        return None
    if items and abs(items - total) > max(50, total * 0.15):
        total = items  # trust the itemised sum over a mis-added total
    return total if 0 < total <= MAX_MEAL_KCAL else None


def estimate(db: DbSession, user: User, description: str) -> int | None:
    data = agent.ask_json(
        db,
        user,
        "food",
        system=prompts.FOOD_ESTIMATE,
        content=f"Meal: {description}",
        max_tokens=1500,
        schema=ESTIMATE_SCHEMA,
    )
    return _total(data)


@dataclass(frozen=True)
class PhotoGuess:
    description: str
    calories: int | None


def read_photo(
    db: DbSession, user: User, image_b64: str, media_type: str, note: str | None
) -> PhotoGuess:
    """What's on the plate and about how many calories. The photo is never stored."""
    if media_type not in PHOTO_TYPES:
        raise Invalid("Send a photo (JPEG, PNG, WebP or HEIC).")
    try:
        size = len(base64.b64decode(image_b64, validate=True))
    except (binascii.Error, ValueError) as exc:
        raise Invalid("That photo didn't come through. Try again.") from exc
    if size > MAX_PHOTO_BYTES:
        raise Invalid("That photo is too big. Try again; Vie shrinks it first.")
    content: list[dict[str, Any]] = [
        {
            "type": "image",
            "source": {"type": "base64", "media_type": media_type, "data": image_b64},
        },
        {"type": "text", "text": f"Their note: {note}" if note else "No note."},
    ]
    data = agent.ask_json(
        db,
        user,
        "food_photo",
        system=prompts.FOOD_PHOTO,
        content=content,
        max_tokens=2000,
        schema=PHOTO_SCHEMA,
    )
    if data is None:
        raise Invalid("Couldn't read the photo right now. Type what you ate instead.")
    if not data.get("is_food"):
        raise Invalid("That doesn't look like food. Try another photo, or type what you ate.")
    description = " ".join(str(data.get("description", "")).split())[:300] or (note or "Meal")
    return PhotoGuess(description, _total(data))


# The day


@dataclass(frozen=True)
class Day:
    tracking: bool
    target: int | None
    eaten: int  # kcal with an estimate
    unknown: int  # meals without one
    last_meal_at: datetime | None


def day(db: DbSession, user: User, on: date | None = None) -> Day:
    settings = user_settings.get_for_user(db, user)
    meals = body.meals_on(db, user, on or money.local_today(user))
    return Day(
        tracking=tracking(settings),
        target=calorie_plan.target(db, user, settings),
        eaten=sum(m.calories or 0 for m in meals),
        unknown=sum(1 for m in meals if m.calories is None),
        last_meal_at=max((m.eaten_at for m in meals), default=None),
    )


def _fmt(n: int) -> str:
    return f"{n:,} kcal"


def _alert(
    db: DbSession,
    user: User,
    type_: NotificationType,
    *,
    title: str,
    facts: str,
    fallback: str,
    dedupe_key: str,
    now: datetime,
) -> bool:
    settings = user_settings.get_for_user(db, user)
    tone = TONES[settings.reminder_tone.value]
    text = agent.ask(
        db,
        user,
        "food_alert",
        system=prompts.FOOD_ALERT.format(tone=tone),
        content=f"Title: {title}\n{facts}",
        max_tokens=800,
    )
    created = notifications.create(
        db,
        user,
        type_,
        title=title,
        body=" ".join((text or fallback).split()),
        dedupe_key=dedupe_key,
        deep_link="/body",
        scheduled_for=now,
    )
    if created is None:
        return False
    notifications.deliver(db, user, created, now)
    return True


def after_meal(db: DbSession, user: User, meal: Meal, now: datetime | None = None) -> bool:
    """Right after a meal: a short note if it took the day well over the target. Once a day."""
    now = now or datetime.now(UTC)
    settings = user_settings.get_for_user(db, user)
    target = calorie_plan.target(db, user, settings)
    if not (tracking(settings) and settings.food_over_alerts and target):
        return False
    local_day = meal.eaten_at.astimezone(ZoneInfo(user.timezone)).date()
    today = day(db, user, local_day)
    before = today.eaten - (meal.calories or 0)
    if not (today.eaten > target * OVER and before <= target * OVER):
        return False
    over = today.eaten - target
    return _alert(
        db,
        user,
        NotificationType.food_over,
        title=f"{_fmt(today.eaten)} today",
        facts=(
            f"Eaten today: {_fmt(today.eaten)}. Their daily target: {_fmt(target)}. "
            f"Over by: {_fmt(over)}. Last meal: {meal.description}."
        ),
        fallback=f"That's {_fmt(over)} over your {_fmt(target)} target. Tomorrow starts fresh.",
        dedupe_key=f"food_over:{local_day.isoformat()}",
        now=now,
    )


def _awake(settings: UserSettings) -> tuple[time, time]:
    return settings.wake_time or time(7), settings.sleep_time or time(23)


def check_user(db: DbSession, user: User, now: datetime) -> int:
    settings = user_settings.get_for_user(db, user)
    if not tracking(settings):
        return 0
    tz = ZoneInfo(user.timezone)
    local = now.astimezone(tz)
    today = day(db, user, local.date())
    wake, sleep = _awake(settings)
    sent = 0

    # No food for a long stretch of the day
    if settings.food_gap_alerts:
        since = today.last_meal_at or datetime.combine(local.date(), wake, tz)
        earliest = max(time(11), (datetime.combine(local.date(), wake) + timedelta(hours=3)).time())
        latest = time(21) if sleep < time(4) else min(time(21), sleep)
        if earliest <= local.time() <= latest and now - since >= GAP:
            last = since.astimezone(tz).strftime("%-I:%M %p")
            ate = (
                "Your last meal was at"
                if today.last_meal_at
                else "Nothing logged since you woke at"
            )
            facts = f"{ate} {last}. Now: {local.strftime('%-I:%M %p')}."
            next_workout = body.plan_for(db, user, local.date())
            starts = body.starts_at(user, next_workout)
            if next_workout.status == "planned" and starts and starts > local:
                facts += f" Workout at {starts.strftime('%-I:%M %p')}."
            if _alert(
                db,
                user,
                NotificationType.food_gap,
                title="Time to eat something",
                facts=facts,
                fallback=f"{ate} {last}. Have a real meal or a snack soon.",
                dedupe_key=f"food_gap:{local.date().isoformat()}:{since.isoformat()}",
                now=now,
            ):
                sent += 1

    # Evening summary
    if settings.food_summary_alerts and local.time() >= SUMMARY_AT and local.time() < time(23, 30):
        if today.eaten or today.unknown:
            target = today.target
            facts = f"Eaten today: {_fmt(today.eaten)}."
            if today.unknown:
                facts += f" Meals without an estimate: {today.unknown}."
            if target:
                facts += f" Their daily target: {_fmt(target)}."
                if today.eaten < target * 0.6:
                    facts += " They're well under target."
                elif today.eaten > target * OVER:
                    facts += f" Over by {_fmt(today.eaten - target)}."
            fallback = (
                f"{_fmt(today.eaten)} of your {_fmt(target)} today."
                if target
                else f"{_fmt(today.eaten)} today."
            )
            if _alert(
                db,
                user,
                NotificationType.food_summary,
                title="Your food today",
                facts=facts,
                fallback=fallback,
                dedupe_key=f"food_summary:{local.date().isoformat()}",
                now=now,
            ):
                sent += 1
    return sent


def run(db: DbSession, now: datetime | None = None) -> int:
    now = now or datetime.now(UTC)
    users = db.scalars(
        select(User)
        .join(UserSettings, UserSettings.user_id == User.id)
        .where(User.is_active.is_(True), UserSettings.track_calories.is_(True))
    ).all()
    sent = 0
    for user in users:
        try:
            sent += check_user(db, user, now)
        except Exception:
            logger.exception("Food check failed for user %s", user.id)
            db.rollback()
    if sent:
        logger.info("Sent %s food alerts", sent)
    return sent


# Logging meals with calories


def log_meal(
    db: DbSession,
    user: User,
    description: str,
    *,
    eaten_at: datetime | None = None,
    feeling: str | None = None,
) -> Meal:
    """Log a meal; with tracking on, estimate its calories and maybe send the over-target note."""
    meal = body.add_meal(db, user, description, eaten_at=eaten_at, feeling=feeling)
    if tracking(user_settings.get_for_user(db, user)):
        kcal = estimate(db, user, meal.description)
        if kcal is not None:
            meal.calories, meal.calories_source = kcal, "estimate"
            db.commit()
            db.refresh(meal)
        after_meal(db, user, meal)
    return meal


def log_photo(
    db: DbSession,
    user: User,
    image_b64: str,
    media_type: str,
    *,
    note: str | None = None,
    eaten_at: datetime | None = None,
) -> Meal:
    guess = read_photo(db, user, image_b64, media_type, note)
    meal = body.add_meal(db, user, guess.description, eaten_at=eaten_at)
    if guess.calories is not None:
        meal.calories, meal.calories_source = guess.calories, "photo"
        db.commit()
        db.refresh(meal)
    after_meal(db, user, meal)
    logger.info("User %s logged a meal from a photo", user.id)  # the photo is never stored
    return meal


def set_calories(db: DbSession, user: User, meal_id: int, calories: int | None) -> Meal:
    """The user's own number wins over any estimate. None clears it."""
    meal = body.get_meal(db, user, meal_id)
    if calories is not None and not 0 <= calories <= MAX_MEAL_KCAL:
        raise Invalid(f"Enter calories between 0 and {MAX_MEAL_KCAL:,}.")
    meal.calories = calories
    meal.calories_source = "manual" if calories is not None else None
    db.commit()
    db.refresh(meal)
    after_meal(db, user, meal)
    return meal


def reestimate(db: DbSession, user: User, meal: Meal) -> Meal:
    """After the text changes, update an estimate (never the user's own number)."""
    if meal.calories_source == "manual" or not tracking(user_settings.get_for_user(db, user)):
        return meal
    kcal = estimate(db, user, meal.description)
    meal.calories = kcal
    meal.calories_source = "estimate" if kcal is not None else None
    db.commit()
    db.refresh(meal)
    return meal
