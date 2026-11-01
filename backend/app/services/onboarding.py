"""Onboarding: the questionnaire chat, the manifesto draft, and the setup the user approves.

The checklist lives in questionnaire.py. Claude writes short replies, the manifesto draft and
the setup proposal; this module validates everything Claude returns before showing it, and
nothing is written to the user's money, routine or settings until they approve that part.
"""

import logging
from datetime import UTC, datetime, time
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session as DbSession

from app.models import Category, OnboardingState, RoutineItem, User
from app.models.user import MoneyHarshness, ReminderTone
from app.schemas.user import SettingsUpdate
from app.services import agent, body, manifesto, money, prompts, user_settings
from app.services import questionnaire as q
from app.services.questionnaire import Invalid

logger = logging.getLogger(__name__)

MORE = ":more"  # suffix for a follow-up question's key
SECTIONS_SETUP = ("budgets", "routine", "reminders", "pillars")
WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
TONES = {"Gently": "gentle", "Like a friend": "balanced", "Straight, no sugar": "tough_love"}


class Conflict(Exception):
    """The screen is out of date, e.g. a question that was already answered."""


# State


def get(db: DbSession, user: User) -> OnboardingState:
    state = db.scalar(select(OnboardingState).where(OnboardingState.user_id == user.id))
    if state is None:
        state = OnboardingState(user_id=user.id, step="chat", answers={}, transcript=[])
        db.add(state)
        _ask(state, q.QUESTIONS[0])
        db.commit()
        db.refresh(state)
    return state


def _say(state: OnboardingState, text: str, key: str | None = None) -> None:
    entry: dict[str, Any] = {"role": "vie", "text": text}
    if key:
        entry["key"] = key
    state.transcript = [*state.transcript, entry]


def _ask(state: OnboardingState, question: q.Question) -> None:
    if question.intro:
        _say(state, question.intro)
    _say(state, question.prompt, question.key)
    state.question = question.key


def current_question(state: OnboardingState) -> dict[str, Any] | None:
    if state.step != "chat" or state.question is None:
        return None
    if state.question.endswith(MORE):
        base = q.BY_KEY[state.question.removesuffix(MORE)]
        prompt = next(
            (e["text"] for e in reversed(state.transcript) if e.get("key") == state.question),
            "",
        )
        return {
            "key": state.question,
            "section": base.section,
            "kind": "text",
            "prompt": prompt,
            "options": [],
            "optional": True,
            "placeholder": "",
            "samples": {},
        }
    return q.public(q.BY_KEY[state.question])


def section_of(state: OnboardingState) -> int:
    if state.step == "manifesto":
        return 5
    if state.step in ("setup", "done"):
        return 6
    if state.question:
        return q.BY_KEY[state.question.removesuffix(MORE)].section
    return 0


# The chat


def _check(state: OnboardingState, key: str) -> None:
    if state.step != "chat" or state.question != key:
        raise Conflict("That question was already answered.")


def answer(db: DbSession, user: User, key: str, value: Any) -> OnboardingState:
    state = get(db, user)
    _check(state, key)
    if key.endswith(MORE):
        base = key.removesuffix(MORE)
        text, _ = q.clean(q.Question(key, 0, ""), value)
        state.answers = {**state.answers, f"{base}_more": text}
        state.transcript = [*state.transcript, {"role": "me", "text": text}]
        _advance(state, base)
        db.commit()
        return state

    question = q.BY_KEY[key]
    stored, shown = q.clean(question, value)
    state.answers = {**state.answers, key: stored}
    state.transcript = [*state.transcript, {"role": "me", "text": shown}]
    if key == "name":
        user.name = stored[:100]
    logger.info("User %s answered onboarding %s", user.id, key)  # never the answer

    if question.kind == "text" or (question.kind == "chips" and _has_own_words(question, stored)):
        reply, follow_up = _react(db, user, state, question, shown)
        if reply:
            _say(state, reply)
        if follow_up:
            _say(state, follow_up, key + MORE)
            state.question = key + MORE
            db.commit()
            return state
    _advance(state, key)
    db.commit()
    return state


def _has_own_words(question: q.Question, picked: list[str]) -> bool:
    return any(p not in question.options for p in picked)


