"""Each figure of a result saved as a picture, when asked for.

``save_figures`` cuts every figure that has a line in the Markdown from a fresh
rendering of its page, by the element's box, which is in the coordinates of the
page as displayed. It writes one PNG for each, and ``figures.json``, which ties
each file to its element, page, box and caption and says what was not saved.
``figure_links`` gives the links that ``to_markdown`` puts on the figures' lines.

A file's name is made of the page's number and the element's position, and of
nothing in the document. No file that is there is written over, and a file is
written whole or not at all.
"""

import math
import os
import re
import time
from collections.abc import Sequence
from io import BytesIO
from itertools import groupby
from pathlib import Path
from urllib.parse import quote

from PIL import Image
from pydantic import BaseModel, ConfigDict

from avikala.pipeline.documents import (
    DocumentConfig,
    DocumentError,
    open_document,
)
from avikala.pipeline.figure_lines import figure_kind
from avikala.pipeline.markdown import has_figure_line, shown_elements
from avikala.pipeline.recognition import crop_region
from avikala.result import Element, ElementType, Result

MANIFEST = "figures.json"

MAX_FIGURE_PIXELS = 4_000_000
"""A figure with more is scaled down. An A4 page at 200 DPI has fewer."""

MAX_FIGURES_PER_PAGE = 100
"""A page's figures past this many have no picture."""

MAX_FIGURES_PER_DOCUMENT = 2_000
"""Nor do a document's past this many."""

MAX_FIGURE_BYTES_PER_DOCUMENT = 1_000_000_000
"""The most that the pictures of one document take together."""

_FIGURE_FILE = re.compile(r"p[0-9]+-[0-9]+\.png")

_NO_MEMORY = "there was not the memory for it"
_NO_TIME = "there was not the time for it"


