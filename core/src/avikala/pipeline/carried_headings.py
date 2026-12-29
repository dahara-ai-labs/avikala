"""A table that goes on over the page, read with its headings.

A page is read alone, so a part of a table with no headings has only its own
lines to say which column is which, and two that are seldom filled together can
come back as one. So where a table **goes on**, the headings of the page where
they stand are set above the cut-out picture, and that picture is read in place
of the other.

Whether it goes on is told from boxes and pictures, before anything of the later
page is read, and in doubt it does not (``joined_picture``). Whether the answer
is the table with the headings above it is told from its text
(``without_headings``): if so, that row is taken out again, and if not, the
table is read as it would have been. So the element is the page's own table, in
its own box.

``CarriedHeadings`` holds, over the pages of one parse, the headings of one
table from the page where they stand.
"""

import asyncio
import difflib
import itertools
import math
import re
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass, replace
from enum import StrEnum

import numpy as np
from PIL import Image

from avikala.pipeline.layout import Box
from avikala.pipeline.profiles import CropGeometry
from avikala.pipeline.table_columns import (
    NotSeen,
    Writing,
    covered_columns,
    writing_of,
)
from avikala.pipeline.table_grid import Cell, Table, read_table
from avikala.result import ElementType, TextFormat

# The furniture that may stand above a table that goes on, and below the one it
# goes on from. Anything else between them may be a title of another table.
ABOVE = frozenset({ElementType.PAGE_HEADER, ElementType.PAGE_NUMBER})
BELOW = frozenset({ElementType.PAGE_FOOTER, ElementType.PAGE_NUMBER})

# How far the two tables' left edges and widths may differ, and the two pages'
# widths, as shares of a page's width.
_LEFT, _WIDTHS, _PAGES = 0.02, 0.03, 0.01

# A column is at the place of another where an edge is within this many letter
# heights of the other's, or what they share is this much of what they span.
_NEAR, _OVERLAP = 1.5, 0.6

# The lines of the later table that are asked whether they are the headings
# again, and how near the ends of their pieces have to be, in letter heights.
_FIRST_LINES = 3
_SAME_PLACE = 1.0

# A gap between two lines this share of the usual one ends the headings.
_GAP = 0.6

# A table whose picture has fewer marks of writing than this says nothing.
_LEAST_MARKS = 5

# The writing of the joined picture may be sent at no less than this share of the
# size it would be sent at without the headings.
_SHRINK = 0.95

# The tilts that are tried, in degrees: eighths of a degree up to one.
_TILTS = tuple(step / 8 for step in range(-8, 9))

# A pixel darker than this, of 255, is taken for ink where the tilt is measured.
_DARK = 140

# The words of the headings have to be at least this much like those of the
# first row of the answer, and each cell's at least this much, but for one that
# was read badly in a row of this many or more. A cell this much like the heading
# of another column, and not its own, is that heading; and a first line of the
# answer's table this much like the first line under the headings is that line
# again.
_ROW_ALIKE, _CELL_ALIKE, _SAME_LINE, _SAME_HEADING = 0.8, 0.6, 0.9, 0.9
_LEAST_FOR_A_BAD_ONE = 3

# A column holds figures where this share of its filled cells, and this many of
# them at the least, hold a digit.
_OF_FIGURES, _LEAST_FIGURES = 0.9, 5


class NotJoined(StrEnum):
    """Why a table is not taken to go on from the one before it."""

    OTHER_PLACE = "other_place"
    UNREADABLE = "unreadable"
    NO_HEADINGS = "no_headings"
    REPEATED = "headings_repeated"
    OTHER_COLUMNS = "other_columns"
    TOO_LARGE = "too_large"


@dataclass(frozen=True, eq=False)
class Cut:
    """A table cut out of its page."""

    image: Image.Image

    left: float
    """Where the picture's left edge lies on the page, in pixels."""

    box: Box
    """The table's box on the page."""

    page_width: int


@dataclass(frozen=True, eq=False)
class Seen:
    """A cut-out table turned level, and its writing."""

    cut: Cut
    image: Image.Image
    writing: Writing


def seen(cut: Cut) -> Seen | None:
    """``cut`` turned level and looked at; ``None`` where its writing cannot be
    told."""
    image = _level(cut.image)
    writing = writing_of(image)
    if isinstance(writing, NotSeen) or len(writing.marks) < _LEAST_MARKS:
        return None
    return Seen(cut, image, writing)


