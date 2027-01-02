"""Findings (C316): what a check says about one place in a document that a person
should look at.

This is the one place where checks plug in. A check is a function that is given a
``Subject``, the document as the app shows it, and returns an ``Answer``: what it
found, and, if it could not run or did not look at all it should, why in words.
``Checks.register`` adds one. The app makes each finding's ID, holds each to a
place that is there and counts them, so that a check knows nothing of the
interface.

**Findings that come with a result** (in lists ``findings`` and ``checks``, which
``result.v1`` 1.1.0 is to add) are read by ``reported`` and nowhere else, held to their
places as the app's own are, and listed with them. Where both say the same, the
result's is shown. Such a finding can have needed the picture, so it is never
worked out again: it stands until a person answers it.

**Where checks run.** Each in a process of its own, ended once it has answered,
with a time limit: the same kind of process that opens a document
(``processes``). ``python -m avikala_app.findings`` reads the result, runs the
one check it is asked for and sends back its findings. A check that raises,
hangs, holds the interpreter's lock, crashes, is refused memory or sends too
much loses that process and nothing else: it counts as not run, with the reason,
and the server and the document are as they were. Only a check that reads the
pages and nothing more, such as which parts failed, is run ``here``, in a thread
of the server, so that what it marks cannot be lost with a process.
"""

import asyncio
import hashlib
import importlib
import json
import logging
import re
import sys
import unicodedata
from collections import Counter
from collections.abc import Awaitable, Callable, Iterator, Mapping, Sequence
from dataclasses import asdict, dataclass, replace
from functools import cached_property
from pathlib import Path
from typing import Any, get_args, overload

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    TypeAdapter,
    ValidationError,
)

from avikala.pipeline.profiles import load_profile
from avikala.pipeline.table_check import (
    Answer as TotalAnswer,
)
from avikala.pipeline.table_check import (
    Reason as TableReason,
)
from avikala.pipeline.table_check import (
    Sums,
    TableChecked,
    TableTotal,
    Why,
    check_table,
)
from avikala.pipeline.table_grid import Table, read_table
from avikala.pipeline.tables import heading_rows
from avikala.result import Check as ResultCheck
from avikala.result import Element as Read
from avikala.result import ElementType, Result, TextFormat
from avikala.result import Finding as ResultFinding
from avikala_app.content import (
    Shown,
    Unchecked,
    by_page,
    page_of,
    tables_shown,
    uncollected,
)
from avikala_app.processes import (
    DocumentProcess,
    DocumentProcessError,
    Reason,
    command_of,
    serve,
)
from avikala_app.shapes import (
    Block,
    CheckState,
    Counts,
    Element,
    Finding,
    FindingKind,
    Page,
    TableBlock,
    Unjudged,
)
from avikala_app.shapes import Check as CheckShape

_log = logging.getLogger(__name__)

COMMAND = command_of("avikala_app.findings")

TIME_LIMIT = 30.0
"""The seconds one check may take, the start of its process and the reading of
the result included."""

MAX_FINDINGS = 5_000
"""Of one check that is run apart. More are not listed, and the check counts as
not run. A check run ``here`` is the app's own and is not bounded: the parts that
failed are all listed, however many, so that their count is true."""

# Why a check that was run apart gave no answer, in words.
_NOT_RUN: dict[Reason, str] = {
    "timed_out": "It took longer than {limit:g} s, and was stopped.",
    "crashed": "It stopped before it was done.",
    "flooded": "It gave back more than the app takes.",
    "no_memory": "It needed more memory than the app allows.",
    "failed": "It failed while it ran.",
    "not_started": "It could not be started.",
}
_CHANGED = "The result file changed while it was being checked."

_IDENTIFIER = re.compile(r"[a-z0-9_-]{1,40}")

# The most of an element's error message that a reason quotes.
_MAX_QUOTED = 300

# Why a total was not judged that says something of its whole table, not of a
# cell, so that one finding says it for all of them.
_OF_THE_TABLE = (Why.TOO_LARGE, Why.TOO_MANY)


@dataclass(frozen=True)
class Found:
    """One finding as a check gives it. Pages, blocks, rows and columns are
    counted from 1."""

    kind: FindingKind
    rule: str
    """Which of the check's rules it is. Part of the finding's ID, as ``reason``
    is not, so that rewording one leaves the ID."""
    reason: str
    page: int
    element: str | None = None
    """``None`` for a finding about the page."""
    block: int | None = None
    rows: tuple[int, ...] = ()
    columns: tuple[int, ...] = ()
    rows_added: tuple[str, ...] = ()
    found: str | None = None
    expected: str | None = None
    missing_above: bool = False
    """A row may be missing above the first of ``rows``."""
    missing_after: int | None = None
    """A column may be missing after this one, 0 before the first; ``None``
    where the place is not known."""

    whole_document: bool = False
    """About every page, and listed on the first."""
    told_apart: str = ""
    """What goes into the ID in place of ``rule``, where a rule's name alone does
    not tell two findings apart. An ID is what a person's answer is kept by, so
    what goes into one stays."""


@dataclass(frozen=True)
class Answer:
    """What a check says of a document."""

    findings: Sequence[Found] = ()
    could_not_run: str | None = None
    """Why the check did not look at all it should have, in words."""
    partly: bool = False
    """It looked at some of what it should have: ``could_not_run`` says at what
    not."""
    stated: tuple[int, int, int, int, int] | None = None
    """Of the check of tables: how many stated totals add up, are marked and
    could not be judged, how many tables hold figures, and of how many of these
    no total was recognised. ``None``: not said."""


@dataclass(frozen=True)
class Grid:
    """A table the app shows, or lines that look like rows of one, and where."""

    page: int
    element: str
    block: int | None
    table: Table | None
    """Its rows and cells, counted from 0; ``None`` if no check is to look at it,
    for ``why``."""
    why: Unchecked | None = None


@dataclass(frozen=True)
class Subject:
    """What a check looks at: a document, as read or with its corrections."""

    pages: Sequence[Page]
    """In order, as the app shows them, without findings."""
    tables: Sequence[Grid] = ()
    """Every table that is shown, in the order shown, but for those of pages read
    whole."""
    may_be_whole: Sequence[int] | None = None
    """The numbers of the only pages that can be one element, read whole or not
    at all, where that is known without looking at each."""


