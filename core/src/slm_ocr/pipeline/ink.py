"""Whether there is **ink** to read on a page image, or in a box of it.

The pipeline asks only where something came back with nothing, or where a picture
is not sent to the recogniser, and there are two questions, with a rule each.
Both are guards against a silent loss and not detectors of text
(``docs/pipeline.md`` says what each misses).

A box, a region whose answer was empty (``PageInk.in_box``): layout detection has
already found something there, so little ink is enough. Any mark as large as
small print counts, unless it is a ruled line.

A page on which layout detection found no region (``PageInk.on_page``): nothing
says there is anything on it, so it asks for evidence of print. Two marks of a
letter's size and shape side by side on a line count, or a word whose letters
have run into one, in ink dark enough. A single mark of another kind does not,
whatever it is, and nor do paper, grain, a faint background or show-through,
specks, holes, empty boxes, lines whole or broken, or what lies at the edge of
the sheet.

A picture that is not sent (``PageInk.in_picture``) is asked the second way: it
need hold no lettering, so any mark would be too little to go by.

The page image is looked at in grey at about 100 DPI. Dark marks and light ones
are found apart, so that a bar and the white words on it do not become one solid
mark. ``PageInk`` keeps the ink as bits, so that a box can still be asked about
once the page image is gone.
"""

from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field
from typing import NamedTuple, Self

import numpy as np
from numpy.typing import NDArray
from PIL import Image, ImageFilter

# The longer side of the image that is looked at, in pixels: about 100 DPI for a
# page. Sizes below are in these pixels.
_LONG_SIDE = 1100

# A pixel is dark ink if it is darker by more than this, of 255, than the paper
# around it. Faint backgrounds, shadows and most show-through differ by less.
_CONTRAST = 48

# The paper around a pixel is the lightest of the 4 x 4 blocks' means in the 5 x 5
# blocks around it, so about 20 pixels: wider than a stroke of writing.
_BLOCK, _BLOCKS = 4, 5

# A pixel is light ink, such as white writing on a dark bar, if it is lighter by
# more than the contrast than what is left when every light stroke narrower than
# this is taken away (a morphological opening), and the mean of the pixels around
# it is below _NOT_PAPER, so that white between specks of dirt on white paper is
# not writing. For a page with no region the ground must be darker, _DIM.
_STROKE = 13
_RADIUS = 8
_NOT_PAPER = 235
_DIM = 180

# A letter is at least this high and wide, in pixels, with this many of ink. In
# a box, where layout detection has found something, smaller dark print counts
# too; not smaller light marks, which crossing ruled lines leave.
_MIN_HEIGHT, _MIN_WIDTH, _MIN_AREA = 4, 2, 8
_LEAST_IN_A_BOX = ((3, 6), (_MIN_HEIGHT, _MIN_AREA))  # Dark ink, then light.

# A mark this long is a ruled line or a frame if it is also thin (at most this
# many pixels wide on average) or sparse (covering this share of its box). In a
# box it is also a line if it is a solid bar, this many times as long as wide.
_LINE_LENGTH = 32
_LINE_WIDTH = 3
_LINE_SHARE = 0.12
_BAR_ASPECT = 8

# What follows is asked of a page with no region alone.

# A mark counts only if some pixel of it differs by at least this much: print is
# darker than that, and show-through of the other side's print is not.
_STRONG = 100

# And a mark this long that covers only this much of its box is an arc or a
# corner, not a letter.
_ARC_LENGTH = 10
_ARC_SHARE = 0.24

# A mark this solid is a speck, a hole, a dash or a piece of a broken line: not
# one that stands upright, several times as high as wide, as a letter's stem.
_SOLID = 0.8
_STEM = 3

# A round mark this solid, no larger than 10 mm, is a dot, a punched hole or a
# blot: about as wide as it is tall, and with nothing in the corners of its box.
_BLOT_MOST = 40
_BLOT_ASPECT = 1.35
_BLOT_SHARE = 0.6

# An empty box to be ticked or written in: a mark at least this large, about as
# wide as it is tall, with ink along most of each side and none in the middle.
_FRAME_SIDE = 6
_FRAME_ASPECT = 1.6
_FRAME_EDGE = 0.85

