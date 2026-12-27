"""A box lies where what it bounds is printed (C306, C307).

Our own documents have rectangles printed at known places, on pages turned by 0,
90, 180 and 270 degrees, with a crop box away from the origin, and as images in
each of the eight orientations. Where each rectangle shows is worked out here, from
the geometry of PDF and EXIF and nothing of the app. In a screenshot of the app, the
edge of the printed rectangle is found without the overlay, and the middle of the
overlay's outline with it, side by side, at 50, 100 and 200 %. The two must be
within 1 CSS pixel of each other. A failure is drawn to
``test-results/fit/``.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path

import numpy as np
import pytest
from numpy.typing import NDArray
from PIL import Image, ImageDraw
from playwright.sync_api import Page, expect

from browser.conftest import RESULTS, Open, Tab
from browser.viewer_support import open_document, part
from opened_support import element, files, pdf
from webapp_support import running

# Each page's rectangles, where they show on it: x0, y0, x1, y1 as fractions, the
# origin top left. They lie apart and unevenly, so that a turn or a flip of the
# page cannot bring one onto another.
_PLACES = ((0.12, 0.10, 0.45, 0.22), (0.55, 0.68, 0.90, 0.80))
_ZOOMS = {0.5: ("Smaller", 2), 1: ("Fit", 0), 2: ("Larger", 3)}
# The outline's colour here, which nothing else on the screen has.
_OUTLINE = "#ff00ff"

type Box = tuple[float, float, float, float]
type Pixels = NDArray[np.float64]


@dataclass(frozen=True)
class Drawn:
    """A document, and of each page the boxes of its printed rectangles."""

    content: bytes
    name: str
    pages: list[list[Box]]


def _user_space(x: float, y: float, rotation: int, crop: Box) -> tuple[float, float]:
    """Where a point that shows at fractions (x, y) is drawn, in PDF user space,
    on a page with this crop box and turned this far clockwise."""
    cx0, cy0, cx1, cy1 = crop
    width, height = cx1 - cx0, cy1 - cy0
    turned = rotation in (90, 270)
    shown_x = x * (height if turned else width)
    shown_y = y * (width if turned else height)
    # Back to the page as it lies unturned, origin top left.
    u, v = {
        0: (shown_x, shown_y),
        90: (shown_y, height - shown_x),
        180: (width - shown_x, height - shown_y),
        270: (width - shown_y, shown_x),
    }[rotation]
    return cx0 + u, cy0 + (height - v)


def _page(rotation: int, media: Box, crop: Box) -> str:
    drawing = ["0 0 1 rg"]
    for x0, y0, x1, y1 in _PLACES:
        (ax, ay), (bx, by) = (
            _user_space(x0, y0, rotation, crop),
            _user_space(x1, y1, rotation, crop),
        )
        drawing.append(
            f"{min(ax, bx)} {min(ay, by)} {abs(bx - ax)} {abs(by - ay)} re f"
        )
    boxes = " ".join(map(str, media))
    cropped = " ".join(map(str, crop))
    entries = f"/MediaBox [{boxes}] /CropBox [{cropped}] /Rotate {rotation}"
    return f"{entries}\n%%\n" + "\n".join(drawing)


def _turned() -> Drawn:
    whole = (0.0, 0.0, 600.0, 800.0)
    pages = [_page(rotation, whole, whole) for rotation in (0, 90, 180, 270)]
    return Drawn(pdf(pages), "turned.pdf", [list(_PLACES)] * 4)


def _cropped() -> Drawn:
    media = (0.0, 0.0, 900.0, 1100.0)
    crop = (130.0, 170.0, 730.0, 970.0)
    pages = [_page(rotation, media, crop) for rotation in (0, 90)]
    return Drawn(pdf(pages), "cropped.pdf", [list(_PLACES)] * 2)


def _stored(shown: NDArray[np.uint8], orientation: int) -> NDArray[np.uint8]:
    """The pixels a file of this EXIF orientation holds for a picture that shows
    as ``shown``. EXIF says which side of the picture the file's first row is,
    and which its first column."""
    across = shown.swapaxes
    return {
        1: lambda: shown,  # top, left
        2: lambda: shown[:, ::-1],  # top, right
        3: lambda: shown[::-1, ::-1],  # bottom, right
        4: lambda: shown[::-1],  # bottom, left
        5: lambda: across(0, 1),  # left, top
        6: lambda: shown[:, ::-1].swapaxes(0, 1),  # right, top
        7: lambda: shown[::-1, ::-1].swapaxes(0, 1),  # right, bottom
        8: lambda: shown[::-1].swapaxes(0, 1),  # left, bottom
    }[orientation]()


def _image(orientation: int) -> Drawn:
    width, height = 1200, 1600
    shown = np.full((height, width, 3), 255, dtype=np.uint8)
    boxes: list[Box] = []
    for x0, y0, x1, y1 in _PLACES:
        left, top = round(x0 * width), round(y0 * height)
        right, bottom = round(x1 * width), round(y1 * height)
        shown[top:bottom, left:right] = (0, 0, 255)
        boxes.append((left / width, top / height, right / width, bottom / height))
    written = BytesIO()
    exif = Image.Exif()
    exif[0x0112] = orientation
    Image.fromarray(np.ascontiguousarray(_stored(shown, orientation))).save(
        written, "JPEG", quality=100, subsampling=0, exif=exif.tobytes()
    )
    return Drawn(written.getvalue(), f"orientation-{orientation}.jpg", [boxes])


_DOCUMENTS = {
    "turned": _turned,
    "cropped": _cropped,
    **{f"orientation-{n}": (lambda n=n: _image(n)) for n in range(1, 9)},
}


def _app_of(folder: Path, drawn: Drawn, shift: tuple[float, float] = (0, 0)):
    """The files of ``drawn`` and its result, whose boxes are moved by ``shift``."""
    dx, dy = shift
    elements = [
        element(at, number, bounding_box=[x0 + dx, y0 + dy, x1 + dx, y1 + dy])
        for number, boxes in enumerate(drawn.pages, start=1)
        for at, (x0, y0, x1, y1) in enumerate(boxes)
    ]
    return files(folder, drawn.content, elements, name=drawn.name)


def _set_zoom(page: Page, zoom: float) -> None:
    fit = page.locator(".zoom .fit")
    if fit.text_content() != "Fit":
        fit.click()
    button, presses = _ZOOMS[zoom]
    for _ in range(presses):
        page.get_by_role("button", name=button, exact=True).click()
    expect(fit).to_have_text("Fit" if zoom == 1 else f"{round(zoom * 100)} %")


# Scroll the pages so that the box is in the middle, and say where the page's frame
# then is.
_CENTRE = """([number, box]) => {
  const pane = document.querySelector(".pages");
  const paper = document.querySelector(`.paper[data-page="${number}"]`);
  const view = pane.getBoundingClientRect();
  let sheet = paper.getBoundingClientRect();
  pane.scrollTop += sheet.top + ((box[1] + box[3]) / 2) * sheet.height
    - (view.top + view.height / 2);
  pane.scrollLeft += sheet.left + ((box[0] + box[2]) / 2) * sheet.width
    - (view.left + view.width / 2);
  sheet = paper.getBoundingClientRect();
  return [sheet.left, sheet.top, sheet.width, sheet.height];
}"""

# Whether the page's picture is there, about as wide as it is shown.
_SHARP = """(number) => {
  const image = document.querySelector(`.paper[data-page="${number}"] img`);
  const wanted = Math.min(1100, image?.parentElement.clientWidth);
  return Boolean(image?.complete) && image.naturalWidth >= wanted;
}"""

# What lies over the page: the boxes, the ribbon and the buttons.
_OVERLAY = """(shown) => {
  for (const node of document.querySelectorAll(".boxes, .bands, .zoom")) {
    node.style.visibility = shown.includes(node.classList[0]) ? "" : "hidden";
  }
}"""


def _screen(tab: Tab) -> Pixels:
    violations = len(tab.violations())
    errors = len(tab.errors)
    content = tab.page.screenshot()
    # To take one, Playwright's WebKit adds a style, which the policy refuses.
    tab.page.evaluate(f"window.__violations.length = {violations}")
    del tab.errors[errors:]
    return np.asarray(Image.open(BytesIO(content)).convert("RGB"), dtype=np.float64)


def _edges(
    printed: Pixels, outlined: Pixels, sheet: Sequence[float], box: Box
) -> list[tuple[str, float, float | None]]:
    """For each side of the box: where the printed rectangle's edge is, and where
    the middle of the outline is, along a line across the side's middle."""
    left, top, width, height = sheet
    x0, x1 = left + box[0] * width, left + box[2] * width
    y0, y1 = top + box[1] * height, top + box[3] * height
    middle_x, middle_y = int((x0 + x1) / 2), int((y0 + y1) / 2)
    found: list[tuple[str, float, float | None]] = []
    for side, along, expected, inward in [
        ("left", "x", x0, 1),
        ("right", "x", x1, -1),
        ("top", "y", y0, 1),
        ("bottom", "y", y1, -1),
    ]:
        start = int(expected) - 12
        line = (
            (slice(middle_y, middle_y + 1), slice(start, start + 25))
            if along == "x"
            else (slice(start, start + 25), slice(middle_x, middle_x + 1))
        )
        # How much of each pixel is the blue rectangle, on white: its red is gone.
        covered = (255 - printed[line][..., 0].ravel()) / 255
        inside = float(covered.sum())
        edge = start + len(covered) - inside if inward > 0 else start + inside
        # How much of each pixel is the outline's magenta: red without green.
        drawn = np.clip(
            (outlined[line][..., 0] - outlined[line][..., 1]).ravel() / 255, 0, 1
        )
        middle = None
        if drawn.sum() > 1.5:
            places = start + np.arange(len(drawn)) + 0.5
            middle = float((drawn * places).sum() / drawn.sum())
        found.append((side, edge, middle))
    return found


