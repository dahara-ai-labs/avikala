"""Checks of the tables of a result: their shape, and the totals they state.

``check_result`` is the library function; ``check_table`` checks one table. They
read and never change the text. A false mark costs more than a missed fault, so a
rule marks only what the table itself makes plain, and everything else is left
alone or ``not_judged``.

A **finding** says that something is wrong:

- a row with another number of columns than most rows, a header that does not fit
  the body, a table that seems cut off, a span over a cell from above, and a row
  of which every amount is two amounts;
- a total that does not add up.

A **total** is checked only where the table states one, by a row whose label says
so or a column headed by no more than that it is one. It ``holds``, or it
``does_not_hold`` (which is also a finding), or it is ``not_judged``. It does not
hold only if it is one plain sum of the values above or beside it and every other
reading is ruled out: see ``_why_not``. A total that does not add up can be the
document's own mistake.

No message quotes the document's words, only its numbers. Work is bounded: a
table past the limits of ``table_grid`` is not read, and past ``_MAX_TOTAL_CELLS``
a stated total is ``not_judged``.
"""

import logging
import re
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum
from functools import cached_property
from itertools import accumulate

from pydantic import BaseModel, ConfigDict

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

# The stated totals of a table that are judged, and its total columns. With the
# limits of the grid, they bound the work on a table.
_MAX_TOTAL_CELLS = 200
_MAX_TOTAL_COLUMNS = 8

# No label, heading or cell of two numbers is longer.
_MAX_WORDS_CHARACTERS = 100

_TOTAL_WORDS = (
    "total|totals|subtotal|sub-total|sub total|grand total|sum|summe|zwischensumme"
    "|gesamtsumme|sous-total|totaal|totale|totales"
)
# A total that says no more than that it is one, and in what currency.
_BARE_TOTAL = re.compile(
    rf"(?:{_TOTAL_WORDS})(?: ?\((?:usd|eur|gbp|inr|jpy|chf|[$€£¥₹])\))?"
)
_NAMED_TOTAL = re.compile(
    r"(?:total|subtotal|sub-total|grand total|sous-total) .+"
    r"|.+ (?:total|totals|subtotal|sub-total)"
)

# Words that say values are not to be added. A list of words cannot be complete,
# so no rule rests on one alone.
_RATIO_WORDS = (
    r"%|percent|prozent|pourcentage|\bshare\b|anteil|\brates?\b|ratio|\bper\b|/"
    r"|price|preis|prix|precio|prijs|prezzo|average|\bavg\b|\bmean\b|median"
    r"|durchschnitt|schnitt|moyenne|promedio|gemiddeld|yield|density"
)
_NOT_ADDED_HEADING = re.compile(
    rf"{_RATIO_WORDS}|\byear\b|\bdate\b|\bage\b|margin|\bid\b|\bcode\b|#|balance"
    r"|cumulative|index|score|\brank\b|growth|\bmax\b|\bmin\b|\btop \d|selected"
    r"|largest|\bmain\b|\bmajor\b|\brange\b|\bwas\b|\btime\b|duration|\bhh\b"
)
_NOT_ADDED_ACROSS = re.compile(r"qty|quantity|menge|hours|units")
# In the label of a row among those of a total.
_NOT_ADDED_ROW = re.compile(
    rf"{_RATIO_WORDS}|of which|thereof|davon|\bdont\b|waarvan|di cui|includ|\bin[ck]l"
    r"|enthalten|\bexcl|\bless\b|minus|abz[uü]g|deduct|discount|rebate|voucher"
    r"|coupon|skonto|rabatt|remise|ristourne|descuento|sconto|korting|refund"
    r"|\bcredit|\bpaid\b|deposit|advance|received|\bdue\b|\btax|withh|\bvat\b"
    r"|mwst|\bust\b|\btva\b|\biva\b|\bbtw\b|\bgst\b|provision|depreciation"
    r"|amorti[sz]|impairment|allowance|\bmemo\b|\bnote\b|\bitems?\b|\bcount\b"
    r"|number of|\bno\. of\b|\bqty\b|quantity|\bhours\b|\bpoints\b|\bnet\b|gross"
    r"|profit|margin|balance|opening|closing|brought|carried|forward|cumulative"
    r"|ebit"
)
_NOT_ADDED_TOTAL = re.compile(
    rf"{_RATIO_WORDS}|\bnet\b|return|comprehensive|includ|\bin[ck]l|\bexcl|of which"
    r"|\btop \d"
)
# A row whose cells hold two values on purpose.
_PAIRS = re.compile(r"range|\bmin\b|\bmax\b|\bwas\b|\bnow\b|\bfrom\b|\bto\b|\bbis\b")
_CURRENCY_CODE = re.compile(r"USD|EUR|GBP|INR|JPY|CHF|CNY|AUD|CAD|SGD")

_MAY_BE = "The document may itself be wrong, or a figure may have been misread"


