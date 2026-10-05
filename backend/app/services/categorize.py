"""Pick a category for a quick-logged expense.

Order: the user's own "always sort here" rules, then a match on category names.
Anything else is left for the user to sort (the "Check" tag). Milestone 4 adds Claude here.
"""

import re
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app.models import Category, CategoryRule, User

LOW_CONFIDENCE = 0.7
_STOP_WORDS = {"and", "the", "out", "for"}


@dataclass(frozen=True)
class Guess:
    category: Category | None
    confidence: float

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

    matches = [
        c for c in categories.values() if any(_contains_words(text, k) for k in _name_keywords(c))
    ]
    if len(matches) == 1:
        return Guess(matches[0], 0.8)
    return Guess(None, 0.0)
