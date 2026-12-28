"""Tables, formulas and figures in the text, in a real browser."""

import json
import re
from collections.abc import Generator, Mapping
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import pytest
from playwright.sync_api import Locator, Page, Route, expect

from browser.conftest import Open, Tab
from browser.viewer_support import (
    COUNT_PICTURES,
    assert_no_finding_of_axe,
    differ,
    open_document,
    part,
    screenshots,
    shoot,
)
from opened_support import element, files, plain_pages
from webapp_support import running

SAMPLES = Path(__file__).resolve().parents[2] / "src/avikala_app/samples"
GOLDEN = Path(__file__).resolve().parents[4] / "core" / "tests" / "golden"


def _clean(tab: Tab) -> None:
    assert tab.errors == []
    assert tab.violations() == []


def _golden(name: str, page: int) -> list[dict[str, Any]]:
    """The elements of a golden result, put on ``page``."""
    result = json.loads((GOLDEN / name / "expected.json").read_text("utf-8"))
    return [
        {**one, "page": page, "id": f"{name}-{one['id']}", "reading_order": at}
        for at, one in enumerate(
            (one for one in result["elements"] if one["page"] == 1), start=page * 100
        )
    ]


def _cells(table: Locator) -> list[list[tuple[str, str, int, int]]]:
    """Each row of a table of the page: each cell's tag, text, rows and columns,
    without the word of a mark that stands before it."""
    return [
        [tuple(cell) for cell in row]
        for row in table.evaluate(
            "(table) => [...table.rows].map((row) => [...row.cells].map((cell) =>"
            " { const own = cell.cloneNode(true);"
            " own.querySelector('.sign + .away')?.remove();"
            " return [cell.localName, own.textContent.trim(), cell.rowSpan,"
            " cell.colSpan]; }))"
        )
    ]


@pytest.fixture
def golden(open_tab: Open, tmp_path: Path) -> Generator[tuple[Tab, Page]]:
    """The golden tables and figures, a page for each result."""
    names = ["table-html", "table-markdown", "single-stage", "figures"]
    elements = [
        one for number, name in enumerate(names, 1) for one in _golden(name, number)
    ]
    opened = files(tmp_path, plain_pages(len(names)), elements)
    tab = open_tab(height=2400)
    with running(opened=opened) as app:
        page = open_document(tab, app, "opened")
        # Each page's text is fetched by itself, so any of them may come last.
        for number in range(1, len(names) + 1):
            part = page.locator(f'.page[data-page="{number}"] .part').first
            expect(part).to_be_visible()
        yield tab, page
    _clean(tab)


def test_the_golden_tables_show_their_rows_columns_and_spans(
    golden: tuple[Tab, Page],
) -> None:
    _, page = golden

    html = page.locator('.page[data-page="1"] table')
    assert _cells(html) == [
        [("th", text, 1, 1) for text in ("Step", "Pages", "Seconds", "Share")],
        [
            ("td", "Rasterise", 1, 1),
            ("td", "128", 3, 1),
            ("td", "3.1", 1, 1),
            ("td", "4 %", 1, 1),
        ],
        [("td", "Layout", 1, 1), ("td", "41.7", 1, 1), ("td", "49 %", 1, 1)],
        [("td", "Recognition", 1, 1), ("td", "40.2", 1, 1), ("td", "47 %", 1, 1)],
    ]
    markdown = _golden("table-markdown", 1)
    [source] = [one["text"] for one in markdown if one["type"] == "table"]
    rows = [
        [field.strip() for field in line.strip().strip("|").split("|")]
        for number, line in enumerate(source.strip().split("\n"))
        if number != 1
    ]
    shown = _cells(page.locator('.page[data-page="2"] table'))
    assert [[text for _, text, _, _ in row] for row in shown] == rows
    assert {tag for tag, *_ in shown[0]} == {"th"}
    whole = _cells(page.locator('.page[data-page="3"] table'))
    assert [[text for _, text, _, _ in row] for row in whole] == [
        ["Item", "Count"],
        ["Crates", "3"],
    ]
    # As a screen reader is given them: headers, rows and cells.
    reader = page.locator('.page[data-page="1"] .frame').aria_snapshot()
    for name in ("Step", "Pages", "Seconds", "Share"):
        assert f'columnheader "{name}"' in reader
    assert 'cell "128"' in reader
    assert reader.count("row ") + reader.count("row:") >= 4
    expect(page.locator('.page[data-page="3"] .part.other h3.title')).to_have_text(
        "Delivery note"
    )
    expect(page.locator('.page[data-page="3"] pre.code')).to_have_text("ref = A7")