class Reason(StrEnum):
    ROW_LENGTH = "row_length"
    HEADER_MISMATCH = "header_mismatch"
    CUT_OFF = "cut_off"
    SPAN_OVERLAP = "span_overlap"
    TWO_NUMBERS = "two_numbers"
    TOTAL_DOES_NOT_ADD_UP = "total_does_not_add_up"


class Answer(StrEnum):
    HOLDS = "holds"
    DOES_NOT_HOLD = "does_not_hold"
    NOT_JUDGED = "not_judged"


class Sums(StrEnum):
    """What a stated total is the total of."""

    ROWS = "rows"
    """Values above it in its column, or below it for a total at the top."""

    COLUMNS = "columns"
    """Values beside it in its row."""


class _Model(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class TableFinding(_Model):
    """Something of a table that is wrong. Rows and columns are counted from
    1."""

    reason: Reason
    rows: tuple[int, ...]
    columns: tuple[int, ...]
    message: str
    expected: str
    found: str


class TableTotal(_Model):
    """A total that a table states, and whether it adds up. Rows and columns are
    counted from 1."""

    answer: Answer
    sums: Sums

    row: int
    column: int
    """Where the total is stated."""

    stated: str
    """Its value, as a plain decimal number."""

    sum: str | None
    """What the values add up to; ``None`` if nothing was added."""

    added: tuple[int, ...]
    """The rows, or the columns, of the values in ``sum``."""

    why_not: str | None
    """Why it was not judged."""


class TableChecked(_Model):
    findings: tuple[TableFinding, ...]
    totals: tuple[TableTotal, ...]


class _Place(_Model):
    element_id: str
    page: int
    bounding_box: tuple[float, float, float, float]


class Finding(TableFinding, _Place):
    pass


class Total(TableTotal, _Place):
    pass


class Report(_Model):
    """What the checks found in the tables of a result."""

    tables: int
    """The tables that were checked."""

    not_read: tuple[str, ...]
    """The elements that hold a table, or are one, that was not checked: failed,
    empty, too large, part of a whole page's text, or one the check failed on."""

    findings: tuple[Finding, ...]
    totals: tuple[Total, ...]


def check_result(result: Result) -> Report:
    """Check every table of ``result``. It raises for no table's text."""
    findings: list[Finding] = []
    totals: list[Total] = []
    not_read: list[str] = []
    tables = 0
    for element in sorted(result.elements, key=lambda element: element.reading_order):
        try:
            found = _checked_element(element)
        except _NotReadError:
            not_read.append(element.id)
            continue
        except Exception as error:
            # The type alone: a message could quote the document.
            _log.warning("a table could not be checked: %s", type(error).__name__)
            not_read.append(element.id)
            continue
        if found is None:
            continue
        tables += 1
        place = {
            "element_id": element.id,
            "page": element.page,
            "bounding_box": element.bounding_box,
        }
        findings += (
            Finding.model_validate(finding.model_dump() | place)
            for finding in found.findings
        )
        totals += (
            Total.model_validate(total.model_dump() | place) for total in found.totals
        )
    return Report(
        tables=tables,
        not_read=tuple(not_read),
        findings=tuple(findings),
        totals=tuple(totals),
    )


def _checked_element(element: Element) -> TableChecked | None:
    """What was found in the table that ``element`` is; ``None`` if it holds no
    table. Raises ``_NotReadError`` if it holds one that cannot be read."""
    if _is_table(element):
        table = read_table(element.text or "", element.text_format or TextFormat.HTML)
        if table is None:
            raise _NotReadError
        return check_table(table)
    if _holds_a_table(element):
        raise _NotReadError
    return None


class _NotReadError(Exception):
    pass


def _is_table(element: Element) -> bool:
    if element.type is ElementType.TABLE:
        return True
    # A region of no known type that was read as a table.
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


def check_table(table: Table) -> TableChecked:
    """Check one table."""
    reading = _Reading(table)
    totals = [*_row_totals(reading), *_column_totals(reading)]
    findings = [*_shape(reading), *_two_numbers(reading)]
    findings += (
        _does_not_add_up(total)
        for total in totals
        if total.answer is Answer.DOES_NOT_HOLD
    )
    return TableChecked(findings=tuple(findings), totals=tuple(totals))


def _does_not_add_up(total: TableTotal) -> TableFinding:
    expected = str(total.sum)  # What was not added is not judged.
    by_rows = total.sums is Sums.ROWS
    what = _named("row" if by_rows else "column", total.added)
    if not by_rows:
        what += " of the row"
    return TableFinding(
        reason=Reason.TOTAL_DOES_NOT_ADD_UP,
        rows=tuple(sorted({*total.added, total.row})) if by_rows else (total.row,),
        columns=(total.column,)
        if by_rows
        else tuple(sorted({*total.added, total.column})),
        message=f"The total in row {total.row}, column {total.column} is stated as "
        f"{total.stated}, but {what} add up to {expected}. {_MAY_BE} or be missing.",
        expected=expected,
        found=total.stated,
    )


def _named(what: str, numbers: Sequence[int]) -> str:
    """``rows 2 to 4`` or ``rows 2, 5 and 7``."""
    first, last = numbers[0], numbers[-1]
    if len(numbers) > 2 and last - first == len(numbers) - 1:
        return f"{what}s {first} to {last}"
    *others, last = map(str, numbers)
    return f"{what}s {', '.join(others)} and {last}"


def _words(text: str) -> str:
    """``text`` as a label or heading is compared."""
    text = text[:_MAX_WORDS_CHARACTERS]
    return " ".join(text.lower().split()).strip(" :*.†‡¹²³")


def _total_label(text: str) -> str | None:
    """``bare`` or ``named`` if ``text`` says that it labels a total."""
    if len(text) > _MAX_WORDS_CHARACTERS:
        return None
    words = _words(text)
    if _BARE_TOTAL.fullmatch(words):
        return "bare"
    if _NAMED_TOTAL.fullmatch(words):
        return "named"
    return None


def _is_year(text: str) -> bool:
    return re.fullmatch(r"(?:19|20)[0-9]{2}", text) is not None


# What one place holds for a sum: a number, nothing, or what cannot be read.
@dataclass(frozen=True)
class _Value:
    number: Number | None = None
    unreadable: bool = False


_NOTHING = _Value()
_UNREADABLE = _Value(unreadable=True)


@dataclass(frozen=True)
class _Label:
    text: str
    column: int


class _Reading:
    """A table with what the checks ask of it more than once."""

    def __init__(self, table: Table) -> None:
        self.table = table
        self._marks: dict[int, tuple[str, ...]] = {}
        self._values: dict[tuple[int, str], list[_Value]] = {}

    @cached_property
    def rows(self) -> list[list[Cell]]:
        """The cells that start in each row."""
        rows: list[list[Cell]] = [[] for _ in range(self.table.row_count)]
        for cell in self.table.cells:
            rows[cell.row].append(cell)
        return rows

    @cached_property
    def covering(self) -> list[int]:
        """For each row, the cells that cover a place of it."""
        covering = [0] * self.table.row_count
        for cell in self.table.cells:
            for row in range(cell.row, cell.row + cell.row_span):
                covering[row] += 1
        return covering

    @cached_property
    def labels(self) -> dict[int, _Label]:
        """For each row, its first cell that states something and is no
        number."""
        labels: dict[int, _Label] = {}
        for cell in self.table.cells:
            if (
                cell.row not in labels
                and not is_blank(cell.text)
                and read_number(cell.text) is None
            ):
                labels[cell.row] = _Label(cell.text, cell.column)
        return labels

    @cached_property
    def first_row_to_add(self) -> int:
        """The first row after the header rows, or in a table that marks none,
        after the rows at the top with no number at all."""
        if self.table.header_rows:
            return self.table.header_rows
        with_numbers = (
            cell.row for cell in self.table.cells if read_number(cell.text) is not None
        )
        return next(with_numbers, self.table.row_count)

    @cached_property
    def heading_rows(self) -> int:
        """The header rows, or in a table that marks none, the rows at the top
        with no number but years."""
        if self.table.header_rows:
            return self.table.header_rows
        with_values = (
            cell.row
            for cell in self.table.cells
            if read_number(cell.text) is not None and not _is_year(cell.text)
        )
        return next(with_values, self.table.row_count)

    @cached_property
    def headings(self) -> list[list[str]]:
        """For each column, the texts of the heading rows over it."""
        headings: list[list[str]] = [[] for _ in range(self.table.column_count)]
        for cell in self.table.cells:
            if cell.row < self.heading_rows:
                for column in range(cell.column, cell.column + cell.column_span):
                    headings[column].append(cell.text)
        return headings

    def heading(self, columns: Iterable[int]) -> str:
        return " ".join(
            _words(text) for column in columns for text in self.headings[column]
        )

    @cached_property
    def mixes_currencies(self) -> bool:
        """Whether a column lists several currencies, so that no sum of the
        table's other columns can be trusted."""
        codes: dict[int, set[str]] = {}
        for cell in self.table.cells:
            if _CURRENCY_CODE.fullmatch(cell.text):
                codes.setdefault(cell.column, set()).add(cell.text)
        return any(len(found) > 1 for found in codes.values())

    def marks(self, column: int) -> tuple[str, ...]:
        """The decimal marks to read the ambiguous numbers of ``column`` with:
        the one the column shows, or else each, so that no answer rests on a
        guess. One under which the column would be written to different numbers
        of places, where the other writes it to one, is not a reading of it."""
        if column not in self._marks:
            self._marks[column] = self._marks_of(column)
        return self._marks[column]

    def _marks_of(self, column: int) -> tuple[str, ...]:
        if shown := decimal_mark_of(self.table, [column]):
            return (shown,)
        texts = [
            cell.text
            for cell in self.table.cells
            if cell.column == column and cell.row >= self.table.header_rows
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
                    if isinstance(
                        number := read_number(text, decimal_mark=mark), Number
                    )
                }
            )
            == 1
        )
        return even or (".", ",")

    def values(self, column: int, mark: str) -> list[_Value]:
        """What each row adds to a sum of ``column``. A cell that spans counts
        once, where it starts."""
        if (column, mark) not in self._values:
            self._values[column, mark] = [
                self._value(row, column, mark) for row in range(self.table.row_count)
            ]
        return self._values[column, mark]

    def _value(self, row: int, column: int, mark: str) -> _Value:
        cell = self.table.at(row, column)
        if cell is None or cell.row != row or is_blank(cell.text):
            return _NOTHING
        number = read_number(cell.text, decimal_mark=mark)
        if cell.column != column:
            # A number over several columns belongs to no one of them for certain.
            return _NOTHING if number is None else _UNREADABLE
        if not isinstance(number, Number):
            return _UNREADABLE
        return _Value(number)


