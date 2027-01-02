"""On paper there is what was read, all of it, and nothing of the desk round it."""

import io
from pathlib import Path
from typing import Any, Literal

import pypdfium2 as pdfium
import pytest
from PIL import Image
from playwright.sync_api import Locator, Page, expect

from browser.conftest import Open, Tab
from browser.viewer_support import open_document
from findings_support import added, change, kept, put
from marks_support import finding, paragraph, recording
from opened_support import element, files, plain_pages
from webapp_support import running

_PAGES = 40
_AT_PAPER: tuple[Literal["light", "dark"], ...] = ("light", "dark")
# A figure can be read where its ink and what is painted round it are this far
# apart, of the 255 steps of grey.
_CLEAR = 90
# Of each kind of cell, the figure it holds; each figure is in the table once.
_FIGURES = {
    "does not add up": "7001.11",
    "doubtful": "7002.22",
    "could not be judged": "7003.33",
    "not read": "7004.44",
    "changed": "7005.55",
    "added": "7006.66",
    "plain": "7007.77",
}
_ROWS = dict(zip(_FIGURES, range(2, 9), strict=True))
_ADDED_STYLE = (
    "Refused to apply a stylesheet because its hash, its nonce, or 'unsafe-inline'"
)


@pytest.mark.parametrize("rest", ["", "&view=one"])
def test_every_page_of_the_text_is_printed_by_day_and_nothing_else(
    open_tab: Open, tmp_path: Path, rest: str
) -> None:
    pages: list[Any] = [
        (
            [paragraph(f"p{number}-0", 0)],
            [finding(f"f{number}", "doubtful", number, element=f"p{number}-0")]
            if number == _PAGES
            else [],
        )
        for number in range(1, _PAGES + 1)
    ]
    tab = open_tab(color_scheme="dark")
    with running(samples=recording(tmp_path, pages)) as app:
        page = open_document(tab, app, "written")
        if rest:
            page.keyboard.press("v")
            expect(page.locator(".stage h2")).to_be_visible()
        parts = page.locator(".read .part")
        expect(parts.first).to_be_attached()
        page.wait_for_load_state("networkidle")
        before = parts.count()
        assert before < _PAGES

        page.emulate_media(media="print", color_scheme="dark")
        page.evaluate("dispatchEvent(new Event('beforeprint'))")
        expect(parts).to_have_count(_PAGES)
        expect(parts.last).to_be_visible()
        expect(page.locator(".read .mark-name").first).to_be_visible()
        for gone in (".dock", ".strip", ".pagepane", ".switch", ".rest", ".one-view"):
            expect(page.locator(gone).first).to_be_hidden()
        ink = page.evaluate("getComputedStyle(document.querySelector('.read')).color")
        assert ink == "rgb(22, 23, 24)"
        # As long as its pages, and not cut at the window's height.
        assert page.evaluate("document.documentElement.scrollHeight > innerHeight * 2")

        page.emulate_media(media="screen", color_scheme="dark")
        page.evaluate("dispatchEvent(new Event('afterprint'))")
        page.wait_for_function(
            "most => document.querySelectorAll('.read .part').length < most",
            arg=_PAGES,
        )
    assert tab.errors == []
    assert tab.violations() == []


def test_a_page_s_mark_at_hand_has_no_outline_on_paper(
    open_tab: Open, tmp_path: Path
) -> None:
    pages: list[Any] = [([paragraph("p1-0", 0)], [finding("f1", "doubtful", 1)])]
    tab = open_tab()
    with running(samples=recording(tmp_path, pages)) as app:
        page = open_document(tab, app, "written")
        page.keyboard.press("j")
        mark = page.locator(".page-marks .mark-name")
        expect(mark).to_have_attribute("aria-current", "true")
        expect(mark).not_to_have_css("outline-style", "none")

        page.emulate_media(media="print")
        expect(mark).to_have_css("outline-style", "none")
    assert tab.errors == []