def _draw_failure(
    name: str,
    outlined: Pixels,
    sheet: Sequence[float],
    box: Box,
    edges: list[tuple[str, float, float | None]],
) -> Path:
    """The part of the screen around the box, four times as large, with the printed
    edges as green lines and the middle of the outline as red ones."""
    left, top, width, height = sheet
    area = (
        max(0, int(left + box[0] * width) - 20),
        max(0, int(top + box[1] * height) - 20),
        min(outlined.shape[1], int(left + box[2] * width) + 20),
        min(outlined.shape[0], int(top + box[3] * height) + 20),
    )
    picture = Image.fromarray(outlined.astype(np.uint8)).crop(area)
    picture = picture.resize(
        (picture.width * 4, picture.height * 4), Image.Resampling.NEAREST
    )
    draw = ImageDraw.Draw(picture)
    for side, printed, middle in edges:
        for at, colour in ((printed, (0, 160, 0)), (middle, (230, 0, 0))):
            if at is None:
                continue
            if side in ("left", "right"):
                x = (at - area[0]) * 4
                draw.line([(x, 0), (x, picture.height)], fill=colour, width=1)
            else:
                y = (at - area[1]) * 4
                draw.line([(0, y), (picture.width, y)], fill=colour, width=1)
    path = RESULTS / "fit" / f"{name}.png"
    path.parent.mkdir(parents=True, exist_ok=True)
    picture.save(path)
    return path


