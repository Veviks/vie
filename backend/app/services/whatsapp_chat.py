"""WhatsApp Q&A: linking a number with a one-time code, and answering questions from Vie's data.

The webhook only checks the signature and hands the message here in a background task, so a
slow answer never times out the provider. Never log message text or numbers: ids and counts.
"""

import hashlib
import logging
import re
import secrets
import threading
import time
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session as DbSession

from app.models import Direction, User, WhatsAppMessage
from app.services import agent, ask_tools, cycles, prompts, user_settings, whatsapp

logger = logging.getLogger(__name__)

CODE_LENGTH = 6
CODE_MINUTES = 10
# No 0/O, 1/I/L: easy to read off a screen and type on a phone.
CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
KEEP_MESSAGES = 10  # per user, for follow-ups
CONTEXT_HOURS = 24  # older messages aren't sent to Claude as context
MAX_QUESTION = 1000  # characters of a question sent to Claude

NOT_ON_LIST = "You're not on the list yet. Vie is invite-only."
LINKED = (
    "You're connected, {name}. Ask me anything about your money, workouts, food, plans or lists."
)
LIMIT_REACHED = "That's all the questions I can answer today. Your numbers are in the app."
FAILED = "I couldn't get to that just now. Try again in a minute, or open Vie."
NOT_TEXT = "I can only read text messages for now."

# Unlinked numbers get one reply in this window, and only a few code attempts.
STRANGER_REPLY_EVERY = 60 * 60
STRANGER_MAX_ATTEMPTS = 5
_strangers: dict[str, list[float]] = {}  # number -> attempt times (in memory; fine for a few)
_replied: dict[str, float] = {}
_lock = threading.Lock()


def _hash(code: str) -> str:
    return hashlib.sha256(code.encode()).hexdigest()