class _Pages(Sequence[Page]):
    """The pages of a result as the app shows them, each made when it is first
    looked at: a check of tables looks at few of a hundred thousand elements."""

    def __init__(self, elements: Sequence[Sequence[Read]]) -> None:
        self._elements = elements
        self._made: dict[int, Page] = {}

    def __len__(self) -> int:
        return len(self._elements)

    @overload
    def __getitem__(self, index: int) -> Page: ...
    @overload
    def __getitem__(self, index: slice) -> list[Page]: ...
    def __getitem__(self, index: int | slice) -> Page | list[Page]:
        if isinstance(index, slice):
            return [self[at] for at in range(len(self))[index]]
        at = range(len(self))[index]  # ``IndexError`` past the last.
        if at not in self._made:
            self._made[at] = page_of(at + 1, self._elements[at])
        return self._made[at]


def pages_of(result: Result) -> Sequence[Page]:
    """The pages of ``result`` as the app shows them, each made when it is first
    looked at."""
    return _Pages(by_page(result))


def subject(result: Result) -> Subject:
    """What the checks look at in ``result``."""
    elements = by_page(result)
    pages = _Pages(elements)
    # What a page read whole is made of: ``content`` says which of these is one.
    may_be_whole = [
        number
        for number, of_page in enumerate(elements, 1)
        if any(
            one.layout_label is None and one.type is ElementType.OTHER
            for one in of_page
        )
    ]
    tables = [
        Grid(element.page, element.id, one.block, one.table, one.why)
        for of_page in elements
        for element in of_page
        for one in _shown(element)
    ]
    return Subject(pages, tables, may_be_whole)


def _shown(element: Read) -> list[Shown]:
    try:
        return tables_shown(element)
    except Exception as error:
        # The type alone: a message could quote the document.
        _log.warning("a table could not be read: %s", type(error).__name__)
        return [Shown(None, None, "unreadable")]


@dataclass(frozen=True)
class Check:
    id: str
    name: str
    """In words, as the app says what was checked."""
    run: Callable[[Subject], Answer]
    here: bool = False
    """Run in the server's own process: only for what cannot take long or
    fail."""


class Checks:
    """The checks the app runs, in the order they were registered."""

    def __init__(self) -> None:
        self._checks: list[Check] = []

    def register(
        self,
        run: Callable[[Subject], Answer],
        *,
        identifier: str,
        name: str,
        here: bool = False,
    ) -> None:
        """Add the check ``run``. Unless it is run ``here``, it must be a function
        at the top of a module, which the process it runs in imports."""
        if not _IDENTIFIER.fullmatch(identifier):
            raise ValueError("a check's ID is small letters, digits, - and _")
        if any(identifier == check.id for check in self._checks):
            raise ValueError(f"there is a check {identifier} already")
        top = getattr(sys.modules.get(run.__module__), run.__qualname__, None)
        if not here and (run.__module__ == "__main__" or top is not run):
            raise ValueError("a check is a function at the top of a module")
        self._checks.append(Check(identifier, name, run, here))

    def __iter__(self) -> Iterator[Check]:
        return iter(self._checks)


@dataclass(frozen=True)
class Marked:
    """What the checks said of one document."""

    findings: Sequence[Finding] = ()
    checks: Sequence[CheckShape] = ()

    @cached_property
    def _by_page(self) -> Mapping[int, Sequence[Finding]]:
        pages: dict[int, list[Finding]] = {}
        for finding in self.findings:
            pages.setdefault(finding.page, []).append(finding)
        return pages

    def of_page(self, number: int) -> list[Finding]:
        return list(self._by_page.get(number, ()))

    def counts(self) -> Counts:
        counts: dict[str, int] = {}
        for finding in self.findings:
            counts[finding.kind] = counts.get(finding.kind, 0) + 1
        if gathered := sum(len(check.unjudged or ()) for check in self.checks):
            counts["gathered"] = gathered
        return Counts.model_validate(counts)


# --- What a result says was checked ---


class _Lists(BaseModel):
    """The two lists of ``result.v1``, by themselves."""

    model_config = ConfigDict(extra="ignore", frozen=True)

    findings: tuple[ResultFinding, ...] = Field(default=(), strict=False)
    checks: tuple[ResultCheck, ...] = Field(default=(), strict=False)


def reported(data: bytes) -> _Lists | None:
    """The findings and checks of the result ``data``: the one place they are
    read. ``None`` where they cannot be, which the app says."""
    # Most results have neither, and are not gone through again. A name can be
    # written with escapes, so bytes that hold any are read.
    if not any(sign in data for sign in (b'"findings"', b'"checks"', b"\\u")):
        return _Lists()
    try:
        return _Lists.model_validate_json(data)
    except ValidationError:
        return None


def _reported_in(result: Path, sha256: str, size: int) -> _Lists | None:
    """``reported`` of the file, where it is still the one that is shown; that it
    is not is said by the checks that run apart."""
    try:
        with result.open("rb") as file:
            data = file.read(size + 1)
    except OSError:
        return _Lists()
    if hashlib.sha256(data).hexdigest() != sha256:
        return _Lists()
    with uncollected():
        return reported(data)


# The check of how sure the reader was (core, #311). A finding of it names one
# part, or none where it is about a page or the whole document. Much of one is
# unsure under one rule alone; a page with more unsure parts than are marked one
# by one has another.
UNSURE_CHECK = "unsure_reading"
_MUCH = "mostly_unsure"


def asks_how_sure(profile: str) -> bool:
    """Whether the reader, with ``profile``, asks how sure it was of what it
    wrote."""
    try:
        loaded = load_profile(profile)
    except (OSError, ValueError):
        return False
    return bool(getattr(loaded, "token_probabilities", False))


# What a check of a result is called, in words; another is called by its ID.
_NAMES = {
    "language_script": "Whether the text is in the script of the named language",
    "lost_column": "Whether a table may have lost a column",
    UNSURE_CHECK: "Parts the reader was not sure of",
    "result": "What the result says of its checks",
}
_UNREAD_ID = "result"
# A check's states, from the best to the worst.
_BY_WORSE: tuple[CheckState, ...] = get_args(CheckState)


def _named(identifier: str) -> str:
    return (
        _NAMES.get(identifier)
        or " ".join(re.split("[_-]+", identifier)).strip(" ").capitalize()
    )


