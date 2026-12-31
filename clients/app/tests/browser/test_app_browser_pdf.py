"""The PDF button of the download screen: the browser's print window opens only
once every page, picture and formula of the document is there, so that no sheet
is missing one without a word; with the notes of the download screen at the top,
under the name the files have."""

from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pypdfium2 as pdfium
import pytest
from playwright.sync_api import Locator, Page, Route, expect

from browser.conftest import Open
from browser.viewer_support import (
    assert_no_finding_of_axe,
    open_document,
    screenshots,
    shoot,
)
from marks_support import finding, paragraph, recording
from opened_support import element, plain_pages, result_of
from webapp_support import running

_PAGES = 40

# What stands on the sheets at the moment the print window is asked for, as the
# browser would lay them out.
_PRINTER = """
window.__printed = [];
window.print = () => {
  const texts = document.querySelector(".texts");
  window.__printed.push({
    title: document.title,
    parts: texts.querySelectorAll(".part").length,
    notes: texts.firstElementChild?.matches(".paper-notes")
      ? texts.firstElementChild.textContent : null,
    pictures: [...texts.querySelectorAll(".picture img")].map(
      (image) => image.complete && image.naturalWidth > 0 && !image.hidden),
    formulas: [texts.querySelectorAll(".tex").length,
      texts.querySelectorAll(".tex.is-drawn").length],
  });
};
"""


def _figure(identifier: str) -> dict[str, Any]:
    return {
        "id": identifier,
        "type": "figure",
        "label": "chart",
        "box": [0.2, 0.6, 0.8, 0.85],
        "status": "succeeded",
        "blocks": [],
    }


def _formula(identifier: str) -> dict[str, Any]:
    return {
        "id": identifier,
        "type": "formula",
        "label": "display_formula",
        "box": [0.2, 0.3, 0.8, 0.4],
        "status": "succeeded",
        "blocks": [{"kind": "formula", "latex": "a^2 + b^2 = c^2"}],
    }


def _long(folder: Path, figures: Sequence[int] = ()) -> Path:
    """Forty pages, with a chart on those of ``figures`` and a formula on the
    last."""
    pages: list[Any] = []
    for number in range(1, _PAGES + 1):
        elements = [paragraph(f"p{number}-0", 0)]
        if number in figures:
            elements.append(_figure(f"p{number}-1"))
        if number == _PAGES:
            elements.append(_formula(f"p{number}-2"))
        found = [finding("f", "doubtful", number, element=f"p{number}-0")]
        pages.append((elements, found if number == 7 else []))
    made = recording(folder, pages)
    # The files of a document are made from its result.
    read = [element(0, number) for number in range(1, _PAGES + 1)]
    result = result_of(plain_pages(_PAGES), read)
    (made / "written" / "result.json").write_bytes(result)
    return made


def _screen_of_files(page: Page) -> Locator:
    page.get_by_role("button", name="Download", exact=True).click()
    screen = page.locator("dialog.take")
    expect(screen.locator('li[data-format="pdf"]')).to_be_visible()
    return screen


def _press_print(screen: Locator) -> Locator:
    button = screen.locator('li[data-format="pdf"] .button.main')
    button.click()
    return button


def _words(pdf: bytes) -> str:
    document = pdfium.PdfDocument(pdf)
    try:
        return "\n".join(page.get_textpage().get_text_bounded() for page in document)
    finally:
        document.close()


def test_forty_pages_printed_at_once_lack_none(
    open_tab: Open, browser_name: str, tmp_path: Path
) -> None:
    tab = open_tab()
    # More pages with a picture than are ever held on screen at once.
    charts = range(2, 34, 2)
    with running(samples=_long(tmp_path, charts)) as app:
        tab.page.add_init_script(_PRINTER)
        page = open_document(tab, app, "written")
        assert page.locator(".read .part").count() < _PAGES
        screen = _screen_of_files(page)

        _press_print(screen)
        page.wait_for_function("() => window.__printed.length === 1")
        [printed] = page.evaluate("window.__printed")
        assert printed["parts"] == _PAGES + len(charts) + 1
        assert printed["pictures"] == [True] * len(charts)
        assert printed["formulas"] == [1, 1]
        assert printed["title"] == "written"
        assert "A sample written by hand" in printed["notes"]
        assert "1 place is still marked, on page 7" in printed["notes"]

        if browser_name == "chromium":
            sheets = page.pdf()
            said = _words(sheets)
            assert "Words of p1-0." in said
            assert f"Words of p{_PAGES}-0." in said
            assert said.index("A sample written by hand") < said.index("Words of p1-0.")

        # Back at the page, what was held for paper is let go.
        screen.get_by_role("button", name="Close").click()
        page.wait_for_function(
            "most => document.querySelectorAll('.read .part').length < most",
            arg=_PAGES,
        )
        expect(page.locator(".paper-notes")).to_have_count(0)
        assert page.title() == "written.pdf, page beside text"
    assert tab.errors == []
    assert tab.violations() == []