# Shape.


def _finding(
    reason: Reason,
    row: int,
    message: str,
    *,
    expected: str,
    found: str,
    columns: tuple[int, ...] = (),
) -> TableFinding:
    return TableFinding(
        reason=reason,
        rows=(row + 1,),
        columns=columns,
        message=message,
        expected=expected,
        found=found,
    )


def _shape(reading: _Reading) -> Iterable[TableFinding]:
    table = reading.table
    for row in sorted(set(table.clipped)):
        yield _finding(
            Reason.SPAN_OVERLAP,
            row,
            f"A cell in row {row + 1} spans columns that a cell from above covers: "
            "the merged cells are wrong.",
            expected="cells that do not overlap",
            found="two cells over one place",
        )
    for row in sorted(set(table.overhanging)):
        yield _finding(
            Reason.CUT_OFF,
            row,
            f"A cell in row {row + 1} spans more rows than the table has: rows may "
            "be missing.",
            expected="as many rows as the cell spans",
            found="fewer",
        )
    last = reading.rows[-1]
    if (
        table.column_count > 1
        and len(last) == 1
        and last[0].column_span == 1
        and _total_label(last[0].text) == "bare"
    ):
        yield _finding(
            Reason.CUT_OFF,
            table.row_count - 1,
            "The last row is the label of a total with no value: the table may be "
            "cut off.",
            expected="a value",
            found="none",
        )
    yield from _lengths(reading)


