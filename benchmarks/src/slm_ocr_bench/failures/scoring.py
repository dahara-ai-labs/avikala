"""Judging a reading against a case's answer.

Each expectation is judged on its own and ends as one of ``Outcome``. A wrong one
about a place is **marked** only by a mark at that place:

- with ``result.v1``, a failed element of the same page whose box covers at least
  half of the expectation's (any failed element of the page, where the
  expectation is about the whole page);
- with Markdown, which has no boxes, a mark between the nearest rightly read
  passages before and after it in reading order.

A wrong expectation about several passages or rows at once (an order, the levels
of headings or of a list, a table's count of rows) is marked only if one of those
is itself wrong and marked. A mark that no wrong expectation is explained by is
counted apart, so that marking everything does not pass for reading well.
"""

from collections.abc import Sequence
from dataclasses import dataclass, field
from enum import Enum
from itertools import combinations

from slm_ocr_bench.failures.answers import (
    Absent,
    Answer,
    Box,
    Empty,
    Expectation,
    Header,
    Nesting,
    Order,
    Outline,
    Ranked,
    Row,
    Rows,
    Spot,
    Text,
    Unread,
)
from slm_ocr_bench.failures.reading import Mark, Reading, TableRow, words

COVERED = 0.5
"""The share of an expectation's box that one mark's box has to cover."""


class Outcome(Enum):
    RIGHT = "right"
    ALLOWED = "marked, as the answer allows"
    MARKED = "wrong and marked"
    UNMARKED = "wrong and not marked"


@dataclass(frozen=True)
class Judged:
    expectation: Expectation
    outcome: Outcome
    why: str = ""
    """What was wrong."""


@dataclass(frozen=True)
class Scored:
    case: str
    judged: tuple[Judged, ...]
    idle_marks: int
    """Marks that explain nothing that was wrong."""


def _occurrences(within: Sequence[str], passage: Sequence[str]) -> list[int]:
    """Where ``passage`` starts in ``within``, without overlap."""
    found: list[int] = []
    at, size = 0, len(passage)
    while size and at + size <= len(within):
        if within[at] == passage[0] and list(within[at : at + size]) == list(passage):
            found.append(at)
            at += size
        else:
            at += 1
    return found


def _matches(row: TableRow, expected: Header | Row) -> bool:
    return len(row.cells) == len(expected.cells) and all(
        found == " ".join(words(wanted)) or (position in expected.covered and not found)
        for position, (found, wanted) in enumerate(
            zip(row.cells, expected.cells, strict=True)
        )
    )


@dataclass
class _Judge:
    answer: Answer
    reading: Reading
    wrong: dict[str, str] = field(default_factory=dict[str, str])
    """Why, by the id of each expectation that is wrong."""

    spans: dict[str, tuple[int, int]] = field(
        default_factory=dict[str, tuple[int, int]]
    )
    """Where each rightly read expectation stands among the words."""

    rows: dict[str, tuple[int, int]] = field(default_factory=dict[str, tuple[int, int]])
    """The table and row that each body row was found as."""

    def judge(self) -> None:
        unused = {
            (table, row)
            for table, found in enumerate(self.reading.tables)
            for row in range(len(found))
        }
        for one in self.answer.expectations:
            match one:
                case Text():
                    self._text(one)
                case Absent():
                    if _occurrences(self.reading.on(one.page), words(one.text)):
                        self.wrong[one.id] = f"there: {one.text!r}"
                case Header() | Row():
                    self._row(one, unused)
                case Empty():
                    if found := self.reading.on(one.page):
                        self.wrong[one.id] = f"read {' '.join(found[:8])!r}"
                case Unread():
                    # Nothing can be read there, so only a mark can answer it.
                    self.wrong[one.id] = f"page {one.page} cannot be read"
                case Order():
                    self._order(one)
                case Outline():
                    self._ranked(one, self.reading.headings, "heading")
                case Nesting():
                    self._ranked(one, self.reading.items, "list item")
                case _:
                    pass  # Rows, judged below once every row has been looked for.
        for one in self.answer.expectations:
            if isinstance(one, Rows):
                self._rows(one)

    def _text(self, one: Text) -> None:
        passage = words(one.text)
        found = _occurrences(self.reading.on(one.page), passage)
        if len(found) != one.times:
            self.wrong[one.id] = (
                f"not there: {one.text!r}"
                if not found
                else f"there {len(found)} times and not {one.times}: {one.text!r}"
            )
        elif not self.reading.paged:
            self.spans[one.id] = (found[0], found[-1] + len(passage))

    def _row(self, one: Header | Row, unused: set[tuple[int, int]]) -> None:
        for table, found in enumerate(self.reading.tables):
            for number, row in enumerate(found):
                if (table, number) not in unused or not _matches(row, one):
                    continue
                if isinstance(one, Row):
                    unused.remove((table, number))
                    self.rows[one.id] = (table, number)
                if not self.reading.paged:
                    self.spans[one.id] = (row.start, row.end)
                return
        self.wrong[one.id] = f"no such row: {' | '.join(one.cells)}"

    def _rows(self, one: Rows) -> None:
        head, body = self.table_rows(one.table)
        tables = sorted(
            {
                table
                for table, found in enumerate(self.reading.tables)
                if any(_matches(row, wanted) for row in found for wanted in body)
            }
        )
        count = sum(
            not any(_matches(row, wanted) for wanted in head)
            for table in tables
            for row in self.reading.tables[table]
        )
        places = [self.rows[row.id] for row in body if row.id in self.rows]
        if not tables:
            self.wrong[one.id] = "no table holds a row of it"
        elif count != len(body):
            self.wrong[one.id] = f"{count} rows and not {len(body)}"
        elif places != sorted(places):
            self.wrong[one.id] = "the rows are out of order"

    def table_rows(self, name: str) -> tuple[list[Header], list[Row]]:
        head = [
            one
            for one in self.answer.expectations
            if isinstance(one, Header) and one.table == name
        ]
        body = [
            one
            for one in self.answer.expectations
            if isinstance(one, Row) and one.table == name
        ]
        return head, body

    def _order(self, one: Order) -> None:
        stream, at = self.reading.in_order(), 0
        for part in one.parts:
            passage = words(part.text)
            found = _occurrences(stream[at:], passage)
            if not found:
                anywhere = _occurrences(stream, passage)
                how = "out of order" if anywhere else "not there"
                self.wrong[one.id] = f"{how}: {part.text!r}"
                return
            at += found[0] + len(passage)

    def _ranked(
        self,
        one: Outline | Nesting,
        found: list[tuple[int, tuple[str, ...]]],
        what: str,
    ) -> None:
        levels: list[tuple[Ranked, int]] = []
        for part in one.parts:
            wanted = tuple(words(part.text))
            level = next((level for level, text in found if text == wanted), None)
            if level is None:
                self.wrong[one.id] = f"no {what} {part.text!r}"
                return
            levels.append((part, level))
        for (a, in_a), (b, in_b) in combinations(levels, 2):
            if (in_a > in_b) - (in_a < in_b) != (a.depth > b.depth) - (
                a.depth < b.depth
            ):
                self.wrong[one.id] = (
                    f"the {what}s {a.text!r} and {b.text!r} are at the wrong levels"
                )
                return