# Two letters are side by side on a line if they overlap by this share of the
# lower one's height and by at most this share of the narrower one's width, if
# the gap between them is at most this many times the higher one's height, and if
# neither is more than this many times as high as the other. Two marks of one
# shape, or of one and its mirror image, are a pattern, such as a dashed line, a
# row of boxes or the two halves of a ring, and not two letters. One shape is
# one size, to a pixel or this share of it, and pixels that differ in no more
# than this share of the box.
_SAME_LINE = 0.5
_OVERLAP = 0.5
_GAP = 1.0
_HEIGHTS = 2
_SAME_SIZE = 0.07
_SAME_SHAPE = 0.15

# A ruled line is a run of ink at least this long, in a row or a column. It is
# taken away before the marks are, so that writing on it is left.
_RULE_LENGTH = 64

# For the lines of a page: a mark taller than this share of the page is no
# letter; marks this share of the page's width apart, or nearer, are of one line;
# and a line holds this much ink.
_TALLEST, _WORD_GAP, _LEAST_OF_A_LINE = 0.06, 0.006, 20

# The letters of a pair have at least this much ink between them.
_PRINT_AREA = 24

# Small or heavy print runs together into one mark: a word, at least this many
# times as wide as it is high, with this much ink, covering this share of its
# box, crossed by this many strokes in one row, and with no row ruled across it.
_WORD_ASPECT = 1.8
_WORD_AREA = 40
_WORD_SHARE = (0.2, 0.75)
_WORD_STROKES = 6
_WORD_RULED = 0.9
_WORD_HIGH = 60

# Of a whole page, the share of each side that is left out: the edge of the
# sheet.
_MARGIN = 0.03

# Round a box that is read, left out of a picture with it, so that the edges of
# its letters are not taken for letters of the picture.
_BESIDE = 4