def _ledger() -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """A table with a cell of each kind, and the findings on them."""
    cells: list[dict[str, Any]] = [
        {"row": 1, "column": 1, "text": "Name", "header": True},
        {"row": 1, "column": 2, "text": "Figure", "header": True},
    ]
    for kind, figure in _FIGURES.items():
        if kind == "added":
            continue
        row = _ROWS[kind] if kind != "plain" else 7
        cells.append({"row": row, "column": 1, "text": f"Entry {row}"})
        read = "1.00" if kind == "changed" else figure
        cells.append({"row": row, "column": 2, "text": read})
    table = {"rows": 7, "columns": 2, "header_rows": 1, "cells": cells}
    element = {
        "id": "t1",
        "type": "table",
        "label": "table",
        "box": [0.1, 0.4, 0.9, 0.8],
        "status": "succeeded",
        "blocks": [{"kind": "table", "table": table}],
    }
    kinds = ("does_not_add_up", "doubtful", "could_not_be_judged", "failed")
    found = [
        finding(f"f{row}", kind, element="t1", block=1, rows=[row], columns=[2])
        for row, kind in enumerate(kinds, 2)
    ]
    return element, found


def _grey(picture: bytes) -> tuple[int, int]:
    held = Image.open(io.BytesIO(picture)).convert("L").getextrema()
    low, high = held
    assert isinstance(low, int)
    assert isinstance(high, int)
    return low, high


# The rectangles of the words of a cell that are what it says now: not those of
# the struck figure, the signs, or what is only for a screen reader.
_WORDS = """(cell) => {
  const found = [];
  const walk = document.createTreeWalker(cell, NodeFilter.SHOW_TEXT);
  for (let node = walk.nextNode(); node; node = walk.nextNode()) {
    const held = node.parentElement;
    if (!node.textContent.trim() || held.closest("del, s, .sr-only, svg")) continue;
    if (getComputedStyle(held).textDecorationLine.includes("line-through")) continue;
    const range = document.createRange();
    range.selectNodeContents(node);
    for (const box of range.getClientRects())
      if (box.width > 2 && box.height > 2 && held.getClientRects().length)
        found.push({ x: box.x, y: box.y, width: box.width, height: box.height,
          text: node.textContent.trim() });
  }
  return found;
}"""


def _shot(tab: Tab, clip: Any) -> bytes:
    """A screenshot, without the one complaint that taking it makes: to take one,
    Playwright's WebKit adds a style to the page, which the policy refuses."""
    errors, violations = len(tab.errors), len(tab.violations())
    data = tab.page.screenshot(clip=clip)
    tab.errors[errors:] = [
        one for one in tab.errors[errors:] if not one.startswith(_ADDED_STYLE)
    ]
    tab.page.evaluate(
        "(from) => window.__violations.splice(from, Infinity, ...window.__violations"
        ".slice(from).filter((one) => !one.startsWith('style-src')))",
        violations,
    )
    return data


def _unreadable(tab: Tab, cells: dict[str, Locator]) -> list[str]:
    """Those of ``cells`` whose figure cannot be told from what is behind it."""
    lost: list[str] = []
    for kind, cell in cells.items():
        cell.scroll_into_view_if_needed()
        words = [
            word
            for word in cell.evaluate(_WORDS)
            if _FIGURES.get(kind, word["text"]) in word["text"]
        ]
        assert words, (kind, cell.inner_html())
        for word in words:
            del word["text"]
            low, high = _grey(_shot(tab, word))
            if high - low < _CLEAR:
                lost.append(f"{kind} ({low} to {high})")
    return lost


def _cell(page: Page, row: int, column: int) -> Locator:
    return page.locator(f'.read td[data-row="{row}"][data-column="{column}"]').first


@pytest.mark.parametrize("theme", _AT_PAPER)
def test_every_figure_can_be_read_on_paper_whatever_is_chosen(
    open_tab: Open, tmp_path: Path, browser_name: str, theme: Literal["light", "dark"]
) -> None:
    element, found = _ledger()
    pages: list[Any] = [([element, paragraph("p1", 0)], found)]
    tab = open_tab(color_scheme=theme)
    lost: list[str] = []
    with running(samples=recording(tmp_path, pages), folder=tmp_path / "k") as app:
        base = kept(app, "written")
        entries = [
            change("t1", "1.00", _FIGURES["changed"], row=6, column=2),
            added("r1", "t1", 8, "Entry added", _FIGURES["added"]),
            change("p1", "Words of p1.", "Words a person put."),
        ]
        status, told = put(app, {**base, "corrections": entries}, "written")
        assert status == 200, told
        page = open_document(tab, app, "written")
        rows = {kind: _ROWS[kind] for kind in _FIGURES if kind != "added"}
        rows["added"] = 8
        rows["plain"] = 7
        cells = {kind: _cell(page, row, 2) for kind, row in rows.items()}
        expect(cells["changed"]).to_contain_text(_FIGURES["changed"])

        def on_paper(state: str) -> None:
            page.emulate_media(media="print", color_scheme=theme)
            lost.extend(f"{state}: {one}" for one in _unreadable(tab, cells))
            lost.extend(f"{state}: {one}" for one in _changed_paragraph(tab))
            if browser_name == "chromium":
                lost.extend(f"{state}: {one}" for one in _in_the_pdf(page))
            page.emulate_media(media="screen", color_scheme=theme)

        on_paper("nothing chosen")
        for kind, row in rows.items():
            _cell(page, row, 1).click()
            expect(_cell(page, row, 1)).to_have_attribute("aria-current", "true")
            on_paper(f"the row of {kind} chosen")
            page.keyboard.press("ArrowRight")
            expect(_cell(page, row, 2)).to_have_attribute("aria-current", "true")
            on_paper(f"the cell of {kind} chosen")
        page.keyboard.press("Escape")
        cells["changed"].hover()
        on_paper("pointed at")
    assert lost == []
    assert tab.errors == []


