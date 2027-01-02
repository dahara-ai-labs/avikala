"""Corrections (C317): what a person puts in place of what was read, kept beside
the result in a file of its own, ``corrections.json``. The result is never
written again.

The file is of one reading: it names the document and the result by their hashes,
and a document read again has a file of its own. It says how things stand and is
no history: one entry for each place that was changed, row that was added and
finding that was looked at and left. Its shape is ``shapes.CorrectionsFile``,
with ``corrections.schema.json`` and ``corrections.example.json`` beside this
module.

``GET`` answers the file. ``PUT`` takes the whole of it, with the revision the
sender last saw: where another has saved since, nothing is written and the
answer holds what is kept, so that neither is lost unseen. What is sent is held
to the document, and each entry names a place that is there and what was read at
it. Where some do not, nothing is written and the answer names each of them, so
that the sender can keep the rest. An answer to a mark that the check of tables
gives on corrected figures is held to the mark's form alone: the mark is not one
of what was read, and may be gone by the next change (see
``corrected.may_be_found_again``). An entry that is kept already is not judged
again, so that a later version
of the app, which may show a page otherwise, cannot lock a person out of their
corrections.

A document that is read again has another result, and nothing is carried over.
What was changed of an earlier reading is listed by ``GET .../earlier``, each
with its page, until the list is closed (``POST .../earlier/close``); nothing is
deleted by that.

``apply`` gives the document with its corrections in it, for what is made from
it (downloads, and the checks on corrected figures, task 14.9).
"""

import asyncio
import contextlib
import json
import re
from bisect import bisect_right
from collections.abc import Callable, Generator, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import cast

from pydantic import Field, TypeAdapter, ValidationError
from starlette.requests import ClientDisconnect, Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from avikala_app.content import text_block
from avikala_app.corrected import WITH_THE_LANGUAGE, may_be_found_again
from avikala_app.keep import Keep, NotKeptError
from avikala_app.shapes import (
    AddedRow,
    Answered,
    Block,
    Cell,
    Check,
    ClosedReading,
    CloseEarlier,
    CodeBlock,
    Correction,
    CorrectionsFile,
    EarlierChange,
    EarlierReading,
    EarlierReadings,
    Element,
    Finding,
    FormulaBlock,
    HeldBack,
    Listed,
    LookedAt,
    NotSaved,
    Page,
    Place,
    Refused,
    RowAdded,
    Saved,
    Shape,
    SourceBlock,
    Table,
    TableBlock,
    TextBlock,
    UnreadReading,
)
from avikala_app.sources import AsRead, Source
from avikala_app.sources.library import Kept

NAME = "corrections.json"
SCHEMA_VERSION = "1.0.0"

# Beside a reading's corrections: where each is, and at what revision their list
# was closed.
_PLACES = "places.json"
_CLOSED = "closed.json"

MAX_BYTES = 16 * 1024**2
"""Of the file, and of what a ``PUT`` sends."""
MAX_ENTRIES = 20_000
MAX_TEXT = 200_000
"""Characters of what was read or of what was put at one place, which is as long
as a table's text may be to be read as a grid."""

type Entry = Correction | RowAdded | LookedAt
_ENTRY: TypeAdapter[Entry] = TypeAdapter(Entry)

_ADDED_ID = re.compile(r"[A-Za-z0-9_-]{1,40}")
_AT = re.compile(
    r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(\.\d{1,9})?(Z|[+-]\d\d:\d\d)", re.ASCII
)


_TOO_LARGE = (
    "Your changes are larger than the app keeps for one document, so the last of "
    "them are not saved. Take some back with U."
)


class RefusedError(Exception):
    """Corrections that are not kept or cannot be read: the HTTP status, why in
    words, and the file as it is kept where that helps."""

    def __init__(
        self,
        status: int,
        message: str,
        current: CorrectionsFile | None = None,
        refused: list[Refused] | None = None,
    ) -> None:
        super().__init__(message)
        self.status = status
        self.current = current
        self.refused = refused


# --- What a place holds ---


def _block(element: Element, number: int) -> Block | None:
    return element.blocks[number - 1] if 1 <= number <= len(element.blocks) else None


def _source(element: Element, number: int) -> str | None:
    """What was read at a block, in its source form: ``None`` where there is
    nothing to correct as a whole."""
    if not element.blocks:
        # A part that was not read can be typed.
        return "" if element.status == "failed" and number == 1 else None
    match _block(element, number):
        case TableBlock() as block:
            # As a whole, a table is its caption; its cells have places of their own.
            return block.table.caption
        case TextBlock() as block:
            return block.written()
        case FormulaBlock() as block:
            return block.latex
        case CodeBlock() as block:
            return block.text
        case SourceBlock() as block:
            return block.text
        case _:
            return None