def test_a_row_header_is_read_as_one(open_tab: Open, tmp_path: Path) -> None:
    table = (
        "<table><tr><th>Year</th><th>Rent</th></tr>"
        "<tr><th>2026</th><td>10</td></tr></table>"
    )
    opened = files(
        tmp_path,
        plain_pages(1),
        [element(0, type="table", text=table, text_format="html")],
    )
    tab = open_tab()
    with running(opened=opened) as app:
        page = open_document(tab, app, "opened")
        expect(page.get_by_role("rowheader", name="2026")).to_be_visible()
        expect(page.get_by_role("columnheader", name="Rent")).to_be_visible()
    _clean(tab)


def _recorded(sample: str) -> list[tuple[int, int, int, dict[str, Any]]]:
    """Each table of a sample: its page, the part's place, the block's number and
    the table."""
    found: list[tuple[int, int, int, dict[str, Any]]] = []
    for path in sorted((SAMPLES / sample / "pages").glob("*.json")):
        read = json.loads(path.read_text("utf-8"))
        for at, one in enumerate(read["elements"]):
            for number, block in enumerate(one["blocks"], 1):
                if block["kind"] == "table":
                    found.append((read["number"], at, number, block["table"]))
    return found


@pytest.mark.parametrize(
    "sample", ["statement", "invoice", "delivery", "report", "report-whole"]
)
def test_the_tables_of_the_samples_show_what_was_recorded(
    open_tab: Open, sample: str
) -> None:
    tab = open_tab()
    with running() as app:
        page = open_document(tab, app, sample)
        for number, at, block, table in _recorded(sample):
            page.locator(f'.thumb[data-page="{number}"]').dispatch_event("click")
            shown = page.locator(
                f'{part(page, number, at)} .block[data-block="{block}"] table'
            )
            expect(shown).to_have_count(1)
            rows = _cells(shown)
            assert len(rows) == table["rows"]
            want = [
                [
                    (
                        # A header cell with no words is an ordinary one.
                        "th" if cell.get("header") and cell["text"] else "td",
                        cell["text"],
                        cell.get("row_span", 1),
                        cell.get("column_span", 1),
                    )
                    for cell in table["cells"]
                    if cell["row"] == row
                ]
                for row in range(1, table["rows"] + 1)
            ]
            absent = ("td", "nothing was read here", 1, 1)
            assert [[c for c in row if c != absent] for row in rows] == want
    _clean(tab)


def test_the_formulas_of_a_sample_are_drawn_and_temml_is_asked_for_once(
    open_tab: Open,
) -> None:
    read = json.loads((SAMPLES / "report/pages/1.json").read_text("utf-8"))
    formulas = sum(
        1
        if block["kind"] == "formula"
        else sum("math" in run for run in block.get("runs", []))
        for one in read["elements"]
        for block in one["blocks"]
    )
    tab = open_tab()
    with running() as app:
        page = open_document(tab, app, "statement")
        expect(page.locator(".part").first).to_be_visible()
        temml = [r for r in tab.requests if "temml" in r.url]
        assert temml == [], "Temml is loaded at the first formula only"

        open_document(tab, app, "report")

        expect(page.locator(".tex.is-drawn")).to_have_count(formulas)
        expect(page.locator(".tex:not(.is-drawn)")).to_have_count(0)
        expect(page.locator(".part.formula math").first).to_be_visible()
        # The source is not read out beside the formula.
        expect(page.locator(".tex.is-drawn .source").first).to_be_hidden()
        assert len([r for r in tab.requests if "temml.mjs" in r.url]) == 1
        assert not [r for r in tab.requests if "woff2" in r.url and "Temml" in r.url]
    _clean(tab)


