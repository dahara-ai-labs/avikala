"""Reading a table's cell as a decimal number, only where that is certain.

Numbers are written in many forms: ``1,265.30``, ``1.265,30``, ``1 265,30``,
``(120.00)``, ``-5``, ``€ 0,05``, ``12 %``. One form cannot be read alone:
``1,265`` and ``1.265`` have one mark before three digits, which can part
thousands or decimals. Such a number is ``Ambiguous`` unless the other cells of
its column say which mark they use for decimals. A number with a zero in front,
such as ``000123``, is an identifier and not a number. Digits on two lines are
not one number. Only the digits 0 to 9 are
digits: a circled, superscript or subscript one is not. A number with a word
after it that multiplies it, such as ``12k`` or ``5 lakh``, is not read. The text
is never changed.
"""

import re
from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from functools import lru_cache

from avikala.pipeline.table_grid import Table

# Longer than any amount; a cell past it is not read, which bounds the digits of
# every number and so the arithmetic on them.
_MAX_CHARACTERS = 40

# Among the dashes: U+2013, U+2014 and U+2212, the minus sign.
_BLANK = frozenset({"", "-", "--", "\u2013", "\u2014", "\u2212", "nil"})

# A footnote's mark after a number, as a recogniser writes it. A star, a dagger
# or a letter is one after any number. A figure, raised or in brackets, is one
# only after a number written with a mark, such as an amount: after a whole
# number it may be a power or a second number.
_FOOTNOTE = re.compile(
    r"""
    \s* (?:
        [*†‡§]+
      | \$ \s* \^ \{? [a-z*†‡]{1,3} \}? \s* \$
      | \[ [0-9a-z]{1,3} \]
      | \( [a-z] \)
    ) \s* \Z
    """,
    re.VERBOSE,
)
_FIGURE_FOOTNOTE = re.compile(
    r"""
    \s* (?:
        [\u00b9\u00b2\u00b3\u2070\u2074-\u2079]+
      | \$ \s* \^ \{? [0-9]{1,2} \}? \s* \$
      | (?<=\s) \( [1-9] \)
    ) \s* \Z
    """,
    re.VERBOSE,
)

_CURRENCY = r"US\$|A\$|C\$|[$€£¥₹₩₽¢]|USD|EUR|GBP|INR|JPY|CHF|CNY|AUD|CAD|SGD|Rs\.?"
_CURRENCY_FIRST = re.compile(rf"\A(?:{_CURRENCY})\s*")
_CURRENCY_LAST = re.compile(rf"\s*(?:{_CURRENCY})\Z")
_MARKER = re.compile(r"\s*\b(?P<marker>CR|DR|Cr|Dr)\.?\Z")
_RUPEES = frozenset({"₹", "Rs", "Rs.", "INR"})
_MINUS = "-\u2212\u2013"  # A hyphen, a minus sign and an en dash.

# The body of a number, its signs and words taken off.
# A space, the three kinds that do not break a line, and an apostrophe.
_GROUP_MARKS = "[ \u00a0\u2009\u202f\u2019']"
_SPACED = re.compile(
    rf"[1-9][0-9]{{0,2}}(?:{_GROUP_MARKS}[0-9]{{3}})+(?:(?P<mark>[.,])[0-9]+)?"
)
_DIGITS = re.compile("[0-9]+")
_PLAIN = re.compile(r"[0-9]*(?:[.,][0-9]+)?")
_GROUPED = {
    # By the grouping mark: groups of three, or for a comma those of India.
    ",": re.compile(
        r"[1-9][0-9]{0,2}(?:,[0-9]{3})+|[1-9][0-9]?(?:,[0-9]{2})+,[0-9]{3}"
    ),
    ".": re.compile(r"[1-9][0-9]{0,2}(?:\.[0-9]{3})+"),
}


@dataclass(frozen=True)
class Number:
    value: Decimal

    places: int
    """The digits after the decimal mark."""

    percent: bool = False

    currency: str = ""
    """The sign or code written with it; empty if none."""

    marker: str = ""
    """``CR`` or ``DR``, if written with it. It does not sign the value."""


@dataclass(frozen=True)
class Ambiguous:
    """A number with one mark before three digits."""

    grouped: Number
    """The mark read as parting thousands."""

    decimal: Number
    """The mark read as the decimal mark."""

    mark: str
    """``,`` or ``.``."""


def is_blank(text: str) -> bool:
    """Whether a cell states nothing: empty, a dash or ``nil``."""
    return text.strip().lower() in _BLANK


def has_footnote(text: str) -> bool:
    """Whether a footnote's mark, which ``read_number`` passes over, ends
    ``text``."""
    return _footnote(_unbolded(text)) is not None


def _unbolded(text: str) -> str:
    text = text.strip()
    if len(text) > 4 and text.startswith("**") and text.endswith("**"):
        return text[2:-2].strip()
    return text


