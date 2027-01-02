"""A document with a person's corrections in it (task 14.9): its tables checked
again on the corrected figures, and where each finding then stands.

The check of tables (``findings``) runs again on every table of which a cell was
changed or a row added, as the table is with those changes. What it looked at is
named, so that the app can say of those, and of no others, that they were checked
again. A text, a formula or a caption is checked by nothing.

A finding goes only on positive evidence; that the check gives nothing is not by
itself good news, as it may only no longer be able to tell. A sum goes where the
same total is judged again and holds. A doubt about a place goes only where the
place it names was itself changed and the check, able to judge it, finds nothing
there now. What could not be judged goes where it now is judged. Everything else
stays open, as it was.

A finding of another check was not looked at again and stands as a person left
it. What becomes of one of this check is decided here once, and said as an outcome
that the screen, the files and the interface read. To that end it is paired with
what the check itself gives of the table as read.

The rules by which a person's answer settles a finding are those of the browser
(``web/corrections/model.js``), so that a file says of each mark what the screen
says of it.
"""

import logging
import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import Literal

from avikala.pipeline.figure_lines import LANGUAGE_CHECK
from avikala.pipeline.numbers import read_number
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

# The checks whose marks go and come as another language is named: its own, and
# that of an unsure reading, which is not marked on a part in other letters.
WITH_THE_LANGUAGE = (LANGUAGE_CHECK, checking.UNSURE_CHECK)

# As ``findings`` names one of the check of tables, or of those.
_FOUND_HERE = re.compile(
    rf"({'|'.join((TABLES, *WITH_THE_LANGUAGE))})-[0-9a-f]{{16}}(-[0-9]{{1,6}})?",
    re.ASCII,
)


def may_be_found_again(identifier: str) -> bool:
    """Whether ``identifier`` can be of a mark that is not among those of what was
    read as it now stands, and yet was: one that the check of tables gives on
    corrected figures, whose ID changes with the figures, or one that goes and
    comes as another language is named. It is known by its form alone."""
    return _FOUND_HERE.fullmatch(identifier) is not None


type Entry = Correction | RowAdded | LookedAt
type State = Literal["open", "looked_at", "changed", "holds", "gone"]
"""Of a finding: still to be looked at; answered as right as read; answered by a
change; a sum that adds up on the corrected figures; or a fault of shape that is
no longer found there."""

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


type Outcome = Literal[
    "holds", "gone", "found", "not_judged", "not_checked", "kept", "new"
]
"""What the check that ran again says of a finding: the same total was judged and
holds; what was doubted is gone, or what could not be judged now is; it is found
still; its total could not be judged; it is no longer taken for a total; nothing
shows that it is settled, so it stays open as it was; or it is newly found."""


