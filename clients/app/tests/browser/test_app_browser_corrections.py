"""Corrections in a real browser (task 14.8): a cell, a text or a formula put
right in place, a lost row added, a finding left as read, taken back and made
again, and saved at once."""

import json
import re
import stat
from collections.abc import Generator
from pathlib import Path
from typing import Any

import pytest
from playwright.sync_api import Locator, Page, expect

from browser.conftest import Open, Tab
from marks_support import finding, paragraph, recording
from slm_ocr_app.shapes import CorrectionsFile
from slm_ocr_app.sources.recording import SAMPLES
from webapp_support import TOKEN, Running, running

_KEPT = "The change is kept. It was not checked."
# The lost row of the statement sample, on its second page, before row 7.
_LOST = ["18 Mar", "Paper bags, Wick Packaging", "96.35", "", "5,528.88"]


def _clean(tab: Tab) -> None:
    assert tab.errors == []
    assert tab.violations() == []


def _open(tab: Tab, app: Running, document: str = "statement", rest: str = "") -> Page:
    page = tab.page
    page.goto(f"{app.origin}/#token={TOKEN}&doc={document}{rest}")
    expect(page.locator(".app .masthead")).to_be_visible()
    expect(page.locator(".part").first).to_be_attached()
    return page


def _kept(app: Running, document: str = "statement") -> list[dict[str, Any]]:
    """The corrections as the app holds them, which are of the agreed shape."""
    answer = app.call(f"/api/documents/{document}/corrections")
    assert answer.status == 200
    CorrectionsFile.model_validate_json(answer.body, strict=True)
    return json.loads(answer.body)["corrections"]


def _results() -> dict[str, bytes]:
    """Every file of the samples, as it is."""
    return {
        path.relative_to(SAMPLES).as_posix(): path.read_bytes()
        for path in sorted(SAMPLES.rglob("*"))
        if path.is_file()
    }


@pytest.fixture
def statement(open_tab: Open, tmp_path: Path) -> Generator[tuple[Page, Running]]:
    tab = open_tab()
    before = _results()
    with running(folder=tmp_path) as app:
        yield _open(tab, app), app
    # The result is never written again, whatever was done.
    assert _results() == before
    _clean(tab)


def _field(page: Page) -> Locator:
    return page.get_by_role("textbox", name="What the page says")


def _digit(page: Page, pane: str = ".part") -> Locator:
    """The cell of the statement's misread figure."""
    return page.locator(f'{pane} tr[data-row="10"] td[data-column="3"]').first


def _assert_saved(page: Page, app: Running, *nows: str | list[str]) -> None:
    expect(page.locator(".saving")).to_have_text("Saved")
    assert [one.get("now") for one in _kept(app)] == list(nows)


def test_a_cell_is_corrected_with_a_key_typing_and_enter(
    statement: tuple[Page, Running],
) -> None:
    page, app = statement
    page.keyboard.press("j")
    expect(page.locator(".dock .walk .at")).to_have_text("1 of 4")
    page.keyboard.press("e")
    expect(_field(page)).to_be_focused()
    expect(_field(page)).to_have_value("178.60")
    _field(page).fill("118.60")
    page.keyboard.press("Enter")

    # The app waits, with what was read beside what was put.
    cell = _digit(page)
    expect(cell.locator(".was")).to_have_text("178.60")
    expect(cell.locator(".now")).to_have_text("118.60")
    expect(page.locator(".dock .done")).to_contain_text(_KEPT)
    expect(page.locator(".dock .walk .at")).to_have_text("1 of 4")
    _assert_saved(page, app, "118.60")
    (entry,) = _kept(app)
    assert entry["read"] == "178.60"
    page_one = json.loads(
        (SAMPLES / "statement" / "pages" / "1.json").read_text("utf-8")
    )
    (table,) = [one["element"] for one in page_one["findings"]]
    assert entry["place"] == {"element": table, "block": 1, "row": 10, "column": 3}
    # One more Enter leads to the next mark.
    page.keyboard.press("Enter")
    expect(page.locator(".dock .walk .at")).to_have_text("2 of 4")


