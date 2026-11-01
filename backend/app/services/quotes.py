"""Real quotes that reminders can carry, with the author named.

Claude only picks one by id; it never writes or "remembers" a quote, so nothing is misquoted or
misattributed. Themes match the usual pillars; "life" fits any of them.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Quote:
    id: str
    text: str
    author: str
    themes: tuple[str, ...]


QUOTES: tuple[Quote, ...] = (
    Quote(
        "dillard-days",
        "How we spend our days is, of course, how we spend our lives.",
        "Annie Dillard",
        ("life", "mind"),
    ),
    Quote(
        "oliver-wild",
        "Tell me, what is it you plan to do with your one wild and precious life?",
        "Mary Oliver",
        ("life",),
    ),
    Quote(
        "oliver-geese",
        "You only have to let the soft animal of your body love what it loves.",
        "Mary Oliver",
        ("body", "love"),
    ),
    Quote(
        "lorde-care",
        "Caring for myself is not self-indulgence, it is self-preservation.",
        "Audre Lorde",
        ("love", "body"),
    ),
    Quote(
        "lamott-unplug",
        "Almost everything will work again if you unplug it for a few minutes, including you.",
        "Anne Lamott",
        ("mind", "body"),
    ),
    Quote(
        "rubin-daily",
        "What you do every day matters more than what you do once in a while.",
        "Gretchen Rubin",
        ("life", "body", "money"),
    ),
    Quote(
        "franklin-leak",
        "Beware of little expenses. A small leak will sink a great ship.",
        "Benjamin Franklin",
        ("money",),
    ),
    Quote(
        "epictetus-wants",
        "Wealth consists not in having great possessions, but in having few wants.",
        "Epictetus",
        ("money",),
    ),
    Quote(
        "alcott-storms",
        "I am not afraid of storms, for I am learning how to sail my ship.",
        "Louisa May Alcott",
        ("mind", "life"),
    ),
    Quote(
        "ashe-start",
        "Start where you are. Use what you have. Do what you can.",
        "Arthur Ashe",
        ("life", "body"),
    ),
    Quote(
        "walker-power",
        "The most common way people give up their power is by thinking they don't have any.",
        "Alice Walker",
        ("mind", "money"),
    ),
    Quote("lewis-friend", "What! You too? I thought I was the only one.", "C. S. Lewis", ("love",)),
    Quote(
        "aesop-kindness",
        "No act of kindness, no matter how small, is ever wasted.",
        "Aesop",
        ("love",),
    ),
    Quote(
        "brown-story",
        "Owning our story and loving ourselves through that process is the "
        "bravest thing we'll ever do.",
        "Brené Brown",
        ("love", "mind"),
    ),
    Quote(
        "angelou-creativity",
        "You can't use up creativity. The more you use, the more you have.",
        "Maya Angelou",
        ("mind", "life"),
    ),
    Quote(
        "hanh-present",
        "The present moment is filled with joy and happiness. If you are "
        "attentive, you will see it.",
        "Thich Nhat Hanh",
        ("mind", "love"),
    ),
    Quote(
        "ehrmann-universe",
        "You are a child of the universe, no less than the trees and the "
        "stars; you have a right to be here.",
        "Max Ehrmann",
        ("love", "mind"),
    ),
    Quote(
        "seneca-time",
        "It is not that we have a short time to live, but that we waste a lot of it.",
        "Seneca",
        ("life", "mind"),
    ),
    Quote(
        "thoreau-cost",
        "The cost of a thing is the amount of what I will call life which is "
        "required to be exchanged for it, immediately or in the long run.",
        "Henry David Thoreau",
        ("money",),
    ),
    Quote(
        "woolf-dine",
        "One cannot think well, love well, sleep well, if one has not dined well.",
        "Virginia Woolf",
        ("body", "love"),
    ),
    Quote(
        "rilke-patience",
        "Be patient toward all that is unsolved in your heart.",
        "Rainer Maria Rilke",
        ("mind", "love"),
    ),
)

BY_ID = {q.id: q for q in QUOTES}


def for_theme(theme: str) -> list[Quote]:
    """Quotes for a pillar name; anything without its own quotes gets the 'life' ones."""
    key = theme.strip().lower()
    matching = [q for q in QUOTES if key in q.themes]
    return matching or [q for q in QUOTES if "life" in q.themes]


def as_body(quote: Quote) -> str:
    return f"“{quote.text}” — {quote.author}"
