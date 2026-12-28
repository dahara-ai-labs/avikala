"""**Layout detection**: finding and labelling the regions of a page.

``LayoutDetector`` is the interface, and ``postprocess`` what is kept of what it
returns. ``LayoutConfig.label_mappings`` says what each label of PP-DocLayoutV3
becomes, and ``LABEL_TABLE`` what it says unless told otherwise.

The order and thresholds of ``postprocess`` follow the layout post-processing of
the GLM-OCR SDK (Apache-2.0); see ``NOTICE``.
"""

import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from types import MappingProxyType
from typing import Protocol, Self

import numpy as np
from numpy.typing import NDArray
from pydantic import Field, field_validator

from slm_ocr.pipeline._model import ConfigModel
from slm_ocr.pipeline.documents import PageImage
from slm_ocr.pipeline.recognition import RecognitionKind
from slm_ocr.result import ElementType


class LabelMapping(ConfigModel):
    """What a region with one label becomes."""

    element_type: ElementType = Field(strict=False)

    kind: RecognitionKind | None = Field(strict=False)
    """What the region is read as; ``None`` if it is not sent to the
    recogniser. It has no default, so that no region goes unread by omission.

    The element of a region that is not sent is ``succeeded`` with empty
    ``text``. It claims nothing to read, whatever the region holds: the result
    has no way to say "not read". ``docs/pipeline.md`` says so."""

    @field_validator("kind")
    @classmethod
    def _not_a_whole_page(cls, kind: RecognitionKind | None) -> RecognitionKind | None:
        if kind is RecognitionKind.PAGE:
            raise ValueError("a region cannot be read as a page")
        return kind


def _text(element_type: ElementType) -> LabelMapping:
    return LabelMapping(element_type=element_type, kind=RecognitionKind.TEXT)


_FORMULA = LabelMapping(element_type=ElementType.FORMULA, kind=RecognitionKind.FORMULA)

LABEL_TABLE: Mapping[str, LabelMapping] = MappingProxyType(
    {
        "abstract": _text(ElementType.PARAGRAPH),
        "algorithm": _text(ElementType.CODE),
        "aside_text": _text(ElementType.OTHER),
        "chart": _text(ElementType.FIGURE),
        "content": _text(ElementType.OTHER),  # A table of contents.
        "display_formula": _FORMULA,
        "doc_title": _text(ElementType.TITLE),
        "figure_title": _text(ElementType.CAPTION),
        "footer": _text(ElementType.PAGE_FOOTER),
        "footer_image": _text(ElementType.PAGE_FOOTER),
        "footnote": _text(ElementType.FOOTNOTE),
        "formula_number": _text(ElementType.OTHER),
        "header": _text(ElementType.PAGE_HEADER),
        "header_image": _text(ElementType.PAGE_HEADER),
        "image": _text(ElementType.FIGURE),
        "inline_formula": _FORMULA,
        "number": _text(ElementType.PAGE_NUMBER),
        "paragraph_title": _text(ElementType.SECTION_HEADING),
        "reference": _text(ElementType.PARAGRAPH),
        "reference_content": _text(ElementType.PARAGRAPH),
        "seal": _text(ElementType.FIGURE),
        "table": LabelMapping(
            element_type=ElementType.TABLE, kind=RecognitionKind.TABLE
        ),
        "text": _text(ElementType.PARAGRAPH),
        "vertical_text": _text(ElementType.PARAGRAPH),
        "vision_footnote": _text(ElementType.FOOTNOTE),
    }
)


def _check_label(label: str) -> None:
    if label not in LABEL_TABLE:
        raise ValueError(f"{label!r} is not a layout label")


Box = tuple[float, float, float, float]


