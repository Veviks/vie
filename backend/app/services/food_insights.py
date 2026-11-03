"""Food insights: today's read and the weekly summary.

Code computes everything (plate balance, timing, gaps, feelings); Claude only phrases it, and
its text is kept until the facts change. Plate numbers appear only for users who track calories.
"""

import hashlib
import logging
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime, time, timedelta
from statistics import mean
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app.models import Insight, Meal, NotificationType, User, UserSettings
from app.services import agent, body, calorie_plan, money, notifications, prompts, user_settings

logger = logging.getLogger(__name__)

PROTEIN_PER_KG = 1.2  # a common everyday reference, not a prescription
LATE = time(21)  # a last meal after this counts as late
LATE_START = time(11, 30)  # a first meal after this counts as a late start
LONG_GAP_H = 5
WEEK_DAYS = 7
WEEK_SEND_FROM, WEEK_SEND_UNTIL = time(8), time(12)
MIN_WEEK_DAYS = 3  # days with meals before a weekly summary says anything


@dataclass(frozen=True)
class Plate:
    calories: int
    target: int | None
    protein_g: int
    carbs_g: int
    fat_g: int
    veg_servings: float
    protein_ref: int | None  # PROTEIN_PER_KG x their weight, when known
    estimated: int  # meals with an estimate
    unestimated: int


@dataclass(frozen=True)
class DayStats:
    day: date
    meals: int
    first_at: time | None
    last_at: time | None
    longest_gap_h: float | None  # between meals that day
    snacks: int
    feelings: dict[str, int]
    workouts: list[str]
    plate: Plate | None  # only when they track calories


def _local(meal: Meal, tz: ZoneInfo) -> datetime:
    return meal.eaten_at.astimezone(tz)


def _protein_ref(settings: UserSettings) -> int | None:
    return round(float(settings.weight_kg) * PROTEIN_PER_KG) if settings.weight_kg else None


def day_stats(
    db: DbSession, user: User, day: date, settings: UserSettings | None = None
) -> DayStats:
    settings = settings or user_settings.get_for_user(db, user)
    tz = ZoneInfo(user.timezone)
    meals = body.meals_on(db, user, day)
    times = [_local(m, tz) for m in meals]
    gaps = [(b - a).total_seconds() / 3600 for a, b in zip(times, times[1:], strict=False)]
    feelings: dict[str, int] = {}
    for m in meals:
        if m.feeling:
            feelings[m.feeling] = feelings.get(m.feeling, 0) + 1
    plate = None
    if settings.track_calories:
        estimated = [m for m in meals if m.calories is not None]
        plate = Plate(
            calories=sum(m.calories or 0 for m in estimated),
            target=calorie_plan.target(db, user, settings),
            protein_g=sum(m.protein_g or 0 for m in meals),
            carbs_g=sum(m.carbs_g or 0 for m in meals),
            fat_g=sum(m.fat_g or 0 for m in meals),
            veg_servings=float(sum(m.veg_servings or 0 for m in meals)),
            protein_ref=_protein_ref(settings),
            estimated=len(estimated),
            unestimated=len(meals) - len(estimated),
        )
    return DayStats(
        day=day,
        meals=len(meals),
        first_at=times[0].time() if times else None,
        last_at=times[-1].time() if times else None,
        longest_gap_h=round(max(gaps), 1) if gaps else None,
        snacks=sum(1 for m in meals if m.meal_type.value == "snack"),
        feelings=feelings,
        workouts=[w.workout_type for w in body.logs_between(db, user, day, day)],
        plate=plate,
    )


def _clock(t: time) -> str:
    return datetime.combine(date.min, t).strftime("%-I:%M %p")


def _split(p: Plate) -> str | None:
    """Share of the day's calories from protein, carbs and fat, as whole percents."""
    kcal = p.protein_g * 4 + p.carbs_g * 4 + p.fat_g * 9
    if not kcal:
        return None
    pct = [round(g * f * 100 / kcal) for g, f in ((p.protein_g, 4), (p.carbs_g, 4), (p.fat_g, 9))]
    return f"{pct[0]}% of calories from protein, {pct[1]}% from carbs, {pct[2]}% from fat"


