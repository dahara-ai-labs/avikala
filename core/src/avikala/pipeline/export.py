"""What is exported of a result's tables: the tables, the findings and the
corrections, made ready for ``export_xlsx`` and ``export_csv``.

The tables are those of ``tables.tables_of``, so that an export and the checks
read the same cells. A caller may give tables of its own instead, as
``SheetTable``s, with its findings. Rows and columns of a finding or a correction
count from 1. A correction, and the row an ``AddedRow`` stands before, count the
rows as they were read; a finding counts them as they are written, the added
ones among them. The place of a cell on the page is its table's page and box
with the row and column: there is no box for a cell.
"""

import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from enum import StrEnum

from avikala.pipeline.figure_lines import COLUMN_CHECK
from avikala.pipeline.table_changes import with_cells, with_rows
from avikala.pipeline.table_check import Answer, Reason, check_table
from avikala.pipeline.table_grid import Table
from avikala.pipeline.tables import tables_of
from avikala.result import (
    BoundingBox,
    Element,
    ElementStatus,
    ElementType,
    Finding,
    FindingKind,
    Result,
)

_log = logging.getLogger(__name__)

APPLIED = "yes"
"""The ``outcome`` of a correction that is in the tables."""
_REPLACED = "no: a later correction of this place stands in its place"

LEFT_OUT = "outside the cells and the caption of the table that was read"
"""Why a piece of a table element's text is not in its table."""

_NOT_AS_READ = "no: the cell does not read as the correction says"


class ExportError(Exception):
    """Why a file could not be written. It names places and limits, and quotes no
    words of the document."""


class Kind(StrEnum):
    """What a finding says about its place."""

    FAILED = "failed"
    DOUBTFUL = "doubtful"
    DOES_NOT_ADD_UP = "does_not_add_up"
    COULD_NOT_BE_JUDGED = "could_not_be_judged"

    @property
    def words(self) -> str:
        return self.value.replace("_", " ").capitalize()


@dataclass(frozen=True)
class SheetTable:
    """A table and where it is."""

    element_id: str
    page: int
    bounding_box: BoundingBox

    table: Table | None
    """``None`` if it was not read."""

    block: int | None = None
    """Which block of its element, where one element holds several tables."""

    not_read: str = ""
    """Why ``table`` is ``None``."""

    may_have_lost_a_column: bool = False
    """Whether a finding of the result says that it may have."""

    column_answer: str = ""
    """What a person answered of that, as the list of tables says it after it."""


WHOLE_DOCUMENT = "Whole document"
"""What stands in place of the page of a finding about the whole document."""


@dataclass(frozen=True, kw_only=True)
class ExportFinding:
    """What a check says about one place."""

    kind: Kind
    page: int | None
    """``None`` for a finding about the whole document."""

    reason: str
    """In words."""

    element_id: str = ""
    """Empty for a finding about a page or about the whole document."""

    block: int | None = None
    rows: tuple[int, ...] = ()
    columns: tuple[int, ...] = ()
    """With no columns the whole of each row is meant, and with no rows the
    whole of each column."""

    check: str = ""
    found: str = ""
    expected: str = ""

    status: str = ""
    """Where the finding stands now, in words, as after a person's answer. A
    column of its own is written where any finding has one."""

    settled: bool = False
    """Dealt with, as by a person's answer or a change: it is listed with where
    it stands, and marks nothing and is counted nowhere."""


@dataclass(frozen=True, kw_only=True)
class Correction:
    """What a person put in place of what was read."""

    element_id: str
    read: str
    now: str

    row: int | None = None
    column: int | None = None
    """Both ``None`` for a text or a formula, which is not of a table, or for a
    table's caption."""

    block: int | None = None
    at: str = ""
    """When, as written by whoever made it."""

    page: int | None = None
    """Its page, for one whose element the source does not hold."""