def _covering(table: Table, row: int, column: int) -> Cell | None:
    for cell in table.cells:
        if cell.row <= row < cell.row + (
            cell.row_span or 1
        ) and cell.column <= column < cell.column + (cell.column_span or 1):
            return cell
    return None


@dataclass
class _Document:
    """A document as read, looked up by ID."""

    read: AsRead
    elements: dict[str, Element] = field(default_factory=dict[str, Element])
    findings: set[str] = field(default_factory=set[str])
    _cells: dict[tuple[str, int], dict[tuple[int, int], Cell]] = field(
        default_factory=dict[tuple[str, int], dict[tuple[int, int], Cell]]
    )
    _merged: dict[tuple[str, int], list[Cell]] = field(
        default_factory=dict[tuple[str, int], list[Cell]]
    )

    def __post_init__(self) -> None:
        for page in self.read.pages:
            self.elements.update((element.id, element) for element in page.elements)
            self.findings.update(finding.id for finding in page.findings)

    def cell(
        self, element: str, block: int, table: Table, row: int, column: int
    ) -> str:
        """What was read in a cell; ``""`` in a place of a short row, which has
        none. ``ValueError`` for a place inside a merged cell."""
        cells = self._cells.get((element, block))
        if cells is None:
            cells = self._cells[element, block] = {
                (one.row, one.column): one for one in table.cells
            }
        if cell := cells.get((row, column)):
            return cell.text
        if _covering(table, row, column):
            raise ValueError("That place is part of a merged cell.")
        return ""

    def covers(self, place: Place) -> tuple[range, range]:
        """The rows and columns of the cell that starts at a place of a table."""
        row, column = place.row or 1, place.column or 1
        element = self.elements.get(place.element)
        cell = None
        if element and place.block <= len(element.blocks):
            block = element.blocks[place.block - 1]
            if isinstance(block, TableBlock):
                cells = self._cells.get((place.element, place.block))
                if cells is None:
                    cells = self._cells[place.element, place.block] = {
                        (one.row, one.column): one for one in block.table.cells
                    }
                cell = cells.get((row, column))
        return (
            range(row, row + ((cell and cell.row_span) or 1)),
            range(column, column + ((cell and cell.column_span) or 1)),
        )

    def merged(self, element: str, block: int, table: Table) -> list[Cell]:
        """The cells of a table that span rows, looked for once: most have
        none, and a row can be added at very many places."""
        found = self._merged.get((element, block))
        if found is None:
            found = self._merged[element, block] = _spanning_rows(table)
        return found


def _read_at(document: _Document, place: Place) -> str:
    """What was read at ``place``; ``ValueError`` with why if it is no place
    that can be corrected."""
    element = document.elements.get(place.element)
    if element is None:
        raise ValueError("There is no such part in this document.")
    if place.row is None or place.column is None:
        read = _source(element, place.block)
        if read is None:
            if isinstance(_block(element, place.block), TableBlock):
                raise ValueError("A table is corrected cell by cell.")
            raise ValueError("There is nothing there that was read.")
        return read
    block = _block(element, place.block)
    if not isinstance(block, TableBlock):
        raise ValueError("That part is not shown as a table, and has no cells.")
    table = block.table
    if not (1 <= place.row <= table.rows and 1 <= place.column <= table.columns):
        raise ValueError(
            f"The table has {table.rows} rows and {table.columns} columns, and "
            "that place is not among them."
        )
    return document.cell(place.element, place.block, table, place.row, place.column)


def _spanning_rows(table: Table) -> list[Cell]:
    return [cell for cell in table.cells if cell.row_span]


def _through(merged: Sequence[Cell], before: int) -> set[int]:
    """The columns that a merged cell covers on both sides of where a row before
    ``before`` would stand."""
    return {
        column
        for cell in merged
        if cell.row_span and cell.row < before < cell.row + cell.row_span
        for column in range(cell.column, cell.column + (cell.column_span or 1))
    }


def _row_fits(document: _Document, row: AddedRow, now: Sequence[str]) -> None:
    """``ValueError`` with why the row cannot be added."""
    element = document.elements.get(row.element)
    if element is None:
        raise ValueError("There is no such part in this document.")
    block = _block(element, row.block)
    if not isinstance(block, TableBlock):
        raise ValueError("A row can be added to a table only.")
    table = block.table
    # Never before a row of headings.
    if not table.header_rows < row.before <= table.rows + 1:
        raise ValueError("A row is added among the rows below the headings.")
    if len(now) != table.columns:
        raise ValueError(f"A row of this table has {table.columns} cells.")
    merged = document.merged(row.element, row.block, table)
    if any(now[column - 1] for column in _through(merged, row.before)):
        raise ValueError(
            "A merged cell runs through there, so the new row's cell under it is "
            "left empty."
        )


