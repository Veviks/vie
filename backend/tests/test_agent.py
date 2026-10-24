import json
from collections.abc import Iterator
from typing import Any

import anthropic
import httpx2
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.config import get_settings
from app.models import AIUsage, MoneyHarshness, User
from app.services import agent, money, user_settings
from tests.conftest import make_user


class FakeClaude:
    """Records what Vie asks Claude and answers from a queue."""

    def __init__(self) -> None:
        self.replies: list[agent.Reply | Exception] = []
        self.calls: list[dict[str, Any]] = []

    def json(self, **data: Any) -> None:
        self.replies.append(agent.Reply(json.dumps(data), "end_turn", 300, 40))

    def text(self, text: str, stop_reason: str = "end_turn") -> None:
        self.replies.append(agent.Reply(text, stop_reason, 400, 60))

    def send(
        self, model: str, system: str, content: str, max_tokens: int, schema: Any
    ) -> agent.Reply:
        self.calls.append({"model": model, "system": system, "content": content, "schema": schema})
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply


@pytest.fixture
def claude(monkeypatch: pytest.MonkeyPatch) -> Iterator[FakeClaude]:
    fake = FakeClaude()
    monkeypatch.setattr(agent, "_send", fake.send)
    monkeypatch.setattr(get_settings(), "anthropic_api_key", "test-key")
    yield fake


def setup_user(db: Any, email: str = "eva@example.com") -> tuple[User, dict[str, str]]:
    user, headers = make_user(db, email, "Eva")
    money.seed_default_categories(db, user)
    return user, headers


def log(client: TestClient, headers: dict[str, str], text: str) -> dict[str, Any]:
    return client.post("/api/expenses/quick", headers=headers, json={"text": text}).json()


def test_claude_sorts_what_rules_and_names_cant(
    client: TestClient, db: Any, claude: FakeClaude
) -> None:
    _, headers = setup_user(db)
    claude.json(clean_name="Shufersal", category="Groceries", confidence=0.95)

    body = log(client, headers, "shufersal 54")

    assert (body["name"], body["category_name"], body["needs_review"]) == (
        "Shufersal",
        "Groceries",
        False,
    )
    sent = claude.calls[0]
    assert sent["model"] == "claude-sonnet-5-5"
    assert "Expense: shufersal" in sent["content"]
    # Claude sees the text, never the amount: code owns the numbers.
    assert "54" not in sent["content"]
    assert sent["schema"]["properties"]["category"]["enum"] == [*money.DEFAULT_CATEGORIES, "none"]


def test_low_confidence_gets_the_check_tag(client: TestClient, db: Any, claude: FakeClaude) -> None:
    _, headers = setup_user(db)
    claude.json(clean_name="Gift for Noa", category="Shopping", confidence=0.55)
    body = log(client, headers, "gift for noa 120")
    assert body["category_name"] == "Shopping"
    assert body["needs_review"] is True


def test_none_category_is_left_to_sort(client: TestClient, db: Any, claude: FakeClaude) -> None:
    _, headers = setup_user(db)
    claude.json(clean_name="Arnona", category="none", confidence=0.9)
    body = log(client, headers, "arnona 600")
    assert (body["name"], body["category_id"], body["needs_review"]) == ("Arnona", None, True)


def test_rules_are_applied_before_claude(client: TestClient, db: Any, claude: FakeClaude) -> None:
    _, headers = setup_user(db)
    claude.json(clean_name="Nail polish", category="Shopping", confidence=0.6)
    expense = log(client, headers, "nail polish 40")
    shopping = next(
        c["id"]
        for c in client.get("/api/categories", headers=headers).json()
        if c["name"] == "Shopping"
    )
    client.patch(
        f"/api/expenses/{expense['id']}",
        headers=headers,
        json={"category_id": shopping, "always_sort_here": True},
    )

    again = log(client, headers, "nail polish 35")
    assert again["category_name"] == "Shopping"
    assert len(claude.calls) == 1  # the rule answered; Claude wasn't asked again