@pytest.mark.parametrize("rest", ["", "&view=one"])
def test_print_of_the_screen_holds_no_part_of_it(
    open_tab: Open, tmp_path: Path, rest: str
) -> None:
    tab = open_tab()
    with running(samples=_long(tmp_path, (3,))) as app:
        tab.page.add_init_script(_PRINTER)
        page = open_document(tab, app, "written")
        if rest:
            page.keyboard.press("v")
            expect(page.locator(".stage h2")).to_be_visible()
        screen = _screen_of_files(page)
        _press_print(screen)
        page.wait_for_function("() => window.__printed.length === 1")
        [printed] = page.evaluate("window.__printed")
        assert printed["pictures"] == [True]
        # A picture of a page not on screen is as sharp as it is shown.
        assert (
            page.evaluate("document.querySelector('.read .picture img').naturalWidth")
            >= 200
        )
        page.emulate_media(media="print")
        for gone in ("dialog.take", ".dock", ".strip", ".pagepane", ".one-view"):
            expect(page.locator(gone).first).to_be_hidden()
        expect(page.locator(".paper-notes")).to_be_visible()
        expect(page.locator(".read .part").last).to_be_visible()


def test_a_page_that_cannot_be_had_stops_it_with_the_reason(
    open_tab: Open, tmp_path: Path
) -> None:
    tab = open_tab()

    def refused(route: Route) -> None:
        route.fulfill(status=500, body="{}", content_type="application/json")

    with running(samples=_long(tmp_path)) as app:
        tab.page.add_init_script(_PRINTER)
        tab.page.route("**/api/documents/written/pages/23", refused)
        page = open_document(tab, app, "written")
        screen = _screen_of_files(page)

        # By key, as not every browser gives a button the focus as it is clicked.
        button = screen.locator('li[data-format="pdf"] .button.main')
        button.press("Enter")
        row = screen.locator('li[data-format="pdf"]')
        expect(row.get_by_role("alert")).to_have_text(
            "Page 23 could not be had, so nothing was printed."
        )
        assert page.evaluate("window.__printed") == []
        expect(button).to_contain_text("Print…")
        expect(button).to_be_focused()
        expect(page.locator(".paper-notes")).to_have_count(0)

        # Had again, it prints.
        page.unroute("**/api/documents/written/pages/23")
        button.click()
        page.wait_for_function("() => window.__printed.length === 1")
        expect(row.get_by_role("alert")).to_have_count(0)


def test_a_picture_that_cannot_be_had_stops_it_with_the_reason(
    open_tab: Open, tmp_path: Path
) -> None:
    tab = open_tab()

    def refused(route: Route) -> None:
        route.fulfill(status=500, body="{}", content_type="application/json")

    with running(samples=_long(tmp_path, (31,))) as app:
        tab.page.add_init_script(_PRINTER)
        tab.page.route("**/api/documents/written/pages/31/image**", refused)
        page = open_document(tab, app, "written")
        screen = _screen_of_files(page)

        _press_print(screen)
        expect(
            screen.locator('li[data-format="pdf"]').get_by_role("alert")
        ).to_have_text("A picture of page 31 could not be had, so nothing was printed.")
        assert page.evaluate("window.__printed") == []


