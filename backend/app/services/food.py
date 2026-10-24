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
    tz = ZoneInfo(user.timezone)
    local = now.astimezone(tz)
    today = day(db, user, local.date())
    wake, sleep = _awake(settings)
    sent = 0

    if settings.food_gap_alerts:
        sent += meal_reminders(db, user, now)

    # Evening summary (calorie tracking only)
    if (
        tracking(settings)
        and settings.food_summary_alerts
        and local.time() >= SUMMARY_AT
        and local.time() < time(23, 30)
    ):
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


@dataclass(frozen=True)
class Slot:
    key: str
    title: str
    start: time  # remind from
    end: time  # until
    since: time  # a real meal after this counts


SLOTS = (
    Slot("breakfast", "Breakfast time", time(10, 30), time(11, 30), time(4)),
    Slot("lunch", "Lunch time", time(13, 15), time(15), time(11)),
    Slot("dinner", "Dinner time", time(19, 30), time(20, 30), time(16, 30)),  # then the summary
)
REAL_MEAL_KCAL = 250  # a coffee or a small snack isn't the meal


def _real_meal(meal: Meal) -> bool:
    if meal.calories is not None:
        return meal.calories >= REAL_MEAL_KCAL
    return meal.meal_type.value != "snack"


def meal_reminders(db: DbSession, user: User, now: datetime) -> int:
    """At breakfast, lunch and dinner time: a nudge to eat (or log it) if no real meal yet."""
    tz = ZoneInfo(user.timezone)
    local = now.astimezone(tz)
    settings = user_settings.get_for_user(db, user)
    wake = settings.wake_time
    meals = body.meals_on(db, user, local.date())
    for slot in SLOTS:
        start = slot.start
        if slot.key == "breakfast" and wake:  # about three hours after they wake
            start = max(
                time(9, 30), (datetime.combine(local.date(), wake) + timedelta(hours=3)).time()
            )
        if not (start <= local.time() < slot.end):
            continue
        since = datetime.combine(local.date(), slot.since, tz)
        if any(m.eaten_at >= since and _real_meal(m) for m in meals):
            continue
        last = max((m.eaten_at for m in meals), default=None)
        last_text = (
            f"Last thing logged: {last.astimezone(tz).strftime('%-I:%M %p')}."
            if last
            else "Nothing logged yet today."
        )
        facts = f"It's {local.strftime('%-I:%M %p')}, {slot.key} time. {last_text}"
        plan = body.plan_for(db, user, local.date())
        starts = body.starts_at(user, plan)
        if plan.status == "planned" and starts and starts > local:
            facts += f" Workout at {starts.strftime('%-I:%M %p')}."
        sent = _alert(
            db,
            user,
            NotificationType.food_gap,
            title=slot.title,
            facts=facts + " Ask them to eat something, or to log it if they already ate.",
            fallback=f"{last_text} Eat something, or log it if you already did.",
            dedupe_key=f"food_meal:{local.date().isoformat()}:{slot.key}",
            now=now,
        )
        return 1 if sent else 0
    return 0


def run(db: DbSession, now: datetime | None = None) -> int:
    now = now or datetime.now(UTC)
    # Calorie trackers, and anyone who logged a meal in the last three days.
    recent = select(Meal.user_id).where(Meal.eaten_at >= now - timedelta(days=3))
    users = db.scalars(
        select(User)
        .join(UserSettings, UserSettings.user_id == User.id)
        .where(
            User.is_active.is_(True),
            (UserSettings.track_calories.is_(True))
            | (UserSettings.food_gap_alerts.is_(True) & User.id.in_(recent)),
        )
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


def estimate_missing(db: DbSession, user: User, on: date | None = None) -> int:
    """Estimate the day's meals that have no calories yet (say, logged before tracking was on)."""
    if not tracking(user_settings.get_for_user(db, user)):
        return 0
    done = 0
    for meal in body.meals_on(db, user, on or money.local_today(user)):
        if meal.calories is None and meal.calories_source is None:
            kcal = estimate(db, user, meal.description)
            if kcal is not None:
                meal.calories, meal.calories_source = kcal, "estimate"
                done += 1
    db.commit()
    return done


def estimate_one(db: DbSession, user: User, meal_id: int) -> Meal:
    meal = body.get_meal(db, user, meal_id)
    kcal = estimate(db, user, meal.description)
    if kcal is None:
        raise Invalid("Couldn't estimate that one right now. Enter the calories yourself.")
    meal.calories, meal.calories_source = kcal, "estimate"
    db.commit()
    db.refresh(meal)
    return meal