@dataclass(frozen=True, eq=False)
class PageInk:
    """The ink of one page image. Boxes are in the page image's pixels."""

    _bits: tuple[tuple[NDArray[np.uint8], NDArray[np.uint8]], ...] = field(repr=False)
    """The dark ink and the light, each as two bit maps: what is ink, and what
    of it is strong."""

    _dim: NDArray[np.uint8] = field(repr=False)
    """A bit map of where the ground is dark enough for light ink to count on a
    page with no region."""

    _size: tuple[int, int]
    """The width and height of the image that was looked at."""

    _factor: int
    """The page image's pixels to one of those, along each side."""

    @classmethod
    def of(cls, image: Image.Image) -> Self:
        """The ink of ``image``."""
        factor = max(1, round(max(image.size) / _LONG_SIDE))
        grey = image.convert("L")
        if factor > 1:
            grey = grey.reduce(factor)
        darker, lighter, around = _against_the_paper(grey)
        bits = tuple(
            (
                np.packbits(difference > _CONTRAST, axis=1),
                np.packbits(difference >= _STRONG, axis=1),
            )
            for difference in (darker, lighter)
        )
        return cls(bits, np.packbits(around < _DIM, axis=1), grey.size, factor)

    def _within(
        self, box: tuple[float, float, float, float], grow: int = 0
    ) -> tuple[int, int, int, int]:
        """``box`` in the pixels of the image that was looked at, ``grow`` of
        them wider on every side, as far as the page goes."""
        width, height = self._size
        x0, y0, x1, y1 = (value / self._factor for value in box)
        return (
            max(int(x0) - grow, 0),
            max(int(y0) - grow, 0),
            min(int(np.ceil(x1)) + grow, width),
            min(int(np.ceil(y1)) + grow, height),
        )

    def in_box(self, box: tuple[float, float, float, float]) -> bool:
        """Whether there is a mark inside ``box``, ``(x0, y0, x1, y1)``."""
        inside = self._within(box)
        return any(
            _is_mark(mark, *least)
            for (ink, _), least in zip(self._bits, _LEAST_IN_A_BOX, strict=True)
            for mark in _marks(_without_rules(self._unpacked(ink, *inside)))[0]
        )

    def on_page(self) -> bool:
        """Whether there is print on the page, its edges aside."""
        width, height = self._size
        return self._print(np.ones((height, width), dtype=np.bool_))

    def in_picture(
        self,
        box: tuple[float, float, float, float],
        *,
        without: Sequence[tuple[float, float, float, float]] = (),
    ) -> bool:
        """Whether there is print inside ``box`` and outside each box of
        ``without``, by the rule for a page."""
        width, height = self._size
        asked = np.zeros((height, width), dtype=np.bool_)
        x0, y0, x1, y1 = self._within(box)
        asked[y0:y1, x0:x1] = True
        for other in without:
            x0, y0, x1, y1 = self._within(other, _BESIDE)
            asked[y0:y1, x0:x1] = False
        return self._print(asked)

    def unread_share(
        self,
        box: tuple[float, float, float, float],
        *,
        read: Sequence[tuple[float, float, float, float]],
    ) -> float:
        """How much of the print inside ``box``, by the pixels of its letters,
        lies outside each box of ``read``; 0 where there is none."""
        width, height = self._size
        asked = np.zeros((height, width), dtype=np.bool_)
        x0, y0, x1, y1 = self._within(box)
        asked[y0:y1, x0:x1] = True
        unread = np.ones((height, width), dtype=np.bool_)
        for other in read:
            x0, y0, x1, y1 = self._within(other, _BESIDE)
            unread[y0:y1, x0:x1] = False
        across, down, right, bottom = self._sheet()
        printed = np.zeros((bottom - down, right - across), dtype=np.bool_)
        for letters, labels in self._letters(asked):
            printed |= np.isin(labels, [mark.label for mark in letters])
        total = int(printed.sum())
        if not total:
            return 0.0
        return int((printed & unread[down:bottom, across:right]).sum()) / total

    def _print(self, asked: NDArray[np.bool_]) -> bool:
        """Whether there is print on the pixels of ``asked``."""
        return any(
            _side_by_side(letters, labels)
            or any(_is_word(mark, labels) for mark in letters)
            for letters, labels in self._letters(asked)
        )

    def _sheet(self) -> tuple[int, int, int, int]:
        """The page without the sheet's edges."""
        width, height = self._size
        across, down = round(width * _MARGIN), round(height * _MARGIN)
        return (across, down, width - across, height - down)

    def _letters(
        self, asked: NDArray[np.bool_]
    ) -> "Iterator[tuple[list[_Mark], NDArray[np.int32]]]":
        """The marks on the pixels of ``asked`` that could be letters, with the
        label map they are numbered in, for each mask they are looked for in.
        The sheet's edges are left out, and the maps are of what is left."""
        inside = self._sheet()
        asked = asked[inside[1] : inside[3], inside[0] : inside[2]]
        if not asked.any():
            return
        dim = self._unpacked(self._dim, *inside)
        for kind, (ink, strong) in enumerate(self._bits):
            masks = [self._unpacked(bits, *inside) for bits in (ink, strong)]
            if kind:  # The light ink.
                masks = [mask & dim for mask in masks]
            # The rules go first, while they are whole.
            ink_here, strong_here = (_without_rules(mask) & asked for mask in masks)
            # Of the strong ink by itself too, in which letters that fainter ink
            # joins are apart.
            for mask in (ink_here, strong_here):
                marks, labels = _marks(mask, strong_here)
                letters = [
                    mark
                    for mark in marks
                    # What reaches the margin is taken for part of the edge.
                    if not (
                        mark.left == 0
                        or mark.top == 0
                        or mark.right == inside[2] - inside[0]
                        or mark.bottom == inside[3] - inside[1]
                    )
                    and _is_letter(mark, labels)
                ]
                yield letters, labels

    def _unpacked(
        self, bits: NDArray[np.uint8], x0: int, y0: int, x1: int, y1: int
    ) -> NDArray[np.bool_]:
        rows = np.unpackbits(bits[y0:y1], axis=1, count=self._size[0])
        return rows[:, x0:x1].astype(np.bool_)


