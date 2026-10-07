"""Google sign-in: the allowlist check and storing the Calendar refresh token."""

import logging
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Literal

from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app.models import OAuthToken, User
from app.services import crypto, users

logger = logging.getLogger(__name__)

# calendar.readonly lists the user's calendars and reads them; calendar.events lets Vie add and
# edit events (milestone 8b).
GOOGLE_SCOPES = (
    "openid email profile https://www.googleapis.com/auth/calendar.readonly "
    "https://www.googleapis.com/auth/calendar.events"
)


@dataclass
class LoginResult:
    outcome: Literal["ok", "not_invited", "needs_consent", "unverified_email"]
    user: User | None = None
    email: str | None = None


def complete_login(db: DbSession, token: dict[str, Any]) -> LoginResult:
    """Decide what a finished Google OAuth exchange means. Creates no users."""
    info = token.get("userinfo") or {}
    email = info.get("email")
    if not email or not info.get("email_verified"):
        return LoginResult("unverified_email")

    user = users.get_by_email(db, email)
    if user is None or not user.is_active:
        logger.info("Rejected sign-in for an address not on the allowlist")
        return LoginResult("not_invited", email=users.normalize_email(email))

    stored = db.scalar(
        select(OAuthToken).where(OAuthToken.user_id == user.id, OAuthToken.provider == "google")
    )
    refresh_token = token.get("refresh_token")
    if refresh_token:
        if stored is None:
            stored = OAuthToken(user_id=user.id, provider="google")
            db.add(stored)
        stored.encrypted_refresh_token = crypto.encrypt(refresh_token)
        stored.scopes = token.get("scope", "")
        expires_at = token.get("expires_at")
        stored.expires_at = datetime.fromtimestamp(expires_at, UTC) if expires_at else None
    elif stored is None:
        # Google only sends a refresh token on a consent screen. Ask once more with consent.
        return LoginResult("needs_consent", user=user)

    if user.name == "" and info.get("name"):
        user.name = info["name"]
    db.commit()
    logger.info("User %s signed in", user.id)
    return LoginResult("ok", user=user)
