"""Wide tables at a phone's, a tablet's and a desktop's width, side by side and one
at a time: the last column can be reached, and where there is more to a side it is
seen there."""

import json
from collections.abc import Generator
from pathlib import Path

import pytest
from playwright.sync_api import Page, expect

from browser.conftest import Open
from browser.viewer_support import open_document
from opened_support import element, files, plain_pages
from webapp_support import running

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