def _changed_paragraph(tab: Tab) -> list[str]:
    block = tab.page.locator(".read").get_by_text("Words a person put.").first
    block.scroll_into_view_if_needed()
    box = block.bounding_box()
    assert box is not None
    low, high = _grey(_shot(tab, box))
    return [] if high - low >= _CLEAR else [f"the changed paragraph ({low} to {high})"]


def _in_the_pdf(page: Page) -> list[str]:
    """The same of the file that the browser prints, with its background graphics
    and without."""
    lost: list[str] = []
    for graphics in (True, False):
        document = pdfium.PdfDocument(page.pdf(print_background=graphics))
        try:
            for kind, figure in _FIGURES.items():
                seen = False
                for sheet in document:
                    # Its stubs do not name all that it has.
                    text: Any = sheet.get_textpage()
                    # A browser may set each sign apart, with breaks between.
                    held: str = text.get_text_range()
                    signs = [
                        (at, sign) for at, sign in enumerate(held) if not sign.isspace()
                    ]
                    first = "".join(sign for _, sign in signs).find(figure)
                    if first < 0:
                        continue
                    seen = True
                    boxes = [
                        text.get_charbox(at)
                        for at, _ in signs[first : first + len(figure)]
                    ]
                    left = min(box[0] for box in boxes)
                    bottom = min(box[1] for box in boxes)
                    right = max(box[2] for box in boxes)
                    top = max(box[3] for box in boxes)
                    height = sheet.get_size()[1]
                    drawn = sheet.render(scale=4).to_pil().convert("L")
                    part = drawn.crop(
                        (
                            int(left * 4),
                            int((height - top) * 4),
                            int(right * 4),
                            int((height - bottom) * 4),
                        )
                    )
                    low, high = part.getextrema()
                    assert isinstance(low, int)
                    assert isinstance(high, int)
                    if high - low < _CLEAR:
                        lost.append(f"PDF, graphics {graphics}: {kind}")
                if not seen:
                    lost.append(f"PDF, graphics {graphics}: {kind} is not in it")
        finally:
            document.close()
    return lost


def _wide() -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """A table too wide for its side, whose first column is held in place there,
    with marks on cells of that column."""
    across = 16
    cells = [
        {"row": 1, "column": at, "text": f"Heading {at}", "header": True}
        for at in range(1, across + 1)
    ]
    for row in range(2, 6):
        cells.append({"row": row, "column": 1, "text": f"{_FIRST[row]}"})
        cells += [
            {"row": row, "column": at, "text": f"{row}{at}00.00"}
            for at in range(2, across + 1)
        ]
    made = {"rows": 5, "columns": across, "header_rows": 1, "cells": cells}
    element = {
        "id": "t1",
        "type": "table",
        "label": "table",
        "box": [0.1, 0.4, 0.9, 0.8],
        "status": "succeeded",
        "blocks": [{"kind": "table", "table": made}],
    }
    found = [
        finding(f"f{row}", kind, element="t1", block=1, rows=[row], columns=[1])
        for row, kind in ((2, "does_not_add_up"), (3, "doubtful"), (4, "failed"))
    ]
    return element, found


_FIRST = {2: "8001.11", 3: "8002.22", 4: "8004.44", 5: "8005.55"}


