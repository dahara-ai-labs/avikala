"""Each figure of a result saved as a picture, when asked for.

``save_figures`` cuts every figure that has a line in the Markdown from a fresh
rendering of its page, by the element's box, which is in the coordinates of the
page as displayed. It writes one PNG for each, and ``figures.json``, which ties
each file to its element, page, box and caption and says what was not saved.
``figure_links`` gives the links that ``to_markdown`` puts on the figures' lines.

A file's name is made of the page's number and the element's position, and of
nothing in the document. No file that is there is written over.
"""

import math
import os
import re
from collections.abc import Sequence
from itertools import groupby
from pathlib import Path
from urllib.parse import quote

from PIL import Image
from pydantic import BaseModel, ConfigDict

from slm_ocr.pipeline.documents import (
    DocumentConfig,
    DocumentError,
    open_document,
)
from slm_ocr.pipeline.figure_lines import figure_kind
from slm_ocr.pipeline.markdown import (
    FURNITURE_PICTURE_LABELS,
    has_figure_line,
    shown_elements,
)
from slm_ocr.pipeline.recognition import crop_region
from slm_ocr.result import Element, ElementType, Result

MANIFEST = "figures.json"

MAX_FIGURE_PIXELS = 4_000_000
"""A figure with more is scaled down. An A4 page at 200 DPI has fewer."""

MAX_FIGURES_PER_PAGE = 100
"""So a document gives at most this many files for each page it may have."""

_FIGURE_FILE = re.compile(r"p[0-9]+-[0-9]+\.png")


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
    pictures_in_headers_and_footers: int
    """Pictures of the page furniture that have no line, and so are not saved."""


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
    there = next(path for path in (directory, *directory.parents) if path.exists())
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


def save_figures(
    data: bytes,
    result: Result,
    directory: Path,
    config: DocumentConfig | None = None,
) -> Figures:
    """Save the figures of ``result``, of the document in ``data``, in
    ``directory``, and write ``figures.json`` there.

    ``config`` is what the document was parsed with. A figure that cannot be
    saved is in ``not_saved``, and the others are saved all the same. Raises
    ``FiguresError`` for a folder that cannot be used, before anything is
    written, or if the list cannot be written; ``DocumentError`` for a document
    that cannot be opened; and ``OSError`` if the folder cannot be made.
    """
    check_figures_directory(directory)
    document = open_document(data, config or DocumentConfig())
    directory.mkdir(parents=True, exist_ok=True)
    shown = shown_elements(result.elements)
    figures = sorted(
        (element for element in shown if has_figure_line(element)),
        key=lambda element: (element.page, element.reading_order),
    )
    saved: list[SavedFigure] = []
    unsaved: list[UnsavedFigure] = []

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
                reason = f"the page has more than {MAX_FIGURES_PER_PAGE} figures"
                not_saved(element, reason)
            else:
                wanted.append(element)
        if not wanted:
            continue
        if number > len(document.pages):
            for element in wanted:
                not_saved(element, "the document has no such page")
            continue
        try:
            page = document.render(number).image
        except DocumentError as error:
            for element in wanted:
                not_saved(element, str(error))
            continue
        for element in wanted:
            picture, scaled_down = _cut(page, element)
            name = f"{element.id}.png"
            try:
                _write_picture(directory / name, picture)
            except (OSError, ValueError) as error:
                reason = getattr(error, "strerror", None)
                not_saved(element, reason or "the picture could not be written")
                continue
            saved.append(
                SavedFigure(
                    file=name,
                    element_id=element.id,
                    page=element.page,
                    bounding_box=element.bounding_box,
                    kind=figure_kind(element).lower(),
                    caption_element_id=_caption(element, shown),
                    width=picture.width,
                    height=picture.height,
                    scaled_down=scaled_down,
                )
            )
    written = Figures(
        figures=tuple(saved),
        not_saved=tuple(unsaved),
        pictures_in_headers_and_footers=sum(
            element.layout_label in FURNITURE_PICTURE_LABELS
            and not has_figure_line(element)
            for element in result.elements
        ),
    )
    try:
        _write_manifest(directory / MANIFEST, written)
    except OSError as error:
        raise FiguresListError(written, error) from error
    return written


def figure_links(figures: Figures, directory: Path, markdown: Path) -> dict[str, str]:
    """By element ID, the link to each picture saved in ``directory`` from the
    Markdown file ``markdown``, percent-encoded."""
    start = os.path.abspath(markdown.parent)  # noqa: PTH100 - links are textual
    return {
        figure.element_id: _link(directory / figure.file, start)
        for figure in figures.figures
    }


def _link(file: Path, start: str) -> str:
    absolute = Path(os.path.abspath(file))  # noqa: PTH100 - links are textual
    try:
        relative = os.path.relpath(absolute, start)
    except ValueError:  # On Windows, a file on another drive.
        return absolute.as_uri()
    return quote(Path(relative).as_posix())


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
    area = picture.width * picture.height
    if area <= MAX_FIGURE_PIXELS:
        return picture, False
    scale = math.sqrt(MAX_FIGURE_PIXELS / area)
    size = (max(1, int(picture.width * scale)), max(1, int(picture.height * scale)))
    picture.thumbnail(size, Image.Resampling.LANCZOS)
    return picture, True


def _write_picture(path: Path, picture: Image.Image) -> None:
    """``picture`` at ``path``, which must not be there; nothing is left there if
    it cannot be written."""
    stream = path.open("xb")
    try:
        with stream:
            picture.save(stream, format="PNG")
    except BaseException:
        path.unlink(missing_ok=True)
        raise


def _write_manifest(path: Path, figures: Figures) -> None:
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(figures.model_dump_json(indent=2) + "\n")


def _caption(figure: Element, shown: Sequence[Element]) -> str | None:
    """The ID of the caption beside ``figure`` in ``shown``, the elements in the
    reading order without the page furniture."""
    place = next(number for number, one in enumerate(shown) if one is figure)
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
