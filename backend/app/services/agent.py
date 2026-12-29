"""Every Claude call goes through here: model per job, usage counting, daily limit, fallbacks.

Code computes, Claude writes. Callers pass in the numbers; Claude only phrases them.
Any failure (no key, limit reached, out of credits, refusal, network) returns None,
and the caller falls back to its own non-AI behavior.
"""

import json
import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from functools import lru_cache
from typing import Any, Literal

import anthropic
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session as DbSession

from app.config import get_settings
from app.models import AIUsage, User
from app.services import demo_answers

logger = logging.getLogger(__name__)

Job = Literal[
    "categorize",
    "reaction",
    "pillars",
    "reminder",
    "tip",
    "onboarding",
    "draft",
    "food",
    "food_photo",
    "food_alert",
    "food_insight",
    "money_insight",
    "ask",
    "mail",
    "tell",
    "year",
    "day",
]
# A user message: plain text, or content blocks (for example an image and a note).
Content = str | list[dict[str, Any]]

# Models that take output_config.effort and the server-side refusal fallback.
_EFFORT_MODELS = {"claude-opus-5-5", "claude-sonnet-5-5", "claude-fable-5-1", "claude-opus-5"}
_FALLBACK_MODELS = {"claude-opus-5-5", "claude-sonnet-5-5", "claude-fable-5-1", "claude-opus-5"}


# Jobs whose words go straight to the user, so they must be in English (the app's language).
# Not categorize (expense names keep the user's language), not food (dish names), and not ask
# (answers quote the user's own expense and task names, often in Hebrew; its prompt asks for
# English).
ENGLISH_ONLY = {
    "reaction",
    "reminder",
    "tip",
    "onboarding",
    "food_alert",
    "food_insight",
    "money_insight",
    "year",
    "day",
}

# Jobs the scheduler runs on its own. They stop at two thirds of the daily limit, so the rest
# is always there for what the user does (a photo, a meal, an expense).
BACKGROUND = {"pillars", "reminder", "tip", "food_alert", "food_insight", "mail", "day"}


def looks_english(text: str) -> bool:
    """Mostly plain Latin letters. A few accents (cafés) are fine; another script or a language
    written with many diacritics is not."""
    letters = [c for c in text if c.isalpha()]
    if not letters:
        return True
    other = sum(1 for c in letters if not c.isascii())
    return other / len(letters) <= 0.1


@dataclass(frozen=True)
class Reply:
    text: str
    stop_reason: str | None
    input_tokens: int
    output_tokens: int


@lru_cache
def _client() -> anthropic.Anthropic:
    # Short timeout: the user is waiting on a phone. One retry for transient errors.
    return anthropic.Anthropic(
        api_key=get_settings().anthropic_api_key, timeout=20.0, max_retries=1
    )


def model_for(job: Job) -> str:
    settings = get_settings()
    return {
        "categorize": settings.ai_model_categorize,
        "reaction": settings.ai_model_reaction,
        "pillars": settings.ai_model_pillars,
        "reminder": settings.ai_model_reminder,
        "tip": settings.ai_model_tip,
        "onboarding": settings.ai_model_onboarding,
        "draft": settings.ai_model_draft,
        "food": settings.ai_model_food,
        "food_photo": settings.ai_model_food_photo,
        "food_alert": settings.ai_model_reminder,
        "food_insight": settings.ai_model_reminder,
        "money_insight": settings.ai_model_reminder,
        "ask": settings.ai_model_ask,
        "mail": settings.ai_model_mail,
        "tell": settings.ai_model_tell,
        "year": settings.ai_model_year,
        "day": settings.ai_model_reminder,
    }[job]


