"""A row lost at the end of a table is added below the last one, and a row next to
one that was added, in both views, by keyboard and on a narrow screen."""

import json
import re
from pathlib import Path
from typing import Any

import pytest
from playwright.sync_api import Locator, Page, expect

from browser.conftest import Open, Tab
from browser.viewer_support import typefaces_in
from opened_support import element, files, plain_pages
from webapp_support import TOKEN, Running, running

_HEAD = "<tr><th>Item</th><th>Amount</th></tr>"
# Its total does not add up, so that it is marked, in its last row.
_WRONG = (("Pens", "1.00"), ("Ink", "1.00"), ("Total", "3.00"))


def _table(*rows: tuple[str, str]) -> str:
    body = "".join(f"<tr><td>{one}</td><td>{two}</td></tr>" for one, two in rows)
    return f"<table>{_HEAD}{body}</table>"


def _opened(folder: Path, *rows: tuple[str, str]) -> tuple[Path, Path]:
    one = element(1, type="table", id="t1", text=_table(*rows), text_format="html")
    return files(folder, plain_pages(1), [one])


def _open(tab: Tab, app: Running, rest: str = "") -> Page:
    page = tab.page
    page.goto(f"{app.origin}/#token={TOKEN}&doc=opened{rest}")
    expect(page.locator(".app .masthead")).to_be_visible()
    typefaces_in(page)
    return page


def _last_cell(page: Page) -> Locator:
    return page.locator('.texts [data-row="3"][data-column="2"]').first


def _button(page: Page, side: str) -> Locator:
    return page.get_by_role("button", name=f"Add a row {side}")


def _fill(page: Page, one: str, two: str) -> None:
    page.get_by_role("textbox", name="New row, Item").fill(one)
    page.get_by_role("textbox", name="New row, Amount").fill(two)
    page.keyboard.press("Enter")
    expect(page.locator(".saving")).to_have_text("Saved")


def _drawn(page: Page, root: str = ".texts") -> list[str]:
    """The items of the table as it is drawn, row by row below the headings."""
    rows = page.locator(f"{root} table tbody tr")
    expect(rows.first).to_be_visible()
    # A row's first words: what says whose it is stands before them, unseen.
    return rows.evaluate_all(
        """rows => rows.map(row => {
            const cell = row.querySelector("td, th").cloneNode(true);
            cell.querySelectorAll(".away").forEach(one => one.remove());
            return cell.textContent.trim();
        })"""
    )


def _kept(app: Running) -> list[tuple[int, str]]:
    held: dict[str, Any] = json.loads(
        app.call("/api/documents/opened/corrections").body
    )
    return [(one["row_added"]["before"], one["now"][0]) for one in held["corrections"]]


def _downloaded(app: Running) -> list[str]:
    markdown = app.call("/api/documents/opened/downloads/markdown").body.decode()
    return re.findall(r"<tr><td>(.*?)</td>", markdown)


def test_a_row_is_added_below_the_last_and_next_to_an_added_one(
    open_tab: Open, tmp_path: Path
) -> None:
    opened = _opened(tmp_path, ("Pens", "1.00"), ("Ink", "2.00"))
    with running(opened=opened) as app:
        tab = open_tab()
        page = _open(tab, app)
        page.locator('.texts [data-row="2"][data-column="2"]').first.click()
        expect(_button(page, "above")).to_be_visible()
        expect(_button(page, "below")).to_have_count(0)

        _last_cell(page).click()
        _button(page, "below").press("Enter")
        _fill(page, "Paper", "3.00")
        assert _drawn(page) == ["Pens", "Ink", "Paper"]
        assert _kept(app) == [(4, "Paper")]

        # The added row is where one now is: above it, and below it.
        _button(page, "above").press("Enter")
        _fill(page, "Glue", "4.00")
        assert _drawn(page) == ["Pens", "Ink", "Glue", "Paper"]
        _button(page, "below").press("Enter")
        typed = page.locator(".texts tr.added.editing")
        expect(typed).to_have_count(1)
        # It is typed where it will stand, under the row it was asked from.
        assert _drawn(page)[:3] == ["Pens", "Ink", "Glue"]
        assert page.locator(".texts tbody tr").nth(3).get_attribute("class") == (
            "added editing"
        )
        _fill(page, "Tape", "5.00")
        stands = ["Pens", "Ink", "Glue", "Tape", "Paper"]
        assert _drawn(page) == stands
        assert [name for _, name in _kept(app)] == stands[2:]
        assert _downloaded(app) == stands

        # The arrows go from row to row, the added ones among them.
        _last_cell(page).click()
        _last_cell(page).focus()
        for name in ["Glue", "Tape", "Paper"]:
            page.keyboard.press("ArrowDown")
            expect(page.locator(".texts td[aria-current='true']")).to_have_text(
                {"Glue": "4.00", "Tape": "5.00", "Paper": "3.00"}[name]
            )

        page.keyboard.press("u")
        expect(page.locator(".texts tr.added")).to_have_count(2)
        assert _drawn(page) == ["Pens", "Ink", "Glue", "Paper"]
        assert tab.errors == []
        assert tab.violations() == []


