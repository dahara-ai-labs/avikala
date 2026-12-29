"""The tables of a result, and what their columns hold.

The checks, an export and a financial check are to read the same cells the same
way, so this is where it is said which elements are tables (``tables_of``) and
how a column reads as numbers (``column_reading``). ``table_grid.read_table``
gives the cells of one.
"""

import logging
import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from enum import StrEnum

from avikala.pipeline.numbers import (
    Ambiguous,
    Number,
    decimal_mark_of,
    is_blank,
    read_number,
)
from avikala.pipeline.table_grid import Cell, Table, read_table
from avikala.result import Element, ElementStatus, ElementType, Result, TextFormat

_log = logging.getLogger(__name__)


@dataclass(frozen=True)
class ElementTable:
    """An element that is a table, or holds one."""

    element: Element

    table: Table | None
    """``None`` if it was not read: the element failed or is empty, the table is
    past the limits of ``table_grid``, or it is part of a whole page's text."""


def tables_of(result: Result) -> list[ElementTable]:
    """``tables_in`` the elements of ``result``."""
    return tables_in(result.elements)


def tables_in(elements: Iterable[Element]) -> list[ElementTable]:
    """The ``elements`` that are tables or hold one, in reading order.

    A table is an element of type ``table``, or one of HTML that starts with a
    table's tag, as a region of no known type that was read as one does. An
    ``other`` element whose text holds a table, as a whole page's does, is listed
    with no ``table``. It raises for no element's text.
    """
    found: list[ElementTable] = []
    for element in sorted(elements, key=lambda element: element.reading_order):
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


def rows_above_values(table: Table) -> int:
    """The rows at the top whose words the checks take for headings: the header
    rows, or in a table that marks none, all rows above the first number that is
    no year. A table with no number at all marks no heading. It is wide on
    purpose: a word that says a column is not for adding counts from any of
    them."""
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


def heading_rows(table: Table) -> int:
    """The rows at the top that a reader sees as the head of the table: the
    header rows, or in a table that marks none, those that its values show to be
    one; 0 where they show none. No head is a small fault, and a wrong one hides
    or misnames data.

    The head is a row of words, years and dates in every column but the first,
    over a column of values (``_names_values``), in a table of three columns or
    more, with the titles and joined cells above it and a row of units below it.
    Three rows at most, never all."""
    if table.header_rows:
        return table.header_rows
    limit = min(_MAX_HEADING_ROWS, table.row_count - 1)
    for row in reversed(range(limit)):
        if _names_values(table, row) and all(
            _may_stand_above(table, higher) for higher in range(row)
        ):
            units = row + 1 < limit and _holds_only_units(table, row + 1)
            return row + 1 + units
    return 0


def _cells_in(table: Table, row: int) -> list[Cell]:
    """The cells that start in ``row`` and are not empty."""
    return [c for c in table.cells if c.row == row and not is_blank(c.text)]


def _names_values(table: Table, row: int) -> bool:
    """Whether ``row`` holds a word, a year or a date in every column but the
    first and those that are empty throughout, and in one of these columns most
    of what stands below is values."""
    filled = {
        column
        for cell in table.cells
        if cell.column_span < table.column_count and not is_blank(cell.text)
        for column in range(cell.column, cell.column + cell.column_span)
    }
    # Two columns do not say whether they are a list with prices or a form.
    if len(filled) < 3:
        return False
    headed = sorted(filled - {0})
    for column in headed:
        cell = table.at(row, column)
        if cell is None or is_blank(cell.text) or _is_a_value(cell):
            return False
    # A title over the whole table names no column.
    if any(c.column_span == table.column_count for c in _cells_in(table, row)):
        return False

    def mostly_values(column: int) -> bool:
        below = [
            _is_a_value(cell)
            for cell in table.cells
            if cell.column == column
            and cell.row > row
            and not (is_blank(cell.text) or _is_unit(cell.text))
        ]
        return 2 * sum(below) > len(below)

    return any(map(mostly_values, headed))


def _may_stand_above(table: Table, row: int) -> bool:
    """Whether ``row``, above the row that names the columns, is part of the head:
    it is empty, or holds no value and a cell joined over several columns."""
    cells = _cells_in(table, row)
    return not cells or (
        any(cell.column_span > 1 for cell in cells) and not any(map(_is_a_value, cells))
    )


def _holds_only_units(table: Table, row: int) -> bool:
    cells = _cells_in(table, row)
    return bool(cells) and all(_is_unit(cell.text) for cell in cells)


def _is_a_value(cell: Cell) -> bool:
    """Whether ``cell`` states a number or an amount, with or without a mark, and
    no year."""
    if states_amount(cell):
        return True
    plain = (p.text for p in cell.parts if p.position is None and not p.struck)
    return _holds_a_value("".join(plain).strip() if cell.parts else cell.text)


def _holds_a_value(text: str) -> bool:
    """Whether ``text`` is a number or an amount, or holds one, and is no year."""
    if _SCALED.search(text):
        return True
    number = read_number(text)
    if number is None:
        # Two amounts in one cell, or one beside a word.
        return any(
            _PARTED_DIGITS.search(word) and read_number(word) is not None
            for word in text.split()
        )
    return not (
        isinstance(number, Number)
        and not (number.places or number.currency or number.percent)
        and is_year(str(number.value))
    )


def _is_unit(text: str) -> bool:
    """Whether ``text`` states only a currency, a scale or ``%``."""
    number = read_number(text)
    if number is not None:  # ``1,000 EUR``.
        read = number.grouped if isinstance(number, Ambiguous) else number
        return bool(read.currency) and read.value in (1_000, 1_000_000)
    rest = _MONEY_OR_SCALE.sub("", text.lower())
    return not rest.strip(" .,'\u2019()[]/-")


def years_head_amounts(table: Table) -> bool:
    """Whether the first row of a table that marks no header can be read as its
    heading: what stands after its first column is plain years, and every figure
    below a year is written with two decimals."""
    if table.header_rows:
        return False
    top = [
        cell
        for cell in table.cells
        if cell.row == 0 and cell.column > 0 and not is_blank(cell.text)
    ]
    columns = {at for c in top for at in range(c.column, c.column + c.column_span)}
    below = (
        read_number(c.text if c.figure is None else c.figure)
        for c in table.cells
        if c.row > 0 and c.column in columns
    )
    return (
        bool(top)
        and all(is_year(cell.text) for cell in top)
        and all(n is None or (isinstance(n, Number) and n.places == 2) for n in below)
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
    top = rows_above_values(table)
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
