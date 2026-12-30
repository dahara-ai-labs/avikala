"""Has a table's text lost a column of the table in the picture?

A recogniser can leave a whole column out of a wide table and answer with a
table of a regular shape, which no check of the text alone can tell from a whole
one (``table_check``). So the picture is asked how many columns it shows, without
a model: by its ruled lines, by the columns that writing covers across its lines,
counted twice, more and less strictly, and by the pieces of writing in a line
against the filled cells in a row, counted twice too. A table **may have lost a
column** where at least ``_AGREE`` of those see exactly one column more than the
text has, and its ruled lines, if it has them, do not say otherwise.

It is a guess and says so: it misses losses, and can mark a whole table
(``docs/pipeline.md``). A table on its side is left out, as its lines cannot be
told apart from its columns.

It names the table, not the column: which one is missing it cannot tell. And
``check_columns`` says of each table that it did not look at that it did not,
and why.

``columns_seen`` is asked of the picture as it is cut out, and keeps a few
numbers of it, so that the picture can be let go of before the text is there.
"""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum

import numpy as np
from numpy.typing import NDArray
from PIL import Image, ImageFilter

from avikala.pipeline.figure_lines import COLUMN_CHECK, COLUMN_REASON
from avikala.pipeline.ink import runs, shapes
from avikala.pipeline.table_grid import Table, read_table
from avikala.pipeline.tables import ElementTable, tables_in
from avikala.result import (
    Check,
    CheckState,
    Element,
    ElementStatus,
    Finding,
    FindingKind,
    TextFormat,
)

MAX_FINDINGS = 1_000
"""Of the check. Past it the check ``could_not_run``, with the reason, and the
first of them are listed."""

_RULE = "one_column_more"

# Why a table was not looked at, by the rule that says so.
_NOT_LOOKED_AT = {
    "sideways": "its picture lies on its side.",
    "grainy": "its picture is too grainy to tell its writing apart.",
    "little_writing": "its picture has too little writing to go by.",
    "small_table": "it was read with fewer than three rows or two columns.",
    "no_grid": "it was not read as rows and columns.",
    "no_picture": "no picture of it was looked at, as it was not found as a table.",
    "further_table": "its part holds more than one table, and their picture cannot "
    "show each.",
}

# More pages than this are counted and not named.
_MOST_PAGES_NAMED = 10

# The check of a parse that reads each page whole.
NO_PICTURES = Check(
    id=COLUMN_CHECK,
    state=CheckState.COULD_NOT_RUN,
    why="Each page was read whole, so no table's picture was looked at.",
)


class NotSeen(StrEnum):
    """Why a table's picture says nothing of its columns."""

    SIDEWAYS = "sideways"
    GRAINY = "grainy"
    LITTLE_WRITING = "little_writing"


# A table of fewer rows or columns than these, as read, is not judged.
_LEAST_ROWS = 3
_LEAST_COLUMNS = 2

# How many of the measures have to see one column more than the text has.
_AGREE = 3

# A picture whose mean grey is under this is light print on dark paper.
_DARK_PAPER = 110

# The paper around a pixel is the median of every ``_BLOCK``th pixel of the
# ``_PAPER`` by ``_PAPER`` of those around it, and ink is darker than that by
# more than ``_CONTRAST`` of 255.
_BLOCK, _PAPER = 4, 9
_CONTRAST = 45

# A ruled line is a run of ink down of at least this share of the picture's
# height, or across of its width, and at least these many pixels. A line between
# columns covers this share of the height; one this near a side, of the width,
# or with no writing on one side of it, is the table's edge.
_DOWN_SHARE, _DOWN_LEAST = 12, 25
_ACROSS_SHARE, _ACROSS_LEAST = 12, 40
_BETWEEN = 0.45
_EDGE = 0.015
# Writing may reach this many pixels past the middle of a line it stands beside.
_ON_A_LINE = 2

# A piece of writing has at least this many pixels and is at least this high, and
# lower than this share of the picture. Fewer pieces than this say nothing.
_LEAST_AREA, _LEAST_HEIGHT = 6, 4
_HIGHEST = 0.4
_LEAST_PIECES = 5

