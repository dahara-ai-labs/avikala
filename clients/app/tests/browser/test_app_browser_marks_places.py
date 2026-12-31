"""That a mark is found where it stands, whatever the shape of what it stands on and
the width of the window: its row in a table and on the page's picture, what could not
be judged, and what the list and the panel cover (task 14.7)."""

from pathlib import Path
from typing import Any

import pytest
from playwright.sync_api import Page, Route, expect

from browser.conftest import Open, Tab
from browser.viewer_support import typefaces_in
from marks_support import finding, paragraph, recording
from webapp_support import TOKEN, Running, running


def _clean(tab: Tab) -> None:
    assert tab.errors == []
    assert tab.violations() == []


def _open(tab: Tab, app: Running, rest: str = "") -> Page:
    page = tab.page
    page.goto(f"{app.origin}/#token={TOKEN}&doc=written{rest}")
    expect(page.locator(".app .masthead")).to_be_visible()
    typefaces_in(page)
    return page


def _until(page: Page, script: str, arg: object = None) -> None:
    """Wait until ``script`` gives true. The page's policy forbids the string that
    ``wait_for_function`` would evaluate."""
    for _ in range(100):
        if page.evaluate(script, arg) is True:
            return
        page.wait_for_timeout(50)
    raise AssertionError(f"not reached: {page.evaluate(script, arg)!r}")


def _grid(
    identifier: str,
    rows: int,
    columns: int,
    spans: dict[tuple[int, int], tuple[int, int]],
    headers: int = 0,
    box: tuple[float, float, float, float] = (0.1, 0.4, 0.9, 0.8),
) -> dict[str, Any]:
    """A table with these cells spanning these rows and columns, every place that
    none of them covers holding a word."""
    covered = {
        (row + down, column + across)
        for (row, column), (down_by, across_by) in spans.items()
        for down in range(down_by)
        for across in range(across_by)
        if down or across
    }
    cells: list[dict[str, Any]] = []
    for row in range(1, rows + 1):
        for column in range(1, columns + 1):
            if (row, column) in covered:
                continue
            down_by, across_by = spans.get((row, column), (1, 1))
            cell: dict[str, Any] = {
                "row": row,
                "column": column,
                "text": f"R{row}C{column}",
            }
            if down_by > 1:
                cell["row_span"] = down_by
            if across_by > 1:
                cell["column_span"] = across_by
            if row <= headers:
                cell["header"] = True
            cells.append(cell)
    made = {"rows": rows, "columns": columns, "header_rows": headers, "cells": cells}
    return {
        "id": identifier,
        "type": "table",
        "label": "table",
        "box": list(box),
        "status": "succeeded",
        "blocks": [{"kind": "table", "table": made}],
    }


# Each shape of table, the row that is marked, the columns the finding names, and the
# row of the cell that takes the focus: the marked row's own, but for a named cell,
# which is focused where it starts.
_SHAPES: dict[str, tuple[dict[str, Any], int, list[int], int]] = {
    "a first column that spans rows": (
        _grid("p1-0", 6, 3, {(2, 1): (3, 1)}),
        4,
        [],
        4,
    ),
    "a named cell that starts above": (
        _grid("p1-0", 6, 3, {(2, 1): (3, 1)}),
        3,
        [1],
        2,
    ),
    "heads that cross": (_grid("p1-0", 6, 3, {(1, 1): (3, 1)}, headers=2), 3, [], 3),
    "a row that spans cover": (
        _grid("p1-0", 5, 2, {(2, 1): (2, 1), (2, 2): (2, 1)}),
        3,
        [],
        3,
    ),
    "rows shown in part": (_grid("p1-0", 20, 3, {(2, 1): (11, 1)}), 9, [], 9),
}

# Where the focus stands: the row of the focused cell of a table.
_FOCUSED_ROW = "document.activeElement.closest('tr')?.dataset.row"


@pytest.mark.parametrize("shape", _SHAPES)
def test_a_mark_of_a_row_has_its_sign_words_and_focus_in_that_row(
    open_tab: Open, tmp_path: Path, shape: str
) -> None:
    element, row, columns, focused = _SHAPES[shape]
    place: dict[str, Any] = {"element": "p1-0", "block": 1, "rows": [row]}
    if columns:
        place["columns"] = columns
    samples = recording(tmp_path, [([element], [finding("f0", "doubtful", **place)])])
    tab = open_tab()
    with running(samples=samples) as app:
        page = _open(tab, app)
        page.locator(".part").first.wait_for()
        page.keyboard.press("j")
        line = page.locator(f".texts tr[data-row='{row}']")
        expect(line.locator(".sign")).to_have_count(1)
        expect(line).to_contain_text("Doubtful")
        _until(page, f"() => {_FOCUSED_ROW} === '{focused}'")
        page.keyboard.press("v")
        shown = page.locator(f".stage .reading tr[data-row='{row}']")
        expect(shown.locator(".sign")).to_have_count(1)
        expect(shown).to_contain_text("Doubtful")
    _clean(tab)


