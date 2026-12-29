"""\"Tell Vie anything\": one line on Home that logs what it's about, or answers a question.

Claude (or, without it, a few plain rules) splits the line into parts and says what each one is.
Code does the logging, through the same services the screens use, so every part can be undone
the same way.
"""

import logging
import re
from dataclasses import dataclass, field
from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session as DbSession

from app.models import User
from app.services import agent, body, money, prompts, small_things, tasks, whatsapp_chat
from app.services.money_format import ParseError, format_shekels, parse_quick_log

logger = logging.getLogger(__name__)

MAX_TEXT = 300
MAX_PARTS = 6
KINDS = ("expense", "workout", "meal", "task", "small_thing")
_QUESTION = re.compile(
    r"\?\s*$|^\s*(how|what|when|where|why|who|which)\b"
    r"|^\s*(can|could|did|do|does|should|am|is|are|have|will)\s+(i|we|my|it|there|you)\b",
    re.I,  # "do I have plans" asks; "do laundry" is a to-do
)
_MOVED = re.compile(r"\b(ran|run|walked|walk|yoga|gym|workout|swam|swim|pilates|cycled)\b", re.I)
_ATE = re.compile(r"^\s*(ate|had)\s+", re.I)
_AT = re.compile(r"\s*\b(tomorrow\s+)?at\s+(\d{1,2})(?::(\d{2}))?\s*(am|pm)?\b", re.I)


@dataclass(frozen=True)
class Part:
    kind: str
    text: str
    due: datetime | None = None


@dataclass(frozen=True)
class Logged:
    kind: str
    id: int
    area: str
    what: str
    where: str


@dataclass
class Told:
    logged: list[Logged] = field(default_factory=list)
    missed: list[str] = field(default_factory=list)
    answer: str | None = None


SCHEMA = {
    "type": "object",
    "properties": {
        "parts": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "kind": {"type": "string", "enum": list(KINDS)},
                    "text": {"type": "string"},
                    "due": {"type": ["string", "null"]},
                },
                "required": ["kind", "text", "due"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["parts"],
    "additionalProperties": False,
}


def _due(value: object, user: User) -> datetime | None:
    """'2026-12-29T19:00', in the user's own timezone."""
    if not isinstance(value, str):
        return None
    try:
        at = datetime.fromisoformat(value)
    except ValueError:
        return None
    return (at if at.tzinfo else at.replace(tzinfo=ZoneInfo(user.timezone))).astimezone(UTC)


def _ask_claude(db: DbSession, user: User, text: str, local: datetime) -> list[Part] | None:
    names = ", ".join(f'"{t.name}"' for t in small_things.things(db, user)) or "none"
    data = agent.ask_json(
        db,
        user,
        "tell",
        system=prompts.TELL,
        content=f"Now: {local.strftime('%A %Y-%m-%dT%H:%M')}\nTheir small things: {names}\n"
        f"They typed: {text}",
        max_tokens=2000,
        schema=SCHEMA,
    )
    if not data or not isinstance(data.get("parts"), list):
        return None
    parts = [
        Part(p["kind"], " ".join(str(p.get("text", "")).split())[:200], _due(p.get("due"), user))
        for p in data["parts"][:MAX_PARTS]
        if isinstance(p, dict) and p.get("kind") in KINDS and str(p.get("text", "")).strip()
    ]
    return parts or None


def _plain(text: str, local: datetime, names: set[str]) -> list[Part]:
    """Good enough on its own for 'coffee 18, ran 5k, call mom at 7'."""
    parts = []
    # A comma inside a number (1,200) doesn't separate anything.
    for piece in re.split(r",(?!\d{3}\b)|\n|;", text):
        piece = " ".join(piece.split())
        if not piece:
            continue
        timed = _AT.search(piece)
        if piece.lower() in names:
            parts.append(Part("small_thing", piece))
        elif timed and not _MOVED.search(piece):
            hour, minute = int(timed.group(2)), int(timed.group(3) or 0)
            half = (timed.group(4) or "").lower()
            if hour > 23 or minute > 59:
                parts.append(Part("task", piece))
                continue
            if half == "pm" and hour < 12 or not half and 1 <= hour <= 7:
                hour += 12  # "at 7" is this evening
            elif half == "am" and hour == 12:
                hour = 0
            due = datetime.combine(local.date(), time(hour, minute), local.tzinfo)
            if timed.group(1) or due <= local:
                due += timedelta(days=1)
            rest = (piece[: timed.start()] + piece[timed.end() :]).strip() or piece
            parts.append(Part("task", rest, due.astimezone(UTC)))
        elif _MOVED.search(piece):
            parts.append(Part("workout", piece))
        elif _ATE.search(piece):
            parts.append(Part("meal", _ATE.sub("", piece)))
        else:
            try:
                parse_quick_log(piece)
                parts.append(Part("expense", piece))
            except ParseError:
                parts.append(Part("task", piece))
    return parts[:MAX_PARTS]


def _upper(text: str) -> str:
    return text[:1].upper() + text[1:]


def _do(db: DbSession, user: User, part: Part) -> Logged:
    zone = ZoneInfo(user.timezone)
    if part.kind == "expense":
        e = money.log_expense(db, user, part.text)
        where = e.category.name if e.category else "Money, to sort"
        return Logged("expense", e.id, "money", f"{format_shekels(e.amount)} {e.clean_name}", where)
    if part.kind == "workout":
        w = body.log_workout(db, user, day=money.local_today(user), workout_type=_upper(part.text))
        return Logged("workout", w.id, "body", w.workout_type, "Counted for this week")
    if part.kind == "meal":
        m = body.add_meal(db, user, part.text)
        return Logged("meal", m.id, "body", _upper(m.description), "Food today")
    if part.kind == "small_thing":
        match = next(
            (t for t in small_things.things(db, user) if t.name.lower() == part.text.lower()), None
        )
        if match:
            small_things.mark(db, user, match.id, True)
            return Logged("small_thing", match.id, match.area, match.name, "Done today")
    t = tasks.add(db, user, part.text, part.due)
    where = "On your to-do list"
    if part.due:
        at = part.due.astimezone(zone)
        day = "" if at.date() == money.local_today(user) else at.strftime("%A, ")
        where = f"I'll remind you {day}{at.strftime('%-I:%M %p')}"
    return Logged("task", t.id, "mind", _upper(t.text), where)


def handle(db: DbSession, user: User, text: str, now: datetime | None = None) -> Told:
    text = " ".join(text.split())[:MAX_TEXT]
    local = (now or datetime.now(UTC)).astimezone(ZoneInfo(user.timezone))
    if _QUESTION.search(text):
        return Told(answer=_answer(db, user, text))
    parts = _ask_claude(db, user, text, local) or _plain(
        text, local, {t.name.lower() for t in small_things.things(db, user)}
    )
    told = Told()
    for part in parts:
        try:
            told.logged.append(_do(db, user, part))
        except (ParseError, body.Invalid, tasks.Invalid, ValueError):
            db.rollback()
            told.missed.append(part.text)
    logger.info("User %s told Vie %s things", user.id, len(told.logged))  # never the words
    return told


def _answer(db: DbSession, user: User, question: str) -> str:
    if user.is_demo:
        from app.services import pace  # only the demo needs it

        left = pace.compute(db, user).today_left
        state = f"{format_shekels(left)} left" if left >= 0 else f"{format_shekels(-left)} over"
        return f"You have {state} today. In your own Vie, I look up the rest and answer properly."
    return whatsapp_chat.answer(db, user, question, in_app=True)
