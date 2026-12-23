"""The Gmail summary: what in the last day's mail needs the user.

Gmail is read-only (`gmail.readonly`) on the same Google sign-in, approved separately with
"Connect Gmail". Senders, subjects and snippets go to Claude; Vie keeps only the summary (the
sender's name, the subject and Claude's line for each email that matters) in `insights`
(`mail_day`), never the emails. Never log mail contents or addresses: ids and counts only.
"""

import hashlib
import html
import logging
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from email.utils import parseaddr
from typing import Any
from zoneinfo import ZoneInfo

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app.models import Insight, NotificationType, OAuthToken, User, UserSettings
from app.services import agent, calendar, demo_answers, notifications, prompts
from app.services.money_format import format_shekels

logger = logging.getLogger(__name__)

SCOPE = "https://www.googleapis.com/auth/gmail.readonly"
GMAIL = "https://gmail.googleapis.com/gmail/v1/users/me"
KIND = "mail_day"
WINDOW = timedelta(hours=24)
MAX_MESSAGES = 25
MAX_ITEMS = 8
SNIPPET = 200  # characters of each email's snippet sent to Claude
SUMMARY_HOUR = 8  # local; the morning notification
# Opening the card refreshes at most this often; the button can refresh sooner.
FRESH_FOR = timedelta(minutes=30)
REFRESH_AGAIN = timedelta(minutes=2)

