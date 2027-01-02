"""The PDF button of the download screen: the browser's print window opens only
once every page, picture and formula of the document is there, so that no sheet
is missing one without a word; with the notes of the download screen at the top,
under the name the files have."""

import json
import re
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pypdfium2 as pdfium
import pytest
from playwright.sync_api import Locator, Page, Route, expect

from avikala_app.sources.recording import SAMPLES
from browser.conftest import Open
from browser.viewer_support import (
    assert_no_finding_of_axe,
    open_document,
    screenshots,
    shoot,
    to_next_mark,
)
from findings_support import change, corrected, put
from marks_support import finding, paragraph, recording
from opened_support import element, files, plain_pages, result_of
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
    count: texts.querySelector('tr[data-row="4"] td[data-column="4"]')?.textContent,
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
        page.wait_for_timeout(600)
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
    going: list[bool] = []

    def hold(route: Route) -> None:
        if going:
            route.continue_()
        else:
            held.append(route)

    with running(samples=_long(tmp_path)) as app:
        tab.page.add_init_script(_PRINTER)
        tab.page.route("**/api/documents/written/pages/23", hold)
        page = open_document(tab, app, "written")
        screen = _screen_of_files(page)

        button = _press_print(screen)
        row = screen.locator('li[data-format="pdf"]')
        expect(row.locator(".getting")).to_contain_text("Getting page 23 of 40…")
        expect(button).to_contain_text("Stop")
        if how == "Stop":
            # Not at once: a second press within half a second is no press.
            page.wait_for_timeout(600)
            button.click()
            expect(button).to_contain_text("Print…")
            expect(row.locator(".getting")).to_have_count(0)
            expect(row.get_by_role("alert")).to_have_text("Nothing was printed.")
        else:
            screen.get_by_role("button", name="Close").click()
            expect(screen).to_have_count(0)
        # What is asked for from now on goes through.
        going.append(True)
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


_CHANGED = "It changed while the pages were gathered, so nothing was printed."


def _change_the_count(page: Page, value: str, row: int = 4) -> None:
    """Put ``value`` for a count of the delivery note's table."""
    page.locator(f'.part tr[data-row="{row}"] td[data-column="4"]').click()
    page.get_by_role("button", name="Change it").click()
    field = page.get_by_role("textbox", name="What the page says")
    field.fill(value)
    field.press("Enter")


def _why_not(screen: Locator) -> Locator:
    return screen.locator('li[data-format="pdf"]').get_by_role("alert")


def test_a_change_saved_in_another_window_is_on_the_paper(
    open_tab: Open, tmp_path: Path
) -> None:
    first, second = open_tab(), open_tab()
    with running(folder=tmp_path) as app:
        first.page.add_init_script(_PRINTER)
        page = open_document(first, app, "delivery")
        expect(page.locator('.part tr[data-row="4"]')).to_be_visible()
        other = open_document(second, app, "delivery")
        _change_the_count(other, "48")
        expect(other.locator(".dock .done")).to_be_visible()

        _press_print(_screen_of_files(page))

        page.wait_for_function("() => window.__printed.length === 1")
        [printed] = page.evaluate("window.__printed")
        assert printed["count"] is not None
        assert "48" in printed["count"]
        assert "With your 1 change." in printed["notes"]


def test_a_change_saved_while_the_pages_are_gathered_stops_the_print(
    open_tab: Open, tmp_path: Path
) -> None:
    tab = open_tab()
    pages = SAMPLES / "delivery" / "pages"
    [table] = [
        one
        for one in json.loads((pages / "1.json").read_text("utf-8"))["elements"]
        if one["type"] == "table"
    ]
    [cell] = [
        one
        for one in table["blocks"][0]["table"]["cells"]
        if (one["row"], one["column"]) == (4, 4)
    ]
    saved: list[int] = []

    with running(folder=tmp_path) as app:
        tab.page.add_init_script(_PRINTER)
        page = open_document(tab, app, "delivery")
        screen = _screen_of_files(page)

        def meanwhile(route: Route) -> None:
            if not saved:
                entry = change(table["id"], cell["text"], "48", row=4, column=4)
                status, said = put(
                    app, corrected(app, entry, document="delivery"), "delivery"
                )
                assert status == 200, said
                saved.append(status)
            route.continue_()

        page.route("**/api/documents/delivery/pages/1", meanwhile)
        _press_print(screen)

        expect(_why_not(screen)).to_have_text(_CHANGED)
        assert page.evaluate("window.__printed") == []
        expect(page.locator(".paper-notes")).to_have_count(0)

        # Pressed again, the change is on the paper.
        page.wait_for_timeout(600)
        _press_print(screen)
        page.wait_for_function("() => window.__printed.length === 1")
        [printed] = page.evaluate("window.__printed")
        assert "48" in printed["count"]


