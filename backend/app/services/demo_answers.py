"""What Claude would say, for demo accounts: written in advance, with the visitor's own numbers.

Services build the same facts they'd send to Claude; here those facts are read back and put into
a saved sentence. So the demo's numbers are always real, and a demo never costs a Claude call.
Returning None means "no saved answer", and the caller uses its usual fallback.
"""

import json
import re
from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Any

from app.models import MoneyHarshness, User
from app.services.money_format import format_shekels

MANIFESTO = (
    "I'm building a life I don't need to escape from.\n\n"
    "I spend on what I love, and I stop paying for being bored. I'm saving for Lisbon, "
    "and I'm going to go.\n\n"
    "I move because it makes me feel strong, not because I owe it to anyone.\n\n"
    "I call my mom. I show up for my friends before they have to ask.\n\n"
    "I read, I sleep, I put the phone down. I make time for quiet."
)

# Words in a quick log -> (category, how it's written).
KEYWORDS: dict[str, tuple[str, ...]] = {
    "Coffee and cafés": (
        "coffee", "latte", "cappuccino", "espresso", "americano", "matcha", "tea", "cafe",
        "croissant", "pastry",
    ),
    "Groceries": (
        "groceries", "grocery", "supermarket", "milk", "bread", "eggs", "fruit", "vegetables",
        "market",
    ),
    "Eating out": (
        "lunch", "dinner", "brunch", "pizza", "sushi", "burger", "falafel", "hummus", "ramen",
        "takeaway", "restaurant", "sandwich", "salad",
    ),
    "Transport": ("taxi", "bus", "train", "fuel", "gas", "parking", "uber", "scooter"),
    "Shopping": ("shoes", "dress", "shirt", "jeans", "jacket", "bag", "clothes", "makeup", "gift"),
    "Health": ("gym", "pharmacy", "doctor", "vitamins", "yoga", "pilates", "dentist"),
    "Fun": ("cinema", "movie", "book", "concert", "drinks", "beer", "wine", "game", "tickets"),
    "Bills": ("electricity", "water bill", "internet", "phone bill", "netflix", "spotify"),
}  # fmt: skip

# (words, kcal, protein, carbs, fat, vegetable servings) for one ordinary portion.
FOODS: list[tuple[tuple[str, ...], tuple[int, int, int, int, float]]] = [
    (("egg", "eggs", "omelette", "shakshuka"), (180, 13, 2, 13, 0)),
    (("salad", "vegetables", "veggies"), (140, 3, 14, 8, 2)),
    (("chicken", "turkey"), (240, 36, 0, 10, 0)),
    (("salmon", "tuna", "fish"), (260, 30, 0, 15, 0)),
    (("beef", "steak", "burger"), (420, 30, 28, 21, 0)),
    (("tofu", "lentils", "beans", "hummus"), (220, 13, 24, 9, 0.5)),
    (("rice", "quinoa", "couscous"), (210, 5, 44, 2, 0)),
    (("pasta", "noodles", "ramen"), (380, 13, 68, 7, 0)),
    (("potato", "potatoes", "fries"), (260, 4, 42, 9, 0)),
    (("bread", "toast", "bagel", "pita"), (160, 6, 30, 2, 0)),
    (("yogurt", "cottage"), (150, 15, 12, 5, 0)),
    (("oats", "oatmeal", "granola", "cereal"), (230, 8, 38, 6, 0)),
    (("fruit", "apple", "banana", "berries"), (90, 1, 22, 0, 0)),
    (("cheese", "feta"), (110, 7, 1, 9, 0)),
    (("nuts", "almonds", "tahini"), (170, 6, 6, 15, 0)),
    (("pizza",), (560, 24, 66, 22, 0.5)),
    (("sushi",), (420, 20, 66, 8, 0)),
    (("soup",), (180, 8, 22, 6, 1.5)),
    (("chocolate", "cookie", "cake", "ice cream"), (240, 3, 30, 12, 0)),
    (("coffee", "latte", "cappuccino"), (90, 5, 8, 4, 0)),
]


def _has(text: str, word: str) -> bool:
    return re.search(rf"(?<!\w){re.escape(word)}(?!\w)", text) is not None


def _find(pattern: str, facts: str) -> str | None:
    match = re.search(pattern, facts)
    return match.group(1).strip() if match else None


