from typing import Annotated

from fastapi import Depends, HTTPException, Request, status

from app.db import DbSession
from app.models import User
from app.services import demo_limits, sessions


def bearer_token(request: Request) -> str | None:
    scheme, _, token = request.headers.get("Authorization", "").partition(" ")
    return token if scheme.lower() == "bearer" and token else None


def get_current_user(request: Request, db: DbSession) -> User:
    """Every user-scoped endpoint depends on this. Queries filter by the user it returns."""
    token = bearer_token(request)
    user = sessions.user_for_token(db, token) if token else None
    if user is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Please sign in.")
    if user.is_demo and request.method not in ("GET", "HEAD") and not demo_limits.may_change(user):
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS, "That's a lot of changes for one demo. Start again."
        )
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


def not_in_demo(user: CurrentUser) -> None:
    """For endpoints that would tie a demo account to someone's real phone or device."""
    if user.is_demo:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "This is off in the demo.")
