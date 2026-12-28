"""Judging a reading against a case's answer.

Each expectation is judged on its own and ends as one of ``Outcome``.

**Not read** comes first. A document that was refused, or of which not a word was
read, passes nothing: its expectations are not read if the reader said so, and
wrong and not marked if it did not. So is a page of ``result.v1`` with no word
read and a mark over the whole of it.

Otherwise a mark excuses only what it stands in place of, so that a reader does
not do well by marking. Only what is **lost**, not there at all, can be excused:
a value read wrong was not left out.

- With ``result.v1``, by a failed element of the same page whose box covers at
  least half of the expectation's, covers nothing that was rightly read and is
  not the size of the page. An expectation about a whole page has no smaller
  place, so any failed element of the page serves.
- With Markdown, which has no boxes, by a mark between the rightly read passages
  before and after it, with no other words there. One mark excuses one passage
  or one table.

A wrong expectation about several passages or rows at once (an order, the levels
of headings or of a list, the pairs of a chart, a table's count of rows) is
marked only if one of those is excused.
"""

from collections.abc import Sequence
from dataclasses import dataclass, field
from enum import Enum
from itertools import combinations

from avikala_bench.failures.answers import (
    Absent,
    Answer,
    Box,
    Empty,
    Expectation,
    Header,
    Nesting,
    Order,
    Outline,
    Pairs,
    Ranked,
    Row,
    Rows,
    Text,
    Unread,
)
from avikala_bench.failures.reading import Mark, Reading, TableRow, words

COVERED = 0.5
"""The share of an expectation's box that a mark's box has to cover."""

PAGE_SIZED = 0.9
"""The share of the page from which a mark's box is the whole page."""

# What may stand around a label or a value.
_AROUND = ":,;()=|-"


class Outcome(Enum):
    RIGHT = "right"
    ALLOWED = "marked, as the answer allows"
    MARKED = "wrong and marked"
    NOT_READ = "not read, and the reader said so"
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
    marks: int
    idle_marks: int
    """Marks that excuse nothing."""

    not_read: bool = False
    """The document was refused, or nothing of it was read."""


type _Grouped = Rows | Order | Outline | Nesting | Pairs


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


def _bare(found: Sequence[str]) -> list[str]:
    """``found`` without the punctuation around each word, one for one."""
    return [word.strip(_AROUND) for word in found]


def _matches(row: TableRow, expected: Header | Row) -> bool:
    """Whether ``row`` holds ``expected``'s cells. Empty cells at the end of
    either count for nothing."""
    width = max(len(row.cells), len(expected.cells))
    found = [*row.cells, *[""] * (width - len(row.cells))]
    wanted = [" ".join(words(cell)) for cell in expected.cells]
    wanted += [""] * (width - len(wanted))
    return all(
        cell == text or (position in expected.covered and not cell)
        for position, (cell, text) in enumerate(zip(found, wanted, strict=True))
    )


