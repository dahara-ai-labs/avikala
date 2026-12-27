"""Checks of the tables of a result: their shape, and the totals they state.

``check_result`` is the library function; ``check_table`` checks one table. The
checks read and never change the text. A check that would often be wrong about a
sound table is not made, and where one cannot tell, it says so:

- **Shape.** A row with another number of columns than most rows, a header that
  does not fit the body, a table that seems cut off, and two numbers in one cell
  of a column of single numbers. A row of one cell is a section or note row and
  is not judged.
- **Totals.** Only a total that the table states, by a row whose label says so
  or a column whose heading does. The answer is ``holds``, ``does_not_hold`` or
  ``not_judged``. A total that does not add up can be the document's own
  mistake, and the wording says no more than that.

Numbers are read by ``numbers``, and compared as ``Decimal``. No message quotes
the document's words, only its numbers.
"""

import re
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum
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

# Past these, a table's totals are not judged, which bounds the work on a table.
_MAX_TOTAL_ROWS = 100
_MAX_TOTAL_COLUMNS = 8
_MAX_COLUMNS_WITH_A_TOTAL_COLUMN = 40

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

# What says that values are not to be added: in the heading of their column, in
# the label of a row among them, and in the label of the total itself.
_NOT_ADDED_HEADING = re.compile(
    r"%|percent|price|\brate\b|\bavg\b|average|\bmean\b|median|\byear\b|\bdate\b"
    r"|\bage\b|ratio|margin|\bper\b|\bid\b|\bcode\b|#|balance|cumulative|index"
    r"|score|\brank\b|growth|\bmax\b|\bmin\b"
)
_NOT_ADDED_ROW = re.compile(
    r"of which|thereof|includ|\bincl\b|\bexcl|\bless\b|minus|deduct|discount"
    r"|\bnet\b|gross|profit|margin|balance|average|\bmean\b|median|opening"
    r"|closing|brought|carried|forward|cumulative|\bpaid\b|deposit|refund"
    r"|\bcredit|\brate\b|\bper\b|ratio|ebit"
)
_NOT_ADDED_TOTAL = re.compile(
    r"%|\bnet\b|average|return|comprehensive|\bper\b|ratio|yield|\brate\b|includ"
    r"|\bincl\b|\bexcl|of which"
)
_CURRENCY_CODE = re.compile(r"USD|EUR|GBP|INR|JPY|CHF|CNY|AUD|CAD|SGD")

_MAY_BE = "The document may itself be wrong, or a figure may have been misread"


class Reason(StrEnum):
    ROW_LENGTH = "row_length"
    HEADER_MISMATCH = "header_mismatch"
    CUT_OFF = "cut_off"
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
    """Something of a table that is probably wrong. Rows and columns are
    counted from 1."""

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
    empty, too large, or part of a whole page's text."""

    findings: tuple[Finding, ...]
    totals: tuple[Total, ...]


class TableSummary(_Model):
    """The counts of a ``Report``, with no text of the document."""

    tables: int
    not_read: int
    findings: dict[Reason, int]
    totals: dict[Answer, int]


def check_result(result: Result) -> Report:
    """Check every table of ``result``."""
    findings: list[Finding] = []
    totals: list[Total] = []
    not_read: list[str] = []
    tables = 0
    for element in sorted(result.elements, key=lambda element: element.reading_order):
        table = None
        if _is_table(element):
            table = read_table(
                element.text or "", element.text_format or TextFormat.HTML
            )
            if table is None:
                not_read.append(element.id)
        elif _holds_a_table(element):
            not_read.append(element.id)
        if table is None:
            continue
        tables += 1
        checked = check_table(table)
        place = {
            "element_id": element.id,
            "page": element.page,
            "bounding_box": element.bounding_box,
        }
        findings += (
            Finding.model_validate(found.model_dump() | place)
            for found in checked.findings
        )
        totals += (
            Total.model_validate(total.model_dump() | place) for total in checked.totals
        )
    return Report(
        tables=tables,
        not_read=tuple(not_read),
        findings=tuple(findings),
        totals=tuple(totals),
    )


