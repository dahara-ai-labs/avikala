"""A finding about the whole document (as of a named language, when nearly all of
it came back in Latin letters): said of the document, not of the page it is
listed on."""

import json
from pathlib import Path

from playwright.sync_api import expect

from browser.conftest import Open
from browser.viewer_support import open_document
from opened_support import element, files, plain_pages
from webapp_support import running

_REASON = (
    "Nearly all of this document is in Latin letters, though it was said to be in "
    "Bengali: it may have been misread, compare it with the document."
)


def test_it_is_said_of_the_document_in_both_views(
    open_tab: Open, tmp_path: Path
) -> None:
    elements = [element(1, id="p1-1", text="Total payable by the end of the month.")]
    document, result = files(tmp_path, plain_pages(2), elements)
    made = json.loads(result.read_bytes())
    made |= {
        "schema_version": "1.1.0",
        "findings": [
            {
                "check": "language_script",
                "rule": "latin_only",
                "kind": "doubtful",
                "page": 1,
                "reason": _REASON,
            }
        ],
        "checks": [{"id": "language_script", "state": "done"}],
    }
    result.write_text(json.dumps(made))
    tab = open_tab()
    with running(opened=(document, result)) as app:
        page = open_document(tab, app, "opened")
        page.keyboard.press("j")
        dock = page.locator(".dock")
        expect(dock.locator(".reason")).to_have_text(_REASON)
        expect(dock.locator(".where")).to_have_text("the whole document")
        expect(dock).to_contain_text("This is about the document as a whole.")
        expect(dock).not_to_contain_text("page as a whole")

        page.keyboard.press("v")
        expect(page.locator(".stage .where")).to_have_text("the whole document")
        expect(page.locator(".stage")).to_contain_text(
            "This is about the document as a whole."
        )
        expect(page.locator(".stage")).not_to_contain_text("page as a whole")
    assert tab.errors == []
    assert tab.violations() == []