def _send(
    model: str, system: str, content: Content, max_tokens: int, schema: dict[str, Any] | None
) -> Reply:
    output_config: dict[str, Any] = {}
    if model in _EFFORT_MODELS:
        output_config["effort"] = "low"
    if schema:
        output_config["format"] = {"type": "json_schema", "schema": schema}
    request: dict[str, Any] = {
        "model": model,
        "max_tokens": max_tokens,
        "system": system,
        "messages": [{"role": "user", "content": content}],
    }
    if output_config:
        request["output_config"] = output_config

    if model in _FALLBACK_MODELS:
        response = _client().beta.messages.create(
            **request, betas=["server-side-fallback-2026-07-01"], fallbacks="default"
        )
    else:
        response = _client().messages.create(**request)
    text = "".join(b.text for b in response.content if b.type == "text")
    return Reply(
        text, response.stop_reason, response.usage.input_tokens, response.usage.output_tokens
    )


def calls_today(db: DbSession, user: User, today: date) -> int:
    return (
        db.scalar(select(AIUsage.calls).where(AIUsage.user_id == user.id, AIUsage.date == today))
        or 0
    )


def _record(db: DbSession, user: User, today: date, reply: Reply | None) -> None:
    values = {
        "user_id": user.id,
        "date": today,
        "calls": 1,
        "input_tokens": reply.input_tokens if reply else 0,
        "output_tokens": reply.output_tokens if reply else 0,
    }
    statement = insert(AIUsage).values(**values)
    db.execute(
        statement.on_conflict_do_update(
            index_elements=["user_id", "date"],
            set_={
                "calls": AIUsage.calls + 1,
                "input_tokens": AIUsage.input_tokens + statement.excluded.input_tokens,
                "output_tokens": AIUsage.output_tokens + statement.excluded.output_tokens,
            },
        )
    )
    db.commit()


# These don't pass by themselves: an expired key, no credits, a model that's gone.
_NEEDS_FIXING = (
    anthropic.AuthenticationError,
    anthropic.PermissionDeniedError,
    anthropic.BadRequestError,
    anthropic.NotFoundError,
)


def _failed(job: Job, user: User, exc: anthropic.APIError) -> None:
    """Log it, never the content. An error reaches the admin (services/problems.py)."""
    name = type(exc).__name__
    logger.warning("Claude %s call failed for user %s: %s", job, user.id, name)
    if isinstance(exc, _NEEDS_FIXING):
        logger.error(
            "Claude is refusing Vie's calls (%s), so people get the plain backup texts. "
            "The API key may have expired, or the credits may have run out",
            name,
        )


def ask(
    db: DbSession,
    user: User,
    job: Job,
    *,
    system: str,
    content: Content,
    max_tokens: int,
    schema: dict[str, Any] | None = None,
) -> str | None:
    from app.services.money import local_today  # avoid an import cycle

    if user.is_demo:
        return demo_answers.reply(user, job, content)  # a demo never reaches Claude

    settings = get_settings()
    if not settings.anthropic_api_key:
        return None
    today = local_today(user)
    limit = settings.daily_ai_call_limit
    if job in BACKGROUND:
        limit = limit * 2 // 3
    if calls_today(db, user, today) >= limit:
        logger.info("User %s reached the daily AI limit (%s)", user.id, job)
        return None

    model = model_for(job)
    try:
        reply = _send(model, system, content, max_tokens, schema)
    except anthropic.APIError as exc:
        # Includes running out of credits, rate limits and timeouts. Never log the content.
        _failed(job, user, exc)
        _record(db, user, today, None)
        return None

    _record(db, user, today, reply)
    if reply.stop_reason != "end_turn" or not reply.text.strip():
        logger.info("Claude %s call for user %s stopped: %s", job, user.id, reply.stop_reason)
        return None
    if job in ENGLISH_ONLY and not looks_english(reply.text):
        # Rare, but it happened once: a whole alert in another language. Use the fallback text.
        logger.warning(
            "Claude %s reply for user %s wasn't in English; using the fallback", job, user.id
        )
        return None
    return reply.text.strip()