# How much of the marked row's share of each picture of the table is in sight, below
# the headings that stay at the top.
_SEEN = """([row, rows]) => {
  const holder = document.querySelector(".evidence");
  const all = holder.getBoundingClientRect();
  const heads = holder.querySelector(".heads .crop")?.getBoundingClientRect();
  return [...holder.querySelectorAll(".half .crop")]
    .filter((crop) => crop.offsetHeight > 0)
    .map((crop) => {
      const box = crop.getBoundingClientRect();
      const half = crop.parentElement.getBoundingClientRect();
      const line = box.height / rows;
      const top = box.top + (row - 1) * line;
      const under = heads && heads.height ? heads.bottom : all.top;
      const from = Math.max(top, half.top, all.top, under);
      const to = Math.min(top + line, half.bottom, all.bottom);
      return (to - from) / line;
    });
}"""

# The box of the table on the page, and the page's size.
_TABLES = {
    "narrow": ((0.1, 0.3, 0.3, 0.6), (595, 842)),
    "very narrow": ((0.45, 0.3, 0.55, 0.7), (595, 842)),
    "very wide": ((0.02, 0.3, 0.98, 0.5), (595, 842)),
    "on a turned page": ((0.05, 0.2, 0.35, 0.8), (842, 595)),
}
_WINDOWS = [(1440, 900), (1280, 720), (1024, 768), (390, 844)]


@pytest.mark.parametrize("headers", [0, 1])
@pytest.mark.parametrize("shape", _TABLES)
def test_the_marked_row_is_in_the_enlarged_picture_whatever_the_width(
    open_tab: Open, tmp_path: Path, shape: str, headers: int
) -> None:
    box, size = _TABLES[shape]
    element = _grid("p1-0", 6, 3, {}, headers=headers, box=box)
    place: dict[str, Any] = {"element": "p1-0", "block": 1, "rows": [4]}
    samples = recording(
        tmp_path,
        [([element], [finding("f0", "doubtful", **place)])],
        size=size,
    )
    tab = open_tab()
    with running(samples=samples) as app:
        page = _open(tab, app, "&view=one")
        expect(page.locator(".evidence .half.left img")).to_be_visible()
        for width, height in _WINDOWS:
            page.set_viewport_size({"width": width, "height": height})
            _until(
                page,
                f"(given) => {{ const seen = ({_SEEN})(given);"
                " return seen.length > 0 && seen.every((part) => part > 0.98); }",
                [4, 6],
            )
    _clean(tab)