@dataclass(frozen=True, kw_only=True)
class Region:
    """An area of a page image, or the whole of it."""

    label: str | None
    """The layout model's label, a key of ``LABEL_TABLE`` and so of
    ``LayoutConfig.label_mappings``; ``None`` for what no layout detection
    labelled: a whole page, or the print that no region covers."""

    box: Box
    """``(x0, y0, x1, y1)`` in the page image's pixels, origin top left. As a
    detector returns it, it can reach past the page or be empty."""

    score: float | None
    """The detector's confidence in [0, 1]; ``None`` for a whole page."""

    order: int
    """The position in the page's reading order, lower first. No two regions of
    a page share one; positions need not be consecutive."""

    taken: tuple[Box, ...] = ()
    """The boxes of the regions that gave way to this picture and stick out of
    it, which it is cropped to hold as well."""

    @property
    def extent(self) -> Box:
        """The box that holds this one and all it has ``taken``."""
        boxes = (self.box, *self.taken)
        return (
            min(box[0] for box in boxes),
            min(box[1] for box in boxes),
            max(box[2] for box in boxes),
            max(box[3] for box in boxes),
        )

    def __post_init__(self) -> None:
        if self.label is not None:
            _check_label(self.label)

    @classmethod
    def whole_page(cls, page_image: PageImage) -> Self:
        width, height = page_image.image.size
        return cls(label=None, box=(0, 0, width, height), score=None, order=0)


class LayoutDetector(Protocol):
    """Finds the regions of a page image."""

    def detect(self, page_image: PageImage) -> Sequence[Region]:
        """The regions of ``page_image``, as the model sees them: thresholds and
        the removal of duplicate and nested boxes come after.

        It blocks, so the pipeline calls it in a worker thread, from more than
        one at a time when parses run concurrently.
        """
        ...


# A region that scores this much, though under its threshold, is taken to have
# something in it.
_LOW_SCORE = 0.1


class LayoutConfig(ConfigModel):
    """How layout detection runs, what is kept of what it finds, and what that
    becomes."""

    label_mappings: dict[str, LabelMapping] = Field(
        default_factory=lambda: dict(LABEL_TABLE)
    )
    """What each label becomes. A mapping given for a label takes the place of
    ``LABEL_TABLE``'s; every other label keeps the table's, so this always has
    all of them."""

    score_threshold: float = Field(default=0.3, ge=0, le=1)
    """A region that scores less is dropped."""

    rescue: bool = True
    """Whether a region of text dropped for its score is read after all where it
    holds print that no region that was kept covers (``rescued``)."""

    rescue_score: float = Field(default=_LOW_SCORE, ge=_LOW_SCORE, le=1)
    """A region that scores less than this is not read after all."""

    label_score_thresholds: dict[str, float] = Field(default_factory=dict[str, float])
    """Thresholds of their own for the labels named."""

    duplicate_iou_same_label: float = Field(default=0.6, ge=0, le=1)
    duplicate_iou_other_label: float = Field(default=0.98, ge=0, le=1)
    """Two boxes that overlap this much (intersection over union) are one."""

    reference_containment: float = Field(default=0.8, ge=0, le=1)
    """How much of a ``reference_content`` box lies inside a ``reference`` box
    for the latter to be dropped."""

    containment: float = Field(default=0.8, ge=0, le=1)
    """How much of a box lies inside a larger one for it to be dropped."""

    max_image_area_landscape: float = Field(default=0.82, ge=0, le=1)
    max_image_area_portrait: float = Field(default=0.93, ge=0, le=1)
    """An ``image`` box over more of the page than this is dropped when the page
    has other regions."""

    threads: int | None = Field(default=None, ge=1)
    """The threads layout detection uses; ``None`` leaves it to the runtime."""

    @field_validator("label_mappings")
    @classmethod
    def _over_the_table(
        cls, mappings: dict[str, LabelMapping]
    ) -> dict[str, LabelMapping]:
        for label in mappings:
            _check_label(label)
        return {**LABEL_TABLE, **mappings}

    @field_validator("label_score_thresholds")
    @classmethod
    def _labels_exist(cls, thresholds: dict[str, float]) -> dict[str, float]:
        for label, threshold in thresholds.items():
            _check_label(label)
            if not 0 <= threshold <= 1:
                raise ValueError(f"the threshold of {label!r} is not in [0, 1]")
        return thresholds