def _normalize_code(text: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", text.upper())


# Linking


@dataclass(frozen=True)
class LinkCode:
    code: str
    expires_at: datetime


def new_code(db: DbSession, user: User, now: datetime | None = None) -> LinkCode:
    """A fresh one-time code for this user; any earlier one stops working."""
    now = now or datetime.now(UTC)
    code = "".join(secrets.choice(CODE_ALPHABET) for _ in range(CODE_LENGTH))
    user.whatsapp_code_hash = _hash(code)
    user.whatsapp_code_expires_at = now + timedelta(minutes=CODE_MINUTES)
    db.commit()
    logger.info("User %s asked for a WhatsApp code", user.id)
    return LinkCode(code, user.whatsapp_code_expires_at)


def link_with_code(
    db: DbSession, number: str, text: str, now: datetime | None = None
) -> User | None:
    """If the text is a valid, unexpired code, link the number to its user and return them."""
    code = _normalize_code(text)
    if len(code) != CODE_LENGTH:
        return None
    now = now or datetime.now(UTC)
    user = db.scalar(
        select(User).where(
            User.whatsapp_code_hash == _hash(code),
            User.whatsapp_code_expires_at > now,
            User.is_active.is_(True),
        )
    )
    if user is None:
        return None
    # A number belongs to one user: take it from whoever had it.
    db.execute(
        update(User)
        .where(User.whatsapp_number == number, User.id != user.id)
        .values(whatsapp_number=None, whatsapp_verified_at=None)
    )
    user.whatsapp_number = number
    user.whatsapp_verified_at = now
    user.whatsapp_code_hash = None
    user.whatsapp_code_expires_at = None
    db.commit()
    logger.info("User %s linked WhatsApp", user.id)
    return user


def unlink(db: DbSession, user: User) -> None:
    user.whatsapp_number = None
    user.whatsapp_verified_at = None
    user.whatsapp_code_hash = None
    user.whatsapp_code_expires_at = None
    db.execute(delete(WhatsAppMessage).where(WhatsAppMessage.user_id == user.id))
    db.commit()
    logger.info("User %s unlinked WhatsApp", user.id)


def user_for(db: DbSession, number: str) -> User | None:
    return db.scalar(select(User).where(User.whatsapp_number == number, User.is_active.is_(True)))


def _stranger_may_try(number: str, now: float) -> bool:
    with _lock:
        recent = [t for t in _strangers.get(number, []) if now - t < STRANGER_REPLY_EVERY]
        recent.append(now)
        _strangers[number] = recent
        return len(recent) <= STRANGER_MAX_ATTEMPTS


def _stranger_gets_reply(number: str, now: float) -> bool:
    with _lock:
        if now - _replied.get(number, 0) < STRANGER_REPLY_EVERY:
            return False
        _replied[number] = now
        return True


def reset_strangers() -> None:
    with _lock:
        _strangers.clear()
        _replied.clear()


# History


def _keep(
    db: DbSession, user: User, direction: Direction, text: str, provider_id: str | None = None
) -> None:
    db.add(
        WhatsAppMessage(user_id=user.id, direction=direction, text=text, provider_id=provider_id)
    )
    db.flush()
    keep = select(WhatsAppMessage.id).where(WhatsAppMessage.user_id == user.id)
    keep = keep.order_by(WhatsAppMessage.created_at.desc(), WhatsAppMessage.id.desc())
    db.execute(
        delete(WhatsAppMessage).where(
            WhatsAppMessage.user_id == user.id,
            WhatsAppMessage.id.not_in(keep.limit(KEEP_MESSAGES).scalar_subquery()),
        )
    )
    db.commit()


def _history(db: DbSession, user: User, now: datetime) -> list[dict[str, Any]]:
    """Earlier messages as alternating turns, oldest first, starting with a question. The
    question being answered is already kept; as the last unanswered turn it's left out here."""
    rows = db.scalars(
        select(WhatsAppMessage)
        .where(
            WhatsAppMessage.user_id == user.id,
            WhatsAppMessage.created_at >= now - timedelta(hours=CONTEXT_HOURS),
        )
        .order_by(WhatsAppMessage.created_at, WhatsAppMessage.id)
    ).all()
    turns: list[dict[str, Any]] = []
    for row in rows:
        role = "user" if row.direction == Direction.incoming else "assistant"
        if turns and turns[-1]["role"] == role:
            turns[-1]["content"] += "\n" + row.text
        elif turns or role == "user":
            turns.append({"role": role, "content": row.text})
    if turns and turns[-1]["role"] == "user":
        turns.pop()  # a question that never got an answer
    return turns


# Answering


def _system(db: DbSession, user: User, now: datetime) -> str:
    settings = user_settings.get_for_user(db, user)
    local = now.astimezone(ZoneInfo(user.timezone))
    return prompts.ASK.format(
        name=user.name.split()[0] if user.name.strip() else "the user",
        today=local.date().isoformat(),
        weekday=local.strftime("%A"),
        time=local.strftime("%H:%M"),
        cycle_day=cycles.start_day_for(db, user),
        harshness=prompts.HARSHNESS[settings.money_harshness.value],
    )


def answer(
    db: DbSession,
    user: User,
    question: str,
    now: datetime | None = None,
    *,
    in_app: bool = False,
) -> str:
    """Claude's answer from the user's own data, or a short template if it can't. In the app
    ("Tell Vie anything") it's one question at a time, without the WhatsApp conversation."""
    now = now or datetime.now(UTC)
    if agent.limit_reached(db, user):
        return LIMIT_REACHED
    system = _system(db, user, now)
    if in_app:
        system = system.replace("question on WhatsApp", "question in the app").replace(
            "Write a short WhatsApp reply", "Write a short reply"
        )
    messages = ([] if in_app else _history(db, user, now)) + [
        {"role": "user", "content": question[:MAX_QUESTION]}
    ]
    text = agent.converse(
        db,
        user,
        "ask",
        system=system,
        messages=messages,
        tools=ask_tools.TOOLS,
        run_tool=ask_tools.runner(db, user),
        max_tokens=4000,
    )
    if text:
        return text[: whatsapp.MAX_TEXT]
    return LIMIT_REACHED if agent.limit_reached(db, user) else FAILED


def handle(db: DbSession, incoming: whatsapp.Incoming, now: datetime | None = None) -> None:
    """Everything after the webhook: link, refuse, or answer, then send the reply."""
    now = now or datetime.now(UTC)
    clock = now.timestamp()
    user = user_for(db, incoming.sender)

    if user is None:
        if _stranger_may_try(incoming.sender, clock):
            linked = link_with_code(db, incoming.sender, incoming.text, now)
            if linked:
                whatsapp.send_text(incoming.sender, LINKED.format(name=linked.name.split()[0]))
                return
        if _stranger_gets_reply(incoming.sender, clock):
            whatsapp.send_text(incoming.sender, NOT_ON_LIST)
        logger.info("WhatsApp message %s from a number that isn't linked", incoming.message_id)
        return

    if not incoming.text:
        whatsapp.send_text(incoming.sender, NOT_TEXT)
        return
    # A linked user sending a fresh code from this number (e.g. after re-linking): confirm it.
    if user.whatsapp_code_hash and link_with_code(db, incoming.sender, incoming.text, now):
        whatsapp.send_text(incoming.sender, LINKED.format(name=user.name.split()[0]))
        return
    # Kept before answering: the provider id is unique, so a retried webhook stops here.
    try:
        _keep(db, user, Direction.incoming, incoming.text[:MAX_QUESTION], incoming.message_id)
    except IntegrityError:
        db.rollback()
        logger.info("WhatsApp message %s was already answered", incoming.message_id)
        return

    started = time.monotonic()
    reply = answer(db, user, incoming.text, now)
    _keep(db, user, Direction.outgoing, reply)
    sent = whatsapp.send_text(incoming.sender, reply)
    logger.info(
        "User %s: WhatsApp answer to %s in %.1fs (sent: %s)",
        user.id,
        incoming.message_id,
        time.monotonic() - started,
        sent,
    )