def test_a_cell_is_corrected_with_a_click(statement: tuple[Page, Running]) -> None:
    page, app = statement
    _digit(page).click()
    page.get_by_role("button", name="Change it").click()
    _field(page).fill("118.60")
    _field(page).press("Enter")
    _assert_saved(page, app, "118.60")


def test_escape_leaves_it_as_it_was(statement: tuple[Page, Running]) -> None:
    page, app = statement
    page.keyboard.press("j")
    page.keyboard.press("e")
    _field(page).fill("1")
    page.keyboard.press("Escape")
    expect(_field(page)).to_have_count(0)
    expect(_digit(page)).to_be_focused()
    expect(_digit(page)).to_contain_text("178.60")
    assert _kept(app) == []


def test_what_is_typed_is_not_lost_by_looking_at_the_page(
    statement: tuple[Page, Running],
) -> None:
    page, app = statement
    page.keyboard.press("j")
    page.keyboard.press("e")
    _field(page).fill("118.60")
    # Looking at the page is part of typing.
    page.locator(".pages .boxes g.chosen rect.hit").click()
    expect(_field(page)).to_have_value("118.60")
    assert _kept(app) == []
    # Going elsewhere keeps it.
    page.locator('.part tr[data-row="3"] td[data-column="2"]').first.click()
    _assert_saved(page, app, "118.60")


def _fill_row(page: Page, texts: list[str]) -> None:
    heads = ["Date", "Details", "Paid out", "Paid in", "Balance"]
    for head, text in zip(heads, texts, strict=True):
        page.get_by_role("textbox", name=f"Missing row, {head}").first.fill(text)
    page.keyboard.press("Enter")


@pytest.mark.parametrize("view", ["", "&view=one"])
def test_the_lost_row_is_added_changed_and_taken_out(
    open_tab: Open, tmp_path: Path, view: str
) -> None:
    tab = open_tab()
    with running(folder=tmp_path) as app:
        page = _open(tab, app, rest=view)
        page.keyboard.press("j")
        if not view:
            page.keyboard.press("j")
        page.get_by_role("button", name="Add the missing row").click()
        _fill_row(page, _LOST)
        row = page.locator(f"{'.stage' if view else '.texts'} tr.added")
        expect(row).to_contain_text("Paper bags, Wick Packaging")
        _assert_saved(page, app, _LOST)
        assert _kept(app)[0]["row_added"]["before"] == 7

        row.locator("td").nth(1).click()
        page.keyboard.press("e")
        _field(page).fill("Paper bags")
        page.keyboard.press("Enter")
        expect(row).to_contain_text("Paper bags")
        expect(page.locator(".saving")).to_have_text("Saved")
        assert _kept(app)[0]["now"][1] == "Paper bags"

        page.get_by_role("button", name="Take the row out").click()
        expect(row).to_have_count(0)
        expect(page.locator(".saving")).to_have_text("Saved")
        assert _kept(app) == []
    _clean(tab)


def test_right_as_read_is_as_good_an_answer_and_goes_on(
    statement: tuple[Page, Running],
) -> None:
    page, app = statement
    page.keyboard.press("j")
    page.keyboard.press("a")
    expect(page.locator(".announcer")).to_contain_text("Kept as it was read.")
    expect(page.locator(".dock .walk .at")).to_have_text("2 of 4")
    expect(page.locator(".saving")).to_have_text("Saved")
    (entry,) = _kept(app)
    assert entry["looked_at"] is True
    page.keyboard.press("k")
    expect(page.locator(".dock")).to_contain_text("Left as read")


def test_changes_are_taken_back_and_made_again(
    statement: tuple[Page, Running],
) -> None:
    page, app = statement
    page.keyboard.press("j")
    page.keyboard.press("e")
    _field(page).fill("118.60")
    page.keyboard.press("Enter")
    _assert_saved(page, app, "118.60")
    page.keyboard.press("u")
    expect(_digit(page).locator(".was")).to_have_count(0)
    expect(page.locator(".saving")).to_have_text("Saved")
    assert _kept(app) == []
    page.keyboard.press("Shift+U")
    expect(_digit(page).locator(".now")).to_have_text("118.60")
    _assert_saved(page, app, "118.60")


