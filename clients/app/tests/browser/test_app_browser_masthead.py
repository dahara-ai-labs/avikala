"""Two things of the app's frame: every headline of a cover is in the face of the
headlines, and what says which engine read a document keeps clear of what stands
beside it."""

import json
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from playwright.sync_api import Page, Route, expect

from browser.conftest import Open
from browser.viewer_support import open_document, typefaces_in
from opened_support import element, files, plain_pages
from webapp_support import TOKEN, running

_DOCUMENT = re.compile(r"/api/documents/opened(\?.*)?$")


def _altered(page: Page, change: Callable[[dict[str, Any]], None]) -> None:
    """Answer for the document as the app does, with ``change`` made to it."""

    def answer(route: Route) -> None:
        response = route.fetch()
        document = response.json()
        change(document)
        route.fulfill(response=response, body=json.dumps(document))

    page.route(_DOCUMENT, answer)


def _face(page: Page, selector: str) -> str:
    return page.locator(selector).evaluate("node => getComputedStyle(node).fontFamily")


def _opened(folder: Path, name: str = "statement.pdf") -> tuple[Path, Path]:
    return files(folder, plain_pages(1), [element(1)], name)


def test_every_headline_of_a_cover_is_in_the_headline_face(
    open_tab: Open, tmp_path: Path
) -> None:
    tab = open_tab()
    page = tab.page

    def opening(document: dict[str, Any]) -> None:
        document.update(state="opening", pages=[], changed=[])

    with running(opened=_opened(tmp_path)) as app:
        _altered(page, opening)
        page.goto(f"{app.origin}/#token={TOKEN}&doc=opened")
        expect(page.get_by_role("heading", name="Opening.")).to_be_visible()
        assert _face(page, "h1").startswith(("Redaction", '"Redaction"'))

        page.goto(f"{app.origin}/#token={TOKEN}&doc=nothing")
        expect(page.get_by_role("heading", name="Not here.")).to_be_visible()
        assert _face(page, "h1").startswith(("Redaction", '"Redaction"'))


@pytest.mark.parametrize("width", [900, 1024, 1200, 1440])
@pytest.mark.parametrize(
    "name", ["statement.pdf", "the-annual-accounts-of-a-company-with-a-long-name.pdf"]
)
def test_the_engine_that_read_it_keeps_clear_of_the_views(
    open_tab: Open, tmp_path: Path, width: int, name: str
) -> None:
    tab = open_tab(width=width)

    def read_by(document: dict[str, Any]) -> None:
        document["read_by"] = {
            "recogniser": "paddleocr-vl",
            "shape": "two-stage",
            "engine_at": "127.0.0.1:18080",
        }

    with running(opened=_opened(tmp_path, name)) as app:
        _altered(tab.page, read_by)
        page = open_document(tab, app, "opened")
        note = page.locator(".read-at")
        expect(note).to_be_visible()

        # The note's own face too, which it may be the first to use.
        typefaces_in(page)
        # What is drawn: the places it is put in take no box of their own. The
        # note's box is taken with the others, all of one drawing.
        boxes, (left, right, top, bottom) = page.evaluate(
            """() => {
              const box = (node) => {
                const at = node.getBoundingClientRect();
                return [at.left, at.right, at.top, at.bottom];
              };
              const others = [...document.querySelectorAll(
                  '.masthead h1, .masthead .quiet, .masthead a, .masthead button')]
                .filter(node => !node.closest('.read-at'))
                .filter(node => !node.matches('.read-at'))
                .filter(node => node.getBoundingClientRect().width > 0);
              return [others.map(box), box(document.querySelector('.read-at'))];
            }"""
        )
        for x0, x1, y0, y1 in boxes:
            if y1 <= top or y0 >= bottom or (x0 <= left + 1 and x1 >= right - 1):
                continue  # Above or below it, or what holds it.
            # A clear space on either side.
            assert x1 <= left - 8 or x0 >= right + 8, (width, [x0, x1], [left, right])
        assert page.evaluate("() => document.documentElement.scrollWidth <= innerWidth")
    assert tab.errors == []
