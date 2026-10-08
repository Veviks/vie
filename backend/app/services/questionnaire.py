"""The onboarding checklist: every field Vie needs, in order. Fixed in code.

Claude never decides what to ask; it only writes a short reply to free-text answers and, at
most once per section, one follow-up question. Each answer is validated here before it's kept.
"""

import re
from dataclasses import dataclass, field
from datetime import time
from typing import Any, Literal

from app.services.money_format import ParseError, parse_amount

Kind = Literal["text", "chips", "choice", "time", "money", "harshness"]

SECTIONS = ["You", "Money", "Body", "Food", "Mind and love", "Manifesto", "Connect"]


@dataclass(frozen=True)
class Question:
    key: str
    section: int  # index into SECTIONS
    prompt: str
    kind: Kind = "text"
    options: tuple[str, ...] = ()
    optional: bool = False
    placeholder: str = ""
    intro: str = ""  # said once before the first question of a section
    samples: dict[str, str] = field(default_factory=dict)
    # Whether Claude may ask one follow-up: only where the setup depends on the details.
    follow_up: bool = False


HARSHNESS_SAMPLES = {
    "soft": "Maybe skip this one? You're close to your limit.",
    "direct": "₪40 left for the week. Do you really need this?",
    "brutal": "No. You're over budget and it's 11 PM. Close the app.",
}

QUESTIONS: tuple[Question, ...] = (
    # You
    Question(
        "name",
        0,
        "First, what should I call you?",
        placeholder="Your name",
        intro="Let's start with you.",
    ),
    Question(
        "focus_areas",
        0,
        "What do you most want help with right now? Pick all that fit.",
        "chips",
        ("Money", "Body", "Food", "Mind", "Love", "Sleep", "Work"),
    ),
    Question(
        "wake_time",
        0,
        "What time do you usually wake up?",
        "time",
        ("6:00 AM", "6:30 AM", "7:00 AM", "7:30 AM", "8:00 AM", "9:00 AM"),
    ),
    Question(
        "sleep_time",
        0,
        "And when do you usually go to sleep?",
        "time",
        ("10:00 PM", "10:30 PM", "11:00 PM", "11:30 PM", "12:00 AM", "1:00 AM"),
    ),
    Question(
        "work_schedule",
        0,
        "What does a work week look like for you?",
        options=("Sun to Thu, 9 to 6", "Shifts", "Freelance, it varies", "Studying"),
        placeholder="Sun to Thu, 9 to 6",
    ),
    # Money
    Question(
        "fixed_bills",
        1,
        "What fixed bills go out every month? Rough amounts are fine.",
        optional=True,
        placeholder="Rent 4,200, phone 60, gym 250",
        intro="Now money. No judgment, just numbers.",
        follow_up=True,
    ),
    Question(
        "money_goes",
        1,
        "Where does the rest of your money usually go? Pick all that fit.",
        "chips",
        (
            "Groceries",
            "Eating out",
            "Coffee and cafés",
            "Shopping",
            "Transport",
            "Going out",
            "Beauty",
            "Subscriptions",
            "Kids",
            "Pets",
        ),
    ),
    Question(
        "impulse_triggers",
        1,
        "When do you usually buy things you didn't plan to? Pick all that fit.",
        "chips",
        ("Late at night", "When I'm bored", "When I'm stressed", "Right after payday"),
    ),
    Question(
        "savings_goal",
        1,
        "Are you saving for something?",
        optional=True,
        placeholder="₪20,000 for a trip next summer",
        follow_up=True,
    ),
    Question(
        "income",
        1,
        "What comes in each month, after tax? This is optional. Without it, I'll set budgets "
        "from what you spend.",
        "money",
        optional=True,
        placeholder="₪12,000",
    ),
    Question(
        "harshness",
        1,
        "Last money question: how harsh should I be when you're about to overspend?",
        "harshness",
        ("soft", "direct", "brutal"),
        samples=HARSHNESS_SAMPLES,
    ),
    # Body
    Question(
        "fitness_goal",
        2,
        "What do you want from moving your body?",
        options=("Feel stronger", "More energy", "Move more", "Feel calmer", "Train for something"),
        intro="Your body next. No scales, no counting.",
    ),
    Question(
        "fitness_level",
        2,
        "Where are you starting from?",
        "choice",
        ("Just starting", "Getting back into it", "I train regularly", "Very active"),
    ),
    Question(
        "workout_days",
        2,
        "Which days and times could you work out?",
        placeholder="Sun and Tue evenings, Friday morning",
        follow_up=True,
    ),
    Question(
        "workout_location",
        2,
        "Where do you like to work out? Pick all that fit.",
        "chips",
        ("Gym", "Home", "Outdoors", "Studio classes", "Pool"),
    ),
    Question(
        "equipment",
        2,
        "Any equipment at home?",
        optional=True,
        options=("None", "Mat", "Dumbbells", "Resistance bands", "Kettlebell"),
        placeholder="A mat and two dumbbells",
    ),
    Question(
        "enjoy",
        2,
        "What do you actually enjoy? Pick all that fit.",
        "chips",
        (
            "Strength",
            "Pilates",
            "Yoga",
            "Running",
            "Walking",
            "Dancing",
            "Swimming",
            "Cycling",
            "HIIT",
        ),
    ),
    Question(
        "limitations",
        2,
        "Anything I should work around, like an injury or pain?",
        optional=True,
        options=("Nothing",),
        placeholder="My left knee doesn't love lunges",
    ),
    # Food
    Question(
        "meals_pattern",
        3,
        "How do you usually eat?",
        "choice",
        ("Three meals", "Two meals and snacks", "I graze all day", "It's chaotic"),
        intro="Food, just about timing and energy. I won't count anything.",
    ),
    Question(
        "food_likes",
        3,
        "What do you love eating?",
        placeholder="Shakshuka, sushi, anything with tahini",
    ),
    Question(
        "food_avoids",
        3,
        "Anything you don't eat?",
        optional=True,
        options=("Nothing", "Vegetarian", "Vegan", "Kosher", "Gluten-free", "Dairy-free"),
    ),
    Question(
        "food_change",
        3,
        "What would you like to change about how you eat?",
        options=("Eat more regularly", "Cook more", "Less takeaway", "Nothing really"),
    ),
    # Mind and love
    Question(
        "hard_now",
        4,
        "What's hard for you right now?",
        placeholder="Take your time",
        intro="Now the inside stuff. Skip anything you'd rather keep to yourself.",
    ),
    Question("want_more", 4, "What do you want more of in your life?"),
    Question(
        "people",
        4,
        "Who do you want more time with?",
        placeholder="My sister, my grandmother, old friends",
    ),
    Question(
        "self_talk",
        4,
        "On a hard day, how do you want me to talk to you?",
        options=("Gently", "Like a friend", "Straight, no sugar"),
    ),
)