@dataclass(frozen=True, kw_only=True)
class AddedRow:
    """A row that a person added to a table."""

    element_id: str

    before: int
    """The row it stands before, as read and counted from 1; one more than there
    are for after the last."""

    texts: tuple[str, ...]
    """One for each column; empty under a merged cell that runs through."""

    block: int | None = None
    at: str = ""
    page: int | None = None


@dataclass(frozen=True)
class ExtraSheet:
    """A further sheet, or CSV file, of a caller's own. Its cells are text."""

    name: str
    rows: Sequence[Sequence[str]]


@dataclass(frozen=True)
class NumberedTable:
    number: int
    """From 1, over all tables, read or not."""

    source: SheetTable

    table: Table | None
    """With the corrections in it."""

    read: dict[tuple[int, int], str]
    """For each corrected cell, by its row and column from 0, what was read."""

    added: frozenset[int] = frozenset()
    """The rows, from 0, that a person added."""

    @property
    def status(self) -> str:
        if self.table is None:
            return self.source.not_read or "not read"
        status = "read in part: see Left out" if self.table.left_out else "read"
        if self.source.may_have_lost_a_column:
            status += "; may have lost a column"
            if answer := self.source.column_answer:
                status += f", {answer}"
        return status


@dataclass(frozen=True)
class Placed:
    """A finding with its table, if it is of one."""

    finding: ExportFinding
    table: NumberedTable | None

    cells: tuple[tuple[int, int], ...]
    """The cells it is about, by their row and column from 0."""

    @property
    def marks(self) -> bool:
        """Whether its cells are marked: what could not be judged claims
        nothing, and what is settled no longer does."""
        return (
            self.finding.kind is not Kind.COULD_NOT_BE_JUDGED
            and not self.finding.settled
        )


@dataclass(frozen=True)
class AppliedCorrection:
    correction: Correction | AddedRow
    table: NumberedTable | None
    page: int | None

    outcome: str
    """``APPLIED``, or ``no:`` and why it is not in the tables."""

    read: str
    """What was read at its place, as the result or the table holds it; empty
    if it has no place that is known. It is never what the correction says."""

    row: int | None = None
    """The row, from 1, as the table is written: of a cell as it stands once
    rows are added, or of an added row."""

    @property
    def applied(self) -> bool:
        """Whether it is in the tables."""
        return self.outcome.startswith(APPLIED)


@dataclass(frozen=True)
class Prepared:
    tables: tuple[NumberedTable, ...]
    findings: tuple[Placed, ...]
    corrections: tuple[AppliedCorrection, ...] | None
    """``None`` if none were given."""

    other_failed: int
    """The failed elements of a result that are not listed as tables, and may
    have held one."""

    as_read: bool = False
    """Whether the corrections were to be listed and not put in."""

    def note(self) -> str:
        """What a file says of the corrections in it."""
        given = self.corrections or ()
        if self.as_read and given:
            return (
                "These tables are as read. "
                f"{_count(len(given), 'correction is', 'corrections are')} listed "
                "on the Corrections sheet and not put into them."
            )
        made = sum(applied.applied for applied in given)
        words = (
            f"{_count(made, 'correction is', 'corrections are')} in these tables."
            if made
            else "No corrections are in these tables."
        )
        if left := len(given) - made:
            words += (
                f" {_count(left, 'correction is', 'corrections are')} not in them: "
                "see the corrections."
            )
        return words


def _count(number: int, one: str, more: str) -> str:
    return f"{number} {one if number == 1 else more}"


def sheet_tables(result: Result) -> list[SheetTable]:
    """The tables of ``result``, as ``tables.tables_of`` finds them."""
    found: list[SheetTable] = []
    short = {
        finding.element
        for finding in result.findings
        if finding.check == COLUMN_CHECK and finding.kind is FindingKind.DOUBTFUL
    }
    for each in tables_of(result):
        element = each.element
        not_read = ""
        if each.table is None:
            if element.status is ElementStatus.FAILED and element.error is not None:
                not_read = f"failed: {element.error.message}"
            elif element.type is ElementType.OTHER:
                not_read = "not read: a table inside the text of a whole page"
            else:
                not_read = (
                    "not read: it is empty, past the size limits or not a table "
                    "that can be read"
                )
        found.append(
            SheetTable(
                element.id,
                element.page,
                element.bounding_box,
                each.table,
                not_read=not_read,
                may_have_lost_a_column=element.id in short,
            )
        )
    return found