# Conversations with tools (WhatsApp questions)

MAX_ROUNDS = 5  # tool rounds before giving up on an answer


@dataclass(frozen=True)
class Turn:
    content: list[Any]  # the response's content blocks, passed back unchanged next round
    stop_reason: str | None
    input_tokens: int
    output_tokens: int


def _send_turn(
    model: str,
    system: str,
    messages: list[dict[str, Any]],
    tools: list[dict[str, Any]],
    max_tokens: int,
) -> Turn:
    request: dict[str, Any] = {
        "model": model,
        "max_tokens": max_tokens,
        "system": system,
        "messages": messages,
        "tools": tools,
    }
    if model in _EFFORT_MODELS:
        request["output_config"] = {"effort": "low"}
    if model in _FALLBACK_MODELS:
        response = _client().beta.messages.create(
            **request, betas=["server-side-fallback-2026-07-01"], fallbacks="default"
        )
    else:
        response = _client().messages.create(**request)
    return Turn(
        list(response.content),
        response.stop_reason,
        response.usage.input_tokens,
        response.usage.output_tokens,
    )


def converse(
    db: DbSession,
    user: User,
    job: Job,
    *,
    system: str,
    messages: list[dict[str, Any]],
    tools: list[dict[str, Any]],
    run_tool: Callable[[str, dict[str, Any]], str],
    max_tokens: int,
) -> str | None:
    """Let Claude call read-only tools until it answers. Every round is one call toward the
    daily limit. None on any failure, so the caller sends its template instead."""
    from app.services.money import local_today  # avoid an import cycle

    settings = get_settings()
    if user.is_demo or not settings.anthropic_api_key:
        return None
    today = local_today(user)
    model = model_for(job)
    messages = list(messages)
    for _ in range(MAX_ROUNDS):
        if calls_today(db, user, today) >= settings.daily_ai_call_limit:
            logger.info("User %s reached the daily AI limit (%s)", user.id, job)
            return None
        try:
            turn = _send_turn(model, system, messages, tools, max_tokens)
        except anthropic.APIError as exc:
            _failed(job, user, exc)
            _record(db, user, today, None)
            return None
        _record(db, user, today, Reply("", turn.stop_reason, turn.input_tokens, turn.output_tokens))

        if turn.stop_reason == "end_turn":
            text = "".join(b.text for b in turn.content if b.type == "text").strip()
            return text or None
        if turn.stop_reason != "tool_use":
            logger.info("Claude %s call for user %s stopped: %s", job, user.id, turn.stop_reason)
            return None
        messages.append({"role": "assistant", "content": turn.content})
        results = []
        for block in turn.content:
            if block.type != "tool_use":
                continue
            try:
                result, error = run_tool(block.name, dict(block.input)), False
            except Exception as exc:  # a bad argument or a service error: tell Claude, go on
                logger.info(
                    "Tool %s failed for user %s: %s", block.name, user.id, type(exc).__name__
                )
                result, error = str(exc) or "That didn't work.", True
            results.append(
                {
                    "type": "tool_result",
                    "tool_use_id": block.id,
                    "content": result,
                    "is_error": error,
                }
            )
        messages.append({"role": "user", "content": results})
        logger.info("User %s: %s tool calls (%s)", user.id, len(results), job)
    logger.info("Claude %s for user %s ran out of rounds", job, user.id)
    return None


def limit_reached(db: DbSession, user: User) -> bool:
    from app.services.money import local_today  # avoid an import cycle

    limit = get_settings().daily_ai_call_limit
    return calls_today(db, user, local_today(user)) >= limit


def ask_json(db: DbSession, user: User, job: Job, **kwargs: Any) -> dict[str, Any] | None:
    text = ask(db, user, job, **kwargs)
    if text is None:
        return None
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        logger.warning("Claude %s returned invalid JSON for user %s", job, user.id)
        return None
    return data if isinstance(data, dict) else None