def test_claude_errors_fall_back_to_name_matching(
    client: TestClient, db: Any, claude: FakeClaude
) -> None:
    _, headers = setup_user(db)
    request = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")
    claude.replies.append(anthropic.APIConnectionError(request=request))
    claude.text("", stop_reason="refusal")
    claude.text("not json at all")

    assert log(client, headers, "coffee 18")["category_name"] == "Coffee and cafés"
    assert log(client, headers, "coffee 20")["category_name"] == "Coffee and cafés"
    assert log(client, headers, "coffee 22")["category_name"] == "Coffee and cafés"


def test_daily_limit_stops_calls_and_counts_usage(
    client: TestClient, db: Any, claude: FakeClaude, monkeypatch: pytest.MonkeyPatch
) -> None:
    user, headers = setup_user(db)
    monkeypatch.setattr(get_settings(), "daily_ai_call_limit", 2)
    for _ in range(2):
        claude.json(clean_name="Shufersal", category="Groceries", confidence=0.95)

    log(client, headers, "shufersal 10")
    log(client, headers, "shufersal 11")
    third = log(client, headers, "shufersal 12")

    assert len(claude.calls) == 2
    assert third["needs_review"] is True  # no Claude, and the name doesn't match a category
    usage = db.scalar(select(AIUsage).where(AIUsage.user_id == user.id))
    assert (usage.calls, usage.input_tokens, usage.output_tokens) == (2, 600, 80)


def test_usage_is_counted_per_user(client: TestClient, db: Any, claude: FakeClaude) -> None:
    eva, eva_headers = setup_user(db)
    noa, noa_headers = setup_user(db, "noa@example.com")
    claude.json(clean_name="Shufersal", category="Groceries", confidence=0.95)
    claude.json(clean_name="Shufersal", category="Groceries", confidence=0.95)
    log(client, eva_headers, "shufersal 10")
    log(client, noa_headers, "shufersal 10")
    assert agent.calls_today(db, eva, money.local_today(eva)) == 1
    assert agent.calls_today(db, noa, money.local_today(noa)) == 1


def test_reaction_gets_computed_numbers_and_the_harshness(
    client: TestClient, db: Any, claude: FakeClaude
) -> None:
    user, headers = setup_user(db)
    user_settings.update_for_user(
        db, user, user_settings.SettingsUpdate(money_harshness=MoneyHarshness.brutal)
    )
    claude.json(clean_name="Coffee", category="Coffee and cafés", confidence=0.95)
    claude.json(clean_name="Wolt", category="Eating out", confidence=0.95)
    log(client, headers, "coffee 18")
    wolt = log(client, headers, "wolt 100")

    claude.text("₪100 on Wolt. ₪118 today. Close the app.")
    response = client.post(f"/api/expenses/{wolt['id']}/reaction", headers=headers).json()

    assert response == {"text": "₪100 on Wolt. ₪118 today. Close the app.", "source": "claude"}
    sent = claude.calls[-1]
    assert sent["model"] == "claude-opus-5-5"
    assert "Harshness: brutal" in sent["system"]
    assert "never about the person" in sent["system"]
    assert "Spent today, including this: ₪118 across 2 purchases" in sent["content"]
    assert "Spent on Eating out this month: ₪100" in sent["content"]


def test_reaction_falls_back_to_a_template(client: TestClient, db: Any) -> None:
    user, headers = setup_user(db)
    user_settings.update_for_user(
        db, user, user_settings.SettingsUpdate(money_harshness=MoneyHarshness.brutal)
    )
    expense = log(client, headers, "coffee 18")
    response = client.post(f"/api/expenses/{expense['id']}/reaction", headers=headers).json()
    assert response == {
        "text": "₪18 on coffee. ₪18 today. Nothing else today.",
        "source": "template",
    }


def test_reaction_for_another_users_expense_is_not_found(client: TestClient, db: Any) -> None:
    _, eva = setup_user(db)
    _, noa = setup_user(db, "noa@example.com")
    theirs = log(client, noa, "coffee 18")
    assert client.post(f"/api/expenses/{theirs['id']}/reaction", headers=eva).status_code == 404


def test_replies_must_be_english() -> None:
    from app.services.agent import looks_english

    assert looks_english("Coffee and a croissant at the café: ₪32 today. Nothing else.")
    assert not looks_english(
        "Đã 7:30 tối rồi, lần ghi cuối là từ 3:59 chiều, đừng để cơ thể chạy rỗng nữa"
    )
    assert not looks_english("זמן לאכול ארוחת ערב")
    assert looks_english("")