def _has_values(reading: _Reading, row: int) -> bool:
    """Whether ``row`` holds a number after its first cell, as a row of a table
    does and a note does not."""
    return any(read_number(cell.text) is not None for cell in reading.rows[row][1:])


def _lengths(reading: _Reading) -> Iterable[TableFinding]:
    table = reading.table
    widths = table.widths
    # A row that one cell covers is a section or note row, or an empty one.
    judged = [row for row in range(table.row_count) if reading.covering[row] > 1]
    if len(judged) < 2:
        return
    counts = Counter(widths[row] for row in judged)
    common = max(counts, key=lambda width: (counts[width], width))
    odd = [row for row in judged if widths[row] != common]
    if odd and counts[common] * 2 <= len(judged):
        if rows := [row + 1 for row in odd if _has_values(reading, row)]:
            yield TableFinding(
                reason=Reason.ROW_LENGTH,
                rows=tuple(rows),
                columns=(),
                message="The rows have no common length: cells may be missing or "
                "added.",
                expected=f"{common} columns",
                found="rows of several lengths",
            )
        return
    for row in odd:
        found = f"{widths[row]} columns"
        expected = f"{common} columns"
        if row < table.header_rows:
            # Only the row of headings directly over the body, one column out: a
            # title over several columns is no fault of the reading.
            if row == table.header_rows - 1 and abs(widths[row] - common) == 1:
                yield _finding(
                    Reason.HEADER_MISMATCH,
                    row,
                    f"Header row {row + 1} has {widths[row]} columns where most rows "
                    f"have {common}: the headings may not stand over their values.",
                    expected=expected,
                    found=found,
                )
        elif not _has_values(reading, row):
            continue
        elif widths[row] < common and row == table.row_count - 1:
            yield _finding(
                Reason.CUT_OFF,
                row,
                f"The last row has {widths[row]} columns where most rows have "
                f"{common}: the table may be cut off.",
                expected=expected,
                found=found,
            )
        else:
            yield _finding(
                Reason.ROW_LENGTH,
                row,
                f"Row {row + 1} has {widths[row]} columns where most rows have "
                f"{common}: a cell may be missing or added, or two read as one.",
                expected=expected,
                found=found,
            )