def _many(tmp_path: Path, judged: int, unjudged: int) -> Path:
    pages: list[tuple[list[dict[str, Any]], list[dict[str, Any]]]] = []
    each = 20
    for number in range(1, (judged + unjudged) // each + 2):
        first = (number - 1) * each
        found = [
            finding(
                f"f{at}",
                "doubtful" if at < judged else "could_not_be_judged",
                number,
                element=f"p{number}-{at % 10}",
            )
            for at in range(first, min(first + each, judged + unjudged))
        ]
        if found:
            pages.append(
                ([paragraph(f"p{number}-{at}", at) for at in range(10)], found)
            )
    return recording(tmp_path, pages)


def test_more_of_what_could_not_be_judged_is_shown_when_asked(
    open_tab: Open, tmp_path: Path
) -> None:
    tab = open_tab()
    with running(samples=_many(tmp_path, 300, 30)) as app:
        page = _open(tab, app)
        expect(page.locator(".dock h2")).to_have_text("300 places need a look")
        page.keyboard.press("o")
        panel = page.get_by_role("region", name="What was found")
        unjudged = panel.locator(".unjudged")
        judged = panel.locator(".listed .found-item")
        expect(unjudged.locator("li")).to_have_count(20)
        expect(unjudged).to_contain_text("The reason of f300.")
        first = judged.first.inner_text()
        unjudged.get_by_role("button", name="Show the next 10").click()
        expect(unjudged.locator("li")).to_have_count(10)
        unjudged.locator("li").last.scroll_into_view_if_needed()
        expect(unjudged).to_contain_text("The reason of f329.")
        assert judged.first.inner_text() == first
        unjudged.get_by_role("button", name="Show the 20 before").click()
        expect(unjudged).to_contain_text("The reason of f300.")
    _clean(tab)


@pytest.mark.parametrize("view", ["side", "one"])
def test_what_could_not_be_judged_is_said_and_stepped_through_on_a_narrow_screen(
    open_tab: Open, tmp_path: Path, view: str
) -> None:
    tab = open_tab(width=390, height=844)
    with running(samples=_many(tmp_path, 2, 1)) as app:
        page = _open(tab, app, "&view=one" if view == "one" else "")
        where = page.locator(".stage" if view == "one" else ".dock")
        if view == "side":
            page.locator(".part").first.wait_for()
            page.keyboard.press("j")
        expect(where.locator(".walk .at")).to_have_text("1 of 2")
        expect(where).to_contain_text("could not be judged")
        where.get_by_role("checkbox", name="could not be judged").check()
        expect(where.locator(".walk .at")).to_have_text("1 of 3")
    _clean(tab)


# Whether any page number in the list of contents runs into the words beside it.
_RUN_IN = """() => [...document.querySelectorAll(".contents ol button")].some(
  (button) => {
    const folio = button.querySelector(".folio");
    const range = document.createRange();
    range.selectNodeContents(folio);
    const digits = range.getBoundingClientRect();
    const words = button.querySelector(".what").getBoundingClientRect();
    return digits.right > words.left + 0.5;
  })"""


@pytest.mark.parametrize("width", [1440, 1024])
def test_page_numbers_of_three_digits_keep_clear_of_the_words(
    open_tab: Open, tmp_path: Path, width: int
) -> None:
    pages = [
        (
            [paragraph(f"p{number}-0", 0)],
            [finding(f"f{number}", "doubtful", number, element=f"p{number}-0")]
            if number > 97
            else [],
        )
        for number in range(1, 101)
    ]
    tab = open_tab(width=width, height=800)
    with running(samples=recording(tmp_path, pages)) as app:
        page = _open(tab, app, "&view=one")
        expect(page.locator(".contents li")).to_have_count(3)
        page.evaluate("document.fonts.ready")
        assert page.evaluate(_RUN_IN) is False
        # Text at twice its size, as a person may set it.
        page.evaluate("document.documentElement.style.fontSize = '200%'")
        assert page.evaluate(_RUN_IN) is False
    _clean(tab)


def test_a_part_that_was_not_read_is_shown_whole_and_a_cut_one_says_so(
    open_tab: Open, tmp_path: Path
) -> None:
    lost = paragraph(
        "p1-0",
        0,
        type="other",
        box=[0, 0, 1, 1],
        status="failed",
        error="The answer was not understood.",
        blocks=[],
    )
    lost.pop("label")
    tall = paragraph("p2-0", 0, box=[0.1, 0.2, 0.9, 0.9])
    samples = recording(
        tmp_path,
        [
            ([lost], [finding("f0", "failed", 1, element="p1-0")]),
            ([tall], [finding("f1", "doubtful", 2, element="p2-0")]),
        ],
    )
    tab = open_tab()
    # How much of the part's picture is in the panel.
    shown = """() => {
      const crop = document.querySelector(".dock .peek .crop");
      const holder = crop.parentElement.getBoundingClientRect();
      return Math.min(1, holder.height / crop.getBoundingClientRect().height);
    }"""
    with running(samples=samples) as app:
        page = _open(tab, app)
        page.locator(".part").first.wait_for()
        page.keyboard.press("j")
        expect(page.locator(".dock .peek img")).to_be_visible()
        _until(page, f"() => ({shown})() > 0.99")
        expect(page.locator(".dock .peek-cut")).to_be_hidden()
        page.keyboard.press("j")
        expect(page.locator(".dock .peek-cut")).to_have_text(
            "More of this part is on the page."
        )
    _clean(tab)


def test_a_page_that_failed_to_arrive_once_is_shown_one_at_a_time(
    open_tab: Open, tmp_path: Path
) -> None:
    samples = recording(
        tmp_path,
        [([paragraph("p1-0", 0)], [finding("f0", "doubtful", element="p1-0")])],
    )
    tab = open_tab()
    failed: list[str] = []

    def once(route: Route) -> None:
        if failed:
            route.continue_()
        else:
            failed.append(route.request.url)
            route.abort()

    tab.page.route("**/pages/1", once)
    with running(samples=samples) as app:
        page = _open(tab, app, "&view=one")
        expect(page.locator(".stage h2")).to_have_text("Doubtful")
    assert failed
    assert tab.violations() == []


def test_the_address_and_the_list_keep_up_with_stepping(
    open_tab: Open, tmp_path: Path
) -> None:
    tab = open_tab()
    with running(samples=_many(tmp_path, 40, 0)) as app:
        page = _open(tab, app, "&view=one")
        walk = page.locator(".stage .walk .at")
        expect(walk).to_have_text("1 of 40")
        for at in range(2, 31):
            page.keyboard.press("j")
            expect(walk).to_have_text(f"{at} of 40")
        # The list shows the place at hand.
        _until(
            page,
            """() => {
          const list = document.querySelector(".contents").getBoundingClientRect();
          const entry = document.querySelector(".contents [aria-current='step']")
            .getBoundingClientRect();
          return entry.top >= list.top - 1 && entry.bottom <= list.bottom + 1;
        }""",
        )
        page.wait_for_url("**&at=2.10")
        page.reload()
        expect(walk).to_have_text("30 of 40")
    _clean(tab)


def test_a_part_that_is_not_on_its_page_is_not_said_to_be_the_whole_page(
    open_tab: Open, tmp_path: Path
) -> None:
    samples = recording(
        tmp_path,
        [([paragraph("p1-0", 0)], [finding("f0", "doubtful", element="gone")])],
    )
    tab = open_tab()
    with running(samples=samples) as app:
        page = _open(tab, app, "&view=one")
        expect(page.locator(".stage")).to_contain_text(
            "The part that this names is not among those of the page."
        )
        assert "as a whole" not in page.locator(".stage").inner_text()
    _clean(tab)


def test_a_figure_with_a_mark_has_its_picture_one_at_a_time(
    open_tab: Open, tmp_path: Path
) -> None:
    figure = paragraph(
        "p1-0", 0, type="figure", label="image", box=[0.1, 0.1, 0.6, 0.4], blocks=[]
    )
    samples = recording(
        tmp_path, [([figure], [finding("f0", "doubtful", element="p1-0")])]
    )
    tab = open_tab()
    with running(samples=samples) as app:
        page = _open(tab, app, "&view=one")
        image = page.locator(".stage .reading img")
        expect(image).to_be_visible()
        _until(
            page,
            "() => document.querySelector('.stage .reading img').naturalWidth > 0",
        )
    _clean(tab)


@pytest.mark.parametrize("width", [1440, 390])
def test_the_focus_is_never_under_the_list(
    open_tab: Open, tmp_path: Path, width: int
) -> None:
    tab = open_tab(width=width, height=844)
    with running(samples=_many(tmp_path, 5, 0)) as app:
        page = _open(tab, app)
        page.locator(".part").first.wait_for()
        page.keyboard.press("j")
        page.keyboard.press("o")
        panel = page.get_by_role("region", name="What was found")
        expect(panel.get_by_role("button", name="Close")).to_be_focused()
        for _ in range(6):
            page.keyboard.press("Shift+Tab")
            assert page.evaluate(
                """() => {
          const held = document.activeElement;
          const panel = document.querySelector(".found-panel");
          if (!held || held === document.body || !panel) return true;
          if (panel.contains(held)) return true;
          const box = held.getBoundingClientRect();
          const over = panel.getBoundingClientRect();
          return box.right <= over.left || box.left >= over.right
            || box.bottom <= over.top || box.top >= over.bottom;
        }"""
            )
    _clean(tab)


def test_a_table_without_headings_is_spoken_of_without_column_names(
    open_tab: Open, tmp_path: Path
) -> None:
    element = _grid("p1-0", 4, 5, {})
    found = [
        finding("f0", "doubtful", element="p1-0", block=1, rows=[3], columns=[5]),
        finding("f1", "doubtful", element="p1-0", block=1, columns=[5]),
    ]
    tab = open_tab()
    with running(samples=recording(tmp_path, [([element], found)])) as app:
        page = _open(tab, app)
        page.locator(".part").first.wait_for()
        page.keyboard.press("j")
        # A row is named by its own words.
        expect(page.locator(".dock .where")).to_contain_text("R3C1")
        page.keyboard.press("j")
        expect(page.locator(".dock .where")).to_contain_text("column 5")
        assert "“" not in page.locator(".dock .where").inner_text()
    _clean(tab)


@pytest.mark.parametrize("shape", _TABLES)
def test_the_marked_row_is_in_the_panel_s_picture_whatever_the_width(
    open_tab: Open, tmp_path: Path, shape: str
) -> None:
    box, size = _TABLES[shape]
    element = _grid("p1-0", 6, 3, {}, headers=1, box=box)
    place: dict[str, Any] = {"element": "p1-0", "block": 1, "rows": [4]}
    samples = recording(
        tmp_path,
        [([element], [finding("f0", "doubtful", **place)])],
        size=size,
    )
    tab = open_tab()
    with running(samples=samples) as app:
        page = _open(tab, app)
        page.locator(".part").first.wait_for()
        page.keyboard.press("j")
        expect(page.locator(".dock .peek .half.left img")).to_be_visible()
        # The whole of the marked row's share, and the rows beside it where the
        # panel has the room.
        _until(
            page,
            """() => {
          const half = document.querySelector(".dock .peek .half.left");
          const crop = half.querySelector(".crop").getBoundingClientRect();
          const held = half.getBoundingClientRect();
          const line = crop.height / 6;
          const top = crop.top + 3 * line;
          return top >= held.top - 1 && top + line <= held.bottom + 1
            && held.height >= 2.9 * line;
        }""",
        )
    _clean(tab)


@pytest.mark.parametrize(("column", "half"), [(1, "left"), (3, "right")])
def test_on_a_phone_the_half_of_a_wide_table_with_the_named_cell_is_shown(
    open_tab: Open, tmp_path: Path, column: int, half: str
) -> None:
    # Three rows are a little taller than a half: as of a real statement.
    element = _grid("p1-0", 12, 3, {}, headers=1, box=(0.05, 0.1, 0.95, 0.38))
    place: dict[str, Any] = {"element": "p1-0", "block": 1, "rows": [9]}
    place["columns"] = [column]
    samples = recording(tmp_path, [([element], [finding("f0", "doubtful", **place)])])
    tab = open_tab(width=390, height=844)
    with running(samples=samples) as app:
        page = _open(tab, app)
        page.locator(".part").first.wait_for()
        page.keyboard.press("j")
        expect(page.locator(f".dock .peek .half.{half} img")).to_be_visible()
        expect(page.locator(".dock .peek .half:visible")).to_have_count(1)
        # It shows the row, and its own side of the table.
        _until(
            page,
            """() => {
          const half = [...document.querySelectorAll(".dock .peek .half")]
            .find((one) => one.getBoundingClientRect().height > 0);
          const held = half.getBoundingClientRect();
          const crop = half.querySelector(".crop").getBoundingClientRect();
          const line = crop.height / 12;
          const top = crop.top + 8 * line;
          const side = half.classList.contains("left")
            ? Math.abs(crop.left - held.left)
            : Math.abs(crop.right - held.right);
          return top >= held.top - 1 && top + line <= held.bottom + 1
            && side < 20 && crop.width > held.width * 1.5;
        }""",
        )
    _clean(tab)


# Of each half of the enlarged picture that is shown: whether the line of ``row`` (of
# ``rows``) is in it and above the buttons, and how far its two sides are from those
# of the picture.
_HALVES = """([row, rows]) => {
  const foot = document.querySelector(".dock .foot").getBoundingClientRect().top;
  return [...document.querySelectorAll(".dock .peek .half")]
    .filter((half) => half.getBoundingClientRect().height > 0)
    .map((half) => {
      const held = half.getBoundingClientRect();
      const crop = half.querySelector(".crop").getBoundingClientRect();
      const line = crop.height / rows;
      const top = crop.top + (row - 1) * line;
      return {
        seen: top >= held.top - 1 && top + line <= Math.min(held.bottom, foot) + 1,
        left: Math.abs(crop.left - held.left), right: Math.abs(crop.right - held.right),
      };
    });
}"""


def _both_halves(page: Page, row: int, rows: int) -> None:
    """The row's line is seen from its name to its last figure."""
    _until(
        page,
        f"(at) => {{ const halves = ({_HALVES})(at); return halves.length === 2"
        " && halves.every((one) => one.seen) && halves[0].left < 20"
        " && halves[1].right < 20; }",
        [row, rows],
    )


# A low phone has no room for the picture until something is typed from it.
@pytest.mark.parametrize(("height", "before"), [(844, 1), (667, 0)])
def test_on_a_phone_all_of_the_row_is_shown_while_it_is_typed_or_is_missing(
    open_tab: Open, height: int, before: int
) -> None:
    """A row is typed from the picture: its date and its words too."""
    tab = open_tab(width=390, height=height)
    with running() as app:
        page = tab.page
        page.goto(f"{app.origin}/#token={TOKEN}&doc=statement")
        expect(page.locator(".dock h2")).to_contain_text("need a look")
        page.keyboard.press("j")
        expect(page.locator(".dock .walk .at")).to_have_text("1 of 4")
        halves = page.locator(".dock .peek .half:visible")
        expect(halves).to_have_count(before)

        # A cell is typed in.
        page.keyboard.press("e")
        expect(halves).to_have_count(2)
        page.keyboard.press("Escape")
        expect(halves).to_have_count(before)

        # The mark of a row that is missing, and the row that is typed for it.
        page.keyboard.press("j")
        expect(page.locator(".dock .walk .at")).to_have_text("2 of 4")
        _both_halves(page, 7, 22)
        page.keyboard.press("e")
        expect(page.get_by_role("textbox").first).to_be_focused()
        _both_halves(page, 7, 22)
        _until(
            page,
            """() => {
          const field = document.activeElement.getBoundingClientRect();
          const pane = document.querySelector(".texts").getBoundingClientRect();
          return field.top >= pane.top && field.bottom <= pane.bottom;
        }""",
        )
    _clean(tab)


# How much of the line that is at hand, the one being typed or else the marked one, is
# covered: above by the headings, and below by the panel, or by the edge of the frame
# that a long and wide table scrolls in. Nothing once it stands still.
_COVERED = """() => {
  const texts = document.querySelector(".texts");
  const cell = texts.querySelector(".edit")
    ?? texts.querySelector("[data-column][aria-current='true']")
    ?? texts.querySelector(".part.chosen");
  const line = (cell.closest("tr") ?? cell).getBoundingClientRect();
  const pane = texts.getBoundingClientRect();
  const head = cell.closest(".frame.held")?.querySelector("thead");
  const over = Math.max(pane.top, head?.getBoundingClientRect().bottom ?? 0);
  const frame = cell.closest(".frame.tall")?.getBoundingClientRect();
  const under = Math.min(document.querySelector(".dock").getBoundingClientRect().top,
    frame?.bottom ?? Infinity);
  return [Math.max(0, over - line.top), Math.max(0, line.bottom - under)];
}"""


def _line_is_whole(page: Page) -> None:
    """All of it is in sight, and stays so while the panel still grows, as its
    pictures come."""
    stood = 0
    covered: list[float] = []
    for _ in range(120):
        covered = page.evaluate(_COVERED)
        stood = stood + 1 if max(covered) <= 1 else 0
        if stood >= 12:
            return
        page.wait_for_timeout(50)
    raise AssertionError(f"covered above and below: {covered}")


_ROOMS = [(1280, 800), (1280, 720), (1440, 900), (1100, 760), (1440, 640), (390, 844)]


@pytest.mark.parametrize(("width", "height"), _ROOMS)
def test_the_marked_line_is_whole_above_the_panel_at_every_mark(
    open_tab: Open, width: int, height: int
) -> None:
    tab = open_tab(width=width, height=height)
    with running() as app:
        page = tab.page
        page.goto(f"{app.origin}/#token={TOKEN}&doc=statement")
        expect(page.locator(".dock h2")).to_contain_text("need a look")
        for at in range(1, 5):
            page.keyboard.press("j")
            expect(page.locator(".dock .walk .at")).to_have_text(f"{at} of 4")
            _line_is_whole(page)
    _clean(tab)


@pytest.mark.parametrize(("width", "height"), _ROOMS)
def test_the_line_of_a_link_s_mark_is_whole_above_the_panel(
    open_tab: Open, width: int, height: int
) -> None:
    tab = open_tab(width=width, height=height)
    with running() as app:
        page = tab.page
        page.goto(f"{app.origin}/#token={TOKEN}&doc=statement&at=2.1")
        expect(page.locator(".dock .walk .at")).to_have_text("2 of 4")
        _line_is_whole(page)
        page.keyboard.press("e")
        expect(page.get_by_role("textbox").first).to_be_focused()
        _line_is_whole(page)
    _clean(tab)


@pytest.mark.parametrize("height", [1000, 900, 800, 760])
def test_a_line_three_lines_high_is_whole_above_a_panel_with_much_to_say(
    open_tab: Open, tmp_path: Path, height: int
) -> None:
    made = _grid("p1-0", 24, 3, {}, headers=1, box=(0.05, 0.1, 0.95, 0.9))
    for cell in made["blocks"][0]["table"]["cells"]:
        if cell["column"] == 2 and cell["row"] > 1:
            cell["text"] = "A payment to one with a very long name, for much. " * 3
    marks = [
        finding(f"f{row}", "doubtful", element="p1-0", block=1, rows=[row], columns=[3])
        for row in (5, 13, 24)
    ]
    for mark in marks:
        mark["reason"] = "The figures of this line do not agree with one another. " * 3
    tab = open_tab(width=1280, height=height)
    with running(samples=recording(tmp_path, [([made], marks)])) as app:
        page = _open(tab, app)
        page.locator(".part").first.wait_for()
        for at in range(1, 4):
            page.keyboard.press("j")
            expect(page.locator(".dock .walk .at")).to_have_text(f"{at} of 3")
            _line_is_whole(page)
    _clean(tab)


def test_what_a_person_scrolled_away_from_is_not_brought_back(open_tab: Open) -> None:
    """As the panel changes its height the line is kept where it was in sight."""
    tab = open_tab(width=1280, height=800)
    with running() as app:
        page = tab.page
        page.goto(f"{app.origin}/#token={TOKEN}&doc=statement&at=2.1")
        expect(page.locator(".dock .walk .at")).to_have_text("2 of 4")
        _line_is_whole(page)
        page.locator(".texts").hover()
        for _ in range(12):
            page.mouse.wheel(0, -400)
        _until(page, "() => document.querySelector('.texts').scrollTop === 0")
        # As a longer word in the panel would.
        page.evaluate(
            "document.querySelector('.dock .reason').style.paddingBottom = '40px'"
        )
        page.wait_for_timeout(300)
        assert page.evaluate("document.querySelector('.texts').scrollTop") == 0


@pytest.mark.parametrize(
    "jump",
    [
        # To the document's first page, as a search in the page or a screen reader.
        "document.querySelector('.texts .page').scrollIntoView()",
        # Within the table's own frame.
        "document.querySelector('.texts .frame.tall tbody tr').scrollIntoView()",
    ],
)
def test_a_jump_away_from_the_line_by_other_means_is_not_taken_back(
    open_tab: Open, jump: str
) -> None:
    """Neither wheel nor key nor bar says that a person went there."""
    tab = open_tab(width=1280, height=800)
    with running() as app:
        page = tab.page
        page.goto(f"{app.origin}/#token={TOKEN}&doc=statement&at=2.1")
        expect(page.locator(".dock .walk .at")).to_have_text("2 of 4")
        _line_is_whole(page)
        page.evaluate(jump)
        page.wait_for_timeout(200)
        where = """() => [".texts", ".texts .frame.tall:has([aria-current])"]
          .map((one) => document.querySelector(one).scrollTop)"""
        stood = page.evaluate(where)
        assert max(page.evaluate(_COVERED)) > 1, "the jump led nowhere"
        page.evaluate(
            "document.querySelector('.dock .reason').style.paddingBottom = '40px'"
        )
        page.wait_for_timeout(300)
        assert page.evaluate(where) == stood
        # The next step takes the line up again.
        page.keyboard.press("k")
        expect(page.locator(".dock .walk .at")).to_have_text("1 of 4")
        _line_is_whole(page)
    _clean(tab)


# Whether what has the focus is an entry of the list, in sight, that holds ``words``.
_AT = """(words) => {
  const held = document.activeElement;
  const panel = document.querySelector(".found-panel").getBoundingClientRect();
  const box = held.getBoundingClientRect();
  return held.classList.contains("found-item") && held.textContent.includes(words)
    && box.top >= panel.top - 1 && box.bottom <= panel.bottom + 1;
}"""


@pytest.mark.parametrize("width", [1440, 390])
def test_the_next_places_of_the_list_are_read_from_their_start(
    open_tab: Open, tmp_path: Path, width: int
) -> None:
    height = 900 if width == 1440 else 844
    tab = open_tab(width=width, height=height)
    with running(samples=_many(tmp_path, 240, 0)) as app:
        page = _open(tab, app)
        expect(page.locator(".part").first).to_be_attached()
        page.locator(".masthead .status").click()
        panel = page.get_by_role("region", name="What was found")
        expect(panel.locator(".listed li")).to_have_count(100)
        for name, first in [
            ("Show the next 100", "of f100."),
            ("Show the next 40", "of f200."),
            ("Show the 100 before", "of f100."),
            ("Show the 100 before", "of f0."),
        ]:
            panel.evaluate("(node) => { node.scrollTop = node.scrollHeight }")
            panel.get_by_role("button", name=name).click()
            _until(page, _AT, first)
    _clean(tab)


def test_choosing_a_part_is_written_into_the_address(
    open_tab: Open, tmp_path: Path
) -> None:
    tab = open_tab()
    with running(samples=_many(tmp_path, 5, 0)) as app:
        page = _open(tab, app)
        page.locator(".part").first.wait_for()
        page.keyboard.press("j")
        expect(page.locator(".dock .walk .at")).to_have_text("1 of 5")
        # The mark stepped to is written before the part is chosen.
        page.wait_for_url("**&at=1.1")
        page.locator(".part[data-at='3']").click()
        expect(page.locator(".dock .walk .at")).to_have_text("4 of 5")
        page.wait_for_url("**&at=1.4")
        page.reload()
        expect(page.locator(".dock .walk .at")).to_have_text("4 of 5")
    _clean(tab)


# Whether the entry at hand is in sight in the list of contents.
_LISTED_IN_SIGHT = """() => {
  const list = document.querySelector(".contents")?.getBoundingClientRect();
  const entry = document.querySelector(".contents [aria-current='step']")
    ?.getBoundingClientRect();
  return Boolean(list && entry && entry.top >= list.top - 1
    && entry.bottom <= list.bottom + 1);
}"""


def test_the_entry_at_hand_is_in_sight_after_switching_views_and_loading_again(
    open_tab: Open, tmp_path: Path
) -> None:
    tab = open_tab()
    with running(samples=_many(tmp_path, 80, 0)) as app:
        page = _open(tab, app, "&view=one&at=2.20")
        walk = page.locator(".stage .walk .at")
        expect(walk).to_have_text("40 of 80")
        _until(page, _LISTED_IN_SIGHT)
        page.keyboard.press("v")
        expect(page.locator(".dock .walk .at")).to_have_text("40 of 80")
        page.keyboard.press("v")
        expect(walk).to_have_text("40 of 80")
        _until(page, _LISTED_IN_SIGHT)
        page.reload()
        expect(walk).to_have_text("40 of 80")
        expect(page.locator(".contents li")).to_have_count(80)
        _until(page, _LISTED_IN_SIGHT)
    _clean(tab)


@pytest.mark.parametrize("state", ["reading", "stopped"])
def test_a_part_of_a_document_not_read_to_its_end_is_not_said_to_be_without_a_problem(
    open_tab: Open, tmp_path: Path, state: str
) -> None:
    samples = recording(tmp_path, [([paragraph("p1-0", 0)], [])], state=state)
    tab = open_tab()
    with running(samples=samples) as app:
        page = _open(tab, app)
        page.locator(".part").first.click()
        expect(page.locator(".dock h2")).to_have_text("Paragraph")
        expect(page.locator(".dock")).to_contain_text(
            "The document has not been read to its end."
        )
        assert "No problem found" not in page.locator("body").inner_text()
    _clean(tab)


@pytest.mark.parametrize(("key", "row"), [("ArrowUp", "2"), ("ArrowDown", "4")])
def test_up_and_down_lead_out_of_the_cell_after_a_covered_row(
    open_tab: Open, tmp_path: Path, key: str, row: str
) -> None:
    element, marked, _, _ = _SHAPES["a row that spans cover"]
    place: dict[str, Any] = {"element": "p1-0", "block": 1, "rows": [marked]}
    samples = recording(tmp_path, [([element], [finding("f0", "doubtful", **place)])])
    tab = open_tab()
    with running(samples=samples) as app:
        page = _open(tab, app)
        page.locator(".part").first.wait_for()
        page.keyboard.press("j")
        _until(page, f"() => {_FOCUSED_ROW} === '{marked}'")
        page.keyboard.press(key)
        _until(page, f"() => {_FOCUSED_ROW} === '{row}'")
    _clean(tab)


def test_after_going_back_the_address_names_the_mark_at_hand(
    open_tab: Open, tmp_path: Path
) -> None:
    tab = open_tab()
    with running(samples=_many(tmp_path, 6, 0)) as app:
        page = _open(tab, app)
        page.locator(".part").first.wait_for()
        page.keyboard.press("j")
        page.wait_for_url("**&at=1.1")
        page.keyboard.press("v")
        expect(page.locator(".stage .walk .at")).to_have_text("1 of 6")
        page.keyboard.press("j")
        page.keyboard.press("j")
        expect(page.locator(".stage .walk .at")).to_have_text("3 of 6")
        page.wait_for_url("**view=one&at=1.3")
        page.go_back()
        expect(page.locator(".dock .walk .at")).to_have_text("3 of 6")
        page.wait_for_url("**&at=1.3")
        page.reload()
        expect(page.locator(".dock .walk .at")).to_have_text("3 of 6")
    _clean(tab)