# A picture of more runs of ink across than this, as of a grainy or a dotted
# ground, is not looked at: what it costs grows with them.
_MOST_RUNS = 1_500_000

# The sizes of the lines of writing, in the height of its pieces: a gap in the
# rows narrower than ``_WITHIN_A_LINE`` is within one, one lower than
# ``_LEAST_LINE`` is none, pieces nearer than ``_SPACE`` are one, and one
# narrower than ``_LEAST_CHUNK`` is none.
_WITHIN_A_LINE = 0.15
_LEAST_LINE = 0.5
_SPACE = 1.15
_LEAST_CHUNK = 0.25

# A column is where more than this share of the lines of two pieces or more have
# writing, and more strictly, and is at least this wide, in those heights.
_COVERED, _BARELY_COVERED = 0.12, 0.03
_LEAST_WIDTH = 0.4

# A table is on its side where the nearest other piece of writing of more than
# this share of its pieces is above or below and not beside them.
_SIDEWAYS = 0.5
_ASKED_AT_MOST = 500


@dataclass(frozen=True, eq=False)
class Writing:
    """The lines of writing in a table's picture, and the pieces along them."""

    width: int
    """Of the picture."""

    letter: float
    """The height of its pieces of writing, the median."""

    lines: list[tuple[int, int]]
    """Where each line of writing starts and ends, from the top."""

    pieces: list[list[tuple[int, int]]]
    """For each of ``lines``, where each of its pieces starts and ends."""

    marks: NDArray[np.int_]
    """The left, top, right and bottom of each mark of writing."""

    ruled_across: list[float]
    """The height of each ruled line across."""

    between: int
    """How many ruled lines part two columns."""


@dataclass(frozen=True)
class SeenColumns:
    """What a table's picture shows, whatever its text says."""

    ruled: int
    """The columns that the ruled lines part; 0 if none runs between two."""

    covered: int
    """The columns that writing covers."""

    barely_covered: int
    """The same, counting what writing covers in fewer lines."""

    pieces: float
    """The pieces of writing in a line, more than in most lines (the 60th
    percentile)."""

    most_pieces: float
    """The same, of nearly the fullest lines (the 90th)."""


def columns_seen(image: Image.Image) -> SeenColumns | NotSeen:
    """What the picture of a table shows of its columns, or why it says nothing
    of them."""
    writing = writing_of(image)
    if isinstance(writing, NotSeen):
        return writing

    def columns(share: float) -> int:
        return len(covered_columns(writing, share))

    counts = np.array([len(line) for line in writing.pieces if line])
    return SeenColumns(
        ruled=writing.between + 1 if writing.between else 0,
        covered=columns(_COVERED),
        barely_covered=columns(_BARELY_COVERED),
        pieces=_percentile(counts, 60),
        most_pieces=_percentile(counts, 90),
    )


