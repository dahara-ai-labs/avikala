"""Each figure saved as a picture (#261).

Every document here is made up.
"""

import json
import os
import re
import subprocess
import sys
import time
from collections.abc import Callable, Generator, Sequence
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from typing import IO, cast
from urllib.parse import unquote

import pytest
from markdown_it import MarkdownIt
from PIL import Image, ImageDraw, ImageFont

from avikala.local.engine import Local
from avikala.pipeline import cli, figure_files, layout_onnx, recognition
from avikala.pipeline.documents import Document, UnreadableDocumentError
from avikala.pipeline.figure_files import (
    MANIFEST,
    FiguresError,
    FiguresListError,
    check_figures_directory,
    figure_links,
    save_figures,
)
from avikala.pipeline.figure_lines import FIGURE_LINE
from avikala.pipeline.layout import Region
from avikala.pipeline.markdown import to_markdown
from avikala.pipeline.parsing import Pipeline
from avikala.pipeline.recognition import (
    RecognisedText,
    Recognition,
    RecognitionKind,
    RegionRef,
)
from avikala.result import (
    SCHEMA_VERSION,
    Element,
    ElementError,
    ElementStatus,
    ElementType,
    Page,
    PageUnit,
    Result,
)
from engine_server_support import Answer, Asked, engine_server, reads
from local_engine_support import file_server, stand_in_installed
from pipeline_support import ScriptedRecogniser, StandInLayout, pipeline_config
from test_pipeline_figures import page_of_figures

RED = (220, 20, 20)
BOX = (0.1, 0.2, 0.5, 0.6)


def element(
    element_type: ElementType = ElementType.FIGURE,
    *,
    position: int = 1,
    page: int = 1,
    label: str | None = "image",
    box: tuple[float, float, float, float] = BOX,
    text: str = "",
    identifier: str | None = None,
    failed: bool = False,
) -> Element:
    return Element(
        id=identifier or f"p{page}-{position}",
        type=element_type,
        layout_label=label,
        page=page,
        bounding_box=box,
        reading_order=1000 * page + position,
        status=ElementStatus.FAILED if failed else ElementStatus.SUCCEEDED,
        text=None if failed else text,
        error=ElementError(message="the engine did not answer") if failed else None,
    )


def result(elements: Sequence[Element], pages: int = 1) -> Result:
    return Result(
        schema_version=SCHEMA_VERSION,
        pages=tuple(
            Page(number=number, width=200, height=200, unit=PageUnit.PIXEL)
            for number in range(1, pages + 1)
        ),
        markdown=to_markdown(elements),
        elements=tuple(elements),
    )


def png(image: Image.Image) -> bytes:
    out = BytesIO()
    image.save(out, format="PNG")
    return out.getvalue()


def picture() -> bytes:
    """A page 200 pixels a side, white but for a red square in ``BOX``."""
    page = Image.new("RGB", (200, 200), "white")
    ImageDraw.Draw(page).rectangle((20, 40, 99, 119), fill=RED)
    return png(page)


def picture_pdf(pages: int) -> bytes:
    """``picture`` as a PDF of so many pages."""
    page = Image.open(BytesIO(picture()))
    out = BytesIO()
    page.save(out, format="PDF", save_all=True, append_images=[page] * (pages - 1))
    return out.getvalue()


def all_red(path: Path) -> bool:
    with Image.open(path) as image:
        raw = image.convert("RGB").tobytes()
    pixels = [raw[at : at + 3] for at in range(0, len(raw), 3)]
    # A pixel on the edge of what is cut can be of the paper.
    red = sum(r > 180 and g < 90 and b < 90 for r, g, b in pixels)
    return red >= 0.95 * len(pixels)


def test_each_figure_has_its_file_tied_to_its_element_page_box_and_caption(
    tmp_path: Path,
) -> None:
    elements = [
        element(label="chart"),
        element(ElementType.CAPTION, position=2, label="figure_title", text="Fig 1"),
        element(position=3, label="seal"),
        element(ElementType.PARAGRAPH, position=4, label="text", text="Words."),
        element(position=5, failed=True),
    ]
    directory = tmp_path / "figures"

    saved = save_figures(picture(), result(elements), directory)

    assert sorted(path.name for path in directory.iterdir()) == [
        MANIFEST,
        "p1-1.png",
        "p1-3.png",
        "p1-5.png",
    ]
    assert all_red(directory / "p1-1.png")
    with Image.open(directory / "p1-1.png") as image:
        assert image.size == (80, 80)
    manifest = json.loads((directory / MANIFEST).read_text("utf-8"))
    assert manifest == saved.model_dump(mode="json")
    assert manifest["figures"][0] == {
        "file": "p1-1.png",
        "element_id": "p1-1",
        "page": 1,
        "bounding_box": list(BOX),
        "kind": "chart",
        "caption_element_id": "p1-2",
        "width": 80,
        "height": 80,
        "scaled_down": False,
    }
    assert [one["caption_element_id"] for one in manifest["figures"]] == [
        "p1-2",
        "p1-2",  # The one caption is beside both.
        None,
    ]
    assert manifest["not_saved"] == []


def test_of_two_captions_the_nearer_is_the_figures(tmp_path: Path) -> None:
    elements = [
        element(ElementType.CAPTION, label="figure_title", box=(0, 0, 1, 0.05)),
        element(position=2),
        element(
            ElementType.CAPTION,
            position=3,
            label="figure_title",
            box=(0.1, 0.62, 0.5, 0.65),
        ),
    ]

    saved = save_figures(picture(), result(elements), tmp_path / "f")

    assert [one.caption_element_id for one in saved.figures] == ["p1-3"]


def test_the_pictures_of_headers_and_footers_are_saved_with_the_others(
    tmp_path: Path,
) -> None:
    elements = [
        element(ElementType.PAGE_HEADER, label="header_image"),
        element(ElementType.PAGE_FOOTER, label="footer_image", position=2),
        element(position=3, label="aside_text"),
    ]

    saved = save_figures(picture(), result(elements), tmp_path / "f")

    assert [(one.element_id, one.kind) for one in saved.figures] == [
        ("p1-1", "figure"),
        ("p1-2", "figure"),
    ]
    links = figure_links(saved, tmp_path / "f", tmp_path / "r.md")
    assert to_markdown(elements, links).split("\n\n") == [
        "[Figure p1-1 on page 1: content not read, in the header or footer]"
        "(f/p1-1.png)",
        "[Figure p1-2 on page 1: content not read, in the header or footer]"
        "(f/p1-2.png)\n",
    ]
    assert sorted(path.name for path in (tmp_path / "f").iterdir()) == [
        MANIFEST,
        "p1-1.png",
        "p1-2.png",
    ]


