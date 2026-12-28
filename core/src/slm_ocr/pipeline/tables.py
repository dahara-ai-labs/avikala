"""The tables of a result, and what their columns hold.

The checks, an export and a financial check are to read the same cells the same
way, so this is where it is said which elements are tables (``tables_of``) and
how a column reads as numbers (``column_reading``). ``table_grid.read_table``
gives the cells of one.
"""

import logging
import re
from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum

from slm_ocr.pipeline.numbers import (
    Ambiguous,
    Number,
    decimal_mark_of,
    is_blank,
    read_number,
)
from slm_ocr.pipeline.table_grid import Cell, Table, read_table
from slm_ocr.result import Element, ElementStatus, ElementType, Result, TextFormat

_log = logging.getLogger(__name__)


@dataclass(frozen=True)
class ElementTable:
    """An element that is a table, or holds one."""

    element: Element

    table: Table | None
    """``None`` if it was not read: the element failed or is empty, the table is
    past the limits of ``table_grid``, or it is part of a whole page's text."""


def tables_of(result: Result) -> list[ElementTable]:
    """The elements of ``result`` that are tables or hold one, in reading order.

    A table is an element of type ``table``, or one of HTML that starts with a
    table's tag, as a region of no known type that was read as one does. An
    ``other`` element whose text holds a table, as a whole page's does, is listed
    with no ``table``. It raises for no element's text.
    """
    found: list[ElementTable] = []
    for element in sorted(result.elements, key=lambda element: element.reading_order):
        try:
            if _is_table(element):
                text_format = element.text_format or TextFormat.HTML
                found.append(
                    ElementTable(element, read_table(element.text or "", text_format))
                )
            elif _holds_a_table(element):
                found.append(ElementTable(element, None))
        except Exception as error:
            # The type alone: a message could quote the document.
            _log.warning("a table could not be read: %s", type(error).__name__)
            found.append(ElementTable(element, None))
    return found


def _is_table(element: Element) -> bool:
    if element.type is ElementType.TABLE:
        return True
    return element.text_format is TextFormat.HTML and (element.text or "").startswith(
        "<table"
    )


def _holds_a_table(element: Element) -> bool:
    if element.type is not ElementType.OTHER or element.status is ElementStatus.FAILED:
        return False
    text = element.text or ""
    return "<table" in text.lower() or (
        read_table(text, TextFormat.MARKDOWN) is not None
    )


def is_year(text: str) -> bool:
    return re.fullmatch(r"(?:19|20)[0-9]{2}", text) is not None


# A figure that says an amount: with decimals or a group, or of three digits.
_AMOUNT = re.compile(r"[0-9][.,][0-9]{2}|[0-9]{3}")


def states_amount(cell: Cell) -> bool:
    """Whether a marked cell states an amount, though none may be read from it:
    such a cell heads no column. ``£000`` and ``Q1`` with a note do."""
    base = "".join(part.text for part in cell.parts if part.position is None).strip()
    if not _AMOUNT.search(base):
        return False
    values = [base] if read_number(base) is not None else base.split()
    return all(
        read_number(value) is not None and not is_year(value) for value in values
    )


def heading_rows(table: Table) -> int:
    """The rows at the top that head the columns: the header rows, or in a table
    that marks none, the rows with no number but years. A table with no number at
    all marks no heading."""
    if table.header_rows:
        return table.header_rows
    with_values = (
        cell.row
        for cell in table.cells
        if _SCALED.search(cell.text)
        or states_amount(cell)
        or (
            read_number(cell.figure or "") is not None
            and not is_year(cell.figure or "")
        )
    )
    return next(with_values, 0)


# A head has no more rows than this where nothing marks it.
_MAX_HEADING_ROWS = 3

_YEARS = range(1900, 2100)
_SCALE_NUMBERS = (1_000, 1_000_000)