def test_pmb_is_drawn_in_bold_and_sideset_shows_its_source(
    open_tab: Open, tmp_path: Path
) -> None:
    sideset = r"\sideset{_a}{_b}\sum"
    broken = "x^{"
    opened = files(
        tmp_path,
        plain_pages(1),
        [
            element(0, type="formula", text=r"\pmb{x}", text_format="latex"),
            element(1, type="formula", text=sideset, text_format="latex"),
            element(2, text=r"In bold: $\pmb{y}$."),
            element(3, type="formula", text=broken, text_format="latex"),
            element(4, text=rf"Inline: ${sideset}$."),
        ],
    )
    tab = open_tab()
    with running(opened=opened) as app:
        page = open_document(tab, app, "opened")
        expect(page.locator(".tex.is-drawn")).to_have_count(2)
        # A bold italic x and y.
        assert "\U0001d499" in (page.locator(part(page, 1, 0)).text_content() or "")
        assert "\U0001d49a" in (page.locator(part(page, 1, 2)).text_content() or "")
        for at, source, why in [
            (1, sideset, "It uses \\sideset, which the app does not draw."),
            (3, broken, "Expected '}', got 'EOF'."),
            (4, sideset, "It uses \\sideset"),
        ]:
            shown = page.locator(part(page, 1, at))
            expect(shown.locator(".source")).to_be_visible()
            expect(shown.locator(".source")).to_have_text(source)
            expect(shown).to_contain_text("This formula could not be drawn.")
            expect(shown).to_contain_text(why)
            expect(shown.locator("math")).to_have_count(0)
    _clean(tab)


def test_a_table_that_cannot_be_read_is_shown_as_read(
    open_tab: Open, tmp_path: Path
) -> None:
    text = "<table></table>"
    opened = files(
        tmp_path,
        plain_pages(1),
        [element(0, type="table", text=text, text_format="html")],
    )
    tab = open_tab()
    with running(opened=opened) as app:
        page = open_document(tab, app, "opened")
        expect(page.locator(".part")).to_contain_text(
            "This table cannot be read as a grid, so it is shown as it was read."
        )
        expect(page.locator(".part pre")).to_have_text(text)
        expect(page.get_by_role("table")).to_have_count(0)
    _clean(tab)


# --- Choosing a cell --------------------------------------------------------


def _current(page: Page) -> tuple[str, str]:
    """The chosen cell's row and column, as the page says them."""
    cell = page.locator("td.current, th.current")
    expect(cell).to_have_count(1)
    return (
        cell.get_attribute("data-row") or "",
        cell.get_attribute("data-column") or "",
    )


def _ribbon(page: Page) -> list[float]:
    """The numbers of the body of the ribbon of what is chosen, rounded."""
    return page.evaluate(
        "document.querySelector('.bands .now .body').getAttribute('d')"
        ".match(/-?[\\d.]+/g).map(Number)"
    )


@pytest.fixture
def report(open_tab: Open) -> Generator[tuple[Tab, Page]]:
    tab = open_tab()
    with running() as app:
        page = open_document(tab, app, "report")
        expect(page.locator(".part.table table")).to_be_attached()
        yield tab, page
    _clean(tab)


def test_a_cell_is_chosen_by_pointer_and_its_row_tied_to_the_table_s_box(
    report: tuple[Tab, Page],
) -> None:
    _, page = report
    table = page.locator(".part.table")
    cell = table.locator('td[data-row="3"][data-column="2"]')

    cell.click()

    assert _current(page) == ("3", "2")
    expect(cell).to_have_attribute("aria-current", "true")
    expect(table).to_have_class("part table chosen hover ")
    expect(page.locator(".dock")).to_contain_text("page 1, row 3, column 2")
    # The ribbon ends at the row, and starts at the box of the whole table: the
    # place of a row on the page is not known.
    page.wait_for_timeout(300)
    top, bottom = page.evaluate(
        """(() => {
          const desk = document.querySelector('.desk').getBoundingClientRect();
          const row = document.querySelector('.part.table tr[data-row="3"]');
          const found = row.getBoundingClientRect();
          return [found.top - desk.top, found.bottom - desk.top];
        })()"""
    )
    numbers = _ribbon(page)
    assert any(abs(one - top) < 1 for one in numbers), (top, numbers)
    assert any(abs(one - bottom) < 1 for one in numbers), (bottom, numbers)
    read = json.loads((SAMPLES / "report/pages/1.json").read_text("utf-8"))
    [(_, y0, _, y1)] = [
        one["box"] for one in read["elements"] if one["type"] == "table"
    ]
    sheet = page.locator('.paper[data-page="1"]').bounding_box()
    over = page.locator(".bands .now .over").bounding_box()
    assert sheet
    assert over
    assert over["y"] == pytest.approx(sheet["y"] + y0 * sheet["height"], abs=1.5)
    assert over["height"] == pytest.approx((y1 - y0) * sheet["height"], abs=1.5)
    # A click beside the cells, on the part, leaves no cell chosen.
    page.locator(part(page, 1, 2)).click()
    expect(page.locator("td.current")).to_have_count(0)


