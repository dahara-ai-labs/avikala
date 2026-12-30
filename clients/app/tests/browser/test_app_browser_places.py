"""The rules of correcting (task 14.8), in a real browser: one place is chosen,
focused, typed in, sent and shown as changed; nothing typed is lost without a
word; and no more is said than is true."""

import json
import random
import re
import stat
from collections.abc import Generator
from pathlib import Path
from typing import Any, cast

import pytest
from playwright.sync_api import Locator, Page, Response, Route, expect

from browser.conftest import Open, Tab
from browser.viewer_support import (
    open_unsaved,
    screenshots,
    shoot,
    to_next_mark,
    typefaces_in,
)
from marks_support import finding, paragraph, recording
from opened_support import element, plain_pages, result_of
from webapp_support import TOKEN, Running, running

_SINCE = "Not checked since you changed it."
_KEPT = "The change is kept. It was not checked."


def _open(tab: Tab, app: Running, document: str = "statement", rest: str = "") -> Page:
    page = tab.page
    page.goto(f"{app.origin}/#token={TOKEN}&doc={document}{rest}")
    expect(page.locator(".app .masthead")).to_be_visible()
    # Each page's text comes by itself: the first is what most tests act on.
    expect(page.locator('.part[data-page="1"]').first).to_be_attached()
    typefaces_in(page)
    return page


def _kept(app: Running, document: str = "statement") -> list[dict[str, Any]]:
    answer = app.call(f"/api/documents/{document}/corrections")
    assert answer.status == 200
    return json.loads(answer.body)["corrections"]


def _clean(tab: Tab) -> None:
    assert tab.errors == []
    assert tab.violations() == []


def _only_refused(tab: Tab) -> None:
    """Nothing went wrong in the page but what a test made the app refuse, which
    a browser writes down."""
    assert [one for one in tab.errors if "Failed to load resource" not in one] == []


def _field(page: Page) -> Locator:
    return page.get_by_role("textbox", name="What the page says")


@pytest.fixture
def statement(open_tab: Open, tmp_path: Path) -> Generator[tuple[Page, Running, Tab]]:
    tab = open_tab()
    with running(folder=tmp_path / "kept") as app:
        yield _open(tab, app), app, tab
    _only_refused(tab)
    assert tab.violations() == []


# --- One place ---


def _made_table(seed: int) -> dict[str, Any]:
    """A table with cells that span rows and columns, headings or none, heading
    cells that reach into the body and places that nothing was read for."""
    chance = random.Random(seed)  # noqa: S311 - the same tables on every run
    rows, columns = chance.randint(5, 14), chance.randint(2, 5)
    headings = chance.randint(0, 2)
    taken: set[tuple[int, int]] = set()
    cells: list[dict[str, Any]] = []
    for row in range(1, rows + 1):
        for column in range(1, columns + 1):
            if (row, column) in taken or chance.random() < 0.08:
                continue
            deep = chance.randint(2, 9) if chance.random() < 0.2 else 1
            deep = max(1, min(deep, rows - row + 1))
            wide = chance.randint(2, 3) if chance.random() < 0.15 else 1
            across = 0
            while across < min(wide, columns - column + 1) and not any(
                (row + down, column + across) in taken for down in range(deep)
            ):
                across += 1
            taken |= {
                (row + down, column + by)
                for down in range(deep)
                for by in range(across)
            }
            cell: dict[str, Any] = {
                "row": row,
                "column": column,
                "text": f"r{row}c{column}",
            }
            if row <= headings:
                cell["header"] = True
            if deep > 1:
                cell["row_span"] = deep
            if across > 1:
                cell["column_span"] = across
            cells.append(cell)
    return {
        "rows": rows,
        "columns": columns,
        "header_rows": headings,
        "cells": cells,
    }


def _tables(folder: Path, seeds: range) -> tuple[Path, list[dict[str, Any]]]:
    """A recording with a table on each page, and a mark on a row of it, so that
    "One at a time" shows it in part."""
    tables = [_made_table(seed) for seed in seeds]
    pages: list[tuple[list[dict[str, Any]], list[dict[str, Any]]]] = []
    for number, (seed, table) in enumerate(zip(seeds, tables, strict=True), 1):
        chance = random.Random(-seed)  # noqa: S311
        element = {
            "id": f"p{number}-0",
            "type": "table",
            "label": "table",
            "box": [0.1, 0.1, 0.9, 0.9],
            "status": "succeeded",
            "blocks": [{"kind": "table", "table": table}],
        }
        row = chance.randint(table["header_rows"] + 1, table["rows"])
        mark = finding(
            f"f{number}",
            "doubtful",
            page=number,
            element=element["id"],
            block=1,
            rows=[row],
            columns=[chance.randint(1, table["columns"])],
        )
        pages.append(([element], [mark]))
    return recording(folder, pages), tables


def _covering(table: dict[str, Any], row: int, column: int) -> tuple[int, int]:
    for cell in table["cells"]:
        down = cell["row"] <= row < cell["row"] + cell.get("row_span", 1)
        across = cell["column"] <= column < cell["column"] + cell.get("column_span", 1)
        if down and across:
            return cell["row"], cell["column"]
    return row, column


def _text(table: dict[str, Any], row: int, column: int) -> str:
    return next(
        (
            cell["text"]
            for cell in table["cells"]
            if (cell["row"], cell["column"]) == (row, column)
        ),
        "",
    )


# What a cell says to a person who looks at it: what was put, or else what was
# read, without the words for those who do not see.
_SHOWN = """(node) => {
  const now = node.querySelector('.now');
  if (now) return now.textContent.trim();
  const copy = node.cloneNode(true);
  for (const one of copy.querySelectorAll('.away, svg')) one.remove();
  return copy.textContent.trim();
}"""