def number_heading_rows(table: Table) -> int:
    """The rows to take for header rows in a table that marks none, because they
    head its columns with numbers: the top rows, three at most, that look like
    headings, up to the last of them that holds a number or names a unit. 0 if
    the table marks its header rows or no such row holds a number. A row of
    words below one with a number must name a unit, or it ends the head."""
    if table.header_rows:
        return 0
    rows = 0
    for row in range(min(_MAX_HEADING_ROWS, table.row_count)):
        cells = [c for c in table.cells if c.row == row and c.column > 0]
        if not _looks_like_heading(cells):
            break
        if any(_number_in(_unmarked(cell)) is not None for cell in cells):
            rows = row + 1
        elif rows:
            written = [c.text for c in cells if not is_blank(c.text)]
            if any(_is_unit(text) for text in written):
                rows = row + 1
            elif written:
                break
    return rows


def _is_unit(text: str) -> bool:
    """Whether ``text`` states only a currency, a scale or ``%``."""
    rest = _MONEY_OR_SCALE.sub("", text.lower())
    return not rest.strip(" .,'\u2019()[]/-")


def _unmarked(cell: Cell) -> str:
    """The text of ``cell`` without what is raised, lowered or struck."""
    if not cell.parts:
        return cell.text
    plain = (p.text for p in cell.parts if p.position is None and not p.struck)
    return "".join(plain).strip()


def _number_in(text: str) -> Number | None:
    """``text`` as a number, its mark before three digits read as parting
    thousands."""
    read = read_number(text)
    return read.grouped if isinstance(read, Ambiguous) else read


def _looks_like_heading(cells: list[Cell]) -> bool:
    """Whether ``cells``, those of a row after the first column, hold only what
    heads a column: words, dates, years in order, column numbers rising by one,
    or a scale such as ``1,000 EUR``. A row with an amount never does."""
    columns: list[int] = []
    years: list[Decimal] = []
    scales: list[str] = []
    for cell in cells:
        text = _unmarked(cell)
        number = _number_in(text)
        if number is None:
            if any(_states_an_amount(word) for word in text.split()):
                return False
            continue
        plain = not (number.percent or number.marker or number.places)
        bare = plain and not number.currency
        digits = text.strip("*()[] ")
        if bare and isinstance(read_number(text), Number) and number.value in _YEARS:
            years.append(number.value)
            continue
        if plain and number.value in _SCALE_NUMBERS:
            # Without a currency it is a scale only where it is said twice.
            if not number.currency:
                scales.append(text)
        elif bare and digits.isdigit() and len(digits) < 3:
            columns.append(int(digits))
        else:
            return False
    if scales and not (len(scales) > 1 and len(set(scales)) == 1):
        return False
    # A head runs its years one way, and may run them again for a second group.
    order = list(dict.fromkeys(years))
    if order not in (sorted(order), sorted(order, reverse=True)):
        return False
    rising = list(range(columns[0], columns[0] + len(columns))) if columns else []
    return not columns or (len(columns) > 1 and columns == rising)


def _states_an_amount(word: str) -> bool:
    return (
        _AMOUNT.search(word) is not None
        and read_number(word) is not None
        and not is_year(word)
    )


def decimal_marks(table: Table, column: int) -> tuple[str, ...]:
    """The decimal marks to read the ambiguous numbers of ``column`` with: the
    one that its numbers prove (``numbers.decimal_mark_of``), or ``.`` if none
    is ambiguous, or else both ``.`` and ``,``.

    Whole numbers prove nothing, and nor does the number of places that each
    mark would give: ``1.250`` above ``2`` can be either of two numbers.
    """
    if shown := decimal_mark_of(table, [column]):
        return (shown,)
    ambiguous = any(
        isinstance(read_number(cell.figure or ""), Ambiguous)
        for cell in table.cells
        if cell.column == column and cell.row >= table.header_rows
    )
    return (".", ",") if ambiguous else (".",)