def read_number(
    text: str, *, decimal_mark: str | None = None
) -> Number | Ambiguous | None:
    """``text`` as a number; ``None`` if it is not certainly one.

    ``decimal_mark`` is the table's, ``.`` or ``,``, and settles only what would
    be ``Ambiguous`` without it.
    """
    found = _read(text)
    if found is None:
        return None
    number, _ = found
    if isinstance(number, Ambiguous) and decimal_mark is not None:
        return number.decimal if decimal_mark == number.mark else number.grouped
    return number


def decimal_mark_of(table: Table, columns: Iterable[int]) -> str | None:
    """The decimal mark that the numbers of ``columns``, below the header rows,
    show they use: ``None`` if none shows one, or they show both.

    Only those columns are read, so that a date, a position or a code in another
    says nothing of an amount.
    """
    wanted = set(columns)
    shown = {
        found[1]
        for cell in table.cells
        if cell.column in wanted
        and cell.row >= table.header_rows
        and (found := _read(cell.figure or ""))
    } - {None}
    return shown.pop() if len(shown) == 1 else None


def _read(text: str) -> tuple[Number | Ambiguous, str | None] | None:
    """``text`` as a number, with the decimal mark that it shows."""
    return None if len(text) > _MAX_CHARACTERS else _read_short(text)


# A check reads a cell once for each total it may be part of.
@lru_cache(maxsize=4096)
def _read_short(text: str) -> tuple[Number | Ambiguous, str | None] | None:
    text = _unbolded(text)
    while mark := _footnote(text):
        text = text[: mark.start()]
    marker = ""
    if found := _MARKER.search(text):
        marker, text = found["marker"].upper(), text[: found.start()]
    negative, percent, currency, body = False, False, "", text
    signed = False
    while True:
        before = body
        if not percent and body.endswith("%"):
            percent, body = True, body[:-1].rstrip()
        if not currency and (found := _CURRENCY_FIRST.match(body)):
            currency, body = found[0].strip(), body[found.end() :]
        if not currency and (found := _CURRENCY_LAST.search(body)):
            currency, body = found[0].strip(), body[: found.start()]
        if not signed:
            if len(body) > 2 and body[0] == "(" and body[-1] == ")":
                signed, negative, body = True, True, body[1:-1].strip()
            elif body[:1] and body[0] in _MINUS + "+":
                signed, negative = True, body[0] != "+"
                body = body[1:].lstrip()
            elif body[-1:] and body[-1] in _MINUS:
                signed, negative, body = True, True, body[:-1].rstrip()
        if body == before:
            break
    read = _body(body)
    if read is None:
        return None
    digits, ambiguous_mark, shown = read

    def number(written: str) -> Number:
        value = Decimal(written)
        places = -int(value.as_tuple().exponent)
        # Not for a zero, which has no sign to lose.
        value = -value if negative and value else value
        return Number(value, places, percent, currency, marker)

    # ``Cr`` is also a crore, ten million: it is a credit only after an amount
    # written with its cents, and never after a sum in rupees.
    if marker == "CR" and (currency in _RUPEES or len(digits.partition(".")[2]) != 2):
        return None
    try:
        if ambiguous_mark is None:
            return number(digits), shown
        grouped = number(digits.replace(".", ""))
        return Ambiguous(grouped, number(digits), ambiguous_mark), None
    except InvalidOperation:  # What no rule above foresaw is not a number.
        return None


def _footnote(text: str) -> re.Match[str] | None:
    """The footnote's mark at the end of ``text``."""
    if mark := _FOOTNOTE.search(text):
        return mark
    mark = _FIGURE_FOOTNOTE.search(text)
    before = text[: mark.start()] if mark else ""
    return mark if "," in before or "." in before else None


def _body(body: str) -> tuple[str, str | None, str | None] | None:
    """The digits of ``body`` with ``.`` as the decimal mark, the mark if it is
    ambiguous, and the decimal mark that ``body`` shows."""
    if spaced := _SPACED.fullmatch(body):
        mark = spaced["mark"]
        digits = re.sub(_GROUP_MARKS, "", body).replace(",", ".")
        return digits, None, mark
    commas, points = body.count(","), body.count(".")
    if commas and points:
        decimal = "," if body.rfind(",") > body.rfind(".") else "."
        group = "." if decimal == "," else ","
        head, _, tail = body.rpartition(decimal)
        if not _DIGITS.fullmatch(tail) or not _GROUPED[group].fullmatch(head):
            return None
        return f"{head.replace(group, '')}.{tail}", None, decimal
    if commas > 1 or points > 1:
        group = "," if commas > 1 else "."
        if not _GROUPED[group].fullmatch(body):
            return None
        return body.replace(group, ""), None, "." if group == "," else ","
    if not body or not _PLAIN.fullmatch(body):
        return None
    mark = "," if commas else "." if points else None
    head, _, tail = body.partition(mark) if mark else (body, "", "")
    if len(head) > 1 and head.startswith("0"):
        return None
    if mark is None:
        return head, None, None
    digits = f"{head or '0'}.{tail}"
    if len(tail) == 3 and 1 <= len(head) <= 3 and head != "0":
        return digits, mark, None
    return digits, None, mark