def _agorot(shown: str) -> int:
    """'₪1,234.50' back to 123450."""
    return round(float(re.sub(r"[^\d.]", "", shown) or 0) * 100)


def _squash(text: str) -> str:
    return " ".join(re.sub(r"[^\w\s']", " ", text.lower()).split())


# Money


def _categorize(user: User, facts: str) -> str | None:
    names = re.findall(r'"([^"]*)"', facts.split("\n", 1)[0])
    description = facts.split("\nExpense: ", 1)[-1]
    text = description.lower().replace("é", "e")
    for category, words in KEYWORDS.items():
        if category in names and any(_has(text, w) for w in words):
            clean = " ".join(description.split())
            return json.dumps(
                {
                    "clean_name": clean[:1].upper() + clean[1:],
                    "category": category,
                    "confidence": 0.95,
                }
            )
    return None


def _reaction(user: User, facts: str) -> str | None:
    name = _find(r"Purchase: (.*), ₪", facts)
    amount = _find(r"Purchase: .*, (₪\d+(?:,\d{3})*(?:\.\d\d)?)$", facts.split("\n", 1)[0])
    if name is None or amount is None:
        return None  # the ahead-of-pace alert, which has its own template
    today = _find(r"including this: (₪\d+(?:,\d{3})*(?:\.\d\d)?)", facts) or amount
    versus = _find(r"Compared with the line: (.*)", facts) or ""
    category = _find(r"Category: (.*)", facts)
    spent = _find(r"this month: (₪\d+(?:,\d{3})*(?:\.\d\d)?)", facts)
    budget = _find(r"Monthly budget for .*: (₪\d+(?:,\d{3})*(?:\.\d\d)?)", facts)
    settings = user.settings
    tone = settings.money_harshness if settings else MoneyHarshness.direct
    first = f"{amount} on {name.lower()}."

    at = _find(r"Bought at (.*), in their risky hours", facts)
    late = re.search(r"Spent (after .*) in the last 30 days, including this: (₪[\d,.]+)", facts)
    if at and late:
        so_far = f"That's {late.group(2)} {late.group(1)} in the last 30 days."
        return {
            MoneyHarshness.soft: f"It's {at}. Let the next one wait for morning.",
            MoneyHarshness.direct: f"It's {at}. {so_far} Sleep on the next one.",
            MoneyHarshness.brutal: f"It's {at}. {so_far} Close the app. Buy nothing in bed.",
        }[tone]
    if budget and spent and category and _agorot(spent) * 100 >= _agorot(budget) * 80:
        used = f"That's {spent} of your {budget} for {category.lower()} this month."
        return {
            MoneyHarshness.soft: f"{first} {used} Maybe a homemade one tomorrow?",
            MoneyHarshness.direct: f"{first} {used} Slow down here.",
            MoneyHarshness.brutal: f"{used} Nothing more on it this week.",
        }[tone]
    if "over" in versus:
        return {
            MoneyHarshness.soft: f"{first} You're {versus}, so an easy evening in would help.",
            MoneyHarshness.direct: f"{first} You're {versus}. Leave the rest for tomorrow.",
            MoneyHarshness.brutal: f"{today} today, {versus}. Close the app. Nothing else today.",
        }[tone]
    if versus:
        return {
            MoneyHarshness.soft: f"{first} You still have {versus}. Nicely done.",
            MoneyHarshness.direct: f"{first} {versus[:1].upper() + versus[1:]}. Keep it that way.",
            MoneyHarshness.brutal: f"{first} {versus[:1].upper() + versus[1:]}. "
            "That's not an invitation to spend it.",
        }[tone]
    return None


def _money_insight(user: User, facts: str) -> str | None:
    return _week(facts) if facts.startswith("The week:") else _month(user, facts)