def test_a_held_first_column_can_be_read_on_paper_whatever_is_chosen(
    open_tab: Open, tmp_path: Path
) -> None:
    element, found = _wide()
    tab = open_tab()
    lost: list[str] = []
    with running(
        samples=recording(tmp_path, [([element], found)]), folder=tmp_path / "k"
    ) as app:
        base = kept(app, "written")
        entry = change("t1", "8005.55", "8005.99", row=5, column=1)
        status, told = put(app, {**base, "corrections": [entry]}, "written")
        assert status == 200, told
        page = open_document(tab, app, "written")
        expect(page.locator(".read .frame.pinned")).to_be_attached()
        figures = {**_FIRST, 5: "8005.99"}
        cells = {figure: _cell(page, row, 1) for row, figure in figures.items()}

        def on_paper(state: str) -> None:
            page.emulate_media(media="print")
            for figure, cell in cells.items():
                words = [
                    word for word in cell.evaluate(_WORDS) if figure in word["text"]
                ]
                assert words, figure
                for word in words:
                    del word["text"]
                    low, high = _grey(_shot(tab, word))
                    if high - low < _CLEAR:
                        lost.append(f"{state}: {figure} ({low} to {high})")
            page.emulate_media(media="screen")

        on_paper("nothing chosen")
        for row in figures:
            _cell(page, row, 2).click()
            expect(_cell(page, row, 2)).to_have_attribute("aria-current", "true")
            on_paper(f"row {row} chosen")
            page.keyboard.press("ArrowLeft")
            expect(_cell(page, row, 1)).to_have_attribute("aria-current", "true")
            on_paper(f"cell {row} chosen")
    assert lost == []
    assert tab.errors == []


def _summed(number: int, total: str) -> dict[str, Any]:
    """A table of two amounts and their total, which holds."""
    amounts = [f"{int(total[:-3]) - 50}.00", "50.00"]
    rows = "".join(
        f"<tr><td>{name}</td><td>{amount}</td></tr>"
        for name, amount in zip(("Pens", "Paper"), amounts, strict=True)
    )
    html = (
        "<table><thead><tr><th>Item</th><th>Amount</th></tr></thead>"
        f"{rows}<tr><td>Total</td><td>{total}</td></tr></table>"
    )
    return element(number, type="table", text=html, text_format="html")


@pytest.mark.parametrize("theme", _AT_PAPER)
def test_a_total_changed_and_then_marked_can_be_read_on_paper(
    open_tab: Open,
    tmp_path: Path,
    browser_name: str,
    theme: Literal["light", "dark"],
) -> None:
    """Changed and found not to add up, and the same answered "Right as read":
    each with its row chosen."""
    tables = [_summed(1, "110.00"), _summed(2, "210.00")]
    tab = open_tab(color_scheme=theme)
    lost: list[str] = []
    with running(
        opened=files(tmp_path, plain_pages(1), tables), folder=tmp_path / "k"
    ) as app:
        page = open_document(tab, app, "opened")
        parts = page.locator(".read .part.table")
        totals = [
            parts.nth(at).locator('td[data-row="4"][data-column="2"]').first
            for at in (0, 1)
        ]
        names = [
            parts.nth(at).locator('td[data-row="4"][data-column="1"]').first
            for at in (0, 1)
        ]

        def choose(at: int) -> None:
            names[at].click()
            expect(names[at]).to_have_attribute("aria-current", "true")
            page.keyboard.press("ArrowRight")
            expect(totals[at]).to_have_attribute("aria-current", "true")

        for at, now in enumerate(("112.00", "212.00")):
            choose(at)
            page.keyboard.press("e")
            page.locator(".edit:visible").fill(now)
            page.keyboard.press("Enter")
            expect(page.locator(".saving")).to_have_text("Saved")
            # It keeps the field of a change, and the panel says that it fails.
            expect(totals[at]).to_have_attribute("data-kind", "corrected")
            expect(page.locator(".dock")).to_contain_text(
                "something in its table still needs a look"
            )
        choose(1)
        page.keyboard.press("a")
        # The next mark is at hand once one is answered: back to the one answered.
        choose(0)
        choose(1)
        expect(page.locator(".dock h2").first).to_have_text("Left as read")
        expect(page.locator(".saving")).to_have_text("Saved")
        cells = {"changed and marked": totals[0], "changed and left": totals[1]}
        for at in (0, 1):
            names[at].click()
            expect(names[at]).to_have_attribute("aria-current", "true")
            for pressed in ("the row", "the cell"):
                page.emulate_media(media="print", color_scheme=theme)
                state = f"{pressed} of table {at + 1} chosen"
                lost.extend(f"{state}: {one}" for one in _unreadable(tab, cells))
                page.emulate_media(media="screen", color_scheme=theme)
                page.keyboard.press("ArrowRight")
    assert lost == [], browser_name
    assert tab.errors == []
