"""Wide tables at a phone's, a tablet's and a desktop's width, side by side and one
at a time: the last column can be reached, and where there is more to a side it is
seen there."""

import json
from collections.abc import Generator
from pathlib import Path

import pytest
from playwright.sync_api import Page, expect

from browser.conftest import Open
from browser.viewer_support import (
    open_document,
    screenshots,
    shoot,
    typefaces_in,
)
from opened_support import element, files, plain_pages
from webapp_support import TOKEN, running

_NAMES = [
    "Particulars", "Opening", "Additions", "Disposals", "Transfers", "Revaluation",
    "Impairment", "Exchange", "Closing", "Budget", "Variance", "Prior year",
    "Change", "Plan", "Forecast", "Remarks",
]  # fmt: skip
_LABELS = ("Plant and machinery", "Fittings", "Motor vans", "Computers")
_WIDTHS = (390, 800, 1200)
_COLUMNS = (6, 10, 16)


def wide_table(columns: int, rows: int = 3) -> str:
    """Amounts under names, with a total row whose last figure is wrong."""
    amounts = [[1000 + 17 * row + column for column in range(1, columns)]
               for row in range(rows)]  # fmt: skip
    total = [sum(column) for column in zip(*amounts, strict=True)]
    total[-1] += 1
    body = [
        [_LABELS[row % len(_LABELS)], *(f"{one:,}.00" for one in line)]
        for row, line in enumerate(amounts)
    ]
    body.append(["Total", *(f"{one:,}.00" for one in total)])
    return "<table>{}</table>".format(
        "".join(
            f"<tr>{''.join(f'<td>{cell}</td>' for cell in row)}</tr>"
            for row in [_NAMES[:columns], *body]
        )
    )


@pytest.fixture(params=_WIDTHS)
def width(request: pytest.FixtureRequest) -> int:
    return request.param


@pytest.fixture(params=_COLUMNS)
def columns(request: pytest.FixtureRequest) -> int:
    return request.param


@pytest.fixture
def page(open_tab: Open, tmp_path: Path, width: int, columns: int) -> Generator[Page]:
    table = element(
        1, type="table", id="t1", text=wide_table(columns), text_format="html"
    )
    tab = open_tab(width=width, height=844)
    with running(opened=files(tmp_path, plain_pages(1), [table])) as app:
        yield open_document(tab, app, "opened")
    assert tab.errors == []
    assert tab.violations() == []


# Of the frame of the table on the screen: whether it holds more than it shows,
# and whether the cell of the last column of a row is within it; the sides where
# it says there is more.
_LOOK = """([pane, column]) => {
  const frame = document.querySelector(`${pane} .frame`);
  const cell = frame?.querySelector(`tbody tr [data-column="${column}"]`);
  if (!cell) return null;
  const outer = frame.getBoundingClientRect();
  const box = cell.getBoundingClientRect();
  return { wide: frame.scrollWidth > frame.clientWidth + 1,
    within: box.right <= outer.right + 1 && box.left >= outer.left - 1,
    more: (frame.dataset.more ?? '').split(' ').filter(Boolean),
    faded: getComputedStyle(frame).maskImage !== 'none' };
}"""


def _see_it_all(page: Page, pane: str, columns: int) -> None:
    """From the start of the frame to its end, what is said of its sides."""
    page.wait_for_function("() => document.querySelector('.frame.fits, .frame.wide')")
    frame = page.locator(f"{pane} .frame")
    frame.evaluate("frame => { frame.scrollLeft = 0; }")
    if not frame.evaluate("f => f.scrollWidth > f.clientWidth + 1"):
        page.wait_for_function(
            f"a => {{ const s = ({_LOOK})(a); return s.within && !s.more.length "
            "&& !s.faded }",
            arg=[pane, columns],
        )
        return
    page.wait_for_function(
        f"a => {{ const s = ({_LOOK})(a); return s.more.join() === 'end' && s.faded }}",
        arg=[pane, columns],
    )
    expect(page.locator(f"{pane} .frame + .more")).to_be_visible()
    frame.evaluate("frame => { frame.scrollLeft = frame.scrollWidth; }")
    page.wait_for_function(
        f"a => {{ const s = ({_LOOK})(a); "
        "return s.within && s.more.join() === 'start' && s.faded }",
        arg=[pane, columns],
    )