def skip(db: DbSession, user: User, key: str) -> OnboardingState:
    state = get(db, user)
    _check(state, key)
    state.transcript = [*state.transcript, {"role": "me", "text": "Skipped", "skipped": True}]
    _advance(state, key.removesuffix(MORE))
    db.commit()
    return state


def _advance(state: OnboardingState, key: str) -> None:
    following = q.after(key)
    if following is None:
        state.step, state.question = "manifesto", None
        _say(state, "That's everything I need. Here's a first draft from what you told me.")
    else:
        _ask(state, following)


def back(db: DbSession, user: User) -> OnboardingState:
    """Undo the last answer (or step) so it can be answered again."""
    state = get(db, user)
    if state.step == "setup":
        state.step = "manifesto"
    elif state.step == "manifesto":
        state.step, state.draft = "chat", None
        _reopen(state, q.QUESTIONS[-1].key)
    elif state.step == "chat" and state.question:
        base = state.question.removesuffix(MORE)
        if state.question.endswith(MORE):
            _reopen(state, base)
        elif (previous := q.before(base)) is not None:
            _reopen(state, previous.key)
    db.commit()
    return state


def _reopen(state: OnboardingState, key: str) -> None:
    """Rewind the chat to just after `key` was asked."""
    index = max(i for i, e in enumerate(state.transcript) if e.get("key") == key)
    state.transcript = state.transcript[: index + 1]
    state.answers = {k: v for k, v in state.answers.items() if k not in (key, f"{key}_more")}
    state.question = key


def _react(
    db: DbSession, user: User, state: OnboardingState, question: q.Question, shown: str
) -> tuple[str, str]:
    allowed = question.follow_up
    data = agent.ask_json(
        db,
        user,
        "onboarding",
        system=prompts.ONBOARDING_REPLY,
        content=(
            f"Question: {question.prompt}\nTheir answer: {shown}\n"
            f"Follow-up allowed: {'yes' if allowed else 'no'}"
        ),
        max_tokens=1000,
        schema={
            "type": "object",
            "properties": {"reply": {"type": "string"}, "follow_up": {"type": "string"}},
            "required": ["reply", "follow_up"],
            "additionalProperties": False,
        },
    )
    if not data:
        return "", ""
    reply = " ".join(str(data.get("reply", "")).split())[:240]
    follow_up = " ".join(str(data.get("follow_up", "")).split())[:200] if allowed else ""
    if follow_up and not follow_up.endswith("?"):
        follow_up = ""
    return reply, follow_up


# The answers, for Claude


def _summary(state: OnboardingState, user: User) -> str:
    lines = [f"Name: {state.answers.get('name') or user.name.split(' ')[0]}"]
    for question in q.QUESTIONS[1:]:
        value = state.answers.get(question.key)
        if value is None:
            continue
        if question.kind == "chips":
            shown = ", ".join(value)
        elif question.kind == "money":
            shown = f"₪{value // 100:,} a month"
        else:
            shown = str(value)
        more = state.answers.get(f"{question.key}_more")
        lines.append(f"{question.prompt}\n-> {shown}" + (f" ({more})" if more else ""))
    return "\n".join(lines)


# Step 6: the manifesto draft