def _block_of(element: Element | None, said: ResultFinding) -> int | None:
    """The block, from 1, that a result's finding is on: the table that it names
    among those the element shows, or the only one."""
    if element is None:
        return None
    tables = [
        number
        for number, block in enumerate(element.blocks, 1)
        if block.kind in ("table", "source")
    ]
    if said.table is None:
        return tables[0] if len(tables) == 1 else None
    return tables[said.table - 1] if said.table <= len(tables) else None


def _at_the_same(check: str, found: Found) -> tuple[object, ...]:
    """What makes two findings one: the same check, rule and place."""
    return (
        check,
        found.rule,
        found.page,
        found.element,
        found.block,
        found.rows,
        found.columns,
        found.missing_after,
    )


def _listed_on(said: ResultFinding) -> int:
    """The page a finding is listed on. One with no page is about the whole
    document, and is listed on the first."""
    return said.page or 1


def _of_result(said: _Lists, pages: Sequence[Page]) -> list[tuple[str, Found]]:
    """The findings of a result, each with its check and held to a place as the
    app's own are. One said twice over is shown once: they are told apart as the
    result has them, since placing can take away what differs."""
    named = {page for one in said.findings if (page := _listed_on(one)) <= len(pages)}
    elements = {
        (number, element.id): element
        for number in named
        for element in pages[number - 1].elements
    }
    made: list[tuple[str, Found]] = []
    for one in dict.fromkeys(said.findings):
        element = elements.get((_listed_on(one), one.element or ""))
        found = Found(
            kind=one.kind.value,
            rule=one.rule,
            reason=one.reason,
            page=_listed_on(one),
            element=one.element,
            block=_block_of(element, one),
            rows=one.rows or (),
            columns=one.columns or (),
            found=one.found,
            expected=one.expected,
            missing_after=one.missing_after,
            whole_document=one.page is None,
        )
        if (placed := _placed(found, len(pages), elements)) is not None:
            made.append((one.check, placed))
    return made


def placed_findings(
    said: Sequence[ResultFinding], pages: Sequence[Page]
) -> list[Finding]:
    """Findings as ``result.v1`` holds them, each held to a place of ``pages`` and
    with its ID, as those of a result are."""
    return identified(_of_result(_Lists(findings=tuple(said)), pages))


def not_asked(again: bool, helps: bool) -> CheckShape:
    """That how sure the reader was is not known, of a reading that does not hold
    it: said quietly, and no check that failed. ``again``: the document can be
    read again. ``helps``: that is worth saying where no check reads the words."""
    return CheckShape(
        id=UNSURE_CHECK,
        name=_named(UNSURE_CHECK),
        state="could_not_run",
        why="It was read before this was possible." if again else None,
        quiet=True,
        again=True if again and helps else None,
    )


def check_of(identifier: str, state: CheckState, why: str | None) -> CheckShape:
    """A check of a result by its ID, as the app says it."""
    return CheckShape(id=identifier, name=_named(identifier), state=state, why=why)


def _with_result(
    states: dict[str, CheckShape], said: _Lists | None
) -> list[CheckShape]:
    """The app's checks with those of the result: what either could not look at
    is not said to have been looked at."""

    def short(identifier: str, state: CheckState, why: str | None) -> None:
        held = states.get(identifier)
        if held is None:
            states[identifier] = CheckShape(
                id=identifier, name=_named(identifier), state=state, why=why
            )
            return
        # A result may name one of the app's checks: the worse state is kept,
        # with what each says.
        states[identifier] = held.model_copy(
            update={
                "state": max(held.state, state, key=_BY_WORSE.index),
                "why": " ".join(one for one in (held.why, why) if one) or None,
            }
        )

    if said is None:
        why = "What it says was checked could not be read."
        short(_UNREAD_ID, "could_not_run", why)
    for one in said.checks if said else ():
        short(one.id, one.state.value, one.why)
    return list(states.values())


# What one check could not judge is said once for the document, under the check,
# and not marked place by place (C316): a mark at every small table would teach a
# reader to look past the others. Should a result come to count such places in
# ``checks`` instead, only this goes.
_GATHERED = "lost_column"
# The rules whose places are only counted until they are asked for. A table that
# lies on its side, is too grainy or has no picture, and a rule that is not known,
# are named: a large table can be among them.
_COUNTED = frozenset({"small_table", "little_writing", "no_grid", "further_table"})


def _tables_of(page: Page) -> dict[str, int]:
    """Which of the page's tables each element is that is one, from 1."""
    tables = (one.id for one in page.elements if one.type == "table")
    return {element: number for number, element in enumerate(tables, 1)}


def _a_table(text: str) -> Table | None:
    return read_table(text, TextFormat.HTML) or read_table(text, TextFormat.MARKDOWN)


def _several_in(blocks: Sequence[Block]) -> bool:
    """Whether the blocks of an element show more than one table: as two that are
    drawn, or as text shown as it was read whose first table leaves another out,
    which is how core tells."""
    if sum(block.kind == "table" for block in blocks) > 1:
        return True
    shown = (_a_table(block.text) for block in blocks if block.kind == "source")
    return any(
        _a_table(piece) is not None
        for table in shown
        if table is not None
        for piece in table.left_out
    )


def _holding_several(page: Page) -> set[str]:
    """The elements of the page that hold more than one table."""
    return {element.id for element in page.elements if _several_in(element.blocks)}


def _gathered(
    theirs: Sequence[tuple[str, Found]],
    said: _Lists,
    pages: Sequence[Page],
) -> tuple[list[tuple[str, Found]], list[Unjudged]]:
    """The findings of a result that are marked, and the places that are said
    under their check instead: only where the result lists the check."""
    listed = any(one.id == _GATHERED for one in said.checks)
    marked: list[tuple[str, Found]] = []
    places: list[Unjudged] = []
    # Once for a page: one may hold thousands of places.
    tables: dict[int, dict[str, int]] = {}
    several: dict[int, set[str]] = {}
    for check, found in theirs:
        if not listed or check != _GATHERED or found.kind != "could_not_be_judged":
            marked.append((check, found))
            continue
        if found.page not in tables:
            tables[found.page] = _tables_of(pages[found.page - 1])
            several[found.page] = _holding_several(pages[found.page - 1])
        places.append(
            Unjudged(
                page=found.page,
                element=found.element,
                block=found.block,
                table=tables[found.page].get(found.element or ""),
                # Core looks at the first table of an element alone.
                several=True
                if found.element in several[found.page] or found.rule == "further_table"
                else None,
                rule=found.rule,
                named=None if found.rule in _COUNTED else True,
                reason=found.reason,
            )
        )
    return marked, places


