import base64
import hashlib
import hmac
import json
from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.config import get_settings
from app.models import (
    AIUsage,
    Manifesto,
    MealType,
    Pillar,
    User,
    WhatsAppMessage,
)
from app.services import (
    agent,
    ask_tools,
    body,
    money,
    tasks,
    whatsapp,
    whatsapp_chat,
    wishes,
)
from tests.test_pace import BUDGETS, setup, spend

URL = "http://testserver/api/whatsapp/webhook"
TOKEN = "twilio-test-token"
EVA = "+972501234567"
NOA = "+972529876543"


@pytest.fixture(autouse=True)
def twilio(monkeypatch: pytest.MonkeyPatch) -> Iterator[list[tuple[str, str]]]:
    settings = get_settings()
    monkeypatch.setattr(settings, "twilio_account_sid", "AC-test")
    monkeypatch.setattr(settings, "twilio_auth_token", TOKEN)
    monkeypatch.setattr(settings, "twilio_whatsapp_from", "whatsapp:+14155238886")
    sent: list[tuple[str, str]] = []
    monkeypatch.setattr(whatsapp, "send_text", lambda to, text: sent.append((to, text)) or True)
    whatsapp_chat.reset_strangers()
    yield sent
    whatsapp_chat.reset_strangers()


def sign(params: dict[str, str], url: str = URL, token: str = TOKEN) -> str:
    payload = url + "".join(k + params[k] for k in sorted(params))
    return base64.b64encode(
        hmac.new(token.encode(), payload.encode(), hashlib.sha1).digest()
    ).decode()


_sid = iter(range(1, 10_000))


def message(client: TestClient, sender: str, text: str, *, sid: str | None = None) -> Any:
    params = {
        "From": f"whatsapp:{sender}",
        "To": "whatsapp:+14155238886",
        "Body": text,
        "MessageSid": sid or f"SM{next(_sid):032d}",
        "NumMedia": "0",
    }
    return client.post(URL, data=params, headers={"X-Twilio-Signature": sign(params)})


def link(db: Any, user: User, number: str = EVA) -> None:
    code = whatsapp_chat.new_code(db, user)
    assert whatsapp_chat.link_with_code(db, number, code.code) is not None


# The webhook


def test_a_bad_signature_is_rejected(client: TestClient, twilio: list) -> None:
    params = {"From": f"whatsapp:{EVA}", "Body": "hi", "MessageSid": "SM1"}
    assert client.post(URL, data=params).status_code == 403  # no signature
    forged = {"X-Twilio-Signature": sign(params, token="someone-else")}
    assert client.post(URL, data=params, headers=forged).status_code == 403
    # Signed, then changed on the way: the body no longer matches.
    good = sign(params)
    tampered = params | {"Body": "something else"}
    assert client.post(URL, data=tampered, headers={"X-Twilio-Signature": good}).status_code == 403
    assert twilio == []

    ok = client.post(URL, data=params, headers={"X-Twilio-Signature": good})
    assert ok.status_code == 200 and "<Response>" in ok.text


def test_the_signature_uses_the_public_https_url(client: TestClient) -> None:
    params = {"From": f"whatsapp:{EVA}", "Body": "hi", "MessageSid": "SM2"}
    public = "https://vie.up.railway.app/api/whatsapp/webhook"
    headers = {
        "X-Twilio-Signature": sign(params, url=public),
        "X-Forwarded-Proto": "https",
        "Host": "vie.up.railway.app",
    }
    assert client.post(URL, data=params, headers=headers).status_code == 200


