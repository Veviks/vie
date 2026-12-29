"""The manifesto: free writing, with every saved version kept."""

import logging
import re

from sqlalchemy import func, select
from sqlalchemy.orm import Session as DbSession

from app.models import Manifesto, User

logger = logging.getLogger(__name__)

MAX_WORDS = 1500


class TooLong(ValueError):
    pass


def current(db: DbSession, user: User) -> Manifesto | None:
    return db.scalar(
        select(Manifesto)
        .where(Manifesto.user_id == user.id)
        .order_by(Manifesto.version.desc())
        .limit(1)
    )


def word_count(text: str) -> int:
    return len(text.split())


def sentences(text: str) -> list[str]:
    """Their own sentences, short enough for a notification."""
    found = [s.strip() for s in re.split(r"(?<=[.!?])\s+", text) if s.strip()]
    return [s for s in found if 3 <= len(s.split()) <= 30]


def save(db: DbSession, user: User, text: str) -> tuple[Manifesto, bool]:
    """Save a new version. Returns it and whether the text actually changed."""
    text = text.strip()
    if word_count(text) > MAX_WORDS:
        raise TooLong(f"That's over {MAX_WORDS} words. Keep it to what matters most.")
    latest = current(db, user)
    if latest is not None and latest.text == text:
        return latest, False
    version = (
        db.scalar(select(func.max(Manifesto.version)).where(Manifesto.user_id == user.id)) or 0
    ) + 1
    manifesto = Manifesto(user_id=user.id, text=text, version=version)
    db.add(manifesto)
    db.commit()
    db.refresh(manifesto)
    # Never log the text itself.
    logger.info("User %s saved manifesto version %s (%s words)", user.id, version, word_count(text))
    return manifesto, True
