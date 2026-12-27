"""The text of a PDF page that PDFium could not draw, for want of a font.

A font that the PDF does not embed is drawn from a substitute, and where PDFium
has none, from nothing: the text is in the file and not on the page image. PDFium
has Latin and symbol fonts of its own. For most other scripts it needs one of the
system's, and an image with no fonts has none.

A character counts only if both show it. PDFium's measure of its glyph has no
thickness, and nothing is painted where it should be when its text object is
rendered. The first alone is not enough: a glyph that a fallback font paints can
measure nothing too.

Not noticed: a character that is drawn, but wrongly, from a substitute that
takes its number for another glyph's; and missing characters in a line that
stands on end and is partly drawn.
"""

# pypdfium2 ships no types for its raw bindings, nor for much of its helpers.
# pyright: reportMissingTypeStubs=false, reportUnknownMemberType=false
# pyright: reportUnknownArgumentType=false, reportUnknownVariableType=false

import ctypes
import math
import unicodedata
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any, NamedTuple, cast

import numpy as np
import pypdfium2 as pdfium
import pypdfium2.raw as pdfium_raw

# A measure this small, of the size of the text, is none.
_NONE = 0.01

# The resolution the text is painted at to see what is there, in pixels a point:
# 144 DPI.
_SCALE = 2.0

# Characters that show nothing of their own, beside spaces, controls and marks:
# the blank Braille pattern and the Hangul fillers.
_BLANK = frozenset("\u2800\u115f\u1160\u3164\uffa0")

_UNSEEN_MODES = frozenset(
    {pdfium_raw.FPDF_TEXTRENDERMODE_INVISIBLE, pdfium_raw.FPDF_TEXTRENDERMODE_CLIP}
)

type _Point = tuple[float, float]

# A page object, as pypdfium2 wraps it, without the types it does not give.
type _Object = Any


@dataclass(frozen=True, kw_only=True)
class UndrawnText:
    """Text of a page that is not on its page image."""

    box: tuple[float, float, float, float]
    """Around all of it: ``(x0, y0, x1, y1)`` as fractions of the page as
    displayed, origin top left."""

    characters: int


class _Cell(NamedTuple):
    """Where characters that measure nothing should be painted."""

    owner: int
    """The index of their text object among the page's objects."""

    corners: tuple[_Point, _Point]
    """Two opposite corners, in the page's coordinates."""

    characters: int


def undrawn_text(page: pdfium.PdfPage, scale: float) -> UndrawnText | None:
    """The undrawn text of ``page``, or ``None``. ``scale`` is the largest the
    page may be painted at. The caller holds PDFium's lock."""
    objects = list(page.get_objects())
    suspects = {
        index: item for index, item in enumerate(objects) if _may_be_missing(item)
    }
    if not suspects:
        return None
    cells = list(_cells(page, suspects))
    if not cells:
        return None
    return _unpainted(page, objects, cells, min(scale, _SCALE))


def _may_be_missing(item: _Object) -> bool:
    """Whether ``item`` is text to be seen, in a font the PDF does not embed."""
    if item.type != pdfium_raw.FPDF_PAGEOBJ_TEXT:
        return False
    if pdfium_raw.FPDFTextObj_GetTextRenderMode(item) in _UNSEEN_MODES:
        return False
    colour = [ctypes.c_uint() for _ in range(4)]
    if pdfium_raw.FPDFPageObj_GetFillColor(item, *colour) and colour[3].value == 0:
        return False
    return pdfium_raw.FPDFFont_GetIsEmbedded(pdfium_raw.FPDFTextObj_GetFont(item)) == 0


def _cells(page: pdfium.PdfPage, suspects: dict[int, _Object]) -> Iterator[_Cell]:
    # An object none of whose glyphs has a shape has no thickness. Its cell is
    # taken from where it stands, and it is laid flat so that PDFium's text page
    # holds its characters: it leaves out those of a line that stands on end and
    # measures nothing.
    flat: dict[int, tuple[float, list[_Point]]] = {}
    for index, item in suspects.items():
        corners = _corners(item)
        if (angle := _angle_if_flat(corners)) is not None:
            flat[index] = angle, corners
    for index, (angle, _) in flat.items():
        _turn(suspects[index], -angle)
    textpage = page.get_textpage()
    try:
        for index, (_, corners) in flat.items():
            item = suspects[index]
            if characters := sum(map(_shows, _object_text(item, textpage))):
                yield _Cell(index, _around(corners, _size(item)), characters)
        # The rest are partly drawn at least, so they are asked one by one.
        owners = {
            _address(item.raw): index
            for index, item in suspects.items()
            if index not in flat
        }
        if owners:
            yield from _character_cells(textpage, owners)
    finally:
        textpage.close()
        for index, (angle, _) in flat.items():
            _turn(suspects[index], angle)


def _character_cells(
    textpage: pdfium.PdfTextPage, owners: dict[int | None, int]
) -> Iterator[_Cell]:
    for position in range(textpage.count_chars()):
        if not _shows(chr(pdfium_raw.FPDFText_GetUnicode(textpage, position))):
            continue
        left, right, bottom, top = (ctypes.c_double() for _ in range(4))
        if not pdfium_raw.FPDFText_GetCharBox(
            textpage, position, left, right, bottom, top
        ):
            continue
        # The box the font's ascent and descent give it, glyph or no glyph.
        loose = pdfium_raw.FS_RECTF()
        if not pdfium_raw.FPDFText_GetLooseCharBox(textpage, position, loose):
            continue
        if right.value - left.value > _NONE * (
            loose.right - loose.left
        ) and top.value - bottom.value > _NONE * (loose.top - loose.bottom):
            continue
        item = pdfium_raw.FPDFText_GetTextObject(textpage, position)
        if (owner := owners.get(_address(item))) is not None:
            corners = (loose.left, loose.bottom), (loose.right, loose.top)
            yield _Cell(owner, corners, 1)


