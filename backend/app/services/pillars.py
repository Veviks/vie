"""Today's pillars, made by Claude from the manifesto plus facts code computes. Cached per day."""

import logging
import re
from dataclasses import dataclass
from datetime import UTC, date, datetime, time
from zoneinfo import ZoneInfo

from sqlalchemy import delete, select, text
from sqlalchemy.orm import Session as DbSession

from app.db import engine
from app.models import Manifesto, Pillar, User, UserSettings
from app.services import agent, body, calendar, manifesto, money, pace, prompts, tasks
from app.services.money_format import format_shekels

logger = logging.getLogger(__name__)

MAX_LINE_WORDS = 14
GENERATE_AT = time(6, 0)

SCHEMA = {
    "type": "object",
    "properties": {
        "pillars": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "name": {"type": "string"},
                    "today_line": {"type": "string"},
                    "source_quote": {"type": "string"},
                    "reason": {"type": "string"},
                },
                "required": ["name", "today_line", "source_quote", "reason"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["pillars"],
    "additionalProperties": False,
}


@dataclass(frozen=True)
class Draft:
    name: str
    today_line: str
    source_quote: str | None
    reason: str | None


def today_facts(db: DbSession, user: User, day: date) -> str:
    """Context for today, all computed in code."""
    lines = [f"Today is {day.strftime('%A, %B')} {day.day}."]
    current = pace.compute(db, user, day)
    if current.spent_today:
        lines.append(f"Spent so far today: {format_shekels(current.spent_today)}.")
    if current.has_budgets:
        lines.append(
            f"Daily line (what keeps this month on budget): {format_shekels(current.daily_line)}."
        )
        ahead = current.ahead()
        if ahead:
            names = ", ".join(c.name for c in ahead)
            lines.append(f"Ahead of pace this month: {names}.")
    events = calendar.safe_events_on(db, user, day)
    if events:
        listed = [
            f"{e.start.strftime('%-I:%M %p')} {e.title}" if e.start else f"all day: {e.title}"
            for e in events[:8]
        ]
        lines.append("On their calendar today: " + "; ".join(listed) + ".")
    plan = body.plan_for(db, user, day)
    done = body.logs_between(db, user, day, day)
    if done:
        lines.append("Workouts done today: " + ", ".join(w.workout_type for w in done) + ".")
    elif plan.item is not None:
        when = f" at {plan.item.time.strftime('%-I:%M %p')}" if plan.item.time else ""
        lines.append(
            f"Their usual workout today, if they feel like it: {plan.item.workout_type}{when}."
        )
    monday = body.monday_of(day)
    week_count = len(body.logs_between(db, user, monday, day))
    goal = body.weekly_goal(db, user)
    if goal:
        lines.append(f"Workouts this week so far: {week_count} of their goal of {goal}.")
    meals = body.meals_on(db, user, day)
    if meals:
        lines.append(f"Meals logged so far today: {len(meals)}.")
    open_tasks = [t for t in tasks.visible(db, user) if t.done_at is None]
    if open_tasks:
        lines.append(f"Things still on their to-do list: {len(open_tasks)}.")
    return "\n".join(lines)


def _squash(text: str) -> str:
    return " ".join(re.sub(r"[^\w\s']", " ", text.lower()).split())


def validate(raw: object, manifesto_text: str) -> list[Draft]:
    """Keep only pillars that follow the rules; quotes must really be in the manifesto."""
    if not isinstance(raw, dict) or not isinstance(raw.get("pillars"), list):
        return []
    whole = _squash(manifesto_text)
    drafts: list[Draft] = []
    seen: set[str] = set()
    for item in raw["pillars"][:5]:
        if not isinstance(item, dict):
            continue
        name = " ".join(str(item.get("name", "")).split())[:30]
        line = " ".join(str(item.get("today_line", "")).split()).strip("\"'“”")
        if not name or not line or len(line.split()) > MAX_LINE_WORDS or name.lower() in seen:
            continue
        quote = " ".join(str(item.get("source_quote", "")).split()).strip("\"'“”") or None
        if quote and _squash(quote) not in whole:
            quote = None  # Claude paraphrased; only show words they actually wrote
        reason = " ".join(str(item.get("reason", "")).split())[:120] or None
        seen.add(name.lower())
        drafts.append(
            Draft(name[:1].upper() + name[1:], line, quote, reason if not quote else None)
        )
    return drafts


def fallback(manifesto_text: str) -> list[Draft]:
    """Without Claude: today's line is their own first sentences, quoted as they wrote them."""
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", manifesto_text) if s.strip()]
    short = [s for s in sentences if len(s.split()) <= MAX_LINE_WORDS][:3]
    return [
        Draft("Today" if i == 0 else f"Today {i + 1}", s, None, None) for i, s in enumerate(short)
    ]


def for_day(db: DbSession, user: User, day: date) -> list[Pillar]:
    return list(
        db.scalars(
            select(Pillar)
            .where(Pillar.user_id == user.id, Pillar.date == day)
            .order_by(Pillar.sort_order, Pillar.id)
        )
    )


def generate(db: DbSession, user: User, day: date, current: Manifesto) -> list[Pillar]:
    """Replace the day's pillars with fresh ones from the current manifesto."""
    data = agent.ask_json(
        db,
        user,
        "pillars",
        system=prompts.PILLARS,
        content=f"Manifesto:\n{current.text}\n\nToday's facts:\n{today_facts(db, user, day)}",
        max_tokens=4000,
        schema=SCHEMA,
    )
    drafts = validate(data, current.text) if data else []
    if not drafts:
        drafts = fallback(current.text)
    db.execute(delete(Pillar).where(Pillar.user_id == user.id, Pillar.date == day))
    for i, d in enumerate(drafts):
        db.add(
            Pillar(
                user_id=user.id,
                date=day,
                name=d.name,
                today_line=d.today_line,
                source_quote=d.source_quote,
                reason=d.reason,
                sort_order=i,
                manifesto_version=current.version,
            )
        )
    db.commit()
    logger.info("Made %s pillars for user %s", len(drafts), user.id)
    return for_day(db, user, day)


def today(db: DbSession, user: User, day: date | None = None) -> list[Pillar]:
    """Today's pillars, made on first use if the morning job hasn't run.

    Empty without a manifesto.
    """
    day = day or money.local_today(user)
    current = manifesto.current(db, user)
    if current is None:
        return []
    existing = for_day(db, user, day)
    if existing and existing[0].manifesto_version == current.version:
        return existing
    # Two screens may ask at once on the first visit of the day: let one make them. The lock
    # lives on its own connection, because making pillars commits along the way.
    key = {"key": 7_000_000 + user.id}
    with engine.connect() as lock:
        lock.execute(text("SELECT pg_advisory_lock(:key)"), key)
        try:
            db.expire_all()
            existing = for_day(db, user, day)
            if existing and existing[0].manifesto_version == current.version:
                return existing
            return generate(db, user, day, current)
        finally:
            lock.execute(text("SELECT pg_advisory_unlock(:key)"), key)


def commit(db: DbSession, user: User, pillar_id: int) -> Pillar:
    pillar = db.scalar(select(Pillar).where(Pillar.id == pillar_id, Pillar.user_id == user.id))
    if pillar is None:
        raise LookupError("That pillar doesn't exist.")
    pillar.committed_at = pillar.committed_at or datetime.now(UTC)
    db.commit()
    return pillar


def run_morning(db: DbSession, now: datetime | None = None) -> int:
    """Hourly: make the day's pillars for users whose local time is in the 6 AM hour."""
    now = now or datetime.now(UTC)
    made = 0
    users = db.scalars(
        select(User)
        .join(UserSettings, UserSettings.user_id == User.id)
        .where(User.is_active.is_(True))
    ).all()
    for user in users:
        local = now.astimezone(ZoneInfo(user.timezone))
        if local.hour != GENERATE_AT.hour:
            continue
        try:
            if today(db, user, local.date()):
                made += 1
        except Exception:
            logger.exception("Morning pillars failed for user %s", user.id)
            db.rollback()
    return made