def test_cells_are_gone_through_by_the_arrow_keys(
    report: tuple[Tab, Page],
) -> None:
    _, page = report
    table = page.locator(".part.table")
    at = table.get_attribute("data-at")
    table.focus()
    page.keyboard.press("Enter")
    expect(table).to_have_class("part table chosen  ")

    page.keyboard.press("ArrowRight")

    assert _current(page) == ("1", "1")
    expect(page.locator("th.current")).to_be_focused()
    page.keyboard.press("ArrowRight")
    page.keyboard.press("ArrowDown")
    page.keyboard.press("ArrowDown")
    assert _current(page) == ("3", "2")
    expect(page.locator("td.current")).to_be_focused()
    # The arrows stay in the table: the part chosen is the same.
    for _ in range(3):
        page.keyboard.press("ArrowUp")
    assert _current(page) == ("1", "2")
    expect(table).to_have_class("part table chosen  ")
    page.keyboard.press("End")
    assert _current(page)[0] == "1"
    last = table.locator("thead th").last
    expect(last).to_be_focused()
    expect(last).to_be_in_viewport(ratio=1)
    page.keyboard.press("Home")
    assert _current(page) == ("1", "1")
    # Out of the cells, and then of the part.
    page.keyboard.press("Escape")
    expect(table).to_be_focused()
    expect(page.locator("th.current, td.current")).to_have_count(0)
    expect(table).to_have_attribute("aria-current", "true")
    page.keyboard.press("Escape")
    expect(page.locator(".part.chosen")).to_have_count(0)
    # And by Tab, from the part into its table.
    page.locator(f'.part[data-at="{at}"]').focus()
    page.keyboard.press("Enter")
    page.keyboard.press("Tab")
    expect(table.locator('th[data-row="1"][data-column="1"]')).to_be_focused()


def test_a_cell_is_found_by_its_block_row_and_column(
    golden: tuple[Tab, Page],
) -> None:
    """What the marks and corrections of later tasks find their places by."""
    _, page = golden

    found = page.evaluate(
        """async () => {
          const { cellNode, rowNode } = await import("/table/table.js");
          const part = document.querySelector('.page[data-page="1"] .part.table');
          const cell = (row, column) =>
            cellNode(part, { block: 1, row, column })?.textContent ?? null;
          return [
            cell(3, 2), cell(4, 1), cell(1, 4), cell(5, 1), cell(1, 5),
            rowNode(part, { block: 1, row: 3 })?.cells[0].textContent,
            rowNode(part, { block: 2, row: 1 }),
          ];
        }"""
    )

    assert found == ["128", "Recognition", "Share", None, None, "Layout", None]


def test_a_wide_table_scrolls_in_its_frame_and_keeps_its_first_column(
    open_tab: Open,
) -> None:
    tab = open_tab(width=390, height=844)
    with running() as app:
        page = open_document(tab, app, "report")
        frame = page.locator(".part.table .frame")
        expect(frame).to_have_attribute("tabindex", "0")
        expect(frame).to_have_attribute("role", "region")
        expect(page.locator(".part.table .more")).to_be_visible()
        first = frame.locator('td[data-row="2"][data-column="1"]')
        first.scroll_into_view_if_needed()
        before = first.bounding_box()
        assert before

        frame.evaluate("(node) => { node.scrollLeft = 200 }")

        after = first.bounding_box()
        assert after
        assert after["x"] == pytest.approx(before["x"], abs=1)
        assert page.evaluate("document.body.scrollWidth <= window.innerWidth")
        # The arrows bring a cell into sight, beside the column that stays.
        frame.locator('td[data-row="2"][data-column="12"]').click()
        for _ in range(12):
            page.keyboard.press("ArrowLeft")
        page.keyboard.press("ArrowRight")
        cell = page.locator("td.current").bounding_box()
        assert cell
        kept = first.bounding_box()
        assert kept
        assert cell["x"] >= kept["x"] + kept["width"] - 1
        assert_no_finding_of_axe(tab)
    _clean(tab)


# --- Figures ----------------------------------------------------------------