# The cell that is marked as chosen and the one that has the focus, in the table
# at hand.
_AT = """(root) => {
  const scope = document.querySelector(root);
  const named = (node) => node?.dataset.column
    ? [Number(node.dataset.row), Number(node.dataset.column), node.dataset.added ?? ""]
    : null;
  const chosen = scope.querySelectorAll('[aria-current="true"][data-column]');
  const shown = SHOWN;
  return {
    text: chosen.length === 1 ? shown(chosen[0]) : null,
    chosen: chosen.length === 1 ? named(chosen[0]) : chosen.length || null,
    focus: scope.contains(document.activeElement)
      ? named(document.activeElement.closest('td, th')) : null,
    field: named(scope.querySelector('.edit')?.closest('td, th')),
  };
}""".replace("SHOWN", _SHOWN)


def _settled(page: Page, root: str) -> dict[str, Any]:
    page.wait_for_timeout(30)
    return page.evaluate(_AT, root)


def _moves(chance: random.Random, page: Page, root: str) -> tuple[str, str]:
    """Press a cell, or walk from the chosen one with the arrows. What was done,
    and for a press what the pressed cell said."""
    if chance.random() < 0.55 or not isinstance(_settled(page, root)["chosen"], list):
        cells = page.locator(f"{root} :is(td, th)[data-column]:not([data-added])")
        cell = cells.nth(chance.randrange(cells.count()))
        said = cell.evaluate(_SHOWN)
        cell.click()
        return "click", said
    page.locator(f'{root} [aria-current="true"][data-column]').focus()
    for _ in range(chance.randint(1, 4)):
        keys = ["ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight", "Home", "End"]
        page.keyboard.press(chance.choice(keys))
        page.wait_for_timeout(30)
    return "key", ""


def _read_at(table: dict[str, Any], said: str) -> tuple[int, int] | None:
    """The place of a cell of a made table by what it was read as."""
    return next(
        (
            (cell["row"], cell["column"])
            for cell in table["cells"]
            if cell["text"] == said
        ),
        None,
    )


def _type(page: Page, root: str, value: str) -> None:
    page.keyboard.press("e")
    expect(page.locator(f"{root} .edit")).to_be_focused()
    page.locator(f"{root} .edit").fill(value)
    page.keyboard.press("Enter")
    expect(page.locator(".saving")).to_have_text("Saved")


def _add_and_change_a_row(
    chance: random.Random, app: Running, page: Page, root: str, number: int
) -> int:
    """Add a row above the chosen one; reach a cell of it by keyboard, and change
    it: how many cells of added rows were changed."""
    add = page.get_by_role("button", name="Add a row above")
    if not add.count():
        return 0
    add.first.click()
    fields = page.locator(f"{root} tr.added.editing .edit")
    expect(fields.first).to_be_focused()
    texts = [f"row {number}.{at}" for at in range(fields.count())]
    for at, value in enumerate(texts):
        fields.nth(at).fill(value)
    page.keyboard.press("Enter")
    expect(page.locator(".saving")).to_have_text("Saved")
    made = page.locator(f"{root} tr.added")
    expect(made).to_have_count(1)
    assert _settled(page, root)["chosen"][2], (number, "the added row is not chosen")

    cell = made.locator("td[data-column]").nth(chance.randrange(len(texts)))
    said = cell.evaluate(_SHOWN)
    cell.click()
    assert _settled(page, root)["text"] == said
    cell.focus()
    # Across the row by the arrows and back, and out of it and in again.
    for there, back in [("ArrowRight", "ArrowLeft"), ("ArrowUp", "ArrowDown")]:
        page.keyboard.press(there)
        page.wait_for_timeout(30)
        at = _settled(page, root)
        assert at["focus"] == at["chosen"], (number, there, at)
        if at["text"] == said:
            continue
        page.keyboard.press(back)
        page.wait_for_timeout(30)
        at = _settled(page, root)
        assert at["focus"] == at["chosen"], (number, back, at)
        # A cell that runs through the added row is left by its own column.
        if at["text"] != said:
            cell.click()
            cell.focus()
    value = f"anew {number}"
    _type(page, root, value)
    (entry,) = [
        one
        for one in _kept(app, "written")
        if one.get("row_added", {}).get("element") == f"p{number}-0"
    ]
    wanted = [value if text == said else text for text in texts]
    assert [text for text in entry["now"] if text] == wanted, (number, said)
    return 1


