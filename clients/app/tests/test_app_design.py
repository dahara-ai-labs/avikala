"""The app's sample documents and the server of its clickable design."""

import json
import socket
import threading
from collections.abc import Iterator
from contextlib import closing
from pathlib import Path
from typing import Annotated, Any, Literal, Self
from urllib.error import HTTPError
from urllib.request import urlopen

import pytest
from PIL import Image, ImageChops, ImageStat
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

import make_samples
import serve_design
from slm_ocr.pipeline.documents import open_document
from slm_ocr.result import ElementType

SAMPLES = make_samples.SAMPLES
FOLDERS = sorted(folder.name for folder in SAMPLES.iterdir() if folder.is_dir())
KINDS = ("failed", "doubtful", "does_not_add_up", "could_not_be_judged")

# "The shapes" of plans/milestone-14-app.md. Task 14.3 makes the app's own models of
# them, and these go.

type Kind = Literal["failed", "doubtful", "does_not_add_up", "could_not_be_judged"]
Count = Annotated[int, Field(ge=1)]
Fraction = Annotated[float, Field(ge=0, le=1)]


class Shape(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    @model_validator(mode="before")
    @classmethod
    def absent_not_null(cls, value: Any) -> Any:
        if isinstance(value, dict) and None in value.values():  # pyright: ignore[reportUnknownMemberType]
            raise ValueError("a field that does not apply is absent, never null")
        return value  # pyright: ignore[reportUnknownVariableType]


class ReadBy(Shape):
    recogniser: str
    shape: Literal["two-stage", "single-stage"]


class DocumentPage(Shape):
    number: Count
    width: float
    height: float
    unit: Literal["point", "pixel"]
    state: Literal["waiting", "reading", "done", "failed"]


class Check(Shape):
    id: str
    name: str
    state: Literal["done", "could_not_run"]
    why: str | None = None


class DocumentFile(Shape):
    id: str
    name: str
    source: Literal["recording"]
    made_up: Literal[True]
    state: Literal["finished"]
    revision: Count
    changed: list[Count]
    read_by: ReadBy
    pages: list[DocumentPage]
    findings: dict[Kind, int]
    checks: list[Check]


class TextRun(Shape):
    text: str


class MathRun(Shape):
    math: str


class TextBlock(Shape):
    kind: Literal["text"]
    heading: Annotated[int, Field(ge=1, le=6)] | None = None
    runs: list[TextRun | MathRun]


class FormulaBlock(Shape):
    kind: Literal["formula"]
    latex: str


class Cell(Shape):
    row: Count
    column: Count
    text: str
    header: Literal[True] | None = None
    column_span: Annotated[int, Field(ge=2)] | None = None


class Table(Shape):
    rows: Count
    columns: Count
    header_rows: Count
    cells: list[Cell]


class TableBlock(Shape):
    kind: Literal["table"]
    table: Table


type Block = Annotated[
    TextBlock | FormulaBlock | TableBlock, Field(discriminator="kind")
]


class Element(Shape):
    id: str
    type: str
    label: str | None = None
    box: Annotated[list[Fraction], Field(min_length=4, max_length=4)]
    status: Literal["succeeded", "failed"]
    error: str | None = None
    whole_page: Literal[True] | None = None
    blocks: list[Block]


class Finding(Shape):
    id: str
    check: str
    kind: Kind
    page: Count
    element: str
    block: Count | None = None
    rows: list[Count] | None = None
    columns: list[Count] | None = None
    reason: str
    found: str | None = None
    expected: str | None = None


class PageFile(Shape):
    number: Count
    elements: list[Element]
    findings: list[Finding]


class Place(Shape):
    element: str
    block: Count
    row: Count | None = None
    column: Count | None = None

    @model_validator(mode="after")
    def row_and_column_go_together(self) -> Self:
        if (self.row is None) != (self.column is None):
            raise ValueError("a row and a column go together")
        return self


class Correction(Shape):
    place: Place
    read: str
    now: str
    at: str


class Before(Shape):
    id: str
    element: str
    block: Count
    before: Count


class RowAdded(Shape):
    row_added: Before
    now: list[str]
    at: str


class LookedAt(Shape):
    finding: str
    looked_at: Literal[True]
    at: str


class CorrectionsFile(Shape):
    schema_version: Literal["1.0.0"]
    document: Annotated[str, Field(pattern=r"^sha256:[0-9a-f]{64}$")]
    result: Annotated[str, Field(pattern=r"^sha256:[0-9a-f]{64}$")]
    revision: Count
    corrections: list[Correction | RowAdded | LookedAt]


def _document(folder: str) -> DocumentFile:
    text = (SAMPLES / folder / "document.json").read_text(encoding="utf-8")
    return DocumentFile.model_validate_json(text)


def _pages(folder: str) -> list[PageFile]:
    return [
        PageFile.model_validate_json(
            (SAMPLES / folder / "pages" / f"{page.number}.json").read_text("utf-8")
        )
        for page in _document(folder).pages
    ]


@pytest.mark.parametrize("folder", FOLDERS)
def test_a_sample_has_the_agreed_shapes(folder: str) -> None:
    document = _document(folder)
    pages = _pages(folder)

    assert [page.number for page in pages] == document.changed
    findings = [finding for page in pages for finding in page.findings]
    assert document.findings == {
        kind: sum(finding.kind == kind for finding in findings) for kind in KINDS
    }
    for page in pages:
        elements = {element.id: element for element in page.elements}
        assert len(elements) == len(page.elements)
        for element in page.elements:
            assert element.type in set(ElementType)
            assert (element.status == "failed") == (element.error is not None)
            x0, y0, x1, y1 = element.box
            assert x0 < x1
            assert y0 < y1
        for finding in page.findings:
            assert finding.page == page.number
            _check_place(finding, elements[finding.element])


def _check_place(finding: Finding, element: Element) -> None:
    if finding.kind == "failed":
        assert element.status == "failed"
        return
    block = element.blocks[(finding.block or 1) - 1]
    assert isinstance(block, TableBlock)
    assert max(finding.rows or [1]) <= block.table.rows
    assert max(finding.columns or [1]) <= block.table.columns
    if finding.columns and finding.found:
        texts = {(cell.row, cell.column): cell.text for cell in block.table.cells}
        assert texts[(finding.rows or [0])[0], finding.columns[0]] == finding.found


@pytest.mark.parametrize("folder", FOLDERS)
def test_a_sample_is_what_the_script_makes(folder: str) -> None:
    sample = next(entry for entry in make_samples.samples() if entry.folder == folder)
    for name, value in make_samples.documents(sample).items():
        kept = (SAMPLES / folder / name).read_text(encoding="utf-8")
        assert json.loads(kept) == json.loads(json.dumps(value))


@pytest.mark.parametrize("folder", FOLDERS)
def test_a_sample_describes_its_own_document(folder: str) -> None:
    opened = open_document((SAMPLES / folder / "document.pdf").read_bytes())
    described = _document(folder).pages
    assert [(page.number, page.width, page.height) for page in opened.pages] == [
        (page.number, page.width, page.height) for page in described
    ]
    for page in described:
        assert (SAMPLES / folder / "pages" / f"{page.number}.webp").is_file()


def _drawn(folder: str) -> list[Image.Image]:
    """What was drawn on each page: a scan's as it lay askew, before the stain."""
    if folder == "delivery":
        return [make_samples.askew(make_samples.delivery())]
    opened = open_document((SAMPLES / folder / "document.pdf").read_bytes())
    return [opened.render(page.number).image.convert("L") for page in opened.pages]


@pytest.mark.parametrize("folder", [name for name in FOLDERS if name != "report-whole"])
def test_the_boxes_hold_all_the_ink_of_a_page(folder: str) -> None:
    """Every box has ink in it, a failed part's too, and outside them there is none."""
    for page, image in zip(_pages(folder), _drawn(folder), strict=True):
        ink = image.point([255 if value < 240 else 0 for value in range(256)])
        width, height = ink.size
        for element in page.elements:
            x0, y0, x1, y1 = element.box
            box = (
                int(x0 * width) - 2,
                int(y0 * height) - 2,
                int(x1 * width) + 3,
                int(y1 * height) + 3,
            )
            assert ink.crop(box).getbbox() is not None, element.id
            ink.paste(0, box)
        assert ink.getbbox() is None


def test_the_turned_scan_shows_the_page_that_was_drawn() -> None:
    """Its picture lies as the page the boxes were held to, so that they fit it too."""
    opened = open_document((SAMPLES / "delivery" / "document.pdf").read_bytes())
    shown = opened.render(1).image.convert("L").resize((421, 298))
    (drawn,) = _drawn("delivery")
    small = drawn.resize(shown.size)
    # The table's part of the page, where there is no stain.
    part = (0, 0, 421, 185)
    differences = [
        ImageStat.Stat(
            ImageChops.difference(
                shown.crop(part), ImageChops.offset(small, dx, dy).crop(part)
            )
        ).mean[0]
        for dx, dy in ((0, 0), (3, 0), (-3, 0), (0, 3), (0, -3))
    ]
    assert min(differences) == differences[0]


def test_the_samples_hold_every_kind_of_finding() -> None:
    kinds = {
        finding.kind
        for folder in FOLDERS
        for page in _pages(folder)
        for finding in page.findings
    }
    assert kinds == set(KINDS)


def test_a_page_read_whole_has_one_element_and_no_place() -> None:
    (page,) = _pages("report-whole")
    (element,) = page.elements
    assert element.whole_page
    assert element.type == "other"
    assert element.box == [0, 0, 1, 1]
    assert [b.heading for b in element.blocks if isinstance(b, TextBlock)][:3] == [
        1,
        None,
        2,
    ]


def test_the_corrections_name_what_was_read() -> None:
    folder = SAMPLES / "statement"
    kept = CorrectionsFile.model_validate_json(
        (folder / "corrections.json").read_text(encoding="utf-8")
    )
    pages = _pages("statement")
    made = make_samples.corrections(
        (folder / "document.pdf").read_bytes(),
        make_samples.documents(make_samples.samples()[0]),
    )
    assert made["document"] == kept.document
    assert made["result"] == kept.result
    first, added, seen = kept.corrections
    assert isinstance(first, Correction)
    assert isinstance(added, RowAdded)
    assert isinstance(seen, LookedAt)
    tables = {
        element.id: block.table
        for page in pages
        for element in page.elements
        for block in element.blocks
        if isinstance(block, TableBlock)
    }
    assert first.read in {
        cell.text
        for cell in tables[first.place.element].cells
        if (cell.row, cell.column) == (first.place.row, first.place.column)
    }
    table = tables[added.row_added.element]
    assert table.header_rows < added.row_added.before <= table.rows + 1
    assert len(added.now) == table.columns
    assert seen.finding in {f.id for page in pages for f in page.findings}


@pytest.mark.parametrize(
    "place",
    [
        {"element": "p1-3", "block": 1},
        {"element": "p1-3", "block": 1, "row": 2, "column": 1},
    ],
)
def test_a_correction_is_of_a_block_or_of_a_cell(place: dict[str, Any]) -> None:
    Correction.model_validate({"place": place, "read": "a", "now": "b", "at": "now"})


def test_a_row_without_its_column_is_no_place() -> None:
    with pytest.raises(ValidationError):
        Place.model_validate({"element": "p1-3", "block": 1, "row": 2})


@pytest.fixture
def address() -> Iterator[str]:
    with serve_design.server() as serving:
        thread = threading.Thread(target=serving.serve_forever)
        thread.start()
        try:
            yield f"http://127.0.0.1:{serving.server_port}"
        finally:
            serving.shutdown()
            thread.join()


def test_the_design_is_served_with_the_apps_policy(address: str) -> None:
    with closing(urlopen(f"{address}/design/side.html")) as answer:  # noqa: S310
        sent = answer.headers
    # C312, but for the two lines on frames: the start page shows screens in frames.
    assert sent["Content-Security-Policy"].split("; ") == [
        "default-src 'none'",
        "script-src 'self'",
        "style-src 'self'",
        "img-src 'self' blob:",
        "font-src 'self'",
        "connect-src 'self'",
        "frame-src 'self'",
        "base-uri 'none'",
        "form-action 'none'",
        "frame-ancestors 'self'",
        "require-trusted-types-for 'script'",
        "trusted-types lit-html",
    ]
    assert sent["X-Content-Type-Options"] == "nosniff"
    assert sent["Referrer-Policy"] == "no-referrer"
    assert sent["Cross-Origin-Opener-Policy"] == "same-origin"
    assert sent["Cross-Origin-Resource-Policy"] == "same-origin"


def test_the_design_lists_no_folder(address: str) -> None:
    with pytest.raises(HTTPError) as refused:
        urlopen(f"{address}/samples/")  # noqa: S310
    refused.value.close()
    assert refused.value.code == 404


def test_the_design_listens_on_this_computer_alone() -> None:
    with serve_design.server() as serving:
        assert serving.socket.getsockname()[0] == "127.0.0.1"
        assert serving.socket.family == socket.AF_INET


def test_no_page_of_the_design_names_another_host() -> None:
    folder = Path(serve_design.__file__).parent
    allowed = {"http://www.w3.org/2000/svg", "http://www.w3.org/1998/Math/MathML"}
    for path in folder.rglob("*"):
        if path.suffix in {".html", ".css", ".js", ".svg"}:
            text = path.read_text(encoding="utf-8")
            for name in allowed:
                text = text.replace(name, "")
            assert "http://" not in text, path.name
            assert "https://" not in text, path.name
