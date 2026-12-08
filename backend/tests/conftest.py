import os

os.environ["DATABASE_URL"] = os.environ.get(
    "TEST_DATABASE_URL", "postgresql://postgres@localhost:55432/vie_test"
)
os.environ["FRONTEND_URL"] = "http://frontend.test"
os.environ["GOOGLE_CLIENT_ID"] = "test-client"
os.environ["GOOGLE_CLIENT_SECRET"] = "test-secret"
os.environ.pop("RAILWAY_ENVIRONMENT", None)
# Tests never call the real Claude; test_agent.py swaps in a fake.
os.environ["ANTHROPIC_API_KEY"] = ""
os.environ["SCHEDULER_ENABLED"] = "false"
os.environ["VAPID_PUBLIC_KEY"] = ""
os.environ["VAPID_PRIVATE_KEY"] = ""

from collections.abc import Iterator  # noqa: E402
from typing import Any  # noqa: E402

import pytest  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402
from starlette.requests import Request  # noqa: E402
from starlette.responses import RedirectResponse, Response  # noqa: E402

from alembic import command  # noqa: E402
from app.db import Base, SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.models import User  # noqa: E402
from app.oauth import get_google  # noqa: E402
from app.services import sessions, users  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def migrated_database() -> None:
    with engine.begin() as conn:
        conn.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public"))
    command.upgrade(Config("alembic.ini"), "head")


@pytest.fixture(autouse=True)
def clean_tables() -> Iterator[None]:
    yield
    names = ", ".join(t.name for t in Base.metadata.sorted_tables)
    with engine.begin() as conn:
        conn.execute(text(f"TRUNCATE {names} RESTART IDENTITY CASCADE"))


@pytest.fixture
def db() -> Iterator[Any]:
    with SessionLocal() as session:
        yield session


class FakeGoogle:
    """Stands in for Google: returns whatever token the test sets."""

    def __init__(self) -> None:
        self.token: dict[str, Any] = {}
        self.last_prompt: str | None = None
        self.last_kwargs: dict[str, Any] = {}

    async def authorize_redirect(self, request: Request, redirect_uri: str, **kw: Any) -> Response:
        self.last_prompt = kw.get("prompt")
        self.last_kwargs = kw
        return RedirectResponse("https://accounts.google.test/auth", status_code=302)

    async def authorize_access_token(self, request: Request) -> dict[str, Any]:
        return self.token


@pytest.fixture
def google() -> Iterator[FakeGoogle]:
    fake = FakeGoogle()
    app.dependency_overrides[get_google] = lambda: fake
    yield fake
    app.dependency_overrides.pop(get_google, None)


@pytest.fixture
def client() -> TestClient:
    return TestClient(app, follow_redirects=False)


def google_token(email: str, refresh_token: str | None = "refresh-123") -> dict[str, Any]:
    token: dict[str, Any] = {
        "access_token": "access",
        "scope": "openid email profile https://www.googleapis.com/auth/calendar.readonly",
        "expires_at": 2_000_000_000,
        "userinfo": {"email": email, "email_verified": True, "name": "From Google"},
    }
    if refresh_token:
        token["refresh_token"] = refresh_token
    return token


def make_user(db: Any, email: str, name: str = "Test") -> tuple[User, dict[str, str]]:
    """Create a user plus a signed-in session; returns the auth headers for it."""
    user = users.create_user(db, email, name)
    token = sessions.create(db, user)
    return user, {"Authorization": f"Bearer {token}"}
