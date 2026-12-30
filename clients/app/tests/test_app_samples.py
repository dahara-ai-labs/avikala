"""The app's sample documents and their recordings, held to "The shapes" as the
app's own models set them out (`avikala_app.shapes`)."""

import json
from pathlib import Path
from typing import Any

import pytest
from jsonschema import Draft202012Validator
from PIL import Image, ImageChops, ImageStat
from pydantic import ValidationError

import make_samples
from avikala.pipeline.documents import open_document
from avikala.result import Result
from avikala_app import findings
from avikala_app.content import by_page, page_of
from avikala_app.shapes import (
    Cell,
    Correction,
    CorrectionsFile,
    Document,
    Element,
    Finding,
    LookedAt,
    Page,
    Place,
    RowAdded,
    TableBlock,
    TextBlock,
)

SAMPLES = make_samples.SAMPLES
RESULT_SCHEMA = Path(__file__).resolve().parents[3] / "contracts/result.v1.schema.json"
FOLDERS = sorted(folder.name for folder in SAMPLES.iterdir() if folder.is_dir())
KINDS = ("failed", "doubtful", "does_not_add_up", "could_not_be_judged")


def _document(folder: str) -> Document:
    text = (SAMPLES / folder / "document.json").read_text(encoding="utf-8")
    return Document.model_validate_json(text, strict=True)


def _pages(folder: str) -> list[Page]:
    return [
        Page.model_validate_json(
            (SAMPLES / folder / "pages" / f"{page.number}.json").read_text("utf-8"),
            strict=True,
        )
        for page in _document(folder).pages
    ]


@pytest.mark.parametrize("folder", FOLDERS)
def test_a_sample_has_the_agreed_shapes(folder: str) -> None:
    document = _document(folder)
    pages = _pages(folder)

    assert document.id == folder
    assert document.source == "recording"
    assert document.made_up
    assert [page.number for page in pages] == document.changed
    findings = [finding for page in pages for finding in page.findings]
    assert document.findings.model_dump(exclude_none=True) == {
        kind: sum(finding.kind == kind for finding in findings) for kind in KINDS
    }
    for page in pages:
        elements = {element.id: element for element in page.elements}
        assert len(elements) == len(page.elements)
        for element in page.elements:
            assert (element.status == "failed") == (element.error is not None)
            x0, y0, x1, y1 = element.box
            assert x0 < x1
            assert y0 < y1
        for finding in page.findings:
            assert finding.page == page.number
            assert finding.element is not None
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


@pytest.mark.parametrize(
    "broken",
    [
        {"blocks": [], "error": None},
        {"blocks": [], "colour": "red"},
        {"blocks": [{"kind": "picture"}]},
    ],
    ids=["a null", "an unknown field", "an unknown kind of block"],
)
def test_a_recorded_page_of_another_shape_is_refused(broken: dict[str, Any]) -> None:
    element = {
        "id": "p1-1",
        "type": "paragraph",
        "box": [0, 0, 1, 1],
        "status": "succeeded",
        **broken,
    }
    page = json.dumps({"number": 1, "elements": [element], "findings": []})
    with pytest.raises(ValidationError):
        Page.model_validate_json(page, strict=True)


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
        (folder / "corrections.json").read_text(encoding="utf-8"), strict=True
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
    assert first.place.element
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


def test_no_sample_lies_outside_the_app_s_folder() -> None:
    assert Path(__file__).resolve().parents[1] / "src/avikala_app/samples" == SAMPLES


def test_the_statement_says_where_a_row_may_be_missing() -> None:
    page = json.loads((SAMPLES / "statement" / "pages" / "2.json").read_text("utf-8"))
    assert [one.get("missing_above") for one in page["findings"]] == [True, None]


@pytest.mark.parametrize(
    "cell", [{"header": False}, {"row_span": 1}, {"column_span": 1}]
)
def test_a_cell_leaves_out_what_is_as_usual(cell: dict[str, Any]) -> None:
    """``header`` when it is not one, and a span of 1, are not written."""
    with pytest.raises(ValidationError):
        Cell.model_validate({"row": 1, "column": 1, "text": "a", **cell})


def _elements(page: Page) -> list[dict[str, Any]]:
    return [element.model_dump() for element in page.elements]


@pytest.mark.parametrize("folder", FOLDERS)
def test_a_sample_has_a_result_that_reads_as_its_pages(folder: str) -> None:
    """What is downloaded of a sample is this result: valid, of the pages the
    app shows, and nothing else."""
    data = (SAMPLES / folder / "result.json").read_bytes()
    Draft202012Validator(json.loads(RESULT_SCHEMA.read_bytes())).validate(  # pyright: ignore[reportUnknownMemberType]
        json.loads(data)
    )
    result = Result.model_validate_json(data)

    made = [page_of(n, one) for n, one in enumerate(by_page(result), 1)]

    assert [page.number for page in result.pages] == [
        page.number for page in _document(folder).pages
    ]
    assert [(p.width, p.height) for p in result.pages] == [
        (p.width, p.height) for p in _document(folder).pages
    ]
    assert [_elements(page) for page in made] == [
        _elements(page) for page in _pages(folder)
    ]


@pytest.mark.parametrize("folder", ["delivery", "invoice", "report", "statement"])
def test_a_sample_says_of_its_totals_what_the_app_would(folder: str) -> None:
    made = SAMPLES / folder
    result = Result.model_validate_json((made / "result.json").read_bytes())
    said = findings.table_shapes_and_totals(findings.subject(result))
    listed = json.loads((made / "document.json").read_text())["checks"]
    checks = {one["id"]: one for one in listed}

    assert said.stated is not None
    assert checks["tables"]["name"] == findings.name_by_totals(said.stated)
    # A made-up check of its own sums is what keeps the statement from saying
    # that none were checked.
    *totals, figured, without = said.stated
    unsummed = figured if not any(totals) else without
    assert ("totals" in checks) is bool(unsummed and folder != "statement")