def summarise(report: Report) -> TableSummary:
    return TableSummary(
        tables=report.tables,
        not_read=len(report.not_read),
        findings=dict(Counter(finding.reason for finding in report.findings)),
        totals=dict(Counter(total.answer for total in report.totals)),
    )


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
    totals = [*_row_totals(table), *_column_totals(table)]
    findings = [*_shape(table), *_two_numbers(table)]
    findings += (_does_not_add_up(total) for total in totals if _is_wrong(total))
    return TableChecked(findings=tuple(findings), totals=tuple(totals))


def _is_wrong(total: TableTotal) -> bool:
    return total.answer is Answer.DOES_NOT_HOLD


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


# Shape.


def _cells_in(table: Table, row: int) -> set[tuple[int, int]]:
    """The cells that cover places of ``row``, by where each starts."""
    cells = (table.at(row, column) for column in range(table.column_count))
    return {(cell.row, cell.column) for cell in cells if cell is not None}


def _stops_at_a_label(table: Table) -> bool:
    """Whether the last row is one cell that says a total and no more."""
    last = [cell for cell in table.cells if cell.row == table.row_count - 1]
    return (
        table.column_count > 1
        and len(last) == 1
        and last[0].column_span == 1
        and _total_label(last[0].text) == "bare"
    )


def _shape(table: Table) -> Iterable[TableFinding]:
    if not table.closed:
        yield TableFinding(
            reason=Reason.CUT_OFF,
            rows=(table.row_count,),
            columns=(),
            message="The table's text stops before its end: rows may be missing.",
            expected="the end of the table",
            found="none",
        )
    for row in sorted(set(table.overhanging)):
        yield TableFinding(
            reason=Reason.CUT_OFF,
            rows=(row + 1,),
            columns=(),
            message=f"A cell in row {row + 1} spans more rows than the table has: "
            "rows may be missing.",
            expected="as many rows as the cell spans",
            found="fewer",
        )
    if _stops_at_a_label(table):
        yield TableFinding(
            reason=Reason.CUT_OFF,
            rows=(table.row_count,),
            columns=(),
            message="The last row is the label of a total with no value: the table "
            "may be cut off.",
            expected="a value",
            found="none",
        )
    widths = table.widths
    # A row that one cell covers is a section or note row, or an empty one.
    judged = [row for row in range(table.row_count) if len(_cells_in(table, row)) > 1]
    if len(judged) < 2:
        return
    counts = Counter(widths[row] for row in judged)
    common = max(counts, key=lambda width: (counts[width], width))
    odd = [row for row in judged if widths[row] != common]
    if odd and counts[common] * 2 <= len(judged):
        yield TableFinding(
            reason=Reason.ROW_LENGTH,
            rows=tuple(row + 1 for row in odd),
            columns=(),
            message="The rows have no common length: cells may be missing or added.",
            expected=f"{common} columns",
            found="rows of several lengths",
        )
        return
    for row in odd:
        short = widths[row] < common
        if row < table.header_rows:
            reason = Reason.HEADER_MISMATCH
            message = (
                f"Header row {row + 1} has {widths[row]} columns where most rows "
                f"have {common}: the headings may not stand over their values."
            )
        elif short and row == table.row_count - 1:
            reason = Reason.CUT_OFF
            message = (
                f"The last row has {widths[row]} columns where most rows have "
                f"{common}: the table may be cut off."
            )
        else:
            reason = Reason.ROW_LENGTH
            message = (
                f"Row {row + 1} has {widths[row]} columns where most rows have "
                f"{common}: a cell may be missing or added, or two read as one."
            )
        yield TableFinding(
            reason=reason,
            rows=(row + 1,),
            columns=(),
            message=message,
            expected=f"{common} columns",
            found=f"{widths[row]} columns",
        )


def _strong_form(token: str) -> tuple[int] | None:
    """The decimal places of ``token``, if it is a number that is written with a
    mark, as an amount is."""
    number = read_number(token)
    if number is None or not ("," in token or "." in token):
        return None
    return (3,) if isinstance(number, Ambiguous) else (number.places,)


def _are_two_numbers(text: str) -> bool:
    tokens = text.split()
    if len(tokens) < 2 or read_number(text) is not None:
        return False
    # A number in brackets after one that is not is a comparison, not a second
    # row.
    if not tokens[0].startswith("(") and any(
        token.startswith("(") for token in tokens[1:]
    ):
        return False
    forms = {_strong_form(token) for token in tokens}
    return len(forms) == 1 and None not in forms