def test_a_row_is_added_below_a_marked_total_one_at_a_time(
    open_tab: Open, tmp_path: Path
) -> None:
    opened = _opened(tmp_path, *_WRONG)
    with running(opened=opened) as app:
        tab = open_tab()
        page = _open(tab, app, "&view=one")
        expect(page.locator(".stage h2")).to_have_text("Does not add up")
        expect(_button(page, "above")).to_be_visible()
        _button(page, "below").click()
        _fill(page, "Paid late", "")

        assert _kept(app) == [(5, "Paid late")]
        expect(page.locator(".stage tr.added")).to_contain_text("Paid late")
        assert tab.errors == []
        assert tab.violations() == []


@pytest.mark.parametrize("rest", ["", "&view=one"])
def test_both_ways_to_add_a_row_are_within_a_narrow_screen(
    open_tab: Open, tmp_path: Path, rest: str
) -> None:
    opened = _opened(tmp_path, *_WRONG)
    with running(opened=opened) as app:
        tab = open_tab(width=390, height=844)
        page = _open(tab, app, rest)
        if not rest:
            page.locator('.texts [data-row="4"][data-column="2"]').first.click()
        # Behind the last button of the panel's one line, and whole when it is opened.
        more = page.get_by_role("button", name="More to do here")
        expect(more).to_be_in_viewport(ratio=1)
        more.click()
        for side in ("above", "below"):
            expect(_button(page, side)).to_be_in_viewport(ratio=1)
        assert page.evaluate("document.documentElement.scrollWidth") <= 390
        _button(page, "below").click()
        _fill(page, "Late", "1.00")
        assert _kept(app) == [(5, "Late")]
        assert tab.errors == []


def test_several_rows_added_after_the_last_are_told_apart(
    open_tab: Open, tmp_path: Path
) -> None:
    opened = _opened(tmp_path, *_WRONG)
    with running(opened=opened) as app:
        tab = open_tab()
        page = _open(tab, app)
        panel = page.locator(".dock")
        cell = page.locator('.texts [data-row="4"][data-column="2"]').first
        cell.click()
        _button(page, "below").click()
        _fill(page, "Glue", "3.00")
        added = page.locator('.texts [data-row="5"][data-column="1"]')
        added.first.click()
        # One alone is the row after the last.
        expect(panel).to_contain_text("the row after the last, column 1")
        _button(page, "below").click()
        _fill(page, "Tape", "4.00")
        expect(added).to_have_count(2)

        added.nth(0).click()
        expect(panel).to_contain_text("added row 1 of 2, after the last, column 1")
        added.nth(1).click()
        expect(panel).to_contain_text("added row 2 of 2, after the last, column 1")


def test_a_cell_of_an_added_row_shows_no_mark_of_the_row_below_it(
    open_tab: Open, tmp_path: Path
) -> None:
    opened = _opened(tmp_path, *_WRONG)
    with running(opened=opened) as app:
        tab = open_tab()
        page = _open(tab, app)
        panel = page.locator(".dock")
        marked = page.locator(
            '.texts [data-row="4"][data-column="2"]:not([data-added])'
        )
        marked.click()
        _button(page, "above").click()
        _fill(page, "Glue", "")
        for column in (1, 2):
            page.locator(f'.texts td[data-added][data-column="{column}"]').click()
            expect(panel).to_contain_text(f"column {column}")
            expect(panel).not_to_contain_text("Does not add up")
        marked.click()
        expect(panel).to_contain_text("Does not add up")