# Digits in groups of three parted by a plain space, which is also what parts two
# numbers; by a space that does not break a line, which does not; and by any
# mark.
_PLAIN_GROUPS = re.compile(r"[0-9] [0-9]{3}")
_KEPT_GROUPS = re.compile("[0-9][\u00a0\u2009\u202f][0-9]{3}")
_PARTED_DIGITS = re.compile("[0-9][.,'\u2019\u00a0\u2009\u202f][0-9]")
# A whole number in brackets and nothing else: an amount taken away, or a note's
# mark, or a year.
_BARE_BRACKETS = re.compile(r"(?:\*\*)?\(\s*[0-9]+\s*\)(?:\*\*)?")


def unproven(table: Table, column: int) -> Callable[[str], bool]:
    """Whether a text of ``column`` reads as a number only by a guess that nothing
    in the column bears out:

    - digits grouped by plain spaces with nothing after a decimal mark, as
      ``12 500``, unless a number of the column shows that it groups with spaces:
      one with decimals, as ``1 265,30``, or with spaces that do not break;
    - a whole number alone in brackets, as ``(1)``, unless the column has a
      bracketed amount, which can only be a negative one.
    """
    numbers = [
        (figure, number)
        for cell in table.cells
        if cell.column == column
        and cell.row >= table.header_rows
        and (figure := cell.figure)
        and (number := read_number(figure)) is not None
    ]
    spaced = any(
        _KEPT_GROUPS.search(text)
        or (_PLAIN_GROUPS.search(text) and isinstance(number, Number) and number.places)
        for text, number in numbers
    )
    negative = any(
        "(" in text and ")" in text and _is_amount(text, number)
        for text, number in numbers
    )

    def is_unproven(text: str) -> bool:
        if _BARE_BRACKETS.fullmatch(text.strip()):
            return not negative
        if spaced or not _PLAIN_GROUPS.search(text):
            return False
        number = read_number(text)
        return isinstance(number, Number) and not number.places

    return is_unproven


def _is_amount(text: str, number: Number | Ambiguous) -> bool:
    read = number.grouped if isinstance(number, Ambiguous) else number
    return bool(_PARTED_DIGITS.search(text) or read.currency or read.percent)


class Certainty(StrEnum):
    """How sure the reading of a cell of a column is."""

    CERTAIN = "certain"
    AMBIGUOUS = "ambiguous"
    """It is a number, and what it is worth is not certain: its mark can part
    thousands or decimals, it is one only by a guess that nothing in its column
    bears out (``unproven``), or it is in a unit that is not understood."""

    NOT_A_NUMBER = "not_a_number"
    BLANK = "blank"
    """Empty, a dash or ``nil``."""


@dataclass(frozen=True)
class ColumnCell:
    row: int
    """0 for the first row of the table."""

    text: str
    certainty: Certainty

    number: Number | None
    """The value as written, if the certainty is ``CERTAIN``, and else
    ``None``. It is not multiplied by the column's ``scale``, and ``CR`` and
    ``DR`` do not sign it."""


@dataclass(frozen=True)
class Column:
    column: int
    """0 for the first column of the table."""

    heading: tuple[str, ...]
    """The texts of the heading rows over it, from the top."""

    cells: tuple[ColumnCell, ...]
    """The cells that start in this column below the heading rows."""

    decimal_mark: str | None
    """``.`` or ``,`` if the column settles which its numbers use."""

    currency: str | None
    """The sign or code written with its numbers, or else in its heading; empty
    if there is none, and ``None`` if there are several."""

    percent: bool
    """Whether its numbers are all percentages."""

    scale: int | None
    """What the heading over it or the table's caption says its values are to be
    multiplied by: 1 if they say nothing, and ``None`` if they say something that
    is not understood, such as two scales."""


