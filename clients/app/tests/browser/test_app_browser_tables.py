"""Where the cells of a drawn table stand, and how a keyboard goes through them."""

import random
from collections.abc import Callable, Generator, Sequence
from contextlib import AbstractContextManager
from pathlib import Path

import pytest
from playwright.sync_api import Page, expect

from browser.conftest import Open, Tab
from browser.viewer_support import open_document
from opened_support import element, files, plain_pages
from webapp_support import Running, running

Show = Callable[[Sequence[str]], Page]


def _clean(tab: Tab) -> None:
    assert tab.errors == []
    assert tab.violations() == []


def _random_table(random_: random.Random) -> str:
    """A table of a few rows and columns, with spans that may cross the head."""
    rows, columns = random_.randint(2, 6), random_.randint(2, 5)
    heading = random_.randint(0, 2)
    made: list[str] = []
    taken: set[tuple[int, int]] = set()
    for row in range(rows):
        cells: list[str] = []
        for column in range(columns):
            if (row, column) in taken:
                continue
            down = random_.choice((1, 1, 1, 2, 3))
            across = random_.choice((1, 1, 1, 2))
            across = min(across, columns - column)
            if any((row, column + i) in taken for i in range(across)):
                across = 1
            down = min(down, rows - row)
            taken.update(
                (row + i, column + j) for i in range(down) for j in range(across)
            )
            tag = "th" if row < heading else "td"
            spans = (f' rowspan="{down}"' if down > 1 else "") + (
                f' colspan="{across}"' if across > 1 else ""
            )
            # Words of many lengths, so that the columns differ in width.
            text = f"c{row}-{column}" + "x" * random_.choice((0, 0, 3, 9))
            cells.append(f"<{tag}{spans}>{text}</{tag}>")
        made.append(f"<tr>{''.join(cells)}</tr>")
    return f"<table>{''.join(made)}</table>"


# Each column's edge and each row's is in one place for every cell that has it, and
# they come in order: so each value stands under its own column.
_MISPLACED = """() => [...document.querySelectorAll('table.grid')].flatMap((table) => {
  const rtl = getComputedStyle(table).direction === 'rtl';
  const cells = [...table.querySelectorAll('th, td')].map((cell) => {
    const box = cell.getBoundingClientRect();
    return { row: +cell.dataset.row, column: +cell.dataset.column,
      down: cell.rowSpan, across: cell.colSpan, text: cell.textContent.trim(),
      start: rtl ? -box.right : box.left, end: rtl ? -box.left : box.right,
      top: box.top, bottom: box.bottom };
  });
  const found = [];
  const edges = { column: new Map(), row: new Map() };
  const put = (kind, at, value, text) => {
    const held = edges[kind].get(at);
    if (held === undefined) edges[kind].set(at, value);
    else if (Math.abs(held - value) > 3) found.push([kind, at, held, value, text]);
  };
  for (const cell of cells) {
    put('column', cell.column, cell.start, cell.text);
    put('column', cell.column + cell.across, cell.end, cell.text);
    put('row', cell.row, cell.top, cell.text);
    put('row', cell.row + cell.down, cell.bottom, cell.text);
  }
  for (const [kind, held] of Object.entries(edges)) {
    const sorted = [...held].sort((a, b) => a[0] - b[0]);
    for (let at = 1; at < sorted.length; at += 1) {
      if (sorted[at][1] < sorted[at - 1][1] - 3) found.push([kind, 'order', sorted]);
    }
  }
  return found;
})"""


@pytest.fixture
def show(open_tab: Open, tmp_path: Path) -> Generator[Show]:
    """Opens tables, each an element, in a tab that must end with nothing amiss."""
    servers: list[AbstractContextManager[Running]] = []

    def shown(texts: Sequence[str]) -> Page:
        elements = [
            element(number, type="table", text=text, text_format="html",
                    id=f"t{number}", reading_order=number)
            for number, text in enumerate(texts)
        ]  # fmt: skip
        tab = open_tab()
        servers.append(running(opened=files(tmp_path, plain_pages(1), elements)))
        page = open_document(tab, servers[-1].__enter__(), "opened")
        expect(page.locator("table.grid").first).to_be_visible()
        tabs.append(tab)
        return page

    tabs: list[Tab] = []
    yield shown
    for server in servers:
        server.__exit__(None, None, None)
    for tab in tabs:
        _clean(tab)