@dataclass
class _Judge:
    answer: Answer
    reading: Reading
    wrong: dict[str, str] = field(default_factory=dict[str, str])
    """Why, by the id of each expectation that is wrong."""

    lost: set[str] = field(default_factory=set[str])
    """The wrong expectations whose words are not there at all."""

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
                    self.lost.add(one.id)
                case Order():
                    self._order(one)
                case Outline():
                    self._ranked(one, self.reading.headings, "heading")
                case Nesting():
                    self._ranked(one, self.reading.items, "list item")
                case Pairs():
                    self._pairs(one)
                case _:
                    pass  # Rows, judged below once every row has been looked for.
        for one in self.answer.expectations:
            if isinstance(one, Rows):
                self._rows(one)

    def _text(self, one: Text) -> None:
        passage, within = words(one.text), self.reading.on(one.page)
        if one.bare:
            passage, within = _bare(passage), _bare(within)
        found = _occurrences(within, passage)
        if len(found) != one.times:
            self.wrong[one.id] = (
                f"not there: {one.text!r}"
                if not found
                else f"there {len(found)} times and not {one.times}: {one.text!r}"
            )
            if not found:
                self.lost.add(one.id)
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
        self.lost.add(one.id)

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

    def _printed(self, row: TableRow) -> bool:
        """Whether every cell of ``row`` is words that the pages print outside a
        table, as when a reader lays such lines out as one."""
        passages = [
            words(one.text) for one in self.answer.expectations if isinstance(one, Text)
        ]
        return all(
            any(_occurrences(passage, cell.split()) for passage in passages)
            for cell in row.cells
            if cell
        )

    def _count(self, name: str) -> tuple[bool, int]:
        """Whether a table holds a row of the table ``name``, and how many rows
        the reading has for its body.

        Every table's rows are counted, so that an invented table is seen, but
        for the rows of another expected table, rows of empty cells, the head
        that opens a table and, in a table that holds no expected row, printed
        lines."""
        head, body = self.table_rows(name)
        others = [
            one
            for one in self.answer.expectations
            if isinstance(one, Row) and one.table != name
        ]
        count, held = 0, False
        for found in self.reading.tables:
            holds = any(_matches(row, one) for row in found for one in body)
            if not holds and any(_matches(row, one) for row in found for one in others):
                continue
            held = held or holds
            unused, heads = list(head), max(1, len(head))
            for row in found:
                if not any(row.cells):
                    continue
                if heads and not any(_matches(row, one) for one in body):
                    title = next((one for one in unused if _matches(row, one)), None)
                    if title is not None or row.head:
                        heads -= 1
                        if title is not None:
                            unused.remove(title)
                        continue
                heads = 0
                count += holds or not self._printed(row)
        return held, count

    def _rows(self, one: Rows) -> None:
        _, body = self.table_rows(one.table)
        held, count = self._count(one.table)
        places = [self.rows[row.id] for row in body if row.id in self.rows]
        if not held:
            self.wrong[one.id] = "no table holds a row of it"
        elif count != len(body):
            self.wrong[one.id] = f"{count} rows and not {len(body)}"
        elif places != sorted(places):
            self.wrong[one.id] = "the rows are out of order"

    def _order(self, one: Order) -> None:
        stream, at = self.reading.in_order(), 0
        start = None
        for part in one.parts:
            passage = words(part.text)
            found = _occurrences(stream[at:], passage)
            if not found:
                anywhere = _occurrences(stream, passage)
                how = "out of order" if anywhere else "not there"
                self.wrong[one.id] = f"{how}: {part.text!r}"
                return
            start = at + found[0] if start is None else start
            at += found[0] + len(passage)
        for part in one.apart:
            if _occurrences(stream[start:at], words(part.text)):
                self.wrong[one.id] = f"woven in: {part.text!r}"
                return

    def _pairs(self, one: Pairs) -> None:
        pairs = [
            (" ".join(words(label.text)), " ".join(words(value.text)))
            for label, value in zip(one.parts[::2], one.parts[1::2], strict=True)
        ]
        labels = {label for label, _ in pairs}
        lines: list[set[str]] = []
        for table in self.reading.tables:
            width = max((len(row.cells) for row in table), default=0)
            lines += [set(row.cells) for row in table]
            lines += [
                {row.cells[at] for row in table if at < len(row.cells)}
                for at in range(width)
            ]
        # A row or a column that holds one label says whose value it holds.
        in_tables = [
            any(line >= {label, value} and len(line & labels) == 1 for line in lines)
            for label, value in pairs
        ]
        stream = [word for word in _bare(self.reading.in_order()) if word]
        # Every value before its label, or every one after it: else a list of
        # values and a list of labels would pair by chance where they meet.
        for first, second in ((0, 1), (1, 0)):
            beside = [
                bool(_occurrences(stream, f"{pair[first]} {pair[second]}".split()))
                for pair in pairs
            ]
            if all(a or b for a, b in zip(beside, in_tables, strict=True)):
                return
        self.wrong[one.id] = "a value does not stand with its label"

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


def _share(mark: Box, box: Box) -> float:
    """The share of ``box`` that ``mark`` covers."""
    across = max(0.0, min(mark[2], box[2]) - max(mark[0], box[0]))
    down = max(0.0, min(mark[3], box[3]) - max(mark[1], box[1]))
    return across * down / ((box[2] - box[0]) * (box[3] - box[1]))


def _page_sized(mark: Mark) -> bool:
    return mark.box is not None and _share(mark.box, (0, 0, 1, 1)) >= PAGE_SIZED


def _unread_pages(reading: Reading) -> dict[int, set[int]]:
    """The pages of which no word was read and that a mark covers whole, with
    those marks."""
    found: dict[int, set[int]] = {}
    for index, mark in enumerate(reading.marks):
        if mark.page is not None and _page_sized(mark) and not reading.on(mark.page):
            found.setdefault(mark.page, set()).add(index)
    return found


def _excused_by_box(judge: _Judge) -> dict[str, set[int]]:
    marks = judge.reading.marks
    read = [
        one
        for one in judge.answer.expectations
        # What is under a stamp may be both read and marked as doubtful.
        if isinstance(one, Text | Header | Row)
        and one.id not in judge.wrong
        and not one.mark_ok
    ]
    found: dict[str, set[int]] = {}
    for one in judge.answer.expectations:
        # Nothing but these can be lost.
        if (
            not isinstance(one, Text | Header | Row | Unread)
            or one.id not in judge.lost
        ):
            continue
        serving = {
            index
            for index, mark in enumerate(marks)
            if mark.page == one.page
            and (
                isinstance(one, Unread)
                or (
                    mark.box is not None
                    and not _page_sized(mark)
                    and _share(mark.box, one.box) >= COVERED
                    and not any(
                        other.page == one.page
                        and _share(mark.box, other.box) >= COVERED
                        for other in read
                    )
                )
            )
        }
        if serving:
            found[one.id] = serving
    return found