def prepare(
    source: Result | Sequence[SheetTable],
    findings: Sequence[ExportFinding] | None = None,
    corrections: Sequence[Correction | AddedRow] | None = None,
    *,
    apply_corrections: bool = True,
    refuse: Callable[[Sequence[SheetTable]], None],
) -> Prepared:
    """What to write of ``source``.

    A correction is put into its cell only if the cell reads as the correction
    says it was read, so ``source`` holds what was read. With
    ``apply_corrections`` false none is put in, and they are listed all the same.
    With ``findings`` ``None``, the checks of ``table_check`` run on the tables
    as they then are, and the failed elements and the findings of a result are
    findings too, the rows of the result's own moved past any that were added;
    otherwise the findings are those given, their rows counted as the tables are
    written. ``refuse`` is called with the
    tables before any work on them, and raises for more than a file takes.
    """
    result = source if isinstance(source, Result) else None
    tables = sheet_tables(source) if isinstance(source, Result) else list(source)
    refuse(tables)
    numbered = [
        NumberedTable(number, table, table.table, {})
        for number, table in enumerate(tables, start=1)
    ]
    applied = (
        None
        if corrections is None
        else _corrected(numbered, corrections, result, apply=apply_corrections)
    )
    if findings is None:
        findings = _checked(numbered, result)
    held = {table.source.element_id for table in numbered}
    other_failed = sum(
        element.status is ElementStatus.FAILED and element.id not in held
        for element in (result.elements if result else ())
    )
    by_place = {(t.source.element_id, t.source.block): t for t in numbered}
    placed: list[Placed] = []
    for finding in findings:
        table = by_place.get((finding.element_id, finding.block))
        placed.append(Placed(finding, table, _cells(table, finding)))
    return Prepared(
        tuple(numbered),
        tuple(placed),
        applied,
        other_failed,
        as_read=not apply_corrections,
    )


def area(tables: Sequence[SheetTable]) -> int:
    """The rows times the columns of the tables that were read, together: what
    the time and memory of an export grow with."""
    return sum(
        table.table.row_count * table.table.column_count
        for table in tables
        if table.table is not None
    )


def _cells(
    numbered: NumberedTable | None, finding: ExportFinding
) -> tuple[tuple[int, int], ...]:
    """The cells of the table at the finding's rows and columns."""
    if numbered is None or (table := numbered.table) is None:
        return ()
    if not finding.rows and not finding.columns:
        return ()
    rows = finding.rows or range(1, table.row_count + 1)
    columns = finding.columns or range(1, table.column_count + 1)
    cells = {
        (cell.row, cell.column)
        for row in rows
        if 0 < row <= table.row_count
        for column in columns
        if (cell := table.at(row - 1, column - 1)) is not None
    }
    return tuple(sorted(cells))


def left_lines(tables: Sequence[SheetTable]) -> int:
    """The lines of text that the tables that were read leave out, together."""
    return sum(
        piece.count("\n") + 1
        for table in tables
        if table.table is not None
        for piece in table.table.left_out
    )