def _fits(document: _Document, entry: Entry) -> None:
    """``ValueError`` with why the entry is not one of this document."""
    match entry:
        case Correction():
            if _read_at(document, entry.place) != entry.read:
                raise ValueError("What was read there is not what you changed.")
        case RowAdded():
            _row_fits(document, entry.row_added, entry.now)
        case LookedAt():
            if entry.finding not in document.findings and not may_be_found_again(
                entry.finding
            ):
                raise ValueError("The mark that it answers is not in this document.")


# --- Checking what is sent ---

_NO_CHARACTER = "It holds what is no character."
_UNFIT = "Some of what was sent is not of this document, so nothing was saved."


def _well_formed(entry: Entry) -> None:
    """``ValueError`` for an entry that is too long or oddly written, whatever
    document it is of."""
    texts: list[str] = []
    match entry:
        case Correction():
            texts = [entry.place.element, entry.read, entry.now]
        case RowAdded():
            if not _ADDED_ID.fullmatch(entry.row_added.id):
                raise ValueError("The added row is not named as the app names one.")
            texts = [entry.row_added.element, *entry.now]
        case LookedAt():
            texts = [entry.finding]
    for text in texts:
        if len(text) > MAX_TEXT:
            raise ValueError(
                f"It is longer than {MAX_TEXT:,} characters, which is the most one "
                "place can hold."
            )
        try:
            text.encode()
        except UnicodeEncodeError:
            raise ValueError(_NO_CHARACTER) from None
    try:
        if not _AT.fullmatch(entry.at):
            raise ValueError
        datetime.fromisoformat(entry.at)
    except ValueError:
        raise ValueError("Its time is not written as the app writes it.") from None


def _what(entry: Entry) -> tuple[object, ...]:
    """What the entry is about: the file has one of each."""
    match entry:
        case Correction():
            place = entry.place
            return ("place", place.element, place.block, place.row, place.column)
        case RowAdded():
            return ("row", entry.row_added.id)
        case LookedAt():
            return ("finding", entry.finding)


def check(sent: Sequence[Entry], read: AsRead, kept: Sequence[Entry]) -> None:
    """Refuse (``RefusedError``) entries that are not of the document as read,
    naming each. An entry that is among ``kept`` as it stands is taken as it is."""
    if len(sent) > MAX_ENTRIES:
        raise RefusedError(
            413,
            "There are more changes than the app keeps for one document "
            f"({MAX_ENTRIES:,}), so the last of them are not saved. Take some back "
            "with U.",
        )
    document = _Document(read)
    kept_as = {_what(entry): entry for entry in kept}
    seen: set[tuple[object, ...]] = set()
    refused: list[Refused] = []
    for at, entry in enumerate(sent):
        what = _what(entry)
        try:
            if what in seen:
                raise ValueError("It is about the same thing as another change.")
            seen.add(what)
            if kept_as.get(what) == entry:
                continue
            _well_formed(entry)
            _fits(document, entry)
        except ValueError as error:
            refused.append(Refused(at=at, why=str(error)))
    if refused:
        raise RefusedError(422, _UNFIT, refused=refused)


# --- Where each change is ---


class _Part(Shape):
    page: int
    type: str


class _Places(Shape):
    """``places.json``: the page of each element and finding that the
    corrections name, so that they can be listed once the reading is another."""

    elements: dict[str, _Part] = Field(default_factory=dict[str, _Part])
    findings: dict[str, int] = Field(default_factory=dict[str, int])


def _element_of(entry: Entry) -> str | None:
    match entry:
        case Correction():
            return entry.place.element
        case RowAdded():
            return entry.row_added.element
        case LookedAt():
            return None


def _places(read: AsRead, entries: Sequence[Entry]) -> _Places:
    elements = {name for one in entries if (name := _element_of(one)) is not None}
    findings = {one.finding for one in entries if isinstance(one, LookedAt)}
    places = _Places()
    for page in read.pages:
        for element in page.elements:
            if element.id in elements:
                part = _Part(page=page.number, type=element.type)
                places.elements[element.id] = part
        for finding in page.findings:
            if finding.id in findings:
                # 0: about the whole document, which is on no one page.
                number = 0 if finding.whole_document else page.number
                places.findings[finding.id] = number
    return places


def _placed(entry: Entry, places: _Places) -> EarlierChange:
    if isinstance(entry, LookedAt):
        page = places.findings.get(entry.finding)
        if page == 0:
            return EarlierChange(change=entry, whole_document=True)
        return EarlierChange(change=entry, page=page)
    part = places.elements.get(_element_of(entry) or "")
    if part is None:
        return EarlierChange(change=entry)
    return EarlierChange(change=entry, page=part.page, part=part.type)


# --- The file ---


def empty(read: AsRead) -> CorrectionsFile:
    return CorrectionsFile(
        schema_version=SCHEMA_VERSION,
        document=read.document,
        result=read.result,
        revision=1,
        corrections=[],
    )