def same_place(source: "Source", later: Cut) -> bool:
    """Whether the two tables stand at the same place across their pages, as
    wide as one another. It asks the boxes alone."""
    width = later.page_width
    if abs(source.page_width - width) > _PAGES * width:
        return False
    if abs(source.box[0] - later.box[0]) > _LEFT * width:
        return False
    wide = [box[2] - box[0] for box in (source.box, later.box)]
    return abs(wide[0] - wide[1]) <= _WIDTHS * width


def joined_picture(
    source: Seen, later: Seen, geometry: CropGeometry
) -> Image.Image | NotJoined:
    """``later`` with the headings of ``source`` above it, at the same places
    across, or why it is not taken to go on from it.

    ``source`` is the table where the headings stand, and ``geometry`` the sizes
    the recogniser takes a picture at.
    """
    if len(source.writing.lines) < 3:
        return NotJoined.NO_HEADINGS
    head = _heading_lines(source.writing)
    off = round(source.cut.left - later.cut.left)
    if _repeats(source, later, off):
        return NotJoined.REPEATED
    letter = source.writing.letter
    columns = covered_columns(source.writing, skip=head)
    others = covered_columns(later.writing)
    # The two tables have to show as many columns, and each at its place. So is a
    # page that is upside down refused, its columns being elsewhere. Most tables
    # that go on and are not joined are refused here too, the columns of one
    # having been counted otherwise than the other's. This is the place where the
    # rule would be loosened, which wants a trial with real readings first.
    if (
        not columns
        or len(columns) != len(others)
        or not all(
            _near(column, other, off, _NEAR * letter)
            for column, other in zip(columns, others, strict=True)
        )
    ):
        return NotJoined.OTHER_COLUMNS
    end = (source.writing.lines[head - 1][1] + source.writing.lines[head][0]) // 2
    strip = source.image.crop((0, 0, source.image.width, end))
    under = later.image
    width = max(under.width, strip.width + max(0, off))
    together = Image.new("RGB", (width, strip.height + under.height), "white")
    together.paste(strip.convert("RGB"), (max(0, off), 0))
    together.paste(under.convert("RGB"), (0, strip.height))
    if _sent_scale(together, geometry) < _SHRINK * _sent_scale(under, geometry):
        return NotJoined.TOO_LARGE
    return together


def _sent_scale(image: Image.Image, geometry: CropGeometry) -> float:
    """The size the writing of ``image`` is sent at, as a share of its own, by
    the most pixels the recogniser takes; the rounding of each side to its
    multiple left out."""
    width, height = geometry.padded(*image.size)
    return min(1.0, math.sqrt(geometry.max_pixels / (width * height)))