def _two_numbers(table: Table) -> Iterable[TableFinding]:
    columns: dict[int, list[Cell]] = {}
    for cell in table.cells:
        if not cell.header and cell.column_span == 1:
            columns.setdefault(cell.column, []).append(cell)
    for column, cells in sorted(columns.items()):
        doubled = [cell for cell in cells if _are_two_numbers(cell.text)]
        single = sum(read_number(cell.text) is not None for cell in cells)
        if not doubled or single < 2 or single <= len(doubled):
            continue
        for cell in doubled:
            yield TableFinding(
                reason=Reason.TWO_NUMBERS,
                rows=(cell.row + 1,),
                columns=(column + 1,),
                message=f"Row {cell.row + 1}, column {column + 1} holds more than one "
                "number where the rest of the column has one: two rows may have been "
                "read as one.",
                expected="one number",
                found=f"{len(cell.text.split())} numbers",
            )


# Totals.


def _words(text: str) -> str:
    """``text`` as a label or heading is compared."""
    return " ".join(text.lower().split()).strip(" :*.†‡¹²³")


def _total_label(text: str) -> str | None:
    """``bare`` or ``named`` if ``text`` says that it labels a total."""
    words = _words(text)
    if _BARE_TOTAL.fullmatch(words):
        return "bare"
    if _NAMED_TOTAL.fullmatch(words):
        return "named"
    return None


@dataclass(frozen=True)
class _Label:
    text: str
    column: int


def _labels(table: Table) -> dict[int, _Label]:
    """For each row, its first cell that states something and is no number."""
    labels: dict[int, _Label] = {}
    for cell in table.cells:
        if (
            cell.row not in labels
            and not is_blank(cell.text)
            and read_number(cell.text) is None
        ):
            labels[cell.row] = _Label(cell.text, cell.column)
    return labels


def _is_year(text: str) -> bool:
    return re.fullmatch(r"(?:19|20)[0-9]{2}", text) is not None


def _heading_rows(table: Table) -> int:
    """The header rows, or in a table that marks none, the rows at the top with
    no number but years."""
    if table.header_rows:
        return table.header_rows
    with_values = (
        cell.row
        for cell in table.cells
        if read_number(cell.text) is not None and not _is_year(cell.text)
    )
    return next(with_values, table.row_count)


def _first_row_to_add(table: Table) -> int:
    """The first row after the header rows, or in a table that marks none, after
    the rows at the top with no number at all."""
    if table.header_rows:
        return table.header_rows
    with_numbers = (
        cell.row for cell in table.cells if read_number(cell.text) is not None
    )
    return next(with_numbers, table.row_count)


def _headings(table: Table, column: int) -> list[str]:
    cells = (table.at(row, column) for row in range(_heading_rows(table)))
    return [cell.text for cell in cells if cell is not None]


def _mixes_currencies(table: Table) -> bool:
    """Whether a column lists several currencies, so that no sum of the table's
    other columns can be trusted."""
    codes: dict[int, set[str]] = {}
    for cell in table.cells:
        if _CURRENCY_CODE.fullmatch(cell.text):
            codes.setdefault(cell.column, set()).add(cell.text)
    return any(len(found) > 1 for found in codes.values())


@dataclass(frozen=True)
class _Value:
    """What one place holds for a sum: a number, nothing, or what cannot be
    read."""

    number: Number | None = None
    unreadable: bool = False


_NOTHING = _Value()
_UNREADABLE = _Value(unreadable=True)


def _value(table: Table, row: int, column: int, mark: str) -> _Value:
    """What the place adds to a sum. A cell that spans counts once, where it
    starts."""
    cell = table.at(row, column)
    if cell is None or cell.row != row or is_blank(cell.text):
        return _NOTHING
    number = read_number(cell.text, decimal_mark=mark)
    if cell.column != column:
        # A number over several columns belongs to no one of them for certain.
        return _NOTHING if number is None else _UNREADABLE
    if not isinstance(number, Number):
        return _UNREADABLE
    return _Value(number)