# --- The checks ---


def _said(message: str | None) -> str:
    """An error message as the end of a sentence: one line, not too long."""
    said = " ".join((message or "").split()).rstrip(".")
    if len(said) > _MAX_QUOTED:
        return f"{said[:_MAX_QUOTED]}…"
    return f"{said}." if said else "no reason was given."


def _page_not_read(element: Element) -> bool:
    """Whether the element stands for a whole page of which nothing was read:
    one that failed to be read whole, or on which no region was found."""
    return (
        element.status == "failed"
        and element.type == "other"
        and element.label is None
        and element.box == [0, 0, 1, 1]
    )


def _print_not_read(element: Element) -> str | None:
    """What is said of print that layout detection found no part for, ``None`` of
    any other element: it has no label, and its box is its own, not the page's."""
    if element.type != "other" or element.label is not None or element.whole_page:
        return None
    if element.box == [0, 0, 1, 1]:
        return None
    # Only the message tells that one box stands around several places; should
    # its words change, what is said stays true.
    several = "in several places" in (element.error or "")
    where = " in several places" if several else ""
    return f"Print{where} here was not read."


# Why a part was not read, where it can be said in words that mean something to a
# person who knows nothing of engines: by what the reason holds, and the sentence.
_PLAIN = (
    ("cut off", "The answer broke off before its end, so nothing of it was kept."),
    ("table cannot be read", "Its table came back broken, so nothing of it was kept."),
    ("did not answer", "No answer came in time, so nothing of it was read."),
    ("ended before this", "The reading ended before it was read."),
)


def _why_not_read(what: str, message: str | None) -> str:
    """Why the ``what`` was not read: in plain words, or as the reason says it."""
    said = message or ""
    for held, plain in _PLAIN:
        if held in said:
            return f"This {what} could not be read. {plain}"
    return f"This {what} could not be read: {_said(message)}"


def _not_read(page: int, element: Element) -> Found:
    what = "page" if _page_not_read(element) else "part"
    return Found(
        kind="failed",
        rule="not_read",
        reason=_print_not_read(element) or _why_not_read(what, element.error),
        page=page,
        element=element.id,
    )


def parts_not_read(subject: Subject) -> Answer:
    """A finding for each element that failed."""
    return Answer(
        [
            _not_read(page.number, element)
            for page in subject.pages
            for element in page.elements
            if element.status == "failed"
        ]
    )


def _of_shape(grid: Grid, checked: TableChecked) -> Iterator[Found]:
    """What is wrong with a table's shape: doubtful, as each may be how the
    document itself is written."""
    for one in checked.findings:
        if one.reason is TableReason.TOTAL_DOES_NOT_ADD_UP:
            continue  # Said of the total itself, by ``_of_totals``.
        yield Found(
            kind="doubtful",
            rule=one.reason.value,
            told_apart=f"{one.reason}:{one.found}:{one.expected}",
            reason=f"{one.message} The document may itself be wrong, or the table "
            "may have been misread.",
            page=grid.page,
            element=grid.element,
            block=grid.block,
            rows=one.rows,
            columns=one.columns,
        )


def _numbered(what: str, numbers: Sequence[int]) -> str:
    """``rows 2 to 4`` or ``columns 2, 5 and 7``."""
    if len(numbers) == 1:
        return f"{what} {numbers[0]}"
    first, last = numbers[0], numbers[-1]
    if len(numbers) > 2 and last - first == len(numbers) - 1:
        return f"{what}s {first} to {last}"
    others = ", ".join(str(number) for number in numbers[:-1])
    return f"{what}s {others} and {last}"


def _summed(table: Table, total: TableTotal) -> str:
    """Which figures a total is the sum of, in words: named by number unless they
    are all there is above it, or all up to it in its row."""
    added = total.added
    if total.sums is Sums.COLUMNS:
        if added == tuple(range(added[0], total.column)):
            return "the figures beside it in its row"
        return f"the figures in {_numbered('column', added)} of its row"
    if added == tuple(range(heading_rows(table) + 1, total.row)):
        return "the figures above it"
    return f"the figures in {_numbered('row', added)}"


def _wrong_total(
    grid: Grid, table: Table, total: TableTotal, *, changed: bool
) -> Found:
    cell = table.at(total.row - 1, total.column - 1)
    # A number that is read as one is short.
    read = cell.text if cell else total.stated
    stated = (
        f"With your changes, the total here is {read}"
        if changed
        else f"The total here was read as {read}"
    )
    return Found(
        kind="does_not_add_up",
        rule="total",
        told_apart=f"total:{total.sums}",
        reason=f"{stated}, but {_summed(table, total)} add up to {total.sum}. The "
        "document may itself be wrong, or a figure may have been misread.",
        page=grid.page,
        element=grid.element,
        block=grid.block,
        rows=(total.row,),
        columns=(total.column,),
        found=read,
        expected=total.sum,
    )


def _not_judged(grid: Grid, totals: Sequence[TableTotal]) -> Found:
    """One finding for stated totals that were not judged for the same reason:
    a single cell, the cells of a total column, or the whole table's."""
    first = totals[0]
    of_table = len(totals) > 1 and first.why in _OF_THE_TABLE
    if len(totals) == 1:
        said = "This total could not be judged"
    elif of_table:
        said = f"{len(totals)} totals of this table could not be judged"
    else:
        said = "The totals in this column could not be judged"
    return Found(
        kind="could_not_be_judged",
        rule="not_judged",
        told_apart=f"not_judged:{first.sums}:{first.why}",
        reason=f"{said}: {first.why_not}.",
        page=grid.page,
        element=grid.element,
        block=grid.block,
        rows=() if of_table else tuple(total.row for total in totals),
        columns=() if of_table else (first.column,),
    )


def _of_totals(
    grid: Grid, table: Table, checked: TableChecked, *, changed: bool = False
) -> Iterator[Found]:
    """What a table's stated totals come to. One that holds is no finding."""
    together: dict[tuple[object, ...], list[TableTotal]] = {}
    for total in checked.totals:
        if total.answer is TotalAnswer.DOES_NOT_HOLD:
            yield _wrong_total(grid, table, total, changed=changed)
        elif total.answer is TotalAnswer.NOT_JUDGED:
            if total.why in _OF_THE_TABLE:
                key = (total.why,)
            elif total.sums is Sums.COLUMNS:
                key = (total.why, total.column)
            else:
                key = (total.why, total.row, total.column)
            together.setdefault(key, []).append(total)
    for totals in together.values():
        yield _not_judged(grid, totals)


