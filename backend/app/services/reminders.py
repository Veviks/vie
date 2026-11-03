"""Scheduled reminders at the user's chosen times.

With a manifesto, each reminder is an inspiring line in the spirit of the whole manifesto,
themed by a pillar. Reminders take turns: an I-statement in the user's voice, a warm reminder of
why it matters, or a real quote (Claude picks it from `quotes.py`, never writes one). Without
Claude, one of the manifesto's own sentences, or a quote.
Without a manifesto it's a short template in the user's tone. Numbers come from code.
"""

import logging
import re
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.orm import Session as DbSession

from app.models import Notification, NotificationType, ReminderTone, User, UserSettings
from app.services import agent, manifesto, money, notifications, pillars, prompts, quotes
from app.services.money_format import format_shekels

logger = logging.getLogger(__name__)

# A reminder still goes out if the server was briefly down at its exact minute.
CATCH_UP = timedelta(minutes=10)

TEMPLATES: dict[ReminderTone, dict[str, tuple[str, str]]] = {
    ReminderTone.gentle: {
        "morning": ("Good morning", "A fresh day. One small thing done well is enough."),
        "day": (
            "A gentle check-in",
            "How's it going? If you bought anything, log it when you have a second.",
        ),
        "evening": (
            "Winding down",
            "You've spent {today} today. Log anything you missed, then rest.",
        ),
    },
    ReminderTone.balanced: {
        "morning": ("Morning check-in", "What's the one thing that matters most today?"),
        "day": ("Quick check-in", "Anything to log since this morning? It takes five seconds."),
        "evening": ("Evening check-in", "{today} spent today. Log anything you missed."),
    },
    ReminderTone.tough_love: {
        "morning": ("Morning", "Decide now what today's money is for. Then stick to it."),
        "day": ("Check-in", "Log what you've spent so far. All of it."),
        "evening": ("End of day", "{today} today. Log the rest, then close the shopping apps."),
    },
}


def _part_of_day(t: time) -> str:
    if t < time(12):
        return "morning"
    if t < time(18):
        return "day"
    return "evening"


REMINDER_SCHEMA_BASE = {
    "type": "object",
    "properties": {"pillar": {"type": "string"}, "body": {"type": "string"}},
    "required": ["pillar", "body"],
    "additionalProperties": False,
}


def _sent_today(db: DbSession, user: User, day: str) -> list[Notification]:
    return list(
        db.scalars(
            select(Notification)
            .where(
                Notification.user_id == user.id,
                Notification.type == NotificationType.scheduled_reminder,
                Notification.dedupe_key.like(f"reminder:{day}:%"),
            )
            .order_by(Notification.id)
        )
    )


def _manifesto_lines(text: str) -> list[str]:
    """Their own sentences, short enough for a notification."""
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", text) if s.strip()]
    return [s for s in sentences if 3 <= len(s.split()) <= 30]


# Reminders take turns between three shapes, so the day doesn't feel like one voice on repeat.
STYLES = ("me", "why", "quote")
# A quote isn't sent again within this many days.
QUOTE_REST = timedelta(days=30)


def style_for(day: date, slot: int) -> str:
    return STYLES[(day.toordinal() + slot) % len(STYLES)]


def _recent_quotes(db: DbSession, user: User, now: datetime) -> set[str]:
    bodies = db.scalars(
        select(Notification.body).where(
            Notification.user_id == user.id,
            Notification.type == NotificationType.scheduled_reminder,
            Notification.created_at >= now - QUOTE_REST,
        )
    )
    sent = set(bodies)
    return {q.id for q in quotes.QUOTES if quotes.as_body(q) in sent}


def _quote(
    db: DbSession, user: User, content: str, names: list[str], tone: ReminderTone, slot: int
) -> tuple[str, str] | None:
    fresh = [q for q in quotes.QUOTES if q.id not in _recent_quotes(db, user, datetime.now(UTC))]
    fresh = fresh or list(quotes.QUOTES)
    listing = "\n".join(f"- {q.id}: {q.text} ({q.author})" for q in fresh)
    data = agent.ask_json(
        db,
        user,
        "reminder",
        system=prompts.REMINDER.format(tone=prompts.REMINDER_TONES[tone.value]),
        content=f"{content}\nStyle: quote\n\nQuotes to choose from:\n{listing}",
        max_tokens=1500,
        schema={
            "type": "object",
            "properties": {
                "pillar": {"type": "string", "enum": names},
                "quote_id": {"type": "string", "enum": [q.id for q in fresh]},
            },
            "required": ["pillar", "quote_id"],
            "additionalProperties": False,
        },
    )
    if data and data.get("pillar") in names and data.get("quote_id") in quotes.BY_ID:
        return f"From your {data['pillar']} pillar", quotes.as_body(quotes.BY_ID[data["quote_id"]])
    # Without Claude: a fresh quote for one of today's themes.
    theme = names[slot % len(names)]
    options = [q for q in quotes.for_theme(theme) if q in fresh] or fresh
    return f"From your {theme} pillar", quotes.as_body(options[slot % len(options)])


