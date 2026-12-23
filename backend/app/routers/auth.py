import logging
from typing import Annotated
from urllib.parse import urlencode

from authlib.integrations.base_client import OAuthError
from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.responses import RedirectResponse

from app.config import get_settings
from app.db import DbSession
from app.deps import bearer_token
from app.oauth import GoogleClient, get_google
from app.schemas.demo import DemoIn, DemoOut
from app.services import demo, mail, sessions
from app.services.google_auth import GOOGLE_SCOPES, complete_login

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/auth", tags=["auth"])

Google = Annotated[GoogleClient, Depends(get_google)]


def _to_frontend(path: str, **fragment: str) -> RedirectResponse:
    # Results travel in the URL fragment, which browsers never send to any server.
    url = get_settings().frontend_url + path
    if fragment:
        url += "#" + urlencode(fragment)
    return RedirectResponse(url, status_code=status.HTTP_302_FOUND)


@router.get("/login")
async def login(
    request: Request, google: Google, consent: bool = False, gmail: bool = False
) -> Response:
    """`gmail=true` also asks for read-only Gmail ("Connect Gmail"). Scopes granted earlier are
    kept either way (include_granted_scopes)."""
    settings = get_settings()
    if not settings.google_configured:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Google sign-in isn't set up yet.")
    extra = {"scope": f"{GOOGLE_SCOPES} {mail.SCOPE}"} if gmail else {}
    return await google.authorize_redirect(
        request,
        settings.oauth_redirect_url,
        access_type="offline",
        include_granted_scopes="true",
        prompt="consent select_account" if consent or gmail else "select_account",
        **extra,
    )


@router.get("/callback")
async def callback(request: Request, db: DbSession, google: Google) -> Response:
    try:
        token = await google.authorize_access_token(request)
    except OAuthError as exc:
        logger.info("Google sign-in did not complete: %s", exc.error)
        return _to_frontend("/login", error="cancelled")

    result = complete_login(db, token)
    if result.outcome == "not_invited":
        return _to_frontend("/not-invited", email=result.email or "")
    if result.outcome == "unverified_email":
        return _to_frontend("/login", error="unverified")
    if result.outcome == "needs_consent":
        return RedirectResponse("/api/auth/login?consent=true", status_code=status.HTTP_302_FOUND)

    assert result.user is not None
    session_token = sessions.create(db, result.user, request.headers.get("User-Agent"))
    return _to_frontend("/auth", token=session_token)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(request: Request, db: DbSession) -> None:
    token = bearer_token(request)
    if not token:
        return
    user = sessions.user_for_token(db, token)
    if user is not None and user.is_demo:
        demo.remove(db, user)  # leaving the demo deletes it
    else:
        sessions.revoke(db, token)


@router.post("/demo", response_model=DemoOut, status_code=status.HTTP_201_CREATED)
def start_demo(body: DemoIn, request: Request, db: DbSession) -> DemoOut:
    """A private demo account with made-up data. No sign-in, no Google, no Claude."""
    # Railway's proxy sets X-Real-IP itself, so a visitor can't choose it.
    fallback = request.client.host if request.client else "unknown"
    try:
        user = demo.start(db, request.headers.get("X-Real-IP", fallback), body.timezone)
    except demo.Unavailable as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc)) from exc
    except demo.TooMany as exc:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, str(exc)) from exc
    assert user.demo_expires_at is not None
    return DemoOut(token=sessions.create(db, user), expires_at=user.demo_expires_at)