@pytest.mark.parametrize("view", ["side", "one"])
def test_the_place_sent_is_the_place_that_is_marked(
    open_tab: Open, tmp_path: Path, view: str
) -> None:
    samples, tables = _tables(tmp_path / "samples", range(1, 11))
    tab = open_tab()
    answers: list[int] = []

    def answered(response: Response) -> None:
        if response.request.method == "PUT":
            answers.append(response.status)

    changed = added_changed = 0
    with running(samples=samples, folder=tmp_path / "kept") as app:
        page = _open(tab, app, "written", f"&view={view}&at=1.1")
        page.on("response", answered)
        chance = random.Random(len(view))  # noqa: S311
        for number, table in enumerate(tables, 1):
            if view == "one":
                # One mark on each page, so the next one is on the next page.
                if number > 1:
                    page.keyboard.press("j")
                root = ".stage"
                expect(page.locator(".stage header .where")).to_contain_text(
                    f"page {number}"
                )
            else:
                root = f'.texts .part[data-page="{number}"]'
                page.locator(f'.strip button[data-page="{number}"]').click()
            expect(page.locator(f"{root} table.grid")).to_be_visible()
            # What a cell says once it is changed, and the place it was.
            put: dict[str, tuple[int, int]] = {}
            for step in range(7):
                how, pressed = _moves(chance, page, root)
                at = _settled(page, root)
                said = (view, number, step, how, at)
                assert isinstance(at["chosen"], list), said
                if how == "key":
                    assert at["focus"] == at["chosen"], said
                else:
                    # The cell that was pressed is the one that is chosen.
                    assert at["text"] == pressed, said
                row, column, added = cast("list[Any]", at["chosen"])
                if added or column > table["columns"]:
                    continue
                # Where it is, is told by what it says; only a place that nothing
                # was read for has to be taken from the page.
                place = put.get(at["text"]) or _read_at(table, at["text"])
                if place is None:
                    assert at["text"] == "", said
                    place = row, column
                    # A cell is named by where it starts.
                    assert _covering(table, row, column) == place, said
                page.keyboard.press("e")
                expect(page.locator(f"{root} .edit")).to_be_focused()
                assert _settled(page, root)["field"] == at["chosen"], said
                value = f"new {number}.{step}"
                page.locator(f"{root} .edit").fill(value)
                page.keyboard.press("Enter")
                expect(page.locator(".saving")).to_have_text("Saved")
                entry = next(
                    one for one in _kept(app, "written") if one.get("now") == value
                )
                assert entry["place"] == {
                    "element": f"p{number}-0",
                    "block": 1,
                    "row": place[0],
                    "column": place[1],
                }, said
                assert entry["read"] == _text(table, *place), said
                put[value] = place
                after = _settled(page, root)
                assert after["chosen"] == at["chosen"], said
                assert after["text"] == value, said
                changed += 1
            added_changed += _add_and_change_a_row(chance, app, page, root, number)
    assert changed > 30
    assert added_changed > 5
    assert set(answers) == {200}
    _clean(tab)


# --- Nothing typed is lost without a word ---


def _refuse(folder: Path) -> None:
    folder.chmod(stat.S_IRUSR | stat.S_IXUSR)


def _allow(folder: Path) -> None:
    folder.chmod(stat.S_IRWXU)


def _leaving_asks(page: Page) -> bool:
    return page.evaluate(
        "() => !window.dispatchEvent(new Event('beforeunload', { cancelable: true }))"
    )


@pytest.mark.parametrize("way", ["documents", "back while typing"])
def test_what_could_not_be_saved_outlives_the_view(
    open_tab: Open, tmp_path: Path, way: str
) -> None:
    folder = tmp_path / "kept"
    folder.mkdir()
    tab = open_tab()
    page = tab.page
    with running(folder=folder) as app:
        page.goto(f"{app.origin}/#token={TOKEN}")
        expect(page.locator(".issues")).to_be_visible()
        page.get_by_role("link", name=re.compile("statement", re.I)).click()
        expect(page.locator(".part").first).to_be_attached()
        to_next_mark(page)
        page.keyboard.press("e")
        _field(page).fill("118.60")
        _refuse(folder)
        try:
            if way == "documents":
                page.keyboard.press("Enter")
                expect(page.locator(".unsaved")).to_contain_text("not saved")
                # Nothing is said to be kept that is not.
                expect(page.locator(".dock .done")).to_contain_text("not saved yet")
                expect(page.locator("body")).not_to_contain_text(_KEPT)
                page.get_by_role("link", name="Documents").click()
            else:
                page.go_back()
            alert = page.get_by_role("alert")
            expect(alert).to_contain_text("are not saved yet")
            assert _leaving_asks(page)
        finally:
            _allow(folder)
        open_unsaved(page)
        cell = page.locator('.part tr[data-row="10"] td[data-column="3"]').first
        expect(cell.locator(".now")).to_have_text("118.60")
        expect(page.locator(".saving")).to_have_text("Saved")
        assert [one["now"] for one in _kept(app)] == ["118.60"]
        assert not _leaving_asks(page)
    _only_refused(tab)


def _compose(field: Locator, key: str, safari: bool = False) -> None:
    """A key as it comes while an input method puts a character together; Safari
    gives the Enter that ends it as any other but for its code."""
    field.evaluate(
        """(node, [key, safari]) => node.dispatchEvent(new KeyboardEvent('keydown', {
             key, keyCode: safari ? 229 : 0, isComposing: !safari,
             bubbles: true, cancelable: true }))""",
        [key, safari],
    )


@pytest.mark.parametrize("view", ["side", "one"])
def test_a_key_of_an_input_method_neither_saves_nor_leaves(
    statement: tuple[Page, Running, Tab], view: str
) -> None:
    page, app, _ = statement
    if view == "one":
        page.goto(f"{app.origin}/#doc=statement&view=one")
        expect(page.locator(".stage header")).to_be_visible()
    else:
        to_next_mark(page)
    page.keyboard.press("e")
    _field(page).fill("half")
    for key, safari in [
        ("Enter", False),
        ("Enter", True),
        ("Escape", False),
        ("Escape", True),
        (" ", False),
        ("Home", False),
        ("ArrowDown", False),
    ]:
        _compose(_field(page), key, safari)
        page.wait_for_timeout(50)
        expect(_field(page)).to_have_value("half")
        expect(_field(page)).to_be_focused()
    assert _kept(app) == []


