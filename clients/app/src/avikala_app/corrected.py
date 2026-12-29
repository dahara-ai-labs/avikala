"""A document with a person's corrections in it (task 14.9): its tables checked
again on the corrected figures, and where each finding then stands.

The check of tables (``findings``) runs again on every table of which a cell was
changed or a row added, as the table is with those changes. What it looked at is
named, so that the app can say of those, and of no others, that they were checked
again. A text, a formula or a caption is checked by nothing.

Only what the check finds in such a table as it was read is replaced by what it
finds there now. A finding that it does not give of that table, as one of another
check, was not looked at again and stands as a person left it.

What becomes of a finding is decided here once, and the screen, the files and the
interface take it from here. A sum that did not add up is said to add up only
where the same total was judged again and holds; where it can no longer be judged,
or is no longer a total, that is said in its place.

The rules by which a person's answer settles a finding are those of the browser
(``web/corrections/model.js``), so that a file says of each mark what the screen
says of it.
"""

import logging
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import Literal

from avikala.pipeline.table_changes import with_cells, with_rows
from avikala.pipeline.table_check import (
    Answer,
    TableChecked,
    TableTotal,
    check_table,
)
from avikala.pipeline.table_grid import Table
from avikala.result import Element as Read
from avikala_app import findings as checking
from avikala_app.content import drawn, read_whole
from avikala_app.shapes import (
    Cell,
    Correction,
    Finding,
    LookedAt,
    Page,
    RowAdded,
    TableBlock,
)
from avikala_app.shapes import Table as Shown

_log = logging.getLogger(__name__)

# The check that runs again on corrected figures.
TABLES = "tables"
# Which parts failed: no change of a table's figures bears on it.
READING = "reading"

type Entry = Correction | RowAdded | LookedAt
type State = Literal["open", "looked_at", "changed", "holds"]
"""Of a finding: still to be looked at; answered as right as read; answered by a
change; or no longer found on the corrected figures."""

type TableOf = Callable[[str, int], Shown | None]
"""The table that a block of an element is shown as."""


@dataclass(frozen=True)
class ChangedTable:
    """A table of which a cell or a row was changed."""

    element: str
    page: int
    block: int

    read: Table
    """As it was read, its caption as the app shows it."""

    table: Table
    """With the changes in it."""

    rows: tuple[int | str, ...]
    """For each row, the number it was read as, from 1, or the added row's ID."""


def changed_tables(
    elements: Sequence[Read], entries: Sequence[Entry]
) -> list[ChangedTable]:
    """The tables of ``elements`` that ``entries`` change, each as it then is. A
    change that does not fit what was read is left out, as the app refuses such a
    one as it is saved."""
    cells: dict[tuple[str, int], list[Correction]] = {}
    rows: dict[tuple[str, int], list[RowAdded]] = {}
    for entry in entries:
        if isinstance(entry, Correction):
            key = (entry.place.element, entry.place.block)
            cells.setdefault(key, []).append(entry)
        elif isinstance(entry, RowAdded):
            key = (entry.row_added.element, entry.row_added.block)
            rows.setdefault(key, []).append(entry)
    wanted = {element for element, _ in (*cells, *rows)}
    made: list[ChangedTable] = []
    for element in elements:
        if element.id not in wanted:
            continue
        for number, (block, table) in enumerate(drawn(element), 1):
            key = (element.id, number)
            if not isinstance(block, TableBlock) or table is None:
                continue
            read = replace(table, caption=block.table.caption or "")
            changed = _changed(read, cells.get(key, []), rows.get(key, []))
            if changed is not None:
                made.append(
                    ChangedTable(element.id, element.page, number, read, *changed)
                )
    return made