def _marks(table: Table) -> tuple[str, ...]:
    """The decimal marks to read the table's ambiguous numbers with: the one it
    shows, or else each, so that no answer rests on a guess."""
    shown = decimal_mark_of(cell.text for cell in table.cells)
    if shown:
        return (shown,)
    if any(isinstance(read_number(cell.text), Ambiguous) for cell in table.cells):
        return (".", ",")
    return (".",)


def _plain(value: Decimal) -> str:
    return f"{value:f}"


def _total(numbers: Iterable[Number]) -> Decimal:
    return sum((number.value for number in numbers), Decimal(0))


def _within_rounding(
    stated: Number, numbers: Sequence[Number], difference: Decimal
) -> bool:
    """Whether figures that are each rounded to the places printed can differ by
    ``difference``."""
    places = min(number.places for number in (stated, *numbers))
    return abs(difference) <= Decimal(len(numbers)).scaleb(-places) / 2


def _cannot_add(stated: Number, numbers: Sequence[Number]) -> str | None:
    every = (stated, *numbers)
    if any(number.percent for number in every):
        return "percentages are not added"
    if len({number.currency for number in every} - {""}) > 1:
        return "the values are in several currencies"
    if any(number.marker for number in every):
        return "the values are marked CR or DR"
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
            stated=_plain(self.stated.value),
            sum=None if self.sum is None else _plain(self.sum),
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


# Totals of rows.


@dataclass(frozen=True)
class _Item:
    row: int
    number: Number
    is_total: bool = False


def _open_items(items: list[_Item], total: _Item) -> list[_Item]:
    """``items``, what a later total can be made of, after ``total``: it takes
    the place of what it is the total of."""
    block = len(items)
    while block and not items[block - 1].is_total:
        block -= 1
    running = Decimal(0)
    matched: int | None = None
    for start in range(len(items) - 1, -1, -1):
        running += items[start].number.value
        if running == total.number.value and len(items) - start > 1:
            matched = start
    if matched is None:
        matched = block if block < len(items) else 0
    return [*items[:matched], total]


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


@dataclass(frozen=True)
class _RowTotals:
    """What the total rows of a table are judged with."""

    table: Table
    labels: dict[int, _Label]
    rows: dict[int, str]
    """The total rows, and whether each label is ``bare`` or ``named``."""

    # Rows that are no section or note rows.
    with_values: frozenset[int]
    mixed: bool

    def subtotals_above(self, row: int, mark: str) -> set[int]:
        """The rows above ``row`` that may be subtotals without a label: in each
        column that ``row`` states a number in, their value is the sum of values
        next to it."""
        found: set[int] | None = None
        for column in range(self.labels[row].column + 1, self.table.column_count):
            if _value(self.table, row, column, mark).number is None:
                continue
            rows: list[int] = []
            values: list[Decimal] = []
            for above in range(_first_row_to_add(self.table), row):
                if above in self.rows or above not in self.with_values:
                    continue
                if number := _value(self.table, above, column, mark).number:
                    rows.append(above)
                    values.append(number.value)
            here = _unlabelled_subtotals(rows, values)
            found = here if found is None else found & here
        return found or set()

    def judged(self, row: int, column: int, stated: Number, mark: str) -> _Judged:
        table = self.table
        items: list[_Item] = []
        data: list[_Item] = []
        unreadable = False
        labelled_not_added = False
        for above in range(_first_row_to_add(table), row):
            if above not in self.with_values:
                continue
            value = _value(table, above, column, mark)
            if above in self.rows:
                if value.number is not None:
                    items = _open_items(items, _Item(above, value.number, True))
                continue
            label = self.labels.get(above)
            if label and _NOT_ADDED_ROW.search(_words(label.text)):
                labelled_not_added = True
            unreadable = unreadable or value.unreadable
            if value.number is not None:
                item = _Item(above, value.number)
                items.append(item)
                data.append(item)

        without_years = data
        while without_years and _is_year(str(without_years[0].number.value)):
            without_years = without_years[1:]
        candidates = [
            *_runs(items),
            (data, _total(item.number for item in data)),
            (without_years, _total(item.number for item in without_years)),
        ]
        for added, total in candidates:
            if added and total == stated.value:
                rows = tuple(item.row for item in added)
                return _Judged(Answer.HOLDS, stated, rows, total)
        if not data and not items:
            return self._judged_from_below(row, column, stated, mark)

        block = len(items)
        while block and not items[block - 1].is_total:
            block -= 1
        likely = [
            (abs(total - stated.value), order, added, total)
            for order, (added, total) in enumerate(
                (part, _total(item.number for item in part))
                for part in (items[block:], items, without_years)
            )
            if len(added) > 1
        ]
        if not likely:
            return _Judged(
                Answer.NOT_JUDGED, stated, why_not="fewer than two values to add"
            )
        _, _, added, total = min(likely, key=lambda found: found[:2])
        numbers = [item.number for item in added]
        heading = " ".join(_headings(table, column))
        label = _words(self.labels[row].text)
        why_not = _cannot_add(stated, numbers)
        if why_not is None:
            if unreadable:
                why_not = "a value above could not be read as a number"
            elif self.mixed:
                why_not = "the table lists several currencies"
            elif _NOT_ADDED_HEADING.search(_words(heading)):
                why_not = "the column's heading says its values are not for adding"
            elif _NOT_ADDED_TOTAL.search(label):
                why_not = "the total's label says it is not a plain sum"
            elif labelled_not_added:
                why_not = "a label above says its row is not one to add"
            elif self.subtotals_above(row, mark):
                why_not = "a row above may be a subtotal without a label"
            elif _within_rounding(stated, numbers, total - stated.value):
                why_not = "it differs by no more than rounding can explain"
        answer = Answer.DOES_NOT_HOLD if why_not is None else Answer.NOT_JUDGED
        rows = tuple(item.row for item in added)
        return _Judged(answer, stated, rows, total, why_not)

    def _judged_from_below(
        self, row: int, column: int, stated: Number, mark: str
    ) -> _Judged:
        """A total with no value above it: it holds if rows below add up to it,
        and else is not judged."""
        below: list[int] = []
        running = Decimal(0)
        for under in range(row + 1, self.table.row_count):
            if under in self.rows:
                break
            if under not in self.with_values:
                continue
            if number := _value(self.table, under, column, mark).number:
                below.append(under)
                running += number.value
                if running == stated.value:
                    return _Judged(Answer.HOLDS, stated, tuple(below), running)
        return _Judged(
            Answer.NOT_JUDGED,
            stated,
            why_not="no values above it, and those below do not show what it sums",
        )