def test_what_is_not_saved_against_another_window_is_to_be_settled_first(
    open_tab: Open, tmp_path: Path
) -> None:
    first, second = open_tab(), open_tab()
    with running(folder=tmp_path) as app:
        first.page.add_init_script(_PRINTER)
        page = open_document(first, app, "delivery")
        expect(page.locator('.part tr[data-row="4"]')).to_be_visible()
        other = open_document(second, app, "delivery")
        _change_the_count(other, "48")
        expect(other.locator(".dock .done")).to_be_visible()
        # Typed over what the other window had saved.
        _change_the_count(page, "7", row=3)
        keep = page.get_by_role("button", name="Keep both")
        expect(keep).to_be_visible()

        screen = _screen_of_files(page)
        _press_print(screen)

        expect(_why_not(screen)).to_have_text(
            "Another window saved changes here too, so nothing was printed. "
            "Say which to keep, then print."
        )
        assert page.evaluate("window.__printed") == []
        screen.get_by_role("button", name="Close").click()
        keep.click()
        expect(keep).to_have_count(0)
        _press_print(_screen_of_files(page))
        page.wait_for_function("() => window.__printed.length === 1")
        [printed] = page.evaluate("window.__printed")
        assert "48" in printed["count"]
        assert "With your 2 changes." in printed["notes"]


@pytest.mark.parametrize(
    ("what", "why"),
    [
        ("result", "It was read again in another window"),
        ("language", "It changed while the pages were gathered"),
    ],
)
def test_another_reading_or_language_stops_the_print(
    open_tab: Open, what: str, why: str
) -> None:
    tab = open_tab()
    printing: list[bool] = []
    asked: list[int] = []
    other = {"result": f"sha256:{'f' * 64}", "language": "hi"}

    def elsewhere(route: Route) -> None:
        answer = route.fetch()
        found = answer.json()
        if printing:
            asked.append(answer.status)
            # Another reading is found at once; another language only after the
            # pages were gathered, by the second answer.
            if what == "result" or len(asked) > 1:
                found[what] = other[what]
        route.fulfill(response=answer, json=found)

    with running() as app:
        tab.page.add_init_script(_PRINTER)
        page = open_document(tab, app, "delivery")
        page.route(re.compile(r"/api/documents/delivery/downloads(\?.*)?$"), elsewhere)
        screen = _screen_of_files(page)
        printing.append(True)

        _press_print(screen)

        expect(_why_not(screen)).to_have_text(f"{why}, so nothing was printed.")
        assert page.evaluate("window.__printed") == []


_PAPER = """
window.__printed = [];
window.print = () => {
  const texts = document.querySelector(".texts");
  window.__printed.push({
    notes: texts.querySelector(".paper-notes")?.innerText,
    places: [...texts.querySelectorAll(".paper-places li")].map((one) => one.innerText),
    refs: [...texts.querySelectorAll("[data-paper-ref]")].map(
      (node) => [node.tagName, node.dataset.paperRef, node.textContent]),
    wide: [...texts.querySelectorAll("[data-too-wide]")].map(
      (node) => node.dataset.tooWide),
    last: texts.lastElementChild?.className,
  });
};
"""


def _sums(*rows: str) -> str:
    head = "<tr><th>Item</th><th>Sum</th></tr>"
    return f"<table>{head}{''.join(rows)}</table>"


def _row(name: str, amount: str) -> str:
    return f"<tr><td>{name}</td><td>{amount}</td></tr>"


def _written(folder: Path, *tables: str) -> tuple[Path, Path]:
    elements = [
        element(number, type="table", text=text, text_format="html")
        for number, text in enumerate(tables, 1)
    ]
    return files(folder, plain_pages(1), elements)


def _printed(page: Page) -> dict[str, Any]:
    _press_print(_screen_of_files(page))
    page.wait_for_function("() => window.__printed.length === 1")
    [printed] = page.evaluate("window.__printed")
    return printed


def test_each_mark_is_listed_on_the_last_sheet_with_a_number_at_its_cell(
    open_tab: Open, tmp_path: Path
) -> None:
    tab = open_tab()
    wrong = _sums(_row("Tea", "4"), _row("Coffee", "3"), _row("Total", "250"))
    with running(opened=_written(tmp_path, wrong)) as app:
        tab.page.add_init_script(_PAPER)
        page = open_document(tab, app, "opened")
        printed = _printed(page)

        first, second = printed["places"]
        assert first.startswith("Does not add up, page 1, table, Total")
        assert "read as 250" in first
        assert second.startswith("Could not be judged, page 1, table, ")
        assert ["TD", "1", "Does not add up: 250"] in printed["refs"]
        assert "The places to look at are listed on the last page." in printed["notes"]
        assert printed["last"] == "paper-places"
        page.emulate_media(media="print")
        expect(page.locator(".paper-places")).to_be_visible()
        # The number is drawn after the figure.
        first_ref = page.locator('[data-paper-ref="1"]')
        assert "1" in first_ref.evaluate(
            "(node) => getComputedStyle(node, '::after').content"
        )
        page.emulate_media(media="screen")
        page.keyboard.press("Shift")
        expect(page.locator(".paper-places")).to_have_count(0)
        expect(page.locator("[data-paper-ref]")).to_have_count(0)