def _sample_figure(sample: str, label: str) -> tuple[list[float], dict[str, Any]]:
    """The box of a figure of a sample, and its page."""
    document = json.loads((SAMPLES / sample / "document.json").read_text("utf-8"))
    for one in document["pages"]:
        read = json.loads(
            (SAMPLES / sample / "pages" / f"{one['number']}.json").read_text("utf-8")
        )
        for element_ in read["elements"]:
            if element_["type"] == "figure" and element_.get("label") == label:
                return element_["box"], one
    raise AssertionError(f"no {label} in {sample}")


def _assert_cut_from_the_page(
    page: Page,
    box: list[float],
    paper: Mapping[str, Any],
    crop: Locator | None = None,
) -> None:
    """The picture shows the figure's box of the page's picture, and no more."""
    crop = crop or page.locator(".picture .crop").first
    crop.scroll_into_view_if_needed()
    image = crop.locator("img")
    expect(image).to_be_visible()
    frame = crop.bounding_box()
    held = image.bounding_box()
    assert frame
    assert held
    x0, y0, x1, y1 = box
    assert held["width"] == pytest.approx(frame["width"] / (x1 - x0), abs=1)
    assert held["x"] == pytest.approx(frame["x"] - x0 * held["width"], abs=1)
    assert held["y"] == pytest.approx(frame["y"] - y0 * held["height"], abs=1.5)
    ratio = (x1 - x0) * paper["width"] / ((y1 - y0) * paper["height"])
    assert frame["width"] / frame["height"] == pytest.approx(ratio, rel=0.02)


def test_a_chart_stands_in_the_text_cut_from_the_page(open_tab: Open) -> None:
    box, paper = _sample_figure("report", "chart")
    tab = open_tab()
    with running() as app:
        page = open_document(tab, app, "report")
        chart = page.locator(".part.figure")

        expect(chart).to_have_attribute("aria-label", "Chart, page 1")
        expect(chart.get_by_role("img")).to_have_attribute(
            "alt", "Chart on page 1, cut from the page"
        )
        expect(chart).to_contain_text("What this chart shows was not read.")
        chart.scroll_into_view_if_needed()
        _assert_cut_from_the_page(page, box, paper)
        # Its caption follows it, as it does in the reading order.
        caption = page.locator(".part.figure + .part.caption")
        expect(caption).to_contain_text("Figure 1.")
        # Its width is what it has on the page, at the page's true size.
        crop = chart.locator(".crop").bounding_box()
        assert crop
        natural = (box[2] - box[0]) * paper["width"] * 4 / 3
        assert crop["width"] == pytest.approx(natural, abs=1)
        # Choosing it works as for any part, and it can be shown larger.
        chart.click()
        expect(page.locator(".dock h2")).to_have_text("Chart")
        page.get_by_role("button", name="Show larger").click()
        expect(page.get_by_role("button", name="Whole page")).to_be_visible()
        # In the dark it stays as the page has it.
        page.emulate_media(color_scheme="dark")
        assert chart.get_by_role("img").evaluate(
            "(image) => { const look = getComputedStyle(image);"
            " return [look.filter, look.mixBlendMode, look.opacity] }"
        ) == ["none", "normal", "1"]
    _clean(tab)


@pytest.mark.parametrize("sample", ["delivery", "report", "statement"])
def test_every_figure_of_a_sample_is_its_box_of_the_page(
    open_tab: Open, sample: str
) -> None:
    document = json.loads((SAMPLES / sample / "document.json").read_text("utf-8"))
    tab = open_tab()
    with running() as app:
        page = open_document(tab, app, sample)
        seen = 0
        for paper in document["pages"]:
            number = paper["number"]
            read = json.loads(
                (SAMPLES / sample / "pages" / f"{number}.json").read_text("utf-8")
            )
            for at, one in enumerate(read["elements"]):
                if one["type"] != "figure":
                    continue
                page.locator(f'.thumb[data-page="{number}"]').dispatch_event("click")
                crop = page.locator(f"{part(page, number, at)} .picture .crop")
                _assert_cut_from_the_page(page, one["box"], paper, crop)
                shown = crop.bounding_box()
                assert shown
                x0, _, x1, _ = one["box"]
                per_unit = 4 / 3 if paper["unit"] == "point" else 1
                assert shown["width"] <= (x1 - x0) * paper["width"] * per_unit + 1
                expect(crop.locator("img")).to_have_attribute(
                    "alt",
                    re.compile(rf"^(Chart|Seal|Picture) on page {number}, cut from"),
                )
                seen += 1
        assert seen
    _clean(tab)


