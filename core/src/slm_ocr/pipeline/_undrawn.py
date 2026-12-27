"""The text of a PDF page that PDFium could not draw, for want of a font.

A font that the PDF does not embed is drawn from a substitute, and where PDFium
has none, from nothing: the text is in the file and not on the page image. PDFium
has Latin and symbol fonts of its own. For most other scripts it needs one of the
system's, and an image with no fonts has none.

A character counts only if all of this holds. PDFium's measure of its glyph has
no thickness. Nothing is painted where it should be when its text object is
rendered; the first alone is not enough, as a glyph that a fallback font paints
can measure nothing too. And it would have been seen: its text is not clipped
away, not under paint laid over it later, such as the picture of a scanned page,
and not of the colour of what is under it.

A glyph set on its own, as many PDFs set Chinese and Japanese, has no size at
all, and PDFium's text page leaves it out. Such glyphs of a full-width font count
where several follow one another a character apart. Read with its line stroked,
such a character has a width, so a space or another character that draws nothing
is left out of the count.

Not noticed: a character that is drawn, but wrongly, from a substitute that
takes its number for another glyph's; fewer glyphs set on their own, or set
closer; and missing characters in a line that stands on end and is partly drawn.

``count_text`` is what triage asks: the characters of the text layer, and no
more. ``undrawn_text`` is what rendering asks: where characters may be missing,
and, by painting, which of them are. The text page is loaded for the second only
where a page has text in a font that is not embedded. The work is bounded: past
a limit on the page's objects, characters or renders, or on time, the page is not
judged, and that is said instead.
"""

# pypdfium2 ships no types for its raw bindings, nor for much of its helpers.
# pyright: reportMissingTypeStubs=false, reportUnknownMemberType=false
# pyright: reportUnknownArgumentType=false, reportUnknownVariableType=false

import ctypes
import math
import time
import unicodedata
from collections import Counter, defaultdict
from collections.abc import Collection, Iterable, Iterator
from dataclasses import dataclass, replace
from functools import partial
from typing import Any, NamedTuple, cast

import numpy as np
import pypdfium2 as pdfium
import pypdfium2.raw as pdfium_raw
from numpy.typing import NDArray

from slm_ocr.pipeline._content import Content, Counted

# A measure this small, of the size of the text, is none.
_NONE = 0.01

# A glyph this wide and high, in points, has a shape, whatever its size.
_SHAPED = 0.5

# The resolution the text is painted at to see what is there, in pixels a point:
# 144 DPI.
_SCALE = 2.0

# The limits, past which a page is not judged: its objects, those inside forms
# counted; those of them that are text; its characters; how often paint over or
# under its text is rendered; and the time it takes, in seconds.
_MOST_OBJECTS = 500_000
_MOST_TEXT_OBJECTS = 15_000
_MOST_CHARACTERS = 4_000_000
_MOST_RENDERS = 64
_MOST_SECONDS = 4.0
# And of that, for measuring what a page is drawn from. Reading and painting
# share the whole.
_MOST_COUNTING_SECONDS = 2.0

# The clock is read once in this many objects as they are listed.
_EVERY = 1024

# Forms inside forms are followed this deep, as pypdfium2 does.
_DEPTH = 15

# Text is under other paint, or cut by a clip path, if this much of its box is.
_MOSTLY = 0.5

# Paint hides what is under it where it comes out the same, to this much of 255,
# over a white sheet and over a black one. Paint that lets something through, by
# being see-through or by its blend mode, as a highlight's, does not.
_SAME = 5

# Glyphs set on their own are a line of text where this many follow one another,
# each between these many times the height of the type from the one before, and
# no more than the third to the side of the line.
_RUN = 3
_PITCH = (0.8, 1.5)
_ASIDE = 0.2
# And nothing must be painted this near such a glyph, of the height of its type.
_NEAR = 0.4
# Such glyphs count in fonts of full width alone, as Chinese and Japanese fonts
# are: the space of a Latin font, on its own, has no size either. Full width is
# at least this much of the height, for the glyph of this number.
_FULL_WIDTH = 0.8
_PROBE = 0x4E00

# The most pixels of a side of a box that are looked at for the colour under it.
_SAMPLE = 64

# Text can be seen if its colour, as opaque as it is, differs by this much, of
# 255, from what is under it: the contrast that makes ink (``ink``).
_CONTRAST = 48

_WHITE, _CLEAR = (255, 255, 255, 255), (0, 0, 0, 0)

# What is rendered on: an object put under all paint, if any, and the colour the
# bitmap is filled with.
type _Sheet = tuple[_Handle | None, tuple[int, int, int, int]]

# Characters that show nothing of their own, beside spaces, controls and marks:
# the blank Braille pattern and the Hangul fillers.
_BLANK = frozenset("\u2800\u115f\u1160\u3164\uffa0")