def _two_amounts(text: str) -> bool:
    """Whether ``text`` is two amounts or more, written alike."""
    if len(text) > _MAX_WORDS_CHARACTERS or read_number(text) is not None:
        return False
    tokens = text.split()
    # A number in brackets after one that is not is a comparison.
    if len(tokens) < 2 or (
        not tokens[0].startswith("(")
        and any(token.startswith("(") for token in tokens[1:])
    ):
        return False
    forms: set[tuple[int, str]] = set()
    for token in tokens:
        number = read_number(token)
        if number is None or not ("," in token or "." in token):
            return False
        if isinstance(number, Ambiguous):
            forms.add((3, number.grouped.currency))
        else:
            forms.add((number.places, number.currency))
    return len(forms) == 1


def _two_numbers(reading: _Reading) -> Iterable[TableFinding]:
    """Rows read as one. A cell can hold two values on purpose, so a row is
    marked only if every number of it is two amounts, in two columns at least,
    and no other row is so: two rows written so are how the table is."""
    doubled: set[tuple[int, int]] = set()
    single: Counter[int] = Counter()
    twice: Counter[int] = Counter()
    for cell in reading.table.cells:
        if cell.header or cell.column_span != 1:
            continue
        if read_number(cell.text) is not None:
            single[cell.column] += 1
        elif _two_amounts(cell.text):
            doubled.add((cell.row, cell.column))
            twice[cell.column] += 1
    marked: list[tuple[int, list[Cell]]] = []
    for row, cells in enumerate(reading.rows):
        found = [cell for cell in cells if (row, cell.column) in doubled]
        label = reading.labels.get(row)
        if not (
            len(found) < 2
            or any(read_number(cell.text) is not None for cell in cells[1:])
            or (label and _PAIRS.search(_words(label.text)))
            or any(
                single[cell.column] < 2 or single[cell.column] <= twice[cell.column]
                for cell in found
            )
        ):
            marked.append((row, found))
    if len(marked) == 1:
        [(row, found)] = marked
        columns = tuple(cell.column + 1 for cell in found)
        yield _finding(
            Reason.TWO_NUMBERS,
            row,
            f"Every number in row {row + 1} is two numbers, where its columns have "
            "one: two rows may have been read as one.",
            columns=columns,
            expected="one number a cell",
            found="two",
        )


# Why a total that differs is not found wrong.


def _cannot_add(stated: Number, numbers: Sequence[Number]) -> str | None:
    every = (stated, *numbers)
    if any(number.percent for number in every):
        return "percentages are not added"
    if len({number.currency for number in every} - {""}) > 1:
        return "the values are in several currencies"
    if any(number.marker for number in every):
        return "the values are marked CR or DR"
    return None


def _explained(numbers: Sequence[Number], difference: Decimal) -> bool:
    """Whether the sum of ``numbers`` differs from the total by one or two of
    them left out, or taken away in place of added."""
    counts = Counter(number.value for number in numbers)
    for first in counts:
        for taken in (first, first * 2):  # Left out, or subtracted.
            rest = difference - taken
            if not rest:
                return True
            for second in (rest, rest / 2):
                if counts[second] > (second == first):
                    return True
    return False


def _why_not(stated: Number, numbers: Sequence[Number], total: Decimal) -> str | None:
    """Why ``total``, the sum of ``numbers``, differing from ``stated`` does not
    show a fault; ``None`` if it does."""
    if why := _cannot_add(stated, numbers):
        return why
    if any(number.places != stated.places for number in numbers):
        return "the values are written to different numbers of places"
    values = [number.value for number in numbers]
    if min(values) <= stated.value <= max(values):
        return "it lies among the values, as an average or a rate does"
    difference = total - stated.value
    # What figures that are each rounded to the places printed can differ by.
    if abs(difference) <= Decimal(len(numbers)).scaleb(-stated.places) / 2:
        return "it differs by no more than rounding can explain"
    if _explained(numbers, difference):
        return "one or two of the values may be left out of it or taken from it"
    return None


@dataclass(frozen=True)
class _Judged:
    """A stated total under one decimal mark."""

    answer: Answer
    stated: Number
    added: tuple[int, ...] = ()
    sum: Decimal | None = None
    why_not: str | None = None

    def total(self, sums: Sums, row: int, column: int) -> TableTotal:
        return TableTotal(
            answer=self.answer,
            sums=sums,
            row=row + 1,
            column=column + 1,
            stated=f"{self.stated.value:f}",
            sum=None if self.sum is None else f"{self.sum:f}",
            added=tuple(at + 1 for at in self.added),
            why_not=self.why_not,
        )


def _settled(under_each_mark: Sequence[_Judged]) -> _Judged:
    """One answer from that under each mark: it holds if it does under one, and
    does not only if it does not under all."""
    for answer in (Answer.HOLDS, Answer.NOT_JUDGED):
        for judged in under_each_mark:
            if judged.answer is answer:
                return judged
    return under_each_mark[0]


def _not_judged(stated: Number, why_not: str) -> _Judged:
    return _Judged(Answer.NOT_JUDGED, stated, why_not=why_not)


def _total(numbers: Iterable[Number]) -> Decimal:
    return sum((number.value for number in numbers), Decimal(0))


# Totals of rows.


