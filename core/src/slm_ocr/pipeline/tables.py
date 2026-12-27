"""The tables of a result, and what their columns hold.

The checks, an export and a financial check are to read the same cells the same
way, so this is where it is said which elements are tables (``tables_of``) and
how a column reads as numbers (``column_reading``). ``table_grid.read_table``
gives the cells of one.
"""

import logging
import re
from dataclasses import dataclass
from enum import StrEnum

from slm_ocr.pipeline.numbers import (
    Ambiguous,
    Number,
    decimal_mark_of,
    is_blank,
    read_number,
)
from slm_ocr.pipeline.table_grid import Table, read_table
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
        or (read_number(cell.text) is not None and not is_year(cell.text))
    )
    return next(with_values, 0)


def decimal_marks(table: Table, column: int) -> tuple[str, ...]:
    """The decimal marks to read the ambiguous numbers of ``column`` with: the
    one its numbers show, or ``.`` if none is ambiguous, or else both ``.`` and
    ``,``. One under which the column would be written to different numbers of
    places, where the other writes it to one, is not a reading of it."""
    if shown := decimal_mark_of(table, [column]):
        return (shown,)
    texts = [
        cell.text
        for cell in table.cells
        if cell.column == column and cell.row >= table.header_rows
    ]
    if not any(isinstance(read_number(text), Ambiguous) for text in texts):
        return (".",)
    even = tuple(
        mark
        for mark in (".", ",")
        if len(
            {
                number.places
                for text in texts
                if isinstance(number := read_number(text, decimal_mark=mark), Number)
            }
        )
        == 1
    )
    return even or (".", ",")


class Certainty(StrEnum):
    """How sure the reading of a cell of a column is."""

    CERTAIN = "certain"
    AMBIGUOUS = "ambiguous"
    """It is a number, and what it is worth is not certain: its mark can part
    thousands or decimals, or it is in a unit that is not understood."""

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
    cells = tuple(
        _column_cell(cell.row, cell.text, marks, scale)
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
        decimal_mark=decimal_mark_of(table, [column])
        or (marks[0] if len(marks) == 1 and _has_ambiguous(table, column) else None),
        currency=None if len(currencies) > 1 else "".join(currencies),
        percent=bool(numbers) and all(number.percent for number in numbers),
        scale=scale,
    )


def _has_ambiguous(table: Table, column: int) -> bool:
    return any(
        isinstance(read_number(cell.text), Ambiguous)
        for cell in table.cells
        if cell.column == column
    )


def _column_cell(
    row: int, text: str, marks: tuple[str, ...], scale: int | None
) -> ColumnCell:
    if is_blank(text):
        return ColumnCell(row, text, Certainty.BLANK, None)
    number = read_number(text, decimal_mark=marks[0] if len(marks) == 1 else None)
    if isinstance(number, Number) and scale is not None:
        return ColumnCell(row, text, Certainty.CERTAIN, number)
    if number is None and not _SCALED.search(text):
        return ColumnCell(row, text, Certainty.NOT_A_NUMBER, None)
    return ColumnCell(row, text, Certainty.AMBIGUOUS, None)