def _level(image: Image.Image) -> Image.Image:
    """``image`` turned so that its lines run level, within a degree."""
    grey = image.convert("L")
    half = grey.resize((max(1, grey.width // 2), max(1, grey.height // 2)))

    def sharpness(tilt: float) -> tuple[float, float]:
        turned = half.rotate(tilt, fillcolor=255, resample=Image.Resampling.BILINEAR)
        rows = (np.asarray(turned) < _DARK).sum(axis=1)
        return float(np.var(rows.astype(np.float64))), -abs(tilt)

    tilt = max(_TILTS, key=sharpness)
    if not tilt:
        return image
    paper = int(np.percentile(np.asarray(grey), 80))
    return image.convert("RGB").rotate(
        tilt, fillcolor=(paper,) * 3, resample=Image.Resampling.BICUBIC
    )


def _heading_lines(writing: Writing) -> int:
    """How many lines of writing the headings take: those before the first gap
    as wide as most."""
    gaps = [lower[0] - upper[1] for upper, lower in itertools.pairwise(writing.lines)]
    usual = float(np.median(gaps))
    return next(
        (count for count, gap in enumerate(gaps, start=1) if gap >= _GAP * usual), 1
    )


def _repeats(source: Seen, later: Seen, off: int) -> bool:
    """Whether one of the first lines of ``later`` is the first line of
    ``source`` again, by where its pieces are."""
    head = source.writing.pieces[0]
    near = _SAME_PLACE * source.writing.letter
    return any(
        len(line) == len(head)
        and all(
            abs(one[0] + off - other[0]) <= near
            and abs(one[1] + off - other[1]) <= near
            for one, other in zip(head, line, strict=True)
        )
        for line in later.writing.pieces[:_FIRST_LINES]
    )


def _near(
    column: tuple[int, int], other: tuple[int, int], off: int, near: float
) -> bool:
    start, end = column[0] + off, column[1] + off
    shared = min(end, other[1]) - max(start, other[0])
    spanned = max(end, other[1]) - min(start, other[0])
    return (
        abs(start - other[0]) <= near
        or abs(end - other[1]) <= near
        or shared >= _OVERLAP * spanned
    )


@dataclass(frozen=True)
class Headings:
    """The headings of a table, as they were read."""

    cells: tuple[str, ...]
    """For each column, the letters and digits of its heading, in small
    letters."""

    under: str = ""
    """Those of the row under them, by which it is told if it comes again."""


_YEAR = re.compile(r"(?:19|20)\d\d")
_FIRST_ROW = re.compile(r"<tr>.*?</tr>", re.DOTALL)
_EMPTY_HEAD = re.compile(r"<thead>\s*</thead>")


def _words(text: str) -> str:
    """The letters and digits of ``text``, with the marks that are part of them,
    as the vowel signs of Indian scripts are, in small letters. The same text
    composed or not gives the same, and a joiner changes nothing."""
    composed = unicodedata.normalize("NFC", text)
    return "".join(
        c for c in composed if c.isalnum() or unicodedata.category(c) in ("Mn", "Mc")
    ).lower()


def _is_figure(text: str) -> bool:
    """Whether a cell's words are an amount, a number or a date, and no
    heading. A year on its own can head a column."""
    words = _words(text)
    digits = sum(c.isdigit() for c in words)
    length = sum(c.isalnum() for c in words)
    return bool(digits) and 2 * digits >= length and not _YEAR.fullmatch(words)


def _table_of(text: str, text_format: TextFormat | None) -> Table | None:
    """The one table of an HTML text."""
    if text_format is not TextFormat.HTML:
        return None
    table = read_table(text, text_format)
    return table if table is not None and table.tables == 1 else None


def _first_row(table: Table) -> list[str] | None:
    """The text of each column of the first row, where each has a cell of its
    own that covers that place alone."""
    row = table.grid()[0]
    texts = [
        cell.text
        for cell in row
        if cell is not None and cell.row_span == 1 and cell.column_span == 1
    ]
    return texts if len(texts) == len(row) else None


def headings_of(text: str, text_format: TextFormat | None) -> Headings | None:
    """The headings of the table of ``text``: its first row, where that row and
    no other can be taken for them; ``None`` else."""
    table = _table_of(text, text_format)
    if table is None or table.row_count < 2 or table.header_rows > 1:
        return None
    texts = _first_row(table)
    if texts is None or len(texts) < 2:
        return None
    filled = [t for t in texts if _words(t)]
    if len(filled) < max(2, (len(texts) + 1) // 2) or any(map(_is_figure, filled)):
        return None
    if not any(c.isalpha() for t in filled for c in t):
        return None
    # Else it may be the first of two rows of headings.
    second = "".join(cell.text for cell in table.grid()[1] if cell is not None)
    if not any(c.isdigit() for c in second):
        return None
    return Headings(tuple(map(_words, texts)), _words(second))


def _alike(one: str, other: str) -> float:
    return difflib.SequenceMatcher(None, one, other, autojunk=False).ratio()


def _may_be_a_value(word: str, column: Sequence[str]) -> bool:
    """Whether ``word`` may be a value of the column of the cells ``column``:
    all but one with a digit cannot be one of a column of figures."""
    filled = [cell for cell in column if cell.strip()]
    figures = sum(any(c.isdigit() for c in cell) for cell in filled)
    return (
        any(c.isdigit() for c in word)
        or figures < _LEAST_FIGURES
        or figures < _OF_FIGURES * len(filled)
    )


def _is_headings(
    texts: Sequence[str], headings: Headings, lines: Sequence[Sequence[str]]
) -> bool:
    """Whether ``texts``, the cells of a first row, are ``headings`` read again:
    none of them another column's, and at most one of them badly. ``lines`` are
    the cells of the rows below."""
    if any(map(_is_figure, texts)):  # A line of the table was taken into it.
        return False
    read = [_words(t) for t in texts]
    if _alike("".join(read), "".join(headings.cells)) < _ROW_ALIKE:
        return False
    badly = 0
    for one, own, column in zip(
        read, headings.cells, zip(*lines, strict=True), strict=True
    ):
        if not (one and own):
            if one != own:
                return False
            continue
        like = _alike(one, own)
        # Changed places would put amounts under the wrong heading. A heading
        # read as another's word for word is that one however alike they are.
        if (one != own and one in headings.cells) or (
            like < _SAME_HEADING
            and any(_alike(one, other) >= _SAME_HEADING for other in headings.cells)
        ):
            return False
        if like < _CELL_ALIKE:
            # A digit that the heading has not, or nothing under it: what was
            # read may be of the first line of the table, drawn up into the row
            # that is dropped.
            if any(c.isdigit() and c not in own for c in one):
                return False
            # Nothing under it: it may be the value that stood there, drawn up.
            if not column[0].strip() and _may_be_a_value(one, column):
                return False
            badly += 1
    return badly == 0 or (badly == 1 and len(read) >= _LEAST_FOR_A_BAD_ONE)


def without_headings(
    text: str, text_format: TextFormat | None, headings: Headings
) -> str | None:
    """``text``, the answer to a table's picture with ``headings`` above it,
    without the row of them; ``None`` if the answer is not that, so that nothing
    of the table can be lost or come twice by taking a row out."""
    table = _table_of(text, text_format)
    if (
        table is None
        or table.column_count != len(headings.cells)
        or table.row_count < 2
        or table.caption
        or table.left_out
    ):
        return None
    texts = _first_row(table)
    lines = [
        ["" if cell is None else cell.text for cell in row] for row in table.grid()[1:]
    ]
    if texts is None or not _is_headings(texts, headings, lines):
        return None
    # A line of the page under the headings, set above with them, would come
    # twice in the document.
    then = "".join(lines[0])
    if headings.under and _alike(_words(then), headings.under) >= _SAME_LINE:
        return None
    rest = _EMPTY_HEAD.sub("", _FIRST_ROW.sub("", text, count=1))
    left = read_table(rest, TextFormat.HTML)
    # Every other cell is where it was, one row up, and nothing else is gone.
    if left is None or _placed_cells(left.cells, 0) != _placed_cells(
        [cell for cell in table.cells if cell.row], 1
    ):
        return None
    return rest


def _placed_cells(cells: Sequence[Cell], up: int) -> list[Cell]:
    return [replace(cell, row=cell.row - up, header=False) for cell in cells]


class Source:
    """The table of one page from which headings are carried."""

    def __init__(self, element_id: str, page: int, cut: Cut) -> None:
        self.element_id = element_id
        self.page = page
        self.box = cut.box
        self.page_width = cut.page_width
        self._cut: Cut | None = cut
        self._seen: Seen | None = None
        self._headings: Headings | None = None
        self._read = asyncio.Event()

    def seen(self) -> Seen | None:
        """The table looked at. It blocks, the first time."""
        if self._cut is not None:
            self._seen, self._cut = seen(self._cut), None
        return self._seen

    def forget(self) -> None:
        """Let the table's picture go: no later page will ask for it."""
        self._cut = self._seen = None

    def answered(self, headings: Headings | None) -> None:
        """Note what headings the table was read with, if any."""
        self._headings = headings
        self._read.set()

    @property
    def known_to_have_none(self) -> bool:
        """Whether the table has been read and has no headings to carry."""
        return self._read.is_set() and self._headings is None

    async def headings(self) -> Headings | None:
        """What it was read with, once it has been."""
        await self._read.wait()
        return self._headings


@dataclass(frozen=True, eq=False)
class Carried:
    """What a table that goes on is read with."""

    source: Source
    payload: bytes
    """The joined picture, as the recogniser prepared it."""


class Edges:
    """What each page of one parse ends with, for the page after it: the source
    of the headings of its last table, if the next page may go on from it.

    A source holds its table's picture only while a later page may ask for it.
    """

    def __init__(self, pages: int) -> None:
        loop = asyncio.get_running_loop()
        self._ends: dict[int, asyncio.Future[Source | None]] = {
            page: loop.create_future() for page in range(1, pages)
        }

    def wanted(self, page: int) -> bool:
        """Whether the page after ``page`` may still ask how it ends."""
        return page in self._ends

    def ends(self, page: int, source: Source | None) -> None:
        """Note how ``page`` ends."""
        end = self._ends.get(page)
        if end is not None and not end.done():
            end.set_result(source)
        elif source is not None:  # The next page has already said no.
            source.forget()

    def drop(self, page: int) -> None:
        """The page after ``page`` does not go on from it."""
        end = self._ends.pop(page, None)
        if end is not None and end.done() and (source := end.result()) is not None:
            source.forget()

    async def before(self, page: int) -> Source | None:
        """How the page before ``page`` ends, once it is cut up."""
        end = self._ends.get(page - 1)
        if end is None:
            return None
        source = await end
        del self._ends[page - 1]
        return source