def _against_the_paper(
    grey: Image.Image,
) -> tuple[NDArray[np.int16], NDArray[np.int16], NDArray[np.uint8]]:
    """How much darker than the paper around it each pixel of ``grey`` is, how
    much lighter than the ground of a dark bar, and how light the ground is."""
    paper = (
        grey.reduce(_BLOCK)
        .filter(ImageFilter.MaxFilter(_BLOCKS))
        .resize(grey.size, Image.Resampling.BILINEAR)
    )
    values = np.asarray(grey, dtype=np.uint8)
    darker = np.asarray(paper, dtype=np.int16) - values
    around = np.asarray(grey.filter(ImageFilter.BoxBlur(_RADIUS)))
    lighter = values - _opened(values).astype(np.int16)
    lighter[around >= _NOT_PAPER] = 0
    return darker, lighter, around


def line_boxes(image: Image.Image) -> list[tuple[float, float, float, float]]:
    """The box of each line of ink on ``image``: marks side by side, taken
    together, at the image's full size. Where two lines touch, they are one.
    Rules, and marks too tall to be letters, are no line's."""
    grey = image.convert("L")
    width, height = grey.size
    darker, lighter, around = _against_the_paper(grey)
    ink = (darker > _CONTRAST) | ((lighter > _CONTRAST) & (around < _DIM))
    factor = max(1, round(max(grey.size) / _LONG_SIDE))
    ink = _without_rules(ink, _RULE_LENGTH * factor)
    marks, labels = _marks(ink)
    tall = [mark.label for mark in marks if mark.bottom - mark.top > _TALLEST * height]
    ink &= ~np.isin(labels, tall)
    # Letters and words of one line are joined, across wider gaps than between
    # lines.
    near = _spread(ink, max(8, round(_WORD_GAP * width)), axis=1)
    near = _spread(near, max(2, factor), axis=0)
    _, joined = _marks(near)
    rows, columns = np.nonzero(ink)
    of = joined[rows, columns]
    count = int(joined.max()) + 1
    area = np.bincount(of, minlength=count)
    edges: list[NDArray[np.int64]] = []
    for places, first in (
        (columns, True),
        (rows, True),
        (columns, False),
        (rows, False),
    ):
        edge = np.full(count, max(width, height) if first else 0, dtype=np.int64)
        (np.minimum if first else np.maximum).at(edge, of, places)
        edges.append(edge if first else edge + 1)
    # A letter's faint fringe lies just past what is taken for its ink.
    pad = factor + 1
    return [
        (
            float(max(x0 - pad, 0)),
            float(max(y0 - pad, 0)),
            float(min(x1 + pad, width)),
            float(min(y1 + pad, height)),
        )
        for x0, y0, x1, y1, ink_in in zip(*edges, area, strict=True)
        if ink_in >= _LEAST_OF_A_LINE
    ]


def _spread(mask: NDArray[np.bool_], reach: int, *, axis: int) -> NDArray[np.bool_]:
    """``mask`` with each pixel of ink spread ``reach`` pixels both ways along
    ``axis``."""
    length = mask.shape[axis]
    before = np.concatenate(
        [
            np.zeros_like(mask.take([0], axis=axis), dtype=np.int32),
            mask.cumsum(axis=axis, dtype=np.int32),
        ],
        axis=axis,
    )
    at = np.arange(length, dtype=np.intp)
    ends: NDArray[np.int32] = np.take(
        before, np.minimum(at + reach + 1, length), axis=axis
    )
    starts: NDArray[np.int32] = np.take(before, np.maximum(at - reach, 0), axis=axis)
    return (ends - starts) > 0


def _opened(values: NDArray[np.uint8]) -> NDArray[np.uint8]:
    """``values`` without the light strokes narrower than ``_STROKE``: the
    least of each square of that side, and then the most of those."""
    before = _STROKE // 2
    for pick in (np.minimum, np.maximum):
        # Down the columns, then, turned, along the rows.
        for _ in range(2):
            values = np.pad(values, ((before, before), (0, 0)), mode="edge")
            # Each step doubles the window, the last making up what is left.
            window = 1
            while window < _STROKE:
                step = min(window, _STROKE - window)
                values = pick(values[:-step], values[step:])
                window += step
            values = values.T
    return values


class _Mark(NamedTuple):
    """A set of ink pixels that touch, corners counting."""

    left: int
    top: int
    right: int
    bottom: int
    area: int
    strong: bool
    label: int
    """Its number in the label map of its mask."""