def test_every_figure_of_a_golden_result_is_its_box_of_the_page(
    golden: tuple[Tab, Page],
) -> None:
    _, page = golden
    boxes = [
        one["bounding_box"] for one in _golden("figures", 4) if one["type"] == "figure"
    ]
    assert boxes
    paper = page.locator('.paper[data-page="4"]').bounding_box()
    assert paper
    figures = page.locator('.page[data-page="4"] .part.figure')
    expect(figures).to_have_count(len(boxes))
    for at, box in enumerate(boxes):
        crop = figures.nth(at).locator(".picture .crop")
        _assert_cut_from_the_page(page, box, paper, crop)


def test_a_logo_stays_small(open_tab: Open) -> None:
    box, paper = _sample_figure("statement", "image")
    tab = open_tab()
    with running() as app:
        page = open_document(tab, app, "statement")
        _assert_cut_from_the_page(page, box, paper)
        crop = page.locator(".picture .crop").first.bounding_box()
        assert crop
        assert crop["width"] < 60


def test_the_lettering_of_a_figure_follows_its_picture(
    golden: tuple[Tab, Page],
) -> None:
    _, page = golden
    figures = page.locator('.page[data-page="4"] .part.figure')

    expect(figures).to_have_count(2)
    expect(figures.first).to_contain_text("What this picture shows was not read.")
    # Pictures not sent to be read are no failure, and no mark.
    for figure in (figures.first, figures.last):
        expect(figure.locator(".part-failed")).to_have_count(0)
        assert figure.get_attribute("data-kind") is None
    expect(page.locator(".pin")).to_have_count(0)
    # No part needs a look. The third page was read whole, which the table check
    # does not look into, so it is not said that no problem was found.
    expect(page.locator(".dock h2")).to_have_text("Not everything was checked")
    expect(figures.last).to_contain_text(
        "Only the lettering of this chart was read, not what it shows."
    )
    expect(figures.last).to_contain_text("Pages per second, 2026")
    order = figures.last.evaluate(
        "(part) => [...part.children].map((child) => child.className)"
    )
    assert order == ["picture", "block"]


def test_a_picture_keeps_its_room_before_it_is_there_and_is_sharp(
    open_tab: Open, tmp_path: Path
) -> None:
    """Held back, the picture leaves its room, so that nothing jumps; once there,
    it has the pixels for what it shows on a screen of two to a CSS pixel."""
    box = [0.1, 0.1, 0.9, 0.5]
    opened = files(
        tmp_path,
        plain_pages(1),
        [
            element(0, type="figure", layout_label="image", bounding_box=box, text=""),
            element(1, text="Under it."),
        ],
    )
    tab = open_tab(scale=2)
    held: list[Route] = []
    released: list[bool] = []
    tab.page.route(
        "**/image?width=*",
        lambda route: route.continue_() if released else held.append(route),
    )
    with running(opened=opened) as app:
        page = open_document(tab, app, "opened")
        crop = page.locator(".picture .crop")
        expect(crop).to_be_attached()
        under = page.locator(part(page, 1, 1))
        before = (crop.bounding_box(), under.bounding_box())
        assert before[0]
        assert before[0]["height"] > 100
        expect(crop.locator("img")).to_be_hidden()

        released.append(True)
        for route in held:
            route.continue_()

        image = crop.locator("img")
        expect(image).to_be_visible()
        page.wait_for_function(
            "document.querySelector('.picture img').naturalWidth > 0"
        )
        assert (crop.bounding_box(), under.bounding_box()) == before
        shown = before[0]["width"]
        natural = image.evaluate("(node) => node.naturalWidth")
        assert natural * (box[2] - box[0]) >= shown * 2 - 2, (natural, shown)


def test_many_figures_hold_few_pictures(open_tab: Open, tmp_path: Path) -> None:
    elements = [
        element(number, page, type="figure", layout_label="chart", text="")
        for page in range(1, 21)
        for number in range(8)
    ]
    opened = files(tmp_path, plain_pages(20), elements)
    tab = open_tab()
    tab.context.add_init_script(COUNT_PICTURES)
    with running(opened=opened) as app:
        page = open_document(tab, app, "opened")
        for number in (1, 9, 20, 2):
            page.locator(f'.thumb[data-page="{number}"]').dispatch_event("click")
            expect(
                page.locator(f'.part[data-page="{number}"] img').first
            ).to_be_visible()
            page.wait_for_timeout(300)
        assert page.evaluate("window.__most") <= 12
        hosts = {urlsplit(r.url).netloc for r in tab.requests if r.url[:4] == "http"}
        assert hosts == {f"127.0.0.1:{app.port}"}
    _clean(tab)


