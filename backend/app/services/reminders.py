"""Reminders at the user's chosen times, each about something real in their day.

`moments.py` finds what's going on right now: an event tonight, a task that's been waiting, a
call that hasn't happened, what's left to spend. Claude picks one and words it the way a friend
who knows them would; code checks that it stuck to the facts. Without Claude, or when it slips
into slogans, the moment's own plain words go out. A subject isn't repeated for two days.
"""

import logging
import re
from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.orm import Session as DbSession

from app.models import Notification, NotificationType, ReminderTone, User, UserSettings
from app.services import agent, manifesto, moments, money, notifications, prompts

logger = logging.getLogger(__name__)

# A reminder still goes out if the server was briefly down at its exact minute.
CATCH_UP = timedelta(minutes=10)
REST = timedelta(days=2)  # before the same subject comes up again
CHOICES = 3  # how many moments Claude can choose between
MAX_TITLE, MAX_BODY = 60, 180

# Only for someone Vie knows nothing about yet: no manifesto, and nothing going on.
NEW_HERE = {
    "morning": ("What's today about?", "Tell me one thing you want from it, and I'll watch it."),
    "day": ("How's it going?", "Tell me what you bought, ate or need to do. One line is enough."),
    "evening": ("Before the day closes", "Anything for tomorrow? Tell me, then let it go."),
}  # fmt: skip

# Lines that could be sent to anyone. One of these and the plain version goes out instead.
SLOGANS = re.compile(
    r"journey|you've got this|you got this|embrace|every step|one step at a time|be proud|"
    r"believe in|self-care|gentle reminder|friendly reminder|just a reminder|don't forget|"
    r"make sure|small wins?|show up for|choose (?:calm|joy|yourself)|best self|deserve|"
    r"\bnot just\b|\bnot about\b|reminder that|take a moment|the life you",
    re.IGNORECASE,
)


def _part_of_day(t: time) -> str:
    if t < time(12):
        return "morning"
    if t < time(18):
        return "day"
    return "evening"


def _recent(db: DbSession, user: User, now: datetime) -> list[Notification]:
    return list(
        db.scalars(
            select(Notification)
            .where(
                Notification.user_id == user.id,
                Notification.type == NotificationType.scheduled_reminder,
                Notification.scheduled_for > now - REST,
                Notification.scheduled_for <= now,
            )
            .order_by(Notification.id.desc())
            .limit(8)
        )
    )


def _numbers(text: str) -> set[str]:
    return {n.strip(".,:").replace(":00", "") for n in re.findall(r"\d[\d,.:]*", text)}


def _clean(value: object) -> str:
    return " ".join(str(value or "").split()).strip("\"'“”").replace(" — ", ", ").replace("—", ", ")


def _worded(
    db: DbSession,
    user: User,
    tone: ReminderTone,
    local: datetime,
    options: list[moments.Moment],
    recent: list[Notification],
) -> tuple[moments.Moment, str, str] | None:
    """Claude's wording of one of the moments, or None if it isn't usable."""
    written = manifesto.current(db, user)
    listed = "\n".join(f"- {m.topic}: {m.facts}" for m in options)
    content = (
        f"Their name: {user.name.split(' ')[0]}\n"
        f"It's {moments.clock(local)} on {local.strftime('%A')}.\n\n"
        f"What's going on, most pressing first:\n{listed}\n\n"
        f"Their manifesto, for how they talk and what they care about:\n"
        f"{written.text if written else '(not written yet)'}\n\n"
        "Your last messages to them, so this one starts and sounds different:\n"
        + ("\n".join(f"- {n.title} / {n.body}" for n in recent[:6]) or "- none")
    )
    data = agent.ask_json(
        db,
        user,
        "reminder",
        system=prompts.REMINDER.format(tone=prompts.REMINDER_TONES[tone.value]),
        content=content,
        max_tokens=1500,
        schema={
            "type": "object",
            "properties": {
                "about": {"type": "string", "enum": [m.topic for m in options]},
                "title": {"type": "string"},
                "body": {"type": "string"},
            },
            "required": ["about", "title", "body"],
            "additionalProperties": False,
        },
    )
    if not data:
        return None
    chosen = next((m for m in options if m.topic == data.get("about")), None)
    title, body = _clean(data.get("title")).rstrip("."), _clean(data.get("body"))
    if chosen is None or not title or not body or len(title) > MAX_TITLE or len(body) > MAX_BODY:
        return None
    if SLOGANS.search(f"{title} {body}"):
        logger.info("A reminder for user %s was too general; sending the plain one", user.id)
        return None
    known = _numbers(f"{chosen.facts} {chosen.title} {chosen.body} {moments.clock(local)}")
    if not _numbers(f"{title} {body}") <= known:
        logger.info("A reminder for user %s had a number of its own", user.id)
        return None
    return chosen, title, body


@dataclass(frozen=True)
class Text:
    title: str
    body: str
    link: str
    topic: str | None


def text_for(db: DbSession, user: User, tone: ReminderTone, now: datetime | None = None) -> Text:
    """What to say right now."""
    now = now or datetime.now(UTC)
    local = now.astimezone(ZoneInfo(user.timezone))
    recent = _recent(db, user, now)
    said = {n.topic for n in recent if n.topic}
    options = [m for m in moments.now_for(db, user, now) if m.topic not in said][:CHOICES]
    if options:
        worded = _worded(db, user, tone, local, options, recent)
        if worded:
            chosen, title, body = worded
            return Text(title, body, chosen.link, chosen.topic)
        first = options[0]
        return Text(first.title[:200], first.body, first.link, first.topic)
    # A quiet day: their own words, never ours.
    own = moments.own_words(db, user, local.date().toordinal() + local.hour)
    if own:
        return Text(own.title, own.body, own.link, own.topic)
    title, body = NEW_HERE[_part_of_day(local.time())]
    return Text(title, body, "/", None)


def dedupe_key(day: str, at: time) -> str:
    return f"reminder:{day}:{at.strftime('%H:%M')}"


def send_due(db: DbSession, now: datetime | None = None) -> int:
    """Run every minute by the scheduler. Sends each reminder at most once."""
    now = now or datetime.now(UTC)
    rows = db.execute(
        select(User, UserSettings)
        .join(UserSettings, UserSettings.user_id == User.id)
        .where(User.gets_jobs(), func.cardinality(UserSettings.reminder_times) > 0)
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
            text = text_for(db, user, settings.reminder_tone, now)
            created = notifications.create(
                db,
                user,
                NotificationType.scheduled_reminder,
                title=text.title,
                body=text.body,
                dedupe_key=key,
                deep_link=text.link,
                topic=text.topic,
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