def _unpainted(
    page: pdfium.PdfPage,
    objects: list[_Object],
    cells: list[_Cell],
    scale: float,
) -> UndrawnText | None:
    """What of ``cells`` is left bare when only their text objects are painted."""
    owners = {cell.owner for cell in cells}
    for index, item in enumerate(objects):
        if index not in owners and item.type != pdfium_raw.FPDF_PAGEOBJ_FORM:
            pdfium_raw.FPDFPageObj_SetIsActive(item, False)
    bitmap = cast("Any", page).render(
        scale=scale, fill_color=(0, 0, 0, 0), may_draw_forms=False
    )
    try:
        painted = bitmap.to_numpy()[:, :, 3] > 0
        height, width = painted.shape
        # sums[y, x] is the number of painted pixels above and left of (x, y).
        sums = np.zeros((height + 1, width + 1), dtype=np.int32)
        sums[1:, 1:] = painted.cumsum(axis=0, dtype=np.int32).cumsum(axis=1)
        positions = bitmap.get_posconv(page)
        lost: list[tuple[int, int, int, int]] = []
        characters = 0
        for cell in cells:
            (xa, ya), (xb, yb) = (positions.to_bitmap(*at) for at in cell.corners)
            x0, x1 = max(min(xa, xb), 0), min(max(xa, xb), width)
            y0, y1 = max(min(ya, yb), 0), min(max(ya, yb), height)
            if x0 >= x1 or y0 >= y1:
                continue  # Off the page as it shows, so not to be seen.
            if sums[y1, x1] - sums[y0, x1] - sums[y1, x0] + sums[y0, x0] == 0:
                lost.append((x0, y0, x1, y1))
                characters += cell.characters
    finally:
        bitmap.close()
    if not lost:
        return None
    lefts, tops, rights, bottoms = zip(*lost, strict=True)
    box = (
        min(lefts) / width,
        min(tops) / height,
        max(rights) / width,
        max(bottoms) / height,
    )
    return UndrawnText(box=box, characters=characters)


def _shows(character: str) -> bool:
    """Whether a glyph for ``character`` puts anything on the page."""
    category = unicodedata.category(character)
    return not (
        category[0] in "ZM" or category in ("Cc", "Cf", "Cn") or character in _BLANK
    )


def _matrices(item: _Object) -> Iterator[Any]:
    """The matrices of the forms around ``item``, from the nearest one out."""
    form = item.container
    while form is not None:
        yield form.get_matrix()
        form = form.container


def _corners(item: _Object) -> list[_Point]:
    """The corners of the box around ``item`` that turns with it, in order, in
    the page's coordinates."""
    quad = pdfium_raw.FS_QUADPOINTSF()
    if not pdfium_raw.FPDFPageObj_GetRotatedBounds(item, quad):
        return []
    corners = [
        (quad.x1, quad.y1),
        (quad.x2, quad.y2),
        (quad.x3, quad.y3),
        (quad.x4, quad.y4),
    ]
    for matrix in _matrices(item):
        corners = [matrix.on_point(*corner) for corner in corners]
    return corners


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


def _turn(item: _Object, angle: float) -> None:
    cos, sin = math.cos(angle), math.sin(angle)
    pdfium_raw.FPDFPageObj_Transform(item, cos, sin, -sin, cos, 0, 0)


def _size(item: _Object) -> float:
    """The height of the type of the text object ``item``, on the page."""
    size = ctypes.c_float()
    if not pdfium_raw.FPDFTextObj_GetFontSize(item, size):
        return 0.0
    scale = 1.0
    nearest: Any = item.get_matrix()
    for matrix in (nearest, *_matrices(item)):
        a, b, c, d, _, _ = matrix.get()
        scale *= math.sqrt(abs(a * d - b * c))
    return size.value * scale


def _around(corners: list[_Point], margin: float) -> tuple[_Point, _Point]:
    across, up = zip(*corners, strict=True)
    return (min(across) - margin, min(up) - margin), (
        max(across) + margin,
        max(up) + margin,
    )


def _object_text(item: _Object, textpage: pdfium.PdfTextPage) -> str:
    # In bytes of UTF-16, with its terminating zero.
    length = pdfium_raw.FPDFTextObj_GetText(item, textpage, None, 0)
    buffer = ctypes.create_string_buffer(max(length, 2))
    pdfium_raw.FPDFTextObj_GetText(
        item,
        textpage,
        ctypes.cast(buffer, ctypes.POINTER(pdfium_raw.FPDF_WCHAR)),
        length,
    )
    return buffer.raw.decode("utf-16-le", "replace").rstrip("\0")


def _address(pointer: object) -> int | None:
    """Where the object behind ``pointer`` is, ``None`` for a null one."""
    return ctypes.cast(pointer, ctypes.c_void_p).value  # type: ignore[arg-type]