BY_KEY = {q.key: q for q in QUESTIONS}
MAX_TEXT = 500


class Invalid(ValueError):
    pass


def after(key: str | None) -> Question | None:
    """The next question, or None when the chat is done."""
    if key is None:
        return QUESTIONS[0]
    index = next(i for i, q in enumerate(QUESTIONS) if q.key == key)
    return QUESTIONS[index + 1] if index + 1 < len(QUESTIONS) else None


def before(key: str) -> Question | None:
    index = next(i for i, q in enumerate(QUESTIONS) if q.key == key)
    return QUESTIONS[index - 1] if index > 0 else None


_TIME = re.compile(r"^\s*(\d{1,2})(?:[:.](\d{2}))?\s*(am|pm|a\.m\.|p\.m\.)?\s*$", re.I)


def parse_time(text: str) -> time:
    """'7', '7:30', '19:30', '7:30 PM', '12 am' -> time."""
    match = _TIME.match(text)
    if not match:
        raise Invalid("Write a time, like 7:30 or 10 PM.")
    hour, minute = int(match.group(1)), int(match.group(2) or 0)
    meridiem = (match.group(3) or "").lower().replace(".", "")
    if meridiem:
        if not 1 <= hour <= 12:
            raise Invalid("Write a time, like 7:30 or 10 PM.")
        hour = hour % 12 + (12 if meridiem == "pm" else 0)
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        raise Invalid("Write a time, like 7:30 or 10 PM.")
    return time(hour, minute)


def parse_money(text: str) -> int:
    """'12000', '₪12,000', '12k' -> agorot."""
    cleaned = text.strip().lower().replace(" ", "")
    if cleaned.endswith("k") and cleaned[:-1].replace(".", "", 1).isdigit():
        return int(float(cleaned[:-1]) * 1000) * 100
    try:
        return parse_amount(text)
    except ParseError as exc:
        raise Invalid("Write an amount, like 12,000.") from exc


def _text(value: Any) -> str:
    if not isinstance(value, str):
        raise Invalid("Write your answer.")
    text = " ".join(value.split())
    if not text:
        raise Invalid("Write your answer, or skip this one.")
    return text[:MAX_TEXT]


def clean(question: Question, value: Any) -> tuple[Any, str]:
    """Validate an answer. Returns what to store and how to show it in the chat."""
    if question.kind == "chips":
        items = value if isinstance(value, list) else [value]
        picked = [" ".join(str(v).split())[:80] for v in items if str(v).strip()][:12]
        if not picked:
            raise Invalid("Pick at least one, or skip this one.")
        return picked, _join(picked)
    if question.kind == "harshness":
        if value not in question.options:
            raise Invalid("Pick one: soft, direct or brutal.")
        return value, str(value).capitalize()
    if question.kind == "time":
        at = parse_time(_text(value))
        return at.strftime("%H:%M"), at.strftime("%-I:%M %p")
    if question.kind == "money":
        agorot = parse_money(_text(value))
        if not 0 < agorot <= 10_000_000:
            raise Invalid("Write a monthly amount, like 12,000.")
        return agorot, f"₪{agorot // 100:,}"
    text = _text(value)
    return text, text


def _join(items: list[str]) -> str:
    if len(items) == 1:
        return items[0]
    lowered = [items[0]] + [i[:1].lower() + i[1:] for i in items[1:]]
    return ", ".join(lowered[:-1]) + " and " + lowered[-1]


def public(question: Question) -> dict[str, Any]:
    return {
        "key": question.key,
        "section": question.section,
        "kind": question.kind,
        "prompt": question.prompt,
        "options": list(question.options),
        "optional": question.optional,
        "placeholder": question.placeholder,
        "samples": question.samples,
    }
