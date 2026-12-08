from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.models import Insight, Notification, NotificationType, OAuthToken, User
from app.services import agent, crypto, mail
from tests.conftest import make_user

IL = ZoneInfo("Asia/Jerusalem")
MORNING = datetime(2026, 11, 23, 8, 10, tzinfo=IL).astimezone(UTC)

INBOX = [
    mail.Message("m1", "Bank Leumi", "Your statement", "Statement ready", MORNING),
    mail.Message("m2", "Noa", "Saturday?", "Are we still on for Saturday?", MORNING),
    mail.Message("m3", "Shop", "Sale!", "50% off", MORNING),
]


def connect(db: Any, user: User, gmail: bool = True) -> None:
    scopes = "openid email https://www.googleapis.com/auth/calendar.readonly"
    db.add(
        OAuthToken(
            user_id=user.id,
            provider="google",
            encrypted_refresh_token=crypto.encrypt("refresh"),
            scopes=scopes + (f" {mail.SCOPE}" if gmail else ""),
        )
    )
    db.commit()


class Claude:
    def __init__(self) -> None:
        self.calls: list[str] = []

    def __call__(self, db: Any, user: User, job: str, **kw: Any) -> dict[str, Any]:
        self.calls.append(kw["content"])
        return {
            "headline": "Noa is waiting on Saturday plans.",
            "items": [
                {
                    "index": 1,
                    "why": "Asks if Saturday is on",
                    "needs_you": True,
                    "due": None,
                    "amount_agorot": None,
                },
                {
                    "index": 0,
                    "why": "Statement, ₪340 due",
                    "needs_you": False,
                    "due": "2026-11-26",
                    "amount_agorot": 34000,
                },
                {
                    "index": 9,
                    "why": "made up",
                    "needs_you": True,
                    "due": None,
                    "amount_agorot": None,
                },
            ],
        }


@pytest.fixture
def claude(monkeypatch: pytest.MonkeyPatch) -> Claude:
    fake = Claude()
    monkeypatch.setattr(agent, "ask_json", fake)
    return fake


@pytest.fixture
def inbox(monkeypatch: pytest.MonkeyPatch) -> list[mail.Message]:
    messages = list(INBOX)
    monkeypatch.setattr(mail, "fetch", lambda db, user, since: list(messages))
    return messages


def test_summary_keeps_only_real_emails_and_caches(db: Any, claude: Claude, inbox: Any) -> None:
    user, _ = make_user(db, "eva@example.com")
    connect(db, user)
    summary = mail.refresh(db, user, MORNING)
    assert summary is not None
    assert summary.headline == "Noa is waiting on Saturday plans."
    # Sender and subject come from Gmail; an index Claude made up is dropped.
    assert [(i["sender"], i["subject"], i["amount"]) for i in summary.items] == [
        ("Noa", "Saturday?", None),
        ("Bank Leumi", "Your statement", "₪340"),
    ]
    # Fresh for half an hour; after that, the same mail isn't sent to Claude again.
    mail.refresh(db, user, MORNING + timedelta(minutes=5))
    mail.refresh(db, user, MORNING + timedelta(hours=1))
    assert len(claude.calls) == 1
    inbox.append(mail.Message("m4", "Dana", "Hi", "Hello", MORNING))
    mail.refresh(db, user, MORNING + timedelta(hours=2))
    assert len(claude.calls) == 2
    # Only the summary is stored, never snippets.
    row = db.scalar(select(Insight).where(Insight.kind == mail.KIND))
    assert "snippet" not in str(row.data) and "Are we still on" not in str(row.data)


def test_not_connected_without_the_gmail_scope(db: Any, claude: Claude, inbox: Any) -> None:
    user, _ = make_user(db, "eva@example.com")
    connect(db, user, gmail=False)
    assert not mail.is_connected(db, user)


def test_morning_notification_once_at_eight(db: Any, claude: Claude, inbox: Any) -> None:
    user, _ = make_user(db, "eva@example.com")
    other, _ = make_user(db, "noa@example.com")
    connect(db, user)
    assert mail.run(db, MORNING - timedelta(hours=1)) == 0
    assert mail.run(db, MORNING) == 1
    assert mail.run(db, MORNING + timedelta(minutes=20)) == 0
    sent = db.scalars(select(Notification)).all()
    assert [(n.user_id, n.type, n.title) for n in sent] == [
        (user.id, NotificationType.mail_summary, "Your mail: 1 needs you")
    ]


def test_mail_endpoint_is_per_user(client: TestClient, db: Any, claude: Claude, inbox: Any) -> None:
    user, headers = make_user(db, "eva@example.com")
    _, other_headers = make_user(db, "noa@example.com")
    connect(db, user)
    mine = client.get("/api/mail", headers=headers).json()
    assert mine["connected"] and len(mine["items"]) == 2
    theirs = client.get("/api/mail", headers=other_headers).json()
    assert theirs == {"connected": False, "headline": None, "items": [], "checked_at": None}


def test_connect_gmail_asks_google_for_the_scope(client: TestClient, google: Any) -> None:
    client.get("/api/auth/login?gmail=true", follow_redirects=False)
    assert mail.SCOPE in google.last_kwargs["scope"]
