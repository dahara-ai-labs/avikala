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

from collections.abc import Callable, Iterator, Sequence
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

# How far inside a box ink that no region covers is still looked for: more than
# a letter of body text is high.
_BAND = 24

# An outline alone, such as the square that ends a proof, is no text even where
# something claims it. Its corners can be round, so its sides need less ink than
# an empty box's.
_OUTLINE_EDGE = 0.75

# A line of print that no region covers has at least this many letters side by
# side, so that two blots, holes or ends of a fold are not one.
_LINE_LETTERS = 3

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

    def print_outside(
        self,
        boxes: Sequence[tuple[float, float, float, float]],
        *,
        claimed: Sequence[tuple[float, float, float, float]] = (),
    ) -> list[tuple[float, float, float, float]]:
        """The box of each mark of print that lies less than half in ``boxes``,
        in page pixels: those of a line of print (a word run into one, or
        ``_LINE_LETTERS`` letters or more side by side), and any that could be a
        letter and lies mostly in a box of ``claimed``, where something else
        says that there is text. By the rule for a page otherwise."""
        width, height = self._size
        taken = [self._within(box) for box in boxes]
        covered = np.zeros((height, width), dtype=np.bool_)
        asked = np.ones((height, width), dtype=np.bool_)
        holes: list[tuple[int, int, int, int]] = []
        for x0, y0, x1, y1 in taken:
            covered[y0:y1, x0:x1] = True
            # Deep inside a box nothing is looked at. A letter that crosses its
            # edge is seen whole, and judged by where most of it is.
            hole = (x0 + _BAND, y0 + _BAND, x1 - _BAND, y1 - _BAND)
            if hole[2] > hole[0] and hole[3] > hole[1]:
                holes.append(hole)
                asked[hole[1] : hole[3], hole[0] : hole[2]] = False
        claims = [self._within(box) for box in claimed]
        across, down, _, _ = self._sheet()
        left: set[tuple[int, int, int, int]] = set()
        for mask, (letters, labels) in enumerate(self._letters(asked)):
            clear: list[_Mark] = []
            for mark in letters:
                x0, y0, x1, y1 = at = _at(mark, across, down)
                if not (
                    any(_touch(at, hole) for hole in holes)
                    or covered[y0:y1, x0:x1].mean() >= 0.5
                ):
                    clear.append(mark)
            words = {mark for mark in clear if _is_word(mark, labels)}
            long = (r for r in _rows(clear, labels) if len(r) >= _LINE_LETTERS)
            in_lines = words.union(*long)
            left.update(
                _at(mark, across, down)
                for mark in clear
                if mark in in_lines
                # Alone, only a whole mark of dark ink counts: not a piece of a
                # faint one that the strong ink leaves.
                or (
                    not mask
                    and _mostly_inside(at := _at(mark, across, down), claims)
                    and not _is_bar(mark)
                    and not _is_frame(_shape(mark, labels), _OUTLINE_EDGE)
                )
            )
        factor = self._factor
        return [
            (x0 * factor, y0 * factor, x1 * factor, y1 * factor)
            for x0, y0, x1, y1 in sorted(left)
        ]

    def extent(
        self,
        box: tuple[float, float, float, float],
        *,
        outside: Sequence[tuple[float, float, float, float]],
    ) -> tuple[float, float, float, float] | None:
        """The box, in page pixels, around the dark ink inside ``box`` and
        outside each box of ``outside``: every mark as large as small print,
        but no ruled line or solid bar. ``None`` where there is none."""
        inside = self._within(box)
        if not (inside[2] > inside[0] and inside[3] > inside[1]):
            return None
        x0, y0 = inside[:2]
        mask = _without_rules(self._unpacked(self._bits[0][0], *inside))
        for other in outside:
            left, top, right, bottom = self._within(other)
            mask[
                max(top - y0, 0) : max(bottom - y0, 0),
                max(left - x0, 0) : max(right - x0, 0),
            ] = False
        marks = [
            _at(mark, x0, y0)
            for mark in _marks(mask)[0]
            if _is_mark(mark, *_LEAST_IN_A_BOX[0])
        ]
        if not marks:
            return None
        lefts, tops, rights, bottoms = zip(*marks, strict=True)
        factor = self._factor
        return (
            min(lefts) * factor,
            min(tops) * factor,
            max(rights) * factor,
            max(bottoms) * factor,
        )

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


