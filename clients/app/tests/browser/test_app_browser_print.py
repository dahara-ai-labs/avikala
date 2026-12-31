"""On paper there is what was read, all of it, and nothing of the desk round it."""

from pathlib import Path
from typing import Any

import pytest
from playwright.sync_api import expect

from browser.conftest import Open
from browser.viewer_support import open_document
from marks_support import finding, paragraph, recording
from webapp_support import running

_PAGES = 40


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