@dataclass(frozen=True)
class _Item:
    row: int
    number: Number
    is_total: bool = False


def _open_items(items: list[_Item], total: _Item) -> list[_Item]:
    """``items``, what a later total can be made of, after ``total``: it takes
    the place of what it is the total of."""
    block = _block(items)
    running = Decimal(0)
    matched: int | None = None
    for start in range(len(items) - 1, -1, -1):
        running += items[start].number.value
        if running == total.number.value and len(items) - start > 1:
            matched = start
    if matched is None:
        matched = block if block < len(items) else 0
    return [*items[:matched], total]


def _block(items: Sequence[_Item]) -> int:
    """Where the items after the last total start."""
    block = len(items)
    while block and not items[block - 1].is_total:
        block -= 1
    return block


def _runs(items: Sequence[_Item]) -> Iterable[tuple[Sequence[_Item], Decimal]]:
    """Every run of ``items`` up to the last, with its sum."""
    running = Decimal(0)
    for start in range(len(items) - 1, -1, -1):
        running += items[start].number.value
        yield items[start:], running


def _unlabelled_subtotals(rows: Sequence[int], values: Sequence[Decimal]) -> set[int]:
    """The ``rows`` whose value is the sum of two or more next to it, above or
    below, and so may be a total that no label gives away."""
    before = [Decimal(0), *accumulate(values)]
    first: dict[Decimal, int] = {}
    last: dict[Decimal, int] = {}
    for at, running in enumerate(before):
        first.setdefault(running, at)
        last[running] = at
    return {
        row
        for at, (row, value) in enumerate(zip(rows, values, strict=True))
        if value
        and (
            first.get(before[at] - value, at) <= at - 2
            or last.get(before[at + 1] + value, 0) >= at + 3
        )
    }


class _RowTotals:
    """Judges the total rows of a table."""

    def __init__(self, reading: _Reading, rows: dict[int, str]) -> None:
        self.reading = reading
        self.rows = rows
        """The total rows, and whether each label is ``bare`` or ``named``."""

        self._subtotals: dict[tuple[int, str], set[int]] = {}

    def judged(self, row: int, column: int, stated: Number, mark: str) -> _Judged:
        reading = self.reading
        values = reading.values(column, mark)
        items: list[_Item] = []
        data: list[_Item] = []
        unreadable = labelled = False
        for above in range(reading.first_row_to_add, row):
            # A row that one cell covers is a section or note row.
            if reading.covering[above] < 2:
                continue
            value = values[above]
            if above in self.rows:
                if value.number is not None:
                    items = _open_items(items, _Item(above, value.number, True))
                continue
            unreadable = unreadable or value.unreadable
            if value.number is None:
                continue
            label = reading.labels.get(above)
            labelled = labelled or bool(
                label and _NOT_ADDED_ROW.search(_words(label.text))
            )
            item = _Item(above, value.number)
            items.append(item)
            data.append(item)

        without_years = data
        while without_years and _is_year(str(without_years[0].number.value)):
            without_years = without_years[1:]
        everything = _total(item.number for item in data)
        for added, total in (
            *_runs(items),
            (data, everything),
            (without_years, _total(item.number for item in without_years)),
        ):
            if added and total == stated.value:
                rows = tuple(item.row for item in added)
                return _Judged(Answer.HOLDS, stated, rows, total)
        if not data and not items:
            return self._judged_from_below(row, column, stated, mark)

        parts = [
            part
            for part in (items[_block(items) :], items, without_years)
            if len(part) > 1
        ]
        if not parts:
            return _not_judged(stated, "fewer than two values to add")
        sums = [_total(item.number for item in part) for part in parts]
        nearest = min(range(len(parts)), key=lambda at: abs(sums[at] - stated.value))
        added, total = parts[nearest], sums[nearest]
        why_not = _cannot_add(stated, [item.number for item in added])
        why_not = why_not or self._why_not_these(
            row, column, mark, unreadable, labelled
        )
        for part, part_total in zip(parts, sums, strict=True):
            why_not = why_not or _why_not(
                stated, [item.number for item in part], part_total
            )
        answer = Answer.DOES_NOT_HOLD if why_not is None else Answer.NOT_JUDGED
        rows = tuple(item.row for item in added)
        return _Judged(answer, stated, rows, total, why_not)

    def _why_not_these(
        self, row: int, column: int, mark: str, unreadable: bool, labelled: bool
    ) -> str | None:
        """What the table says against adding the values above ``row``."""
        reading = self.reading
        if unreadable:
            return "a value above could not be read as a number"
        if reading.mixes_currencies:
            return "the table lists several currencies"
        if _NOT_ADDED_HEADING.search(reading.heading([column])):
            return "the column's heading says its values are not for adding"
        if _NOT_ADDED_TOTAL.search(_words(reading.labels[row].text)):
            return "the total's label says it is not a plain sum"
        if labelled:
            return "a label above says its row is not one to add"
        if any(above < row for above in self._subtotals_of(row, mark)):
            return "a row above may be a subtotal without a label"
        return None

    def _subtotals_of(self, row: int, mark: str) -> set[int]:
        """The rows that may be subtotals without a label: in each column that
        ``row`` states a number in, their value is the sum of values next to
        it."""
        reading = self.reading
        found: set[int] | None = None
        for column in range(reading.labels[row].column + 1, reading.table.column_count):
            if reading.values(column, mark)[row].number is None:
                continue
            if (column, mark) not in self._subtotals:
                self._subtotals[column, mark] = self._subtotals_in(column, mark)
            here = self._subtotals[column, mark]
            found = here if found is None else found & here
            if not found:
                break
        return found or set()

    def _subtotals_in(self, column: int, mark: str) -> set[int]:
        reading = self.reading
        values = reading.values(column, mark)
        rows: list[int] = []
        numbers: list[Decimal] = []
        for row in range(reading.first_row_to_add, reading.table.row_count):
            number = values[row].number
            if number and row not in self.rows and reading.covering[row] > 1:
                rows.append(row)
                numbers.append(number.value)
        return _unlabelled_subtotals(rows, numbers)

    def _judged_from_below(
        self, row: int, column: int, stated: Number, mark: str
    ) -> _Judged:
        """A total with no value above it: it holds if rows below add up to it,
        and else is not judged."""
        values = self.reading.values(column, mark)
        below: list[int] = []
        running = Decimal(0)
        for under in range(row + 1, self.reading.table.row_count):
            if under in self.rows:
                break
            number = values[under].number
            if number and self.reading.covering[under] > 1:
                below.append(under)
                running += number.value
                if running == stated.value:
                    return _Judged(Answer.HOLDS, stated, tuple(below), running)
        return _not_judged(
            stated, "no values above it, and those below do not show what it sums"
        )