# The reviewer's case, and its kin: a head cell that reaches past the head.
_CROSSING = [
    '<table><tr><th rowspan="2">Item</th><th>2025</th><th>2026</th></tr>'
    "<tr><td>5.00</td><td>7.00</td></tr></table>",
    '<table><tr><th>Item</th><th rowspan="3">Note</th></tr>'
    "<tr><th>Sum</th></tr><tr><td>1</td></tr></table>",
    '<table><thead><tr><th rowspan="4" colspan="2">All</th><th>x</th></tr></thead>'
    "<tbody><tr><td>1</td></tr><tr><td>2</td></tr><tr><td>3</td></tr></tbody></table>",
]


def test_every_cell_stands_under_its_own_column(show: Show) -> None:
    random_ = random.Random(273)  # noqa: S311, the same tables each run
    page = show(_CROSSING + [_random_table(random_) for _ in range(60)])

    assert page.locator("table.grid").count() >= 30
    assert page.evaluate(_MISPLACED) == []


def _whole(text: str) -> dict[str, object]:
    """A page read whole, as a single-stage recogniser gives it."""
    return element(
        0, type="other", bounding_box=[0, 0, 1, 1], text=text, text_format="markdown"
    )


# Where the focus is: the block of the table, and the cell's row and column.
_FOCUS = """() => { const cell = document.activeElement.closest('td, th');
  return cell && [+cell.closest('.block').dataset.block,
    +cell.dataset.row, +cell.dataset.column] }"""


def test_tab_reaches_every_table_of_a_part(open_tab: Open, tmp_path: Path) -> None:
    text = "| a | b |\n|---|---|\n| 1 | 2 |\n\nAnd then:\n\n| c |\n|---|\n| 3 |"
    opened = files(tmp_path, plain_pages(1), [_whole(text)])
    tab = open_tab()
    with running(opened=opened) as app:
        page = open_document(tab, app, "opened")
        expect(page.locator("table.grid")).to_have_count(2)
        page.locator(".part").focus()
        page.keyboard.press("Enter")
        page.keyboard.press("Tab")
        assert page.evaluate(_FOCUS) == [1, 1, 1]
        # The text between them can be reached too, to be chosen and changed.
        page.keyboard.press("Tab")
        expect(page.get_by_role("group", name="Block 2")).to_be_focused()
        page.keyboard.press("Tab")
        assert page.evaluate(_FOCUS) == [3, 1, 1]
        # And the arrows go through this one.
        page.keyboard.press("ArrowDown")
        assert page.evaluate(_FOCUS) == [3, 2, 1]
        page.keyboard.press("Shift+Tab")
        page.keyboard.press("Shift+Tab")
        assert page.evaluate(_FOCUS) == [1, 1, 1]
    _clean(tab)


# Columns enough not to fit, of Hebrew words and of figures.
_HEBREW = (
    "<table><tr>"
    + "".join(f"<th>עמודה מספר {column}</th>" for column in range(1, 11))
    + "</tr><tr><th>שורה</th>"
    + "".join(f"<td>{column * 1111}.00 שקלים</td>" for column in range(2, 11))
    + "</tr></table>"
)


def _in_sight(page: Page) -> list[object]:
    """Whether the focused cell is in its frame, and past the column that stays."""
    return page.evaluate(
        """() => { const cell = document.activeElement.closest('td, th');
          const frame = cell.closest('.frame').getBoundingClientRect();
          const first = cell.closest('tr').querySelector('.first');
          const box = cell.getBoundingClientRect();
          let [left, right] = [frame.left, frame.right];
          if (cell !== first && cell.closest('.frame').classList.contains('pinned'))
            right = first.getBoundingClientRect().left;
          return [+cell.dataset.column, box.left >= left - 1 && box.right <= right + 1,
            [left, right, box.left, box.right].map(Math.round)] }"""
    )