class Corrections:
    """The corrections kept on this computer."""

    def __init__(self, keep: Keep) -> None:
        self._keep = keep
        # Of each reading that was checked again, at which revision, the answered
        # marks that are no more: known only while the app runs.
        self._went: dict[tuple[str, str], tuple[int, frozenset[str]]] = {}

    def note_gone(self, read: AsRead, revision: int, gone: frozenset[str]) -> None:
        """Keep, for as long as the app runs, which answered marks are no more at
        this revision of the file."""
        self._went[read.document, read.result] = (revision, gone)

    def gone(self, read: AsRead, revision: int) -> frozenset[str]:
        """Those, where the check ran at this revision of the file."""
        noted, gone = self._went.get((read.document, read.result), (0, frozenset()))
        return gone if noted == revision else frozenset()

    def kept(self, read: AsRead) -> CorrectionsFile:
        """The file of this reading, an empty one where there is none;
        ``RefusedError`` for one that cannot be read, which is left as it is."""
        return self._file(read.document, read.result) or empty(read)

    def shown(self, read: AsRead) -> CorrectionsFile:
        """As ``kept``, where the reading is the one shown: what its changes are
        listed for once it is left again was not closed by an earlier closing."""
        self._keep.remove_result_file(read.document, read.result, _CLOSED)
        return self.kept(read)

    def _file(self, document: str, result: str) -> CorrectionsFile | None:
        try:
            data = self._keep.read(document, result, NAME, MAX_BYTES)
        except NotKeptError as error:
            raise RefusedError(500, str(error)) from None
        if data is None:
            return None
        try:
            if len(data) > MAX_BYTES:
                raise ValueError
            found = CorrectionsFile.model_validate_json(data, strict=True)
            if (found.document, found.result) != (document, result):
                raise ValueError
        except ValueError:
            path = self._keep.path(document, result, NAME)
            raise RefusedError(
                500,
                f"The corrections kept in {path} cannot be read. The file is left "
                "as it is, and nothing is saved over it.",
            ) from None
        return found

    # --- Of earlier readings ---

    def _left(
        self, document: str, shown: str | None
    ) -> Generator[tuple[str, CorrectionsFile | None]]:
        """The readings, other than the one ``shown``, with changes whose list
        has not been closed, each with its file, ``None`` where that cannot be
        read."""
        try:
            results = self._keep.results(document, NAME)
        except NotKeptError as error:
            raise RefusedError(500, str(error)) from None
        for result in results:
            if result == shown:
                continue
            try:
                found = self._file(document, result)
            except RefusedError:
                found = None
            else:
                if found is None or not found.corrections:
                    continue
            if self._closed_at(document, result) != (
                0 if found is None else found.revision
            ):
                yield result, found

    def _places_kept(self, document: str, result: str) -> _Places:
        """Where the changes of a reading are, as far as that is kept."""
        try:
            data = self._keep.read(document, result, _PLACES, MAX_BYTES)
            return _Places() if data is None else _Places.model_validate_json(data)
        except (NotKeptError, ValueError):
            return _Places()

    def _closed_at(self, document: str, result: str) -> int | None:
        try:
            data = self._keep.read(document, result, _CLOSED, 1024)
            return (
                None
                if data is None
                else ClosedReading.model_validate_json(data).revision
            )
        except (NotKeptError, ValueError):
            return None  # Not known to be closed: it is listed.

    def behind(self, document: str, shown: str | None) -> bool:
        """Whether changes of an earlier reading are still to be listed, where
        the reading with the result ``shown`` is, or one with no result."""
        try:
            return next(self._left(document, shown), None) is not None
        except RefusedError:
            return True

    def earlier(self, document: str, shown: str | None) -> EarlierReadings:
        """The changes of earlier readings that are still to be listed;
        ``RefusedError``."""
        readings: list[EarlierReading] = []
        unread: list[UnreadReading] = []
        for result, found in self._left(document, shown):
            if found is None:
                path = str(self._keep.path(document, result, NAME))
                unread.append(UnreadReading(result=result, path=path))
                continue
            places = self._places_kept(document, result)
            items = [_placed(one, places) for one in found.corrections]
            readings.append(
                EarlierReading(result=result, revision=found.revision, items=items)
            )
        return EarlierReadings(readings=readings, unread=unread)

    def close(self, document: str, shown: str | None, closed: CloseEarlier) -> None:
        """Note that the list of these readings was closed, at the revision that
        was listed; ``RefusedError``. Nothing is deleted."""
        try:
            with self._keep.changing():
                kept = self._keep.results(document, NAME)
                for one in closed.readings:
                    if one.result in kept and one.result != shown:
                        content = one.model_dump_json().encode()
                        self._keep.write(document, one.result, _CLOSED, content)
        except NotKeptError as error:
            raise RefusedError(507, f"It could not be closed: {error}") from None

    def place(self, read: AsRead, pages: Mapping[str, int], stood: int | None) -> None:
        """Keep the page of each of these marks of the corrected figures, which
        is on no page of what was read, so that an answer to one is listed with
        its page once the reading is another. Where that cannot be done, it is
        listed without one."""
        with (
            contextlib.suppress(RefusedError, NotKeptError),
            self._keep.changing(),
            self._still(read, stood),
        ):
            places = self._places_kept(read.document, read.result)
            if pages.items() <= places.findings.items():
                return
            places.findings.update(pages)
            content = places.model_dump_json().encode()
            self._keep.write(read.document, read.result, _PLACES, content)

    def any_of(self, document: str) -> bool:
        """Whether anything was changed in any reading of the document."""
        return self._keep.holds(document, NAME)

    def stands(self, read: AsRead) -> int | None:
        """Which folder of the document's there is as a save is asked for."""
        return self._keep.stands(read.document)

    @contextlib.contextmanager
    def _still(self, read: AsRead, stood: int | None) -> Generator[None]:
        """The result's files held for writing, where the document is still the one
        that was there when the save was asked for."""
        if stood is not None and self._keep.stands(read.document) != stood:
            raise RefusedError(
                410,
                "The document was deleted while this was being saved, so nothing "
                "was saved.",
            )
        with self._keep.locked(read.document, read.result):
            yield

    def save(
        self,
        sent: CorrectionsFile,
        read: AsRead,
        say: Callable[[str], None] = lambda line: None,
        stood: int | None = None,
    ) -> CorrectionsFile:
        """Keep ``sent`` in place of the file, and give the file as it is now;
        ``RefusedError``, and then the file is as it was. ``say`` is told of a
        change that is saved and may not survive a power cut. ``stood`` is what
        `stands` answered when the save was asked for: if the document's folder
        has gone since, nothing is made anew for it."""
        if (sent.document, sent.result) != (read.document, read.result):
            raise RefusedError(
                409,
                "These corrections are of another reading of the document, and were "
                "not saved. Load the document again.",
                self.kept(read),
            )
        try:
            with self._keep.changing(), self._still(read, stood):
                current = self.kept(read)
                if sent.revision != current.revision:
                    raise RefusedError(
                        409,
                        "Corrections were saved from another window since this one "
                        "loaded them, so these were not saved.",
                        current,
                    )
                check(sent.corrections, read, current.corrections)
                # Before the corrections, so that none is kept without its place;
                # added to what is there, as these may yet not be written.
                places = self._places_kept(read.document, read.result)
                now = _places(read, sent.corrections)
                places.elements.update(now.elements)
                places.findings.update(now.findings)
                content = places.model_dump_json().encode()
                self._keep.write(read.document, read.result, _PLACES, content)
                stored = sent.model_copy(update={"revision": current.revision + 1})
                content = stored.model_dump_json(exclude_none=True, indent=1) + "\n"
                data = content.encode()
                if len(data) > MAX_BYTES:
                    raise RefusedError(413, _TOO_LARGE)
                unflushed = self._keep.write(read.document, read.result, NAME, data)
                if unflushed:
                    say(
                        f"avikala app: the change is saved, but {unflushed}, so it "
                        "may not survive a power cut."
                    )
        except NotKeptError as error:
            raise RefusedError(507, f"The change was not saved: {error}") from None
        return stored