def _changed(
    table: Table, corrections: Sequence[Correction], added: Sequence[RowAdded]
) -> tuple[Table, tuple[int | str, ...]] | None:
    """``table`` with these changes, and the name of each of its rows; ``None``
    where no cell and no row is changed."""
    changes: dict[tuple[int, int], str] = {}
    caption = table.caption
    for one in corrections:
        place = one.place
        if place.row is None or place.column is None:
            if one.read == table.caption:
                caption = one.now
            continue
        row, column = place.row - 1, place.column - 1
        if not (0 <= row < table.row_count and 0 <= column < table.column_count):
            continue
        cell = table.at(row, column)
        if cell is not None and (cell.row, cell.column) != (row, column):
            continue
        if one.read == (cell.text if cell else ""):
            changes[row, column] = one.now
    fitting: list[RowAdded] = []
    for one in added:
        try:
            with_rows(table, [(one.row_added.before - 1, one.now)])
        except ValueError:
            continue
        fitting.append(one)
    if not changes and not fitting:
        return None
    made, names = with_rows(
        replace(with_cells(table, changes), caption=caption),
        [(one.row_added.before - 1, one.now) for one in fitting],
    )
    # Rows before the same one stand in the order they were given.
    ids = iter(
        one.row_added.id
        for one in sorted(fitting, key=lambda one: one.row_added.before)
    )
    return made, tuple(next(ids) if old is None else old + 1 for old in names)


@dataclass(frozen=True)
class Again:
    """What the check that ran again says in place of a finding, or newly."""

    replaces: str | None = None
    """The ID of the finding of what was read; ``None`` for a new one."""

    finding: Finding | None = None
    """``None`` where the check no longer finds it. Its rows are those read, with
    the added ones by their IDs."""


@dataclass(frozen=True)
class Checked:
    """What the check of tables finds in the tables that were changed."""

    tables: list[tuple[str, int]]
    """Each that was checked again, by its element and block."""

    findings: list[Again] = field(default_factory=list[Again])


def check_again(
    elements: Sequence[Read],
    entries: Sequence[Entry],
    found: Sequence[Finding],
) -> Checked:
    """Check again each table of ``elements`` that ``entries`` change, and say
    what becomes of each of the findings ``found`` in them as they were read.
    A table that cannot be checked is not named, and so is not said to have
    been; nor is one that another check had marked, which has not looked
    again."""
    looked: list[tuple[str, int]] = []
    before: list[tuple[str, checking.Found]] = []
    now: list[tuple[str, checking.Found]] = []
    instead: dict[str, checking.Found] = {}
    whole = {element.id for element in elements if read_whole(element)}
    for one in changed_tables(elements, entries):
        if one.element in whole:
            continue
        grid = checking.Grid(one.page, one.element, one.block, one.read)
        try:
            was = checking.of_table(grid, one.read, changed=False)
            checked = check_table(one.table)
            unsummed, checked = _no_sum(one, found, was, checked)
            made = checking.of_table(
                replace(grid, table=one.table), one.table, checked=checked
            )
        except Exception as error:
            # The type alone: a message could quote the document.
            _log.warning("a table could not be checked: %s", type(error).__name__)
            continue
        if not any(
            finding.check not in (TABLES, READING)
            and finding.element == one.element
            and finding.block in (None, one.block)
            for finding in found
        ):
            looked.append((one.element, one.block))
        instead |= unsummed
        before += ((TABLES, each) for each in was)
        now += ((TABLES, _as_read(each, one.rows)) for each in made)
    return Checked(
        looked,
        _again(found, checking.identified(before), checking.identified(now), instead),
    )


def _no_sum(
    one: ChangedTable,
    found: Sequence[Finding],
    was: list[checking.Found],
    checked: TableChecked,
) -> tuple[dict[str, checking.Found], TableChecked]:
    """For each sum of ``found`` in this table that can now neither hold nor not
    add up, what is said in its place, by its ID; and ``checked`` without what
    that says already."""
    ids = checking.identified([(TABLES, each) for each in was])
    read = {finding.id: each for finding, each in zip(ids, was, strict=True)}
    instead: dict[str, checking.Found] = {}
    said: list[TableTotal] = []
    for finding in found:
        total = read.get(finding.id)
        if total is None or total.kind != "does_not_add_up":
            continue
        (row,), (column,) = total.rows, total.columns
        sums = total.told_apart.partition(":")[2]
        place = one.rows.index(row) + 1
        anew = next(
            (
                each
                for each in checked.totals
                if (each.row, each.column, f"{each.sums}") == (place, column, sums)
            ),
            None,
        )
        if anew is None:
            rule, why = (
                "no_longer_checked",
                "With your change, this total is no longer checked: it is not "
                "taken for a total.",
            )
        elif anew.answer is Answer.NOT_JUDGED:
            said.append(anew)
            rule, why = (
                "not_judged",
                f"With your change, this total could not be judged: {anew.why_not}.",
            )
        else:
            continue
        instead[finding.id] = replace(
            total,
            kind="could_not_be_judged",
            rule=rule,
            told_apart="",
            reason=f"{why} As it was read, it did not add up.",
            found="",
            expected="",
        )
    left = tuple(total for total in checked.totals if total not in said)
    return instead, checked.model_copy(update={"totals": left})