def test_no_key_takes_what_is_typed_once_the_page_was_looked_at(
    statement: tuple[Page, Running, Tab],
) -> None:
    page, app, _ = statement
    to_next_mark(page)
    page.keyboard.press("e")
    _field(page).fill("111.11")
    page.keyboard.press("Enter")
    expect(page.locator(".saving")).to_have_text("Saved")
    look = page.locator(".pages .boxes g.chosen rect.hit")

    def typed_and_looked() -> None:
        page.locator('.part tr[data-row="10"] td[data-column="3"]').first.click()
        page.keyboard.press("e")
        _field(page).fill("118.60")
        look.click()
        expect(_field(page)).not_to_be_focused()

    typed_and_looked()
    for key in ["a", "u", "Shift+U"]:
        page.keyboard.press(key)
        page.wait_for_timeout(150)
        expect(_field(page)).to_have_value("118.60")
    assert [one.get("now") for one in _kept(app)] == ["111.11"]
    page.keyboard.press("e")
    expect(_field(page)).to_be_focused()
    expect(_field(page)).to_have_value("118.60")

    # Escape does what its button says: the place is left as it was.
    look.click()
    page.keyboard.press("Escape")
    expect(_field(page)).to_have_count(0)
    page.wait_for_timeout(150)
    assert [one.get("now") for one in _kept(app)] == ["111.11"]

    # And Enter does what its button says: what is typed is kept.
    typed_and_looked()
    page.keyboard.press("Enter")
    expect(page.locator(".saving")).to_have_text("Saved")
    assert [one.get("now") for one in _kept(app)] == ["118.60"]


def test_two_windows_keep_both_and_undo_takes_back_only_its_own(
    open_tab: Open, tmp_path: Path
) -> None:
    one_tab, two_tab = open_tab(), open_tab()
    with running(folder=tmp_path) as app:
        one, two = _open(one_tab, app), _open(two_tab, app)
        for window, part, name, text in [
            (one, 1, "New row", "added in the first"),
            (two, 2, "Missing row", "added in the second"),
        ]:
            if window is one:
                one.locator(
                    f'.texts .part[data-page="{part}"] tr[data-row="4"] td'
                ).nth(1).click()
                one.get_by_role("button", name="Add a row above").click()
            else:
                to_next_mark(two)
                to_next_mark(two)
                two.get_by_role("button", name="Add the missing row").click()
            window.get_by_role("textbox", name=f"{name}, Details").fill(text)
            window.keyboard.press("Enter")
            window.wait_for_timeout(200)
        expect(two.get_by_role("alert")).to_contain_text("another window")
        two.get_by_role("button", name="Keep both").click()
        expect(two.locator(".saving")).to_have_text("Saved")
        note = two.get_by_role("alert")
        expect(note).to_contain_text(
            "Your change was kept, with what the other window saved."
        )
        two.get_by_role("button", name="Close").click()
        expect(note).to_have_count(0)
        texts = [one_["now"][1] for one_ in _kept(app)]
        assert texts == ["added in the first", "added in the second"]

        two.keyboard.press("u")
        expect(two.locator(".saving")).to_have_text("Saved")
        two.wait_for_timeout(200)
        assert [one_["now"][1] for one_ in _kept(app)] == ["added in the first"]
    _only_refused(one_tab)
    _only_refused(two_tab)


def test_a_clash_is_said_with_its_place(open_tab: Open, tmp_path: Path) -> None:
    one_tab, two_tab = open_tab(), open_tab()
    with running(folder=tmp_path) as app:
        one, two = _open(one_tab, app), _open(two_tab, app)
        for window, value in [(one, "111.11"), (two, "222.22")]:
            to_next_mark(window)
            window.keyboard.press("e")
            _field(window).fill(value)
            window.keyboard.press("Enter")
            window.wait_for_timeout(200)
        two.get_by_role("button", name="Keep both").click()
        note = two.get_by_role("alert")
        expect(note).to_contain_text("Page 1, row 10, column 3: yours was 222.22")
        assert [one_["now"] for one_ in _kept(app)] == ["111.11"]


def test_an_answer_lost_on_its_way_is_not_taken_for_another_window(
    statement: tuple[Page, Running, Tab],
) -> None:
    page, app, _ = statement

    def lose(route: Any) -> None:
        if route.request.method != "PUT":
            route.continue_()
            return
        route.fetch()
        route.abort()
        page.unroute("**/corrections", lose)

    page.route("**/corrections", lose)
    to_next_mark(page)
    page.keyboard.press("e")
    _field(page).fill("118.60")
    page.keyboard.press("Enter")
    # The app answers, so the save is tried again by itself, and found done.
    expect(page.locator(".saving")).to_have_text("Saved")
    expect(page.get_by_role("alert")).to_have_count(0)
    assert [one["now"] for one in _kept(app)] == ["118.60"]


def test_what_could_not_be_loaded_is_said_and_loaded_again(
    open_tab: Open, tmp_path: Path
) -> None:
    first, second = open_tab(), open_tab()
    with running(folder=tmp_path) as app:
        page = _open(first, app)
        to_next_mark(page)
        page.keyboard.press("e")
        _field(page).fill("118.60")
        page.keyboard.press("Enter")
        expect(page.locator(".saving")).to_have_text("Saved")

        other = second.page
        other.route(
            "**/corrections",
            lambda route: route.fulfill(status=500, json={"error": "No disk."}),
        )
        _open(second, app)
        alert = other.get_by_role("alert")
        expect(alert).to_contain_text("could not be loaded")
        expect(alert).not_to_contain_text("is not saved")
        other.unroute("**/corrections")
        alert.get_by_role("button", name="Try again").click()
        cell = other.locator('.part tr[data-row="10"] td[data-column="3"]').first
        expect(cell.locator(".now")).to_have_text("118.60")


@pytest.mark.parametrize("view", ["side", "one"])
def test_the_focus_stays_in_sight_after_undo_and_redo(
    statement: tuple[Page, Running, Tab], view: str
) -> None:
    page, app, _ = statement
    if view == "one":
        page.goto(f"{app.origin}/#doc=statement&view=one")
        expect(page.locator(".stage header")).to_be_visible()
    else:
        to_next_mark(page)
    page.keyboard.press("e")
    _field(page).fill("118.60")
    page.keyboard.press("Enter")
    expect(page.locator(".saving")).to_have_text("Saved")
    nowhere = "() => document.activeElement === document.body"
    for key in ["u", "Shift+U"]:
        page.keyboard.press(key)
        page.wait_for_timeout(200)
        assert page.evaluate(nowhere) is False, (view, key)
    page.get_by_role("button", name=re.compile("^Undo")).first.focus()
    page.keyboard.press("Enter")
    page.wait_for_timeout(200)
    assert page.evaluate(nowhere) is False, view