def _excused_by_place(judge: _Judge) -> dict[str, set[int]]:
    """For Markdown: each mark stands for one lost passage or table, between what
    was read before and after it."""
    stream = judge.reading.in_order()
    expectations = judge.answer.expectations
    # The lost expectations of each place, by passage or table.
    places: dict[tuple[int, int], dict[str, list[str]]] = {}
    for at, one in enumerate(expectations):
        if one.id not in judge.lost:
            continue
        before = [
            judge.spans[e.id][1] for e in expectations[:at] if e.id in judge.spans
        ]
        after = [
            judge.spans[e.id][0] for e in expectations[at + 1 :] if e.id in judge.spans
        ]
        low = before[-1] if before else 0
        high = after[0] if after else len(stream)
        if low > high or any(
            char.isalnum() for word in stream[low:high] for char in word
        ):
            continue
        block = one.table if isinstance(one, Header | Row) else one.id
        places.setdefault((low, high), {}).setdefault(block, []).append(one.id)
    found: dict[str, set[int]] = {}
    used: set[int] = set()
    for (low, high), blocks in places.items():
        standing = [
            index
            for index, mark in enumerate(judge.reading.marks)
            if low <= mark.position <= high and index not in used
        ]
        for index, names in zip(standing, blocks.values(), strict=False):
            used.add(index)
            found |= {name: {index} for name in names}
    return found


def _members(judge: _Judge, one: _Grouped) -> list[tuple[str, int]]:
    """The ids and pages of the expectations that ``one`` is about."""
    if isinstance(one, Rows):
        return [(row.id, row.page) for row in judge.table_rows(one.table)[1]]
    passages: set[tuple[int, str]] = {(part.page, part.text) for part in one.parts}
    return [
        (text.id, text.page)
        for text in judge.answer.expectations
        if isinstance(text, Text) and (text.page, text.text) in passages
    ]


def _whole(answer: Answer, reading: Reading) -> Scored | None:
    """The score of a document that was not read, if it was not."""
    words_expected = any(
        isinstance(one, Text | Header | Row) for one in answer.expectations
    )
    if not reading.refused and (reading.in_order() or not words_expected):
        return None
    told = reading.refused or bool(reading.marks)
    outcome = Outcome.NOT_READ if told else Outcome.UNMARKED
    why = "the document was refused" if reading.refused else "nothing of it was read"
    return Scored(
        answer.case,
        tuple(Judged(one, outcome, why) for one in answer.expectations),
        len(reading.marks),
        0,
        not_read=True,
    )


def score(answer: Answer, reading: Reading) -> Scored:
    """Each of ``answer``'s expectations judged on ``reading``."""
    if (unread_document := _whole(answer, reading)) is not None:
        return unread_document
    judge = _Judge(answer, reading)
    judge.judge()
    unread = _unread_pages(reading)
    excused = (_excused_by_box if reading.paged else _excused_by_place)(judge)
    used = set[int]().union(*unread.values(), *excused.values())
    judged: list[Judged] = []
    for one in answer.expectations:
        why = judge.wrong.get(one.id, "")
        if isinstance(one, Rows | Order | Outline | Nesting | Pairs):
            members = _members(judge, one)
            marks = set[int]().union(*(excused.get(name, set()) for name, _ in members))
            not_read = all(page in unread for _, page in members)
            marks |= set[int]().union(*(unread.get(page, set()) for _, page in members))
            if why:
                used |= marks
        else:
            marks = excused.get(one.id, set())
            # A page that cannot be read and is marked is what its answer asks,
            # and a page with nothing on it was rightly given no words.
            not_read = one.page in unread and not isinstance(one, Unread | Empty)
        if not_read:
            outcome, why = Outcome.NOT_READ, f"the page was not read{why and ': '}{why}"
        elif not why:
            outcome = Outcome.RIGHT
        elif not marks:
            outcome = Outcome.UNMARKED
        elif one.mark_ok or isinstance(one, Unread):
            outcome = Outcome.ALLOWED
        else:
            outcome = Outcome.MARKED
        judged.append(Judged(one, outcome, why))
    return Scored(
        answer.case, tuple(judged), len(reading.marks), len(reading.marks) - len(used)
    )
