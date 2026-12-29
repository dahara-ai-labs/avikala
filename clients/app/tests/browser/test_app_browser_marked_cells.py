"""Raised, lowered and struck-out text in a drawn cell, and in the field that a
cell is typed in: the same characters, drawn in one and said in the other."""

import json
import re
from collections.abc import Generator
from pathlib import Path

import pytest
from playwright.sync_api import Locator, Page, expect

from browser.conftest import Open
from browser.viewer_support import open_document
from opened_support import element, files, plain_pages
from webapp_support import running

_TABLE = (
    "<table><tr><td>Term</td><td>Value</td><td>Note</td></tr>"
    "<tr><td>10<sup>6</sup></td><td><s>850.00</s> 900.00</td>"
    "<td>H<sub>2</sub>O</td></tr>"
    "<tr><td>Fees<sup>a</sup></td><td>1,200$^{2}$</td><td><s>due</s></td></tr></table>"
)


@pytest.fixture
def page(open_tab: Open, tmp_path: Path) -> Generator[Page]:
    table = element(0, type="table", text=_TABLE, text_format="html", id="t1")
    tab = open_tab()
    with running(opened=files(tmp_path, plain_pages(1), [table])) as app:
        yield open_document(tab, app, "opened")
    assert tab.errors == []
    assert tab.violations() == []


def _cell(page: Page, row: int, column: int) -> Locator:
    return page.locator(f".texts td[data-row='{row}'][data-column='{column}']")


def test_a_power_is_drawn_raised_and_is_no_other_number(page: Page) -> None:
    cell = _cell(page, 2, 1)

    expect(cell.locator("sup")).to_have_text("6")
    expect(cell).to_have_text("10 raised 6")
    expect(cell).not_to_contain_text("^")
    expect(page.get_by_role("cell", name="10 raised 6")).to_be_visible()
    # The raised figure stands higher than what it is raised from.
    top, base = cell.evaluate(
        """cell => { const range = document.createRange();
          range.selectNodeContents(cell.firstChild.nodeType === 3 ? cell.firstChild
            : [...cell.childNodes].find(node => node.textContent.trim() === '10'));
          return [cell.querySelector('sup').getBoundingClientRect().top,
            range.getBoundingClientRect().top]; }"""
    )
    assert top < base + 1


def test_struck_and_lowered_text_are_drawn_and_said(page: Page) -> None:
    struck = _cell(page, 2, 2)
    expect(struck.locator("s")).to_have_text("850.00")
    expect(struck).to_have_text("struck out 850.00 end of struck text 900.00")
    lowered = _cell(page, 2, 3)
    expect(lowered.locator("sub")).to_have_text("2")
    expect(lowered).to_have_text("H lowered 2O")
    expect(_cell(page, 3, 2).locator("sup")).to_have_text("2")
    expect(_cell(page, 3, 3)).to_have_text("struck out due")


def test_a_figure_with_a_mark_stands_with_the_figures(page: Page) -> None:
    # A struck amount with one put right, and an amount with a note's mark.
    for row in (2, 3):
        expect(_cell(page, row, 2)).to_have_css("text-align", "right")


def test_what_is_typed_is_what_is_drawn_said_plainly(page: Page) -> None:
    """The field holds the same characters as the cell shows, with the marks in
    plain signs; put back as read, the cell is drawn as before."""
    for row, column, typed in (
        (2, 1, "10^6"),
        (2, 2, "~~850.00~~ 900.00"),
        (2, 3, "H_2O"),
        (3, 1, "Fees^a"),
    ):
        _cell(page, row, column).click()
        page.keyboard.press("e")
        expect(page.locator(".texts .edit")).to_have_value(typed)
        page.keyboard.press("Escape")

    cell = _cell(page, 2, 1)
    cell.click()
    page.keyboard.press("e")
    page.locator(".texts .edit").fill("10^7")
    page.keyboard.press("Enter")
    expect(cell).to_contain_text("10^6")
    expect(cell).to_contain_text("10^7")
    expect(cell.locator("sup")).to_have_count(0)

    page.keyboard.press("u")
    expect(cell.locator("sup")).to_have_text("6")
    expect(cell).to_have_text("10 raised 6")


def test_with_a_row_added_above_it_the_mark_is_on_the_row_that_was_read(
    open_tab: Open, tmp_path: Path
) -> None:
    """An added row's cell answers to the same row and column, and stands before
    the one that was read: it is not taken for it."""
    table = element(0, type="table", text=_TABLE, text_format="html", id="t1")
    document, result = files(tmp_path, plain_pages(1), [table])
    made = json.loads(result.read_bytes())
    finding = {"check": "made_up", "rule": "r", "kind": "doubtful", "page": 1}
    finding |= {"element": "t1", "rows": [3], "columns": [2], "reason": "Fees."}
    made |= {"schema_version": "1.1.0", "findings": [finding]}
    result.write_text(json.dumps(made))
    tab = open_tab()
    with running(opened=(document, result), folder=tmp_path / "kept") as app:
        page = open_document(tab, app, "opened")
        page.keyboard.press("j")
        page.get_by_role("button", name="Add a row above").click()
        page.get_by_role("textbox", name="New row, Term").fill("Bank charge")
        page.keyboard.press("Enter")
        added = page.locator(".texts tr.added")
        expect(added).to_contain_text("Bank charge")
        expect(page.locator(".saving")).to_have_text("Saved")

        # To the mark again, by key: the focus is put on its cell.
        page.keyboard.press("Escape")
        page.keyboard.press("k")
        page.keyboard.press("j")

        focused = page.locator(".texts td:focus")
        expect(focused).to_have_text("Doubtful: 1,200 raised 2")
        expect(focused).not_to_have_attribute("data-added", re.compile(""))
    assert tab.errors == []