def _corrected(
    tables: list[NumberedTable],
    corrections: Sequence[Correction | AddedRow],
    result: Result | None,
    *,
    apply: bool,
) -> tuple[AppliedCorrection, ...]:
    """Put ``corrections`` into ``tables``, which are changed in place, and say
    of each whether it is in them. Cells and captions first, then added rows, so
    that a correction counts the rows as they were read."""
    elements = {element.id: element for element in result.elements} if result else {}
    by_place = {(t.source.element_id, t.source.block): n for n, t in enumerate(tables)}
    cells: list[dict[tuple[int, int], str]] = [{} for _ in tables]
    captions: list[str | None] = [None] * len(tables)
    # The rows to add to each table, each with its place among the outcomes.
    rows: list[list[tuple[int, AddedRow]]] = [[] for _ in tables]
    outcomes: list[tuple[Correction | AddedRow, int | None, str, str]] = []
    # The outcome that is in each place so far: a later one takes it.
    standing: dict[tuple[int, tuple[int, int] | None], int] = {}
    for correction in corrections:
        number = by_place.get((correction.element_id, correction.block))
        element = elements.get(correction.element_id)
        if number is None and element is None and correction.page is None:
            missing = (
                "no: the result has no such element"
                if result
                else "no: it is of none of these tables"
            )
            outcome = missing, ""
        elif isinstance(correction, AddedRow):
            outcome = _row(correction, number, tables, apply)
            if number is not None and outcome[0] == APPLIED:
                rows[number].append((len(outcomes), correction))
        elif (correction.row is None) != (correction.column is None):
            outcome = "no: a cell is named by its row and its column", ""
        elif correction.row is None or correction.column is None:
            if number is None:
                outcome = _of_no_cell(correction, element)
            else:
                outcome = _caption(correction, tables[number], captions[number], apply)
                if outcome[0] == APPLIED:
                    captions[number] = correction.now
        elif number is None:
            outcome = "no: it is of no table", ""
        else:
            place = correction.row, correction.column
            outcome = _apply(correction, place, tables[number], cells[number], apply)
        if (
            isinstance(correction, Correction)
            and number is not None
            and outcome[0] == APPLIED
        ):
            key = number, _origin(tables[number], correction)
            if (first := standing.get(key)) is not None:
                earlier, at, _, was = outcomes[first]
                outcomes[first] = (earlier, at, _REPLACED, was)
            standing[key] = len(outcomes)
        outcomes.append((correction, number, outcome[0], outcome[1]))
    where: dict[int, tuple[int | None, ...]] = {}
    added: dict[int, int] = {}
    for number, numbered in enumerate(tables):
        table = numbered.table
        if table is None:
            continue
        if cells[number]:
            table = with_cells(table, cells[number])
        if (caption := captions[number]) is not None:
            table = replace(table, caption=caption)
        read, new_rows = numbered.read, frozenset[int]()
        if given := rows[number]:
            table, names = with_rows(
                table, [(row.before - 1, row.texts) for _, row in given]
            )
            where[number] = names
            moved = {old: new for new, old in enumerate(names) if old is not None}
            read = {(moved[row], column): was for (row, column), was in read.items()}
            new_rows = frozenset(new for new, old in enumerate(names) if old is None)
            # Rows before the same one keep the order given.
            order = sorted(given, key=lambda one: one[1].before)
            added.update(
                (index, row + 1)
                for (index, _), row in zip(order, sorted(new_rows), strict=True)
            )
        tables[number] = replace(numbered, table=table, read=read, added=new_rows)
    applied: list[AppliedCorrection] = []
    for index, (correction, number, outcome, read_) in enumerate(outcomes):
        table = None if number is None else tables[number]
        element = elements.get(correction.element_id)
        page = (
            table.source.page if table else element.page if element else correction.page
        )
        if isinstance(correction, AddedRow):
            row = added.get(index, correction.before)
            outcome = f"{APPLIED}: a row added" if index in added else outcome
        else:
            row = correction.row
            # A place that the table does not have is said as it was given.
            if row is not None and number in where and row - 1 in where[number]:
                row = where[number].index(row - 1) + 1
        applied.append(
            AppliedCorrection(correction, table, page, outcome, read_, row=row)
        )
    return tuple(applied)