# --- No more than is true ---


def _says_unchecked(node: Locator) -> None:
    expect(node).to_contain_text("Changed by you")
    expect(node).to_contain_text(_SINCE)


def test_a_changed_figure_is_said_not_checked_everywhere_it_is_named(
    statement: tuple[Page, Running, Tab],
) -> None:
    page, app, _ = statement
    to_next_mark(page)
    page.keyboard.press("e")
    expect(_field(page)).to_have_accessible_name(
        re.compile("What the page says, row 10, ")
    )
    _field(page).fill("99.35")
    page.keyboard.press("Enter")
    expect(page.locator(".dock .done")).to_contain_text(_KEPT)
    expect(page.locator(".announcer")).to_have_text(_KEPT)

    # Gone, and come back to.
    to_next_mark(page)
    page.keyboard.press("k")
    _says_unchecked(page.locator(".dock"))
    expect(page.locator(".announcer")).to_contain_text(_SINCE)
    cell = page.locator('.part tr[data-row="10"] td[data-column="3"]').first
    expect(cell).to_contain_text(f"Changed by you. {_SINCE} Read as 178.60")
    expect(cell).to_contain_text(", now 99.35")
    part = page.locator('.part[data-page="1"][aria-current="true"]')
    expect(part).to_have_accessible_name(
        re.compile("changed by you, not checked since you changed it")
    )
    page.locator(".masthead .status").click()
    panel = page.locator(".found-panel")
    _says_unchecked(panel.locator('.found-item[aria-current="true"]'))
    expect(panel.locator(".unchecked")).to_contain_text("what you changed")
    panel.get_by_role("button", name="Close").click()

    page.goto(f"{app.origin}/#doc=statement&view=one&at=1.1")
    _says_unchecked(page.locator(".stage header"))
    _says_unchecked(page.locator('.contents [aria-current="step"]'))
    expect(page.locator(".stage .unchecked")).to_contain_text("what you changed")


def test_no_problem_found_does_not_stand_after_a_change(
    open_tab: Open, tmp_path: Path
) -> None:
    """The table is checked again on what was put, and even so the app does not
    say of a document that a person changed that no problem was found."""
    tab = open_tab()
    page = tab.page
    with running(folder=tmp_path) as app:
        _open(tab, app, "invoice")
        expect(page.locator(".masthead .status")).to_contain_text("No problem found")
        page.locator('.texts tr[data-row="2"] td').last.click()
        page.keyboard.press("e")
        _field(page).fill("999,999.00")
        page.keyboard.press("Enter")
        expect(page.locator(".saving")).to_have_text("Saved")
        expect(page.locator(".dock")).to_contain_text(
            "Changed by you. Its table was checked again."
        )
        page.keyboard.press("Escape")
        for view in ["", "&view=one"]:
            page.goto(f"{app.origin}/#doc=invoice{view}")
            page.reload()
            expect(page.locator(".app")).to_contain_text(
                re.compile("could not be judged|Checked again")
            )
            expect(page.locator("body")).not_to_contain_text("No problem found")
        page.goto(f"{app.origin}/#")
        entry = page.locator(".issues li").filter(has_text=re.compile("invoice", re.I))
        expect(entry).to_contain_text("Changed by you")
        expect(entry).not_to_contain_text("No problem found")
    _clean(tab)


def test_a_missing_row_is_answered_by_a_row_and_not_by_a_word_changed(
    statement: tuple[Page, Running, Tab],
) -> None:
    page, _, _ = statement
    to_next_mark(page)
    to_next_mark(page)
    expect(page.locator(".dock .walk .at")).to_have_text("2 of 4")
    status = page.locator(".masthead .status .long")
    before = status.inner_text()
    page.locator('.part[data-page="2"] tr[data-row="7"] td[data-column="2"]').click()
    page.get_by_role("button", name="Change it").click()
    _field(page).fill("other words")
    page.keyboard.press("Enter")
    expect(page.locator(".saving")).to_have_text("Saved")
    expect(status).to_have_text(before)
    expect(page.get_by_role("button", name="Add the missing row")).to_be_visible()


def test_a_row_taken_back_is_not_offered_to_be_taken_out(
    statement: tuple[Page, Running, Tab],
) -> None:
    page, _, _ = statement
    to_next_mark(page)
    page.get_by_role("button", name="Add a row above").click()
    page.get_by_role("textbox", name="New row, Details").fill("X")
    page.keyboard.press("Enter")
    expect(page.get_by_role("button", name="Take the row out")).to_be_visible()
    page.keyboard.press("u")
    expect(page.locator(".texts tr.added")).to_have_count(0)
    expect(page.get_by_role("button", name="Take the row out")).to_have_count(0)