class _Model(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class SavedFigure(_Model):
    file: str
    """Its name, in the folder that holds ``figures.json``."""

    element_id: str
    page: int
    bounding_box: tuple[float, float, float, float]
    """The element's, in fractions of the page."""

    kind: str
    """``figure``, ``chart`` or ``seal``, as its line says."""

    caption_element_id: str | None
    """The caption just before or after it in the reading order, the nearer of
    two."""

    width: int
    height: int
    scaled_down: bool


class UnsavedFigure(_Model):
    element_id: str
    page: int
    reason: str
    """It quotes nothing of the document."""


class Figures(_Model):
    """What ``figures.json`` holds."""

    figures: tuple[SavedFigure, ...]
    not_saved: tuple[UnsavedFigure, ...]


class FiguresError(Exception):
    """Why figures cannot be saved, for the person who asked for them."""


class FiguresListError(FiguresError):
    """The pictures were saved and ``figures.json`` could not be written."""

    def __init__(self, figures: Figures, error: OSError) -> None:
        super().__init__(
            f"the pictures' list was not written: {error.strerror or 'an error'}"
        )
        self.figures = figures


def check_figures_directory(directory: Path) -> None:
    """Raise ``FiguresError`` unless figures can be saved in ``directory``: a
    folder, there or yet to be made, that holds no figures. It writes nothing, so
    that a caller can ask before a long parse."""
    # ``lexists``, so that a link that points at nothing is judged, and refused.
    there = next(
        path for path in (directory, *directory.parents) if os.path.lexists(path)
    )
    if not there.is_dir():
        raise FiguresError(f"{there} is not a folder")
    if not os.access(there, os.W_OK):
        raise FiguresError(f"{there} cannot be written to")
    if there == directory and any(
        path.name == MANIFEST or _FIGURE_FILE.fullmatch(path.name)
        for path in directory.iterdir()
    ):
        raise FiguresError(
            f"{directory} already holds figures: give an empty or new folder, or "
            f"remove {MANIFEST} and the p<page>-<position>.png files from it"
        )


def is_in_the_way(path: Path, directory: Path) -> bool:
    """Whether writing a file at ``path`` would write over what saving figures in
    ``directory`` writes, or stand where the folder goes."""
    # Letter case is ignored, as some file systems ignore it.
    folder = os.path.realpath(directory).casefold()
    real = os.path.realpath(path).casefold()
    parent, name = os.path.split(real)
    return (
        folder == real
        or folder.startswith(os.path.join(real, ""))  # noqa: PTH118 - a prefix
        or (
            parent == folder
            and (name == MANIFEST or bool(_FIGURE_FILE.fullmatch(name)))
        )
    )


def save_figures(
    data: bytes,
    result: Result,
    directory: Path,
    config: DocumentConfig | None = None,
    *,
    max_bytes: int | None = None,
    max_seconds: float | None = None,
) -> Figures:
    """Save the figures of ``result``, of the document in ``data``, in
    ``directory``, and write ``figures.json`` there.

    ``config`` is what the document was parsed with. A figure that cannot be
    saved is in ``not_saved``, and the others are saved all the same. A caller
    that has less of either can hold the pictures to ``max_bytes`` together,
    else ``MAX_FIGURE_BYTES_PER_DOCUMENT``, and to ``max_seconds`` of work:
    once the time is up no page is drawn and no picture cut, and each that is
    left is in ``not_saved``. Raises
    ``FiguresError`` for a folder that cannot be used, before anything is
    written, or if the list cannot be written; ``DocumentError`` for a document
    that cannot be opened; and ``OSError`` if the folder cannot be made.
    """
    check_figures_directory(directory)
    most = MAX_FIGURE_BYTES_PER_DOCUMENT if max_bytes is None else max_bytes
    until = math.inf if max_seconds is None else time.monotonic() + max_seconds
    document = open_document(data, config or DocumentConfig())
    directory.mkdir(parents=True, exist_ok=True)
    shown = shown_elements(result.elements)
    places = {element.id: place for place, element in enumerate(shown)}
    figures = sorted(
        (element for element in shown if has_figure_line(element)),
        key=lambda element: (element.page, element.reading_order),
    )
    saved: list[SavedFigure] = []
    unsaved: list[UnsavedFigure] = []

    tried = written_bytes = 0
    over = f"the document's pictures would be over {most:,} bytes"
    full = False

    def not_saved(element: Element, reason: str) -> None:
        unsaved.append(
            UnsavedFigure(element_id=element.id, page=element.page, reason=reason)
        )

    for number, found in groupby(figures, key=lambda element: element.page):
        wanted: list[Element] = []
        for element in found:
            # The name of the file is the ID, so only one the pipeline gives.
            if not re.fullmatch(rf"p{number}-[0-9]+", element.id):
                not_saved(element, "its ID is not one the pipeline gives")
            elif len(wanted) == MAX_FIGURES_PER_PAGE:
                reason = f"the page has more than {MAX_FIGURES_PER_PAGE:,} figures"
                not_saved(element, reason)
            elif tried == MAX_FIGURES_PER_DOCUMENT:
                many = f"{MAX_FIGURES_PER_DOCUMENT:,} figures"
                not_saved(element, f"the document has more than {many}")
            elif full:
                not_saved(element, over)
            elif time.monotonic() >= until:
                not_saved(element, _NO_TIME)
            else:
                wanted.append(element)
                tried += 1
        if not wanted:
            continue
        if number > len(document.pages):
            for element in wanted:
                not_saved(element, "the document has no such page")
            continue
        try:
            page = document.render(number).image
        except (DocumentError, MemoryError) as error:
            for element in wanted:
                not_saved(element, str(error) or _NO_MEMORY)
            continue
        for element in wanted:
            if full:
                not_saved(element, over)
                continue
            if time.monotonic() >= until:
                not_saved(element, _NO_TIME)
                continue
            name = f"{element.id}.png"
            # Nothing that goes wrong with one picture stops the others.
            try:
                picture, scaled_down = _cut(page, element)
            except ValueError:
                not_saved(element, "its box covers no pixel of the page")
                continue
            except MemoryError:
                not_saved(element, _NO_MEMORY)
                continue
            try:
                encoded = BytesIO()
                picture.save(encoded, format="PNG")
                data = encoded.getvalue()
                if written_bytes + len(data) > most:
                    full = True
                    not_saved(element, over)
                    continue
                _write_new(directory / name, data)
            except (OSError, ValueError) as error:
                reason = getattr(error, "strerror", None)
                not_saved(element, reason or "the picture could not be written")
                continue
            except MemoryError:
                not_saved(element, _NO_MEMORY)
                continue
            written_bytes += len(data)
            saved.append(
                SavedFigure(
                    file=name,
                    element_id=element.id,
                    page=element.page,
                    bounding_box=element.bounding_box,
                    kind=figure_kind(element).lower(),
                    caption_element_id=_caption(element, shown, places[element.id]),
                    width=picture.width,
                    height=picture.height,
                    scaled_down=scaled_down,
                )
            )
    written = Figures(figures=tuple(saved), not_saved=tuple(unsaved))
    try:
        _write_manifest(directory / MANIFEST, written)
    except OSError as error:
        raise FiguresListError(written, error) from error
    return written


def figure_links(figures: Figures, directory: Path, markdown: Path) -> dict[str, str]:
    """By element ID, the link to each picture saved in ``directory`` from the
    Markdown file ``markdown``, percent-encoded. Symbolic links are followed, to
    where the files are."""
    start = os.path.realpath(markdown.parent)
    return {
        figure.element_id: _link(directory / figure.file, start)
        for figure in figures.figures
    }


def _link(file: Path, start: str) -> str:
    absolute = Path(os.path.realpath(file))
    try:
        relative = os.path.relpath(absolute, start)
    except ValueError:  # On Windows, a file on another drive.
        return absolute.as_uri()
    # As bytes, so that a name that is not UTF-8 is linked too.
    return quote(os.fsencode(Path(relative).as_posix()))


def _cut(page: Image.Image, element: Element) -> tuple[Image.Image, bool]:
    """The picture of ``element`` on the image of its page, and whether it was
    scaled down."""
    width, height = page.size
    x0, y0, x1, y1 = element.bounding_box
    # Rounded first, so that a hair over a whole pixel does not take the next.
    box = (
        round(x0 * width, 3),
        round(y0 * height, 3),
        round(x1 * width, 3),
        round(y1 * height, 3),
    )
    picture = crop_region(page, box)
    # A grey or CMYK profile is not for this picture, which is RGB.
    profile = picture.info.get("icc_profile")
    if profile is not None and profile[16:20] != b"RGB ":
        del picture.info["icc_profile"]
    area = picture.width * picture.height
    if area <= MAX_FIGURE_PIXELS:
        return picture, False
    scale = math.sqrt(MAX_FIGURE_PIXELS / area)
    size = (max(1, int(picture.width * scale)), max(1, int(picture.height * scale)))
    picture.thumbnail(size, Image.Resampling.LANCZOS)
    return picture, True


def _write_new(path: Path, data: bytes) -> None:
    """``data`` at ``path``, which must not be there; nothing is left there if it
    cannot be written."""
    stream = path.open("xb")
    try:
        with stream:
            stream.write(data)
    except BaseException:
        path.unlink(missing_ok=True)
        raise


def _write_manifest(path: Path, figures: Figures) -> None:
    _write_new(path, (figures.model_dump_json(indent=2) + "\n").encode())


def _caption(figure: Element, shown: Sequence[Element], place: int) -> str | None:
    """The ID of the caption beside ``figure`` in ``shown``, the elements in the
    order the Markdown shows them, where it stands at ``place``."""
    beside = [
        one
        # The one after first, which is kept if both are as near.
        for one in (*shown[place + 1 : place + 2], *shown[max(place - 1, 0) : place])
        if one.page == figure.page and one.type is ElementType.CAPTION
    ]
    if not beside:
        return None

    def gap(caption: Element) -> float:
        _, top, _, bottom = figure.bounding_box
        _, above, _, below = caption.bounding_box
        return max(above - bottom, top - below, 0.0)

    return min(beside, key=gap).id
