from functools import lru_cache
from typing import Any, Protocol

from authlib.integrations.starlette_client import OAuth
from starlette.requests import Request
from starlette.responses import Response

from app.config import get_settings
from app.services.google_auth import GOOGLE_SCOPES


class GoogleClient(Protocol):
    async def authorize_redirect(
        self, request: Request, redirect_uri: str, **kwargs: Any
    ) -> Response: ...

    async def authorize_access_token(self, request: Request) -> dict[str, Any]: ...


@lru_cache
def get_google() -> GoogleClient:
    settings = get_settings()
    oauth = OAuth()
    oauth.register(
        name="google",
        client_id=settings.google_client_id,
        client_secret=settings.google_client_secret,
        server_metadata_url="https://accounts.google.com/.well-known/openid-configuration",
        client_kwargs={"scope": GOOGLE_SCOPES},
    )
    return oauth.google  # type: ignore[no-any-return]