def test_a_row_added_inside_a_spanning_cell_leaves_each_cell_its_name(
    open_tab: Open, tmp_path: Path
) -> None:
    cells: list[dict[str, Any]] = [
        {"row": 1, "column": 1, "text": "Group", "header": True},
        {"row": 1, "column": 2, "text": "Item", "header": True},
        {"row": 2, "column": 1, "text": "Housing", "row_span": 3},
        {"row": 2, "column": 2, "text": "a"},
        {"row": 3, "column": 2, "text": "b"},
        {"row": 4, "column": 2, "text": "c"},
        {"row": 5, "column": 1, "text": "Food"},
        {"row": 5, "column": 2, "text": "d"},
    ]
    element = {
        "id": "p1-0",
        "type": "table",
        "label": "table",
        "box": [0.1, 0.1, 0.9, 0.5],
        "status": "succeeded",
        "blocks": [
            {
                "kind": "table",
                "table": {"rows": 5, "columns": 2, "header_rows": 1, "cells": cells},
            }
        ],
    }
    samples = recording(tmp_path / "samples", [([element, paragraph("p1-1", 8)], [])])
    tab = open_tab()
    with running(samples=samples, folder=tmp_path / "kept") as app:
        page = _open(tab, app, "written")
        page.locator('.part td[data-row="3"][data-column="2"]').click()
        page.get_by_role("button", name="Add a row above").click()
        page.get_by_role("textbox", name="New row, Item").fill("new")
        page.keyboard.press("Enter")
        food = page.locator('.part td[data-row="5"][data-column="1"]')
        food.click()
        page.keyboard.press("e")
        _field(page).fill("Foods")
        page.keyboard.press("Enter")
        expect(page.locator(".saving")).to_have_text("Saved")
        expect(food).to_be_focused()
        assert [one.get("place") for one in _kept(app, "written")][-1] == {
            "element": "p1-0",
            "block": 1,
            "row": 5,
            "column": 1,
        }
    _clean(tab)


def test_a_mark_that_arrives_late_does_not_move_what_is_being_typed(
    open_tab: Open, tmp_path: Path
) -> None:
    tab = open_tab()
    # The second page's text is slow to come.
    tab.page.add_init_script(
        "(() => { const real = window.fetch; window.fetch = async (...asked) => {"
        " const found = await real(...asked);"
        r" if (/pages\/2$/.test(String(asked[0]?.url ?? asked[0])))"
        " await new Promise((done) => setTimeout(done, 2000));"
        " return found; }; })()"
    )
    with running(folder=tmp_path) as app:
        page = _open(tab, app)
        to_next_mark(page)
        # On to the second mark, and typing before it is there.
        page.keyboard.press("j")
        page.keyboard.press("e")
        expect(_field(page)).to_be_focused()
        _field(page).fill("118.60")
        # Past the time at which the second page's text is there.
        page.wait_for_timeout(2500)
        expect(page.locator(".dock .walk .at")).to_have_text("1 of 4")
        expect(_field(page)).to_be_focused()
        expect(page.locator('.part td[aria-current="true"] .edit')).to_have_value(
            "118.60"
        )
        assert _kept(app) == []
    _clean(tab)


def test_an_added_row_is_reached_and_changed_by_keyboard(
    statement: tuple[Page, Running, Tab],
) -> None:
    page, app, _ = statement
    to_next_mark(page)
    to_next_mark(page)
    page.get_by_role("button", name="Add the missing row").click()
    for name, value in [("Details", "Paper bags"), ("Paid out", "96.53")]:
        page.get_by_role("textbox", name=f"Missing row, {name}").fill(value)
    page.keyboard.press("Enter")
    expect(page.locator(".saving")).to_have_text("Saved")

    part = '.texts .part[data-page="2"]'
    page.locator(f'{part} tr[data-row="7"] td[data-column="3"]').click()
    page.keyboard.press("ArrowUp")
    focused = page.locator("tr.added td:focus")
    expect(focused).to_have_attribute("data-column", "3")
    # It is the one cell of its table that Tab comes to.
    expect(page.locator(f'{part} [tabindex="0"]:is(td, th)')).to_have_count(1)
    expect(focused).to_have_attribute("tabindex", "0")
    page.keyboard.press("e")
    expect(_field(page)).to_have_value("96.53")
    _field(page).fill("96.35")
    page.keyboard.press("Enter")
    expect(page.locator(".saving")).to_have_text("Saved")
    assert _kept(app)[0]["now"][2] == "96.35"

    page.locator(f"{part} tr.added td[data-column='3']").focus()
    page.keyboard.press("ArrowDown")
    expect(page.locator(f'{part} tr[data-row="7"] td:focus')).to_have_count(1)


def test_what_was_thrown_away_is_not_said_to_be_kept(
    open_tab: Open, tmp_path: Path
) -> None:
    one_tab, two_tab = open_tab(), open_tab()
    with running(folder=tmp_path) as app:
        one, two = _open(one_tab, app), _open(two_tab, app)
        for window, value in [(one, "111.11"), (two, "222.22")]:
            to_next_mark(window)
            window.keyboard.press("e")
            _field(window).fill(value)
            window.keyboard.press("Enter")
            window.wait_for_timeout(200)
        two.get_by_role("button", name="Use what the other window saved").click()
        expect(two.get_by_role("alert")).to_contain_text(
            "What the other window saved was kept, and what you had changed here "
            "was not."
        )
        expect(two.locator("body")).not_to_contain_text(_KEPT)
        assert [each["now"] for each in _kept(app)] == ["111.11"]
    _only_refused(one_tab)
    _only_refused(two_tab)


def test_the_note_of_a_clash_stays_until_it_is_closed(
    open_tab: Open, tmp_path: Path
) -> None:
    one_tab, two_tab = open_tab(), open_tab()
    with running(folder=tmp_path) as app:
        one, two = _open(one_tab, app), _open(two_tab, app)
        for window, value in [(one, "111.11"), (two, "222.22")]:
            to_next_mark(window)
            window.keyboard.press("e")
            _field(window).fill(value)
            window.keyboard.press("Enter")
            window.wait_for_timeout(200)
        two.get_by_role("button", name="Keep both").click()
        note = two.get_by_role("alert")
        expect(note).to_contain_text("yours was 222.22")
        assert _leaving_asks(two), "what was not kept is named nowhere else"
        for _ in range(2):
            two.get_by_role("link", name="Documents").click()
            expect(two.locator(".issues").first).to_be_visible()
            two.go_back()
            expect(note).to_contain_text("yours was 222.22")
        two.get_by_role("button", name="Close").click()
        expect(note).to_have_count(0)
        assert not _leaving_asks(two)
    _only_refused(one_tab)
    _only_refused(two_tab)