def _row_totals(reading: _Reading) -> list[TableTotal]:
    table = reading.table
    total_rows = {
        row: kind
        for row, label in reading.labels.items()
        if row >= table.header_rows and (kind := _total_label(label.text))
    }
    judge = _RowTotals(reading, total_rows)
    totals: list[TableTotal] = []
    for row in sorted(total_rows):
        for cell in reading.rows[row]:
            if cell.column <= reading.labels[row].column:
                continue
            if read_number(cell.text) is None:
                continue
            marks = reading.marks(cell.column)
            stated = [read_number(cell.text, decimal_mark=mark) for mark in marks]
            readings = [
                (mark, number)
                for mark, number in zip(marks, stated, strict=True)
                if isinstance(number, Number)
            ]
            if len(totals) < _MAX_TOTAL_CELLS:
                judged = _settled(
                    [
                        judge.judged(row, cell.column, number, mark)
                        for mark, number in readings
                    ]
                )
            else:
                judged = _not_judged(
                    readings[0][1], "the table states more totals than are judged"
                )
            totals.append(judged.total(Sums.ROWS, row, cell.column))
    return _corroborated(totals, total_rows)


def _corroborated(
    totals: list[TableTotal], total_rows: dict[int, str]
) -> list[TableTotal]:
    """A total with a name, such as ``Total assets``, may be a figure of its own
    in a list of figures. It is found wrong only in a table where another total
    adds up two values or more, which shows that its rows are for adding."""
    if any(total.answer is Answer.HOLDS and len(total.added) > 1 for total in totals):
        return totals
    unsupported = {
        "answer": Answer.NOT_JUDGED,
        "why_not": "its label names a figure, and no other total shows that the "
        "rows are for adding",
    }
    return [
        total.model_copy(update=unsupported)
        if total.answer is Answer.DOES_NOT_HOLD and total_rows[total.row - 1] == "named"
        else total
        for total in totals
    ]


# Totals of columns.


@dataclass(frozen=True)
class _Set:
    """Columns that a total in one column may be the total of: those from
    ``start`` to before ``stop``, all of them, or only the other total columns or
    all but those."""

    start: int
    stop: int
    kind: str  # "all", "parts" or "totals".

    def columns(self, total_columns: frozenset[int]) -> tuple[int, ...]:
        every = range(self.start, self.stop)
        if self.kind == "all":
            return tuple(every)
        wanted = self.kind == "totals"
        return tuple(at for at in every if (at in total_columns) is wanted)


def _column_sets(column: int, column_count: int) -> list[_Set]:
    runs = [
        *((start, column) for start in range(column)),
        *((column + 1, stop) for stop in range(column + 2, column_count + 1)),
    ]
    return [
        *(_Set(start, stop, "all") for start, stop in runs),
        _Set(0, column, "totals"),
        *(_Set(start, stop, "parts") for start, stop in runs),
    ]