def _again(
    found: Sequence[Finding],
    before: list[Finding],
    now: list[Finding],
    instead: Mapping[str, checking.Found],
) -> list[Again]:
    """Each of ``found`` that the check gave of a table as it was read, with what
    it gives there now, and then what it did not give before. ``instead`` is what
    stands for a sum that no longer has an answer."""
    made: list[Again] = []
    for finding in found:
        if finding.check != TABLES:
            continue
        # The very one by its ID, so that of two at a place that differ only in
        # what was found each is replaced by its own.
        was = next((one for one in before if one.id == finding.id), None) or next(
            (one for one in before if _same_place(one, finding)), None
        )
        if was is None:
            continue
        before.remove(was)
        if stead := instead.get(finding.id):
            [said] = checking.identified([(TABLES, stead)])
            kept = said.model_copy(update={"id": finding.id})
            made.append(Again(replaces=finding.id, finding=kept))
            continue
        match = next((one for one in now if _same_place(one, finding)), None)
        if match is None:
            made.append(Again(replaces=finding.id))
            continue
        now.remove(match)
        kept = match.model_copy(update={"id": finding.id})
        made.append(Again(replaces=finding.id, finding=kept))
    made += (Again(finding=one) for one in now)
    return made


def _as_read(found: checking.Found, rows: Sequence[int | str]) -> checking.Found:
    """``found`` with its rows by their names: those read by their numbers, those
    added by their IDs."""
    named = [rows[row - 1] for row in found.rows]
    return replace(
        found,
        rows=tuple(one for one in named if isinstance(one, int)),
        rows_added=tuple(one for one in named if isinstance(one, str)),
    )


# --- Where each finding stands ---


@dataclass(frozen=True)
class Standing:
    finding: Finding
    state: State
    new: bool = False
    """Found only on the corrected figures."""


def table_of(pages: Iterable[Page]) -> TableOf:
    """The tables of these pages, by element and block."""
    elements = {element.id: element for page in pages for element in page.elements}

    def found(element: str, block: int) -> Shown | None:
        held = elements.get(element)
        if held is None or not 1 <= block <= len(held.blocks):
            return None
        shown = held.blocks[block - 1]
        return shown.table if isinstance(shown, TableBlock) else None

    return found


def stands(
    found: Sequence[Finding],
    entries: Sequence[Entry],
    checked: Checked,
    tables: TableOf,
) -> list[Standing]:
    """Each finding of what was read, as ``entries`` and the check that ran again
    leave it, and then those found only on the corrected figures."""
    looked = {one.finding for one in entries if isinstance(one, LookedAt)}
    again = {one.replaces: one for one in checked.findings if one.replaces}
    made: list[Standing] = []
    cells = _Cells(tables)
    index = _Index(entries)
    for finding in found:
        if (one := again.get(finding.id)) is None:
            made.append(Standing(finding, _state(finding, looked, index, cells)))
        elif one.finding is not None:
            made.append(Standing(one.finding, _anew(one.finding, looked)))
        # Of what could not be judged nothing was claimed: where it no longer is,
        # there is nothing left to say of it.
        elif finding.kind != "could_not_be_judged":
            made.append(Standing(finding, "holds"))
    made += (
        Standing(one.finding, _anew(one.finding, looked), True)
        for one in checked.findings
        if one.replaces is None and one.finding is not None
    )
    return made