def _is_small_or_thin(
    mark: _Mark, height: int = _MIN_HEIGHT, area: int = _MIN_AREA
) -> bool:
    """Whether ``mark`` is under this height or area, or a line or a frame."""
    wide, high = mark.right - mark.left, mark.bottom - mark.top
    if high < height or wide < _MIN_WIDTH or mark.area < area:
        return True
    long = max(wide, high)
    return long >= _LINE_LENGTH and (
        mark.area / long <= _LINE_WIDTH or mark.area / (wide * high) <= _LINE_SHARE
    )


def _is_mark(mark: _Mark, height: int, area: int) -> bool:
    """Whether ``mark``, found in a box, is something to read."""
    wide, high = mark.right - mark.left, mark.bottom - mark.top
    long, short = max(wide, high), min(wide, high)
    bar = (
        long >= _LINE_LENGTH
        and long >= _BAR_ASPECT * short
        and mark.area / (wide * high) >= _SOLID
    )
    return not (bar or _is_small_or_thin(mark, height, area))


def _is_letter(mark: _Mark, labels: NDArray[np.int32]) -> bool:
    """Whether ``mark`` could be a letter, or letters run into one."""
    if not mark.strong or _is_small_or_thin(mark):
        return False
    wide, high = mark.right - mark.left, mark.bottom - mark.top
    long, short = max(wide, high), min(wide, high)
    share = mark.area / (wide * high)
    if long >= _ARC_LENGTH and share <= _ARC_SHARE:
        return False
    if share >= _SOLID and high < _STEM * wide:
        return False
    shape = _shape(mark, labels)
    if (
        short <= _BLOT_MOST
        and long <= _BLOT_ASPECT * short
        and share >= _BLOT_SHARE
        and not shape[[0, 0, -1, -1], [0, -1, 0, -1]].any()
    ):
        return False
    return not _is_frame(shape)