def test_side_by_side_the_last_column_is_reached(
    page: Page, width: int, columns: int
) -> None:
    if width < 900:
        page.get_by_role("button", name="Text", exact=True).click()
    expect(page.locator(".texts table.grid")).to_be_visible()

    _see_it_all(page, ".texts", columns)

    # And by keyboard, from the first cell of a row.
    page.locator(".texts .frame").evaluate("frame => { frame.scrollLeft = 0; }")
    page.locator(".texts td[data-row='2'][data-column='1']").click()
    page.keyboard.press("End")
    page.wait_for_function(f"a => ({_LOOK})(a).within", arg=[".texts", columns])


def test_one_at_a_time_the_mark_on_the_last_column_is_in_sight(
    page: Page, width: int, columns: int
) -> None:
    page.keyboard.press("j")
    page.keyboard.press("v")

    marked = page.locator(f".stage td[data-row='5'][data-column='{columns}']")
    expect(marked).to_have_attribute("data-kind", "does_not_add_up")
    page.wait_for_function(f"a => ({_LOOK})(a)?.within", arg=[".stage", columns])

    _see_it_all(page, ".stage", columns)


def test_on_a_phone_a_table_drawn_behind_the_page_is_looked_at_when_shown(
    open_tab: Open, tmp_path: Path
) -> None:
    """The text of the page at hand is drawn while the page itself is on the
    screen, where nothing of it can be measured."""
    tables = [
        element(1, number, type="table", text=wide_table(10), text_format="html")
        for number in range(1, 21)
    ]
    tab = open_tab(width=390, height=844)
    with running(opened=files(tmp_path, plain_pages(20), tables)) as app:
        page = open_document(tab, app, "opened")
        page.get_by_role("button", name="Page", exact=True).click()
        page.evaluate(
            """() => { const pane = document.querySelector('.pages');
              const paper = pane.querySelector('.paper[data-page="15"]');
              pane.dispatchEvent(new WheelEvent('wheel'));
              pane.scrollTop = paper.offsetTop - 20; }"""
        )
        # Its text is drawn, behind the page.
        text = page.locator(".texts [data-page='15'] table.grid")
        expect(text).to_have_count(1)

        page.get_by_role("button", name="Text", exact=True).click()

        frame = page.locator(".texts [data-page='15'] .frame").first
        expect(frame).to_have_attribute("data-more", "end")
    assert tab.errors == []


def _far(columns: int, how: str) -> str:
    """A wide table whose last figure has words that are only for a screen
    reader: raised, or struck."""
    last = {
        "raised": "7<sup>2</sup>",
        "struck": "<s>850.00</s> 900.00",
        "marked": "7.00",
    }[how]
    cells = "".join(f"<th>{name}</th>" for name in _NAMES[:columns])
    row = "".join(f"<td>{1000 + at:,}.00</td>" for at in range(1, columns - 1))
    body = f"<tr><td>Fittings</td>{row}<td>{last}</td></tr>" * 3
    return f"<table><tr>{cells}</tr>{body}</table>"


# Every box that scrolls, but a table's own frame: none holds more than it is
# wide, and so none can be drawn sideways into nothing.
_SIDEWAYS = """() => [...document.querySelectorAll('.app *')]
  .filter((node) => {
    const style = getComputedStyle(node);
    return !node.matches('.frame') && node.clientWidth > 1 &&
      /auto|scroll/.test(style.overflowX) && node.scrollWidth > node.clientWidth;
  })
  .map((node) => `${node.className}: ${node.scrollWidth - node.clientWidth}`)"""


@pytest.mark.parametrize("how", ["raised", "struck", "marked"])
@pytest.mark.parametrize("width", [390, 1200])
@pytest.mark.parametrize("columns", _COLUMNS)
def test_hidden_words_in_a_far_column_widen_nothing_around_the_table(
    open_tab: Open, tmp_path: Path, columns: int, width: int, how: str
) -> None:
    table = element(
        1, type="table", id="t1", text=_far(columns, how), text_format="html"
    )
    document, result = files(tmp_path, plain_pages(1), [table])
    if how == "marked":
        made = json.loads(result.read_bytes())
        made |= {
            "schema_version": "1.1.0",
            "findings": [
                {
                    "check": "made_up",
                    "rule": "r",
                    "kind": "doubtful",
                    "page": 1,
                    "element": "t1",
                    "rows": [3],
                    "columns": [columns],
                    "reason": "The last column.",
                }
            ],
            "checks": [{"id": "made_up", "state": "done"}],
        }
        result.write_text(json.dumps(made))
    tab = open_tab(width=width, height=844)
    with running(opened=(document, result)) as app:
        page = open_document(tab, app, "opened")
        expect(page.locator(".texts table.grid")).to_be_visible()
        assert page.evaluate(_SIDEWAYS) == []
        if how == "marked":
            page.keyboard.press("j")
            expect(page.locator(".dock .reason")).to_have_text("The last column.")
            assert page.evaluate(_SIDEWAYS) == []
        page.get_by_role("link", name="One at a time").first.click()
        expect(page.locator(".stage")).to_be_visible()
        assert page.evaluate(_SIDEWAYS) == []
    assert tab.errors == []


