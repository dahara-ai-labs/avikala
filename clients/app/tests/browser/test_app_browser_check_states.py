"""A check that ran on only part of a document, beside one that did not run and
one that ran whole: said as such wherever checks are spoken of, and never as
no problem found."""

from pathlib import Path
from typing import Any

import pytest
from playwright.sync_api import expect

from browser.conftest import Open
from browser.viewer_support import TOKEN
from marks_support import finding, paragraph, recording
from webapp_support import running

_PART = {
    "id": "lost_column",
    "name": "Whether a table may have lost a column",
    "state": "incomplete",
    "why": "Nothing was read of page 2.",
}
_NOT = {
    "id": "sums",
    "name": "Sums of a statement",
    "state": "could_not_run",
    "why": "No opening balance was found.",
}
_IN_PART = "Not every table could be checked for a lost column."


@pytest.mark.parametrize("marked", [False, True], ids=["no mark", "a mark"])
def test_a_check_that_ran_in_part_is_said_apart(
    open_tab: Open, tmp_path: Path, marked: bool
) -> None:
    found: list[Any] = [finding("f1", "doubtful", element="p1-1")] if marked else []
    samples = recording(tmp_path, [([paragraph("p1-1", 0)], found)], [_PART, _NOT])
    tab = open_tab()
    with running(samples=samples) as app:
        page = tab.page
        page.goto(f"{app.origin}/#token={TOKEN}&doc=written")
        dock = page.locator(".dock")
        expect(dock).to_contain_text(f"{_IN_PART} {_PART['why']}")
        expect(dock).to_contain_text("sums of a statement. No opening balance")

        page.keyboard.press("o")
        missed = page.get_by_role("region", name="What was found").locator(
            ".unchecked li"
        )
        expect(missed).to_have_text(
            [
                f"{_IN_PART} {_PART['why']}",
                f"Not checked: sums of a statement. {_NOT['why']}",
            ]
        )
        page.keyboard.press("Escape")
        if marked:
            page.keyboard.press("j")
            expect(dock.locator(".walk .at")).to_have_text("1 of 1")
            expect(dock).to_contain_text(
                "whether a table may have lost a column (in part)"
            )
        page.get_by_role("link", name="One at a time").first.click()
        expect(page.locator(".stage")).to_contain_text(_IN_PART)
        assert "No problem found" not in page.locator("body").inner_text()

        page.goto(f"{app.origin}/#token={TOKEN}")
        expect(page.locator(".state").first).to_contain_text(
            "Not everything was checked"
        )
        assert "No problem found" not in page.locator("body").inner_text()
    assert tab.errors == []
    assert tab.violations() == []