# Not dropped for lying inside another box: a picture, a chart or a seal is read
# apart from the text around it.
_FIGURES = frozenset({"image", "chart", "seal"})

_INLINE_FORMULA = "inline_formula"


def postprocess(
    regions: Sequence[Region],
    page_size: tuple[int, int],
    config: LayoutConfig,
    *,
    unsent: frozenset[str] = frozenset(),
) -> list[Region]:
    """What is read of the ``regions`` a detector found on a page image of
    ``page_size`` pixels, width first, in reading order.

    In turn: regions scoring under their threshold are dropped; boxes are clamped
    to the page, and those with no area on it dropped; of two boxes that are one,
    the higher score is kept; a ``reference`` list whose entries were found is
    dropped; an ``image`` as large as the page is dropped if anything else is
    there; and a box lying inside another is dropped, as is an inline formula
    lying inside any other region.

    ``unsent`` holds the labels of the regions that are not sent to the
    recogniser. A region gives way to another only if that one is sent, as what
    lies in it is then read with it: an unsent one takes nothing with it, and it
    is the one of two boxes that are one to be dropped. Nor is an unsent
    ``image`` dropped for its size, since it swallows nothing.
    """
    width, height = page_size
    found = [region for region in regions if _scores_enough(region, config)]
    found = [
        clamped
        for region in found
        if (clamped := _clamped(region, width, height)) is not None
    ]
    found = _without_duplicates(found, config, unsent)
    found = _without_listed_references(found, config.reference_containment, unsent)
    found = _without_page_sized_images(found, width, height, config, unsent)
    kept = _without_contained(found, config.containment, unsent)
    kept = _with_what_pictures_took(found, kept, config.containment, unsent)
    return sorted(kept, key=lambda region: region.order)


# The labels of what need hold no text.
_NOT_TEXT = _FIGURES | {"header_image", "footer_image"}

# The labels of what is short by nature: an answer of one or two characters is
# the whole of it, so none can be told from a blot's.
_SHORT_BY_NATURE = frozenset({"number", "formula_number"})


def low_scored(
    found: Sequence[Region],
    page_size: tuple[int, int],
    config: LayoutConfig,
    *,
    unsent: frozenset[str] = frozenset(),
) -> list[Region]:
    """The regions of text among ``found``, all a detector returned, that are
    dropped for their score and scored ``_LOW_SCORE`` or more, their boxes on
    the page, the better score first."""
    low = (
        region
        for region in found
        if region.label not in _NOT_TEXT | _SHORT_BY_NATURE
        and region.label not in unsent
        and _score(region) >= _LOW_SCORE
        and not _scores_enough(region, config)
    )
    return sorted(
        (c for region in low if (c := _clamped(region, *page_size)) is not None),
        key=lambda region: (-_score(region), region.order),
    )


# A kept box covers a side of another if it spans this much of that side.
_SPANS = 0.8

# The page pixels left round the print of a box that is taken back.
_AROUND_PRINT = 8

# Two boxes are apart if they share no more than this of the smaller one.
_APART = 0.2

# The ink is looked at again for dropped boxes that come to this many times the
# page: each look takes as long as its box is large, and they can lie over one
# another.
_MOST_LOOKED_AT = 5.0