def _row_totals(table: Table) -> list[TableTotal]:
    labels = _labels(table)
    total_rows: dict[int, str] = {}
    for row, label in labels.items():
        if row >= table.header_rows and (kind := _total_label(label.text)):
            total_rows[row] = kind
    totals: list[TableTotal] = []
    if not total_rows:
        return totals
    with_values = frozenset(
        row for row in range(table.row_count) if len(_cells_in(table, row)) > 1
    )
    judge = _RowTotals(table, labels, total_rows, with_values, _mixes_currencies(table))
    marks = _marks(table)
    for row in sorted(total_rows)[:_MAX_TOTAL_ROWS]:
        for column in range(labels[row].column + 1, table.column_count):
            cell = table.at(row, column)
            if cell is None or (cell.row, cell.column) != (row, column):
                continue
            readings = [read_number(cell.text, decimal_mark=mark) for mark in marks]
            judged = [
                judge.judged(row, column, stated, mark)
                for mark, stated in zip(marks, readings, strict=True)
                if isinstance(stated, Number)
            ]
            if judged:
                totals.append(_settled(judged).total(Sums.ROWS, row, column))
    return _corroborated(totals, total_rows)


def _corroborated(
    totals: list[TableTotal], total_rows: dict[int, str]
) -> list[TableTotal]:
    """A total with a name, such as ``Total assets``, may be a figure of its own
    in a list of figures. It is found wrong only in a table where another total
    adds up, which shows that its rows are for adding."""
    if any(total.answer is Answer.HOLDS for total in totals):
        return totals
    unsupported = {
        "answer": Answer.NOT_JUDGED,
        "why_not": "its label names a figure, and no other total shows that the "
        "rows are for adding",
    }
    return [
        total.model_copy(update=unsupported)
        if _is_wrong(total) and total_rows[total.row - 1] == "named"
        else total
        for total in totals
    ]


# Totals of columns.