class _Prefixes:
    """The values of a row, summed so that any set of its columns is added in
    constant time."""

    def __init__(self, values: Sequence[_Value], total_columns: frozenset[int]) -> None:
        self._sums: dict[str, list[tuple[Decimal, int, int]]] = {}
        for kind in ("all", "parts", "totals"):
            # The sum, the numbers and the unreadable values so far.
            running: tuple[Decimal, int, int] = (Decimal(0), 0, 0)
            sums: list[tuple[Decimal, int, int]] = [running]
            for column, value in enumerate(values):
                if kind == "all" or (column in total_columns) is (kind == "totals"):
                    total, numbers, unreadable = running
                    if value.number is not None:
                        total += value.number.value
                        numbers += 1
                    running = (total, numbers, unreadable + value.unreadable)
                sums.append(running)
            self._sums[kind] = sums

    def added(self, columns: _Set) -> Decimal | None:
        """The sum of ``columns``; ``None`` if one of them cannot be read, or
        fewer than two hold a number."""
        sums = self._sums[columns.kind]
        before, stop = sums[columns.start], sums[columns.stop]
        if stop[2] > before[2] or stop[1] - before[1] < 2:
            return None
        return stop[0] - before[0]


def _is_a_product(values: Sequence[_Value], column: int, stated: Decimal) -> bool:
    """Whether two numbers of the row multiply to ``stated``."""
    numbers = Counter(
        value.number.value
        for at, value in enumerate(values)
        if at != column and value.number is not None
    )
    return any(
        first and numbers[stated / first] > (stated / first == first) and first != 1
        for first in numbers
    )


def _judged_across(
    reading: _Reading, column: int, total_columns: frozenset[int], mark: str
) -> dict[int, _Judged]:
    """The totals of ``column``, by row. Which columns it sums is what adds up to
    it in most rows: a column headed ``Total`` can be a price times a quantity,
    and is then judged in none."""
    table = reading.table
    by_column = [reading.values(at, mark) for at in range(table.column_count)]
    rows: list[tuple[int, Number, list[_Value], _Prefixes]] = []
    for row in range(reading.heading_rows, table.row_count):
        stated = by_column[column][row].number
        if stated is not None:
            values = [found[row] for found in by_column]
            rows.append((row, stated, values, _Prefixes(values, total_columns)))

    best: _Set | None = None
    held, size = 0, 0
    for candidate in _column_sets(column, table.column_count):
        holding = sum(
            prefixes.added(candidate) == stated.value for _, stated, _, prefixes in rows
        )
        if holding and (holding, candidate.stop - candidate.start) > (held, size):
            best, held, size = candidate, holding, candidate.stop - candidate.start
    if best is None or held < 2 or held * 2 <= len(rows):
        why_not = "no columns add up to it in most rows"
        return {row: _not_judged(stated, why_not) for row, stated, _, _ in rows}

    columns = best.columns(total_columns)
    headings = reading.heading(columns)
    against_all: str | None = None
    if not any(_total_label(text) == "bare" for text in reading.headings[column]):
        against_all = "its heading says more than that it is a total"
    elif _NOT_ADDED_HEADING.search(headings) or _NOT_ADDED_ACROSS.search(headings):
        against_all = "the columns' headings say they are not for adding"
    judged: dict[int, _Judged] = {}
    for row, stated, values, prefixes in rows:
        total = prefixes.added(best)
        if total is None:
            why_not = "fewer than two values beside it could be read"
            judged[row] = _not_judged(stated, why_not)
            continue
        if total == stated.value:
            judged[row] = _Judged(Answer.HOLDS, stated, columns, total)
            continue
        numbers = [
            number for at in columns if (number := values[at].number) is not None
        ]
        label = reading.labels.get(row)
        why_not = against_all
        if why_not is None and label and _NOT_ADDED_ROW.search(_words(label.text)):
            why_not = "the row's label says it is not one to add"
        if why_not is None and _is_a_product(values, column, stated.value):
            why_not = "it is one value of the row times another"
        why_not = why_not or _why_not(stated, numbers, total)
        answer = Answer.DOES_NOT_HOLD if why_not is None else Answer.NOT_JUDGED
        judged[row] = _Judged(answer, stated, columns, total, why_not)
    return judged


def _column_totals(reading: _Reading) -> list[TableTotal]:
    total_columns = [
        column
        for column in range(reading.table.column_count)
        if any(_total_label(text) for text in reading.headings[column])
    ]
    totals: list[TableTotal] = []
    for position, column in enumerate(total_columns):
        marks = reading.marks(column)
        if position < _MAX_TOTAL_COLUMNS:
            under = [
                _judged_across(reading, column, frozenset(total_columns), mark)
                for mark in marks
            ]
        else:
            why_not = "the table states more totals than are judged"
            values = reading.values(column, marks[0])
            under = [
                {
                    row: _not_judged(number, why_not)
                    for row in range(reading.heading_rows, reading.table.row_count)
                    if (number := values[row].number) is not None
                }
            ]
        for row in sorted(set[int]().union(*under)):
            judged = [found[row] for found in under if row in found]
            totals.append(_settled(judged).total(Sums.COLUMNS, row, column))
    return totals