def day_facts(s: DayStats, now_local: datetime | None = None) -> str:
    lines = [f"Meals logged today: {s.meals} ({s.snacks} of them snacks)."]
    if s.first_at and s.last_at:
        lines.append(f"First meal at {_clock(s.first_at)}, latest at {_clock(s.last_at)}.")
    if s.longest_gap_h:
        lines.append(f"Longest gap between meals: {s.longest_gap_h:g} hours.")
    if now_local and s.last_at:
        since = now_local - datetime.combine(now_local.date(), s.last_at, now_local.tzinfo)
        hours = since.total_seconds() / 3600
        if hours >= 1:
            lines.append(f"It's {_clock(now_local.time())}, {hours:.1f} hours since they last ate.")
    if s.feelings:
        listed = ", ".join(f"{k} {v}" for k, v in s.feelings.items())
        lines.append(f"How meals felt: {listed}.")
    if s.workouts:
        lines.append("Workouts today: " + ", ".join(s.workouts) + ".")
    p = s.plate
    if p is None:
        lines.append("They don't track calories.")
        return "\n".join(lines)
    target = f" of their {p.target:,} kcal target" if p.target else ""
    lines.append(f"Estimated so far: about {p.calories:,} kcal{target}.")
    if p.unestimated:
        lines.append(f"Meals without an estimate: {p.unestimated}.")
    protein = f"Protein: about {p.protein_g} g"
    if p.protein_ref:
        protein += f" (their everyday reference is about {p.protein_ref} g)"
    lines.append(protein + ".")
    lines.append(f"Vegetable servings: {p.veg_servings:g} (5 a day is a common guide).")
    split = _split(p)
    if split:
        lines.append(f"Balance: {split}.")
    return "\n".join(lines)


# The week


@dataclass(frozen=True)
class WeekStats:
    start: date
    end: date
    days_logged: int
    meals: int
    late_start_days: int  # first meal after LATE_START
    late_days: int  # last meal after LATE
    long_gap_days: int
    avg_first: time | None
    avg_last: time | None
    feelings: dict[str, int]
    heavy_late: int  # meals after 8:30 PM that felt heavy or tired
    late_meals_with_feeling: int
    workout_days: int
    tracking: bool
    avg_calories: int | None = None  # over fully estimated days
    target: int | None = None
    near_target_days: int | None = None  # within 10% of target
    avg_protein: int | None = None
    protein_ref: int | None = None
    protein_days: int | None = None  # days reaching about the reference
    avg_veg: float | None = None
    veg_days: int | None = None  # days with 3+ servings
    days: list[DayStats] = field(default_factory=list)