def test_after_a_lost_answer_the_file_is_asked_before_saved_is_said(
    statement: tuple[Page, Running, Tab],
) -> None:
    page, app, _ = statement
    silent = [True]

    def lose(route: Any) -> None:
        if not silent:
            route.continue_()
            return
        if route.request.method == "PUT":
            route.fetch()
        route.abort()

    to_next_mark(page)
    page.keyboard.press("e")
    _field(page).fill("118.60")
    page.route("**/corrections", lose)
    page.keyboard.press("Enter")
    expect(page.locator(".unsaved")).to_contain_text("not saved")
    assert [one["now"] for one in _kept(app)] == ["118.60"]

    page.keyboard.press("u")
    # What stands here is what stood before, and the file holds the change.
    page.wait_for_timeout(300)
    expect(page.locator(".saving")).not_to_have_text("Saved")
    assert _leaving_asks(page)
    silent.clear()
    page.get_by_role("button", name="Try again").click()
    expect(page.locator(".saving")).to_have_text("Saved")
    assert _kept(app) == []


def test_redo_has_a_button(statement: tuple[Page, Running, Tab]) -> None:
    page, app, _ = statement
    to_next_mark(page)
    page.keyboard.press("e")
    _field(page).fill("118.60")
    page.keyboard.press("Enter")
    page.get_by_role("button", name="Undo").click()
    expect(page.locator(".saving")).to_have_text("Saved")
    assert _kept(app) == []
    page.get_by_role("button", name="Redo").click()
    expect(page.locator(".saving")).to_have_text("Saved")
    assert [one["now"] for one in _kept(app)] == ["118.60"]


def test_the_list_says_nothing_of_checks_while_a_change_is_on_its_way(
    open_tab: Open, tmp_path: Path
) -> None:
    tab = open_tab()
    held: list[Any] = []
    lists: list[Any] = []
    holding: list[bool] = []

    def hold_save(route: Any) -> None:
        if route.request.method == "PUT":
            held.append(route)
        else:
            route.continue_()

    def hold_list(route: Any) -> None:
        if holding:
            lists.append(route)
        else:
            route.continue_()

    with running(folder=tmp_path) as app:
        page = _open(tab, app, "invoice")
        page.route("**/corrections", hold_save)
        page.route("**/api/documents", hold_list)
        page.locator(".texts td[data-column]").last.click()
        page.keyboard.press("e")
        _field(page).fill("999,999.00")
        page.keyboard.press("Enter")
        page.get_by_role("link", name="Documents").click()
        entry = page.locator(".issues li").filter(has_text=re.compile("invoice", re.I))
        expect(entry).to_contain_text("Changes not saved yet")
        expect(entry).not_to_contain_text("No problem found")

        # Saved, and the list not yet asked anew.
        holding.append(True)
        held.pop().continue_()
        expect(page.locator(".home > .saving, .home > .unsaved")).to_have_count(0)
        expect(entry).not_to_contain_text("No problem found")
        holding.clear()
        while lists:
            lists.pop().continue_()
        expect(entry).to_contain_text("Changed by you")
        expect(entry).not_to_contain_text("No problem found")
    _clean(tab)


@pytest.mark.parametrize("what", ["text", "cell"])
def test_the_field_stays_the_same_while_it_is_typed_in(
    open_tab: Open, tmp_path: Path, what: str
) -> None:
    table = {
        "rows": 2,
        "columns": 1,
        "header_rows": 1,
        "cells": [
            {"row": 1, "column": 1, "text": "Note", "header": True},
            {"row": 2, "column": 1, "text": "first\nsecond"},
        ],
    }
    element = (
        paragraph(
            "p1-0", 1, blocks=[{"kind": "text", "runs": [{"text": "first\nsecond"}]}]
        )
        if what == "text"
        else {
            "id": "p1-0",
            "type": "table",
            "label": "table",
            "box": [0.1, 0.1, 0.9, 0.9],
            "status": "succeeded",
            "blocks": [{"kind": "table", "table": table}],
        }
    )
    samples = recording(tmp_path / "samples", [([element, paragraph("p1-1", 8)], [])])
    tab = open_tab()
    with running(samples=samples, folder=tmp_path / "kept") as app:
        page = _open(tab, app, "written")
        part = page.locator('.texts .part[data-page="1"]')
        other = part.filter(has_text="Words of p1-1.")
        if what == "text":
            part.first.click()
        else:
            part.locator('tr[data-row="2"] td').click()
        page.keyboard.press("e")
        field = page.locator("textarea.edit")
        expect(field).to_be_focused()
        field.fill("first second")
        # What is drawn again while it is typed in leaves it as it is.
        other.hover()
        page.wait_for_timeout(200)
        expect(field).to_be_focused()
        page.keyboard.press("End")
        page.keyboard.type(" third")
        page.keyboard.press("Enter")
        expect(page.locator(".saving")).to_have_text("Saved")
        assert _kept(app, "written")[0]["now"] == "first second third"
    _clean(tab)


def test_an_open_total_says_it_is_from_before_the_change(
    open_tab: Open, tmp_path: Path
) -> None:
    tab = open_tab()
    with running(folder=tmp_path) as app:
        page = _open(tab, app, "delivery")
        to_next_mark(page)
        before = "Worked out before your change"
        expect(page.locator(".dock")).not_to_contain_text(before)
        page.locator('.texts tr[data-row="4"] td[data-column="4"]').click()
        page.keyboard.press("e")
        _field(page).fill("48")
        page.keyboard.press("Enter")
        expect(page.locator(".saving")).to_have_text("Saved")
        page.keyboard.press("Escape")
        to_next_mark(page)
        expect(page.locator(".dock h2")).to_contain_text("add up")
        expect(page.locator(".dock")).to_contain_text(before)
    _clean(tab)