def _column_sets(
    table: Table, column: int, total_columns: Sequence[int]
) -> list[tuple[int, ...]]:
    """The sets of columns that a total in ``column`` may be the total of."""
    before = range(column)
    after = range(column + 1, table.column_count)
    runs = [
        *(tuple(before[start:]) for start in range(len(before))),
        *(tuple(after[:stop]) for stop in range(1, len(after) + 1)),
    ]
    sets = [*runs, tuple(at for at in before if at in total_columns)]
    sets += (tuple(at for at in run if at not in total_columns) for run in runs)
    return list(dict.fromkeys(found for found in sets if len(found) > 1))


@dataclass(frozen=True)
class _Across:
    """A row of a total column: what is stated, and its values."""

    row: int
    stated: Number
    values: list[_Value]

    def added(self, columns: Sequence[int]) -> tuple[list[Number], Decimal] | None:
        """The numbers of ``columns`` and their sum; ``None`` if one of them
        cannot be read, or fewer than two hold a number."""
        found = [self.values[column] for column in columns]
        if any(value.unreadable for value in found):
            return None
        numbers = [value.number for value in found if value.number is not None]
        return (numbers, _total(numbers)) if len(numbers) > 1 else None


def _judged_across(
    table: Table, column: int, total_columns: Sequence[int], mark: str
) -> dict[int, _Judged]:
    """The totals of ``column``, by row. Which columns it sums is what adds up
    to it in most rows: a column headed ``Total`` can be a price times a
    quantity, and is then judged in none."""
    labels = _labels(table)
    rows: list[_Across] = []
    for row in range(_heading_rows(table), table.row_count):
        stated = _value(table, row, column, mark).number
        if stated is not None:
            values = [_value(table, row, at, mark) for at in range(table.column_count)]
            rows.append(_Across(row, stated, values))

    def holding(columns: tuple[int, ...]) -> int:
        sums = ((across, across.added(columns)) for across in rows)
        return sum(
            found is not None and found[1] == across.stated.value
            for across, found in sums
        )

    sets = _column_sets(table, column, total_columns)
    held = {columns: holding(columns) for columns in sets}
    best = max(sets, key=lambda columns: (held[columns], len(columns)), default=())
    if not rows or not best or held[best] < 2 or held[best] * 2 <= len(rows):
        why_not = "no columns add up to it in most rows"
        return {
            across.row: _Judged(Answer.NOT_JUDGED, across.stated, why_not=why_not)
            for across in rows
        }
    headings = _words(" ".join(text for at in best for text in _headings(table, at)))
    judged: dict[int, _Judged] = {}
    for across in rows:
        found = across.added(best)
        if found is None:
            why_not = "fewer than two values beside it could be read"
            judged[across.row] = _Judged(
                Answer.NOT_JUDGED, across.stated, why_not=why_not
            )
            continue
        numbers, total = found
        if total == across.stated.value:
            judged[across.row] = _Judged(Answer.HOLDS, across.stated, best, total)
            continue
        label = labels.get(across.row)
        why_not = _cannot_add(across.stated, numbers)
        if why_not is None:
            if _NOT_ADDED_HEADING.search(headings) or re.search(
                r"qty|quantity|hours|units", headings
            ):
                why_not = "the columns' headings say they are not for adding"
            elif label and _NOT_ADDED_ROW.search(_words(label.text)):
                why_not = "the row's label says it is not one to add"
            elif _within_rounding(across.stated, numbers, total - across.stated.value):
                why_not = "it differs by no more than rounding can explain"
        answer = Answer.DOES_NOT_HOLD if why_not is None else Answer.NOT_JUDGED
        judged[across.row] = _Judged(answer, across.stated, best, total, why_not)
    return judged


def _column_totals(table: Table) -> list[TableTotal]:
    if table.column_count > _MAX_COLUMNS_WITH_A_TOTAL_COLUMN:
        return []
    total_columns = [
        column
        for column in range(table.column_count)
        if any(_total_label(text) for text in _headings(table, column))
    ]
    totals: list[TableTotal] = []
    marks = _marks(table)
    for column in total_columns[:_MAX_TOTAL_COLUMNS]:
        under = [_judged_across(table, column, total_columns, mark) for mark in marks]
        for row in sorted(set[int]().union(*under)):
            judged = [found[row] for found in under if row in found]
            totals.append(_settled(judged).total(Sums.COLUMNS, row, column))
    return totals