_UNSEEN_MODES = frozenset(
    {pdfium_raw.FPDF_TEXTRENDERMODE_INVISIBLE, pdfium_raw.FPDF_TEXTRENDERMODE_CLIP}
)
_STROKE_MODES = frozenset(
    {
        pdfium_raw.FPDF_TEXTRENDERMODE_STROKE,
        pdfium_raw.FPDF_TEXTRENDERMODE_STROKE_CLIP,
    }
)
_BOTH_MODES = frozenset(
    {
        pdfium_raw.FPDF_TEXTRENDERMODE_FILL_STROKE,
        pdfium_raw.FPDF_TEXTRENDERMODE_FILL_STROKE_CLIP,
    }
)

# What can be painted over or under text: not other text, and not a form, whose
# objects count each on their own.
_PAINT = frozenset(
    {
        pdfium_raw.FPDF_PAGEOBJ_PATH,
        pdfium_raw.FPDF_PAGEOBJ_IMAGE,
        pdfium_raw.FPDF_PAGEOBJ_SHADING,
    }
)

type _Point = tuple[float, float]

# ``(x0, y0, x1, y1)`` in the page's coordinates.
type _Box = tuple[float, float, float, float]

# A page object, as PDFium hands it out.
type _Handle = Any


@dataclass(frozen=True, kw_only=True)
class UndrawnText:
    """Text of a page that is not on its page image, or a page that holds too
    much to tell."""

    box: tuple[float, float, float, float]
    """Around all of it: ``(x0, y0, x1, y1)`` as fractions of the page as
    displayed, origin top left. The whole page if it was not judged."""

    characters: int

    checked: bool = True
    """``False`` if the page was not judged."""

    document: bool = False
    """That no page of the document could be judged, which one page says."""


class _TooMuch(Exception):  # noqa: N818 - not an error: the page is not judged
    pass


class _Object(NamedTuple):
    handle: _Handle
    type: int
    forms: tuple[_Handle, ...]
    """The forms around it, from the nearest one out."""


class _Cell(NamedTuple):
    """Where characters that measure nothing should be painted."""

    owner: int
    """The index of their text object among the page's objects."""

    box: _Box

    characters: int


class _Walk(NamedTuple):
    suspects: dict[int, _Object]
    """The text objects that may be missing from the image, each under its place
    in the order that ``_objects`` lists."""

    texts: int
    """How many text objects there are."""

    counted: Counted


class _Clock:
    def __init__(self, seconds: float | None = None) -> None:
        seconds = _MOST_SECONDS if seconds is None else seconds
        self._until = time.monotonic() + seconds

    def allow(self, seconds: float) -> None:
        """Give this much more time, for work that is not the page's own."""
        self._until += seconds

    def check(self) -> None:
        if time.monotonic() >= self._until:
            raise _TooMuch

    def over[Item](self, items: Iterable[Item]) -> Iterator[Item]:
        """``items``, with the time checked before each."""
        for item in items:
            self.check()
            yield item


def count_text(page: pdfium.PdfPage, index: int, content: Content) -> int | None:
    """The characters in the text layer of ``page``, the one at ``index`` of its
    document, of which ``content`` is; ``None`` if the page holds too much for
    its text to be loaded. The caller holds PDFium's lock. PDFium can raise
    ``PdfiumError``."""
    clock = _Clock()
    try:
        _, texts, counted = _suspects(page, clock)
        if texts > _MOST_TEXT_OBJECTS or (
            texts and not _loadable(page, index, content, counted, clock)
        ):
            return None
        textpage = page.get_textpage()
        try:
            return textpage.count_chars()
        finally:
            textpage.close()
    except _TooMuch:
        return None


def undrawn_text(
    page: pdfium.PdfPage, index: int, scale: float, content: Content
) -> UndrawnText | None:
    """The undrawn text of ``page``, or ``None``; ``index`` and ``content`` are
    as for ``count_text``. ``scale`` is the largest the page may be painted at.
    The caller holds PDFium's lock. The page is left changed, so it must not be
    rendered after."""
    whole = (0.0, 0.0, 1.0, 1.0)
    unchecked = UndrawnText(box=whole, characters=0, checked=False)
    clock = _Clock()
    try:
        suspects, texts, counted = _suspects(page, clock)
        if texts > _MOST_TEXT_OBJECTS:
            return unchecked if suspects else None
        if texts:
            loadable = _loadable(page, index, content, counted, clock)
            if loadable is None:  # One page says it for the document.
                if not suspects or not content.tells(index):
                    return None
                return replace(unchecked, document=True)
            if not loadable:
                return unchecked
        if not suspects or not (cells := _cells(page, suspects, clock)):
            return None
        return _undrawn(page, list(cells), min(scale, _SCALE), clock)
    except _TooMuch:
        return unchecked


