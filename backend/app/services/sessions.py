import hashlib
import secrets
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, or_, select
from sqlalchemy.orm import Session as DbSession

from app.config import get_settings
from app.models import Session, User


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def create(db: DbSession, user: User, user_agent: str | None = None) -> str:
    """Create a session and return its bearer token. The token itself is never stored."""
    token = secrets.token_urlsafe(32)
    db.add(
        Session(
            user_id=user.id,
            token_hash=_hash(token),
            user_agent=(user_agent or "")[:400] or None,
            expires_at=user.demo_expires_at
            or datetime.now(UTC) + timedelta(days=get_settings().session_days),
        )
    )
    db.commit()
    return token


def user_for_token(db: DbSession, token: str) -> User | None:
    return db.scalar(
        select(User)
        .join(Session, Session.user_id == User.id)
        .where(
            Session.token_hash == _hash(token),
            Session.expires_at > datetime.now(UTC),
            User.is_active.is_(True),
            or_(User.demo_expires_at.is_(None), User.demo_expires_at > datetime.now(UTC)),
        )
    )


def revoke(db: DbSession, token: str) -> None:
    db.execute(delete(Session).where(Session.token_hash == _hash(token)))
    db.commit()


def revoke_all(db: DbSession, user_id: int) -> None:
    db.execute(delete(Session).where(Session.user_id == user_id))