def _at(mark: "_Mark", across: int, down: int) -> tuple[int, int, int, int]:
    """The box of ``mark``, found in an image whose corner is at ``across`` and
    ``down``."""
    return (
        mark.left + across,
        mark.top + down,
        mark.right + across,
        mark.bottom + down,
    )


def _touch(one: tuple[int, int, int, int], other: tuple[int, int, int, int]) -> bool:
    return (
        one[0] <= other[2]
        and one[2] >= other[0]
        and one[1] <= other[3]
        and one[3] >= other[1]
    )


def _mostly_inside(
    box: tuple[int, int, int, int], others: Sequence[tuple[int, int, int, int]]
) -> bool:
    """Whether half of ``box`` or more lies inside one of ``others``."""
    x0, y0, x1, y1 = box
    return any(
        max(min(x1, right) - max(x0, left), 0) * max(min(y1, bottom) - max(y0, top), 0)
        >= 0.5 * (x1 - x0) * (y1 - y0)
        for left, top, right, bottom in others
    )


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
    return not (_is_bar(mark) or _is_small_or_thin(mark, height, area))


def _is_bar(mark: _Mark) -> bool:
    """Whether ``mark`` is a solid bar, such as the edge of a frame."""
    wide, high = mark.right - mark.left, mark.bottom - mark.top
    long, short = max(wide, high), min(wide, high)
    return (
        long >= _LINE_LENGTH
        and long >= _BAR_ASPECT * short
        and mark.area / (wide * high) >= _SOLID
    )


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


def _is_frame(shape: NDArray[np.bool_], least: float = _FRAME_EDGE) -> bool:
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
    return all(side.mean() >= least for side in sides) and not middle.any()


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
    return next(_pairs(letters, labels), None) is not None


def _pairs(
    letters: list[_Mark],
    labels: NDArray[np.int32],
    known: Callable[[_Mark, _Mark], bool] = lambda one, other: False,
) -> Iterator[tuple[_Mark, _Mark]]:
    """The two of ``letters`` that are side by side on a line, pair by pair,
    but for those ``known`` says are of no interest."""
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
                and not known(one, other)
                and _differ(one, other, labels)
            ):
                yield one, other


def _rows(letters: list[_Mark], labels: NDArray[np.int32]) -> list[set[_Mark]]:
    """The ``letters`` that are side by side, gathered into the rows they make
    up."""
    row_of: dict[_Mark, set[_Mark]] = {}

    def joined_already(one: _Mark, other: _Mark) -> bool:
        return one in row_of and other in row_of[one]

    for one, other in _pairs(letters, labels, joined_already):
        row = row_of.get(one) or {one}
        joined = row_of.get(other) or {other}
        row |= joined
        for mark in row:
            row_of[mark] = row
    return list({id(row): row for row in row_of.values()}.values())


def _without_rules(mask: NDArray[np.bool_]) -> NDArray[np.bool_]:
    """``mask`` without its long runs of ink, across and down."""
    left = mask.copy()
    # Across, then, turned, down.
    for ink, cleared in ((mask, left), (mask.T, left.T)):
        rows, starts, ends = _runs(ink)
        for run in np.nonzero(ends - starts >= _RULE_LENGTH)[0]:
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
    # Flat, which is several times as fast as by row and column.
    starts = np.flatnonzero(steps == 1)
    ends = np.flatnonzero(steps == -1)
    rows, starts = np.divmod(starts, steps.shape[1])
    return rows, starts, ends % steps.shape[1]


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
