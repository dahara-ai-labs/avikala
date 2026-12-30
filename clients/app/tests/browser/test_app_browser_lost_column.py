"""A table that may have lost a column (a finding that needed the picture): marked
at the table on the page and beside the text, stepped through and answered, and
where the place is known, drawn as a gap between two columns."""

import json
from collections.abc import Generator
from pathlib import Path
from typing import Any

import pytest
from playwright.sync_api import Page, expect

from browser.conftest import Open
from browser.viewer_support import box, open_document, part
from opened_support import element, files, plain_pages
from webapp_support import running

_LOST = "This table may have lost a column in reading: compare it with the page."
_TABLE = (
    "<table><tr><td>Item</td><td>Budget</td><td>Actual</td></tr>"
    "<tr><td>Pens</td><td>10.00</td><td>12.00</td></tr>"
    "<tr><td>Ink</td><td>5.00</td><td>6.00</td></tr></table>"
)


@pytest.fixture(params=[None, 0, 2, 3], ids=["unknown", "first", "between", "last"])
def after(request: pytest.FixtureRequest) -> int | None:
    return request.param


def _opened(folder: Path, after: int | None) -> tuple[Path, Path]:
    table = element(1, type="table", id="t1", text=_TABLE, text_format="html")
    document, result = files(folder, plain_pages(1), [table])
    made = json.loads(result.read_bytes())
    finding: dict[str, Any] = {
        "check": "lost_column",
        "rule": "one_column_more",
        "kind": "doubtful",
        "page": 1,
        "element": "t1",
        "reason": _LOST,
    }
    if after is not None:
        finding["missing_after"] = after
    made |= {
        "schema_version": "1.1.0",
        "findings": [finding],
        "checks": [{"id": "lost_column", "state": "done"}],
    }
    result.write_text(json.dumps(made))
    return document, result


@pytest.fixture
def page(open_tab: Open, tmp_path: Path, after: int | None) -> Generator[Page]:
    tab = open_tab()
    with running(opened=_opened(tmp_path, after), folder=tmp_path / "kept") as app:
        yield open_document(tab, app, "opened")
    assert tab.errors == []
    assert tab.violations() == []


# For each cell of the first body row, whether a dashed rule stands at its start
# and at its end.
_RULES = """() => [...document.querySelectorAll('.texts tr[data-row="2"] > *')].map(
  cell => { const style = getComputedStyle(cell);
    return [style.borderInlineStartStyle === 'dashed',
      style.borderInlineEndStyle === 'dashed']; })"""


def test_it_is_marked_stepped_to_and_answered(page: Page, after: int | None) -> None:
    expect(page.locator(box(1, 0))).to_have_attribute("data-kind", "doubtful")
    expect(page.locator(part(page, 1, 0))).to_contain_text("Doubtful")

    page.keyboard.press("j")

    expect(page.locator(".dock .reason")).to_have_text(_LOST)
    expect(page.locator(".dock")).not_to_contain_text("has lost")
    page.get_by_role("button", name="Right as read").click()
    expect(page.locator(".saving")).to_have_text("Saved")
    expect(page.locator(".dock")).to_contain_text("Left as read")


def test_where_the_place_is_known_a_gap_is_drawn_there(
    page: Page, after: int | None
) -> None:
    expect(page.locator("table.grid")).to_be_visible()

    expected = {
        None: [[False, False]] * 3,
        0: [[True, False], [False, False], [False, False]],
        2: [[False, False], [False, False], [True, False]],
        3: [[False, False], [False, False], [False, True]],
    }[after]
    assert page.evaluate(_RULES) == expected
    # No column of those that were read is called doubtful.
    expect(page.locator(".texts td[data-kind], .texts th[data-kind]")).to_have_count(0)
    said = page.locator(".texts table.grid").get_by_text("A column may be missing")
    expect(said).to_have_count(0 if after is None else 1)


def test_one_at_a_time_shows_the_whole_table(page: Page, after: int | None) -> None:
    page.keyboard.press("j")
    page.keyboard.press("v")

    expect(page.locator(".stage h2")).to_have_text("Doubtful")
    expect(page.locator(".stage .why")).to_have_text(_LOST)
    expect(page.locator(".stage table.grid tbody tr")).to_have_count(2)


def test_it_stays_when_a_figure_is_changed(page: Page, after: int | None) -> None:
    cell = page.locator(".texts td[data-row='2'][data-column='2']")
    cell.click()
    page.keyboard.press("e")
    page.locator(".texts .edit").fill("10.50")
    page.keyboard.press("Enter")
    expect(page.locator(".saving")).to_have_text("Saved")

    page.keyboard.press("j")

    expect(page.locator(".dock .reason")).to_have_text(_LOST)
    expect(page.get_by_role("button", name="Right as read")).to_be_visible()