def pillar_text(
    db: DbSession, user: User, tone: ReminderTone, at: time, slot: int
) -> tuple[str, str] | None:
    """An inspiring line from the manifesto's spirit, or None if there's no manifesto yet."""
    today_pillars = pillars.today(db, user)
    current = manifesto.current(db, user)
    if not today_pillars or current is None:
        return None
    day = money.local_today(user)
    sent = _sent_today(db, user, day.isoformat())
    used = [n.title.removeprefix("From your ").removesuffix(" pillar") for n in sent]
    names = [p.name for p in today_pillars]
    content = (
        f"Their manifesto:\n{current.text}\n\n"
        f"Themes (pillars): {', '.join(names)}\n"
        f"Time: {at.strftime('%-I:%M %p')} ({_part_of_day(at)})\n"
        + "Reminders already sent today:\n"
        + ("\n".join(f"- {n.body}" for n in sent) or "- none")
    )
    style = style_for(day, slot)
    if style == "quote":
        return _quote(db, user, content, names, tone, slot)
    schema = {
        **REMINDER_SCHEMA_BASE,
        "properties": {"pillar": {"type": "string", "enum": names}, "body": {"type": "string"}},
    }
    data = agent.ask_json(
        db,
        user,
        "reminder",
        system=prompts.REMINDER.format(tone=prompts.REMINDER_TONES[tone.value]),
        content=f"{content}\nStyle: {style}",
        max_tokens=1500,
        schema=schema,
    )
    if data and data.get("pillar") in names and str(data.get("body", "")).strip():
        return f"From your {data['pillar']} pillar", " ".join(str(data["body"]).split())
    # Without Claude: their own words, a different sentence each time.
    lines = [line for line in _manifesto_lines(current.text) if line not in {n.body for n in sent}]
    unused = [p for p in today_pillars if p.name not in used] or today_pillars
    chosen = unused[slot % len(unused)]
    if lines:
        return f"From your {chosen.name} pillar", lines[slot % len(lines)]
    return f"From your {chosen.name} pillar", chosen.today_line


def text_for(db: DbSession, user: User, tone: ReminderTone, at: time) -> tuple[str, str]:
    title, body = TEMPLATES[tone][_part_of_day(at)]
    if "{today}" in body:
        today = money.total(db, user, money.day_window(user, money.local_today(user)))
        body = body.format(today=format_shekels(today))
    return title, body


def dedupe_key(day: str, at: time) -> str:
    return f"reminder:{day}:{at.strftime('%H:%M')}"


def send_due(db: DbSession, now: datetime | None = None) -> int:
    """Run every minute by the scheduler. Sends each reminder at most once."""
    now = now or datetime.now(UTC)
    rows = db.execute(
        select(User, UserSettings)
        .join(UserSettings, UserSettings.user_id == User.id)
        .where(User.is_active.is_(True), func.cardinality(UserSettings.reminder_times) > 0)
    ).all()
    sent = 0
    for user, settings in rows:
        local_now = now.astimezone(ZoneInfo(user.timezone))
        for at in settings.reminder_times:
            due = datetime.combine(local_now.date(), at, local_now.tzinfo)
            if not (due <= local_now < due + CATCH_UP):
                continue
            if notifications.in_quiet_hours(settings, at):
                continue
            key = dedupe_key(local_now.date().isoformat(), at)
            if notifications.exists(db, user, key):
                continue  # sent earlier in the catch-up window
            slot = sorted(settings.reminder_times).index(at)
            title, body = pillar_text(db, user, settings.reminder_tone, at, slot) or text_for(
                db, user, settings.reminder_tone, at
            )
            created = notifications.create(
                db,
                user,
                NotificationType.scheduled_reminder,
                title=title,
                body=body,
                dedupe_key=key,
                deep_link="/manifesto",
                scheduled_for=due.astimezone(UTC),
            )
            if created is not None:
                notifications.deliver(db, user, created, now)
                sent += 1
    if sent:
        logger.info("Sent %s scheduled reminders", sent)
    return sent


@dataclass(frozen=True)
class Slot:
    at: time
    sent: Notification | None
    upcoming: bool


def today(db: DbSession, user: User) -> list[Slot]:
    settings = db.scalar(select(UserSettings).where(UserSettings.user_id == user.id))
    if settings is None:
        return []
    day = money.local_today(user).isoformat()
    keys = {dedupe_key(day, t): t for t in settings.reminder_times}
    sent = {
        n.dedupe_key: n
        for n in db.scalars(
            select(Notification).where(
                Notification.user_id == user.id, Notification.dedupe_key.in_(keys)
            )
        )
    }
    now = datetime.now(UTC).astimezone(ZoneInfo(user.timezone)).time()
    return [
        Slot(at, sent.get(key), at > now) for key, at in sorted(keys.items(), key=lambda kv: kv[1])
    ]
