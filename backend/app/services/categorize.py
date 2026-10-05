"""Pick a category for a quick-logged expense.

Order: the user's own "always sort here" rules, then Claude, then (if Claude isn't
available) a match on category names. Anything uncertain gets the "Check" tag.
"""

import re
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app.models import Category, CategoryRule, User
from app.services import agent, prompts

LOW_CONFIDENCE = 0.7
_STOP_WORDS = {"and", "the", "out", "for"}


@dataclass(frozen=True)
class Guess:
    category: Category | None
    confidence: float
    clean_name: str | None = None

    @property
    def needs_review(self) -> bool:
        return self.category is None or self.confidence < LOW_CONFIDENCE


def rule_pattern(name: str) -> str:
    return " ".join(name.lower().split())


def _contains_words(text: str, phrase: str) -> bool:
    return re.search(rf"(?<!\w){re.escape(phrase)}(?!\w)", text) is not None


def _name_keywords(category: Category) -> set[str]:
    words = re.findall(r"\w+", category.name.lower())
    keywords = {w for w in words if len(w) >= 4 and w not in _STOP_WORDS}
    # "Groceries" should also catch "grocery"; "cafés" should catch "cafe".
    keywords |= {w.removesuffix("ies") + "y" for w in keywords if w.endswith("ies")}
    keywords |= {w.removesuffix("s") for w in keywords if w.endswith("s") and len(w) > 4}
    keywords |= {w.replace("é", "e") for w in keywords}
    return keywords


def guess(db: DbSession, user: User, description: str) -> Guess:
    text = rule_pattern(description).replace("é", "e")
    categories = {
        c.id: c
        for c in db.scalars(
            select(Category).where(Category.user_id == user.id, Category.archived.is_(False))
        )
    }

    rules = db.scalars(select(CategoryRule).where(CategoryRule.user_id == user.id)).all()
    for rule in sorted(rules, key=lambda r: len(r.pattern), reverse=True):
        if rule.category_id in categories and _contains_words(text, rule.pattern):
            return Guess(categories[rule.category_id], 1.0)

    claude = ask_claude(db, user, description, list(categories.values()))
    if claude is not None:
        return claude

    matches = [
        c for c in categories.values() if any(_contains_words(text, k) for k in _name_keywords(c))
    ]
    if len(matches) == 1:
        return Guess(matches[0], 0.8)
    return Guess(None, 0.0)


def _schema(names: list[str]) -> dict[str, object]:
    return {
        "type": "object",
        "properties": {
            "clean_name": {"type": "string"},
            "category": {"type": "string", "enum": [*names, "none"]},
            "confidence": {"type": "number"},
        },
        "required": ["clean_name", "category", "confidence"],
        "additionalProperties": False,
    }


def ask_claude(
    db: DbSession, user: User, description: str, categories: list[Category]
) -> Guess | None:
    if not categories:
        return None
    names = [c.name for c in sorted(categories, key=lambda c: (c.sort_order, c.id))]
    content = "Categories: " + ", ".join(f'"{n}"' for n in names) + f"\nExpense: {description}"
    data = agent.ask_json(
        db,
        user,
        "categorize",
        system=prompts.CATEGORIZE,
        content=content,
        max_tokens=2000,
        schema=_schema(names),
    )
    if data is None:
        return None
    category = {c.name: c for c in categories}.get(str(data.get("category")))
    try:
        confidence = min(max(float(data.get("confidence", 0)), 0.0), 1.0)
    except (TypeError, ValueError):
        confidence = 0.0
    clean = " ".join(str(data.get("clean_name") or "").split())[:200] or None
    return Guess(category, confidence if category else 0.0, clean)