def _is_frame(shape: NDArray[np.bool_]) -> bool:
    """Whether the one mark in ``shape`` is the outline of an empty box."""
    high, wide = shape.shape
    if min(high, wide) < _FRAME_SIDE or max(high, wide) > _FRAME_ASPECT * min(
        high, wide
    ):
        return False
    edge = max(1, min(high, wide) // 6)
    sides = (
        shape[:edge].any(axis=0),
        shape[-edge:].any(axis=0),
        shape[:, :edge].any(axis=1),
        shape[:, -edge:].any(axis=1),
    )
    middle = shape[high // 3 : high - high // 3, wide // 3 : wide - wide // 3]
    return all(side.mean() >= _FRAME_EDGE for side in sides) and not middle.any()


def _is_word(mark: _Mark, labels: NDArray[np.int32]) -> bool:
    """Whether ``mark``, one that could be a letter, is letters run into one."""
    wide, high = mark.right - mark.left, mark.bottom - mark.top
    least, most = _WORD_SHARE
    if (
        high > _WORD_HIGH
        or wide < _WORD_ASPECT * high
        or mark.area < _WORD_AREA
        or not least <= mark.area / (wide * high) <= most
    ):
        return False
    shape = _shape(mark, labels)
    strokes = np.diff(shape.astype(np.int8), axis=1, prepend=0) == 1
    return bool(
        strokes.sum(axis=1).max() >= _WORD_STROKES
        and shape.mean(axis=1).max() < _WORD_RULED
    )


def _differ(one: _Mark, other: _Mark, labels: NDArray[np.int32]) -> bool:
    """Whether two marks are of two shapes."""
    wide, high = one.right - one.left, one.bottom - one.top
    other_wide, other_high = other.right - other.left, other.bottom - other.top
    for size, other_size in ((wide, other_wide), (high, other_high)):
        if abs(size - other_size) > max(1, round(_SAME_SIZE * max(size, other_size))):
            return True
    wide, high = min(wide, other_wide), min(high, other_high)
    first = _shape(one, labels)[:high, :wide]
    second = _shape(other, labels)[:high, :wide]
    return all(
        float((first != other_way).mean()) > _SAME_SHAPE
        for other_way in (second, second[:, ::-1])
    )


def _side_by_side(letters: list[_Mark], labels: NDArray[np.int32]) -> bool:
    """Whether two of ``letters`` are side by side on a line."""
    letters = sorted(letters, key=lambda mark: mark.top)
    for index, one in enumerate(letters):
        high = one.bottom - one.top
        for position in range(index + 1, len(letters)):
            other = letters[position]
            if other.top >= one.bottom:
                break  # This one and all after it are lower down.
            other_high = other.bottom - other.top
            overlap = min(one.bottom, other.bottom) - other.top
            across = min(one.right, other.right) - max(one.left, other.left)
            narrow = min(one.right - one.left, other.right - other.left)
            if (
                overlap >= _SAME_LINE * min(high, other_high)
                and across <= _OVERLAP * narrow
                and -across <= _GAP * max(high, other_high)
                and max(high, other_high) <= _HEIGHTS * min(high, other_high)
                and one.area + other.area >= _PRINT_AREA
                and _differ(one, other, labels)
            ):
                return True
    return False


def _without_rules(
    mask: NDArray[np.bool_], length: int = _RULE_LENGTH
) -> NDArray[np.bool_]:
    """``mask`` without its long runs of ink, across and down."""
    left = mask.copy()
    # Across, then, turned, down.
    for ink, cleared in ((mask, left), (mask.T, left.T)):
        rows, starts, ends = _runs(ink)
        for run in np.nonzero(ends - starts >= length)[0]:
            cleared[rows[run], starts[run] : ends[run]] = False
    return left


def _runs(
    mask: NDArray[np.bool_],
) -> tuple[NDArray[np.intp], NDArray[np.intp], NDArray[np.intp]]:
    """The runs of ink in each row, in row order: the row of each, where it
    starts and where it ends."""
    padded = np.zeros((mask.shape[0], mask.shape[1] + 2), dtype=np.int8)
    padded[:, 1:-1] = mask
    steps = np.diff(padded, axis=1)
    rows, starts = np.nonzero(steps == 1)
    _, ends = np.nonzero(steps == -1)
    return rows, starts, ends


def _marks(
    mask: NDArray[np.bool_], strong: NDArray[np.bool_] | None = None
) -> tuple[list[_Mark], NDArray[np.int32]]:
    """The marks of ``mask``, each strong if a pixel of it is in ``strong``, and
    the label of the mark each pixel is in, 0 for none. Without ``strong``, all
    are strong."""
    strong = mask if strong is None else strong
    rows, starts, ends = _runs(mask)

    # Union-find over the runs: each run joins the runs of the row above that
    # it touches.
    parents = list(range(len(rows)))

    def root(run: int) -> int:
        while parents[run] != run:
            parents[run] = run = parents[parents[run]]
        return run

    lines, lefts, rights = rows.tolist(), starts.tolist(), ends.tolist()
    above = 0
    for run, row in enumerate(lines):
        while above < run and (
            lines[above] < row - 1
            or (lines[above] == row - 1 and rights[above] < lefts[run])
        ):
            above += 1
        other = above
        while other < run and lines[other] == row - 1 and lefts[other] <= rights[run]:
            parents[root(other)] = root(run)
            other += 1

    # The strong pixels before each column of each row, to count a run's.
    before = np.zeros((mask.shape[0], mask.shape[1] + 1), dtype=np.int32)
    before[:, 1:] = strong.cumsum(axis=1, dtype=np.int32)
    has_strong = (before[rows, ends] > before[rows, starts]).tolist()

    labels = np.zeros(mask.shape, dtype=np.int32)
    marks: dict[int, list[int]] = {}
    for run, row in enumerate(lines):
        left, right = lefts[run], rights[run]
        number = root(run)
        labels[row, left:right] = number + 1
        mark = marks.setdefault(number, [left, row, right, row + 1, 0, 0])
        mark[0] = min(mark[0], left)
        mark[2] = max(mark[2], right)
        mark[3] = row + 1
        mark[4] += right - left
        mark[5] |= has_strong[run]
    found = [
        _Mark(left, top, right, bottom, area, bool(seen), number + 1)
        for number, (left, top, right, bottom, area, seen) in marks.items()
    ]
    return found, labels


def _shape(mark: _Mark, labels: NDArray[np.int32]) -> NDArray[np.bool_]:
    """The pixels of ``mark`` in its box, without those of other marks."""
    return labels[mark.top : mark.bottom, mark.left : mark.right] == mark.label