def test_a_row_is_added_above_a_cell_that_begins_above_what_is_shown(
    open_tab: Open, tmp_path: Path
) -> None:
    cells = [
        {"row": 1, "column": 1, "text": "Group", "header": True},
        {"row": 1, "column": 2, "text": "Item", "header": True},
        {"row": 2, "column": 1, "text": "Housing", "row_span": 14},
        *({"row": row, "column": 2, "text": f"item {row}"} for row in range(2, 16)),
    ]
    element = {
        "id": "p1-0",
        "type": "table",
        "label": "table",
        "box": [0.1, 0.1, 0.9, 0.9],
        "status": "succeeded",
        "blocks": [
            {
                "kind": "table",
                "table": {"rows": 15, "columns": 2, "header_rows": 1, "cells": cells},
            }
        ],
    }
    mark = finding("f0", "doubtful", element="p1-0", block=1, rows=[13], columns=[2])
    samples = recording(tmp_path / "samples", [([element], [mark])])
    tab = open_tab()
    with running(samples=samples, folder=tmp_path / "kept") as app:
        page = _open(tab, app, "written", "&view=one")
        rows = page.locator(".stage tbody tr[data-row]")
        expect(rows.first).to_be_visible()
        first = int(rows.first.get_attribute("data-row") or "0")
        assert first > 2, "the cell begins above what is shown"
        page.locator(".stage td", has_text="Housing").click()
        page.get_by_role("button", name="Add a row above").click()
        page.get_by_role("textbox", name="New row, Item").fill("added")
        page.keyboard.press("Enter")
        expect(page.locator(".saving")).to_have_text("Saved")
        assert _kept(app, "written")[0]["row_added"]["before"] == first
        expect(page.locator(".stage tr.added")).to_contain_text("added")
    _clean(tab)


_WRONG = "| Item | Amount |\n|---|---|\n| a | 10.00 |\n| b | 20.00 |\n| Total | 35.00 |"


def test_after_a_change_what_did_not_run_again_is_named(
    open_tab: Open, tmp_path: Path
) -> None:
    # Two tables with a wrong total each, of a result in which a check that the
    # app does not run again on a change had looked.
    table = {"type": "table", "text": _WRONG, "text_format": "markdown"}
    pages = plain_pages(1)
    result = json.loads(result_of(pages, [element(1, **table), element(2, **table)]))
    result |= {
        "schema_version": "1.1.0",
        "checks": [{"id": "lost_column", "state": "done"}],
    }
    (tmp_path / "two.pdf").write_bytes(pages)
    (tmp_path / "two.json").write_text(json.dumps(result))
    said = "The check for a lost column did not run again on what you changed."
    tab = open_tab()
    opened = (tmp_path / "two.pdf", tmp_path / "two.json")
    with running(opened=opened, folder=tmp_path / "kept") as app:
        page = _open(tab, app, "opened")
        to_next_mark(page)
        page.keyboard.press("e")
        field = page.locator(".edit:visible")
        expect(field).to_have_value("35.00")
        field.fill("30.00")
        page.keyboard.press("Enter")
        expect(page.locator(".dock .done")).to_contain_text("checked again")

        # Beside the other mark, which is still there.
        to_next_mark(page)
        dock = page.locator(".dock")
        expect(dock).to_contain_text(said)
        expect(dock).not_to_contain_text("Not everything was checked")
        page.locator(".masthead .status").click()
        panel = page.locator(".found-panel")
        expect(panel.locator(".unchecked li")).to_have_text([said])
        panel.get_by_role("button", name="Close").click()
        expect(page.locator("body")).not_to_contain_text("what you changed was not")
        expect(page.locator("body")).not_to_contain_text("checked: what you changed")
    assert tab.errors == []
    assert tab.violations() == []


@pytest.mark.parametrize("width", [1440, 390])
def test_the_note_on_what_is_not_saved_has_its_place_from_the_start(
    open_tab: Open, browser_name: str, tmp_path: Path, width: int
) -> None:
    folder = tmp_path / "kept"
    folder.mkdir()
    tab = open_tab(width=width, height=844 if width == 390 else 900)
    page = tab.page
    held: list[Route] = []
    with running(folder=folder) as app:
        page.goto(f"{app.origin}/#token={TOKEN}")
        page.get_by_role("link", name=re.compile("statement", re.I)).click()
        expect(page.locator(".part").first).to_be_attached()
        to_next_mark(page)
        page.keyboard.press("e")
        _field(page).fill("118.60")
        _refuse(folder)
        try:
            page.keyboard.press("Enter")
            expect(page.locator(".unsaved")).to_contain_text("not saved")
            # The list and the engine's state are long in coming.
            late = re.compile(r".*/api/(documents|state)$")
            waiting = [True]
            page.route(
                late,
                lambda route: held.append(route) if waiting[0] else route.continue_(),
            )
            page.go_back()
            note = page.locator(".home > .unsaved")
            expect(note).to_contain_text("are not saved yet")
            link = note.get_by_role("link", name="Open it")
            typefaces_in(page)
            early = link.bounding_box()
            expect(page.locator(".issues")).to_have_count(0)
            waiting[0] = False
            for route in held:
                route.continue_()
            expect(page.locator(".issues").first).to_be_visible()
            expect(page.locator(".masthead .engine")).not_to_be_empty()
            typefaces_in(page)
            assert link.bounding_box() == early
            shoot(tab, screenshots(browser_name, f"note-{width}"))
        finally:
            _allow(folder)
    _only_refused(tab)