def rescued(
    low: Sequence[Region],
    kept: Sequence[Box],
    printed: Sequence[Box],
    least: float,
    extent: Callable[[Box], Box | None],
    page_size: tuple[int, int],
) -> tuple[list[Region], list[Box]]:
    """The regions of ``low``, as ``low_scored`` gives them, that are read after
    all: each scored ``least`` or more, holds some of ``printed``, the boxes of
    the print that lies clear of the ``kept`` regions, and lies apart from them
    and from the others taken, the better score first. What a kept region covers
    of one of its sides is cut off it first, and what is left is drawn in to the
    ink that ``extent`` finds in it, outside the kept regions. A rest of a cut
    box that is lower than its print is not taken: a part of a line cannot be
    read. Boxes are looked at until they come to ``_MOST_LOOKED_AT`` times the
    page. With the regions taken come the boxes of ``printed`` they do not
    hold."""
    taken: list[Region] = []
    # As arrays, a dense page having thousands, asked for each of the boxes.
    marks = np.asarray(printed, dtype=float).reshape(-1, 4)
    free = np.ones(len(marks), dtype=bool)
    to_look_at = _MOST_LOOKED_AT * page_size[0] * page_size[1]
    for candidate in low:
        if _score(candidate) < least:
            continue
        rest = _cut_to_uncovered(candidate, kept)
        if rest is None or area(rest.box) > to_look_at:
            continue
        held = marks[free & _held(rest.box, marks)]
        if not len(held):
            continue
        to_look_at -= area(rest.box)
        ink = extent(rest.box)
        if ink is None:
            continue
        line = float((held[:, 3] - held[:, 1]).max())
        region = _drawn_in(rest, ink, line if rest.box != candidate.box else 0)
        if region is None:
            continue
        if all(_apart(region.box, box) for box in (*kept, *(t.box for t in taken))):
            taken.append(region)
            free &= ~_held(region.box, marks)
    return taken, [
        mark for mark, kept_free in zip(printed, free, strict=True) if kept_free
    ]


def _cut_to_uncovered(region: Region, kept: Sequence[Box]) -> Region | None:
    """``region`` without what ``kept`` boxes cover of a whole side of it, or
    ``None`` if nothing is left. A box that covers a corner or the middle of it
    cuts nothing."""
    x0, y0, x1, y1 = region.box
    for left, top, right, bottom in kept:
        across = min(x1, right) - max(x0, left)
        down = min(y1, bottom) - max(y0, top)
        if across <= 0 or down <= 0:
            continue
        if across >= _SPANS * (x1 - x0):
            if top <= y0:
                y0 = bottom
            elif bottom >= y1:
                y1 = top
        elif down >= _SPANS * (y1 - y0):
            if left <= x0:
                x0 = right
            elif right >= x1:
                x1 = left
        if not (x1 > x0 and y1 > y0):
            return None
    return replace(region, box=(x0, y0, x1, y1))


def _drawn_in(region: Region, ink: Box, least: float) -> Region | None:
    """``region`` drawn in to ``ink``, with a little round it; ``None`` if it is
    then lower than ``least``."""
    x0, y0, x1, y1 = ink
    left, top, right, bottom = region.box
    box = (
        max(left, x0 - _AROUND_PRINT),
        max(top, y0 - _AROUND_PRINT),
        min(right, x1 + _AROUND_PRINT),
        min(bottom, y1 + _AROUND_PRINT),
    )
    if not (box[2] > box[0] and box[3] - box[1] >= max(least, 1)):
        return None
    return replace(region, box=box)


def _held(box: Box, marks: NDArray[np.float64]) -> NDArray[np.bool_]:
    """Which of ``marks``, boxes of print, one to a row, ``box`` holds: most of
    each is inside."""
    x0, y0, x1, y1 = marks.T
    across = np.minimum(x1, box[2]) - np.maximum(x0, box[0])
    down = np.minimum(y1, box[3]) - np.maximum(y0, box[1])
    return across.clip(0) * down.clip(0) >= 0.5 * (x1 - x0) * (y1 - y0)


def _apart(first: Box, second: Box) -> bool:
    return _intersection(first, second) <= _APART * min(area(first), area(second))


# Print that stands together: across a line, a gap of this many times the height
# of its letters, and from line to line this many.
_GAP_ACROSS, _GAP_DOWN = 3.0, 1.5

# The most groups of print a page is told apart into.
_MOST_BLOCKS = 8