# --- The document with its corrections ---


@dataclass(frozen=True)
class Corrected:
    """A document with its corrections in it."""

    pages: list[Page]
    """As read, with what was put in its place. A row that was added stands
    where it belongs, so the rows of its table are numbered anew here; ``rows``
    says which is which. Findings are those of the document as read."""
    rows: Mapping[tuple[str, int], Sequence[int | str]]
    """For each table with an added row, by element ID and block, and for each of
    its rows in order: the number it was read as, or the added row's ID. Places
    and findings name a row by that (see "The shapes")."""
    not_applied: Sequence[Correction | RowAdded]
    """Entries whose place is not there, or holds something else now."""


def _with_rows(table: Table, added: Sequence[RowAdded]) -> Table:
    """``table`` with these rows before those they name, those before the same
    one in the order given."""
    befores = sorted(row.row_added.before for row in added)

    def moved(row: int) -> int:
        return row + bisect_right(befores, row)

    cells: list[Cell] = []
    for cell in table.cells:
        last = cell.row + (cell.row_span or 1) - 1
        span = moved(last) - moved(cell.row) + 1
        cells.append(
            cell.model_copy(
                update={"row": moved(cell.row), "row_span": span if span > 1 else None}
            )
        )
    merged = _spanning_rows(table)
    for at, row in enumerate(sorted(added, key=lambda one: one.row_added.before)):
        before = row.row_added.before
        covered = _through(merged, before)
        cells += (
            Cell(row=before + at, column=column, text=text)
            for column, text in enumerate(row.now, 1)
            if column not in covered
        )
    cells.sort(key=lambda cell: (cell.row, cell.column))
    return table.model_copy(update={"rows": table.rows + len(added), "cells": cells})