def _week(facts: str) -> str | None:
    """The category furthest over its usual week, or the biggest day."""
    spent = _find(r"Spent: (₪[\d,]+(?:\.\d\d)?)", facts)
    day = re.search(r"Biggest day: (\w+), (₪[\d,]+(?:\.\d\d)?)", facts)
    if spent is None or day is None:
        return None
    worst: tuple[int, str, str, str] | None = None
    for name, used, usual in re.findall(
        r"- (.*): (₪[\d,]+(?:\.\d\d)?); usual (₪[\d,]+(?:\.\d\d)?)", facts
    ):
        over = _agorot(used) - _agorot(usual)
        if over >= 2000 and (worst is None or over > worst[0]):
            worst = (over, name, used, usual)
    if worst:
        text = (
            f"{worst[1]} took {worst[2]} last week. Your usual is {worst[3]}. "
            "Pick two days this week with none of it."
        )
    else:
        text = f"{spent} last week, and nothing ran far past your usual. Do that again."
    late = _find(r"After 10 PM: (₪[\d,]+(?:\.\d\d)?)", facts)
    if late:
        return f"{text} And {late} went after 10 PM, so put the phone down earlier."
    return f"{text} {day.group(1)} was the heavy day, with {day.group(2)}."


def _day(user: User, facts: str) -> str | None:
    """What she did, then the money, in the words Claude would use."""
    moved = _find(r"Moved: ([^,.]+)", facts)
    love = _find(r"people they love: ([^.]+)\.", facts)
    head = _find(r"own head: ([^.]+)\.", facts)
    money = re.search(r"Spent: (₪[\d,]+(?:\.\d\d)?)\.(?: That's (₪\S+) (over|under))?", facts)
    did = [x.split(" and ")[0] for x in (moved, head, love) if x]
    first = f"Done today: {', '.join(did[:2])}. That's the part worth keeping." if did else ""
    if money is None:
        return first or None
    if money.group(3) == "over":
        second = (
            f"{money.group(1)} went out, {money.group(2)} more than the day had. It's done now."
        )
    elif money.group(3) == "under":
        second = f"You spent {money.group(1)} and left {money.group(2)} alone."
    else:
        second = f"You spent {money.group(1)}."
    return f"{first} {second}".strip()


def _month(user: User, facts: str) -> str | None:
    spent = _find(r"Spent: (₪\d+(?:,\d{3})*(?:\.\d\d)?)", facts)
    versus = _find(r"budget \((₪\d+(?:,\d{3})*(?:\.\d\d)? (?:more|less) than) the budget\)", facts)
    budget = _find(r"of a (₪\d+(?:,\d{3})*(?:\.\d\d)?) budget", facts)
    if spent is None or versus is None or budget is None:
        return None
    text = f"You spent {spent}, {versus} your {budget} budget."
    worst: tuple[int, str, str, str] | None = None
    for name, used, limit in re.findall(
        r"- (.*): (₪\d+(?:,\d{3})*(?:\.\d\d)?); budget (₪\d+(?:,\d{3})*(?:\.\d\d)?)", facts
    ):
        over = _agorot(used) - _agorot(limit)
        if over > 0 and (worst is None or over > worst[0]):
            worst = (over, name, used, limit)
    if worst:
        text += f" {worst[1]} went past its {worst[3]} by {format_shekels(worst[0])}."
    late = _find(r"between 10 PM and 5 AM: (₪\d+(?:,\d{3})*(?:\.\d\d)?)", facts)
    if late:
        text += f" And {late} of it was after 10 PM. Buy nothing in bed this month."
    return text


# Manifesto


def _pillars(user: User, facts: str) -> str | None:
    """Only pillars whose words are still in the manifesto, so rewriting it changes them."""
    manifesto, _, today = facts.removeprefix("Manifesto:\n").partition("\n\nToday's facts:\n")
    whole = _squash(manifesto)
    done = _find(r"Workouts done today: (.*)\.", today)
    planned = _find(r"if they feel like it: (.*)\.", today)
    if done:
        body = ("You already moved today. Let that be enough.", f"{done}, done today")
    elif planned:
        body = ("Show up for it. Go for strong, not for perfect.", f"{planned} today")
    else:
        body = ("Take the long way home. Twenty minutes counts.", None)
    coffee = "Coffee and cafés" in (_find(r"Ahead of pace this month: (.*)\.", today) or "")
    saved: list[tuple[str, str, str, str | None]] = [
        (
            "Money",
            "Make the coffee at home. Lisbon gets closer."
            if coffee
            else "Bored is not a reason to buy. Lisbon is.",
            "I stop paying for being bored",
            None,
        ),
        ("Love", "Call your mom today, even for five minutes.", "I call my mom", None),
        ("Body", body[0], "it makes me feel strong", body[1]),
        ("Mind", "Twenty pages tonight, phone in the other room.", "I put the phone down", None),
    ]
    pillars = [
        {
            "name": name,
            "today_line": line,
            "source_quote": "" if reason else quote,
            "reason": reason or "",
        }
        for name, line, quote, reason in saved
        if _squash(quote) in whole
    ]
    return json.dumps({"pillars": pillars}) if pillars else None


