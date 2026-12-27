"""Whether there is **ink** to read on a page image, or in a box of it.

The pipeline asks only where something came back with nothing: a region whose
answer was empty, and a page on which layout detection found no region. What
counts is a mark the size of writing that stands out from the paper around it.
Paper, grain, a faint background, a shadow, specks of dirt, ruled lines, the
black edge a scanner leaves, a punched hole and a round blot do not count. It is a guard
against a silent loss and not a detector of text: a photograph or a drawing
counts too.

The page image is looked at in grey at about 100 DPI. Dark marks and light
ones are found apart, so that a bar and the white words on it do not become one
solid mark. ``PageInk`` keeps one bit a pixel of each, so that a box can still be
asked about once the page image is gone.
"""

from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Self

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
# not writing.
_STROKE = 13
_RADIUS = 8
_NOT_PAPER = 235

# A mark smaller than this is dirt: under 4 high, 2 wide or 8 pixels in all.
_MIN_HEIGHT, _MIN_WIDTH, _MIN_AREA = 4, 2, 8

# A mark this long is a ruled line or a frame, not writing, if it is also thin
# (at most this many pixels wide on average), or sparse (covering this share of
# its box), or a solid bar.
_LINE_LENGTH = 32
_LINE_WIDTH = 3
_LINE_SHARE = 0.12
_BAR_ASPECT = 8
_SOLID = 0.8

# A solid round mark, no larger than 10 mm, is a punched hole or a blot: about as
# wide as it is tall, and with nothing in the corners of its box, where the
# strokes of most solid letters reach.
_BLOT_MOST = 40
_BLOT_ASPECT = 1.35
_BLOT_SHARE = 0.65

# Of a whole page, the share of each side that is left out: the edge of the
# sheet.
_MARGIN = 0.03


@dataclass(frozen=True, eq=False)
class PageInk:
    """The ink of one page image. Boxes are in the page image's pixels."""

    _bits: tuple[NDArray[np.uint8], ...] = field(repr=False)
    """The dark ink and the light, one bit a pixel."""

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
        dark = np.asarray(paper, dtype=np.int16) - values > _CONTRAST
        around = np.asarray(grey.filter(ImageFilter.BoxBlur(_RADIUS)))
        light = (values - _opened(values).astype(np.int16) > _CONTRAST) & (
            around < _NOT_PAPER
        )
        bits = tuple(np.packbits(mask, axis=1) for mask in (dark, light))
        return cls(bits, grey.size, factor)

    def on_page(self) -> bool:
        """Whether the page has ink, its edges aside."""
        width, height = self._size
        across, down = round(width * _MARGIN), round(height * _MARGIN)
        box = (across, down, width - across, height - down)
        return any(_holds_writing(mask, edges=True) for mask in self._masks(*box))

    def in_box(self, box: tuple[float, float, float, float]) -> bool:
        """Whether there is ink inside ``box``, ``(x0, y0, x1, y1)``."""
        width, height = self._size
        x0, y0, x1, y1 = (value / self._factor for value in box)
        inside = (
            max(int(x0), 0),
            max(int(y0), 0),
            min(int(np.ceil(x1)), width),
            min(int(np.ceil(y1)), height),
        )
        return any(_holds_writing(mask, edges=False) for mask in self._masks(*inside))

    def _masks(self, x0: int, y0: int, x1: int, y1: int) -> Iterator[NDArray[np.bool_]]:
        for bits in self._bits:
            rows = np.unpackbits(bits[y0:y1], axis=1, count=self._size[0])
            yield rows[:, x0:x1].astype(np.bool_)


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


def _holds_writing(mask: NDArray[np.bool_], *, edges: bool) -> bool:
    """Whether a mark of ``mask`` is writing. With ``edges``, a long mark that
    reaches the edge of the mask is the edge of the sheet, and is not."""
    height, width = mask.shape
    for left, top, right, bottom, area in _marks(mask):
        wide, high = right - left, bottom - top
        if high < _MIN_HEIGHT or wide < _MIN_WIDTH or area < _MIN_AREA:
            continue
        long, short = max(wide, high), min(wide, high)
        share = area / (wide * high)
        if long >= _LINE_LENGTH:
            if area / long <= _LINE_WIDTH or share <= _LINE_SHARE:
                continue
            if long >= _BAR_ASPECT * short and share >= _SOLID:
                continue
            if edges and (left == 0 or top == 0 or right == width or bottom == height):
                continue
        corners = mask[[top, top, bottom - 1, bottom - 1], [left, right - 1] * 2]
        squarish = short <= _BLOT_MOST and long <= _BLOT_ASPECT * short
        if squarish and share >= _BLOT_SHARE and not corners.any():
            continue
        return True
    return False


def _marks(mask: NDArray[np.bool_]) -> list[list[int]]:
    """The marks of ``mask``, each a set of pixels that touch, corners counting:
    ``[left, top, right, bottom, pixels]``."""
    # The runs of ink in each row, in row order: where each starts and ends.
    padded = np.zeros((mask.shape[0], mask.shape[1] + 2), dtype=np.int8)
    padded[:, 1:-1] = mask
    steps = np.diff(padded, axis=1)
    rows, starts = np.nonzero(steps == 1)
    _, ends = np.nonzero(steps == -1)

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

    marks: dict[int, list[int]] = {}
    for run, row in enumerate(lines):
        left, right = lefts[run], rights[run]
        mark = marks.setdefault(root(run), [left, row, right, row + 1, 0])
        mark[0] = min(mark[0], left)
        mark[2] = max(mark[2], right)
        mark[3] = row + 1
        mark[4] += right - left
    return list(marks.values())