def _avg_time(times: list[time]) -> time | None:
    if not times:
        return None
    minutes = round(mean(t.hour * 60 + t.minute for t in times))
    return time(minutes // 60, minutes % 60)


def week_stats(db: DbSession, user: User, end: date) -> WeekStats:
    """The 7 days ending on `end`."""
    settings = user_settings.get_for_user(db, user)
    tz = ZoneInfo(user.timezone)
    start = end - timedelta(days=WEEK_DAYS - 1)
    days = [day_stats(db, user, start + timedelta(days=i), settings) for i in range(WEEK_DAYS)]
    logged = [d for d in days if d.meals]
    feelings: dict[str, int] = {}
    for d in logged:
        for k, v in d.feelings.items():
            feelings[k] = feelings.get(k, 0) + v
    late_meals = [
        m
        for d in logged
        for m in body.meals_on(db, user, d.day)
        if m.feeling and _local(m, tz).time() >= time(20, 30)
    ]
    stats = WeekStats(
        start=start,
        end=end,
        days_logged=len(logged),
        meals=sum(d.meals for d in logged),
        late_start_days=sum(1 for d in logged if d.first_at and d.first_at > LATE_START),
        late_days=sum(1 for d in logged if d.last_at and d.last_at > LATE),
        long_gap_days=sum(1 for d in logged if (d.longest_gap_h or 0) >= LONG_GAP_H),
        avg_first=_avg_time([d.first_at for d in logged if d.first_at]),
        avg_last=_avg_time([d.last_at for d in logged if d.last_at]),
        feelings=feelings,
        heavy_late=sum(1 for m in late_meals if m.feeling in ("heavy", "tired")),
        late_meals_with_feeling=len(late_meals),
        workout_days=sum(1 for d in days if d.workouts),
        tracking=bool(settings.track_calories),
        days=days,
    )
    if not settings.track_calories:
        return stats
    full = [d for d in logged if d.plate and d.plate.estimated and not d.plate.unestimated]
    target = calorie_plan.target(db, user, settings)
    ref = _protein_ref(settings)
    plates = [d.plate for d in full if d.plate]
    return replace(
        stats,
        avg_calories=round(mean(p.calories for p in plates)) if plates else None,
        target=target,
        near_target_days=(
            sum(1 for p in plates if abs(p.calories - target) <= target * 0.1) if target else None
        ),
        avg_protein=round(mean(p.protein_g for p in plates)) if plates else None,
        protein_ref=ref,
        protein_days=sum(1 for p in plates if p.protein_g >= ref * 0.9) if ref else None,
        avg_veg=round(mean(p.veg_servings for p in plates), 1) if plates else None,
        veg_days=sum(1 for p in plates if p.veg_servings >= 3) if plates else None,
    )


def week_facts(w: WeekStats) -> str:
    n = w.days_logged
    lines = [
        f"Days with meals logged: {n} of 7 ({w.meals} meals).",
        f"Days the first meal came after {_clock(LATE_START)}: {w.late_start_days} of {n}.",
        f"Days the last meal came after {_clock(LATE)}: {w.late_days} of {n}.",
        f"Days with a gap of {LONG_GAP_H}+ hours between meals: {w.long_gap_days} of {n}.",
    ]
    if w.avg_first and w.avg_last:
        lines.append(f"Usual first meal {_clock(w.avg_first)}, usual last {_clock(w.avg_last)}.")
    if w.feelings:
        lines.append(
            "How meals felt: " + ", ".join(f"{k} {v}" for k, v in w.feelings.items()) + "."
        )
    if w.late_meals_with_feeling:
        lines.append(
            f"Meals after 8:30 PM that felt heavy or tired: {w.heavy_late} of "
            f"{w.late_meals_with_feeling}."
        )
    lines.append(f"Days with a workout: {w.workout_days}.")
    if not w.tracking:
        lines.append("They don't track calories.")
        return "\n".join(lines)
    if w.avg_calories is not None:
        line = f"Average on fully logged days: about {w.avg_calories:,} kcal"
        if w.target:
            line += f" (target {w.target:,}; within 10% on {w.near_target_days} days)"
        lines.append(line + ".")
    if w.avg_protein is not None:
        line = f"Average protein: about {w.avg_protein} g"
        if w.protein_ref:
            line += f"; reached about their {w.protein_ref} g reference on {w.protein_days} days"
        lines.append(line + ".")
    if w.avg_veg is not None:
        lines.append(f"Average vegetable servings: {w.avg_veg:g}; 3 or more on {w.veg_days} days.")
    return "\n".join(lines)


# Phrasing, cached until the facts change


def _phrase(
    db: DbSession, user: User, kind: str, period: str, facts: str, system: str, max_tokens: int
) -> str | None:
    key = hashlib.sha256(facts.encode()).hexdigest()
    row = db.scalar(
        select(Insight).where(
            Insight.user_id == user.id, Insight.kind == kind, Insight.period == period
        )
    )
    if row and row.key == key:
        return row.text
    settings = user_settings.get_for_user(db, user)
    text = agent.ask(
        db,
        user,
        "food_insight",
        system=system.format(tone=prompts.REMINDER_TONES[settings.reminder_tone.value]),
        content=facts,
        max_tokens=max_tokens,
    )
    if not text:
        return row.text if row else None  # an older read beats none
    text = " ".join(text.split())
    if row is None:
        row = Insight(user_id=user.id, kind=kind, period=period)
        db.add(row)
    row.text, row.key = text, key
    db.commit()
    return text


def today_read(
    db: DbSession, user: User, now: datetime | None = None
) -> tuple[DayStats, str | None]:
    now_local = (now or datetime.now(UTC)).astimezone(ZoneInfo(user.timezone))
    stats = day_stats(db, user, now_local.date())
    if not stats.meals:
        return stats, None
    # The hour is part of the facts only in steps of 3, so the read isn't rewritten every visit.
    rounded = now_local.replace(hour=now_local.hour - now_local.hour % 3, minute=0)
    facts = day_facts(stats, rounded)
    return stats, _phrase(
        db, user, "food_day", stats.day.isoformat(), facts, prompts.FOOD_DAY, 1000
    )


def last_sunday(day: date) -> date:
    """The week summary covers the 7 days before the most recent Sunday (or today, on Sunday)."""
    return day - timedelta(days=(day.weekday() + 1) % 7)


def week_read(
    db: DbSession, user: User, now: datetime | None = None
) -> tuple[WeekStats, str | None]:
    today = money.local_today(user, now)
    sunday = last_sunday(today)
    stats = week_stats(db, user, sunday - timedelta(days=1))
    if stats.days_logged < MIN_WEEK_DAYS:
        return stats, None
    return stats, _phrase(
        db, user, "food_week", sunday.isoformat(), week_facts(stats), prompts.FOOD_WEEK, 1500
    )


def send_weekly(db: DbSession, user: User, now: datetime) -> bool:
    """Sunday morning: the weekly food summary as a notification (if the weekly switch is on)."""
    settings = user_settings.get_for_user(db, user)
    local = now.astimezone(ZoneInfo(user.timezone))
    if not settings.smart_weekly_insight or local.weekday() != 6:
        return False
    if not WEEK_SEND_FROM <= local.time() < WEEK_SEND_UNTIL:
        return False
    key = f"food_week:{local.date().isoformat()}"
    if notifications.exists(db, user, key):
        return False
    _, text = week_read(db, user, now)
    if not text:
        return False
    created = notifications.create(
        db,
        user,
        NotificationType.weekly_insight,
        title="Your food this week",
        body=text,
        dedupe_key=key,
        deep_link="/body",
        scheduled_for=now,
    )
    if created is None:
        return False
    notifications.deliver(db, user, created, now)
    logger.info("Sent the weekly food summary to user %s", user.id)
    return True
