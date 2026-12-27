"""Each figure saved as a picture (#261).

Every document here is made up.
"""

import json
import re
from collections.abc import Sequence
from io import BytesIO
from pathlib import Path
from urllib.parse import unquote

import pytest
from markdown_it import MarkdownIt
from PIL import Image, ImageDraw, ImageFont

from engine_server_support import Answer, Asked, engine_server, reads
from pipeline_support import ScriptedRecogniser, StandInLayout, pipeline_config
from slm_ocr.pipeline import cli, figure_files, layout_onnx
from slm_ocr.pipeline import markdown as markdown_module
from slm_ocr.pipeline.documents import Document, UnreadableDocumentError
from slm_ocr.pipeline.figure_files import (
    MANIFEST,
    FiguresError,
    check_figures_directory,
    figure_links,
    save_figures,
)
from slm_ocr.pipeline.figure_lines import FIGURE_LINE
from slm_ocr.pipeline.layout import Region
from slm_ocr.pipeline.markdown import to_markdown
from slm_ocr.pipeline.parsing import Pipeline
from slm_ocr.pipeline.recognition import (
    RecognisedText,
    Recognition,
    RecognitionKind,
    RegionRef,
)
from slm_ocr.result import (
    SCHEMA_VERSION,
    Element,
    ElementError,
    ElementStatus,
    ElementType,
    Page,
    PageUnit,
    Result,
)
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
    assert manifest["pictures_in_headers_and_footers"] == 0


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


def test_pictures_of_headers_and_footers_are_counted_and_not_saved(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(markdown_module, "NAME_PICTURES_OF_HEADERS_AND_FOOTERS", False)
    elements = [
        element(ElementType.PAGE_HEADER, label="header_image"),
        element(ElementType.PAGE_FOOTER, label="footer_image", position=2),
        element(position=3, label="aside_text"),
    ]

    saved = save_figures(picture(), result(elements), tmp_path / "f")

    assert saved.figures == ()
    assert saved.pictures_in_headers_and_footers == 2
    assert [path.name for path in (tmp_path / "f").iterdir()] == [MANIFEST]


def test_pictures_of_headers_and_footers_are_saved_if_they_have_lines(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(markdown_module, "NAME_PICTURES_OF_HEADERS_AND_FOOTERS", True)
    elements = [element(ElementType.PAGE_FOOTER, label="footer_image")]

    saved = save_figures(picture(), result(elements), tmp_path / "f")

    assert [one.element_id for one in saved.figures] == ["p1-1"]
    assert saved.pictures_in_headers_and_footers == 0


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


def test_a_figure_that_cannot_be_written_is_told_and_the_others_saved(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    write = Image.Image.save

    def full(image: Image.Image, file: object, *args: object, **kwargs: object) -> None:
        if str(getattr(file, "name", "")).endswith("p1-2.png"):
            getattr(file, "write")(b"half")  # noqa: B009
            raise OSError(28, "No space left on device")
        write(image, file, *args, **kwargs)  # pyright: ignore[reportArgumentType]

    monkeypatch.setattr(Image.Image, "save", full)
    elements = [element(position=place) for place in (1, 2, 3)]

    saved = save_figures(picture(), result(elements), tmp_path)

    assert [one.element_id for one in saved.figures] == ["p1-1", "p1-3"]
    assert [(one.element_id, one.reason) for one in saved.not_saved] == [
        ("p1-2", "No space left on device")
    ]
    assert not (tmp_path / "p1-2.png").exists()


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
    """Layout detection that finds ``BOX`` as a picture, and words under it."""
    regions = [
        Region(label="image", box=(20, 40, 100, 120), score=0.9, order=0),
        Region(label="text", box=(20, 150, 180, 190), score=0.9, order=1),
    ]

    def stand_in(*args: object, **kwargs: object) -> StandInLayout:
        return StandInLayout({1: regions})

    monkeypatch.setattr(layout_onnx, "OnnxLayoutDetector", stand_in)
    for name in cli.VARIABLES:
        monkeypatch.delenv(name, raising=False)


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
        "slm-ocr: the picture of element p1-1 was not saved: the page has more "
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