def _pages_that(subject: Subject, are: Callable[[Element], object]) -> list[str]:
    """The numbers of the pages that have an element of which ``are`` holds."""
    numbers = subject.may_be_whole
    if numbers is None:
        numbers = range(1, len(subject.pages) + 1)
    return [
        str(number)
        for number in numbers
        if any(are(one) for one in subject.pages[number - 1].elements)
    ]


def _pages_were(subject: Subject, numbers: Sequence[str]) -> str:
    """``The page was``, ``Page 2 was`` or ``Pages 2 and 3 were``."""
    if len(subject.pages) == 1:
        return "The page was"
    if len(numbers) == 1:
        return f"Page {numbers[0]} was"
    return f"Pages {', '.join(numbers[:-1])} and {numbers[-1]} were"


def _pages_not_looked_at(subject: Subject) -> Iterator[str]:
    """Which pages no table check looks at, and why, in words."""
    if whole := _pages_that(subject, lambda one: one.whole_page):
        which = _pages_were(subject, whole)
        yield f"{which} read whole, and this check does not look into such text."
    # A page of which nothing was read: whatever tables it has are not here.
    if unread := _pages_that(subject, _page_not_read):
        which = _pages_were(subject, unread)
        them = "it" if len(unread) == 1 else "them"
        yield f"{which} not read, so no table on {them} was checked."


_NOT_CHECKED: Mapping[Unchecked, tuple[str, str]] = {
    "unreadable": (
        "table_not_read",
        "This table was not checked: it could not be read as rows and columns.",
    ),
    "rows": (
        "table_rows",
        "Lines here look like rows of a table but stand outside the tables that "
        "were read, so they were not checked.",
    ),
}


def _not_checked(grid: Grid, why: Unchecked) -> Found:
    """That something a table element shows was not looked at, at its place."""
    rule, reason = _NOT_CHECKED[why]
    return Found(
        kind="could_not_be_judged",
        rule=rule,
        reason=reason,
        page=grid.page,
        element=grid.element,
        block=grid.block,
    )


def _tables_not_looked_at(unread: int, rows: int, checked: int) -> Iterator[str]:
    """How many tables were not looked at, and why, in words."""
    if unread:
        those = "1 table" if unread == 1 else f"{unread} tables"
        was = "it was" if unread == 1 else "they were"
        yield f"{those} could not be read, so {was} not checked."
    if rows:
        parts = "1 part has" if rows == 1 else f"{rows} parts have"
        yield (
            f"{parts} lines like a table's rows outside its tables, and they were "
            "not checked."
        )
    if (unread or rows) and checked:
        yield "The other tables were checked."


def of_table(
    grid: Grid,
    table: Table,
    *,
    changed: bool = True,
    checked: TableChecked | None = None,
) -> list[Found]:
    """What the check of tables finds in ``table`` at its place, worded for one
    with a person's changes in it unless ``changed`` is false. ``checked`` is
    what the check gave of it, where the caller has it."""
    checked = checked or check_table(table)
    return [
        *_of_shape(grid, checked),
        *_of_totals(grid, table, checked, changed=changed),
    ]


def table_shapes_and_totals(subject: Subject) -> Answer:
    """The pipeline's checks of tables (``docs/table-check.md``), their answers as
    findings. A table that was not looked at is never passed over: it is named at
    its place where it has one, and the check counts as not run."""
    found: list[Found] = []
    unread = read = 0
    totals: Counter[TotalAnswer] = Counter()
    figured = unsummed = 0
    with_rows: set[tuple[int, str]] = set()
    for grid in subject.tables:
        checked = None
        if grid.table is not None:
            try:
                checked = check_table(grid.table)
            except Exception as error:
                # The type alone: a message could quote the document.
                _log.warning("a table could not be checked: %s", type(error).__name__)
        if checked is None or grid.table is None:
            why = grid.why or "unreadable"
            if why == "rows":
                with_rows.add((grid.page, grid.element))
            else:
                unread += 1
            if why != "failed":  # A failed one is already a finding.
                found.append(_not_checked(grid, why))
            continue
        read += 1
        totals.update(total.answer for total in checked.totals)
        figured += _holds_figures(grid.table)
        # Beside tables that are summed, only one with amounts under one another
        # is said to have been left: numbers, dates and codes are not to be added,
        # and a single amount has no sum.
        unsummed += not checked.totals and _holds_amounts(grid.table)
        found += _of_shape(grid, checked)
        found += _of_totals(grid, grid.table, checked)

    not_looked_at = [
        *_pages_not_looked_at(subject),
        *_tables_not_looked_at(unread, len(with_rows), read),
    ]
    stated = (
        totals[TotalAnswer.HOLDS],
        totals[TotalAnswer.DOES_NOT_HOLD],
        totals[TotalAnswer.NOT_JUDGED],
        figured,
        unsummed,
    )
    why = " ".join(not_looked_at) or None
    return Answer(found, why, partly=read > 0, stated=stated)


def _cells_past_the_first(table: Table) -> Iterator[tuple[int, str]]:
    """The text of each cell below the headings, past the first column, with its
    column: a cell that spans several places once."""
    for row in range(table.header_rows, table.row_count):
        for column in range(1, table.column_count):
            cell = table.at(row, column)
            if cell is not None and (cell.row, cell.column) == (row, column):
                yield column, cell.text


def _holds_figures(table: Table) -> bool:
    """Whether such a cell is a figure, in the digits of any script: of a table of
    them, that no total was recognised is to be said."""
    return any(
        sum(one.isdecimal() for one in text) > sum(one.isalpha() for one in text)
        for _, text in _cells_past_the_first(table)
    )


def _holds_amounts(table: Table) -> bool:
    """Whether a column has two amounts or more. A column of numbers of something,
    as of plots or accounts, has none. Four figures with two more after a dot are
    a code of goods, and no amount, only in a column of codes."""
    cells = list(_cells_past_the_first(table))
    headings = {column: _heading(table, column) for column, _ in cells}
    numbers = {column for column, heading in headings.items() if _says_numbers(heading)}
    cells = [(column, text) for column, text in cells if column not in numbers]
    # The columns with an amount that can be nothing else.
    certain = {column for column, text in cells if _is_amount(text, certainly=True)}
    found: Counter[int] = Counter()
    for column, text in cells:
        if _CODE.fullmatch(text.strip()):
            # By what heads it; with no heading, by the amounts beside it.
            heading = headings[column]
            if _says_codes(heading) if heading else certain - {column}:
                continue
        found[column] += _is_amount(text)
    return any(count > 1 for count in found.values())