def test_a_total_left_as_read_still_says_so_on_paper(
    open_tab: Open, tmp_path: Path
) -> None:
    tab = open_tab()
    wrong = _sums(_row("Tea", "4"), _row("Coffee", "3"), _row("Total", "250"))
    with running(opened=_written(tmp_path, wrong), folder=tmp_path / "kept") as app:
        tab.page.add_init_script(_PAPER)
        page = open_document(tab, app, "opened")
        to_next_mark(page)
        page.get_by_role("button", name="Right as read").click()
        expect(page.locator(".saving")).to_have_text("Saved")
        printed = _printed(page)

        [left] = [
            one for one in printed["places"] if one.startswith("Left as read by you")
        ]
        assert "page 1, table, Total" in left
        assert "read as 250" in left


def test_with_a_change_that_is_not_saved_the_paper_says_one_true_thing(
    open_tab: Open, tmp_path: Path
) -> None:
    tab = open_tab()

    def lost(route: Route) -> None:
        if route.request.method == "PUT":
            route.abort()
        else:
            route.continue_()

    with running(folder=tmp_path) as app:
        tab.page.add_init_script(_PAPER)
        tab.page.route("**/corrections", lost)
        page = open_document(tab, app, "delivery")
        _change_the_count(page, "48")
        expect(page.locator(".unsaved")).to_be_visible()
        printed = _printed(page)

        said = printed["notes"]
        assert "With your changes, some of them not yet saved" in said
        assert "no changes of yours" not in said
        assert "not in it" not in said


def test_two_presses_at_once_are_one_and_a_stop_says_nothing_was_printed(
    open_tab: Open, tmp_path: Path
) -> None:
    tab = open_tab()
    held: list[Route] = []
    going: list[bool] = []

    def hold(route: Route) -> None:
        if going:
            route.continue_()
        else:
            held.append(route)

    with running(samples=_long(tmp_path)) as app:
        tab.page.add_init_script(_PRINTER)
        tab.page.route("**/api/documents/written/pages/23", hold)
        page = open_document(tab, app, "written")
        screen = _screen_of_files(page)
        button = screen.locator('li[data-format="pdf"] .button.main')

        button.dblclick()

        row = screen.locator('li[data-format="pdf"]')
        expect(row.locator(".getting")).to_contain_text("Getting page 23 of 40…")
        expect(button).to_contain_text("Stop")
        page.wait_for_timeout(600)
        button.click()
        expect(_why_not(screen)).to_have_text("Nothing was printed.")
        expect(button).to_contain_text("Print…")
        going.append(True)
        for route in held:
            route.continue_()


def test_the_outline_of_what_is_chosen_is_not_printed(open_tab: Open) -> None:
    tab = open_tab()
    with running() as app:
        tab.page.add_init_script(_PAPER)
        page = open_document(tab, app, "delivery")
        page.locator('.part tr[data-row="4"] td[data-column="4"]').click()
        expect(page.locator(".part.chosen")).to_have_count(1)
        _printed(page)
        page.emulate_media(media="print")
        for chosen in (".part.chosen", ".read td.current"):
            for node in page.locator(chosen).all():
                styles = node.evaluate(
                    "(node) => [getComputedStyle(node).boxShadow,"
                    " getComputedStyle(node).outlineStyle]"
                )
                assert styles == ["none", "none"], chosen


def test_a_table_too_wide_for_paper_says_so(open_tab: Open, tmp_path: Path) -> None:
    tab = open_tab()
    cells = "".join(f"<td>{number * 1111111},00</td>" for number in range(1, 30))
    wide = f"<table><tr>{cells}</tr></table>"
    narrow = _sums(_row("Tea", "4"))
    with running(opened=_written(tmp_path, wide, narrow)) as app:
        tab.page.add_init_script(_PAPER)
        page = open_document(tab, app, "opened")
        printed = _printed(page)

        assert printed["wide"] == [
            "This table is too wide for paper: the Excel file has all of it."
        ]
        page.keyboard.press("Shift")
        expect(page.locator("[data-too-wide]")).to_have_count(0)


def test_every_mark_is_on_the_last_sheet(open_tab: Open, tmp_path: Path) -> None:
    tab = open_tab()
    parts = [element(number, status="failed") for number in range(1, 61)]
    with running(opened=files(tmp_path, plain_pages(1), parts)) as app:
        tab.page.add_init_script(_PAPER)
        page = open_document(tab, app, "opened")
        printed = _printed(page)

        assert len(printed["places"]) == 60
        assert not any("more" in one for one in printed["places"])
        assert "the 60th paragraph not read" in printed["places"][-1]


def test_what_the_app_refuses_is_said_with_that_nothing_was_printed(
    open_tab: Open,
) -> None:
    tab = open_tab()

    def being_read(route: Route) -> None:
        said = '{"error": "This document is still being read."}'
        route.fulfill(status=409, body=said, content_type="application/json")

    with running() as app:
        tab.page.add_init_script(_PRINTER)
        page = open_document(tab, app, "delivery")
        screen = _screen_of_files(page)
        page.route("**/api/documents/delivery/downloads?*", being_read)

        _press_print(screen)

        expect(_why_not(screen)).to_have_text(
            "This document is still being read, so nothing was printed."
        )
        assert page.evaluate("window.__printed") == []
