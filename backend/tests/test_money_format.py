import pytest

from app.services.money_format import ParseError, format_shekels, parse_amount, parse_quick_log


@pytest.mark.parametrize(
    ("text", "description", "agorot"),
    [
        ("coffee 18", "coffee", 1800),
        ("18 coffee", "coffee", 1800),
        ("Taxi home ₪32.50", "Taxi home", 3250),
        ("sushi with friends 160", "sushi with friends", 16000),
        ("rent 4,500", "rent", 450000),
        ("coffee 18,5", "coffee", 1850),
        ("  wolt   delivery 100 ", "wolt delivery", 10000),
        ("7up 6", "7up", 600),
        ("bus 5.9 nis", "bus", 590),
    ],
)
def test_quick_log_parsing(text: str, description: str, agorot: int) -> None:
    parsed = parse_quick_log(text)
    assert (parsed.description, parsed.amount) == (description, agorot)


@pytest.mark.parametrize("text", ["coffee", "18", "coffee 0", "car 2000000"])
def test_quick_log_rejects(text: str) -> None:
    with pytest.raises(ParseError):
        parse_quick_log(text)


def test_parse_amount() -> None:
    assert parse_amount("₪40") == 4000
    assert parse_amount("1,200") == 120000
    with pytest.raises(ParseError):
        parse_amount("forty")


@pytest.mark.parametrize(
    ("agorot", "text"), [(120000, "₪1,200"), (1850, "₪18.50"), (1800, "₪18"), (5, "₪0.05")]
)
def test_format_shekels(agorot: int, text: str) -> None:
    assert format_shekels(agorot) == text