@dataclass(frozen=True)
class Again:
    """What the check that ran again says in place of a finding, or newly."""

    outcome: Outcome

    replaces: str | None = None
    """The ID of the finding of what was read; ``None`` for a new one."""

    finding: Finding | None = None
    """``None`` where the outcome is that it holds or is gone. Its rows are those
    read, with the added ones by their IDs."""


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
    been, and its findings stay as they are; nor is one named that another check
    had marked, which has not looked again."""
    looked: list[tuple[str, int]] = []
    made: list[Again] = []
    new: list[tuple[str, checking.Found]] = []
    whole = {element.id for element in elements if read_whole(element)}
    for one in changed_tables(elements, entries):
        theirs = [
            finding
            for finding in found
            if finding.check == TABLES
            and finding.element == one.element
            and finding.block in (None, one.block)
        ]
        said, unclaimed = None, []
        # A page read whole is not looked into.
        if one.element not in whole:
            try:
                said, unclaimed = _table_again(one, theirs)
            except Exception as error:
                # The type alone: a message could quote the document.
                _log.warning("a table could not be checked: %s", type(error).__name__)
        if said is None:
            made += (Again("kept", finding.id, finding) for finding in theirs)
            continue
        if not any(
            finding.check not in (TABLES, READING)
            and finding.element == one.element
            and finding.block in (None, one.block)
            for finding in found
        ):
            looked.append((one.element, one.block))
        made += said
        new += ((TABLES, each) for each in unclaimed)
    made += (Again("new", finding=one) for one in checking.identified(new))
    return Checked(looked, made)


def _table_again(
    one: ChangedTable, theirs: Sequence[Finding]
) -> tuple[list[Again], list[checking.Found]]:
    """What becomes of each finding of one table that was changed, and what the
    check finds in it that none of them accounts for."""
    grid = checking.Grid(one.page, one.element, one.block, one.read)
    read = check_table(one.read)
    was = checking.of_table(grid, one.read, changed=False, checked=read)
    checked = check_table(one.table)
    pairs = _paired(theirs, was)
    # What is said of a total in the place of its finding is not said twice.
    totals = {
        finding.id: _total(one, checked, pair)
        for finding in theirs
        if (pair := pairs.get(finding.id)) and pair.kind == "does_not_add_up"
    }
    said = [
        total
        for total in totals.values()
        if total is not None and total.answer is Answer.NOT_JUDGED
    ]
    left = tuple(total for total in checked.totals if total not in said)
    now = [
        _as_read(each, one.rows)
        for each in checking.of_table(
            replace(grid, table=one.table),
            one.table,
            checked=checked.model_copy(update={"totals": left}),
        )
    ]
    # Of each fault of shape that is still there, anywhere in the table.
    still = {each.rule for each in now if each.kind == "doubtful"}
    made: list[Again] = []
    for finding in theirs:
        pair = pairs.get(finding.id)
        if pair is None:
            made.append(Again("kept", finding.id, finding))
        elif pair.kind == "does_not_add_up":
            made.append(_sum_again(finding, pair, totals[finding.id], now))
        elif match := _taken(now, pair):
            made.append(Again("found", finding.id, _keeping(finding.id, match)))
        elif (pair.kind == "doubtful" and _settled(one, pair, still)) or (
            pair.kind == "could_not_be_judged" and _judged(one, pair, read, checked)
        ):
            made.append(Again("gone", finding.id))
        else:
            made.append(Again("kept", finding.id, finding))
    _said_already(theirs, pairs, was, now)
    return made, now


def _said_already(
    theirs: Sequence[Finding],
    pairs: Mapping[str, checking.Found],
    was: Sequence[checking.Found],
    now: list[checking.Found],
) -> None:
    """Take out of ``now`` what the check also gave of the table as read at the
    place of a finding that has no pair: that is the doubt, in the check's own
    words, and it is not said a second time as newly found."""
    claimed = {id(each) for each in pairs.values()}
    spare = [
        (made, each)
        for made, each in zip(
            checking.identified([(TABLES, each) for each in was]), was, strict=True
        )
        if id(each) not in claimed
    ]
    for finding in theirs:
        if finding.id in pairs:
            continue
        for at, (made, each) in enumerate(spare):
            if _same_place(made, finding):
                _taken(now, each)
                del spare[at]
                break


def _paired(
    theirs: Sequence[Finding], was: Sequence[checking.Found]
) -> dict[str, checking.Found]:
    """Which of the check's own findings of the table as read each of ``theirs``
    is, by its ID: the one of the same ID, and for an ID that the check would not
    give, as of a sample, one of the same kind at the same place that says the
    same or found the same there. Each is taken once. One that is neither has no
    pair, and nothing is concluded of it."""
    ids = checking.identified([(TABLES, each) for each in was])
    left = {made.id: (made, each) for made, each in zip(ids, was, strict=True)}
    pairs = {
        finding.id: left.pop(finding.id)[1] for finding in theirs if finding.id in left
    }
    for finding in theirs:
        if finding.id in pairs:
            continue
        for identifier, (made, each) in left.items():
            if _same_place(made, finding) and _says_the_same(made, finding):
                pairs[finding.id] = each
                del left[identifier]
                break
    return pairs


def _says_the_same(made: Finding, finding: Finding) -> bool:
    """Whether two findings at one place are of one rule, which a finding does
    not name: by its words, or else by what it found."""
    if made.reason == finding.reason:
        return True
    found = (finding.found, finding.expected)
    return finding.found is not None and (made.found, made.expected) == found


def _cell_of(one: ChangedTable, table: Table, row: int, column: int) -> str:
    """The text at a place named as it was read, from 1, in ``table``: the table
    as read, or as changed."""
    at = one.rows.index(row) if table is one.table else row - 1
    cell = table.at(at, column - 1)
    return cell.text if cell else ""


def _settled(one: ChangedTable, pair: checking.Found, still: set[str]) -> bool:
    """Whether a doubt that the check no longer gives is gone: the place it names
    was itself changed, and the check could judge it as it judged it before."""
    if pair.rule == "cut_off":
        # Rows may be missing: they were added below, and nothing looks cut off.
        # A row with nothing in it is none of them.
        below = (
            at > one.rows.index(row)
            for row in pair.rows
            for at, name in enumerate(one.rows)
            if isinstance(name, str) and _holds_text(one.table, at)
        )
        # Or what was missing was typed, as a figure, into the row that lacked it.
        typed = any(
            read_number(_cell_of(one, one.table, row, column + 1)) is not None
            and _cell_of(one, one.table, row, column + 1)
            != _cell_of(one, one.read, row, column + 1)
            for row in pair.rows
            for column in range(one.read.column_count)
        )
        return pair.rule not in still and (typed or any(below))
    if pair.rule != "two_numbers":
        # A row's width is not altered by what stands in its cells.
        return False
    changes: dict[tuple[int, int], str] = {}
    for row in pair.rows:
        for column in pair.columns:
            now = _cell_of(one, one.table, row, column)
            if now == _cell_of(one, one.read, row, column):
                return False
            if sum(read_number(token) is not None for token in now.split()) > 1:
                return False
            changes[row - 1, column - 1] = now
    if not changes:
        return False
    # With the rest of the table as read, as that is what it was judged by.
    alone = check_table(with_cells(one.read, changes))
    return not any(
        each.reason.value == pair.rule and set(each.rows) & set(pair.rows)
        for each in alone.findings
    )


def _holds_text(table: Table, row: int) -> bool:
    cells = (table.at(row, column) for column in range(table.column_count))
    return any(cell is not None and cell.text.strip() for cell in cells)


def _judged(
    one: ChangedTable,
    pair: checking.Found,
    read: TableChecked,
    checked: TableChecked,
) -> bool:
    """Whether each total that could not be judged, as ``pair`` says, is judged
    now."""
    why = pair.told_apart.rpartition(":")[2]
    covered = [
        total
        for total in read.totals
        if total.answer is Answer.NOT_JUDGED
        and f"{total.why}" == why
        and (not pair.rows or (total.row in pair.rows and total.column in pair.columns))
    ]
    anew = {
        (total.row, total.column, total.sums): total.answer for total in checked.totals
    }
    return bool(covered) and all(
        anew.get((one.rows.index(total.row) + 1, total.column, total.sums))
        not in (None, Answer.NOT_JUDGED)
        for total in covered
    )


def _total(
    one: ChangedTable, checked: TableChecked, pair: checking.Found
) -> TableTotal | None:
    """The total of the table as changed that is the same as ``pair``'s."""
    (row,), (column,) = pair.rows, pair.columns
    wanted = (one.rows.index(row) + 1, column, pair.told_apart.partition(":")[2])
    return next(
        (
            total
            for total in checked.totals
            if (total.row, total.column, f"{total.sums}") == wanted
        ),
        None,
    )