@pytest.mark.parametrize("how", ["Stop", "Close"])
def test_it_can_be_stopped_while_the_pages_are_on_their_way(
    open_tab: Open, tmp_path: Path, how: str
) -> None:
    tab = open_tab()
    held: list[Route] = []

    with running(samples=_long(tmp_path)) as app:
        tab.page.add_init_script(_PRINTER)
        tab.page.route("**/api/documents/written/pages/23", held.append)
        page = open_document(tab, app, "written")
        screen = _screen_of_files(page)

        button = _press_print(screen)
        row = screen.locator('li[data-format="pdf"]')
        expect(row.locator(".getting")).to_contain_text("Getting page 23 of 40…")
        expect(button).to_contain_text("Stop")
        if how == "Stop":
            button.click()
            expect(button).to_contain_text("Print…")
            expect(row.locator(".getting")).to_have_count(0)
            expect(row.get_by_role("alert")).to_have_count(0)
        else:
            screen.get_by_role("button", name="Close").click()
            expect(screen).to_have_count(0)
        for route in held:
            route.continue_()
        # Nothing comes of it once the page is there.
        page.wait_for_function(
            "() => document.querySelectorAll('.strip .thumb .number').length > 0"
        )
        page.wait_for_load_state("networkidle")
        assert page.evaluate("window.__printed") == []
        expect(page.locator(".paper-notes")).to_have_count(0)


def test_changes_are_on_paper_and_as_read_there_is_no_button(
    open_tab: Open, tmp_path: Path
) -> None:
    tab = open_tab()
    with running(folder=tmp_path) as app:
        tab.page.add_init_script(_PRINTER)
        page = open_document(tab, app, "delivery")
        page.locator('.part tr[data-row="4"] td[data-column="4"]').click()
        page.get_by_role("button", name="Change it").click()
        field = page.get_by_role("textbox", name="What the page says")
        field.fill("48")
        field.press("Enter")
        expect(page.locator(".dock .done")).to_be_visible()

        screen = _screen_of_files(page)
        row = screen.locator('li[data-format="pdf"]')
        expect(row).to_contain_text("with your changes")
        _press_print(screen)
        page.wait_for_function("() => window.__printed.length === 1")
        [printed] = page.evaluate("window.__printed")
        assert "With your 1 change." in printed["notes"]
        assert printed["title"] == "delivery-note-4471"
        expect(page.locator(".read td[data-column='4']").nth(2)).to_contain_text("48")

        screen.get_by_role("button", name="As read").click()
        expect(row).to_contain_text("what the screen shows, with your changes")
        expect(row.get_by_role("button")).to_have_count(0)


@pytest.mark.parametrize("width", [1280, 390])
@pytest.mark.parametrize("scheme", ["light", "dark"])
def test_the_three_groups_fit_and_read(
    open_tab: Open, browser_name: str, width: int, scheme: str
) -> None:
    tab = open_tab(width=width, height=900, color_scheme=scheme)
    with running() as app:
        page = open_document(tab, app, "delivery")
        screen = _screen_of_files(page)
        headings = screen.locator("h3").all_inner_texts()
        assert headings[-3:] == [
            "To read and send",
            "The figures",
            "For programs and notes",
        ]
        wide = page.evaluate(
            "(() => { const d = document.querySelector('dialog.take');"
            " return d.scrollWidth - d.clientWidth; })()"
        )
        assert wide == 0
        shoot(tab, screenshots(browser_name, f"take-groups-{width}-{scheme}"))
        assert_no_finding_of_axe(tab)
    assert tab.errors == []
    assert tab.violations() == []


def test_the_pdf_button_is_reached_and_used_by_keyboard_alone(
    open_tab: Open, browser_name: str
) -> None:
    tab = open_tab()
    with running() as app:
        tab.page.add_init_script(_PRINTER)
        page = open_document(tab, app, "delivery")
        page.get_by_role("button", name="Download", exact=True).focus()
        page.keyboard.press("Enter")
        screen = page.locator("dialog.take")
        button = screen.get_by_role("button", name="Print… to PDF")
        expect(button).to_be_visible()
        step = "Alt+Tab" if browser_name == "webkit" else "Tab"
        for _ in range(6):
            if button.evaluate("one => one === document.activeElement"):
                break
            page.keyboard.press(step)
        expect(button).to_be_focused()
        page.keyboard.press("Enter")
        page.wait_for_function("() => window.__printed.length === 1")
