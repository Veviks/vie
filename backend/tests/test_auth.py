from typing import Any
from urllib.parse import parse_qs, urlparse

from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.models import OAuthToken, Session, User
from app.services import crypto, users
from tests.conftest import FakeGoogle, google_token, make_user


def fragment(response: Any) -> dict[str, str]:
    return {k: v[0] for k, v in parse_qs(urlparse(response.headers["location"]).fragment).items()}


def test_login_redirects_to_google(client: TestClient, google: FakeGoogle) -> None:
    response = client.get("/api/auth/login")
    assert response.status_code == 302
    assert response.headers["location"].startswith("https://accounts.google.test")
    assert google.last_prompt == "select_account"


def test_invited_user_signs_in(client: TestClient, google: FakeGoogle, db: Any) -> None:
    users.create_user(db, "Eva@Example.com", "Eva", is_admin=True)
    google.token = google_token("eva@example.com")

    response = client.get("/api/auth/callback")

    assert response.status_code == 302
    assert response.headers["location"].startswith("http://frontend.test/auth#")
    token = fragment(response)["token"]
    me = client.get("/api/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200
    assert me.json() == {
        "id": 1,
        "email": "eva@example.com",
        "name": "Eva",
        "is_admin": True,
        "timezone": "Asia/Jerusalem",
        "needs_onboarding": True,
        "calendar_connected": True,
        "is_demo": False,
    }


def test_refresh_token_is_stored_encrypted(client: TestClient, google: FakeGoogle, db: Any) -> None:
    users.create_user(db, "eva@example.com", "Eva")
    google.token = google_token("eva@example.com", refresh_token="secret-refresh")
    client.get("/api/auth/callback")

    stored = db.scalar(select(OAuthToken))
    assert stored.encrypted_refresh_token != "secret-refresh"
    assert crypto.decrypt(stored.encrypted_refresh_token) == "secret-refresh"


def test_session_token_is_not_stored_in_plain_text(
    client: TestClient, google: FakeGoogle, db: Any
) -> None:
    users.create_user(db, "eva@example.com", "Eva")
    google.token = google_token("eva@example.com")
    token = fragment(client.get("/api/auth/callback"))["token"]
    assert db.scalar(select(Session.token_hash)) != token


def test_uninvited_email_is_rejected_and_nothing_is_created(
    client: TestClient, google: FakeGoogle, db: Any
) -> None:
    google.token = google_token("Stranger@Example.com")

    response = client.get("/api/auth/callback")

    assert response.headers["location"].startswith("http://frontend.test/not-invited#")
    assert fragment(response) == {"email": "stranger@example.com"}
    assert db.scalar(select(func.count()).select_from(User)) == 0
    assert db.scalar(select(func.count()).select_from(Session)) == 0
    assert db.scalar(select(func.count()).select_from(OAuthToken)) == 0


def test_disabled_user_is_rejected(client: TestClient, google: FakeGoogle, db: Any) -> None:
    users.create_user(db, "eva@example.com", "Eva")
    users.set_active(db, "eva@example.com", active=False)
    google.token = google_token("eva@example.com")
    assert "/not-invited#" in client.get("/api/auth/callback").headers["location"]


def test_unverified_google_email_is_rejected(
    client: TestClient, google: FakeGoogle, db: Any
) -> None:
    users.create_user(db, "eva@example.com", "Eva")
    google.token = google_token("eva@example.com")
    google.token["userinfo"]["email_verified"] = False
    response = client.get("/api/auth/callback")
    assert fragment(response) == {"error": "unverified"}


def test_missing_refresh_token_asks_for_consent_once(
    client: TestClient, google: FakeGoogle, db: Any
) -> None:
    users.create_user(db, "eva@example.com", "Eva")
    google.token = google_token("eva@example.com", refresh_token=None)

    response = client.get("/api/auth/callback")
    assert response.headers["location"] == "/api/auth/login?consent=true"

    client.get("/api/auth/login?consent=true")
    assert google.last_prompt == "consent select_account"

    # Once a refresh token is stored, later sign-ins without one go straight through.
    google.token = google_token("eva@example.com")
    client.get("/api/auth/callback")
    google.token = google_token("eva@example.com", refresh_token=None)
    assert "/auth#token=" in client.get("/api/auth/callback").headers["location"]


def test_requests_without_a_valid_token_are_rejected(client: TestClient, db: Any) -> None:
    assert client.get("/api/me").status_code == 401
    bad = client.get("/api/me", headers={"Authorization": "Bearer not-a-real-token"})
    assert bad.status_code == 401
    assert bad.json() == {"message": "Please sign in."}


def test_logout_ends_the_session(client: TestClient, db: Any) -> None:
    _, headers = make_user(db, "eva@example.com")
    assert client.post("/api/auth/logout", headers=headers).status_code == 204
    assert client.get("/api/me", headers=headers).status_code == 401


def test_disabling_a_user_signs_them_out_everywhere(client: TestClient, db: Any) -> None:
    _, headers = make_user(db, "eva@example.com")
    users.set_active(db, "eva@example.com", active=False)
    assert client.get("/api/me", headers=headers).status_code == 401