def blocks(marks: Sequence[Box]) -> tuple[list[Box], bool]:
    """The box around each group of ``marks``, boxes of print, that stand
    together, from the top of the page down. Where there are more than
    ``_MOST_BLOCKS`` groups it is one box around them all, and ``True``."""
    groups: list[tuple[Box, float]] = []  # Its box and the height of its print.
    for mark in sorted(marks, key=lambda box: (box[1], box[0])):
        box, high = mark, mark[3] - mark[1]
        # What it joins can bring it near to another.
        while near := [g for g in groups if _together(g, (box, high))]:
            for group in near:
                groups.remove(group)
                box, high = _around((box, group[0])), max(high, group[1])
        groups.append((box, high))
    found = [box for box, _ in groups]
    if len(found) > _MOST_BLOCKS:
        return [_around(found)], True
    return sorted(found, key=lambda box: (box[1], box[0])), False


def _together(one: tuple[Box, float], other: tuple[Box, float]) -> bool:
    (a, a_high), (b, b_high) = one, other
    high = max(a_high, b_high)
    return (
        max(a[0], b[0]) - min(a[2], b[2]) <= _GAP_ACROSS * high
        and max(a[1], b[1]) - min(a[3], b[3]) <= _GAP_DOWN * high
    )


def _around(boxes: Sequence[Box]) -> Box:
    x0, y0, x1, y1 = zip(*boxes, strict=True)
    return (min(x0), min(y0), max(x1), max(y1))


def _score(region: Region) -> float:
    return 1.0 if region.score is None else region.score


def _scores_enough(region: Region, config: LayoutConfig) -> bool:
    threshold = config.label_score_thresholds.get(
        region.label or "", config.score_threshold
    )
    return _score(region) >= threshold


def _clamped(region: Region, width: int, height: int) -> Region | None:
    """``region`` with its box on the page, or ``None`` if none of it is."""
    if not all(map(math.isfinite, region.box)):
        return None
    x0, y0, x1, y1 = region.box
    box = (max(x0, 0), max(y0, 0), min(x1, width), min(y1, height))
    if not (box[2] > box[0] and box[3] > box[1]):
        return None
    return replace(region, box=box)


def area(box: Box) -> float:
    return (box[2] - box[0]) * (box[3] - box[1])


def _intersection(first: Box, second: Box) -> float:
    width = min(first[2], second[2]) - max(first[0], second[0])
    height = min(first[3], second[3]) - max(first[1], second[1])
    return max(width, 0) * max(height, 0)


def _iou(first: Box, second: Box) -> float:
    """The intersection of two boxes over their union."""
    shared = _intersection(first, second)
    return shared / (area(first) + area(second) - shared)


def inside(inner: Box, outer: Box) -> float:
    """How much of ``inner`` lies inside ``outer``."""
    return _intersection(inner, outer) / area(inner)


def _without_duplicates(
    regions: list[Region], config: LayoutConfig, unsent: frozenset[str]
) -> list[Region]:
    kept: list[Region] = []
    for region in sorted(
        regions, key=lambda r: (r.label in unsent, -_score(r), r.order)
    ):
        if not any(
            _iou(region.box, other.box)
            >= (
                config.duplicate_iou_same_label
                if region.label == other.label
                else config.duplicate_iou_other_label
            )
            for other in kept
        ):
            kept.append(region)
    return kept


def _without_listed_references(
    regions: list[Region], containment: float, unsent: frozenset[str]
) -> list[Region]:
    """``regions`` without the ``reference`` boxes that hold an entry found on
    its own, so that the list is not read twice."""
    entries = [
        r for r in regions if r.label == "reference_content" and r.label not in unsent
    ]
    return [
        region
        for region in regions
        if region.label != "reference"
        or not any(inside(entry.box, region.box) >= containment for entry in entries)
    ]


def _without_page_sized_images(
    regions: list[Region],
    width: int,
    height: int,
    config: LayoutConfig,
    unsent: frozenset[str],
) -> list[Region]:
    """``regions`` without an ``image`` over nearly all of the page, which would
    swallow the rest; kept if there is nothing else."""
    limit = (
        config.max_image_area_landscape
        if width > height
        else config.max_image_area_portrait
    ) * (width * height)
    others = [
        r
        for r in regions
        if r.label != "image" or r.label in unsent or area(r.box) <= limit
    ]
    return others or regions