def _row_names(rows: int, added: Sequence[RowAdded]) -> list[int | str]:
    before: dict[int, list[str]] = {}
    for row in added:
        before.setdefault(row.row_added.before, []).append(row.row_added.id)
    names: list[int | str] = []
    for number in range(1, rows + 2):
        names += before.get(number, [])
        if number <= rows:
            names.append(number)
    return names


def _rewritten(block: Block | None, element: Element, now: str) -> Block:
    """The block with ``now`` as its source; for a part that was not read, one of
    the kind its element calls for."""
    match block:
        case TableBlock():
            table = block.table.model_copy(update={"caption": now or None})
            return block.model_copy(update={"table": table})
        case TextBlock():
            return text_block(now, block.heading)
        case FormulaBlock():
            return block.model_copy(update={"latex": now})
        case CodeBlock() | SourceBlock():
            return block.model_copy(update={"text": now})
        case _ if element.type == "formula":
            return FormulaBlock(kind="formula", latex=now)
        case _ if element.type == "code":
            return CodeBlock(kind="code", text=now)
        case _:
            return text_block(now)


def _changed(
    element: Element, texts: Sequence[Correction], added: Sequence[RowAdded]
) -> Element:
    """``element`` with these corrections of it, each of which fits."""
    blocks = dict(enumerate(element.blocks, 1))
    cells: dict[int, dict[tuple[int, int], str]] = {}
    for correction in texts:
        place = correction.place
        if place.row is not None and place.column is not None:
            cells.setdefault(place.block, {})[place.row, place.column] = correction.now
        else:
            blocks[place.block] = _rewritten(
                blocks.get(place.block), element, correction.now
            )
    for number in {*cells, *(row.row_added.block for row in added)}:
        block = blocks[number]
        assert isinstance(block, TableBlock)  # noqa: S101 - each correction fits
        table = block.table
        changes = dict(cells.get(number, {}))
        made = [
            # What a person typed is plain text, with no parts of what was read.
            cell.model_copy(
                update={"text": changes.pop((cell.row, cell.column)), "parts": None}
            )
            if (cell.row, cell.column) in changes
            else cell
            for cell in table.cells
        ]
        # What is left fills a place of a short row, which had no cell.
        made += (
            Cell(row=row, column=column, text=text)
            for (row, column), text in changes.items()
        )
        made.sort(key=lambda cell: (cell.row, cell.column))
        table = table.model_copy(update={"cells": made})
        if rows := [row for row in added if row.row_added.block == number]:
            table = _with_rows(table, rows)
        blocks[number] = block.model_copy(update={"table": table})
    update: dict[str, object] = {"blocks": [blocks[at] for at in sorted(blocks)]}
    if element.status == "failed" and texts:
        update |= {"status": "succeeded", "error": None}
    return element.model_copy(update=update)


def apply(read: AsRead, entries: Sequence[Entry]) -> Corrected:
    """The document with its corrections. What was read is left as it is."""
    document = _Document(read)
    texts: dict[str, list[Correction]] = {}
    added: dict[str, list[RowAdded]] = {}
    not_applied: list[Correction | RowAdded] = []
    for entry in entries:
        if isinstance(entry, LookedAt):
            continue
        try:
            _fits(document, entry)
        except ValueError:
            not_applied.append(entry)
            continue
        if isinstance(entry, Correction):
            texts.setdefault(entry.place.element, []).append(entry)
        else:
            added.setdefault(entry.row_added.element, []).append(entry)

    rows: dict[tuple[str, int], list[int | str]] = {}
    for identifier, of_element in added.items():
        element = document.elements[identifier]
        for number in {row.row_added.block for row in of_element}:
            block = element.blocks[number - 1]
            assert isinstance(block, TableBlock)  # noqa: S101 - each row fits
            here = [row for row in of_element if row.row_added.block == number]
            rows[identifier, number] = _row_names(block.table.rows, here)

    pages = [
        page.model_copy(
            update={
                "elements": [
                    _changed(one, texts.get(one.id, []), added.get(one.id, []))
                    if one.id in texts or one.id in added
                    else one
                    for one in page.elements
                ]
            }
        )
        for page in read.pages
    ]
    return Corrected(pages, rows, not_applied)


# --- For the list of documents ---


def _on_table(document: _Document, mark: Finding) -> bool:
    """Whether the finding stands on a table that is drawn as a grid."""
    element = document.elements.get(mark.element or "")
    return element is not None and isinstance(
        _block(element, mark.block or 1), TableBlock
    )


