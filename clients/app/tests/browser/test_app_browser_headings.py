"""A table's headings in the browser: said as headings, and in view however far a
long table is scrolled, whether or not it fits across."""

from collections.abc import Callable, Generator
from contextlib import AbstractContextManager
from pathlib import Path

import pytest
from playwright.sync_api import Page, expect

from browser.conftest import Open, Tab
from browser.viewer_support import open_document
from opened_support import element, files, plain_pages
from webapp_support import Running, running

_NAMES = [
    "Item", "Opening", "Additions", "Disposals", "Transfers", "Revaluation",
    "Impairment", "Exchange", "Closing", "Budget",
]  # fmt: skip

Show = Callable[..., Page]


def _table(columns: int, rows: int, units: bool = False) -> str:
    """A table with no ``th``: names over amounts."""
    head = [_NAMES[:columns]]
    if units:
        head.append(["", *["£000"] * (columns - 1)])
    body = [
        [f"Line {at}", *(f"{at * 7919 + column:,}.00" for column in range(1, columns))]
        for at in range(1, rows + 1)
    ]  # fmt: skip
    return "<table>{}</table>".format(
        "".join(
            f"<tr>{''.join(f'<td>{cell}</td>' for cell in row)}</tr>"
            for row in [*head, *body]
        )
    )


@pytest.fixture
def show(open_tab: Open, tmp_path: Path) -> Generator[Show]:
    servers: list[AbstractContextManager[Running]] = []
    tabs: list[Tab] = []

    def shown(text: str, width: int = 1440, height: int = 700) -> Page:
        table = element(0, type="table", text=text, text_format="html", id="t1")
        tab = open_tab(width=width, height=height)
        tabs.append(tab)
        servers.append(running(opened=files(tmp_path, plain_pages(1), [table])))
        page = open_document(tab, servers[-1].__enter__(), "opened")
        if width < 900:
            page.get_by_role("button", name="Text", exact=True).click()
        expect(page.locator("table.grid")).to_be_visible()
        return page

    yield shown
    for server in servers:
        server.__exit__(None, None, None)
    for tab in tabs:
        assert tab.errors == []
        assert tab.violations() == []


def test_the_names_of_the_columns_are_headings(show: Show) -> None:
    page = show(_table(4, 3, units=True))
    table = page.locator("table.grid")

    for name in ("Item", "Opening", "Additions", "Disposals"):
        expect(table.get_by_role("columnheader", name=name, exact=True)).to_be_visible()
    expect(table.locator("thead tr")).to_have_count(2)
    expect(table.locator("tbody tr")).to_have_count(3)


# Once the frames of the tables have been measured.
_MEASURED = "() => document.querySelector('.frame.fits, .frame.wide') !== null"

# Whether the first heading is in sight at the top of the pane, over the rows, and
# whether the last row is in sight under it.
_HELD = """() => {
  const pane = document.querySelector('.texts').getBoundingClientRect();
  const table = document.querySelector('table.grid');
  const head = table.querySelector('thead th');
  const box = head.getBoundingClientRect();
  const last = [...table.querySelectorAll('tbody tr')].at(-1).getBoundingClientRect();
  const frame = table.closest('.frame').getBoundingClientRect();
  const top = Math.max(pane.top, frame.top);
  const at = document.elementFromPoint(box.x + 3, box.y + box.height / 2);
  return { offset: Math.round(box.top - top), seen: head.contains(at),
    last: last.bottom <= pane.bottom + 1 && last.top >= box.bottom - 1 };
}"""

# Scroll to the end of the table: its own frame where it scrolls both ways, which
# stays where it is, and else the pane.
_TO_THE_END = """() => {
  const frame = document.querySelector('table.grid').closest('.frame');
  const pane = document.querySelector('.texts');
  const scrolls = frame.classList.contains('tall') ? frame : pane;
  scrolls.scrollTop = scrolls.scrollHeight;
}"""


@pytest.mark.parametrize(
    ("columns", "width"),
    [(3, 1440), (4, 390), (10, 1440), (10, 390), (10, 800)],
    ids=["fits", "phone", "wide", "wide on a phone", "wide on a tablet"],
)
def test_the_headings_stay_in_view_down_a_long_table(
    show: Show, columns: int, width: int
) -> None:
    page = show(_table(columns, 90), width)
    page.wait_for_function(_MEASURED)

    page.evaluate(_TO_THE_END)

    page.wait_for_function(
        f"() => {{ const held = ({_HELD})(); return Math.abs(held.offset) <= 3 "
        "&& held.seen && held.last }"
    )


@pytest.mark.parametrize("columns", [3, 10], ids=["fits", "wide"])
def test_a_cell_reached_by_key_is_never_behind_the_headings(
    show: Show, columns: int
) -> None:
    page = show(_table(columns, 90))
    page.wait_for_function(_MEASURED)
    clear = """() => { const cell = document.activeElement.closest('td');
      const head = cell.closest('table').querySelector('thead th');
      const box = cell.getBoundingClientRect();
      const at = document.elementFromPoint(box.x + 4, box.y + box.height / 2);
      const under = head.getBoundingClientRect().bottom - 1;
      return cell.contains(at) && box.top >= under }"""

    page.locator("td[data-row='2'][data-column='1']").click()
    # Down to the last row, and up again, where the headings are in the way.
    page.keyboard.press("Control+End")
    page.wait_for_function(clear)
    for _ in range(60):
        page.keyboard.press("ArrowUp")
        assert page.evaluate(clear), page.evaluate(
            "document.activeElement.closest('td').dataset.row"
        )


def test_a_changed_heading_names_its_column(show: Show) -> None:
    page = show(_table(4, 3))
    heading = page.locator("th[data-row='1'][data-column='2']")

    heading.click()
    page.keyboard.press("e")
    page.get_by_role("textbox").fill("At 1 April")
    page.keyboard.press("Enter")
    expect(heading).to_contain_text("At 1 April")
    expect(heading).to_have_attribute("abbr", "At 1 April")

    page.locator("td[data-row='3'][data-column='2']").click()
    page.keyboard.press("e")
    expect(
        page.get_by_role("textbox", name="What the page says, row 3, At 1 April")
    ).to_be_visible()
    page.keyboard.press("Escape")


def test_a_row_is_added_under_the_headings_and_not_among_them(show: Show) -> None:
    page = show(_table(4, 3, units=True))
    add = page.get_by_role("button", name="Add a row above")

    for row in (1, 2):
        page.locator(f"th[data-row='{row}'][data-column='2']").click()
        expect(page.get_by_role("button", name="Change it")).to_be_visible()
        expect(add).to_have_count(0)

    page.locator("td[data-row='3'][data-column='2']").click()
    add.click()
    expect(page.locator("tbody tr").first).to_have_class("added editing")
    for at, text in enumerate(("Line 0", "1.00", "2.00", "3.00")):
        page.get_by_role("textbox").nth(at).fill(text)
    page.keyboard.press("Enter")
    expect(page.locator("tbody tr").first).to_contain_text("Line 0")
    expect(page.locator("thead tr")).to_have_count(2)