def _heading(table: Table, column: int) -> str:
    """What stands over ``column``, in all the rows of headings, but for a title
    that stands across the whole table."""
    over = (table.at(row, column) for row in range(table.header_rows))
    return " ".join(
        cell.text
        for cell in over
        if cell is not None and cell.column_span < table.column_count
    ).strip()


# Four figures, a dot and two more, as a code of goods is written (8471.30), and as
# an amount with no comma is.
_CODE = re.compile(r"\d{4}\.\d\d")
# Words are what is between signs and spaces; the vowel signs of Hindi and Bengali
# are part of theirs. "HSNCode" is two.
_BETWEEN_WORDS = re.compile(r"(?:[^\w\u0900-\u0963\u0966-\u09ff]|_)+")
_JOINED_WORDS = re.compile(r"(?<=[a-z])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])")


def _words(heading: str) -> set[str]:
    plain = unicodedata.normalize("NFC", heading).replace(".", "")
    plain = _JOINED_WORDS.sub(" ", plain).casefold().replace("a/c", "ac")
    return set(_BETWEEN_WORDS.split(plain)) - {""}


# The words that head a column of codes of goods or services, and those that may
# stand beside them.
_CODE_WORDS = frozenset(
    (
        *("hs", "hsn", "sac", "code", "codes", "tariff"),
        *("कोड", "एचएसएन", "एसएसी", "কোড", "এইচএসএন", "এসএসি"),
    )
)
_BESIDE_CODES = frozenset(
    (
        *("item", "no", "number", "goods", "services", "of", "head", "heading"),
        *("gst", "customs", "नं", "संख्या", "নং", "নম্বর"),
    )
)


def _says_codes(heading: str) -> bool:
    """Whether a heading names codes and nothing else: "HSN/SAC", "Item No.", and
    not "HSN / Amount"."""
    words = _words(heading)
    named = bool(words & _CODE_WORDS) or {"item", "no"} <= words
    return named and words <= _CODE_WORDS | _BESIDE_CODES


# The words that head a column of numbers of something, which are not to be added.
_NUMBER_WORDS = frozenset(
    (
        *("no", "nos", "number", "numbers", "khasra", "khata", "khatian", "plot"),
        *("roll", "token", "account", "ac", "invoice", "serial", "sl", "folio"),
        *("नं", "नंबर", "संख्या", "क्रमांक", "खसरा", "खाता", "रोल", "टोकन"),
        *("নং", "নম্বর", "নাম্বার", "ক্রমিক", "দাগ", "খতিয়ান", "রোল", "টোকেন"),
    )
)
# And those that name an amount, beside which a number's word says nothing.
_AMOUNT_WORDS = frozenset(
    (
        *("amount", "amounts", "amt", "value", "total", "rate", "price", "mrp"),
        *("balance", "deposit", "deposits", "withdrawal", "withdrawals", "debit"),
        *("credit", "charge", "charges", "fee", "fees", "cost", "tax", "salary"),
        *("wage", "wages", "pay", "paid", "due", "rs", "inr", "tk", "taka"),
        *("राशि", "रकम", "मूल्य", "कीमत", "दर", "कुल", "शुल्क", "रु", "रुपये"),
        *("টাকা", "মূল্য", "দর", "মোট", "পরিমাণ", "ফি"),
    )
)


def _says_numbers(heading: str) -> bool:
    """Whether a heading names numbers of something, and no amount: "Khasra No.",
    and not "No. / Amount"."""
    words = _words(heading)
    money = any(unicodedata.category(one) == "Sc" for one in heading)
    return bool(words & _NUMBER_WORDS) and not money and not words & _AMOUNT_WORDS


# What is written beside an amount that says it is money, but for a currency sign,
# and what says to which side of an account it goes.
_CURRENCY_WORDS = r"(?:rs\.?|inr|tk\.?|usd|eur|gbp|रुपये|रु\.?|টাকা)"
_CURRENCY = re.compile(
    rf"^{_CURRENCY_WORDS} *|(?: *{_CURRENCY_WORDS}|/[-=](?: only)?)$", re.IGNORECASE
)
_SIDE = re.compile(r" *(?:cr|dr)\.?$", re.IGNORECASE)
_NUMBER = re.compile(r"\d(?:[\d.,' \u00a0]*\d)?")
_DECIMALS = re.compile(r"([.,])\d{1,2}$")
# Thousands set apart by commas, as in 1,234,567 or, the Indian way, 12,34,567.
_GROUPED = re.compile(
    r"(?:\d{1,3}(?:, ?\d{3})+|\d{1,2}(?:, ?\d\d)+, ?\d{3})(?:\.\d{1,2})?"
)


def _is_amount(text: str, *, certainly: bool = False) -> bool:
    """A figure with decimals, one with thousands set apart, or one with a currency
    sign. Not a percentage, a date or a code. ``certainly`` leaves out the one that
    only its decimals show to be an amount."""
    rest, named = _CURRENCY.subn("", _SIDE.sub("", text.strip()))
    signs = {one for one in rest if unicodedata.category(one) == "Sc"}
    rest = "".join(one for one in rest if one not in signs).strip(" ()+-\u2212")
    if not _NUMBER.fullmatch(rest):
        return False
    if named or signs or _GROUPED.fullmatch(rest):
        return True
    # Decimals, and not one of several parts, as the year of a date is.
    decimals = _DECIMALS.search(rest)
    if certainly or decimals is None:
        return False
    return decimals[1] not in rest[: decimals.start()]


# What is said where no sums could be checked for want of a recognised total.
_NO_TOTAL = "No stated total was recognised in its tables, so no sums were checked."


def _unsummed(tables: int) -> str:
    """The same where totals were recognised in other tables."""
    theirs = "its" if tables == 1 else "their"
    return (
        f"In {tables:,} of its tables with figures no stated total was recognised, "
        f"so {theirs} sums were not checked."
    )


# How the name of the check of tables begins where it found stated totals.
COUNTED = "Shape of tables and their stated totals ("


