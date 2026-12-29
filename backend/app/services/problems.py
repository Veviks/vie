"""Tells the admin when something breaks. Anything logged as an error becomes one alert.

An alert says which part broke and where in the code, never what anyone wrote: the text of an
exception can quote a user's data, so only its type is used. The same problem is told once a day,
and there are at most DAILY of them, so a bad day doesn't turn into a hundred notifications.
"""

import hashlib
import logging
import re
import traceback
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from types import TracebackType
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.orm import Session as DbSession

from app.db import SessionLocal
from app.models import Notification, NotificationType, User, UserSettings
from app.services import notifications

logger = logging.getLogger(__name__)

TITLE = "Something broke in Vie"
DAILY = 5
DAILY_SCREENS = 2  # reported by browsers, so they can't use up the server's share
KEEP = timedelta(hours=24)  # a problem held for quiet hours is old news after this
APP = Path(__file__).parent.parent

_worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="problems")
_told: dict[str, date] = {}


def place(tb: TracebackType | None) -> str:
    """Where in Vie's own code it happened: "day_recap.py, line 120"."""
    ours = [f for f in traceback.extract_tb(tb) if APP in Path(f.filename).parents]
    return f"{Path(ours[-1].filename).name}, line {ours[-1].lineno}" if ours else ""


def store(db: DbSession, group: str, key: str, body: str, now: datetime | None = None) -> int:
    """One alert for each admin, unless they've had this one, or enough of them, today."""
    today = (now or datetime.now(UTC)).date()
    limit = DAILY_SCREENS if group == "screen" else DAILY
    digest = hashlib.sha256(key.encode()).hexdigest()[:16]
    prefix = f"problem:{today.isoformat()}:{group}:"
    made = 0
    for admin in db.scalars(select(User).where(User.is_admin, User.is_active)).all():
        so_far = db.scalar(
            select(func.count())
            .select_from(Notification)
            .where(Notification.user_id == admin.id, Notification.dedupe_key.startswith(prefix))
        )
        if (so_far or 0) >= limit:
            continue
        made += (
            notifications.create(
                db,
                admin,
                NotificationType.problem,
                title=TITLE,
                body=body[:400],
                dedupe_key=prefix + digest,
                deep_link="/alerts",
                scheduled_for=now,
            )
            is not None
        )
    return made


def send_due(db: DbSession, now: datetime | None = None) -> int:
    """Push the ones waiting. During quiet hours they wait for the morning."""
    now = now or datetime.now(UTC)
    waiting = db.execute(
        select(Notification, User)
        .join(User, User.id == Notification.user_id)
        .where(
            Notification.type == NotificationType.problem,
            Notification.sent_at.is_(None),
            Notification.read_at.is_(None),
            Notification.scheduled_for > now - KEEP,
            User.is_active,
        )
        .order_by(Notification.id)
    ).all()
    sent = 0
    for n, user in waiting:
        settings = db.scalar(select(UserSettings).where(UserSettings.user_id == user.id))
        if notifications.in_quiet_hours(settings, now.astimezone(ZoneInfo(user.timezone)).time()):
            continue
        notifications.deliver(db, user, n, now)
        sent += 1
    return sent


def _keep(key: str, body: str) -> None:
    try:
        with SessionLocal() as db:
            store(db, "server", key, body)
    except Exception as exc:  # the database may be what broke: try again the next time it happens
        _told.pop(key, None)
        logger.warning("Couldn't store a problem alert: %s", type(exc).__name__)


class Watcher(logging.Handler):
    """Listens to the log. Storing happens on its own thread, so a request never waits for it."""

    def __init__(self) -> None:
        super().__init__(level=logging.ERROR)

    def emit(self, record: logging.LogRecord) -> None:
        try:
            if record.name == __name__:
                return
            body, key = describe(record)
            today = datetime.now(UTC).date()
            if _told.get(key) == today:
                return
            _told[key] = today
            _worker.submit(_keep, key, body)
        except Exception:
            self.handleError(record)


def describe(record: logging.LogRecord) -> tuple[str, str]:
    """The alert's words, and what makes two problems the same one (never whose it was)."""
    kind, _, tb = record.exc_info or (None, None, None)
    where = place(tb)
    cause = " in ".join(x for x in (kind.__name__ if kind else "", where) if x)
    said = record.getMessage().rstrip(".") + "."
    return f"{said} {cause}.".strip() if cause else said, f"{record.msg}|{cause}"


def watch() -> None:
    for name in ("app", "apscheduler"):
        log = logging.getLogger(name)
        if not any(isinstance(h, Watcher) for h in log.handlers):
            log.addHandler(Watcher())


def screen_broke(db: DbSession, user: User, path: str, error: str, where: str) -> None:
    """A screen crashed on someone's device. It comes from a browser, so only expected shapes
    are kept, and numbers in the address are dropped."""
    path = re.sub(r"\d+", "…", path)
    path = path if re.fullmatch(r"/[a-z/…-]{0,60}", path) else "unknown"
    error = error if re.fullmatch(r"[A-Za-z]{1,40}", error) else "Error"
    where = where if re.fullmatch(r"[\w.-]{1,60}\.js:\d{1,7}:\d{1,7}", where) else ""
    who = "in the demo" if user.is_demo else f"for user {user.id}"
    cause = f"{error} in {where}" if where else error
    logger.warning("Screen %s broke %s: %s", path, who, cause)
    store(db, "screen", f"{path}|{error}", f"The screen {path} crashed {who}. {cause}.")