def test_a_right_to_left_table_is_gone_through_as_it_runs(show: Show) -> None:
    page = show([_HEBREW])
    table = page.locator("table.grid")
    expect(table).to_have_attribute("dir", "rtl")
    expect(page.locator(".frame")).to_have_class("frame wide pinned")
    first = table.locator('[data-row="2"][data-column="1"]')
    # The table starts at its first column, which is at the right.
    expect(first).to_be_in_viewport(ratio=1)
    first.click()

    # To the left is further on; to the right, back.
    for column in range(2, 11):
        page.keyboard.press("ArrowLeft")
        found = _in_sight(page)
        assert found[:2] == [column, True], found
    for column in range(9, 0, -1):
        page.keyboard.press("ArrowRight")
        found = _in_sight(page)
        assert found[:2] == [column, True], found


@pytest.mark.parametrize("modifier", ["Meta", "Control"])
def test_the_browser_s_own_keys_are_left_to_it(show: Show, modifier: str) -> None:
    page = show(["<table><tr><td>a</td><td>b</td></tr></table>"])
    cell = page.locator('[data-column="2"]')
    cell.click()
    page.evaluate(
        "window.__taken = []; document.addEventListener('keydown',"
        " (event) => { window.__taken.push([event.key, event.defaultPrevented]);"
        # Recorded; now it is stopped, so that the browser does not go back.
        " event.preventDefault() })"
    )

    page.keyboard.press(f"{modifier}+ArrowLeft")
    expect(cell).to_be_focused()
    taken = page.evaluate("window.__taken.filter(([key]) => key === 'ArrowLeft')")
    assert taken == [["ArrowLeft", False]]

    # With Home it is the table's: to the first cell of it.
    page.keyboard.press(f"{modifier}+Home")
    expect(page.locator('[data-column="1"]')).to_be_focused()


def test_what_is_cut_of_a_caption_or_an_error_is_said(
    open_tab: Open, tmp_path: Path
) -> None:
    """A file's name is shown whole: no file system takes one of over 255 bytes."""
    caption = "c" * 2016
    failed = element(1, status="failed", error={"message": "e" * 616})
    table = element(
        0,
        type="table",
        text=f"<table><caption>{caption}</caption><tr><td>1</td></tr></table>",
        text_format="html",
    )
    name = "n" * 240 + ".pdf"
    opened = files(tmp_path, plain_pages(1), [table, failed], name=name)
    tab = open_tab()
    with running(opened=opened) as app:
        page = open_document(tab, app, "opened")
        expect(page.locator("caption")).to_contain_text("cut: 16 more characters")
        expect(page.get_by_role("heading", level=1)).to_have_text(name)
        page.locator(".part").nth(1).click()
        expect(page.locator(".dock .reason")).to_contain_text(
            "cut: 116 more characters"
        )
    _clean(tab)


# How many lines each cell of the first column takes, and whether a table is wider
# than its frame.
_FIRST_COLUMN = """() => {
  const lines = [...document.querySelectorAll(
    '.page[data-page="1"] table.grid [data-column="1"]')].map((cell) => {
    const range = document.createRange();
    range.selectNodeContents(cell);
    return new Set([...range.getClientRects()].map((box) => Math.round(box.top))).size;
  });
  const frame = document.querySelector('.page[data-page="1"] .frame');
  return [Math.max(...lines), frame.scrollWidth - frame.clientWidth];
}"""


def test_a_date_of_a_first_column_stays_on_one_line_on_a_phone(
    open_tab: Open,
) -> None:
    tab = open_tab()
    with running() as app:
        page = open_document(tab, app, "statement")
        page.set_viewport_size({"width": 390, "height": 844})
        # Page 1's, which is measured: a later page may be drawn before it.
        expect(page.locator('.page[data-page="1"] table.grid').first).to_be_visible()
        page.evaluate("document.fonts.ready")
        page.wait_for_timeout(300)

        lines, over = page.evaluate(_FIRST_COLUMN)
        assert lines == 1
        assert over <= 1
    _clean(tab)