def test_a_header_picture_s_label_mapped_to_the_body_saves_no_picture(
    tmp_path: Path,
) -> None:
    mapped = element(ElementType.PARAGRAPH, label="header_image", text="Words.")

    saved = save_figures(picture(), result([mapped]), tmp_path / "f")

    assert (saved.figures, saved.not_saved) == ((), ())
    assert to_markdown([mapped], {"p1-1": "f/p1-1.png"}) == "Words.\n"


@pytest.mark.parametrize(
    "identifier", ["../p1-1", "p1-1/../../x", "figure", "p2-1", "p1-1\n"]
)
def test_a_file_name_is_never_one_that_an_element_chose(
    identifier: str, tmp_path: Path
) -> None:
    directory = tmp_path / "figures"

    saved = save_figures(picture(), result([element(identifier=identifier)]), directory)

    assert saved.figures == ()
    assert [one.element_id for one in saved.not_saved] == [identifier]
    assert [path.name for path in tmp_path.rglob("*")] == ["figures", MANIFEST]


@pytest.mark.parametrize("name", ["p1-1.png", "p7-30.png", MANIFEST])
def test_a_folder_that_holds_figures_is_refused_and_left_as_it_is(
    name: str, tmp_path: Path
) -> None:
    (tmp_path / name).write_text("an earlier parse's")

    with pytest.raises(FiguresError, match="empty or new folder"):
        check_figures_directory(tmp_path)
    with pytest.raises(FiguresError):
        save_figures(picture(), result([element()]), tmp_path)

    assert [path.name for path in tmp_path.iterdir()] == [name]
    assert (tmp_path / name).read_text() == "an earlier parse's"


def test_a_folder_with_other_files_is_used(tmp_path: Path) -> None:
    (tmp_path / "notes.txt").write_text("mine")

    check_figures_directory(tmp_path)
    save_figures(picture(), result([element()]), tmp_path)

    assert sorted(path.name for path in tmp_path.iterdir()) == [
        MANIFEST,
        "notes.txt",
        "p1-1.png",
    ]


def test_a_folder_that_cannot_be_written_to_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def no(path: object, mode: int) -> bool:
        return False

    monkeypatch.setattr("os.access", no)

    with pytest.raises(FiguresError, match="cannot be written to"):
        check_figures_directory(tmp_path / "figures")


@pytest.mark.skipif(sys.platform == "win32", reason="needs a symbolic link")
def test_a_link_that_points_at_nothing_is_refused(tmp_path: Path) -> None:
    (tmp_path / "figures").symlink_to(tmp_path / "nowhere")

    for path in (tmp_path / "figures", tmp_path / "figures" / "inner"):
        with pytest.raises(FiguresError, match="not a folder"):
            check_figures_directory(path)


@pytest.mark.skipif(sys.platform == "win32", reason="needs a symbolic link")
def test_a_link_is_to_where_the_pictures_are_through_symbolic_links(
    tmp_path: Path,
) -> None:
    (tmp_path / "deep" / "er").mkdir(parents=True)
    (tmp_path / "lk").symlink_to(tmp_path / "deep" / "er")
    directory = tmp_path / "lk" / ".." / "pics"

    saved = save_figures(picture(), result([element()]), directory)

    assert (tmp_path / "deep" / "pics" / "p1-1.png").is_file()
    assert figure_links(saved, directory, tmp_path / "r.md") == {
        "p1-1": "deep/pics/p1-1.png"
    }


@pytest.mark.skipif(sys.platform != "linux", reason="needs a name that is not UTF-8")
def test_a_folder_whose_name_is_not_utf_8_is_linked(tmp_path: Path) -> None:
    directory = tmp_path / os.fsdecode(b"f\xff")

    saved = save_figures(picture(), result([element()]), directory)

    assert figure_links(saved, directory, tmp_path / "r.md") == {
        "p1-1": "f%FF/p1-1.png"
    }


def test_a_path_that_is_a_file_or_lies_under_one_is_refused(tmp_path: Path) -> None:
    (tmp_path / "a-file").write_text("x")

    for path in (tmp_path / "a-file", tmp_path / "a-file" / "figures"):
        with pytest.raises(FiguresError, match="not a folder"):
            check_figures_directory(path)