_SCALES = {
    r"thousands?|tausend|tsd|milliers|miles|000s?": 1_000,
    r"lakhs?|lacs?": 100_000,
    r"millions?|millionen|mio|mn": 1_000_000,
    r"crores?": 10_000_000,
    r"billions?|milliarden|mrd|bn": 1_000_000_000,
}
_MONEY = r"(?:[$€£₹¥]|\b(?:usd|eur|gbp|inr|chf|jpy)\b|\brs\b\.?)"
# A scale word, or the short form of one beside a currency: ``in thousands``,
# ``'000``, ``€m``, ``USD bn``, ``k€``, ``TEUR``, ``₹ Cr``.
_SCALE = re.compile(
    "|".join(
        [
            *(rf"(?<![a-z0-9.,])(?:{words})(?![a-z0-9])" for words in _SCALES),
            r"['\u2019]000",
            rf"{_MONEY}\s*(?:k|m|b|cr)\b",
            rf"\b(?:k|m|t)\s*{_MONEY}",
            r"\bteur\b|\bkeur\b",
        ]
    )
)
_SHORT = {"k": 1_000, "t": 1_000, "m": 1_000_000, "b": 1_000_000_000}


_MONEY_OR_SCALE = re.compile(rf"{_SCALE.pattern}|{_MONEY}|\bin\b|000|%")


def _scale_of(word: str) -> int:
    for words, scale in _SCALES.items():
        if re.fullmatch(words, word):
            return scale
    if word.endswith("000"):
        return 1_000
    if word.endswith("cr"):
        return 10_000_000
    if word in ("teur", "keur"):
        return 1_000
    letter = re.sub(rf"{_MONEY}|\s", "", word)
    return _SHORT[letter]


# A number with a word after it that multiplies it.
_SCALED = re.compile(
    r"[0-9][.,]?\s*(?:crores?|cr|lakhs?|lacs?|k|m|mn|bn|b|million|billion|thousand"
    r"|mio|mrd|tsd)\b\.?\s*\Z",
    re.IGNORECASE,
)
_CURRENCY_IN_HEADING = re.compile(r"[$€£₹¥]|\b(?:USD|EUR|GBP|INR|CHF|JPY)\b")


def column_reading(table: Table, column: int) -> Column:
    """What ``column`` of ``table`` holds, read as the checks read it."""
    top = heading_rows(table)
    above = (table.at(row, column) for row in range(top))
    heading = tuple(dict.fromkeys(cell.text for cell in above if cell is not None))
    marks = decimal_marks(table, column)
    scales = {
        _scale_of(found[0])
        for text in (*heading, table.caption)
        for found in _SCALE.finditer(text.lower())
    }
    scale = 1 if not scales else scales.pop() if len(scales) == 1 else None
    is_unproven = unproven(table, column)
    cells = tuple(
        _column_cell(cell, marks, scale, is_unproven(cell.figure or ""))
        for cell in table.cells
        if cell.column == column and cell.row >= top
    )
    numbers = [cell.number for cell in cells if cell.number is not None]
    currencies = {number.currency for number in numbers} - {""}
    if not currencies:
        currencies = {
            found for text in heading for found in _CURRENCY_IN_HEADING.findall(text)
        }
    return Column(
        column=column,
        heading=heading,
        cells=cells,
        decimal_mark=decimal_mark_of(table, [column]),
        currency=None if len(currencies) > 1 else "".join(currencies),
        percent=bool(numbers) and all(number.percent for number in numbers),
        scale=scale,
    )


def _column_cell(
    cell: Cell, marks: tuple[str, ...], scale: int | None, unsure: bool
) -> ColumnCell:
    row, text = cell.row, cell.text
    if is_blank(text):
        return ColumnCell(row, text, Certainty.BLANK, None)
    mark = marks[0] if len(marks) == 1 else None
    number = read_number(cell.figure or "", decimal_mark=mark)
    if isinstance(number, Number) and scale is not None and not unsure:
        return ColumnCell(row, text, Certainty.CERTAIN, number)
    if number is None and not _SCALED.search(text):
        return ColumnCell(row, text, Certainty.NOT_A_NUMBER, None)
    return ColumnCell(row, text, Certainty.AMBIGUOUS, None)