def _origin(numbered: NumberedTable, correction: Correction) -> tuple[int, int] | None:
    """Where the cell that ``correction`` names starts, or ``None`` for the
    caption."""
    if correction.row is None or correction.column is None:
        return None
    place = correction.row - 1, correction.column - 1
    cell = numbered.table.at(*place) if numbered.table else None
    return (cell.row, cell.column) if cell else place


def _row(
    row: AddedRow,
    number: int | None,
    tables: Sequence[NumberedTable],
    apply: bool,
) -> tuple[str, str]:
    """Whether ``row`` can be put into its table, whose number among ``tables``
    is ``number``."""
    if number is None:
        return "no: it is of no table", ""
    table = tables[number].table
    if table is None:
        return "no: the table was not read", ""
    try:
        with_rows(table, [(row.before - 1, row.texts)])
    except ValueError as error:
        return f"no: {error}", ""
    return (APPLIED, "") if apply else ("no: the tables are as read", "")


def _caption(
    correction: Correction,
    numbered: NumberedTable,
    now: str | None,
    apply: bool,
) -> tuple[str, str]:
    """The outcome of a correction of a table's caption, which reads ``now``
    after those before it, and what was read there."""
    if numbered.table is None:
        return "no: the table was not read", ""
    read = numbered.table.caption
    if correction.read != read:
        return "no: the caption does not read as the correction says", read
    if not apply:
        return "no: the tables are as read", read
    return APPLIED, read


def _of_no_cell(correction: Correction, element: Element | None) -> tuple[str, str]:
    """The outcome of a correction of a text or a formula, and what was read
    where that is known: not for a block of an element."""
    of_no_cell = "no: it is not of a table's cell"
    if element is None or element.text is None or correction.block is not None:
        return of_no_cell, ""
    if element.text != correction.read:
        return "no: the element does not read as the correction says", element.text
    return of_no_cell, element.text


def _apply(
    correction: Correction,
    at: tuple[int, int],
    numbered: NumberedTable,
    changes: dict[tuple[int, int], str],
    apply: bool,
) -> tuple[str, str]:
    """Put ``correction`` into ``changes``, those of the cells of a table, at the
    row and column ``at``, counted from 1, and give its outcome and what was
    read."""
    table = numbered.table
    if table is None:
        return "no: the table was not read", ""
    row, column = at[0] - 1, at[1] - 1
    cell = table.at(row, column)
    if cell is None:
        if not (0 <= row < table.row_count and 0 <= column < table.column_count):
            return "no: the table has no such cell", ""
        place, read = (row, column), ""
    else:
        place = (cell.row, cell.column)
        read = cell.text
    if correction.read != read:
        return _NOT_AS_READ, read
    if not apply:
        return "no: the tables are as read", read
    if correction.now == read:
        numbered.read.pop(place, None)
        changes.pop(place, None)
    else:
        numbered.read[place] = read
        changes[place] = correction.now
    return APPLIED, read


_KINDS = {Reason.TOTAL_DOES_NOT_ADD_UP: Kind.DOES_NOT_ADD_UP}


def _checked(
    tables: Sequence[NumberedTable], result: Result | None
) -> list[ExportFinding]:
    """The findings of the checks on ``tables``, and the failed elements of
    ``result``, in the order of the elements."""
    found: list[ExportFinding] = []
    for element in result.elements if result else ():
        if element.status is ElementStatus.FAILED and element.error is not None:
            found.append(
                ExportFinding(
                    kind=Kind.FAILED,
                    page=element.page,
                    element_id=element.id,
                    check="reading",
                    reason=f"This part of the page ({element.type.value}) could not "
                    f"be read: {element.error.message}",
                )
            )
    moved = {
        numbered.source.element_id: numbered for numbered in tables if numbered.added
    }
    for finding in result.findings if result else ():
        stored = _stored(finding)
        # Its rows are those read; the tables are written with the added ones.
        if (numbered := moved.get(stored.element_id)) and finding.table in (None, 1):
            stored = replace(stored, rows=_written_rows(numbered, stored.rows))
        found.append(stored)
    for numbered in tables:
        if numbered.table is not None:
            found += _table_findings(numbered.source, numbered.table)
    if result:
        order = {element.id: element.reading_order for element in result.elements}
        # The whole document first, and one about a page before those of its
        # elements.
        found.sort(
            key=lambda finding: (finding.page or 0, order.get(finding.element_id, -1))
        )
    return found