def test_the_pictures_of_figures_go_with_the_file(
    open_tab: Open, tmp_path: Path
) -> None:
    """Once the file is gone, what stands for a figure says what was not read."""
    opened = files(
        tmp_path,
        plain_pages(6),
        [element(0, page, type="figure", text="") for page in range(1, 7)],
    )
    tab = open_tab()
    with running(opened=opened) as app:
        page = open_document(tab, app, "opened")
        expect(page.locator(".part img").first).to_be_visible()
        opened[0].unlink()
        page.locator('.thumb[data-page="6"]').click()
        expect(page.locator(".part img")).to_have_count(0)
        expect(page.locator('.part[data-page="6"]')).to_contain_text(
            "What this picture shows was not read."
        )


# --- How it looks -----------------------------------------------------------

_SHOTS = {
    "statement": ".part.table",
    "invoice": ".part.table",
    "delivery": ".part.table",
    "report": ".part.formula",
    "report-whole": ".part table",
}


@pytest.mark.parametrize("sample", sorted(_SHOTS))
def test_tables_formulas_and_figures_show_in_both_themes(
    open_tab: Open, browser_name: str, sample: str
) -> None:
    tab = open_tab()
    with running() as app:
        page = open_document(tab, app, sample)
        expect(page.locator(_SHOTS[sample]).first).to_be_attached()
        for theme in ("light", "dark"):
            page.emulate_media(color_scheme=theme)  # pyright: ignore[reportArgumentType]
            for width, height in ((1440, 900), (1024, 800), (390, 844)):
                page.set_viewport_size({"width": width, "height": height})
                page.evaluate("document.fonts.ready")
                for where, at in [("top", 0), ("middle", 0.45), ("end", 1)]:
                    page.locator(".texts").evaluate(
                        "(pane, at) => { pane.scrollTop ="
                        " at * (pane.scrollHeight - pane.clientHeight) }",
                        at,
                    )
                    page.wait_for_timeout(400)
                    shoot(
                        tab,
                        screenshots(
                            browser_name, f"content-{sample}-{where}-{theme}-{width}"
                        ),
                    )
                    if width != 1024:
                        assert_no_finding_of_axe(tab)
                assert page.evaluate("document.body.scrollWidth <= window.innerWidth")
    _clean(tab)


def test_a_jump_stays_on_its_page_as_the_page_above_fills(
    open_tab: Open, tmp_path: Path
) -> None:
    """A page above the one jumped to can grow by thousands of pixels when what
    was read on it arrives; the page stays where it is."""
    elements = [
        element(number, page, reading_order=page * 100 + number)
        for page in range(1, 13)
        for number in range(40)
    ]
    opened = files(tmp_path, plain_pages(12), elements)
    tab = open_tab()
    held: list[Route] = []
    released: list[bool] = []
    tab.page.route(
        "**/pages/9",
        lambda route: route.continue_() if released else held.append(route),
    )
    with running(opened=opened) as app:
        page = open_document(tab, app, "opened")
        expect(page.locator(".part").first).to_be_visible()
        page.locator('.thumb[data-page="10"]').click()
        first = page.locator('.part[data-page="10"][data-at="0"]')
        expect(first).to_be_in_viewport()

        released.append(True)
        for route in held:
            route.continue_()
        expect(page.locator('.part[data-page="9"]')).to_have_count(40)

        page.wait_for_timeout(300)
        expect(first).to_be_in_viewport()
    _clean(tab)


def test_a_formula_that_is_not_drawn_for_its_size_says_why(
    open_tab: Open, tmp_path: Path
) -> None:
    """One that is too long says that; past what a page draws, the page says how
    many are shown as their source."""
    many = " ".join(["$x$"] * 210)
    opened = files(
        tmp_path,
        plain_pages(1),
        [
            element(0, type="formula", text="x+" * 4000, text_format="latex"),
            element(1, text=many),
        ],
    )
    tab = open_tab()
    with running(opened=opened) as app:
        page = open_document(tab, app, "opened")
        long = page.locator(part(page, 1, 0))
        expect(long).to_contain_text(
            "This formula could not be drawn. It is too long to draw."
        )
        expect(long).not_to_contain_text("very many")
        expect(page.locator(".tex.is-drawn")).to_have_count(200)
        expect(page.locator(".page[data-page='1'] > .cut-note")).to_have_text(
            "10 formulas of this page are shown as their source, as it holds very many."
        )
    _clean(tab)