def test_without_an_auth_token_nothing_is_accepted(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    params = {"From": f"whatsapp:{EVA}", "Body": "hi", "MessageSid": "SM3"}
    signature = sign(params, token="")
    monkeypatch.setattr(get_settings(), "twilio_auth_token", "")
    assert (
        client.post(URL, data=params, headers={"X-Twilio-Signature": signature}).status_code == 403
    )


# Unlinked numbers


def test_an_unlinked_number_gets_one_short_reply(
    client: TestClient, db: Any, twilio: list, monkeypatch: pytest.MonkeyPatch
) -> None:
    setup(db)
    called: list[Any] = []
    monkeypatch.setattr(agent, "converse", lambda *a, **k: called.append(1))
    message(client, NOA, "how much did I spend this week?")
    message(client, NOA, "hello??")
    assert twilio == [(NOA, whatsapp_chat.NOT_ON_LIST)]
    assert called == []
    assert db.scalar(select(func.count()).select_from(WhatsAppMessage)) == 0


def test_an_inactive_users_number_is_not_on_the_list(
    client: TestClient, db: Any, twilio: list
) -> None:
    eva, _ = setup(db)
    link(db, eva)
    eva.is_active = False
    db.commit()
    message(client, EVA, "how am I doing?")
    assert twilio == [(EVA, whatsapp_chat.NOT_ON_LIST)]


# Linking with a code


def test_connect_with_a_code(client: TestClient, db: Any, twilio: list) -> None:
    eva, headers = setup(db)
    assert client.get("/api/whatsapp", headers=headers).json() == {
        "available": True,
        "connected": False,
        "number": None,
        "vie_number": "+14155238886",
    }
    got = client.post("/api/whatsapp/code", headers=headers).json()
    code = got["code"]
    assert len(code) == 6 and got["link"] == f"https://wa.me/14155238886?text={code}"
    db.refresh(eva)
    assert eva.whatsapp_code_hash != code  # only the hash is kept

    message(client, EVA, f" {code.lower()} ")  # typed loosely still works
    assert twilio == [(EVA, whatsapp_chat.LINKED.format(name="Eva"))]
    status = client.get("/api/whatsapp", headers=headers).json()
    assert status["connected"] and status["number"] == EVA

    # The code is used up: a stranger sending it later gets nowhere.
    message(client, NOA, code)
    assert twilio[-1] == (NOA, whatsapp_chat.NOT_ON_LIST)
    assert client.delete("/api/whatsapp", headers=headers).status_code == 204
    assert client.get("/api/whatsapp", headers=headers).json()["connected"] is False


def test_a_code_expires_after_ten_minutes(db: Any) -> None:
    eva, _ = setup(db)
    now = datetime(2026, 11, 22, 10, 0, tzinfo=UTC)
    code = whatsapp_chat.new_code(db, eva, now)
    late = now + timedelta(minutes=10, seconds=1)
    assert whatsapp_chat.link_with_code(db, EVA, code.code, late) is None
    assert whatsapp_chat.link_with_code(db, EVA, code.code, now + timedelta(minutes=9)) == eva


def test_a_new_code_replaces_the_old_one(db: Any) -> None:
    eva, _ = setup(db)
    old = whatsapp_chat.new_code(db, eva)
    new = whatsapp_chat.new_code(db, eva)
    assert whatsapp_chat.link_with_code(db, EVA, old.code) is None
    assert whatsapp_chat.link_with_code(db, EVA, new.code) == eva


def test_a_number_belongs_to_one_user(db: Any) -> None:
    eva, _ = setup(db)
    noa, _ = setup(db, "noa@example.com")
    link(db, eva, EVA)
    link(db, noa, EVA)  # Noa links the same phone: it's hers now
    db.refresh(eva)
    assert eva.whatsapp_number is None and noa.whatsapp_number == EVA
    assert whatsapp_chat.user_for(db, EVA) == noa


def test_guessing_codes_stops_after_a_few_tries(db: Any, client: TestClient, twilio: list) -> None:
    eva, _ = setup(db)
    for _ in range(whatsapp_chat.STRANGER_MAX_ATTEMPTS):
        message(client, NOA, "AAAAAA")
    code = whatsapp_chat.new_code(db, eva)
    message(client, NOA, code.code)  # even the right code: too many tries this hour
    db.refresh(eva)
    assert eva.whatsapp_number is None
    assert twilio == [(NOA, whatsapp_chat.NOT_ON_LIST)]


# Answering


def tool_use(name: str, **args: Any) -> Any:
    return SimpleNamespace(type="tool_use", id=f"tool-{name}", name=name, input=args)


def text(value: str) -> Any:
    return SimpleNamespace(type="text", text=value)


class FakeClaude:
    """Plays back turns: each item is the content of one response."""

    def __init__(self, *turns: list[Any]) -> None:
        self.turns = list(turns)
        self.requests: list[list[dict[str, Any]]] = []

    def __call__(self, model: str, system: str, messages: list, tools: list, max_tokens: int):
        self.requests.append(list(messages))
        content = self.turns.pop(0)
        stop = "tool_use" if any(b.type == "tool_use" for b in content) else "end_turn"
        return agent.Turn(content, stop, 900, 40)


@pytest.fixture
def claude(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setattr(get_settings(), "anthropic_api_key", "test")
    # Single calls (sorting an expense) never reach the network here; only the fake below talks.
    monkeypatch.setattr(agent, "ask", lambda *a, **k: None)
    yield


def test_a_question_is_answered_from_the_tools(
    client: TestClient, db: Any, twilio: list, claude: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    eva, _ = setup(db, budgets=BUDGETS)
    link(db, eva)
    spend(db, eva, "wolt 120", datetime.now(UTC))
    fake = FakeClaude(
        [tool_use("money_summary", period="today")],
        [text("You spent ₪120 today.")],
        [tool_use("money_summary", period="last_month")],
        [text("Nothing from last month yet.")],
    )
    monkeypatch.setattr(agent, "_send_turn", fake)

    message(client, EVA, "how much today?")
    assert twilio == [(EVA, "You spent ₪120 today.")]
    result = fake.requests[1][-1]["content"][0]
    assert result["tool_use_id"] == "tool-money_summary" and not result["is_error"]
    assert json.loads(result["content"])["spent_today"] == "₪120"

    # A follow-up carries the conversation so far.
    message(client, EVA, "and last month?")
    follow_up = fake.requests[2]
    assert [m["role"] for m in follow_up] == ["user", "assistant", "user"]
    assert follow_up[0]["content"] == "how much today?"
    assert follow_up[1]["content"] == "You spent ₪120 today."
    assert twilio[-1] == (EVA, "Nothing from last month yet.")
    # Every round counts toward the daily limit.
    assert db.scalar(select(AIUsage.calls).where(AIUsage.user_id == eva.id)) == 4


def test_a_retried_webhook_is_answered_once(
    client: TestClient, db: Any, twilio: list, claude: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    eva, _ = setup(db)
    link(db, eva)
    monkeypatch.setattr(agent, "_send_turn", FakeClaude([text("Once.")], [text("Twice.")]))
    message(client, EVA, "hi", sid="SM-same")
    message(client, EVA, "hi", sid="SM-same")
    assert twilio == [(EVA, "Once.")]


def test_only_the_last_messages_are_kept(
    db: Any, claude: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    eva, _ = setup(db)
    link(db, eva)
    monkeypatch.setattr(agent, "_send_turn", FakeClaude(*[[text(f"a{i}")] for i in range(8)]))
    for i in range(8):
        whatsapp_chat.handle(db, whatsapp.Incoming(EVA, f"q{i}", f"SM-keep-{i}"))
    kept = db.scalars(select(WhatsAppMessage.text).order_by(WhatsAppMessage.id)).all()
    assert len(kept) == whatsapp_chat.KEEP_MESSAGES and kept[-1] == "a7"


def test_at_the_daily_limit_the_answer_is_a_template(
    client: TestClient, db: Any, twilio: list, claude: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    eva, _ = setup(db)
    link(db, eva)
    monkeypatch.setattr(get_settings(), "daily_ai_call_limit", 3)
    db.add(AIUsage(user_id=eva.id, date=money.local_today(eva), calls=3))
    db.commit()
    fake = FakeClaude([text("should not be asked")])
    monkeypatch.setattr(agent, "_send_turn", fake)
    message(client, EVA, "how much this week?")
    assert twilio == [(EVA, whatsapp_chat.LIMIT_REACHED)]
    assert fake.requests == []


def test_the_limit_reached_mid_answer_is_a_template(
    db: Any, twilio: list, claude: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    eva, _ = setup(db)
    link(db, eva)
    monkeypatch.setattr(get_settings(), "daily_ai_call_limit", 2)
    endless = FakeClaude(*[[tool_use("wishes")] for _ in range(5)])
    monkeypatch.setattr(agent, "_send_turn", endless)
    whatsapp_chat.handle(db, whatsapp.Incoming(EVA, "wishes?", "SM-mid"))
    assert len(endless.requests) == 2
    assert twilio == [(EVA, whatsapp_chat.LIMIT_REACHED)]


def test_when_claude_fails_the_answer_is_a_template(
    db: Any, twilio: list, claude: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    eva, _ = setup(db)
    link(db, eva)

    def broken(*args: Any) -> Any:
        raise agent.anthropic.APIConnectionError(request=None)  # type: ignore[arg-type]

    monkeypatch.setattr(agent, "_send_turn", broken)
    whatsapp_chat.handle(db, whatsapp.Incoming(EVA, "hi", "SM-broken"))
    assert twilio == [(EVA, whatsapp_chat.FAILED)]


def test_without_a_claude_key_the_answer_is_a_template(db: Any, twilio: list) -> None:
    eva, _ = setup(db)
    link(db, eva)
    whatsapp_chat.handle(db, whatsapp.Incoming(EVA, "hi", "SM-nokey"))
    assert twilio == [(EVA, whatsapp_chat.FAILED)]


def test_a_bad_tool_argument_goes_back_to_claude(
    db: Any, twilio: list, claude: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    eva, _ = setup(db)
    link(db, eva)
    fake = FakeClaude(
        [tool_use("list_expenses", **{"from": "yesterday", "to": "x"})], [text("Ok.")]
    )
    monkeypatch.setattr(agent, "_send_turn", fake)
    whatsapp_chat.handle(db, whatsapp.Incoming(EVA, "what did I buy?", "SM-bad"))
    result = fake.requests[1][-1]["content"][0]
    assert result["is_error"] and "date like" in result["content"]
    assert twilio == [(EVA, "Ok.")]


# Every tool is scoped to the linked user


def _fill(db: Any, user: User, word: str) -> None:
    """Data whose names all contain `word`, so another user's view can be checked for it."""
    now = datetime.now(UTC)
    spend(db, user, f"{word} shop 50", now)
    money.create_category(db, user, f"{word} fund", 10000)
    body.log_workout(
        db, user, day=money.local_today(user), workout_type=f"{word} run", duration_min=30
    )
    body.add_meal(
        db, user, f"{word} salad", meal_type=MealType.lunch, eaten_at=now - timedelta(minutes=5)
    )
    tasks.add(db, user, f"{word} errand")
    wishes.add(db, user, f"{word} lamp", 45000)
    db.add(Manifesto(user_id=user.id, text=f"{word} manifesto", version=1))
    db.add(
        Pillar(
            user_id=user.id,
            date=money.local_today(user),
            name="Money",
            today_line=f"{word} line",
            manifesto_version=1,
        )
    )
    db.commit()


def test_no_tool_shows_another_users_data(db: Any) -> None:
    eva, _ = setup(db, budgets=BUDGETS)
    noa, _ = setup(db, "noa@example.com")
    _fill(db, eva, "Evaword")
    _fill(db, noa, "Noaword")
    today = money.local_today(eva).isoformat()
    month_ago = (money.local_today(eva) - timedelta(days=30)).isoformat()
    calls = [
        ("money_summary", {"period": "today"}),
        ("money_summary", {"period": "week"}),
        ("money_summary", {"period": "month"}),
        ("money_summary", {"period": "last_month"}),
        ("list_expenses", {"from": month_ago, "to": today}),
        ("list_expenses", {"from": month_ago, "to": today, "search": "word"}),
        ("workouts", {"from": month_ago, "to": today}),
        ("meals", {"date": today}),
        ("calendar", {"date": today}),
        ("tasks", {}),
        ("wishes", {}),
        ("pillars_today", {}),
    ]
    assert {name for name, _ in calls} == {t["name"] for t in ask_tools.TOOLS}
    for name, args in calls:
        for user, mine, theirs in ((noa, "Noaword", "Evaword"), (eva, "Evaword", "Noaword")):
            out = ask_tools.run(db, user, name, args)
            assert theirs not in out, (name, user.email)
            if name not in ("calendar", "money_summary"):
                assert mine in out, (name, user.email)

    # Naming another user's category or list finds nothing.
    with pytest.raises(ask_tools.Invalid):
        ask_tools.run(db, noa, "money_summary", {"period": "month", "category": "Evaword fund"})
    with pytest.raises(ask_tools.Invalid):
        ask_tools.run(
            db, noa, "list_expenses", {"from": month_ago, "to": today, "category": "Evaword fund"}
        )
    eva_list = tasks.lists(db, eva)[0]
    eva_list.name = "Evaword list"
    db.commit()
    with pytest.raises(ask_tools.Invalid):
        ask_tools.run(db, noa, "tasks", {"list": "Evaword list"})


def test_the_linked_number_decides_whose_data_answers(
    client: TestClient, db: Any, twilio: list, claude: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    eva, _ = setup(db, budgets=BUDGETS)
    noa, _ = setup(db, "noa@example.com")
    _fill(db, eva, "Evaword")
    link(db, noa, NOA)
    fake = FakeClaude([tool_use("wishes")], [text("Done.")])
    monkeypatch.setattr(agent, "_send_turn", fake)
    message(client, NOA, "what's on my wish list?")
    assert "Evaword" not in fake.requests[1][-1]["content"][0]["content"]
    assert db.scalar(select(AIUsage.user_id)) == noa.id


def test_meal_numbers_only_when_tracking_calories(db: Any) -> None:
    eva, _ = setup(db)
    meal = body.add_meal(
        db, eva, "rice", meal_type=MealType.lunch, eaten_at=datetime.now(UTC) - timedelta(minutes=5)
    )
    meal.calories = 600
    db.commit()
    today = money.local_today(eva).isoformat()
    out = json.loads(ask_tools.run(db, eva, "meals", {"date": today}))
    assert "kcal" not in out["meals"][0] and "kcal_eaten" not in out
    eva.settings.track_calories = True
    db.commit()
    out = json.loads(ask_tools.run(db, eva, "meals", {"date": today}))
    assert out["meals"][0]["kcal"] == 600 and out["kcal_eaten"] == 600


def test_money_numbers_come_formatted(db: Any) -> None:
    eva, _ = setup(db, budgets=BUDGETS)
    e = spend(db, eva, "wolt 1200", datetime.now(UTC))
    e.category_id = next(c.id for c in money.list_categories(db, eva) if c.name == "Eating out")
    db.commit()
    out = json.loads(
        ask_tools.run(db, eva, "money_summary", {"period": "month", "category": "eating"})
    )
    assert out["month_budget"] == "₪2,850"
    assert [c["category"] for c in out["categories"]] == ["Eating out"]
    assert out["categories"][0]["spent_this_month"] == "₪1,200"
    out = json.loads(
        ask_tools.run(
            db, eva, "list_expenses", {"from": "2026-01-01", "to": date.today().isoformat()}
        )
    )
    assert out["count"] == 1 and out["total"] == "₪1,200"