def test_ending_the_app_right_after_a_change_loses_nothing(
    open_tab: Open, tmp_path: Path
) -> None:
    tab = open_tab()
    with running(folder=tmp_path) as app:
        page = _open(tab, app)
        page.keyboard.press("j")
        page.keyboard.press("e")
        _field(page).fill("118.60")
        page.keyboard.press("Enter")
        _assert_saved(page, app, "118.60")
    with running(folder=tmp_path) as app:
        page = _open(tab, app)
        expect(_digit(page).locator(".now")).to_have_text("118.60")
        expect(_digit(page).locator(".was")).to_have_text("178.60")


def test_a_folder_that_cannot_be_written_is_said_and_the_text_is_kept(
    open_tab: Open, tmp_path: Path
) -> None:
    folder = tmp_path / "kept"
    folder.mkdir()
    tab = open_tab()
    with running(folder=folder) as app:
        page = _open(tab, app)
        folder.chmod(stat.S_IRUSR | stat.S_IXUSR)
        try:
            page.keyboard.press("j")
            page.keyboard.press("e")
            _field(page).fill("118.60")
            page.keyboard.press("Enter")
            expect(page.get_by_role("alert")).to_contain_text("was not saved")
            expect(_digit(page).locator(".now")).to_have_text("118.60")
        finally:
            folder.chmod(stat.S_IRWXU)
        page.get_by_role("button", name="Try again").click()
        _assert_saved(page, app, "118.60")


def test_a_second_tab_is_told_and_neither_side_is_lost(
    open_tab: Open, tmp_path: Path
) -> None:
    first, second = open_tab(), open_tab()
    with running(folder=tmp_path) as app:
        one, two = _open(first, app), _open(second, app)
        one.keyboard.press("j")
        one.keyboard.press("e")
        _field(one).fill("118.60")
        one.keyboard.press("Enter")
        _assert_saved(one, app, "118.60")

        two.keyboard.press("j")
        two.keyboard.press("a")
        expect(two.get_by_role("alert")).to_contain_text("another window")
        assert [entry.get("now") for entry in _kept(app)] == ["118.60"]
        two.get_by_role("button", name="Keep both").click()
        expect(two.locator(".saving")).to_have_text("Saved")
        assert len(_kept(app)) == 2
        # Back to the mark on page 1, whose text is drawn again.
        two.keyboard.press("k")
        expect(_digit(two).locator(".now")).to_have_text("118.60")


def test_a_part_that_was_not_read_is_typed_and_shown_as_text(
    open_tab: Open, tmp_path: Path
) -> None:
    samples = recording(
        tmp_path / "samples",
        [
            (
                [paragraph("p1-0", 0, status="failed", error="Nothing.", blocks=[])],
                [finding("f0", "failed", element="p1-0")],
            )
        ],
    )
    # Markup, a formula's signs and a character that reorders what follows.
    typed = '<img src=x onerror="zq7"> $\\href{x}{y}$ abc\u202e321'
    tab = open_tab()
    with running(samples=samples, folder=tmp_path / "kept") as app:
        page = _open(tab, app, "written")
        page.keyboard.press("j")
        page.get_by_role("button", name="Type what it says").click()
        _field(page).fill(typed)
        _field(page).press("Enter")
        part = page.locator(".part").first
        expect(part).to_contain_text("<img src=x onerror=")
        expect(part).to_contain_text("RLO")
        expect(part.locator("img")).to_have_count(0)
        expect(page.locator(".saving")).to_have_text("Saved")
        (entry,) = _kept(app, "written")
        assert entry["now"] == typed
    _clean(tab)


def test_no_button_for_a_change_is_called_correct(
    statement: tuple[Page, Running],
) -> None:
    page, _ = statement
    page.keyboard.press("j")
    expect(page.get_by_role("button", name="Change it")).to_be_visible()
    expect(page.get_by_role("button", name="Right as read")).to_be_visible()
    expect(page.get_by_role("button", name=re.compile(r"^Correct"))).to_have_count(0)