def test_accents_are_painted_where_they_are_styled(
    open_tab: Open, tmp_path: Path
) -> None:
    """WebKit works out an accent's offset at once, but paints it only once the
    style changes again; until then a hat floats far above its letter."""
    latex = r"\hat{y} = \vec{w} \cdot \bar{x}"
    one = element(0, type="formula", text=latex, text_format="latex")
    tab = open_tab()
    with running(opened=files(tmp_path, plain_pages(1), [one])) as app:
        page = open_document(tab, app, "opened")
        formula = page.locator(".tex.is-drawn")
        expect(formula).to_be_attached()
        # Before the screenshots: to take one, Playwright's WebKit adds a style
        # to the page, which the policy refuses.
        _clean(tab)
        page.wait_for_timeout(300)
        before = formula.screenshot()
        page.evaluate(
            """(() => { for (const node of document.querySelectorAll('.tex mo')) {
              node.style.transform = 'translate(0px, 0px)';
              node.getBoundingClientRect();
              node.style.removeProperty('transform');
            } })()"""
        )
        page.wait_for_timeout(300)

        assert not differ(formula.screenshot(), before)


def test_figures_come_back_with_a_page_tried_again(
    open_tab: Open, tmp_path: Path
) -> None:
    """A page that cannot be drawn has no figure to cut; tried again, it has."""
    figure = element(0, type="figure", layout_label="chart", text="")
    opened = files(tmp_path, plain_pages(1), [figure])
    tab = open_tab()
    failing = [True]

    def answer(route: Route) -> None:
        if failing[0]:
            route.fulfill(status=500, json={"error": "failed"})
        else:
            route.continue_()

    with running(opened=opened) as app:
        tab.context.route("**/pages/1/image?*", answer)
        page = open_document(tab, app, "opened")
        again = page.get_by_role("button", name="Try again")
        expect(again).to_be_visible()
        expect(page.locator(".part .crop")).to_have_count(0)
        expect(page.locator(".part.figure")).to_contain_text("was not read")

        failing[0] = False
        again.click()

        expect(page.locator(".part .crop img")).to_be_visible()
    # The browser's own word of the answers that failed.
    tab.errors.clear()
    assert tab.violations() == []


def test_a_figure_is_kept_when_the_app_stops_and_drawn_when_it_is_back(
    open_tab: Open, tmp_path: Path
) -> None:
    """A figure's picture is held to the rules of the pages: what is shown stays,
    and what could not be had is asked for once the app answers, with nothing
    said to be wrong with the page."""
    elements = [
        element(0, page, type="figure", layout_label="chart", text="")
        for page in (1, 30)
    ]
    opened = files(tmp_path, plain_pages(40), elements)
    tab = open_tab()
    first = tab.page.locator('.part[data-page="1"] .crop img')
    with running(opened=opened) as app:
        # What was read on every page is had before the app stops.
        with tab.page.expect_response(lambda one: one.url.endswith("/pages/30")):
            page = open_document(tab, app, "opened")
        expect(first).to_be_visible()
        port = app.port

    # A small picture of a page not yet looked at is asked for, which is what
    # tells the page that the app is gone, and nothing that is shown moves.
    page.locator('.thumb[data-page="30"]').scroll_into_view_if_needed()
    expect(page.get_by_role("alert")).to_contain_text("The app has stopped")
    expect(first).to_be_visible()
    page.locator('.thumb[data-page="30"]').click()
    later = page.locator('.part[data-page="30"]')
    expect(page.locator('.paper[data-page="30"]')).to_contain_text("Not shown")
    expect(later).to_contain_text("What this chart shows was not read.")
    expect(later.locator("img:visible")).to_have_count(0)

    with running(opened=opened, at_port=port):
        expect(page.get_by_role("alert")).to_have_count(0, timeout=15_000)
        expect(later.locator(".crop img")).to_be_visible()
    tab.errors.clear()
    assert tab.violations() == []