def name_by_totals(stated: tuple[int, int, int, int, int]) -> str:
    """The name of the check of tables, by what it did with stated totals."""
    holds, marked, unjudged, _, _ = stated
    came_to = [
        f"{count:,} {one if count == 1 else many}"
        for count, one, many in (
            (holds, "adds up", "add up"),
            (marked, "is marked", "are marked"),
            (unjudged, "could not be judged", "could not be judged"),
        )
        if count
    ]
    if not came_to:
        return "Shape of tables"
    said = " and ".join(filter(None, [", ".join(came_to[:-1]), came_to[-1]]))
    return f"{COUNTED}{said})"


def checks() -> Checks:
    """The app's own checks."""
    made = Checks()
    made.register(
        parts_not_read,
        identifier="reading",
        name="Every part found was read",
        here=True,
    )
    made.register(
        table_shapes_and_totals,
        identifier="tables",
        name="Shape and stated totals of tables",
    )
    return made


# --- Running them ---


def _identity(check: str, found: Found) -> str:
    """The finding's ID: the same for as long as the check finds the same thing
    at the same place."""
    same = [
        check,
        found.kind,
        found.told_apart or found.rule,
        found.page,
        found.element,
        found.block,
        found.rows,
        found.columns,
        found.rows_added,
        found.found,
        found.expected,
    ]
    # Only where there is one, so that the other findings keep their IDs.
    if found.missing_after is not None:
        same.append(found.missing_after)
    if found.whole_document:
        same.append("document")
    digest = hashlib.sha256(json.dumps(same).encode()).hexdigest()
    return f"{check}-{digest[:16]}"


def _finding(identifier: str, check: str, found: Found) -> Finding:
    return Finding(
        id=identifier,
        check=check,
        kind=found.kind,
        page=found.page,
        element=found.element,
        whole_document=True if found.whole_document else None,
        much=True if check == UNSURE_CHECK and found.rule == _MUCH else None,
        block=found.block,
        rows=list(found.rows) or None,
        columns=list(found.columns) or None,
        rows_added=list(found.rows_added) or None,
        reason=found.reason,
        found=found.found,
        expected=found.expected,
        missing_above=True if found.missing_above and found.rows else None,
        missing_after=found.missing_after,
    )


def identified(made: Sequence[tuple[str, Found]]) -> list[Finding]:
    """Each as the app keeps a finding, with its ID, of a check by its ID."""
    findings: list[Finding] = []
    seen: dict[str, int] = {}
    for check, found in made:
        identifier = _identity(check, found)
        seen[identifier] = seen.get(identifier, 0) + 1
        if seen[identifier] > 1:  # The same thing found twice over.
            identifier = f"{identifier}-{seen[identifier]}"
        findings.append(_finding(identifier, check, found))
    return findings


def _placed(
    found: Found, pages: int, elements: Mapping[tuple[int, str], Element]
) -> Found | None:
    """``found`` at a place that is shown: a row or column, a block or an element
    that is not is left out of it, so that what remains is true. ``None`` for a
    page the document does not have."""
    if not 1 <= found.page <= pages:
        return None
    element = elements.get((found.page, found.element or ""))
    nowhere: dict[str, Any] = {
        "rows": (),
        "columns": (),
        "rows_added": (),
        "missing_above": False,
        "missing_after": None,
    }
    if element is None:
        return replace(found, element=None, block=None, **nowhere)
    block = found.block
    if block is None or not 1 <= block <= len(element.blocks):
        return replace(found, block=None, **nowhere)
    shown = element.blocks[block - 1]
    # A table that is shown as it was read has no cells to point at.
    if (
        not isinstance(shown, TableBlock)
        or any(not 1 <= row <= shown.table.rows for row in found.rows)
        or any(not 1 <= column <= shown.table.columns for column in found.columns)
    ):
        return replace(found, **nowhere)
    if found.missing_after is not None and found.missing_after > shown.table.columns:
        return replace(found, rows_added=(), missing_after=None)
    return replace(found, rows_added=())


def _answered_uncollected(check: Check, subject: Subject) -> Answer:
    """``_answered``, without the collector of reference cycles, which over a
    hundred thousand elements takes most of the time."""
    with uncollected():
        return _answered(check, subject)


def _answered(check: Check, subject: Subject) -> Answer:
    """What ``check`` says of ``subject``, each finding held to a place and to the
    shape the browser takes; whatever it raises."""
    answer = check.run(subject)
    listed = len(answer.findings) if check.here else MAX_FINDINGS
    count = len(subject.pages)
    named = {one.page for one in answer.findings[:listed] if 1 <= one.page <= count}
    elements = {
        (number, element.id): element
        for number in named
        for element in subject.pages[number - 1].elements
    }
    findings: list[Found] = []
    elsewhere = False
    for one in answer.findings[:listed]:
        placed = _placed(one, count, elements)
        if placed is None:
            elsewhere = True
            continue
        _finding("", check.id, placed)  # Raises for what is no finding.
        findings.append(placed)
    why = [answer.could_not_run]
    if elsewhere:
        why.append("It named a page that the document does not have.")
    if len(answer.findings) > listed:
        why.append(
            f"It gave more than {MAX_FINDINGS:,} findings, and only the first "
            f"{MAX_FINDINGS:,} are listed."
        )
    # Findings that are not listed leave a check that ran in part, as one that
    # says so itself.
    partly = answer.partly or answer.could_not_run is None
    said = " ".join(one for one in why if one) or None
    return Answer(findings, said, partly=partly, stated=answer.stated)


def _reference(check: Check) -> dict[str, object]:
    """Where the process that runs ``check`` imports it from: the app's own
    modules are there, and another's folder is named."""
    module = check.run.__module__
    paths: list[str] = []
    file = sys.modules[module].__file__
    if module.partition(".")[0] != "avikala_app" and file is not None:
        depth = module.count(".") + (Path(file).name == "__init__.py")
        paths = [str(Path(file).resolve().parents[depth])]
    return {"check": f"{module}:{check.run.__qualname__}", "paths": paths}