SCHEMA = {
    "type": "object",
    "properties": {
        "headline": {"type": "string"},
        "items": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "index": {"type": "integer"},
                    "why": {"type": "string"},
                    "needs_you": {"type": "boolean"},
                    "due": {"type": ["string", "null"]},
                    "amount_agorot": {"type": ["integer", "null"]},
                },
                "required": ["index", "why", "needs_you", "due", "amount_agorot"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["headline", "items"],
    "additionalProperties": False,
}


class NotConnected(Exception):
    pass


@dataclass(frozen=True)
class Message:
    id: str
    sender: str  # the display name, or the address if there's none
    subject: str
    snippet: str
    received_at: datetime


@dataclass(frozen=True)
class Summary:
    headline: str
    items: list[dict[str, Any]]
    checked_at: datetime


def is_connected(db: DbSession, user: User) -> bool:
    if user.is_demo:
        return True
    row = db.scalar(
        select(OAuthToken).where(OAuthToken.user_id == user.id, OAuthToken.provider == "google")
    )
    return row is not None and SCOPE in row.scopes.split()


def _header(headers: list[dict[str, str]], name: str) -> str:
    return next((h["value"] for h in headers if h.get("name", "").lower() == name.lower()), "")


def fetch(db: DbSession, user: User, since: datetime) -> list[Message]:
    """Inbox mail since then, without promotions and social. Newest first."""
    if not is_connected(db, user):
        raise NotConnected
    try:
        token = calendar.access_token(db, user)
    except calendar.NotConnected as exc:
        raise NotConnected from exc
    headers = {"Authorization": f"Bearer {token}"}
    query = f"in:inbox -category:promotions -category:social after:{int(since.timestamp())}"
    with httpx.Client(timeout=10, headers=headers) as client:
        listed = client.get(f"{GMAIL}/messages", params={"q": query, "maxResults": MAX_MESSAGES})
        listed.raise_for_status()
        messages = []
        for ref in listed.json().get("messages", []):
            got = client.get(
                f"{GMAIL}/messages/{ref['id']}",
                params={"format": "metadata", "metadataHeaders": ["From", "Subject"]},
            )
            got.raise_for_status()
            data = got.json()
            parts = data.get("payload", {}).get("headers", [])
            name, address = parseaddr(_header(parts, "From"))
            messages.append(
                Message(
                    id=data["id"],
                    sender=name or address,
                    subject=_header(parts, "Subject") or "(no subject)",
                    snippet=html.unescape(data.get("snippet", ""))[:SNIPPET],
                    received_at=datetime.fromtimestamp(int(data["internalDate"]) / 1000, UTC),
                )
            )
    return sorted(messages, key=lambda m: m.received_at, reverse=True)


def _key(messages: list[Message]) -> str:
    return hashlib.sha256(",".join(sorted(m.id for m in messages)).encode()).hexdigest()


def _items(messages: list[Message], data: dict[str, Any]) -> list[dict[str, Any]]:
    """Claude's picks, with sender and subject taken from Gmail rather than from Claude."""
    items: list[dict[str, Any]] = []
    seen: set[int] = set()
    for item in data.get("items", []):
        index = item.get("index")
        if not isinstance(index, int) or not 0 <= index < len(messages) or index in seen:
            continue
        seen.add(index)
        message = messages[index]
        amount = item.get("amount_agorot")
        amount = amount if isinstance(amount, int) and amount > 0 else None
        items.append(
            {
                "id": message.id,
                "sender": message.sender,
                "subject": message.subject,
                "why": str(item.get("why", ""))[:120],
                "needs_you": bool(item.get("needs_you")),
                "due": item.get("due") if isinstance(item.get("due"), str) else None,
                "amount": format_shekels(amount) if amount else None,
                "received_at": message.received_at.isoformat(),
            }
        )
    return items[:MAX_ITEMS]


def _summarize(db: DbSession, user: User, messages: list[Message]) -> Summary | None:
    if not messages:
        return Summary("Nothing new in your inbox.", [], datetime.now(UTC))
    tz = ZoneInfo(user.timezone)
    lines = [
        f"{i}. From: {m.sender}\nSubject: {m.subject}\n"
        f"Arrived: {m.received_at.astimezone(tz):%a %d %b %H:%M}\nSnippet: {m.snippet}"
        for i, m in enumerate(messages)
    ]
    today = datetime.now(tz).date().isoformat()
    data = agent.ask_json(
        db,
        user,
        "mail",
        system=prompts.MAIL,
        content=f"Today is {today}.\n\n" + "\n\n".join(lines),
        max_tokens=2000,
        schema=SCHEMA,
    )
    if data is None:
        return None
    headline = str(data.get("headline", "")).strip() or "Here's what came in."
    return Summary(headline, _items(messages, data), datetime.now(UTC))


def _stored(db: DbSession, user: User, day: str) -> Insight | None:
    return db.scalar(
        select(Insight).where(
            Insight.user_id == user.id, Insight.kind == KIND, Insight.period == day
        )
    )


def _view(row: Insight) -> Summary:
    return Summary(row.text, row.data.get("items", []), datetime.fromisoformat(row.data["checked"]))


def refresh(
    db: DbSession, user: User, now: datetime | None = None, *, force: bool = False
) -> Summary | None:
    """Today's summary, fetched again when it's stale. Claude is only asked when the mail
    changed. None if Gmail isn't connected or nothing could be made."""
    now = now or datetime.now(UTC)
    if user.is_demo:
        return Summary(*demo_answers.mail(user, now), now)
    if not is_connected(db, user):
        return None
    day = now.astimezone(ZoneInfo(user.timezone)).date().isoformat()
    row = _stored(db, user, day)
    if row is not None:
        age = now - datetime.fromisoformat(row.data["checked"])
        if age < (REFRESH_AGAIN if force else FRESH_FOR):
            return _view(row)
    try:
        messages = fetch(db, user, now - WINDOW)
    except NotConnected:
        return None
    except httpx.HTTPError as exc:
        logger.warning("Couldn't read Gmail for user %s: %s", user.id, type(exc).__name__)
        return _view(row) if row else None

    key = _key(messages)
    if row is not None and row.key == key:
        row.data = {**row.data, "checked": now.isoformat()}
        db.commit()
        return _view(row)
    summary = _summarize(db, user, messages)
    if summary is None:
        return _view(row) if row else None
    data = {"items": summary.items, "checked": now.isoformat(), "count": len(messages)}
    if row is None:
        row = Insight(user_id=user.id, kind=KIND, period=day, text=summary.headline, data=data)
        db.add(row)
    row.text, row.data, row.key = summary.headline, data, key
    db.commit()
    logger.info(
        "User %s: mail summary of %s emails, %s items",
        user.id,
        len(messages),
        len(summary.items),
    )
    return _view(row)


def latest(db: DbSession, user: User, now: datetime | None = None) -> Summary | None:
    """Today's stored summary, without fetching."""
    now = now or datetime.now(UTC)
    row = _stored(db, user, now.astimezone(ZoneInfo(user.timezone)).date().isoformat())
    return _view(row) if row else None


def disconnect(db: DbSession, user: User) -> None:
    """Forget the summaries. Gmail access itself is removed in the Google account."""
    for row in db.scalars(select(Insight).where(Insight.user_id == user.id, Insight.kind == KIND)):
        db.delete(row)
    db.commit()


def send_morning(db: DbSession, user: User, now: datetime) -> bool:
    local = now.astimezone(ZoneInfo(user.timezone))
    if local.hour != SUMMARY_HOUR:
        return False
    key = f"mail:{local.date().isoformat()}"
    if notifications.exists(db, user, key):
        return False
    summary = refresh(db, user, now, force=True)
    if summary is None or not summary.items:
        return False
    waiting = sum(1 for i in summary.items if i["needs_you"])
    created = notifications.create(
        db,
        user,
        NotificationType.mail_summary,
        title=f"Your mail: {waiting} need{'s' if waiting == 1 else ''} you"
        if waiting
        else "Your mail",
        body=summary.headline,
        dedupe_key=key,
        deep_link="/#mail",
    )
    if created is None:
        return False
    notifications.deliver(db, user, created, now)
    return True


def run(db: DbSession, now: datetime | None = None) -> int:
    """Hourly: each user with Gmail connected gets the summary in their local 8 AM hour."""
    now = now or datetime.now(UTC)
    users = db.scalars(
        select(User)
        .join(UserSettings, UserSettings.user_id == User.id)
        .where(User.gets_jobs(), UserSettings.smart_mail_summary.is_(True))
    ).all()
    sent = 0
    for user in users:
        if not is_connected(db, user):
            continue
        try:
            sent += send_morning(db, user, now)
        except Exception:
            logger.exception("Mail summary failed for user %s", user.id)
            db.rollback()
    return sent