def _sum_again(
    finding: Finding,
    pair: checking.Found,
    total: TableTotal | None,
    now: list[checking.Found],
) -> Again:
    """What became of a sum that did not add up. That it holds is said only where
    the same total was judged again, with that answer."""
    if total is not None:
        if total.answer is Answer.HOLDS:
            return Again("holds", finding.id)
        if total.answer is Answer.NOT_JUDGED:
            why = f"With your change, this total could not be judged: {total.why_not}."
            return _lost(finding, "not_judged", f"{why} {_DID_NOT}")
        if match := _taken(now, pair):
            return Again("found", finding.id, _keeping(finding.id, match))
    return _lost(finding, "not_checked", f"{_NO_TOTAL} {_DID_NOT}")


_DID_NOT = "As it was read, it did not add up."
_NO_TOTAL = (
    "With your change, this total is no longer checked: it is not taken for a total."
)


def _lost(finding: Finding, outcome: Outcome, why: str) -> Again:
    """``finding`` as one that can no longer be judged, at its place."""
    update = {
        "kind": "could_not_be_judged",
        "reason": why,
        "found": None,
        "expected": None,
        "missing_above": None,
        "missing_after": None,
    }
    return Again(outcome, finding.id, finding.model_copy(update=update))


def _taken(now: list[checking.Found], pair: checking.Found) -> checking.Found | None:
    """The finding of ``now`` that says the same of the same place as ``pair``,
    taken out of it."""
    for at, each in enumerate(now):
        if not each.rows_added and _at(each) == _at(pair):
            return now.pop(at)
    return None


def _at(found: checking.Found) -> tuple[object, ...]:
    return (found.kind, found.rule, found.rows, found.columns)


def _keeping(identifier: str, found: checking.Found) -> Finding:
    """``found`` as the app keeps a finding, under the ID of the one it is."""
    [made] = checking.identified([(TABLES, found)])
    return made.model_copy(update={"id": identifier})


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
        elif one.outcome == "kept":
            # Open, whatever was changed: nothing shows that it is settled.
            made.append(Standing(finding, _anew(finding, looked)))
        elif one.finding is not None:
            made.append(Standing(one.finding, _anew(one.finding, looked)))
        # Of what could not be judged nothing was claimed: where it now is, there
        # is nothing left to say of it.
        elif finding.kind != "could_not_be_judged":
            state = "holds" if one.outcome == "holds" else "gone"
            made.append(Standing(finding, state))
    made += (
        Standing(one.finding, _anew(one.finding, looked), True)
        for one in checked.findings
        if one.outcome == "new" and one.finding is not None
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