def _changed_in_part(read: AsRead, entries: Sequence[Entry]) -> set[str]:
    """The findings on a part of which something that they name was changed."""
    texts = [entry for entry in entries if isinstance(entry, Correction)]
    if not texts:
        return set()
    document = _Document(read)
    # For each element, what was changed of it: the block, and for a cell the rows
    # and columns that it covers.
    changed: dict[str, list[tuple[int, range | None, range | None]]] = {}
    for entry in texts:
        place = entry.place
        rows = columns = None
        if place.row is not None and place.column is not None:
            rows, columns = document.covers(place)
        changed.setdefault(place.element, []).append((place.block, rows, columns))
    found: set[str] = set()
    for page in read.pages:
        for mark in page.findings:
            whole = not mark.rows and not mark.columns and _on_table(document, mark)
            for block, rows, columns in changed.get(mark.element or "", []):
                # A table as a whole is changed by no change of one place.
                if mark.block not in (None, block) or whole:
                    continue
                if rows is None or columns is None:  # A text, or a caption.
                    named = not mark.rows and not mark.columns
                else:
                    named = (not mark.rows or any(at in rows for at in mark.rows)) and (
                        bool(mark.missing_above)
                        or not mark.columns
                        or any(at in columns for at in mark.columns)
                    )
                if named:
                    found.add(mark.id)
    return found


def _of_a_table(entry: Entry) -> bool:
    """Whether it can change what the check of a table finds."""
    return isinstance(entry, RowAdded) or (
        isinstance(entry, Correction) and entry.place.row is not None
    )


def listed_with(listed: Listed, read: AsRead, corrections: Corrections) -> Listed:
    """``listed`` with what a person has changed and answered, where anything;
    where the file cannot be read, a check that says so."""
    if corrections.behind(read.document, read.result):
        listed = listed.model_copy(update={"earlier": True})
    try:
        file = corrections.shown(read)
        entries = file.corrections
    except RefusedError:
        unread = Check(
            id="corrections",
            name="What you changed",
            state="could_not_run",
            why="The file of your changes cannot be read.",
        )
        return listed.model_copy(update={"checks": [*listed.checks, unread]})
    if not entries:
        return listed
    looked = [entry.finding for entry in entries if isinstance(entry, LookedAt)]
    # A mark that was answered after a part of what it names was changed is not one
    # that was left as read, and nor is one that a later change took.
    apart = _changed_in_part(read, entries) | corrections.gone(read, file.revision)
    # Where no table was changed, the check of tables gives no mark of its own: an
    # answer to one that is not there is of a change that was taken back. A mark
    # that goes with a language and is not there is of one named before.
    tables = any(_of_a_table(entry) for entry in entries)
    apart |= {
        one
        for one in set(looked)
        - {mark.id for page in read.pages for mark in page.findings}
        if not tables or one.startswith(tuple(f"{name}-" for name in WITH_THE_LANGUAGE))
    }
    left = sum(finding not in apart for finding in looked)
    answered = Answered(changed=len(entries) - len(looked), left=left)
    # Only what is still open says in the headline that much is unsure.
    unsure = [one for one in listed.unsure or () if one.id not in looked]
    return listed.model_copy(update={"corrected": answered, "unsure": unsure or None})


async def held_back(document: Kept, corrections: Corrections) -> HeldBack | None:
    """What a new reading of the document would start without; ``None`` where
    that is nothing."""
    if not corrections.any_of(document.key):
        return None
    read = await document.as_read()
    if read is None:
        # Of a reading with no result nothing can have been changed; where its
        # checks cannot be had, what is changed cannot be told.
        if document.nothing_read():
            return None
        return HeldBack(changed=0, left=0, unknown=True)
    try:
        entries = corrections.kept(read).corrections
    except RefusedError:
        return HeldBack(changed=0, left=0, unknown=True)
    if not entries:
        return None
    listed = listed_with(await document.listed(), read, corrections)
    assert listed.corrected is not None  # noqa: S101 - there are entries
    return HeldBack(changed=listed.corrected.changed, left=listed.corrected.left)


# --- The calls ---


def _answer(shape: Shape, status: int = 200) -> Response:
    return JSONResponse(shape.model_dump(mode="json", exclude_none=True), status)


def _refusal(refused: RefusedError) -> Response:
    said = NotSaved(
        error=str(refused), current=refused.current, refused=refused.refused
    )
    return _answer(said, refused.status)


async def _body(request: Request) -> bytes:
    """What was sent, read no further than it may be long."""
    too_large = RefusedError(413, _TOO_LARGE)
    length = request.headers.get("content-length", "")
    if length.isdigit() and int(length) > MAX_BYTES:
        raise too_large
    received = bytearray()
    async for chunk in request.stream():
        received += chunk
        if len(received) > MAX_BYTES:
            raise too_large
    return bytes(received)


def _sent(data: bytes) -> CorrectionsFile:
    try:
        return CorrectionsFile.model_validate_json(data, strict=True)
    except ValidationError:
        if unfit := _not_written(data):
            raise RefusedError(422, _UNFIT, refused=unfit) from None
        raise RefusedError(
            422,
            "The app could not read what this page sent, so nothing of it was saved.",
        ) from None