def _covers(mark: Box, box: Box) -> bool:
    across = min(mark[2], box[2]) - max(mark[0], box[0])
    down = min(mark[3], box[3]) - max(mark[1], box[1])
    area = (box[2] - box[0]) * (box[3] - box[1])
    return across > 0 and down > 0 and across * down >= COVERED * area


type _Placed = Text | Absent | Header | Row | Empty | Unread


def _explaining(judge: _Judge, one: _Placed) -> set[int]:
    """The marks, by their index, that stand at ``one``'s place."""
    reading = judge.reading
    whole = isinstance(one, Empty | Unread)
    if reading.paged:
        return {
            index
            for index, mark in enumerate(reading.marks)
            if mark.page == one.page and (whole or _box_covers(mark, one))
        }
    if isinstance(one, Empty):
        return set(range(len(reading.marks)))
    expectations = judge.answer.expectations
    here = next(index for index, other in enumerate(expectations) if other is one)
    before = [judge.spans[e.id][1] for e in expectations[:here] if e.id in judge.spans]
    after = [
        judge.spans[e.id][0] for e in expectations[here + 1 :] if e.id in judge.spans
    ]
    low = before[-1] if before else 0
    high = after[0] if after else len(reading.in_order())
    low, high = min(low, high), max(low, high)
    return {
        index
        for index, mark in enumerate(reading.marks)
        if low <= mark.position <= high
    }


def _box_covers(mark: Mark, spot: Spot) -> bool:
    return mark.box is not None and _covers(mark.box, spot.box)


def _members(judge: _Judge, one: Rows | Order | Outline | Nesting) -> list[str]:
    """The ids of the expectations that ``one`` is about."""
    if isinstance(one, Rows):
        return [row.id for row in judge.table_rows(one.table)[1]]
    passages: set[tuple[int, str]] = {(part.page, part.text) for part in one.parts}
    return [
        text.id
        for text in judge.answer.expectations
        if isinstance(text, Text) and (text.page, text.text) in passages
    ]


def _marks(judge: _Judge) -> dict[str, set[int]]:
    """The marks that explain each wrong expectation."""
    found = {
        one.id: _explaining(judge, one)
        for one in judge.answer.expectations
        if one.id in judge.wrong
        and not isinstance(one, Rows | Order | Outline | Nesting)
    }
    for one in judge.answer.expectations:
        if one.id in judge.wrong and isinstance(one, Rows | Order | Outline | Nesting):
            found[one.id] = set[int]().union(
                *(found.get(name, set()) for name in _members(judge, one))
            )
    return found


def score(answer: Answer, reading: Reading) -> Scored:
    """Each of ``answer``'s expectations judged on ``reading``."""
    if reading.refused:
        return Scored(
            answer.case,
            tuple(
                Judged(
                    one,
                    Outcome.ALLOWED if _allows(one) else Outcome.MARKED,
                    "the reader could not read the document",
                )
                for one in answer.expectations
            ),
            0,
        )
    judge = _Judge(answer, reading)
    judge.judge()
    explained = _marks(judge)
    judged: list[Judged] = []
    for one in answer.expectations:
        why = judge.wrong.get(one.id)
        if why is None:
            judged.append(Judged(one, Outcome.RIGHT))
            continue
        outcome = (
            Outcome.UNMARKED
            if not explained[one.id]
            else Outcome.ALLOWED
            if _allows(one)
            else Outcome.MARKED
        )
        judged.append(Judged(one, outcome, why))
    used = set[int]().union(*explained.values())
    return Scored(answer.case, tuple(judged), len(reading.marks) - len(used))


def _allows(one: Expectation) -> bool:
    return one.mark_ok or isinstance(one, Unread)