def _written_rows(numbered: NumberedTable, rows: tuple[int, ...]) -> tuple[int, ...]:
    """``rows`` of a table as it was read, counted from 1, as they stand in it
    with the added rows. One past the last that was read stays past the table,
    and so is not put on a row added there."""
    assert numbered.table is not None  # noqa: S101 - rows were added to it
    read = [n for n in range(numbered.table.row_count) if n not in numbered.added]
    return tuple(
        read[row - 1] + 1 if 0 < row <= len(read) else row + len(numbered.added)
        for row in rows
    )


def status_of(finding: ExportFinding) -> str:
    """Where ``finding`` is said to stand: one that is settled always says so."""
    return finding.status or ("Settled" if finding.settled else "")


def summary(findings: Sequence[Placed]) -> str:
    """The findings of a table in a few words: the open ones by their kinds, and
    how many are settled."""
    unsettled = [p.finding.kind for p in findings if not p.finding.settled]
    said = ", ".join(
        f"{count} {kind.words.lower()}"
        for kind in Kind
        if (count := unsettled.count(kind))
    )
    if settled := len(findings) - len(unsettled):
        return f"{said or 'none open'}, {settled:,} settled"
    return said or "none"


def settled_line(findings: Sequence[Placed]) -> str:
    """What a file says of its settled findings, so that no doubt goes without a
    word; nothing where none is settled."""
    settled = sum(placed.finding.settled for placed in findings)
    if not settled:
        return ""
    opened = len(findings) - settled
    return f"Findings: {f'{opened:,}' if opened else 'none'} open, {settled:,} settled."


def _stored(finding: Finding) -> ExportFinding:
    """``finding`` of a result, as it is listed."""
    return ExportFinding(
        kind=Kind(finding.kind.value),
        page=finding.page,
        element_id=finding.element or "",
        rows=finding.rows or (),
        columns=finding.columns or (),
        check=finding.check,
        reason=finding.reason,
        found=finding.found or "",
        expected=finding.expected or "",
    )


def _table_findings(source: SheetTable, table: Table) -> list[ExportFinding]:
    def finding(
        kind: Kind,
        reason: str,
        *,
        rows: tuple[int, ...] = (),
        columns: tuple[int, ...] = (),
        found: str = "",
        expected: str = "",
    ) -> ExportFinding:
        return ExportFinding(
            kind=kind,
            page=source.page,
            element_id=source.element_id,
            block=source.block,
            rows=rows,
            columns=columns,
            check="table",
            reason=reason,
            found=found,
            expected=expected,
        )

    try:
        checked = check_table(table)
    except Exception as error:
        # The type alone: a message could quote the document.
        _log.warning("a table could not be checked: %s", type(error).__name__)
        return [finding(Kind.COULD_NOT_BE_JUDGED, "This table could not be checked.")]
    return [
        *(
            finding(
                _KINDS.get(each.reason, Kind.DOUBTFUL),
                each.message,
                rows=each.rows,
                columns=each.columns,
                found=each.found,
                expected=each.expected,
            )
            for each in checked.findings
        ),
        *(
            finding(
                Kind.COULD_NOT_BE_JUDGED,
                f"The total in row {total.row}, column {total.column} could not be "
                f"judged: {total.why_not}.",
                rows=(total.row,),
                columns=(total.column,),
                found=total.stated or total.stated_text or "",
            )
            for total in checked.totals
            if total.answer is Answer.NOT_JUDGED
        ),
    ]