def _misfits(tab: Tab, drawn: Drawn, label: str) -> list[str]:
    """Every side of every box, at every size, whose outline is more than 1 CSS
    pixel from what is printed."""
    page = tab.page
    page.evaluate(
        "(colour) => document.documentElement.style.setProperty("
        "'--page-selected', colour)",
        _OUTLINE,
    )
    failures: list[str] = []
    for zoom in _ZOOMS:
        _set_zoom(page, zoom)
        for number, boxes in enumerate(drawn.pages, start=1):
            page.locator(f'.thumb[data-page="{number}"]').dispatch_event("click")
            for at, box in enumerate(boxes):
                page.locator(part(page, number, at)).click()
                expect(page.locator(".boxes g.chosen")).to_have_count(1)
                page.wait_for_function(_SHARP, arg=number)
                sheet: list[float] = page.evaluate(_CENTRE, [number, list(box)])
                page.evaluate(_OVERLAY, [])
                printed = _screen(tab)
                page.evaluate(_OVERLAY, ["boxes"])
                outlined = _screen(tab)
                page.evaluate(_OVERLAY, ["boxes", "bands", "zoom"])
                edges = _edges(printed, outlined, sheet, box)
                wrong = [
                    f"{side} "
                    + (
                        "has no outline"
                        if middle is None
                        else f"is {middle - edge:+.2f} px off"
                    )
                    for side, edge, middle in edges
                    if middle is None or abs(middle - edge) > 1
                ]
                if wrong:
                    name = f"{label}-{round(zoom * 100)}-page{number}-box{at}"
                    path = _draw_failure(name, outlined, sheet, box, edges)
                    failures.append(f"{name}: {', '.join(wrong)}; see {path}")
    return failures


@pytest.mark.parametrize("kind", _DOCUMENTS)
def test_every_outline_lies_on_what_is_printed(
    open_tab: Open, browser_name: str, tmp_path: Path, kind: str
) -> None:
    drawn = _DOCUMENTS[kind]()
    tab = open_tab()
    with running(opened=_app_of(tmp_path, drawn)) as app:
        open_document(tab, app, "opened")
        failures = _misfits(tab, drawn, f"{browser_name}-{kind}")

    assert not failures, "\n".join(failures)
    assert tab.errors == []


@pytest.mark.parametrize("axis", ["x", "y"])
def test_a_box_shifted_by_two_pixels_does_not_fit(
    open_tab: Open, browser_name: str, tmp_path: Path, axis: str
) -> None:
    """The check itself: a box moved by 2 CSS pixels at 100 % is caught, and
    drawn."""
    drawn = _turned()
    drawn = Drawn(drawn.content, drawn.name, drawn.pages[:1])
    tab = open_tab()
    with running(opened=_app_of(tmp_path, drawn)) as app:
        page = open_document(tab, app, "opened")
        sheet = page.locator('.paper[data-page="1"]').bounding_box()
    assert sheet
    shift = (2 / sheet["width"], 0.0) if axis == "x" else (0.0, 2 / sheet["height"])
    shifted = open_tab()
    with running(opened=_app_of(tmp_path, drawn, shift)) as app:
        open_document(shifted, app, "opened")
        failures = _misfits(shifted, drawn, f"{browser_name}-shifted-{axis}")

    at_fit = [line for line in failures if f"-shifted-{axis}-100-" in line]
    assert len(at_fit) == 2, failures
    sides = ("left", "right") if axis == "x" else ("top", "bottom")
    assert all(f"{side} is +" in line for line in at_fit for side in sides), at_fit
    assert all(Path(line.rpartition("see ")[2]).is_file() for line in at_fit)