# Food


def _food(user: User, facts: str) -> str | None:
    text = facts.lower()
    items = [
        {
            "name": words[0],
            "calories": kcal,
            "protein_g": protein,
            "carbs_g": carbs,
            "fat_g": fat,
            "veg_servings": veg,
        }
        for words, (kcal, protein, carbs, fat, veg) in FOODS
        if any(_has(text, w) for w in words)
    ]
    total = sum(i["calories"] for i in items)
    return json.dumps({"items": items, "total": total, "confidence": 0.8}) if items else None


def _food_insight(user: User, facts: str) -> str | None:
    return _food_week(facts) if facts.startswith("Days with meals") else _food_day(facts)


def _food_day(facts: str) -> str:
    latest = _find(r"latest at (\d+:\d+ [AP]M)", facts)
    protein = _find(r"Protein: about (\d+) g", facts)
    reference = _find(r"reference is about (\d+) g", facts)
    veg = _find(r"Vegetable servings: ([\d.]+)", facts)
    text = f"Your last meal was at {latest}." if latest else "A good start."
    if protein and reference:
        left = int(reference) - int(protein)
        text += (
            f" You're at about {protein} g of protein, with {left} g to your everyday reference."
            if left > 0
            else f" You've reached your protein reference with about {protein} g."
        )
    if veg and float(veg) < 3:
        text += " A big salad or roasted vegetables would round out your next plate."
    else:
        text += " Keep the next one within four hours and your energy stays even."
    return text


def _food_week(facts: str) -> str:
    late = _find(r"last meal came after 9:00 PM: (\d+) of", facts)
    heavy = _find(r"felt heavy or tired: (\d+ of \d+)", facts)
    protein = _find(r"Average protein: about (\d+) g", facts)
    days = _find(r"reference on (\d+) days", facts)
    text = ""
    if late and int(late):
        text = f"You ate after 9 PM on {late} {'day' if late == '1' else 'days'}"
        text += f", and {heavy} late meals felt heavy." if heavy else "."
        text += " Moving dinner an hour earlier is the easiest win this week."
    if protein and days:
        text += f" Protein averaged about {protein} g, reaching your reference on {days} days."
    return text.strip() or "Your meals were steady this week. Keep the same rhythm."


# Mail


def mail(user: User, now: datetime) -> tuple[str, list[dict[str, Any]]]:
    """A sample inbox summary: (headline, items)."""

    def item(
        n: int, hours: int, sender: str, subject: str, why: str, needs: bool,
        due: int | None = None, amount: int | None = None,
    ) -> dict[str, Any]:  # fmt: skip
        return {
            "id": f"demo-{n}",
            "sender": sender,
            "subject": subject,
            "why": why,
            "needs_you": needs,
            "due": (now + timedelta(days=due)).date().isoformat() if due else None,
            "amount": format_shekels(amount) if amount else None,
            "received_at": (now - timedelta(hours=hours)).isoformat(),
        }

    return (
        "Two things need you: the water bill, and Noa's question about Friday.",
        [
            item(1, 3, "City Water", "Your bill is ready", "Bill to pay", True, 6, 9600),
            item(2, 5, "Noa Levi", "Friday dinner?", "Asks if 8 PM works for you", True),
            item(3, 9, "Atlas Air", "Fares to Lisbon dropped", "On your wish list", False),
        ],
    )


_JOBS: dict[str, Callable[[User, str], str | None]] = {
    "categorize": _categorize,
    "reaction": _reaction,
    "money_insight": _money_insight,
    "pillars": _pillars,
    "food": _food,
    "food_insight": _food_insight,
    "day": _day,
}


def reply(user: User, job: str, content: object) -> str | None:
    answer = _JOBS.get(job)
    return answer(user, content) if answer and isinstance(content, str) else None
