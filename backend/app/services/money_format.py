"""Turning what people type into agorot, and agorot back into ₪ text."""

import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

MAX_AGOROT = 100_000_000  # ₪1,000,000. Anything larger is almost certainly a typo.

# An amount: optional ₪, digits with optional thousands commas, optional decimals.
_AMOUNT = re.compile(
    r"(?<![\w.])₪?\s*(\d{1,3}(?:,\d{3})+|\d+)(?:[.,](\d{1,2}))?\s*(?:₪|nis|ils|shekels?)?(?![\w.])",
    re.I,
)


class ParseError(ValueError):
    pass


@dataclass(frozen=True)
class QuickLog:
    description: str
    amount: int  # agorot


def parse_amount(text: str) -> int:
    """'18', '₪18.50', '1,200' -> agorot."""
    match = _AMOUNT.fullmatch(text.strip())
    if not match:
        raise ParseError("Enter an amount, like 18 or 18.50.")
    return _to_agorot(match)


def parse_budget(text: str) -> int:
    """A budget may be zero or blank (no budget yet): '' -> 0, '₪1,200' -> 120000."""
    if not text.strip() or text.strip() in {"0", "₪0"}:
        return 0
    return parse_amount(text)


def parse_quick_log(text: str) -> QuickLog:
    """'coffee 18', '18 coffee', 'taxi home ₪32.50' -> description and agorot."""
    text = " ".join(text.split())
    matches = list(_AMOUNT.finditer(text))
    if not matches:
        raise ParseError('Add an amount, like "coffee 18".')
    # Prefer an amount at the end ("coffee 18"), else the start ("18 coffee").
    match = matches[-1] if matches[-1].end() == len(text) else matches[0]
    description = (text[: match.start()] + " " + text[match.end() :]).strip(" -–,:")
    if not description:
        raise ParseError('Add what it was, like "coffee 18".')
    return QuickLog(description=" ".join(description.split()), amount=_to_agorot(match))


def _to_agorot(match: re.Match[str]) -> int:
    whole, fraction = match.group(1).replace(",", ""), match.group(2) or "0"
    try:
        agorot = int(Decimal(f"{whole}.{fraction.ljust(2, '0')}") * 100)
    except InvalidOperation as exc:
        raise ParseError("That amount doesn't look right.") from exc
    if agorot <= 0:
        raise ParseError("The amount has to be more than ₪0.")
    if agorot > MAX_AGOROT:
        raise ParseError("That's more than ₪1,000,000. Check the amount.")
    return agorot


def format_shekels(agorot: int) -> str:
    """12000 -> '₪120', 1850 -> '₪18.50', 120000 -> '₪1,200'."""
    whole, cents = divmod(abs(agorot), 100)
    text = f"₪{whole:,}" + (f".{cents:02d}" if cents else "")
    return "-" + text if agorot < 0 else text


def clean_name(description: str) -> str:
    return description[:1].upper() + description[1:]
