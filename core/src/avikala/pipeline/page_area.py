"""How much of a page boxes cover: the area of their union, exactly.

A sweep from left to right over the boxes' sides, with a tree over the heights
at which they start and end that says how much of the line is covered. It takes
time that grows little faster than the number of boxes.
"""

from collections.abc import Iterable

Box = tuple[float, float, float, float]
"""``(x0, y0, x1, y1)`` as fractions of the page, as an element's."""


def covered_share(boxes: Iterable[Box]) -> float:
    """The share of a page that ``boxes`` cover, from 0 to 1. A box is cut to
    the page, and one of no area covers nothing."""
    cut = [
        (max(x0, 0.0), max(y0, 0.0), min(x1, 1.0), min(y1, 1.0))
        for x0, y0, x1, y1 in boxes
    ]
    cut = [box for box in cut if box[0] < box[2] and box[1] < box[3]]
    if not cut:
        return 0.0
    heights = sorted({y for box in cut for y in (box[1], box[3])})
    place = {y: at for at, y in enumerate(heights)}
    sides = sorted(
        (x, change, place[y0], place[y1])
        for x0, y0, x1, y1 in cut
        for x, change in ((x0, 1), (x1, -1))
    )
    tree = _Heights(heights)
    area = 0.0
    before = sides[0][0]
    for x, change, low, high in sides:
        area += tree.covered * (x - before)
        tree.add(low, high, change)
        before = x
    return area


class _Heights:
    """How much of the line from the lowest height to the highest is covered."""

    def __init__(self, heights: list[float]) -> None:
        self._heights = heights
        size = 4 * len(heights)
        self._boxes = [0] * size  # That cover all of a node's span.
        self._covered = [0.0] * size

    @property
    def covered(self) -> float:
        return self._covered[1]

    def add(self, low: int, high: int, change: int) -> None:
        """Count one box more or one fewer from height ``low`` to ``high``."""
        self._add(1, 0, len(self._heights) - 1, low, high, change)

    def _add(
        self, node: int, first: int, last: int, low: int, high: int, change: int
    ) -> None:
        if high <= first or last <= low:
            return
        leaf = last - first == 1
        if low <= first and last <= high:
            self._boxes[node] += change
        else:
            middle = (first + last) // 2
            self._add(2 * node, first, middle, low, high, change)
            self._add(2 * node + 1, middle, last, low, high, change)
        if self._boxes[node]:
            self._covered[node] = self._heights[last] - self._heights[first]
        elif leaf:
            self._covered[node] = 0.0
        else:
            self._covered[node] = self._covered[2 * node] + self._covered[2 * node + 1]