class Checker:
    """Runs the checks over a result (see the module's docstring). One for the
    app; ``close`` it."""

    def __init__(
        self,
        checks: Checks,
        *,
        time_limit: float = TIME_LIMIT,
        say: Callable[[str], None] = lambda line: None,
    ) -> None:
        self._checks = checks
        self._time_limit = time_limit
        self._say = say
        self._process = DocumentProcess(COMMAND, time_limit=time_limit)
        self._one_at_a_time = asyncio.Lock()

    async def close(self) -> None:
        await self._process.close()

    async def run(
        self,
        result: Path,
        sha256: str,
        size: int,
        pages: Awaitable[Sequence[Page]],
    ) -> Marked:
        """What the checks say of the result in the file ``result``, whose
        content has ``size`` bytes and the hash ``sha256``, and whose pages the
        app shows as ``pages``. They are awaited while the checks that run apart
        are at work, so that a large result is not gone through twice over, one
        after the other."""
        shown = asyncio.ensure_future(pages)
        said = await asyncio.to_thread(_reported_in, result, sha256, size)
        asked = {"result": str(result), "sha256": sha256, "size": size}
        apart = {
            check.id: await self._apart(check, asked)
            for check in self._checks
            if not check.here
        }
        here = Subject(await shown)
        lists = said or _Lists()
        theirs, unjudged = _gathered(_of_result(lists, here.pages), lists, here.pages)
        given = {_at_the_same(check, found) for check, found in theirs}
        all_found: list[tuple[int, str, Found]] = []
        states: dict[str, CheckShape] = {}
        for at, check in enumerate(self._checks):
            answer = await self._here(check, here) if check.here else apart[check.id]
            all_found += (
                (at, check.id, found)
                for found in answer.findings
                if _at_the_same(check.id, found) not in given
            )
            short: CheckState = "incomplete" if answer.partly else "could_not_run"
            states[check.id] = CheckShape(
                id=check.id,
                name=check.name,
                state=short if answer.could_not_run else "done",
                why=answer.could_not_run,
            )
            stated = answer.stated
            if stated is None or states[check.id].state == "could_not_run":
                continue
            name = name_by_totals(stated)
            states[check.id] = states[check.id].model_copy(update={"name": name})
            figured, unsummed = stated[3:]
            none = not any(stated[:3])
            if figured if none else unsummed:
                states["totals"] = CheckShape(
                    id="totals",
                    name="Sums of stated totals",
                    state="could_not_run" if none else "incomplete",
                    why=_NO_TOTAL if none else _unsummed(unsummed),
                )
        at_of = {identifier: at for at, identifier in enumerate(states)}
        all_found += (
            (at_of.get(check, len(at_of)), check, found) for check, found in theirs
        )
        order: dict[int, dict[str, int]] = {}
        made: list[tuple[tuple[int, ...], str, Found]] = []
        for at, check_id, found in all_found:
            if found.page not in order:
                order[found.page] = {
                    element.id: position
                    for position, element in enumerate(
                        here.pages[found.page - 1].elements
                    )
                }
            place = (
                found.page,
                # The whole document's stands ahead of all that is on its page.
                -2
                if found.whole_document
                else order[found.page].get(found.element or "", -1),
                found.block or 0,
                min(found.rows, default=0),
                min(found.columns, default=0),
                at,
            )
            made.append((place, check_id, found))
        findings: list[Finding] = []
        seen: dict[str, int] = {}
        for _, check_id, found in sorted(made, key=lambda one: one[0]):
            identifier = _identity(check_id, found)
            seen[identifier] = seen.get(identifier, 0) + 1
            if seen[identifier] > 1:  # The same thing found twice over.
                identifier = f"{identifier}-{seen[identifier]}"
            findings.append(_finding(identifier, check_id, found))
        checked = _with_result(states, said)
        if unjudged:
            checked = [
                one.model_copy(update={"unjudged": unjudged})
                if one.id == _GATHERED
                else one
                for one in checked
            ]
        return Marked(findings, checked)

    async def _here(self, check: Check, subject: Subject) -> Answer:
        try:
            return await asyncio.to_thread(_answered_uncollected, check, subject)
        except Exception as error:
            return self._not_run(check, type(error).__name__, _NOT_RUN["failed"])

    async def _apart(self, check: Check, result: Mapping[str, object]) -> Answer:
        try:
            async with self._one_at_a_time:
                try:
                    said = await self._process.ask(
                        {**_reference(check), **result},
                        document=str(result["result"]),
                    )
                finally:
                    # A process for each check, and none that keeps a result.
                    await self._process.close()
        except DocumentProcessError as error:
            why = _NOT_RUN[error.reason].format(limit=self._time_limit)
            return self._not_run(check, str(error), why)
        if said.data.get("changed"):
            return self._not_run(check, "the result changed", _CHANGED)
        return Answer(
            [_FOUND.validate_python(one) for one in said.data["findings"]],
            said.data["could_not_run"],
            partly=said.data["partly"],
            stated=None if (of := said.data.get("stated")) is None else tuple(of),
        )

    def _not_run(self, check: Check, happened: str, why: str) -> Answer:
        # ``happened`` holds nothing of the document.
        self._say(f"avikala app: the check {check.id} did not run: {happened}")
        return Answer(could_not_run=why)


# A finding as the process that found it sends it.
_FOUND = TypeAdapter(Found)


# --- The process's end ---


def _subject_of(request: dict[str, Any]) -> Subject | None:
    """What the checks look at in the request's result; ``None`` if the file is
    another now."""
    sha256, size = request["sha256"], request["size"]
    try:
        with Path(request["result"]).open("rb") as file:
            data = file.read(size + 1)
    except OSError:
        return None
    if hashlib.sha256(data).hexdigest() != sha256:
        return None
    return subject(Result.model_validate_json(data))


def handle(request: dict[str, Any]) -> tuple[dict[str, Any], bytes]:
    """One request of the server's: one check over one result."""
    with uncollected():
        return _handle(request)


def _handle(request: dict[str, Any]) -> tuple[dict[str, Any], bytes]:
    looked_at = _subject_of(request)
    if looked_at is None:
        return {"changed": True}, b""
    sys.path += [path for path in request["paths"] if path not in sys.path]
    module, _, name = request["check"].partition(":")
    run = getattr(importlib.import_module(module), name)
    answer = _answered(Check(name, name, run), looked_at)
    return {
        "findings": [asdict(found) for found in answer.findings],
        "could_not_run": answer.could_not_run,
        "partly": answer.partly,
        "stated": answer.stated,
    }, b""


def main() -> None:
    serve(handle)


if __name__ == "__main__":
    # As the module it is imported as, so that a check's subject is of its types.
    importlib.import_module("avikala_app.findings").main()
