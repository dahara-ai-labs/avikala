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


def test_it_is_listed_as_the_document_s_and_counted_as_no_page(
    open_tab: Open, tmp_path: Path
) -> None:
    elements = [element(1, page, id=f"p{page}-1") for page in (1, 2, 3)]
    document, result = files(tmp_path, plain_pages(3), elements)
    made = json.loads(result.read_bytes())
    doubt = {"check": "language_script", "kind": "doubtful"}
    made |= {
        "schema_version": "1.1.0",
        "findings": [
            {**doubt, "rule": "latin_only", "page": 1, "reason": _REASON},
            {
                **doubt,
                "rule": "other_script",
                "page": 2,
                "element": "p2-1",
                "reason": "Another script.",
            },
        ],
        "checks": [{"id": "language_script", "state": "done"}],
    }
    result.write_text(json.dumps(made))
    tab = open_tab()
    with running(opened=(document, result)) as app:
        page = open_document(tab, app, "opened")
        page.locator("button.status").click()
        panel = page.get_by_role("region", name="What was found")
        expect(panel.locator("h2")).to_have_text("One of 3 pages to look at")
        expect(panel.locator(".listed h3")).to_have_text(
            ["The whole document", "Page 2"]
        )
        # One page is marked, and the document: no page to look at first.
        expect(panel.locator(".first-pages")).to_have_count(0)
        page.keyboard.press("Escape")

        page.keyboard.press("v")
        entries = page.locator(".contents li")
        expect(entries).to_have_count(2)
        expect(entries.first).to_contain_text("the whole document")
        expect(entries.first).not_to_contain_text("Page")
        expect(entries.last).to_contain_text("Page 2")
    assert tab.errors == []
    assert tab.violations() == []


def test_alone_it_is_no_page_to_look_at(open_tab: Open, tmp_path: Path) -> None:
    elements = [element(1, page, id=f"p{page}-1") for page in (1, 2, 3)]
    document, result = files(tmp_path, plain_pages(3), elements)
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
        expect(page.locator(".texts .folio").first).to_have_text("Page 1 of 3")
        page.locator("button.status").click()
        panel = page.get_by_role("region", name="What was found")
        expect(panel.locator("h2")).to_have_text("One place needs a look")
        expect(panel.locator(".listed h3")).to_have_text(["The whole document"])
    assert tab.errors == []


def test_beside_one_of_page_one_and_others_each_is_said_where_it_is(
    open_tab: Open, tmp_path: Path
) -> None:
    elements = [element(1, page, id=f"p{page}-1") for page in (1, 2, 3)]
    document, result = files(tmp_path, plain_pages(3), elements)
    made = json.loads(result.read_bytes())
    doubt = {"check": "made_up", "kind": "doubtful"}
    made |= {
        "schema_version": "1.1.0",
        "findings": [
            {**doubt, "rule": "a", "page": 1, "reason": "Of page one."},
            {
                "check": "language_script",
                "rule": "latin_only",
                "kind": "doubtful",
                "page": 1,
                "reason": _REASON,
            },
            {**doubt, "rule": "b", "page": 2, "element": "p2-1", "reason": "Of two."},
        ],
        "checks": [{"id": "made_up", "state": "done"}],
    }
    result.write_text(json.dumps(made))
    tab = open_tab()
    with running(opened=(document, result)) as app:
        page = open_document(tab, app, "opened")
        page.locator("button.status").click()
        panel = page.get_by_role("region", name="What was found")
        expect(panel.locator("h2")).to_have_text("Two of 3 pages to look at")
        expect(panel.locator(".listed h3")).to_have_text(
            ["The whole document", "Page 1", "Page 2"]
        )
        page.keyboard.press("Escape")

        # Stepped through in that order, each said where it is.
        dock = page.locator(".dock")
        for reason, where in [
            (_REASON, "the whole document"),
            ("Of page one.", "page 1, the whole page"),
            ("Of two.", "page 2, "),
        ]:
            page.keyboard.press("j")
            expect(dock.locator(".reason")).to_have_text(reason)
            expect(dock.locator(".where")).to_contain_text(where)
            expect(page.locator(".announcer")).to_contain_text(where.rstrip(", "))
    assert tab.errors == []


def test_alone_no_page_wears_its_sign(open_tab: Open, tmp_path: Path) -> None:
    """Neither the corner of page 1's picture nor its small picture says that
    page 1 is doubtful."""
    elements = [element(1, page, id=f"p{page}-1") for page in (1, 2)]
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
        "checks": [],
    }
    result.write_text(json.dumps(made))
    tab = open_tab()
    with running(opened=(document, result)) as app:
        page = open_document(tab, app, "opened")
        expect(page.locator(".paper[data-page='1'] img")).to_be_attached()
        expect(page.locator(".page-marks .mark-name")).to_have_count(1)
        expect(page.locator(".pages [data-kind]")).to_have_count(0)
        expect(page.locator(".thumb [data-kind], .thumb[data-kind]")).to_have_count(0)
    assert tab.errors == []