# How far what is put in the far cell, or else what is read there, is within what
# the frame shows clearly: past the column that stays, and short of the fade of a
# side that has more. Below nothing, it is cut or faded.
_CLEAR = """([pane, column]) => {
  const frame = document.querySelector(`${pane} .frame`);
  const cell = frame.querySelector(`tbody tr:last-child [data-column="${column}"]`);
  const found = (cell.querySelector('.now') ?? cell).getBoundingClientRect();
  const view = frame.getBoundingClientRect();
  const more = frame.dataset.more ?? '';
  const stays = frame.classList.contains('pinned')
    ? frame.querySelector('.first').getBoundingClientRect().width : 0;
  const fade = parseFloat(getComputedStyle(frame).getPropertyValue('--fade'));
  const left = view.left + stays + (more.includes('start') ? fade : 0);
  const right = view.right - (more.includes('end') ? fade : 0);
  const free = view.width - stays - 2 * fade;
  return { left: found.left - left, right: right - found.right,
    fits: found.width <= free };
}"""


def _in_sight(page: Page, pane: str, column: int) -> None:
    """The far cell's new value is in sight, or its end where it is too long."""

    def clear() -> bool:
        seen = page.evaluate(_CLEAR, [pane, column])
        return seen["right"] >= -1 and (not seen["fits"] or seen["left"] >= -1)

    for _ in range(100):
        if clear():
            return
        page.wait_for_timeout(50)
    raise AssertionError(page.evaluate(_CLEAR, [pane, column]))


def _away(page: Page, pane: str) -> None:
    page.locator(f"{pane} .frame").evaluate("frame => { frame.scrollLeft = 0; }")


@pytest.mark.parametrize("view", ["", "&view=one"], ids=["side", "one"])
@pytest.mark.parametrize("width", [1440, 800, 390])
@pytest.mark.parametrize(
    "put", ["9.99", "123,456,789,012,345,678,901,234.00"], ids=["short", "long"]
)
def test_what_was_put_in_a_far_column_is_brought_into_sight(
    open_tab: Open,
    browser_name: str,
    tmp_path: Path,
    width: int,
    view: str,
    put: str,
) -> None:
    columns = 10
    table = element(
        1, type="table", id="t1", text=wide_table(columns), text_format="html"
    )
    tab = open_tab(width=width, height=900)
    opened = files(tmp_path, plain_pages(1), [table])
    with running(opened=opened, folder=tmp_path / "kept") as app:
        page = tab.page
        page.goto(f"{app.origin}/#token={TOKEN}&doc=opened{view}")
        expect(page.locator(".stage" if view else ".texts")).to_be_visible()
        typefaces_in(page)
        pane = ".stage" if view else ".texts"
        # To the one mark, on the total of the last column.
        page.keyboard.press("j")
        expect(page.locator(f"{pane} .frame")).to_be_visible()
        _in_sight(page, pane, columns)
        _away(page, pane)

        page.keyboard.press("e")
        field = page.locator(".edit:visible")
        expect(field).to_be_focused()
        field.fill(put)
        held = page.locator(pane).evaluate("node => node.scrollTop")
        page.keyboard.press("Enter")
        expect(page.locator(".saving")).to_have_text("Saved")
        _in_sight(page, pane, columns)
        if not view:
            now = page.locator(pane).evaluate("node => node.scrollTop")
            assert abs(now - held) <= 2
        kind = "one" if view else "side"
        shoot(tab, screenshots(browser_name, f"far-{width}-{kind}-{len(put)}"))

        for key in ("u", "Shift+U"):
            _away(page, pane)
            page.keyboard.press(key)
            expect(page.locator(".saving")).to_have_text("Saved")
            _in_sight(page, pane, columns)

        # Gone from, and come back to by the list of what was found.
        _away(page, pane)
        page.locator(".masthead .status").click()
        page.locator(".found-panel .found-item").first.click()
        _in_sight(page, pane, columns)
        _away(page, pane)
        page.keyboard.press("Escape")
        page.keyboard.press("j")
        _in_sight(page, pane, columns)
    assert tab.errors == []
    assert tab.violations() == []


