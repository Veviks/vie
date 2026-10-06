"""Scheduled reminders at the user's chosen times.

With a manifesto, each reminder comes from the pillar the user needs most right now (Claude
picks and phrases it; without Claude, the pillars take turns). Without a manifesto it's a
short template in the user's tone. Numbers come from code.
"""

import logging
from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.orm import Session as DbSession

from app.models import Notification, NotificationType, ReminderTone, User, UserSettings
from app.services import agent, money, notifications, pillars, prompts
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


def _used_today(db: DbSession, user: User, day: str) -> list[str]:
    """Pillar names already used by today's reminders, from their titles."""
    titles = db.scalars(
        select(Notification.title).where(
            Notification.user_id == user.id,
            Notification.type == NotificationType.scheduled_reminder,
            Notification.dedupe_key.like(f"reminder:{day}:%"),
        )
    ).all()
    return [t.removeprefix("From your ").removesuffix(" pillar") for t in titles]


def pillar_text(
    db: DbSession, user: User, tone: ReminderTone, at: time, slot: int
) -> tuple[str, str] | None:
    """A reminder drawn from today's pillars, or None if there's no manifesto yet."""
    today_pillars = pillars.today(db, user)
    if not today_pillars:
        return None
    day = money.local_today(user)
    used = _used_today(db, user, day.isoformat())
    names = [p.name for p in today_pillars]
    content = (
        f"Time: {at.strftime('%-I:%M %p')}\n"
        + "Today's pillars:\n"
        + "\n".join(f"- {p.name}: {p.today_line}" for p in today_pillars)
        + f"\nAlready used in reminders today: {', '.join(used) or 'none'}\n\n"
        + pillars.today_facts(db, user, day)
    )
    schema = {
        **REMINDER_SCHEMA_BASE,
        "properties": {"pillar": {"type": "string", "enum": names}, "body": {"type": "string"}},
    }
    data = agent.ask_json(
        db,
        user,
        "reminder",
        system=prompts.REMINDER.format(tone=prompts.REMINDER_TONES[tone.value]),
        content=content,
        max_tokens=1500,
        schema=schema,
    )
    if data and data.get("pillar") in names and str(data.get("body", "")).strip():
        return f"From your {data['pillar']} pillar", " ".join(str(data["body"]).split())
    # Without Claude: take turns through the pillars, using their own lines.
    unused = [p for p in today_pillars if p.name not in used] or today_pillars
    chosen = unused[slot % len(unused)]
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
                dedupe_key=dedupe_key(local_now.date().isoformat(), at),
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