DRAFT_SCHEMA = {
    "type": "object",
    "properties": {
        "manifesto": {"type": "string"},
        "pillars": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"name": {"type": "string"}, "line": {"type": "string"}},
                "required": ["name", "line"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["manifesto", "pillars"],
    "additionalProperties": False,
}


def _valid_draft(data: dict[str, Any] | None) -> dict[str, Any] | None:
    if not data:
        return None
    text = " ".join(str(data.get("manifesto", "")).split())
    if not 20 <= manifesto.word_count(text) <= 250:
        return None
    pillars: list[dict[str, str]] = []
    for p in data.get("pillars", [])[:5]:
        name = " ".join(str(p.get("name", "")).split())[:20]
        line = " ".join(str(p.get("line", "")).split())
        if name and line and len(line.split()) <= 10:
            if name.lower() not in {x["name"].lower() for x in pillars}:
                pillars.append({"name": name[:1].upper() + name[1:], "line": line})
    if not any(p["name"].lower() == "love" for p in pillars):
        pillars.append({"name": "Love", "line": "Be kind to yourself first."})
    return {"text": text, "pillars": pillars}


def _template_draft(state: OnboardingState) -> dict[str, Any]:
    a = state.answers
    triggers = [
        t[:1].lower() + t[1:]  # "When I'm bored" -> "when I'm bored"
        for t in a.get("impulse_triggers", [])
        if t in q.BY_KEY["impulse_triggers"].options
    ]
    money_line = "I want to know where my money goes"
    money_line += f", and stop buying things {' or '.join(triggers[:2])}." if triggers else "."
    sentences = [
        money_line,
        "I want to move because it feels good, not because I have to.",
        "I want to eat in a way that gives me energy.",
    ]
    if a.get("people"):
        sentences.append(f"I want more time with {a['people'].rstrip('.')}.")
    sentences.append("On hard days, I'll be gentle with myself.")
    return {
        "text": " ".join(sentences),
        "pillars": [
            {"name": "Love", "line": "Be kind to yourself first."},
            {"name": "Money", "line": "Want it, or need it?"},
            {"name": "Body", "line": "Move because it feels good."},
            {"name": "Mind", "line": "One small thing at a time."},
        ],
    }


def make_draft(db: DbSession, user: User, note: str | None = None) -> OnboardingState:
    """Write the first draft, or a different one when they tap Rewrite it."""
    state = get(db, user)
    if state.step != "manifesto":
        raise Conflict("Finish the questions first.")
    content = f"Their answers:\n{_summary(state, user)}"
    if state.draft:
        content += (
            "\n\nTheir previous draft, which they asked you to rewrite. "
            f"Write a clearly different one:\n{state.draft['text']}"
        )
    if note and note.strip():
        content += f"\n\nWhat they want changed: {' '.join(note.split())[:300]}"
    data = agent.ask_json(
        db,
        user,
        "draft",
        system=prompts.ONBOARDING_DRAFT,
        content=content,
        max_tokens=3000,
        schema=DRAFT_SCHEMA,
    )
    draft = _valid_draft(data) or _template_draft(state)
    draft["number"] = (state.draft or {}).get("number", 0) + 1
    state.draft = draft
    db.commit()
    return state


def accept_manifesto(db: DbSession, user: User, text: str) -> OnboardingState:
    """Save their manifesto (the draft, edited or their own) and propose the setup."""
    state = get(db, user)
    if state.step not in ("manifesto", "setup"):
        raise Conflict("Finish the questions first.")
    if manifesto.word_count(text) < 3:
        raise Invalid("Write at least a sentence. It can be short.")
    try:
        manifesto.save(db, user, text)
    except manifesto.TooLong as exc:
        raise Invalid(str(exc)) from exc
    names = [p["name"] for p in (state.draft or {}).get("pillars", [])]
    if state.setup is None:
        state.setup = propose_setup(db, user, state)
    state.setup = {**state.setup, "pillars": names or ["Love", "Money", "Body", "Mind"]}
    state.step = "setup"
    db.commit()
    return state


# Step 7: the setup

SETUP_SCHEMA = {
    "type": "object",
    "properties": {
        "budgets": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"category": {"type": "string"}, "shekels": {"type": "integer"}},
                "required": ["category", "shekels"],
                "additionalProperties": False,
            },
        },
        "routine": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "weekday": {"type": "string", "enum": WEEKDAYS},
                    "name": {"type": "string"},
                    "time": {"type": "string"},
                    "minutes": {"type": "integer"},
                    "exercises": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "name": {"type": "string"},
                                "sets": {"type": "integer"},
                                "reps": {"type": "string"},
                            },
                            "required": ["name", "sets", "reps"],
                            "additionalProperties": False,
                        },
                    },
                },
                "required": ["weekday", "name", "time", "minutes", "exercises"],
                "additionalProperties": False,
            },
        },
        "reminder_tone": {"type": "string", "enum": ["gentle", "balanced", "tough_love"]},
    },
    "required": ["budgets", "routine", "reminder_tone"],
    "additionalProperties": False,
}