def _without_contained(
    regions: list[Region], containment: float, unsent: frozenset[str]
) -> list[Region]:
    """``regions`` without the boxes that lie inside another, and without the
    inline formulas that are read with a region around them."""
    given_way: list[Region] = []
    while True:
        kept = _outermost(
            [r for r in regions if r not in given_way], containment, unsent
        )
        # An inline formula inside another region that stays is read with it.
        others = [
            r for r in kept if r.label != _INLINE_FORMULA and r.label not in unsent
        ]
        within = [
            region
            for region in kept
            if region.label == _INLINE_FORMULA
            and any(inside(region.box, other.box) >= containment for other in others)
        ]
        if not within:
            return kept
        # It takes nothing with it, so what was dropped for it is judged again.
        given_way += within


def _with_what_pictures_took(
    found: list[Region],
    kept: list[Region],
    containment: float,
    unsent: frozenset[str],
) -> list[Region]:
    """``kept`` with each picture that is sent grown to hold what gave way to it,
    and with what it cannot grow to hold put back."""
    given_way = [r for r in found if r not in kept and r.label not in unsent]
    result: list[Region] = []
    put_back: list[Region] = []
    for region in kept:
        if region.label in _FIGURES and region.label not in unsent:
            region, left_out = grown_to_hold(
                region,
                [r for r in given_way if inside(r.box, region.box) >= containment],
                [
                    other
                    for other in (*kept, *put_back)
                    if other is not region and other.label not in unsent
                ],
                containment,
            )
            put_back += left_out
        result.append(region)
    return result + put_back


def grown_to_hold(
    picture: Region,
    given_way: Sequence[Region],
    read: Sequence[Region],
    containment: float,
) -> tuple[Region, list[Region]]:
    """``picture`` with what gave way to it and sticks out of it ``taken``, and
    those it cannot take, which are to be read on their own after all.

    ``read`` are the regions that are read on their own. The picture grows to the
    smallest rectangle around it and what it takes, only where the part added to
    it reaches into none of them, nor into one it has had to leave out.
    """
    sticking = _outermost(
        [
            region
            for region in given_way
            if inside(region.box, picture.box) < 1
            # One that a text region holds is read with that.
            and not any(
                other.label not in _FIGURES
                and inside(region.box, other.box) >= containment
                for other in read
            )
        ],
        containment,
        frozenset(),
    )
    left_out: list[Region] = []
    while True:
        extent = picture.box
        taken: list[Box] = []
        before = len(left_out)
        for region in sorted(sticking, key=lambda r: r.order):
            if region in left_out:
                continue
            x0, y0, x1, y1 = region.box
            grown = (
                min(extent[0], x0),
                min(extent[1], y0),
                max(extent[2], x1),
                max(extent[3], y1),
            )
            if any(
                _intersection(other.box, grown) > _intersection(other.box, picture.box)
                for other in (*read, *left_out)
            ):
                left_out.append(region)
            else:
                extent = grown
                taken.append(region.box)
        # One left out late may lie where an earlier one made the picture grow.
        if len(left_out) == before:
            return replace(picture, taken=tuple(taken)), left_out


def _outermost(
    regions: list[Region], containment: float, unsent: frozenset[str]
) -> list[Region]:
    """``regions`` without those that lie inside another that is kept."""
    # Larger boxes first, so that a box is only dropped for one that is kept.
    kept: list[Region] = []
    for region in sorted(
        regions,
        key=lambda r: (-area(r.box), r.label == _INLINE_FORMULA, -_score(r), r.order),
    ):
        if region.label in _FIGURES or not any(
            other.label not in unsent and _covers(other, region, containment)
            for other in kept
        ):
            kept.append(region)
    return kept


def _covers(other: Region, region: Region, containment: float) -> bool:
    """Whether ``region`` is dropped for ``other``, a box at least as large."""
    if inside(region.box, other.box) < containment:
        return False
    # Where each holds the other, it is the inline formula that gives way.
    return not (
        other.label == _INLINE_FORMULA
        and region.label != _INLINE_FORMULA
        and inside(other.box, region.box) >= containment
    )