@pytest.mark.parametrize("width", [800, 390])
def test_a_changed_cell_that_has_no_mark_is_brought_into_sight(
    open_tab: Open, tmp_path: Path, width: int
) -> None:
    columns = 10
    # With no total, nothing is marked, whatever is put.
    text = wide_table(columns).replace("<td>Total</td>", "<td>Sundries</td>")
    table = element(1, type="table", id="t1", text=text, text_format="html")
    tab = open_tab(width=width, height=900)
    opened = files(tmp_path, plain_pages(1), [table])
    with running(opened=opened, folder=tmp_path / "kept") as app:
        page = tab.page
        page.goto(f"{app.origin}/#token={TOKEN}&doc=opened")
        expect(page.locator(".texts .frame")).to_be_visible()
        typefaces_in(page)
        page.locator(f'.texts tbody tr:last-child [data-column="{columns}"]').click()
        _away(page, ".texts")
        page.keyboard.press("e")
        page.locator(".edit:visible").fill("123,456,789,012,345,678,901,234.00")
        page.keyboard.press("Enter")
        expect(page.locator(".saving")).to_have_text("Saved")
        _in_sight(page, ".texts", columns)
        expect(page.locator(".texts g[data-kind], .dock .walk")).to_have_count(0)

        for key in ("u", "Shift+U"):
            _away(page, ".texts")
            page.keyboard.press(key)
            expect(page.locator(".saving")).to_have_text("Saved")
            _in_sight(page, ".texts", columns)
    assert tab.errors == []
    assert tab.violations() == []


# Of a changed cell in a table that runs from right to left: how far the end of
# what was put stands short of where the frame is free at the right.
_SHORT_OF_THE_END = """cell => {
  const frame = cell.closest('.frame');
  const found = cell.querySelector('.now').getBoundingClientRect();
  const view = frame.getBoundingClientRect();
  const stays = frame.classList.contains('pinned')
    ? frame.querySelector('.first').getBoundingClientRect().width : 0;
  return { by: view.right - stays - found.right,
    wider: found.width > view.width - stays };
}"""


@pytest.mark.parametrize("view", ["", "&view=one"], ids=["side", "one"])
def test_right_to_left_a_long_number_shows_its_end_after_a_change(
    open_tab: Open, browser_name: str, tmp_path: Path, view: str
) -> None:
    columns = 10
    text = wide_table(columns)
    for at, name in enumerate(_NAMES[:columns]):
        text = text.replace(f"<td>{name}</td>", f"<td>{'אבגדהוזחטי'[at]} שם</td>", 1)
    # The total keeps its word, so that it is judged and marked.
    for at, label in enumerate(_LABELS[:3]):
        text = text.replace(f"<td>{label}</td>", f"<td>{'אבג'[at]} פריט</td>")
    table = element(1, type="table", id="t1", text=text, text_format="html")
    tab = open_tab(width=390, height=900)
    opened = files(tmp_path, plain_pages(1), [table])
    with running(opened=opened, folder=tmp_path / "kept") as app:
        page = tab.page
        page.goto(f"{app.origin}/#token={TOKEN}&doc=opened{view}")
        pane = ".stage" if view else ".texts"
        expect(page.locator(pane)).to_be_visible()
        typefaces_in(page)
        cell = page.locator(f'{pane} tbody tr:last-child [data-column="{columns}"]')
        page.keyboard.press("j")
        expect(page.locator(f"{pane} .frame")).to_have_attribute("dir", "rtl")
        page.keyboard.press("e")
        page.locator(".edit:visible").fill(
            "123,456,789,012,345,678,901,234,567,890,123,456,789,012,345.00"
        )
        page.keyboard.press("Enter")
        expect(page.locator(".saving")).to_have_text("Saved")

        expect(cell.locator(".now")).to_be_attached()
        # The column that stays is at the right: the number's end stands just
        # short of it, or of the frame where no column stays.
        short = cell.evaluate(_SHORT_OF_THE_END)
        for _ in range(100):
            if -1 <= short["by"] <= 48:
                break
            page.wait_for_timeout(50)
            short = cell.evaluate(_SHORT_OF_THE_END)
        assert short["wider"], "the number is not wider than the frame is free"
        assert -1 <= short["by"] <= 48, short
        shoot(tab, screenshots(browser_name, f"rtl-{'one' if view else 'side'}"))
    assert tab.errors == []