def _loadable(
    page: pdfium.PdfPage,
    index: int,
    content: Content,
    counted: Counted,
    clock: _Clock,
) -> bool | None:
    """Whether the text of the page may be loaded, by the estimate of how much
    it holds, made once for each page; ``None`` if the document cannot be
    measured."""
    started = time.monotonic()
    read = content.read(page.pdf)
    # The document is read once, for all its pages.
    clock.allow(time.monotonic() - started)
    if not read:
        return None
    if (within := content.known.get(index)) is None:
        check = _Clock(_MOST_COUNTING_SECONDS).check
        try:
            within = content.characters_within(index, counted, _MOST_CHARACTERS, check)
        except _TooMuch:
            within = False
        content.known[index] = within
    return within


def _undrawn(
    page: pdfium.PdfPage, cells: list[_Cell], scale: float, clock: _Clock
) -> UndrawnText | None:
    # Listed only now: most pages never get here, and a drawing has very many.
    objects = _objects(page, clock)
    painter = _Painter(page, objects, scale, clock)
    lost = painter.bare(cells)
    lost = _unclipped(objects, lost, clock)
    lost = painter.uncovered(lost)
    lost = painter.standing_out(lost)
    return painter.around(lost) if lost else None


def _suspects(page: pdfium.PdfPage, clock: _Clock) -> _Walk:
    """What a walk of the objects of ``page`` finds."""
    found: dict[int, _Object] = {}
    seen = texts = drawings = replaced = 0
    marks: tuple[int | None, ...] = ()

    def scan(start: int, count: int, get: Any, forms: tuple[_Handle, ...]) -> int:
        """Look at the ``count`` objects that ``get`` gives, the first of which
        is at ``start``, and at those inside them; how many they are."""
        nonlocal seen, texts, drawings, replaced, marks
        clock.check()
        seen += count
        if seen > _MOST_OBJECTS:
            raise _TooMuch
        inside = 0
        own = False
        kinds = map(pdfium_raw.FPDFPageObj_GetType, map(get, range(count)))
        for index, kind in enumerate(kinds):
            # An object costs next to nothing here, so not before each.
            if index % _EVERY == 0:
                clock.check()
            if kind == pdfium_raw.FPDF_PAGEOBJ_TEXT:
                texts += 1
                own = True
                item = _Object(get(index), kind, forms)
                if texts <= _MOST_TEXT_OBJECTS:
                    given, marks = _marked(item.handle, marks, clock)
                    replaced += given
                if _may_be_missing(item):
                    found[start + index + inside] = item
            elif kind == pdfium_raw.FPDF_PAGEOBJ_FORM:
                # Past the depth that is followed, the page is not judged.
                if len(forms) >= _DEPTH:
                    raise _TooMuch
                form = get(index)
                inside += scan(
                    start + index + inside + 1,
                    pdfium_raw.FPDFFormObj_CountObjects(form),
                    partial(pdfium_raw.FPDFFormObj_GetObject, form),
                    (form, *forms),
                )
        drawings += own and bool(forms)
        return count + inside

    scan(
        0,
        pdfium_raw.FPDFPage_CountObjects(page),
        partial(pdfium_raw.FPDFPage_GetObject, page),
        (),
    )
    return _Walk(found, texts, Counted(drawings, replaced))