def test_a_figure_of_too_many_pixels_is_scaled_down(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(figure_files, "MAX_FIGURE_PIXELS", 1000)

    saved = save_figures(
        picture(), result([element(box=(0, 0, 1, 0.5))]), tmp_path / "f"
    )

    [one] = saved.figures
    assert one.scaled_down
    assert one.width * one.height <= 1000
    assert one.width == 2 * one.height
    with Image.open(tmp_path / "f" / one.file) as image:
        assert image.size == (one.width, one.height)


def test_a_page_has_at_most_so_many_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(figure_files, "MAX_FIGURES_PER_PAGE", 2)
    elements = [element(position=place) for place in (1, 2, 3)]

    saved = save_figures(picture(), result(elements), tmp_path / "f")

    assert [one.element_id for one in saved.figures] == ["p1-1", "p1-2"]
    assert [(one.element_id, one.reason) for one in saved.not_saved] == [
        ("p1-3", "the page has more than 2 figures")
    ]


class _Full(BytesIO):
    """A file on a disk that fills up half way through a write."""

    def __init__(self, opened: IO[bytes]) -> None:
        super().__init__()
        self.opened = opened

    def write(self, data: object) -> int:
        self.opened.write(bytes(cast("bytes", data))[:4])
        raise OSError(28, "No space left on device")

    def close(self) -> None:
        self.opened.close()
        super().close()


def disk_full_for(monkeypatch: pytest.MonkeyPatch, name: str) -> None:
    opened = cast("Callable[..., IO[bytes]]", Path.open)

    def open_(path: Path, mode: str = "r", *args: object, **kwargs: object) -> object:
        stream = opened(path, mode, *args, **kwargs)
        return _Full(stream) if path.name == name and "x" in mode else stream

    monkeypatch.setattr(Path, "open", open_)


def test_a_figure_that_cannot_be_written_is_told_and_the_others_saved(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    disk_full_for(monkeypatch, "p1-2.png")
    elements = [element(position=place) for place in (1, 2, 3)]

    saved = save_figures(picture(), result(elements), tmp_path)

    assert [one.element_id for one in saved.figures] == ["p1-1", "p1-3"]
    assert [(one.element_id, one.reason) for one in saved.not_saved] == [
        ("p1-2", "No space left on device")
    ]
    assert not (tmp_path / "p1-2.png").exists()


def test_a_list_of_pictures_is_written_whole_or_not_at_all(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    disk_full_for(monkeypatch, MANIFEST)

    with pytest.raises(FiguresListError, match="list was not written") as caught:
        save_figures(picture(), result([element()]), tmp_path)

    assert [one.element_id for one in caught.value.figures.figures] == ["p1-1"]
    assert [path.name for path in tmp_path.iterdir()] == ["p1-1.png"]


@pytest.mark.parametrize(
    "box",
    [(0.999999, 0.2, 1.0, 0.6), (0.5, 0.2, 0.5000001, 0.6), (0.1, 0.999999, 0.5, 1.0)],
)
def test_a_box_that_covers_no_pixel_loses_only_its_picture(
    box: tuple[float, float, float, float], tmp_path: Path
) -> None:
    elements = [element(box=box), element(position=2)]

    saved = save_figures(picture(), result(elements), tmp_path)

    assert [one.element_id for one in saved.figures] == ["p1-2"]
    assert [(one.element_id, one.reason) for one in saved.not_saved] == [
        ("p1-1", "its box covers no pixel of the page")
    ]


def test_a_picture_there_is_no_memory_for_loses_only_itself(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cut = recognition.crop_region
    calls: list[object] = []

    def once(image: Image.Image, box: tuple[float, float, float, float]) -> Image.Image:
        calls.append(box)
        if len(calls) == 1:
            raise MemoryError
        return cut(image, box)

    monkeypatch.setattr("avikala.pipeline.figure_files.crop_region", once)

    saved = save_figures(picture(), result([element(), element(position=2)]), tmp_path)

    assert [one.element_id for one in saved.figures] == ["p1-2"]
    assert [one.element_id for one in saved.not_saved] == ["p1-1"]


def test_a_document_has_at_most_so_many_pictures(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(figure_files, "MAX_FIGURES_PER_DOCUMENT", 2)
    elements = [element(), element(position=2), element(position=1, page=2)]
    elements.append(element(position=3))

    saved = save_figures(picture(), result(elements, pages=2), tmp_path / "f")

    assert [one.element_id for one in saved.figures] == ["p1-1", "p1-2"]
    assert [(one.element_id, one.reason) for one in saved.not_saved] == [
        ("p1-3", "the document has more than 2 figures"),
        ("p2-1", "the document has more than 2 figures"),
    ]


def test_the_pictures_of_a_document_take_at_most_so_many_bytes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    save_figures(picture(), result([element()]), tmp_path / "one")
    size = (tmp_path / "one" / "p1-1.png").stat().st_size
    monkeypatch.setattr(figure_files, "MAX_FIGURE_BYTES_PER_DOCUMENT", 2 * size)
    elements = [element(position=place) for place in (1, 2, 3, 4)]

    saved = save_figures(picture(), result(elements), tmp_path / "f")

    assert [one.element_id for one in saved.figures] == ["p1-1", "p1-2"]
    reason = f"the document's pictures would be over {2 * size:,} bytes"
    assert [(one.element_id, one.reason) for one in saved.not_saved] == [
        ("p1-3", reason),
        ("p1-4", reason),
    ]
    assert sorted(path.name for path in (tmp_path / "f").iterdir()) == [
        MANIFEST,
        "p1-1.png",
        "p1-2.png",
    ]


# What ``save_figures`` wrote of this before it took limits: without them, and so
# for ``avikala parse --figures``, it is the same to the byte.
_LISTED = """{
  "figures": [
    {
      "file": "p1-1.png",
      "element_id": "p1-1",
      "page": 1,
      "bounding_box": [
        0.1,
        0.2,
        0.5,
        0.6
      ],
      "kind": "figure",
      "caption_element_id": null,
      "width": 80,
      "height": 80,
      "scaled_down": false
    },
    {
      "file": "p1-2.png",
      "element_id": "p1-2",
      "page": 1,
      "bounding_box": [
        0.1,
        0.2,
        0.5,
        0.6
      ],
      "kind": "figure",
      "caption_element_id": null,
      "width": 80,
      "height": 80,
      "scaled_down": false
    }
  ],
  "not_saved": []
}
"""


def test_without_limits_what_is_written_is_as_it_was(tmp_path: Path) -> None:
    elements = [element(), element(position=2, failed=True)]

    save_figures(picture(), result(elements), tmp_path / "f")

    assert (tmp_path / "f" / MANIFEST).read_text() == _LISTED


def test_a_caller_can_hold_the_pictures_to_fewer_bytes(tmp_path: Path) -> None:
    save_figures(picture(), result([element()]), tmp_path / "one")
    size = (tmp_path / "one" / "p1-1.png").stat().st_size
    elements = [element(position=place) for place in (1, 2, 3, 4)]

    saved = save_figures(
        picture(), result(elements), tmp_path / "f", max_bytes=3 * size
    )

    assert [one.element_id for one in saved.figures] == ["p1-1", "p1-2", "p1-3"]
    reason = f"the document's pictures would be over {3 * size:,} bytes"
    assert [(one.element_id, one.reason) for one in saved.not_saved] == [
        ("p1-4", reason)
    ]


def a_clock(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    """The time as ``figure_files`` reads it, which the test moves."""
    now = [100.0]
    clock = SimpleNamespace(monotonic=lambda: now[0])
    monkeypatch.setattr("avikala.pipeline.figure_files.time", clock)
    return now


_NO_TIME = "there was not the time for it"


def test_what_there_is_no_time_for_is_listed_with_why(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    now = a_clock(monkeypatch)
    cut = figure_files._cut  # pyright: ignore[reportPrivateUsage]

    def slow(page: Image.Image, found: Element) -> tuple[Image.Image, bool]:
        now[0] += 4
        return cut(page, found)

    monkeypatch.setattr(figure_files, "_cut", slow)
    elements = [element(position=place) for place in (1, 2, 3)]
    elements += [element(page=2, position=1)]

    saved = save_figures(
        picture_pdf(2), result(elements, pages=2), tmp_path / "f", max_seconds=5
    )

    assert [one.element_id for one in saved.figures] == ["p1-1", "p1-2"]
    assert [(one.element_id, one.reason) for one in saved.not_saved] == [
        ("p1-3", _NO_TIME),
        ("p2-1", _NO_TIME),
    ]
    listed = json.loads((tmp_path / "f" / MANIFEST).read_text())
    assert [one["element_id"] for one in listed["not_saved"]] == ["p1-3", "p2-1"]


def test_no_page_is_drawn_once_the_time_is_up(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    a_clock(monkeypatch)

    def never(*_: object) -> None:
        raise AssertionError("a page was drawn")

    monkeypatch.setattr(Document, "render", never)

    saved = save_figures(picture(), result([element()]), tmp_path / "f", max_seconds=0)

    assert saved.figures == ()
    assert [one.reason for one in saved.not_saved] == [_NO_TIME]


def test_the_limits_are_as_documented() -> None:
    documented = (Path(__file__).parents[2] / "docs" / "pipeline.md").read_text("utf-8")

    for limit in (
        figure_files.MAX_FIGURE_PIXELS,
        figure_files.MAX_FIGURES_PER_PAGE,
        figure_files.MAX_FIGURES_PER_DOCUMENT,
        figure_files.MAX_FIGURE_BYTES_PER_DOCUMENT,
    ):
        assert f"{limit:,}" in documented


def test_the_captions_of_many_figures_are_found_quickly(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(figure_files, "MAX_FIGURES_PER_PAGE", 20_000)
    monkeypatch.setattr(figure_files, "MAX_FIGURES_PER_DOCUMENT", 20_000)

    def a_dot(*args: object) -> tuple[Image.Image, bool]:
        return Image.new("RGB", (1, 1)), False

    monkeypatch.setattr(figure_files, "_cut", a_dot)

    def nowhere(path: Path, data: bytes) -> None:
        pass

    monkeypatch.setattr(figure_files, "_write_new", nowhere)
    elements = [element(position=place) for place in range(1, 20_001)]
    made = result(elements)

    started = time.perf_counter()
    saved = save_figures(picture(), made, tmp_path / "f")
    spent = time.perf_counter() - started

    assert len(saved.figures) == 20_000
    # A search of all the elements for each takes many times as long.
    assert spent < 3


@pytest.mark.parametrize("mode", ["L", "CMYK", "RGB"])
def test_a_picture_keeps_only_a_colour_profile_that_is_for_it(
    mode: str, tmp_path: Path
) -> None:
    # Bytes 16 to 20 of a profile say what colours it is for.
    space = {"L": b"GRAY", "CMYK": b"CMYK", "RGB": b"RGB "}[mode]
    profile = bytes(16) + space + bytes(108)
    out = BytesIO()
    Image.new(mode, (200, 200)).save(out, format="JPEG", icc_profile=profile)

    save_figures(out.getvalue(), result([element()]), tmp_path)

    with Image.open(tmp_path / "p1-1.png") as image:
        assert image.info.get("icc_profile") == (profile if mode == "RGB" else None)


def test_a_figure_on_a_page_the_document_has_not_is_told(tmp_path: Path) -> None:
    saved = save_figures(picture(), result([element(page=2)], pages=2), tmp_path / "f")

    assert [(one.element_id, one.reason) for one in saved.not_saved] == [
        ("p2-1", "the document has no such page")
    ]


# The cut is of the page as the element's box has it


def drawn_pdf(content: str, *, page: str) -> bytes:
    """A PDF of one page with ``content`` drawn on it, ``page`` saying its boxes
    and rotation."""
    drawing = content.encode("ascii")
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        f"<< /Type /Page /Parent 2 0 R {page} /Contents 4 0 R >>".encode("ascii"),
        f"<< /Length {len(drawing)} >>\nstream\n".encode("ascii")
        + drawing
        + b"\nendstream",
    ]
    out = bytearray(b"%PDF-1.7\n")
    offsets: list[int] = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n".encode("ascii") + body + b"\nendobj\n"
    start = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode("ascii")
    out += "".join(f"{offset:010d} 00000 n \n" for offset in offsets).encode("ascii")
    out += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\n".encode("ascii")
    out += f"startxref\n{start}\n%%EOF\n".encode("ascii")
    return bytes(out)


# A red square of 40 points, 10 in from the top left of a crop box that starts
# at (50, 50) and is 200 points a side. The expected places are worked out by
# hand, as a reader sees the page.
_SQUARE = "0.86 0.08 0.08 rg 60 200 40 40 re f"
_CROPPED = "/MediaBox [0 0 300 300] /CropBox [50 50 250 250]"
_TURNED = {
    0: (0.05, 0.05, 0.25, 0.25),
    90: (0.75, 0.05, 0.95, 0.25),
    180: (0.75, 0.75, 0.95, 0.95),
    270: (0.05, 0.75, 0.25, 0.95),
}


@pytest.mark.parametrize("rotation", sorted(_TURNED))
def test_the_cut_follows_the_pages_rotation_and_crop_box(
    rotation: int, tmp_path: Path
) -> None:
    data = drawn_pdf(_SQUARE, page=f"{_CROPPED} /Rotate {rotation}")

    save_figures(data, result([element(box=_TURNED[rotation])]), tmp_path)

    assert all_red(tmp_path / "p1-1.png")
    with Image.open(tmp_path / "p1-1.png") as image:
        # 40 points at 200 DPI, give or take a pixel at each edge.
        assert abs(image.width - 111) <= 2
        assert abs(image.height - 111) <= 2


def test_the_cut_of_an_image_is_of_it_upright(tmp_path: Path) -> None:
    # Stored 300 x 200 with a square at its left foot, and said to be turned 90
    # degrees clockwise to be shown: 200 x 300 with the square at the top left.
    stored = Image.new("RGB", (300, 200), "white")
    ImageDraw.Draw(stored).rectangle((0, 140, 59, 199), fill=RED)
    exif = Image.Exif()
    exif[0x0112] = 6
    out = BytesIO()
    stored.save(out, format="JPEG", quality=95, exif=exif)

    save_figures(out.getvalue(), result([element(box=(0, 0, 0.3, 0.2))]), tmp_path)

    assert all_red(tmp_path / "p1-1.png")
    with Image.open(tmp_path / "p1-1.png") as image:
        assert image.size == (60, 60)


# The links


def test_a_link_stands_on_the_line_that_opens_a_figure() -> None:
    elements = [
        element(text="Q1"),
        element(position=2),
        element(position=3, failed=True),
    ]
    links = {"p1-1": "f/p1-1.png", "p1-2": "f/p1-2.png", "p1-3": "f/p1-3.png"}

    assert to_markdown(elements, links).split("\n\n") == [
        "[Figure p1-1 on page 1: content not read, the text that follows is its "
        "lettering](f/p1-1.png)",
        "Q1",
        "[Figure p1-1 on page 1: end of its lettering]",
        "[Figure p1-2 on page 1: content not read](f/p1-2.png)",
        "<!-- element p1-3 failed -->\n"
        "[Figure p1-3 on page 1: content not read, reading it failed](f/p1-3.png)\n",
    ]
    assert to_markdown(elements, {}) == to_markdown(elements)


@pytest.mark.parametrize("link", ["a b.png", "a(1).png", "a\nb"])
def test_a_link_that_would_break_the_line_is_refused(link: str) -> None:
    with pytest.raises(ValueError, match="percent-encoded"):
        to_markdown([element()], {"p1-1": link})


@pytest.mark.parametrize(
    ("folder", "beside"),
    [
        ("figures", "result.md"),
        ("my figures (é)", "result.md"),
        ("out [1]/figures", "out [1]/md/result.md"),
    ],
)
def test_a_link_is_the_file_seen_from_the_markdown_encoded(
    folder: str, beside: str, tmp_path: Path
) -> None:
    directory, markdown = tmp_path / folder, tmp_path / beside
    saved = save_figures(picture(), result([element()]), directory)

    links = figure_links(saved, directory, markdown)

    link = links["p1-1"]
    assert (markdown.parent / unquote(link)).resolve() == (
        directory / "p1-1.png"
    ).resolve()
    written = to_markdown([element()], links)
    assert re.search(FIGURE_LINE, written, re.MULTILINE)
    [paragraph] = [
        token
        for token in MarkdownIt("commonmark").parse(written)
        if token.type == "inline"
    ]
    [opened, *_] = paragraph.children or []
    assert opened.type == "link_open"
    assert opened.attrs["href"] == link


def test_a_file_on_another_drive_is_linked_by_its_address(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    saved = save_figures(picture(), result([element()]), tmp_path / "my f")

    def other_drive(path: str, start: str) -> str:
        raise ValueError("path is on mount 'D:', start on mount 'C:'")

    monkeypatch.setattr("os.path.relpath", other_drive)

    [link] = figure_links(saved, tmp_path / "my f", tmp_path / "r.md").values()

    assert link == (tmp_path / "my f" / "p1-1.png").as_uri()
    assert re.search(FIGURE_LINE, to_markdown([element()], {"p1-1": link}), re.M)


# On a page of our own, through the layout model


class _Words(ScriptedRecogniser):
    async def recognise(
        self,
        payload: bytes,
        *,
        kind: RecognitionKind,
        element_type: ElementType,
        ref: RegionRef,
    ) -> Recognition:
        figure = element_type is ElementType.FIGURE
        return RecognisedText(text="" if figure else "Words.", attempts=1)


@pytest.mark.anyio
async def test_each_figure_of_a_made_page_has_its_file_caption_page_and_box(
    layout_weights: Path, tmp_path: Path
) -> None:
    page = Image.open(BytesIO(page_of_figures())).convert("RGB")
    ImageDraw.Draw(page).text(
        (150, 1710),
        "Figure 2. The quay at dawn.",
        font=ImageFont.load_default(size=30),
        fill="black",
    )
    data = png(page)
    async with Pipeline(pipeline_config(), recogniser=_Words({})) as made:
        outcome = await made.parse(data)
    assert outcome.result is not None

    saved = save_figures(data, outcome.result, tmp_path)

    elements = {one.id: one for one in outcome.result.elements}
    figures = [one for one in elements.values() if one.type is ElementType.FIGURE]
    assert [one.kind for one in saved.figures] == ["chart", "figure", "seal"]
    assert [one.element_id for one in saved.figures] == [one.id for one in figures]
    assert saved.not_saved == ()
    for one in saved.figures:
        assert one.page == 1
        assert one.bounding_box == elements[one.element_id].bounding_box
        with Image.open(tmp_path / one.file) as picture:
            assert picture.size == (one.width, one.height)
    photograph = saved.figures[1].caption_element_id
    assert photograph is not None
    assert elements[photograph].type is ElementType.CAPTION


# The command


def figures_found(monkeypatch: pytest.MonkeyPatch) -> None:
    """``box_found``, with no setting taken from the environment."""
    box_found(monkeypatch)
    for name in cli.VARIABLES:
        monkeypatch.delenv(name, raising=False)


def box_found(monkeypatch: pytest.MonkeyPatch) -> None:
    """Layout detection that finds ``BOX`` as a picture, and words under it."""
    regions = [
        Region(label="image", box=(20, 40, 100, 120), score=0.9, order=0),
        Region(label="text", box=(20, 150, 180, 190), score=0.9, order=1),
    ]

    def stand_in(*args: object, **kwargs: object) -> StandInLayout:
        return StandInLayout({1: regions})

    monkeypatch.setattr(layout_onnx, "OnnxLayoutDetector", stand_in)


def words(number: int, asked: Asked) -> Answer:
    return reads("Words.")


def parse(base_url: str, *arguments: object) -> int:
    return cli.main(
        [
            "parse",
            "--engine-url",
            base_url,
            "--model",
            "test/recogniser",
            "--profile",
            "glm-ocr",
            *map(str, arguments),
        ]
    )


@pytest.fixture
def document(tmp_path: Path) -> Path:
    path = tmp_path / "document.png"
    path.write_bytes(picture())
    return path


def files_of(folder: Path) -> list[str]:
    return sorted(
        path.relative_to(folder).as_posix()
        for path in folder.rglob("*")
        if path.is_file()
    )


def test_parse_writes_no_picture_unless_asked(
    document: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    figures_found(monkeypatch)
    with engine_server(words) as engine:
        code = parse(
            engine.base_url,
            "--output",
            tmp_path / "result.json",
            "--markdown",
            tmp_path / "result.md",
            document,
        )

    assert code == 0
    assert files_of(tmp_path) == ["document.png", "result.json", "result.md"]


def test_parse_saves_the_pictures_and_links_them_from_the_markdown_alone(
    document: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    figures_found(monkeypatch)
    out = tmp_path / "out"
    out.mkdir()
    with engine_server(words) as engine:
        code = parse(
            engine.base_url,
            "--output",
            out / "result.json",
            "--markdown",
            out / "result.md",
            "--figures",
            out / "figures",
            document,
        )

    assert (code, capsys.readouterr().err) == (0, "")
    assert files_of(out) == [
        "figures/figures.json",
        "figures/p1-1.png",
        "result.json",
        "result.md",
    ]
    written = (out / "result.md").read_text("utf-8")
    assert "content not read, the text that follows is its lettering]" in written
    assert "](figures/p1-1.png)\n" in written
    found = Result.model_validate_json((out / "result.json").read_bytes())
    # The result is as it is without the pictures.
    assert found.markdown == to_markdown(found.elements)
    assert "figures/" not in found.markdown


@pytest.mark.parametrize("tables_fail", [False, True], ids=["written", "not written"])
def test_parse_saves_the_pictures_and_then_the_tables(
    document: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    tables_fail: bool,
) -> None:
    figures_found(monkeypatch)
    out = tmp_path / "out"
    out.mkdir()
    if tables_fail:
        (out / "tables").write_text("a file, where a folder is to be made")
    with engine_server(words) as engine:
        code = parse(
            engine.base_url,
            "--output",
            out / "result.json",
            "--markdown",
            out / "result.md",
            "--figures",
            out / "figures",
            "--tables-csv",
            out / "tables",
            document,
        )

    # Tables that cannot be written cost neither the result nor the pictures.
    assert code == (1 if tables_fail else 0)
    written = files_of(out)
    assert {"figures/p1-1.png", "result.json", "result.md"} <= set(written)
    assert ("tables/tables.csv" in written) is not tables_fail
    assert "](figures/p1-1.png)\n" in (out / "result.md").read_text("utf-8")


def test_parse_refuses_a_folder_that_holds_figures_before_it_reads(
    document: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    figures_found(monkeypatch)
    (tmp_path / "p1-1.png").write_text("kept")
    with engine_server(words) as engine:
        code = parse(engine.base_url, "--figures", tmp_path, document)
        asked = len(engine.completions)

    captured = capsys.readouterr()
    assert (code, captured.out, asked) == (1, "", 0)
    assert "empty or new folder" in captured.err
    assert (tmp_path / "p1-1.png").read_text() == "kept"


def test_parse_keeps_its_result_when_a_picture_cannot_be_saved(
    document: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    figures_found(monkeypatch)
    monkeypatch.setattr(figure_files, "MAX_FIGURES_PER_PAGE", 0)
    with engine_server(words) as engine:
        code = parse(
            engine.base_url,
            "--markdown",
            tmp_path / "result.md",
            "--figures",
            tmp_path / "figures",
            document,
        )

    captured = capsys.readouterr()
    assert code == 3
    assert captured.err == (
        "avikala: the picture of element p1-1 was not saved: the page has more "
        "than 0 figures\n"
    )
    assert Result.model_validate_json(captured.out).elements
    assert "content not read" in (tmp_path / "result.md").read_text()


def test_parse_keeps_its_result_when_the_list_of_pictures_cannot_be_written(
    document: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    figures_found(monkeypatch)

    def fails(*args: object) -> None:
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(figure_files, "_write_manifest", fails)
    with engine_server(words) as engine:
        code = parse(engine.base_url, "--figures", tmp_path / "figures", document)

    captured = capsys.readouterr()
    assert code == 3
    assert "the pictures' list was not written: Permission denied" in captured.err
    assert Result.model_validate_json(captured.out).elements


def test_parse_refuses_figures_for_a_single_stage_pipeline(
    document: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    figures_found(monkeypatch)

    with pytest.raises(SystemExit) as stopped:
        parse(
            "http://engine.test",
            "--shape",
            "single-stage",
            "--figures",
            tmp_path / "figures",
            document,
        )

    assert stopped.value.code == 2
    assert "detects no layout" in capsys.readouterr().err
    assert not (tmp_path / "figures").exists()


def test_parse_keeps_its_result_when_the_folder_cannot_be_made(
    document: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    figures_found(monkeypatch)
    mkdir = Path.mkdir

    def refused(path: Path, *args: object, **kwargs: object) -> None:
        if path.name == "figures":
            raise PermissionError(13, "Permission denied")
        mkdir(path, *args, **kwargs)  # pyright: ignore[reportArgumentType]

    monkeypatch.setattr(Path, "mkdir", refused)
    with engine_server(words) as engine:
        code = parse(engine.base_url, "--figures", tmp_path / "figures", document)

    captured = capsys.readouterr()
    assert code == 3
    assert "the pictures were not saved" in captured.err
    assert Result.model_validate_json(captured.out).elements


def test_a_page_that_cannot_be_rendered_loses_only_its_figures(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(document: Document, number: int) -> None:
        raise UnreadableDocumentError("a page of the PDF cannot be rendered")

    monkeypatch.setattr(Document, "render", broken)

    saved = save_figures(picture(), result([element()]), tmp_path / "f")

    assert [(one.element_id, one.reason) for one in saved.not_saved] == [
        ("p1-1", "a page of the PDF cannot be rendered")
    ]


def test_parse_has_written_the_result_and_the_text_before_it_saves_a_picture(
    document: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    figures_found(monkeypatch)
    found: dict[str, str] = {}

    def stopped(*args: object, **kwargs: object) -> None:
        for name in ("result.json", "result.md"):
            found[name] = (tmp_path / name).read_text("utf-8")
        raise KeyboardInterrupt

    monkeypatch.setattr(cli, "save_figures", stopped)
    with engine_server(words) as engine:
        code = parse(
            engine.base_url,
            "--output",
            tmp_path / "result.json",
            "--markdown",
            tmp_path / "result.md",
            "--figures",
            tmp_path / "figures",
            document,
        )

    assert code == 130
    result_ = Result.model_validate_json(found["result.json"])
    assert found["result.md"] == result_.markdown


@pytest.mark.parametrize(
    "error",
    [OSError(28, "No space left on device"), MemoryError(), ValueError("words")],
)
def test_parse_loses_nothing_but_the_pictures_to_what_goes_wrong_with_them(
    error: BaseException,
    document: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    figures_found(monkeypatch)

    def fails(*args: object, **kwargs: object) -> None:
        raise error

    monkeypatch.setattr(cli, "save_figures", fails)
    with engine_server(words) as engine:
        code = parse(
            engine.base_url,
            "--markdown",
            tmp_path / "result.md",
            "--figures",
            tmp_path / "figures",
            document,
        )

    captured = capsys.readouterr()
    assert code == 3
    assert "the pictures were not saved" in captured.err
    found = Result.model_validate_json(captured.out)
    assert (tmp_path / "result.md").read_text("utf-8") == found.markdown


def test_parse_keeps_the_text_when_its_links_cannot_be_written(
    document: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    figures_found(monkeypatch)

    def full(self: Path, target: Path) -> None:
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(Path, "replace", full)
    with engine_server(words) as engine:
        code = parse(
            engine.base_url,
            "--markdown",
            tmp_path / "result.md",
            "--figures",
            tmp_path / "figures",
            document,
        )

    captured = capsys.readouterr()
    assert code == 3
    assert "has no links to the pictures: No space left on device" in captured.err
    found = Result.model_validate_json(captured.out)
    assert (tmp_path / "result.md").read_text("utf-8") == found.markdown
    assert sorted(path.name for path in tmp_path.iterdir()) == [
        "document.png",
        "figures",
        "result.md",
    ]


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX permissions and links")
def test_parse_links_a_markdown_file_that_was_there_and_leaves_it_as_it_was(
    document: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    figures_found(monkeypatch)
    (tmp_path / "real.md").write_text("old")
    (tmp_path / "real.md").chmod(0o640)
    (tmp_path / "result.md").symlink_to(tmp_path / "real.md")
    with engine_server(words) as engine:
        code = parse(
            engine.base_url,
            "--markdown",
            tmp_path / "result.md",
            "--figures",
            tmp_path / "figures",
            document,
        )

    assert code == 0
    assert (tmp_path / "result.md").is_symlink()
    assert "](figures/p1-1.png)" in (tmp_path / "real.md").read_text("utf-8")
    assert (tmp_path / "real.md").stat().st_mode & 0o777 == 0o640


@pytest.mark.skipif(sys.platform == "win32", reason="there is no /dev/null")
def test_parse_links_nothing_from_a_markdown_that_is_no_file(
    document: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    figures_found(monkeypatch)
    written: list[bytes] = []
    write = Path.write_bytes

    def kept(path: Path, data: bytes) -> int:
        written.append(data)
        return write(path, data)

    monkeypatch.setattr(Path, "write_bytes", kept)
    with engine_server(words) as engine:
        code = parse(
            engine.base_url,
            "--output",
            tmp_path / "result.json",
            "--markdown",
            "/dev/null",
            "--figures",
            tmp_path / "figures",
            document,
        )

    assert code == 0
    assert "has no links to the pictures: it is not a file" in capsys.readouterr().err
    assert not any(b"p1-1.png" in data for data in written[1:])


@pytest.mark.parametrize(
    ("flag", "path"),
    [
        ("--output", "out/figures.json"),
        ("--output", "out/p1-1.png"),
        ("--markdown", "out/p12-3.PNG"),
        ("--markdown", "out/Figures.json"),
        ("--markdown", "out"),
        ("--output", "out/../out/p1-1.png"),
        ("--markdown", "."),
    ],
)
def test_parse_refuses_to_write_the_result_or_the_text_over_a_picture(
    flag: str,
    path: str,
    document: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    figures_found(monkeypatch)
    monkeypatch.chdir(tmp_path)

    with engine_server(words) as engine, pytest.raises(SystemExit) as stopped:
        parse(engine.base_url, "--figures", "out", flag, path, document)

    assert stopped.value.code == 2
    assert f"{flag}: " in capsys.readouterr().err
    assert engine.completions == []
    assert not (tmp_path / "out").exists()


@pytest.mark.skipif(sys.platform == "win32", reason="needs a symbolic link")
def test_parse_refuses_a_link_to_a_picture_as_the_result(
    document: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    figures_found(monkeypatch)
    (tmp_path / "r.json").symlink_to(tmp_path / "out" / "p1-1.png")

    with pytest.raises(SystemExit):
        parse(
            "http://engine.test",
            "--figures",
            tmp_path / "out",
            "--output",
            tmp_path / "r.json",
            document,
        )


def test_parse_writes_the_result_and_the_text_into_the_folder_of_the_pictures(
    document: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    figures_found(monkeypatch)
    out = tmp_path / "out"
    with engine_server(words) as engine:
        code = parse(
            engine.base_url,
            "--output",
            out / "result.json",
            "--markdown",
            out / "result.md",
            "--figures",
            out,
            document,
        )

    assert code == 0
    assert files_of(out) == ["figures.json", "p1-1.png", "result.json", "result.md"]
    assert "](p1-1.png)\n" in (out / "result.md").read_text("utf-8")


def test_parse_keeps_the_links_when_the_list_of_pictures_cannot_be_written(
    document: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    figures_found(monkeypatch)

    def fails(*args: object) -> None:
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(figure_files, "_write_manifest", fails)
    with engine_server(words) as engine:
        code = parse(
            engine.base_url,
            "--markdown",
            tmp_path / "result.md",
            "--figures",
            tmp_path / "figures",
            document,
        )

    assert code == 3
    assert "the pictures' list was not written" in capsys.readouterr().err
    assert "](figures/p1-1.png)\n" in (tmp_path / "result.md").read_text("utf-8")


# Run in a process of its own, which ends without clearing up, as one that is
# killed does.
_ENDED_AT_THE_PICTURES = """
import os, sys

import pytest

from avikala.pipeline import cli
from test_pipeline_figure_files import figures_found

with pytest.MonkeyPatch.context() as patch:
    figures_found(patch)
    patch.setattr(cli, "save_figures", lambda *args: os._exit(7))
    cli.main(sys.argv[1:])
"""


def test_parse_has_put_the_result_out_before_a_process_ended_at_a_picture(
    document: Path, tmp_path: Path
) -> None:
    with engine_server(words) as engine:
        ended = subprocess.run(  # noqa: S603 - our own interpreter and code
            [
                sys.executable,
                "-c",
                _ENDED_AT_THE_PICTURES,
                "parse",
                "--engine-url",
                engine.base_url,
                "--model",
                "test/recogniser",
                "--profile",
                "glm-ocr",
                "--figures",
                str(tmp_path / "figures"),
                str(document),
            ],
            capture_output=True,
            check=False,
            env={**os.environ, "PYTHONPATH": os.pathsep.join(sys.path)},
            timeout=120,
        )

    assert ended.returncode == 7, ended.stderr
    assert Result.model_validate_json(ended.stdout).elements


@pytest.mark.parametrize("figures", [(), ("--figures", "pictures")])
@pytest.mark.parametrize(
    ("output", "markdown"),
    [
        ("x", "x"),
        ("x", "./x"),
        ("x", "sub/../x"),
        ("x", "X"),
        ("caf\u00e9", "cafe\u0301"),
    ],
)
def test_parse_refuses_one_file_for_the_result_and_the_text(
    output: str,
    markdown: str,
    figures: tuple[str, ...],
    document: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    figures_found(monkeypatch)
    monkeypatch.chdir(tmp_path)

    with engine_server(words) as engine, pytest.raises(SystemExit) as stopped:
        parse(
            engine.base_url,
            *figures,
            "--output",
            output,
            "--markdown",
            markdown,
            document,
        )

    assert stopped.value.code == 2
    assert "name the same file" in capsys.readouterr().err
    assert engine.completions == []
    assert [path.name for path in tmp_path.iterdir()] == ["document.png"]


@pytest.mark.skipif(sys.platform == "win32", reason="needs POSIX links")
@pytest.mark.parametrize("link", ["symbolic", "hard"])
def test_parse_refuses_a_link_to_the_result_as_the_text(
    link: str, document: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    figures_found(monkeypatch)
    (tmp_path / "r.json").write_text("old")
    if link == "symbolic":
        (tmp_path / "r.md").symlink_to(tmp_path / "r.json")
    else:
        os.link(tmp_path / "r.json", tmp_path / "r.md")

    with pytest.raises(SystemExit):
        parse(
            "http://engine.test",
            "--output",
            tmp_path / "r.json",
            "--markdown",
            tmp_path / "r.md",
            document,
        )

    assert (tmp_path / "r.json").read_text() == "old"


@pytest.mark.skipif(sys.platform == "win32", reason="there is no /dev/null")
def test_parse_can_put_both_the_result_and_the_text_nowhere(
    document: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    figures_found(monkeypatch)
    with engine_server(words) as engine:
        code = parse(
            engine.base_url,
            "--output",
            "/dev/null",
            "--markdown",
            "/dev/null",
            document,
        )

    assert code == 0


# With the local engine, here a stand-in ``llama-server``


@pytest.fixture
def local(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Generator[Local]:
    for name in cli.VARIABLES:
        if name != "AVIKALA_MODELS_DIR":
            monkeypatch.delenv(name, raising=False)
    cache = tmp_path / "cache"
    with file_server() as served:
        yield Local(pins=stand_in_installed(served, cache), cache=cache)


def parse_locally(local: Local, *arguments: object) -> int:
    try:
        code = cli.main(["parse", *map(str, arguments)], local=local)
    except SystemExit as stopped:
        code = stopped.code
    assert isinstance(code, int)
    return code


@pytest.mark.skipif(sys.platform == "win32", reason="no local engine for Windows")
def test_parse_with_the_local_engine_saves_and_links_the_pictures(
    local: Local,
    document: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    layout_weights: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    box_found(monkeypatch)

    code = parse_locally(
        local,
        "--markdown",
        tmp_path / "result.md",
        "--figures",
        tmp_path / "figures",
        document,
    )

    assert code == 0, capsys.readouterr().err
    assert files_of(tmp_path / "figures") == [MANIFEST, "p1-1.png"]
    assert "](figures/p1-1.png)\n" in (tmp_path / "result.md").read_text("utf-8")


@pytest.mark.skipif(sys.platform == "win32", reason="no local engine for Windows")
def test_parse_with_the_local_engine_exits_3_when_a_picture_is_not_saved(
    local: Local,
    document: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    layout_weights: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    box_found(monkeypatch)
    monkeypatch.setattr(figure_files, "MAX_FIGURES_PER_PAGE", 0)

    code = parse_locally(local, "--figures", tmp_path / "figures", document)

    captured = capsys.readouterr()
    assert code == 3, captured.err
    assert "the picture of element p1-1 was not saved" in captured.err
    assert Result.model_validate_json(captured.out).elements


@pytest.mark.skipif(sys.platform == "win32", reason="no local engine for Windows")
@pytest.mark.parametrize(
    ("arguments", "code", "said"),
    [
        (("--output", "x", "--markdown", "x"), 2, "name the same file"),
        (("--figures", "out", "--markdown", "out/figures.json"), 2, "--markdown: "),
        (("--figures", "document.png"), 1, "is not a folder"),
        # Named: the default recogniser reads no whole page, and is refused first.
        (
            ("--figures", "out", "--shape", "single-stage", "--profile", "glm-ocr"),
            2,
            "detects no layout",
        ),
    ],
)
def test_parse_with_the_local_engine_checks_the_places_before_it_starts_one(
    arguments: tuple[str, ...],
    code: int,
    said: str,
    local: Local,
    document: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.chdir(tmp_path)

    assert parse_locally(local, *arguments, document) == code

    err = capsys.readouterr().err
    assert said in err
    assert "starting the local engine" not in err