def _round50(shekels: float) -> int:
    return int(shekels // 50 * 50)


def _budgets(raw: list[Any], income: int | None, rounded: bool = True) -> list[dict[str, Any]]:
    seen: set[str] = set()
    rows: list[dict[str, Any]] = []
    for item in raw[:7]:
        name = " ".join(str(item.get("category", "")).split())[:40]
        try:
            shekels = max(0, min(int(item.get("shekels", 0)), 50_000))
            shekels = _round50(shekels) if rounded else shekels
        except (TypeError, ValueError):
            continue
        if name and name.lower() not in seen:
            seen.add(name.lower())
            rows.append({"name": name, "amount": shekels * 100})
    total = sum(r["amount"] for r in rows)
    cap = income * 85 // 100 if income else None
    if cap and total > cap:  # never propose spending more than comes in
        for r in rows:
            r["amount"] = _round50(r["amount"] * cap / total / 100) * 100
    return rows


def _routine(raw: list[Any]) -> list[dict[str, Any]]:
    seen: set[int] = set()
    rows: list[dict[str, Any]] = []
    for item in raw[:6]:
        try:
            weekday = WEEKDAYS.index(item.get("weekday"))
            at = q.parse_time(str(item.get("time", "")))
            minutes = max(10, min(int(item.get("minutes", 45)), 180))
            name = body._validate(weekday, str(item.get("name", "")), minutes)
            exercises = body._clean_exercises(list(item.get("exercises") or []))
        except (ValueError, TypeError):
            continue
        if weekday in seen:
            continue
        seen.add(weekday)
        rows.append(
            {
                "weekday": weekday,
                "workout_type": name,
                "time": at.strftime("%H:%M"),
                "duration_min": minutes,
                "exercises": exercises,
            }
        )
    return sorted(rows, key=lambda r: r["weekday"])


def _minutes(hhmm: str) -> int:
    h, m = map(int, hhmm.split(":"))
    return h * 60 + m


def _hhmm(minutes: int) -> str:
    minutes %= 24 * 60
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def reminders_for(answers: dict[str, Any], tone: str | None) -> dict[str, Any]:
    """Three reminders a day inside their waking hours, and quiet hours while they sleep."""
    wake = _minutes(answers.get("wake_time") or "07:00")
    sleep = _minutes(answers.get("sleep_time") or "23:00")
    if sleep <= wake:
        sleep += 24 * 60  # asleep after midnight
    morning = (wake + 60 + 29) // 30 * 30
    evening = (sleep - 90) // 30 * 30
    times = sorted(
        {_hhmm(morning), "13:00", _hhmm(evening)}, key=lambda t: (_minutes(t) - wake) % 1440
    )
    harshness = answers.get("harshness") or "direct"
    tone = TONES.get(str(answers.get("self_talk")), tone or "balanced")
    return {
        "times": times,
        "tone": tone,
        "harshness": harshness,
        "quiet_start": _hhmm(sleep),
        "quiet_end": _hhmm(wake),
    }


def propose_setup(db: DbSession, user: User, state: OnboardingState) -> dict[str, Any]:
    existing = [c.name for c in money.list_categories(db, user)] or money.DEFAULT_CATEGORIES
    data = agent.ask_json(
        db,
        user,
        "draft",
        system=prompts.ONBOARDING_SETUP,
        content=(
            f"Vie's existing categories: {', '.join(existing)}\n\n"
            f"Their answers:\n{_summary(state, user)}"
        ),
        max_tokens=6000,
        schema=SETUP_SCHEMA,
    )
    income = state.answers.get("income")
    if data:
        budgets = _budgets(data.get("budgets", []), income)
        routine = _routine(data.get("routine", []))
        tone = data.get("reminder_tone")
    else:  # without Claude: their categories with no amounts yet, and no routine
        picked = state.answers.get("money_goes") or existing
        budgets = [{"name": n, "amount": 0} for n in picked[:7]]
        routine, tone = [], None
    has_routine = db.scalar(
        select(func.count()).select_from(RoutineItem).where(RoutineItem.user_id == user.id)
    )
    return {
        "budgets": budgets,
        "routine": routine,
        "reminders": reminders_for(state.answers, tone),
        "pillars": [],
        "approved": {s: False for s in SECTIONS_SETUP},
        "replaces_routine": bool(has_routine),
    }


def apply(db: DbSession, user: User, section: str, edited: Any = None) -> OnboardingState:
    """Write one approved part of the setup. `edited` replaces Vie's proposal if they changed it."""
    state = get(db, user)
    if state.step != "setup" or state.setup is None:
        raise Conflict("Your setup isn't ready yet.")
    if section not in SECTIONS_SETUP:
        raise Invalid("That isn't part of the setup.")
    setup = dict(state.setup)
    if section == "budgets":
        rows = _budgets(
            [{"category": r.get("name"), "shekels": int(r.get("amount", 0)) // 100} for r in edited]
            if edited is not None
            else [{"category": r["name"], "shekels": r["amount"] // 100} for r in setup["budgets"]],
            None,
            rounded=False,
        )
        _apply_budgets(db, user, rows)
        setup["budgets"] = rows
    elif section == "routine":
        rows = edited if edited is not None else setup["routine"]
        _apply_routine(db, user, rows)
        setup["routine"] = rows
    elif section == "reminders":
        rows = {**setup["reminders"], **(edited or {})}
        _apply_reminders(db, user, rows)
        setup["reminders"] = rows
    setup["approved"] = {**setup["approved"], section: True}
    state.setup = setup
    db.commit()
    logger.info("User %s approved onboarding %s", user.id, section)
    return state


def _apply_budgets(db: DbSession, user: User, rows: list[dict[str, Any]]) -> None:
    for row in rows:
        category = db.scalar(
            select(Category).where(
                Category.user_id == user.id, func.lower(Category.name) == row["name"].lower()
            )
        )
        if category is None or category.archived:
            category = money.create_category(db, user, row["name"])
        category.monthly_budget = row["amount"]
    db.commit()


def _apply_routine(db: DbSession, user: User, rows: list[dict[str, Any]]) -> None:
    """Replace the routine, but only once every workout checks out."""
    cleaned = []
    try:
        for row in rows[:7]:
            weekday, minutes = int(row["weekday"]), int(row["duration_min"])
            name = body._validate(weekday, str(row["workout_type"]), minutes)
            at = q.parse_time(str(row["time"])) if row.get("time") else None
            exercises = body._clean_exercises(list(row.get("exercises") or []))
            cleaned.append((weekday, name, at, minutes, exercises))
    except (KeyError, TypeError) as exc:
        raise Invalid("One of those workouts isn't complete.") from exc
    except ValueError as exc:  # body.Invalid and questionnaire.Invalid both say what's wrong
        raise Invalid(str(exc)) from exc
    if len({c[0] for c in cleaned}) != len(cleaned):
        raise Invalid("Keep it to one workout a day.")
    for item in body.routine(db, user):
        db.delete(item)
    db.flush()
    for weekday, name, at, minutes, exercises in cleaned:
        db.add(
            RoutineItem(
                user_id=user.id,
                weekday=weekday,
                workout_type=name,
                time=at,
                duration_min=minutes,
                exercises=exercises,
            )
        )
    settings = user_settings.get_for_user(db, user)
    if cleaned and settings.weekly_workout_goal is None:
        settings.weekly_workout_goal = len(cleaned)
    db.commit()


def _apply_reminders(db: DbSession, user: User, rows: dict[str, Any]) -> None:
    answers = get(db, user).answers
    try:
        changes = SettingsUpdate(
            reminder_times=[q.parse_time(t) for t in rows.get("times", [])][:12],
            reminder_tone=ReminderTone(rows.get("tone", "balanced")),
            money_harshness=MoneyHarshness(rows.get("harshness", "direct")),
            quiet_hours_start=q.parse_time(rows["quiet_start"]),
            quiet_hours_end=q.parse_time(rows["quiet_end"]),
            **{
                field: time.fromisoformat(answers[field])
                for field in ("wake_time", "sleep_time")
                if answers.get(field)
            },
        )
    except (KeyError, ValueError) as exc:
        raise Invalid("Check the reminder times.") from exc
    user_settings.update_for_user(db, user, changes)


def complete(db: DbSession, user: User) -> OnboardingState:
    state = get(db, user)
    if state.step not in ("setup", "done"):
        raise Conflict("Finish your setup first.")
    now = datetime.now(UTC)
    state.step = "done"
    state.completed_at = state.completed_at or now
    user.onboarding_completed_at = user.onboarding_completed_at or now
    db.commit()
    logger.info("User %s finished onboarding", user.id)
    return state