def writing_of(image: Image.Image) -> Writing | NotSeen:
    """The writing in the picture of a table, or why it cannot be told."""
    ink = _ink(image)
    if len(runs(ink)[0]) > _MOST_RUNS:
        return NotSeen.GRAINY
    height, width = ink.shape
    down = _ruled(ink.T, max(_DOWN_LEAST, height // _DOWN_SHARE)).T
    across = _ruled(ink, max(_ACROSS_LEAST, width // _ACROSS_SHARE))
    lines = _near(down.sum(axis=0) / height > _BETWEEN, 2, 2) > 0
    at = [(start + end) / 2 for start, end in _spans(lines)]

    found, labels = shapes(ink & ~_widened(down) & ~_widened(across))
    if len(found) < _LEAST_PIECES:
        return NotSeen.LITTLE_WRITING
    pieces = np.array(
        [(m.left, m.top, m.right, m.bottom, m.area, m.label) for m in found]
    )
    high = pieces[:, 3] - pieces[:, 1]
    of_writing = (
        (pieces[:, 4] >= _LEAST_AREA)
        & (high >= _LEAST_HEIGHT)
        & (high < height * _HIGHEST)
    )
    sized = high[of_writing & (high >= 6)]
    letter = float(np.median(sized)) if sized.size else 8.0
    if _on_its_side(pieces[of_writing]):
        return NotSeen.SIDEWAYS

    kept = np.zeros(int(labels.max()) + 1, dtype=np.bool_)
    kept[pieces[of_writing, 5]] = True
    writing = kept[labels]
    rows = _closed(writing.any(axis=1), max(1, int(letter * _WITHIN_A_LINE)))
    space = max(3, int(_SPACE * letter))
    found_lines = [
        (top, bottom)
        for top, bottom in _spans(rows)
        if bottom - top >= _LEAST_LINE * letter
    ]
    return Writing(
        width=width,
        letter=letter,
        lines=found_lines,
        pieces=[
            _chunks(writing[top:bottom].any(axis=0), at, space, _LEAST_CHUNK * letter)
            for top, bottom in found_lines
        ],
        marks=pieces[of_writing, :4],
        ruled_across=[
            (start + end) / 2
            for start, end in _spans(across.sum(axis=1) / width > _BETWEEN)
        ],
        between=_between_columns(at, pieces[of_writing], width),
    )


def covered_columns(
    writing: Writing, share: float = 0.03, *, skip: int = 0
) -> list[tuple[int, int]]:
    """Where the columns that writing covers start and end: what more than
    ``share`` of the lines of two pieces or more have writing in, the first
    ``skip`` lines of the picture left out."""
    several = [line for line in writing.pieces[skip:] if len(line) >= 2]
    if not several:
        return []
    cover = np.zeros(writing.width)
    for line in several:
        for start, end in line:
            cover[start:end] += 1
    return [
        (start, end)
        for start, end in _spans(cover > share * len(several))
        if end - start >= _LEAST_WIDTH * writing.letter
    ]


def _between_columns(
    lines_at: list[float], pieces: NDArray[np.int_], width: int
) -> int:
    """How many of the ruled lines at ``lines_at`` part two columns: not near a
    side of the picture, and with writing on both sides, which the table's own
    frame has not, however much paper is around it."""
    left, right = pieces[:, 0], pieces[:, 2]
    return sum(
        _EDGE * width < x < (1 - _EDGE) * width
        and bool((right <= x + _ON_A_LINE).any())
        and bool((left >= x - _ON_A_LINE).any())
        for x in lines_at
    )


def may_have_lost_a_column(seen: SeenColumns, table: Table) -> bool:
    """Whether ``table``, the text read of a picture that shows ``seen``, seems
    to have one column fewer than it."""
    columns = table.column_count
    if _too_small(table):
        return False
    filled = np.array(
        [
            len(
                {
                    (cell.row, cell.column)
                    for cell in row
                    if cell is not None and cell.text.strip()
                }
            )
            for row in table.grid()
        ]
    )
    measures = [
        seen.covered - columns,
        seen.barely_covered - columns,
        round(seen.pieces - _percentile(filled, 60)),
        round(seen.most_pieces - _percentile(filled, 90)),
    ]
    if seen.ruled:
        # Where there are ruled lines, they have to see a column more too.
        if seen.ruled <= columns:
            return False
        measures.append(seen.ruled - columns)
    return sum(more == 1 for more in measures) >= _AGREE


def check_columns(
    elements: Sequence[Element], pictures: Mapping[str, SeenColumns | NotSeen]
) -> tuple[tuple[Finding, ...], Check]:
    """What the check says of the tables among ``elements``, the elements of a
    document, and that it ran. ``pictures`` holds, by element ID, what the
    picture of each element cut out as a table showed.

    Every element that is or holds a table and was read has been looked at, or
    has a finding that says why it could not be judged: then the check is
    ``done``. A page of which nothing was read makes it ``incomplete``, as does a
    bound passed, and ``could_not_run`` where nothing at all was read. A part
    that failed is a failed element, and no finding says it again.
    """
    findings = [
        finding
        for found in tables_in(elements)
        for finding in _of_table(found, pictures.get(found.element.id))
    ]
    reasons: list[str] = []
    if unread := _pages_not_read(elements):
        them = "it" if len(unread) == 1 else "them"
        reasons.append(
            f"Nothing was read of {_named(unread)}, so no table on {them} was "
            "looked at."
        )
    if len(findings) > MAX_FINDINGS:
        reasons.append(
            f"It found more than {MAX_FINDINGS} and lists the first {MAX_FINDINGS}."
        )
    if not reasons:
        return tuple(findings), Check(id=COLUMN_CHECK, state=CheckState.DONE)
    read_any = any(e.status is ElementStatus.SUCCEEDED for e in elements)
    state = CheckState.INCOMPLETE if read_any else CheckState.COULD_NOT_RUN
    check = Check(id=COLUMN_CHECK, state=state, why=" ".join(reasons))
    return tuple(findings[:MAX_FINDINGS]), check


def _of_table(
    found: ElementTable, seen: SeenColumns | NotSeen | None
) -> Iterable[Finding]:
    element = found.element
    # A failed one was not read, nor was one that was not sent.
    if element.status is ElementStatus.FAILED or not (element.text or "").strip():
        return
    table = found.table
    if table is not None and (table.tables > 1 or _holds_a_further_table(table)):
        # A picture shows them together, and what it shows of its columns is of
        # none of them. Said first, so that whoever counts tables knows of it.
        yield _not_looked_at(element, "further_table")
    elif seen is None:
        yield _not_looked_at(element, "no_picture")
    elif isinstance(seen, NotSeen):
        yield _not_looked_at(element, seen.value)
    elif table is None:
        yield _not_looked_at(element, "no_grid")
    elif _too_small(table):
        yield _not_looked_at(element, "small_table")
    elif may_have_lost_a_column(seen, table):
        yield _finding(element, _RULE, FindingKind.DOUBTFUL, COLUMN_REASON)


def _finding(element: Element, rule: str, kind: FindingKind, reason: str) -> Finding:
    """A finding of the whole table of ``element``: it names no column, as the
    check cannot tell which is missing."""
    return Finding(
        check=COLUMN_CHECK,
        rule=rule,
        kind=kind,
        page=element.page,
        element=element.id,
        reason=reason,
    )


def _not_looked_at(element: Element, rule: str) -> Finding:
    reason = f"This table was not looked at for a lost column: {_NOT_LOOKED_AT[rule]}"
    return _finding(element, rule, FindingKind.COULD_NOT_BE_JUDGED, reason)


def _too_small(table: Table) -> bool:
    return table.row_count < _LEAST_ROWS or table.column_count < _LEAST_COLUMNS


def _holds_a_further_table(table: Table) -> bool:
    return any(
        read_table(piece, TextFormat.MARKDOWN) is not None
        or read_table(piece, TextFormat.HTML) is not None
        for piece in table.left_out
    )


def _pages_not_read(elements: Iterable[Element]) -> list[int]:
    """The pages that have elements, all of them failed."""
    read: dict[int, bool] = {}
    for element in elements:
        succeeded = element.status is ElementStatus.SUCCEEDED
        read[element.page] = read.get(element.page, False) or succeeded
    return sorted(page for page, any_read in read.items() if not any_read)


def _named(pages: Sequence[int]) -> str:
    """``page 2``, ``pages 2, 3 and 5``, or how many where they are many."""
    if len(pages) == 1:
        return f"page {pages[0]}"
    if len(pages) > _MOST_PAGES_NAMED:
        return f"{len(pages)} pages, page {pages[0]} the first of them"
    *others, last = map(str, pages)
    return f"pages {', '.join(others)} and {last}"


def _percentile(values: NDArray[np.intp], share: float) -> float:
    return float(np.percentile(values, share)) if values.size else 0.0


def _ink(image: Image.Image) -> NDArray[np.bool_]:
    """The pixels of ``image`` that are darker than the paper around them."""
    grey = np.asarray(image.convert("L"), dtype=np.uint8)
    if grey.mean() < _DARK_PAPER:
        grey = 255 - grey
    height, width = grey.shape
    edge = _PAPER // 2
    sample = np.pad(grey[::_BLOCK, ::_BLOCK], edge, mode="symmetric")
    median = Image.fromarray(sample).filter(ImageFilter.MedianFilter(_PAPER))
    paper = np.asarray(median, dtype=np.int16)[edge:-edge, edge:-edge]
    paper = paper.repeat(_BLOCK, axis=0).repeat(_BLOCK, axis=1)[:height, :width]
    return paper - grey > _CONTRAST


def _ruled(mask: NDArray[np.bool_], least: int) -> NDArray[np.bool_]:
    """The runs of ink across ``mask`` of at least ``least`` pixels."""
    rows, starts, ends = runs(mask)
    ruled = np.zeros_like(mask)
    for run in np.flatnonzero(ends - starts >= least):
        ruled[rows[run], starts[run] : ends[run]] = True
    return ruled


def _widened(mask: NDArray[np.bool_]) -> NDArray[np.bool_]:
    """``mask`` and every pixel beside, above or below one of it."""
    wide = mask.copy()
    wide[1:] |= mask[:-1]
    wide[:-1] |= mask[1:]
    wide[:, 1:] |= mask[:, :-1]
    wide[:, :-1] |= mask[:, 1:]
    return wide


def _spans(line: NDArray[np.bool_]) -> list[tuple[int, int]]:
    """Where each run of ``line`` starts and ends."""
    _, starts, ends = runs(line[np.newaxis])
    return list(zip(starts.tolist(), ends.tolist(), strict=True))


def _closed(line: NDArray[np.bool_], size: int) -> NDArray[np.bool_]:
    """``line`` without its gaps narrower than ``size``: each run grown and then
    shrunk by it, what lies past the ends counting as empty."""
    grown = _near(line, (size - 1) // 2, size // 2) > 0
    return _near(grown, size // 2, (size - 1) // 2) == size


def _near(line: NDArray[np.bool_], before: int, after: int) -> NDArray[np.intp]:
    """For each place of ``line``, how many of those from ``before`` it to
    ``after`` it hold."""
    counted = np.concatenate(([0], line.cumsum()))
    places = np.arange(line.size)
    ends = np.minimum(places + after + 1, line.size)
    return counted[ends] - counted[np.maximum(places - before, 0)]


def _chunks(
    line: NDArray[np.bool_], lines_at: list[float], space: int, least: float
) -> list[tuple[int, int]]:
    """The pieces of writing along one line of it, pieces nearer than ``space``
    being one, but none across a ruled line, at ``lines_at``."""
    line = line.copy()
    cut = np.zeros(line.size, dtype=np.bool_)
    for x in lines_at:
        line[max(0, int(x) - 1) : int(x) + 2] = False
        cut[min(line.size - 1, int(x))] = True
    joined = _closed(np.pad(line, space), space)[space:-space] & ~cut
    return [(start, end) for start, end in _spans(joined) if end - start >= least]


def _on_its_side(pieces: NDArray[np.int_]) -> bool:
    """Whether the nearest other piece of writing of most of ``pieces`` is above
    or below it. Letters and words stand beside each other in a line, so it is
    where the lines run down the picture. Of many pieces, ``_ASKED_AT_MOST``
    spread over them are asked."""
    if len(pieces) < 2:
        return False
    # Twice the centres, which are then whole numbers.
    across = pieces[:, 0] + pieces[:, 2]
    down = pieces[:, 1] + pieces[:, 3]
    asked = range(0, len(pieces), -(-len(pieces) // _ASKED_AT_MOST))
    above_or_below = 0
    for one in asked:
        x, y = np.abs(across - across[one]), np.abs(down - down[one])
        far = x * x + y * y
        far[one] = np.iinfo(far.dtype).max
        nearest = far.argmin()
        above_or_below += int(y[nearest] > x[nearest])
    return above_or_below > _SIDEWAYS * len(asked)