def _marked(
    handle: _Handle, before: tuple[int | None, ...], clock: _Clock
) -> tuple[int, tuple[int | None, ...]]:
    """The characters that marked content gives in place of those of the text
    object, at most, and what marks it. PDFium gives them once for objects that
    follow one another under the same marks, those of the last being
    ``before``."""
    count = pdfium_raw.FPDFPageObj_CountMarks(handle)
    if not count:
        return 0, ()
    marks = [
        pdfium_raw.FPDFPageObj_GetMark(handle, index)
        for index in clock.over(range(count))
    ]
    here = tuple(map(_address, marks))
    if here == before:
        return 0, here
    longest = 0
    for mark in clock.over(marks):
        length = ctypes.c_ulong()
        if pdfium_raw.FPDFPageObjMark_GetParamStringValue(
            mark, b"ActualText", None, 0, length
        ):
            # In bytes of UTF-16, with its end.
            longest = max(longest, length.value // 2)
    return longest, here


def _objects(page: pdfium.PdfPage, clock: _Clock) -> list[_Object]:
    """The objects of ``page`` in the order they are painted in, each form
    before the objects inside it."""
    found: list[_Object] = []

    def add(handle: _Handle, forms: tuple[_Handle, ...]) -> None:
        clock.check()
        kind = pdfium_raw.FPDFPageObj_GetType(handle)
        found.append(_Object(handle, kind, forms))
        if kind == pdfium_raw.FPDF_PAGEOBJ_FORM and len(forms) < _DEPTH:
            inner = (handle, *forms)
            for index in range(pdfium_raw.FPDFFormObj_CountObjects(handle)):
                add(pdfium_raw.FPDFFormObj_GetObject(handle, index), inner)

    for index in range(pdfium_raw.FPDFPage_CountObjects(page)):
        add(pdfium_raw.FPDFPage_GetObject(page, index), ())
    return found


def _may_be_missing(item: _Object) -> bool:
    """Whether ``item``, a text object, is text meant to be seen, in a font the
    PDF does not embed. Its colour is judged later, against what is under it."""
    handle = item.handle
    # The font first: most text has its font embedded.
    font = pdfium_raw.FPDFTextObj_GetFont(handle)
    return (
        pdfium_raw.FPDFFont_GetIsEmbedded(font) == 0
        and pdfium_raw.FPDFTextObj_GetTextRenderMode(handle) not in _UNSEEN_MODES
    )


def _colours(handle: _Handle) -> list[tuple[int, int, int, int]]:
    """The colours a text object is painted in, as red, green, blue and alpha;
    empty if PDFium does not give them."""
    mode = pdfium_raw.FPDFTextObj_GetTextRenderMode(handle)
    getters: list[Any] = []
    if mode not in _STROKE_MODES:
        getters.append(pdfium_raw.FPDFPageObj_GetFillColor)
    if mode in _STROKE_MODES or mode in _BOTH_MODES:
        getters.append(pdfium_raw.FPDFPageObj_GetStrokeColor)
    found: list[tuple[int, int, int, int]] = []
    for get in getters:
        colour = [ctypes.c_uint() for _ in range(4)]
        if get(handle, *colour):
            red, green, blue, alpha = (part.value for part in colour)
            found.append((red, green, blue, alpha))
    return found


def _cells(
    page: pdfium.PdfPage, suspects: dict[int, _Object], clock: _Clock
) -> tuple[_Cell, ...]:
    """Where the characters of ``suspects`` that may be missing from the image
    should be painted."""
    # An object none of whose glyphs has a shape has no thickness. Its cell is
    # taken from where it stands. PDFium's text page leaves out what has no
    # width, so a line of them that stands on end is laid flat to be read.
    flat: dict[int, list[_Point]] = {}
    points: list[int] = []
    upright: dict[int, float] = {}
    for index, item in clock.over(suspects.items()):
        corners = _corners(item)
        if (angle := _angle_if_flat(corners)) is not None:
            flat[index] = corners
            across = [x for x, _ in corners]
            if max(across) - min(across) <= _NONE * _size(item):
                upright[index] = angle
        elif corners and len(set(corners)) == 1 and _is_full_width(item):
            points.append(index)
    for index, angle in upright.items():
        _turn(suspects[index].handle, -angle)
    # Stroked, a glyph with no size has the width of its line, and the text page
    # keeps it: a space, or another character that draws nothing, can be told
    # from a glyph.
    runs = [run for run in _runs(points, suspects, clock) if len(run) >= _RUN]
    sizeless = {
        index: _stroke(suspects[index].handle)
        for run in clock.over(runs)
        for index, _ in run
    }
    textpage = page.get_textpage()
    shown: set[int] = set()
    """Those of ``sizeless`` that show something."""
    try:
        return (
            *_read(textpage, suspects, flat, sizeless.keys(), shown, clock),
            *_glyphs(runs, shown, suspects),
        )
    finally:
        textpage.close()
        for index, style in sizeless.items():
            _restyle(suspects[index].handle, *style)
        for index, angle in upright.items():
            _turn(suspects[index].handle, angle)


def _stroke(handle: _Handle) -> tuple[int, float]:
    """Have the text object stroked; how it was drawn before."""
    mode = pdfium_raw.FPDFTextObj_GetTextRenderMode(handle)
    width = ctypes.c_float(1.0)
    pdfium_raw.FPDFPageObj_GetStrokeWidth(handle, width)
    _restyle(handle, pdfium_raw.FPDF_TEXTRENDERMODE_STROKE, 1.0)
    return mode, width.value


def _restyle(handle: _Handle, mode: int, width: float) -> None:
    pdfium_raw.FPDFTextObj_SetTextRenderMode(handle, mode)
    pdfium_raw.FPDFPageObj_SetStrokeWidth(handle, width)
    # So that PDFium measures it again.
    pdfium_raw.FPDFPageObj_Transform(handle, 1, 0, 0, 1, 0, 0)


def _is_full_width(item: _Object) -> bool:
    """Whether the glyphs of the font of ``item``, a text object, are as wide as
    its type is high."""
    size, wide = ctypes.c_float(), ctypes.c_float()
    font = pdfium_raw.FPDFTextObj_GetFont(item.handle)
    return bool(
        pdfium_raw.FPDFTextObj_GetFontSize(item.handle, size)
        and pdfium_raw.FPDFFont_GetGlyphWidth(font, _PROBE, size.value, wide)
        # Negative in a font that writes down the page.
        and abs(wide.value) >= _FULL_WIDTH * size.value
    )


def _runs(
    points: list[int], suspects: dict[int, _Object], clock: _Clock
) -> Iterator[list[tuple[int, _Point]]]:
    """The ``points``, the suspects with no size, in the lines they follow one
    another along, each with where it stands."""
    run: list[tuple[int, _Point]] = []
    for index in clock.over(points):
        item = suspects[index]
        matrix = _matrix(item.handle)
        origin, across, upward = _placed(
            [matrix.on_point(*step) for step in ((0, 0), (1, 0), (0, 1))], item.forms
        )
        follows = (
            bool(run)
            and index == run[-1][0] + 1
            and _next_to(run[-1][1], origin, _size(item), (across, upward))
        )
        if not follows:
            yield run
            run = []
        run.append((index, origin))
    yield run


def _next_to(
    one: _Point, other: _Point, size: float, towards: tuple[_Point, _Point]
) -> bool:
    """Whether a glyph at ``other`` follows one at ``one`` in a line of type of
    ``size``, which runs across or down. ``towards`` are points a step across
    and a step up from ``other``, as its type is turned."""
    steps: list[float] = []
    for towards_x, towards_y in towards:
        x, y = towards_x - other[0], towards_y - other[1]
        length = math.hypot(x, y) or 1.0
        steps.append(abs((other[0] - one[0]) * x + (other[1] - one[1]) * y) / length)
    aside, along = sorted(steps)
    least, most = _PITCH
    return aside <= _ASIDE * size and least * size <= along <= most * size


def _glyphs(
    runs: list[list[tuple[int, _Point]]],
    shown: set[int],
    suspects: dict[int, _Object],
) -> Iterator[_Cell]:
    """The cells of the runs of which enough glyphs show something."""
    for run in runs:
        glyphs = [(index, origin) for index, origin in run if index in shown]
        if len(glyphs) < _RUN:
            continue
        for index, origin in glyphs:
            margin = _size(suspects[index]) * _NEAR
            yield _Cell(index, _around([origin], margin), 1)


def _read(
    textpage: pdfium.PdfTextPage,
    suspects: dict[int, _Object],
    flat: dict[int, list[_Point]],
    sizeless: Collection[int],
    shown: set[int],
    clock: _Clock,
) -> Iterator[_Cell]:
    """The cells of the ``suspects``, from one pass over the characters. Those
    of ``sizeless`` with a character that shows something are put in
    ``shown``."""
    count = textpage.count_chars()
    if count > _MOST_CHARACTERS:
        raise _TooMuch
    owners = {_address(item.handle): index for index, item in suspects.items()}
    unshaped: Counter[int] = Counter()
    """The characters of each flat object."""
    left, right, bottom, top = (ctypes.c_double() for _ in range(4))
    # Made once: most characters of most pages end here, at one call each.
    sides = tuple(ctypes.byref(side) for side in (left, right, bottom, top))
    box_of, raw = pdfium_raw.FPDFText_GetCharBox, textpage.raw
    for position in range(count):
        # A character costs next to nothing, so not before each.
        if position % _EVERY == 0:
            clock.check()
        measured = box_of(raw, position, *sides)
        wide, high = right.value - left.value, top.value - bottom.value
        shaped = measured and wide > _SHAPED and high > _SHAPED
        # With no flat object to count the characters of, most are done here.
        if shaped and not flat:
            continue
        if not _shows(chr(pdfium_raw.FPDFText_GetUnicode(textpage, position))):
            continue
        item = pdfium_raw.FPDFText_GetTextObject(textpage, position)
        if (owner := owners.get(_address(item))) is None:
            continue
        if owner in flat:
            unshaped[owner] += 1
        elif owner in sizeless:
            shown.add(owner)
        elif (
            measured
            and not shaped
            and (box := _missing_box(textpage, position, wide, high))
        ):
            yield _Cell(owner, box, 1)
    for owner, characters in unshaped.items():
        margin = _size(suspects[owner])
        yield _Cell(owner, _around(flat[owner], margin), characters)


def _missing_box(
    textpage: pdfium.PdfTextPage, position: int, wide: float, high: float
) -> _Box | None:
    """Where the character at ``position`` should be, if its glyph, ``wide`` by
    ``high``, measures nothing."""
    # The box the font's ascent and descent give it, glyph or no glyph.
    loose = pdfium_raw.FS_RECTF()
    if not pdfium_raw.FPDFText_GetLooseCharBox(textpage, position, loose):
        return None
    if wide > _NONE * (loose.right - loose.left) and high > _NONE * (
        loose.top - loose.bottom
    ):
        return None
    return _around([(loose.left, loose.bottom), (loose.right, loose.top)], 0)


def _unclipped(
    objects: list[_Object], cells: list[_Cell], clock: _Clock
) -> list[_Cell]:
    """The ``cells`` that are mostly inside what their text is clipped to."""
    left: list[_Cell] = []
    for owner, theirs in clock.over(_by_owner(cells).items()):
        outers = list(_clips(objects[owner], clock))
        left.extend(
            cell
            for cell in clock.over(theirs)
            if all(
                _shared(cell.box, o) >= _MOSTLY * _area(cell.box)
                for o in clock.over(outers)
            )
        )
    return left


def _clips(item: _Object, clock: _Clock) -> Iterator[_Box]:
    """The box around each clip path of ``item`` and of the forms around it."""
    for depth, handle in enumerate((item.handle, *item.forms)):
        clip = pdfium_raw.FPDFPageObj_GetClipPath(handle)
        if not clip:
            continue
        for path in range(pdfium_raw.FPDFClipPath_CountPaths(clip)):
            if points := list(clock.over(_points(clip, path))):
                # A clip path is in the coordinates its object is drawn in.
                yield _around(_placed(points, item.forms[depth:]), 0)


def _points(clip: Any, path: int) -> Iterator[_Point]:
    for index in range(pdfium_raw.FPDFClipPath_CountPathSegments(clip, path)):
        segment = pdfium_raw.FPDFClipPath_GetPathSegment(clip, path, index)
        across, up = ctypes.c_float(), ctypes.c_float()
        if pdfium_raw.FPDFPathSegment_GetPoint(segment, across, up):
            yield across.value, up.value


class _Painter:
    """Renders chosen objects of a page, to see what paint is where. Forms stay
    on throughout, so that the objects inside them can be painted."""

    def __init__(
        self,
        page: pdfium.PdfPage,
        objects: list[_Object],
        scale: float,
        clock: _Clock,
    ) -> None:
        self._page, self._objects = page, objects
        self._scale, self._clock = scale, clock
        self._renders = 0
        self._size = (1, 1)
        self._positions: Any = None
        self._switch(range(len(objects)), on=False)

    def bare(self, cells: list[_Cell]) -> list[_Cell]:
        """The ``cells`` that are left bare when their text objects alone are
        painted. Those off the page as it shows are not to be seen."""
        owners = {cell.owner for cell in cells}
        self._switch(owners, on=True)
        painted = _sums(self._render(_CLEAR)[:, :, 3] > 0)
        self._switch(owners, on=False)
        return [
            cell
            for cell in self._clock.over(cells)
            if (at := self._pixels(cell.box)) and _count(painted, at) == 0
        ]

    def uncovered(self, cells: list[_Cell]) -> list[_Cell]:
        """The ``cells`` that are not mostly under paint laid after their text."""
        left: list[_Cell] = []
        by_owner = _by_owner(cells)
        # A blend mode acts on what is painted under it, not on the bitmap's
        # own fill, so the sheets are objects.
        sheets = [(self._sheet(level), _CLEAR) for level in (255, 0)]
        for owner, under, images in self._layers(by_owner, down=True, sheets=sheets):
            if not under:
                left.extend(by_owner[owner])
                continue
            on_white, on_black = (image[:, :, :3].astype(np.int16) for image in images)
            hidden = _sums((np.abs(on_white - on_black) <= _SAME).all(axis=2))
            for cell in self._clock.over(by_owner[owner]):
                x0, y0, x1, y1 = at = self._shown(cell.box)
                if _count(hidden, at) < _MOSTLY * (x1 - x0) * (y1 - y0):
                    left.append(cell)
        return left

    def standing_out(self, cells: list[_Cell]) -> list[_Cell]:
        """The ``cells`` whose text is not of the colour of what is under it."""
        left: list[_Cell] = []
        by_owner = _by_owner(cells)
        for owner, over, images in self._layers(
            by_owner, down=False, sheets=[(None, _WHITE)]
        ):
            colours = _colours(self._objects[owner].handle)
            for cell in self._clock.over(by_owner[owner]):
                ground = (255.0, 255.0, 255.0)
                if over:
                    x0, y0, x1, y1 = self._shown(cell.box)
                    across, down = (x1 - x0) // _SAMPLE + 1, (y1 - y0) // _SAMPLE + 1
                    sample = images[0][y0:y1:down, x0:x1:across, :3]
                    ground = tuple(np.median(sample, axis=(0, 1)).tolist())
                if not colours or any(_stands_out(c, ground) for c in colours):
                    left.append(cell)
        return left

    def around(self, cells: list[_Cell]) -> UndrawnText:
        lefts, tops, rights, bottoms = zip(
            *(self._shown(cell.box) for cell in self._clock.over(cells)), strict=True
        )
        width, height = self._size
        box = (
            min(lefts) / width,
            min(tops) / height,
            max(rights) / width,
            max(bottoms) / height,
        )
        return UndrawnText(box=box, characters=sum(cell.characters for cell in cells))

    def _layers(
        self,
        by_owner: dict[int, list[_Cell]],
        *,
        down: bool,
        sheets: list[_Sheet],
    ) -> Iterator[tuple[int, bool, list[NDArray[np.uint8]]]]:
        """For each of ``owners``, taken from one end of the page's objects,
        the pictures, paths and shadings between it and that end: those painted
        after it if ``down``, and before it if not. With each, whether any of
        that paint is near its cells; only then are the images of it of use, one
        on each of ``sheets``. They are made again only when paint has been
        added."""
        owners = sorted(by_owner, reverse=down)
        next_index = len(self._objects) - 1 if down else 0
        near = np.empty((len(self._objects), 4))
        count = 0
        images: list[NDArray[np.uint8]] = []
        stale = True
        for owner in owners:
            self._clock.check()
            added: list[int] = []
            step = -1 if down else 1
            while (next_index > owner) if down else (next_index < owner):
                self._clock.check()
                item = self._objects[next_index]
                if item.type in _PAINT and (bounds := _bounds(item)):
                    added.append(next_index)
                    near[count] = bounds
                    count += 1
                next_index += step
            if added:
                self._switch(added, on=True)
                stale = True
            touched = False
            if count:
                x0, y0, x1, y1 = _union(cell.box for cell in by_owner[owner])
                left, bottom, right, top = near[:count].T
                touched = bool(
                    np.any((left < x1) & (right > x0) & (bottom < y1) & (top > y0))
                )
            if touched and stale:
                self._renders += 1
                if self._renders > _MOST_RENDERS:
                    raise _TooMuch
                images = [self._render(clear, on=sheet) for sheet, clear in sheets]
                stale = False
            yield owner, touched, images
        self._switch(range(len(self._objects)), on=False)

    def _switch(self, indices: Iterable[int], *, on: bool) -> None:
        for index in indices:
            item = self._objects[index]
            if item.type != pdfium_raw.FPDF_PAGEOBJ_FORM:
                pdfium_raw.FPDFPageObj_SetIsActive(item.handle, on)

    def _sheet(self, level: int) -> _Handle:
        """A rectangle of this grey over the whole page, under its other
        objects and off until it is rendered on."""
        left, bottom, right, top = cast("Any", self._page).get_bbox()
        wide, high = right - left, top - bottom
        sheet = pdfium_raw.FPDFPageObj_CreateNewRect(
            left - wide, bottom - high, 3 * wide, 3 * high
        )
        pdfium_raw.FPDFPageObj_SetFillColor(sheet, level, level, level, 255)
        pdfium_raw.FPDFPath_SetDrawMode(sheet, pdfium_raw.FPDF_FILLMODE_WINDING, False)
        # The page owns it from here.
        pdfium_raw.FPDFPage_InsertObjectAtIndex(self._page, sheet, 0)
        pdfium_raw.FPDFPageObj_SetIsActive(sheet, False)
        return sheet

    def _render(
        self, clear: tuple[int, int, int, int], *, on: _Handle | None = None
    ) -> NDArray[np.uint8]:
        self._clock.check()
        if on is not None:
            pdfium_raw.FPDFPageObj_SetIsActive(on, True)
        bitmap = cast("Any", self._page).render(
            scale=self._scale,
            fill_color=clear,
            may_draw_forms=False,
            rev_byteorder=True,
        )
        try:
            self._positions = bitmap.get_posconv(self._page)
            image = np.array(bitmap.to_numpy())
            self._size = (image.shape[1], image.shape[0])
            return image
        finally:
            bitmap.close()
            if on is not None:
                pdfium_raw.FPDFPageObj_SetIsActive(on, False)

    def _shown(self, box: _Box) -> tuple[int, int, int, int]:
        """The pixels of a box that is known to be on the page."""
        return cast("tuple[int, int, int, int]", self._pixels(box))

    def _pixels(self, box: _Box) -> tuple[int, int, int, int] | None:
        """``box`` in the pixels of the last render, ``None`` if off it."""
        (xa, ya), (xb, yb) = (
            self._positions.to_bitmap(box[0], box[1]),
            self._positions.to_bitmap(box[2], box[3]),
        )
        width, height = self._size
        x0, x1 = max(min(xa, xb), 0), min(max(xa, xb), width)
        y0, y1 = max(min(ya, yb), 0), min(max(ya, yb), height)
        return (x0, y0, x1, y1) if x0 < x1 and y0 < y1 else None


def _stands_out(colour: tuple[int, int, int, int], ground: tuple[float, ...]) -> bool:
    """Whether paint of ``colour`` can be seen on ``ground``."""
    *parts, alpha = colour
    apart = max(abs(part - under) for part, under in zip(parts, ground, strict=True))
    return alpha / 255 * apart >= _CONTRAST


def _by_owner(cells: list[_Cell]) -> dict[int, list[_Cell]]:
    found: defaultdict[int, list[_Cell]] = defaultdict(list)
    for cell in cells:
        found[cell.owner].append(cell)
    return found


def _sums(mask: NDArray[np.bool_]) -> NDArray[np.int32]:
    """At ``[y, x]``, the number of set pixels above and left of ``(x, y)``."""
    sums = np.zeros((mask.shape[0] + 1, mask.shape[1] + 1), dtype=np.int32)
    sums[1:, 1:] = mask.cumsum(axis=0, dtype=np.int32).cumsum(axis=1)
    return sums


def _count(sums: NDArray[np.int32], at: tuple[int, int, int, int]) -> int:
    x0, y0, x1, y1 = at
    return int(sums[y1, x1] - sums[y0, x1] - sums[y1, x0] + sums[y0, x0])


def _area(box: _Box) -> float:
    return (box[2] - box[0]) * (box[3] - box[1])


def _shared(one: _Box, other: _Box) -> float:
    across = min(one[2], other[2]) - max(one[0], other[0])
    up = min(one[3], other[3]) - max(one[1], other[1])
    return max(across, 0) * max(up, 0)


def _union(boxes: Iterable[_Box]) -> _Box:
    lefts, bottoms, rights, tops = zip(*boxes, strict=True)
    return min(lefts), min(bottoms), max(rights), max(tops)


def _shows(character: str) -> bool:
    """Whether a glyph for ``character`` puts anything on the page."""
    category = unicodedata.category(character)
    return not (
        category[0] in "ZM" or category in ("Cc", "Cf", "Cn") or character in _BLANK
    )


def _matrix(handle: _Handle) -> Any:
    matrix = pdfium_raw.FS_MATRIX()
    pdfium_raw.FPDFPageObj_GetMatrix(handle, matrix)
    # pypdfium2 gives its matrix class no types.
    return cast("Any", pdfium.PdfMatrix).from_raw(matrix)


def _placed(points: list[_Point], forms: tuple[_Handle, ...]) -> list[_Point]:
    """``points`` of the space inside ``forms``, in the page's coordinates."""
    for form in forms:
        matrix = _matrix(form)
        points = [matrix.on_point(*point) for point in points]
    return points


def _bounds(item: _Object) -> _Box | None:
    """The box around ``item`` on the page."""
    left, bottom, right, top = (ctypes.c_float() for _ in range(4))
    if not pdfium_raw.FPDFPageObj_GetBounds(item.handle, left, bottom, right, top):
        return None
    corners = [
        (left.value, bottom.value),
        (right.value, bottom.value),
        (right.value, top.value),
        (left.value, top.value),
    ]
    return _around(_placed(corners, item.forms), 0)


def _corners(item: _Object) -> list[_Point]:
    """The corners of the box around ``item`` that turns with it, in order, in
    the page's coordinates."""
    quad = pdfium_raw.FS_QUADPOINTSF()
    if not pdfium_raw.FPDFPageObj_GetRotatedBounds(item.handle, quad):
        return []
    corners = [
        (quad.x1, quad.y1),
        (quad.x2, quad.y2),
        (quad.x3, quad.y3),
        (quad.x4, quad.y4),
    ]
    return _placed(corners, item.forms)


def _angle_if_flat(corners: list[_Point]) -> float | None:
    """The direction of a box with no thickness, or ``None`` if it has some."""
    if not corners:
        return None
    first, second, third, _ = corners
    edges = [(second[0] - first[0], second[1] - first[1])]
    edges.append((third[0] - second[0], third[1] - second[1]))
    short, long = sorted(edges, key=lambda edge: math.hypot(*edge))
    if not math.hypot(*short) <= _NONE * math.hypot(*long) > 0:
        return None
    return math.atan2(long[1], long[0])


def _turn(handle: _Handle, angle: float) -> None:
    cos, sin = math.cos(angle), math.sin(angle)
    pdfium_raw.FPDFPageObj_Transform(handle, cos, sin, -sin, cos, 0, 0)


def _size(item: _Object) -> float:
    """The height of the type of the text object ``item``, on the page."""
    size = ctypes.c_float()
    if not pdfium_raw.FPDFTextObj_GetFontSize(item.handle, size):
        return 0.0
    scale = 1.0
    for handle in (item.handle, *item.forms):
        a, b, c, d, _, _ = _matrix(handle).get()
        scale *= math.sqrt(abs(a * d - b * c))
    return size.value * scale


def _around(points: list[_Point], margin: float) -> _Box:
    across, up = zip(*points, strict=True)
    return (
        min(across) - margin,
        min(up) - margin,
        max(across) + margin,
        max(up) + margin,
    )


def _address(pointer: object) -> int | None:
    """Where the object behind ``pointer`` is, ``None`` for a null one."""
    return ctypes.cast(pointer, ctypes.c_void_p).value  # type: ignore[arg-type]
