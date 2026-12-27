"""Amounts of money as a statement or an invoice writes them.

``read_amount`` is ``numbers.read_number`` with the marks that such documents put
after an amount taken off first: ``CR`` and ``DR``, ``OD`` for overdrawn, the
German ``H`` and ``S``, and ``C`` and ``D``.
"""

import re
from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal

from slm_ocr.pipeline.numbers import Ambiguous, read_number
from slm_ocr.pipeline.table_grid import Cell

# Longer than any amount of money, and short enough that no sum of them is
# rounded.
_MAX_DIGITS = 18
_MAX_CHARACTERS = 40

# After an amount: what it says of the side the amount is on. A single letter is
# taken only after an amount written with its cents.
_MARK = re.compile(
    r"""
    (?P<before> [0-9)€$£₹] | [0-9)] \s* (?:EUR|GBP|USD|INR|CHF) )
    \s* \(? (?P<mark> CR | DR | OD | O/D | Cr | Dr | cr | dr | od ) \.? \)? \s* \Z
    """,
    re.VERBOSE,
)
_LETTER_MARK = re.compile(
    r"""
    (?P<before> [.,][0-9]{2} \)? (?:\s* (?:EUR|GBP|USD|INR|CHF|€|£|\$|₹))? )
    \s* (?P<mark> [HSCD] ) \.? \s* \Z
    """,
    re.VERBOSE,
)
_CREDIT = frozenset({"CR", "H", "C"})


@dataclass(frozen=True)
class Amount:
    value: Decimal
    """As written: below zero with a minus sign or in brackets."""

    mark: str
    """``CR`` for a credit, ``DR`` for a debit or an overdrawn balance, and
    empty if none is written. It does not sign the value."""

    currency: str = ""
    """The sign or code written with it."""


def _without_mark(text: str) -> tuple[str, str]:
    """``text`` as a number to read, and the mark taken off its end."""
    body = text.strip()
    if len(body) > 4 and body.startswith("**") and body.endswith("**"):
        body = body[2:-2].strip()
    # A plus sign after the amount, as some statements write money in.
    if len(body) > 1 and body[-1] == "+" and body[-2].isdigit():
        body = body[:-1]
    if found := _MARK.search(body) or _LETTER_MARK.search(body):
        written = found["mark"].upper()
        return body[: found.end("before")], "CR" if written in _CREDIT else "DR"
    return body, ""


def figure_of(cell: Cell) -> str:
    """What of a cell a number may be read from. The one place that says so.

    Nothing of a cell with raised or struck text: a footnote's mark or a
    cancelled figure is no part of an amount."""
    text = cell.text
    return "" if "^" in text or "~~" in text else text


def grouped(shown: str, mark: str | None) -> str:
    """The figures of ``shown``, plain decimals, as a document with ``mark`` for
    its decimal mark writes them, so that they can be found on the page."""
    decimal = mark or "."
    group = "," if decimal == "." else "."

    def written(number: re.Match[str]) -> str:
        whole, _, rest = number[0].partition(".")
        said = f"{int(whole):,}".replace(",", group)
        return f"{said}{decimal}{rest}" if rest else said

    return re.sub(r"\d+(?:\.\d+)?", written, shown)


def read_amount(text: str, decimal_mark: str | None) -> Amount | None:
    """``text`` as an amount; ``None`` if it is not certainly one.

    ``decimal_mark`` is the document's. Without one, a mark before three digits
    is read as parting thousands: a caller that judges by such an amount has to
    ask whether it ``is_ambiguous``.
    """
    if len(text) > _MAX_CHARACTERS:
        return None
    body, mark = _without_mark(text)
    number = read_number(body, decimal_mark=decimal_mark)
    if isinstance(number, Ambiguous):
        number = number.grouped
    if number is None or number.percent:
        return None
    if len(number.value.as_tuple().digits) > _MAX_DIGITS:
        return None
    return Amount(number.value, mark, number.currency)


def decimals_of(amount: Amount) -> int:
    """How many decimals it is written with."""
    exponent = amount.value.as_tuple().exponent
    return max(-exponent, 0) if isinstance(exponent, int) else 0


def is_ambiguous(text: str) -> bool:
    """Whether ``text`` is an amount with one mark before three digits, which
    can part thousands or decimals."""
    return len(text) <= _MAX_CHARACTERS and isinstance(
        read_number(_without_mark(text)[0]), Ambiguous
    )


def decimal_mark_in(texts: Iterable[str]) -> str | None:
    """The decimal mark that the amounts in ``texts`` show, the one of most of
    them: written before the cents, or implied by two of the other. ``None`` if
    none shows one."""
    counts = {".": 0, ",": 0}
    for text in texts:
        body = _without_mark(text)[0]
        number = read_number(body)
        if number is None or isinstance(number, Ambiguous):
            continue
        if number.value.as_tuple().exponent != 0:
            last = max(body.rfind("."), body.rfind(","))
            counts[body[last]] += 1
        elif body.count(".") > 1 or body.count(",") > 1:
            counts["," if body.count(".") > 1 else "."] += 1
    if counts["."] == counts[","]:
        return None
    return max(counts, key=lambda mark: counts[mark])


def one_digit_apart(first: Decimal, second: Decimal) -> bool:
    """Whether two amounts without their signs differ as one slip of a digit
    does: one digit changed, added or left out, or two next to each other
    changed over."""
    places = -min(int(first.as_tuple().exponent), int(second.as_tuple().exponent), 0)
    a, b = (
        f"{abs(value):.{places}f}".replace(".", "").lstrip("0")
        for value in (first, second)
    )
    if len(a) == len(b):
        differ = [at for at, (x, y) in enumerate(zip(a, b, strict=True)) if x != y]
        if len(differ) == 1:
            return True
        return (
            len(differ) == 2
            and differ[1] == differ[0] + 1
            and a[differ[0]] == b[differ[1]]
            and a[differ[1]] == b[differ[0]]
        )
    short, long = sorted((a, b), key=len)
    if len(long) - len(short) != 1:
        return False
    return any(long[:at] + long[at + 1 :] == short for at in range(len(long)))