def _not_written(data: bytes) -> list[Refused]:
    """The entries of what was sent that are not written as entries are; none
    where the fault is not in an entry. Read once more by a parser that takes
    half a character, so that the entry which holds it can be named."""
    try:
        entries: object = json.loads(data)["corrections"]
    except (ValueError, TypeError, KeyError, RecursionError):
        return []
    if not isinstance(entries, list):
        return []
    refused: list[Refused] = []
    for at, entry in enumerate(cast("list[object]", entries)):
        try:
            _ENTRY.validate_json(
                json.dumps(entry, ensure_ascii=False).encode(), strict=True
            )
        except UnicodeEncodeError:
            refused.append(Refused(at=at, why=_NO_CHARACTER))
        except (ValueError, RecursionError):
            why = "It is not written as the app writes a change."
            refused.append(Refused(at=at, why=why))
    return refused


def routes(
    sources: Mapping[str, Source],
    corrections: Corrections,
    *,
    deleted: Callable[[str], bool] = lambda id_: False,
    say: Callable[[str], None] = lambda line: None,
) -> list[Route]:
    one_at_a_time = asyncio.Lock()

    async def as_read(request: Request, asking: bool = False) -> AsRead | Response:
        """What corrections of the document are of now, or why there is none."""
        name = request.path_params["document"]
        source = sources.get(name)
        if source is None:
            if deleted(name):
                said = "This document was deleted, so nothing was saved."
                return JSONResponse({"error": said}, 410)
            return JSONResponse({"error": "there is no such thing here"}, 404)
        read = await source.as_read()
        if read is not None:
            return read
        listed = await source.listed()
        if listed.state in ("opening", "waiting", "reading"):
            # One who asks for what is kept is told that there is none yet, below.
            if not asking:
                said = "This document is being read, so nothing was saved."
                return JSONResponse({"error": said}, 409)
        # Where something was changed, that nothing can be had is not said to be
        # that there is nothing.
        elif isinstance(source, Kept) and source.nothing_read():
            # There is no result to correct; what was changed of an earlier one
            # is listed.
            if asking:
                return Response(status_code=204)
            said = "Nothing was read, so nothing was saved."
            return JSONResponse({"error": said}, 409)
        elif listed.state == "finished" or (
            isinstance(source, Kept) and corrections.any_of(source.key)
        ):
            said = "What was read cannot be had just now, so nothing was saved."
            return JSONResponse({"error": said}, 503)
        elif asking and listed.pages:  # One that ended with nothing read.
            return Response(status_code=204)
        return JSONResponse({"error": "there is no such thing here"}, 404)

    async def found(request: Request) -> Response:
        read = await as_read(request, asking=True)
        if isinstance(read, Response):
            return read
        try:
            return _answer(await asyncio.to_thread(corrections.shown, read))
        except RefusedError as refused:
            return _refusal(refused)

    async def save(request: Request) -> Response:
        read = await as_read(request)
        if isinstance(read, Response):
            return read
        # Before anything is waited for: the document may be deleted meanwhile.
        stood = corrections.stands(read)
        try:
            data = await _body(request)
            async with one_at_a_time:
                stored = await asyncio.to_thread(
                    lambda: corrections.save(_sent(data), read, say, stood)
                )
        except RefusedError as refused:
            if refused.status >= 500:
                say(f"avikala app: {refused}")
            return _refusal(refused)
        except ClientDisconnect:  # Nothing was saved, and nobody to tell.
            return Response(status_code=400)
        return _answer(Saved(revision=stored.revision))

    async def shown(request: Request) -> tuple[str, str | None] | Response:
        """The document and the result that it shows, ``None`` where it shows a
        reading that has none; or why that cannot be told."""
        source = sources.get(request.path_params["document"])
        if isinstance(source, Kept):
            await source.listed()  # Looked at again, as another app may have.
            if source.nothing_read():
                return source.key, None
        read = await as_read(request, asking=True)
        if isinstance(read, Response):
            return read
        return read.document, read.result

    async def earlier(request: Request) -> Response:
        found_ = await shown(request)
        if isinstance(found_, Response):
            return found_
        try:
            return _answer(await asyncio.to_thread(corrections.earlier, *found_))
        except RefusedError as refused:
            return _refusal(refused)

    async def close(request: Request) -> Response:
        found_ = await shown(request)
        if isinstance(found_, Response):
            return found_
        try:
            closed = CloseEarlier.model_validate_json(await _body(request))
            await asyncio.to_thread(corrections.close, *found_, closed)
        except ValidationError:
            return JSONResponse({"error": "what was sent is not a list to close"}, 422)
        except RefusedError as refused:
            return _refusal(refused)
        except ClientDisconnect:
            return Response(status_code=400)
        return JSONResponse({})

    path = "/api/documents/{document}/corrections"
    return [
        Route(path, found),
        Route(path, save, methods=["PUT"]),
        Route(path + "/earlier", earlier),
        Route(path + "/earlier/close", close, methods=["POST"]),
    ]