def _anew(finding: Finding, looked: set[str]) -> State:
    """Where a finding of the corrected figures stands: what could not be judged
    is not left as read."""
    answered = finding.id in looked and finding.kind != "could_not_be_judged"
    return "looked_at" if answered else "open"


def _same_place(one: Finding, other: Finding) -> bool:
    return (
        not one.rows_added
        and (one.kind, one.element, one.block)
        == (other.kind, other.element, other.block)
        and (one.rows or []) == (other.rows or [])
        and (one.columns or []) == (other.columns or [])
    )


class _Index:
    """What was changed, looked up by element."""

    def __init__(self, entries: Sequence[Entry]) -> None:
        self.places: dict[str, list[Correction]] = {}
        self.rows: list[RowAdded] = []
        for entry in entries:
            if isinstance(entry, Correction):
                self.places.setdefault(entry.place.element, []).append(entry)
            elif isinstance(entry, RowAdded):
                self.rows.append(entry)


class _Cells:
    """The cells of the tables, by where each starts."""

    def __init__(self, tables: TableOf) -> None:
        self._tables = tables
        self._cells: dict[tuple[str, int], dict[tuple[int, int], Cell]] = {}

    def table(self, element: str, block: int) -> bool:
        return self._tables(element, block) is not None

    def spans(self, element: str, block: int, row: int, column: int) -> tuple[int, int]:
        key = (element, block)
        cells = self._cells.get(key)
        if cells is None:
            table = self._tables(element, block)
            cells = self._cells[key] = {
                (cell.row, cell.column): cell for cell in (table.cells if table else [])
            }
        cell = cells.get((row, column))
        return (
            (cell and cell.row_span) or 1,
            (cell and cell.column_span) or 1,
        )


def _reaches(
    change: Correction, row: int | None, column: int | None, cells: _Cells
) -> bool:
    """Whether the change of a cell is of the row and column named; ``None``
    stands for any."""
    place = change.place
    if place.row is None or place.column is None:
        return False
    high, wide = cells.spans(place.element, place.block, place.row, place.column)
    return (row is None or place.row <= row < place.row + high) and (
        column is None or place.column <= column < place.column + wide
    )


def _answered(finding: Finding, index: _Index, cells: _Cells) -> bool:
    """Whether what was changed answers a finding."""
    element, block = finding.element, finding.block
    rows, columns = finding.rows or [], finding.columns or []
    if finding.kind == "could_not_be_judged" or element is None:
        return False
    if finding.missing_above and rows:
        before = min(rows)
        return any(
            (one.row_added.element, one.row_added.block, one.row_added.before)
            == (element, block or 1, before)
            for one in index.rows
        )
    changed = [
        one
        for one in index.places.get(element, [])
        if block is None or one.place.block == block
    ]
    if not changed:
        return False
    if not rows and not columns:
        return any(
            one.place.row is None and not cells.table(element, one.place.block)
            for one in changed
        )
    return all(
        any(_reaches(one, row, column, cells) for one in changed)
        for row in rows or [None]
        for column in columns or [None]
    )


def _touches(finding: Finding, index: _Index, cells: _Cells) -> bool:
    """Whether anything that a finding names was changed, if not all of it."""
    element, block = finding.element, finding.block
    rows, columns = finding.rows or [], finding.columns or []
    if element is None:
        return False
    changed = [
        one
        for one in index.places.get(element, [])
        if block is None or one.place.block == block
    ]
    if not rows and not columns:
        # As in ``_answered``, a change of one place is no change of a table as a
        # whole.
        return any(not cells.table(element, one.place.block) for one in changed)
    if finding.missing_above and rows and _answered(finding, index, cells):
        return True
    return any(
        _reaches(one, row, column, cells)
        for row in rows or [None]
        for column in (columns if columns and not finding.missing_above else [None])
        for one in changed
    )


def _state(finding: Finding, looked: set[str], index: _Index, cells: _Cells) -> State:
    if _answered(finding, index, cells):
        return "changed"
    if finding.kind == "could_not_be_judged" or finding.id not in looked:
        return "open"
    # Said to be right after part of it was changed: it is changed.
    return "changed" if _touches(finding, index, cells) else "looked_at"
