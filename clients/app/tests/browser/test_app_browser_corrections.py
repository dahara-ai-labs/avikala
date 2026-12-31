"""Corrections in a real browser (task 14.8): a cell, a text or a formula put
right in place, a lost row added, a finding left as read, taken back and made
again, and saved at once."""

import json
import re
import stat
from collections.abc import Generator
from importlib import resources
from pathlib import Path
from typing import Any

import pytest
from jsonschema import Draft202012Validator
from playwright.sync_api import Locator, Page, Route, expect

from avikala_app.shapes import CorrectionsFile
from avikala_app.sources.recording import SAMPLES
from browser.conftest import Open, Tab
from browser.viewer_support import (
    assert_no_finding_of_axe,
    screenshots,
    shoot,
    to_next_mark,
    typefaces_in,
)
from marks_support import finding, paragraph, recording, table
from opened_support import element, files, plain_pages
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
    # Each page's text comes by itself: the first is what most tests act on.
    expect(page.locator('.part[data-page="1"]').first).to_be_attached()
    typefaces_in(page)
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
    to_next_mark(page)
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
    to_next_mark(page)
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
    to_next_mark(page)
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
        to_next_mark(page)
        if not view:
            to_next_mark(page)
        page.get_by_role("button", name="Add the missing row").click()
        _fill_row(page, _LOST)
        row = page.locator(f"{'.stage' if view else '.texts'} tr.added")
        expect(row).to_contain_text("Paper bags, Wick Packaging")
        # The row's words wrap as those of the others: the table stays as wide as
        # what it is shown in.
        assert row.evaluate(
            "(line) => { const frame = line.closest('.frame');"
            " return frame.scrollWidth <= frame.clientWidth; }"
        )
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
    to_next_mark(page)
    page.keyboard.press("a")
    expect(page.locator(".announcer")).to_contain_text("Left as it was read.")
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
    to_next_mark(page)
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
        to_next_mark(page)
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
            to_next_mark(page)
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
        to_next_mark(one)
        one.keyboard.press("e")
        _field(one).fill("118.60")
        one.keyboard.press("Enter")
        _assert_saved(one, app, "118.60")

        to_next_mark(two)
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
        to_next_mark(page)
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
    to_next_mark(page)
    expect(page.get_by_role("button", name="Change it")).to_be_visible()
    expect(page.get_by_role("button", name="Right as read")).to_be_visible()
    expect(page.get_by_role("button", name=re.compile(r"^Correct"))).to_have_count(0)


def test_what_was_read_can_be_put_back(statement: tuple[Page, Running]) -> None:
    page, app = statement
    to_next_mark(page)
    page.keyboard.press("e")
    _field(page).fill("118.60")
    page.keyboard.press("Enter")
    _assert_saved(page, app, "118.60")
    page.get_by_role("button", name="Put back what was read").click()
    expect(_digit(page).locator(".was")).to_have_count(0)
    expect(page.locator(".saving")).to_have_text("Saved")
    assert _kept(app) == []


def test_a_row_is_added_above_any_row_more_quietly(
    statement: tuple[Page, Running],
) -> None:
    page, app = statement
    to_next_mark(page)
    page.get_by_role("button", name="Add a row above").click()
    page.get_by_role("textbox", name="New row, Details").fill("Bank charge")
    page.keyboard.press("Enter")
    expect(page.locator(".texts tr.added")).to_contain_text("Bank charge")
    expect(page.locator(".saving")).to_have_text("Saved")
    (entry,) = _kept(app)
    assert entry["row_added"]["before"] == 10
    assert entry["now"] == ["", "Bank charge", "", "", ""]
    # A row of nothing is no row.
    page.keyboard.press("u")
    page.keyboard.press("k")
    to_next_mark(page)
    page.get_by_role("button", name="Add a row above").click()
    page.keyboard.press("Enter")
    expect(page.locator(".texts tr.added")).to_have_count(0)
    assert _kept(app) == []


def test_a_cell_is_corrected_one_at_a_time(open_tab: Open, tmp_path: Path) -> None:
    tab = open_tab()
    with running(folder=tmp_path) as app:
        page = _open(tab, app, rest="&view=one")
        expect(page.locator(".stage h2")).to_have_text("Does not add up")
        page.keyboard.press("e")
        expect(_field(page)).to_be_focused()
        _field(page).fill("118.60")
        page.keyboard.press("Enter")
        expect(page.locator(".stage h2")).to_have_text("Changed by you")
        expect(_digit(page, ".stage").locator(".now")).to_have_text("118.60")
        expect(page.locator(".stage .done")).to_contain_text(_KEPT)
        _assert_saved(page, app, "118.60")
        page.keyboard.press("Enter")
        expect(page.locator(".stage .walk .at")).to_have_text("2 of 4")
        # The place and the change go along to the other view.
        page.keyboard.press("k")
        page.keyboard.press("v")
        expect(_digit(page, ".texts").locator(".now")).to_have_text("118.60")
    _clean(tab)


def _written(folder: Path, elements: list[dict[str, Any]]) -> Path:
    return recording(folder / "samples", [(elements, [])])


def test_a_formula_is_corrected_in_its_source_form(
    open_tab: Open, tmp_path: Path
) -> None:
    formula = paragraph(
        "p1-0", 0, type="formula", blocks=[{"kind": "formula", "latex": "x^2"}]
    )
    tab = open_tab()
    samples = _written(tmp_path, [formula])
    with running(samples=samples, folder=tmp_path / "kept") as app:
        page = _open(tab, app, "written")
        page.locator(".part").click()
        page.get_by_role("button", name="Change it").click()
        expect(_field(page)).to_have_value("x^2")
        _field(page).fill("x^3")
        _field(page).press("Enter")
        part = page.locator(".part")
        expect(part.locator("math")).to_be_attached()
        expect(part.locator(".was")).to_have_text("x^2")
        expect(page.locator(".saving")).to_have_text("Saved")
        (entry,) = _kept(app, "written")
        assert (entry["read"], entry["now"]) == ("x^2", "x^3")
    _clean(tab)


def test_a_block_of_a_page_read_whole_is_corrected(
    open_tab: Open, tmp_path: Path
) -> None:
    whole = paragraph(
        "p1-0",
        0,
        type="other",
        box=[0, 0, 1, 1],
        whole_page=True,
        blocks=[
            {"kind": "text", "runs": [{"text": "First part."}]},
            {"kind": "text", "runs": [{"text": "Second prat."}]},
        ],
    )
    whole.pop("label")
    tab = open_tab()
    samples = _written(tmp_path, [whole])
    with running(samples=samples, folder=tmp_path / "kept") as app:
        page = _open(tab, app, "written")
        page.get_by_text("Second prat.").click()
        page.get_by_role("button", name="Change it").click()
        expect(_field(page)).to_have_value("Second prat.")
        _field(page).fill("Second part.")
        _field(page).press("Enter")
        expect(page.locator(".block .now")).to_have_text("Second part.")
        expect(page.locator(".saving")).to_have_text("Saved")
        (entry,) = _kept(app, "written")
        assert entry["place"] == {"element": "p1-0", "block": 2}
    _clean(tab)


def test_a_caption_is_corrected_and_can_be_removed(
    open_tab: Open, tmp_path: Path
) -> None:
    captioned = table("p1-0")
    captioned["blocks"][0]["table"]["caption"] = "Sales in Mrach"
    tab = open_tab()
    samples = _written(tmp_path, [captioned])
    with running(samples=samples, folder=tmp_path / "kept") as app:
        page = _open(tab, app, "written")
        caption = page.locator(".part caption")
        caption.click()
        page.get_by_role("button", name="Change it").click()
        expect(_field(page)).to_have_value("Sales in Mrach")
        _field(page).fill("Sales in March")
        _field(page).press("Enter")
        expect(caption.locator(".now")).to_have_text("Sales in March")
        expect(page.locator(".saving")).to_have_text("Saved")
        (entry,) = _kept(app, "written")
        assert entry["place"] == {"element": "p1-0", "block": 1}
        caption.click()
        page.get_by_role("button", name="Change it").click()
        _field(page).fill("")
        _field(page).press("Enter")
        expect(caption.locator(".now")).to_have_text("empty")
        expect(page.locator(".saving")).to_have_text("Saved")
        assert _kept(app, "written")[0]["now"] == ""
    _clean(tab)


def test_a_part_that_was_not_read_can_be_left_unread(
    statement: tuple[Page, Running],
) -> None:
    page, app = statement
    for _ in range(4):
        to_next_mark(page)
    expect(page.locator(".dock h2")).to_have_text("Not read")
    page.get_by_role("button", name="Leave it unread").click()
    expect(page.locator(".announcer")).to_contain_text("Left as it was read.")
    page.keyboard.press("k")
    expect(page.locator(".dock h2")).to_have_text("Left unread")
    expect(page.locator(".saving")).to_have_text("Saved")
    assert _kept(app)[0]["looked_at"] is True


def test_with_every_mark_answered_nothing_is_said_to_be_without_a_problem(
    open_tab: Open, tmp_path: Path
) -> None:
    samples = recording(
        tmp_path / "samples",
        [([paragraph("p1-0", 0)], [finding("f0", "doubtful", element="p1-0")])],
    )
    tab = open_tab()
    with running(samples=samples, folder=tmp_path / "kept") as app:
        page = _open(tab, app, "written")
        to_next_mark(page)
        page.keyboard.press("a")
        page.keyboard.press("Escape")
        expect(page.locator(".dock h2")).to_have_text("Every mark is dealt with")
        expect(page.locator(".dock")).to_contain_text("1 left as read.")
        assert "No problem found" not in page.locator("body").inner_text()
    _clean(tab)


def test_keys_that_change_do_nothing_with_letters_off(
    statement: tuple[Page, Running],
) -> None:
    page, app = statement
    to_next_mark(page)
    page.keyboard.press("?")
    page.get_by_role("checkbox", name="Use single letters and signs as keys").uncheck()
    page.keyboard.press("Escape")
    page.keyboard.press("e")
    page.keyboard.press("a")
    expect(_field(page)).to_have_count(0)
    assert _kept(app) == []


def test_a_document_read_again_is_said_and_nothing_is_saved_over_it(
    open_tab: Open, tmp_path: Path
) -> None:
    opened = files(tmp_path, plain_pages(1), [element(0, text="Rent for Mrach")])
    tab = open_tab()
    with running(opened=opened, folder=tmp_path / "kept") as app:
        page = _open(tab, app, "opened")
        page.locator(".part").click()
        port = app.port
    # The document is read again, and the app started on the new reading.
    files(tmp_path, plain_pages(1), [element(0, text="Rent for April")])
    with running(opened=opened, folder=tmp_path / "kept", at_port=port) as app:
        page.get_by_role("button", name="Change it").click()
        _field(page).fill("Rent for March")
        _field(page).press("Enter")
        expect(page.get_by_role("alert")).to_contain_text("another reading")
        page.get_by_role("button", name="Load again").click()
        expect(page.locator(".part")).to_contain_text("Rent for April")
        assert _kept(app, "opened") == []
        # What was typed is not lost with the loading: it is listed, to be copied.
        note = page.locator(".unsaved").filter(has_text="was read again")
        expect(note).to_contain_text("yours was Rent for March")
        expect(note.get_by_role("button", name="Copy")).to_be_visible()
        expect(page.get_by_role("button", name="Load again")).to_have_count(0)


@pytest.mark.parametrize("width", [1440, 1024, 390])
@pytest.mark.parametrize(
    "state", ["typing", "corrected", "row", "row-added", "left", "one-typing"]
)
def test_a_state_of_correcting_shows_as_designed(
    open_tab: Open, browser_name: str, tmp_path: Path, state: str, width: int
) -> None:
    height = {1440: 900, 1024: 768, 390: 844}[width]
    tab = open_tab(width=width, height=height)
    with running(folder=tmp_path) as app:
        page = _open(tab, app, rest="&view=one" if state == "one-typing" else "")
        expect(page.locator(".part").first).to_be_attached()
        if state != "one-typing":
            to_next_mark(page)
        if state in ("row", "row-added"):
            to_next_mark(page)
            page.get_by_role("button", name="Add the missing row").click()
            if state == "row-added":
                _fill_row(page, _LOST)
        elif state == "left":
            page.keyboard.press("a")
            page.keyboard.press("k")
        else:
            page.keyboard.press("e")
            expect(_field(page)).to_be_visible()
            if state == "corrected":
                _field(page).fill("118.60")
                page.keyboard.press("Enter")
                expect(page.locator(".saving")).to_have_text("Saved")
        for theme in ("light", "dark"):
            page.emulate_media(color_scheme=theme)  # pyright: ignore[reportArgumentType]
            page.evaluate("document.fonts.ready")
            page.wait_for_timeout(250)
            assert page.evaluate("document.body.scrollWidth <= window.innerWidth")
            shoot(
                tab,
                screenshots(browser_name, f"correcting-{state}-{theme}-{width}"),
            )
            assert_no_finding_of_axe(tab)
    _clean(tab)


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_a_button_under_the_pointer_stays_readable_on_its_field(
    open_tab: Open, tmp_path: Path, theme: str
) -> None:
    tab = open_tab(color_scheme=theme)
    with running(folder=tmp_path) as app:
        page = _open(tab, app)
        to_next_mark(page)
        for name in ["Change it", "Right as read", "Add a row above", "Show larger"]:
            page.get_by_role("button", name=name).hover()
            page.wait_for_timeout(250)
            assert_no_finding_of_axe(tab)
    _clean(tab)


# Whether the element that ``selector`` names is wholly in sight: within the window,
# and under nothing that stands over the pane it is in.
_WHOLE = """([selector, over]) => {
  const box = document.querySelector(selector).getBoundingClientRect();
  const roof = document.querySelector(over).getBoundingClientRect();
  return box.top >= 0 && box.bottom <= roof.top + 1;
}"""


def _in_sight(page: Page, selector: str, over: str) -> None:
    for _ in range(100):
        if page.evaluate(_WHOLE, [selector, over]):
            return
        page.wait_for_timeout(50)
    raise AssertionError(f"{selector} is under {over}")


def test_on_a_phone_what_is_typed_one_at_a_time_is_not_under_the_buttons(
    open_tab: Open, tmp_path: Path
) -> None:
    tab = open_tab(width=390, height=844)
    with running(folder=tmp_path) as app:
        page = _open(tab, app, rest="&view=one")
        expect(page.locator(".stage h2")).to_have_text("Does not add up")
        page.keyboard.press("e")
        expect(_field(page)).to_be_focused()
        _in_sight(page, ".stage .edit", ".stage footer")
        # The cell takes the sheet's colour while it is typed in, not the mark's.
        fills = page.evaluate(
            """() => [".stage .edit", ".stage .half-text"].map((name) => {
          const node = document.querySelector(name);
          return getComputedStyle(node.closest("td") ?? node).backgroundColor;
        })"""
        )
        assert fills[0] == fills[1], fills
    _clean(tab)


def test_on_a_phone_what_was_changed_stays_in_sight_above_the_panel(
    open_tab: Open, tmp_path: Path
) -> None:
    tab = open_tab(width=390, height=844)
    with running(folder=tmp_path) as app:
        page = _open(tab, app)
        page.locator(".part").first.wait_for()
        to_next_mark(page)
        page.keyboard.press("e")
        _field(page).fill("118.60")
        page.keyboard.press("Enter")
        expect(page.locator(".saving")).to_have_text("Saved")
        expect(page.locator(".dock .done")).to_contain_text(_KEPT)
        _in_sight(page, ".texts td[data-kind='corrected']", ".dock")
    _clean(tab)


def test_after_corrections_and_undos_the_result_is_untouched_and_the_file_is_valid(
    open_tab: Open, tmp_path: Path
) -> None:
    html = (
        "<table><tr><th>Name</th><th>Paid</th></tr>"
        "<tr><td>Rent</td><td>100</td></tr></table>"
    )
    elements = [
        element(0, type="table", text=html, text_format="html"),
        element(1, text="Rent for Mrach"),
    ]
    opened = files(tmp_path, plain_pages(1), elements)
    before = opened[1].read_bytes()
    kept = tmp_path / "kept"
    tab = open_tab()
    with running(opened=opened, folder=kept) as app:
        page = _open(tab, app, "opened")
        figure = page.locator(".part td").last
        for read, now in [("100", "110"), ("110", "120")]:
            figure.click()
            page.keyboard.press("e")
            expect(_field(page)).to_have_value(read)
            _field(page).fill(now)
            _field(page).press("Enter")
            expect(figure.locator(".now")).to_have_text(now)
        page.get_by_text("Rent for Mrach").click()
        page.get_by_role("button", name="Change it").click()
        _field(page).fill("Rent for March")
        _field(page).press("Enter")
        for key in ["u", "u", "Shift+U", "u", "Shift+U", "Shift+U"]:
            page.keyboard.press(key)
        expect(page.locator(".saving")).to_have_text("Saved")
        entries: list[dict[str, Any]] = []
        for _ in range(100):
            entries = _kept(app, "opened")
            if [entry["now"] for entry in entries] == ["120", "Rent for March"]:
                break
            page.wait_for_timeout(50)
        # Each holds what was read, not what stood there before the last change.
        assert [(entry["read"], entry["now"]) for entry in entries] == [
            ("100", "120"),
            ("Rent for Mrach", "Rent for March"),
        ]
    assert opened[1].read_bytes() == before
    (written,) = kept.rglob("corrections.json")
    file = json.loads(written.read_text("utf-8"))
    schema = json.loads(
        resources.files("avikala_app")
        .joinpath("corrections.schema.json")
        .read_text("utf-8")
    )
    validator: Any = Draft202012Validator(schema)
    assert [error.message for error in validator.iter_errors(file)] == []
    _clean(tab)


def test_on_a_phone_the_buttons_take_two_lines_at_most(
    open_tab: Open, tmp_path: Path
) -> None:
    tab = open_tab(width=390, height=844)
    with running(folder=tmp_path) as app:
        page = _open(tab, app, rest="&view=one")
        expect(page.locator(".stage h2")).to_have_text("Does not add up")
        footer = page.locator(".stage footer").bounding_box()
        assert footer
        assert footer["height"] <= 130, footer
        # The tab "Text" leads to the other view from here.
        expect(page.get_by_role("link", name="See it side by side")).to_be_hidden()
    _clean(tab)


def _holding(page: Page, pattern: str) -> list[Route]:
    """The first that is fetched of ``pattern``, held until it is let through."""
    held: list[Route] = []

    def hold(route: Route) -> None:
        if route.request.method == "GET" and not held:
            held.append(route)
        else:
            route.continue_()

    page.route(pattern, hold)
    return held


def _opened_before_the_corrections(tab: Tab, app: Running) -> list[Route]:
    """The statement at its first mark, what is kept of it still on its way."""
    held = _holding(tab.page, "**/corrections")
    page = _open(tab, app, "statement", "&at=1.1")
    expect(page.locator(".dock .where")).to_contain_text("page 1")
    for _ in range(200):
        if held:
            return held
        page.wait_for_timeout(20)
    raise AssertionError("the corrections were not asked for")


def _at_the_first_mark(page: Page) -> None:
    """Nothing was done: no field, no question, no list, and no other mark."""
    expect(page.locator(".edit:visible")).to_have_count(0)
    expect(page.locator("dialog[open]")).to_have_count(0)
    expect(page.locator(".dock .walk .at")).to_have_text("1 of 4")


def test_e_pressed_before_the_corrections_are_there_opens_the_field_then(
    open_tab: Open, tmp_path: Path
) -> None:
    tab = open_tab()
    with running(folder=tmp_path) as app:
        held = _opened_before_the_corrections(tab, app)
        page = tab.page
        page.keyboard.press("e")
        # What is typed before there is a field is not taken, and does nothing.
        page.keyboard.type("118.60 auj?o]")
        expect(page.locator(".masthead .saving")).to_have_text("Opening the field…")
        _at_the_first_mark(page)
        held.pop().continue_()
        expect(_field(page)).to_be_focused()
        expect(_field(page)).to_have_value("178.60")
        expect(page.locator(".masthead .saving")).to_have_text("")
        page.keyboard.type("118.60")
        page.keyboard.press("Enter")
        expect(page.locator(".dock .done")).to_have_text(_KEPT)
        assert [one["now"] for one in _kept(app)] == ["118.60"]
    _clean(tab)


@pytest.mark.parametrize("instead", ["Escape", "another choice"])
def test_a_field_that_was_asked_for_is_not_opened_after_all(
    open_tab: Open, tmp_path: Path, instead: str
) -> None:
    tab = open_tab()
    with running(folder=tmp_path) as app:
        held = _opened_before_the_corrections(tab, app)
        page = tab.page
        page.keyboard.press("e")
        if instead == "Escape":
            page.keyboard.press("Escape")
        else:
            page.locator('.part[data-page="1"][data-at="0"]').click()
        # Taken back at once: nothing is waited for, and the keys act again.
        expect(page.locator(".masthead .saving")).to_have_text("")
        page.keyboard.press("o")
        expect(page.locator(".found-panel")).to_be_visible()
        page.keyboard.press("o")
        held.pop().continue_()
        # Once they are there, what can be done is offered.
        expect(page.locator(".dock").get_by_role("button")).not_to_have_count(0)
        page.wait_for_timeout(200)
        expect(page.locator(".edit:visible")).to_have_count(0)
        expect(page.locator(".masthead .saving")).to_have_text("")
        assert _kept(app) == []
    _clean(tab)


def test_right_as_read_pressed_early_is_done_once_they_are_there(
    open_tab: Open, tmp_path: Path
) -> None:
    tab = open_tab()
    with running(folder=tmp_path) as app:
        held = _opened_before_the_corrections(tab, app)
        page = tab.page
        page.keyboard.press("a")
        page.keyboard.press("j")
        expect(page.locator(".masthead .saving")).to_have_text("Waiting…")
        _at_the_first_mark(page)
        held.pop().continue_()
        expect(page.locator(".dock .walk .at")).to_have_text("2 of 4")
        expect(page.locator(".masthead .saving")).to_have_text("Saved")
        assert [one["looked_at"] for one in _kept(app)] == [True]
    _clean(tab)


@pytest.mark.parametrize(
    ("key", "said"), [("u", "Nothing to take back."), ("Shift+U", "Nothing to make")]
)
def test_undo_and_redo_pressed_early_are_answered(
    open_tab: Open, tmp_path: Path, key: str, said: str
) -> None:
    tab = open_tab()
    with running(folder=tmp_path) as app:
        held = _opened_before_the_corrections(tab, app)
        page = tab.page
        page.keyboard.press(key)
        expect(page.locator(".masthead .saving")).to_have_text("Waiting…")
        held.pop().continue_()
        expect(page.locator(".announcer")).to_contain_text(said)
    _clean(tab)


def test_where_they_cannot_be_had_a_key_is_answered_so(
    open_tab: Open, tmp_path: Path
) -> None:
    tab = open_tab()
    with running(folder=tmp_path) as app:
        held = _opened_before_the_corrections(tab, app)
        page = tab.page
        page.keyboard.press("e")
        held.pop().fulfill(status=500, body="{}")
        expect(page.locator(".announcer")).to_contain_text("could not be loaded")
        expect(page.locator(".edit:visible")).to_have_count(0)
        expect(page.locator(".masthead .saving")).to_have_text("")
        # And at once, from then on.
        page.locator(".announcer").evaluate("node => { node.textContent = ''; }")
        page.keyboard.press("a")
        expect(page.locator(".announcer")).to_contain_text("could not be loaded")
    assert all("status of 500" in one for one in tab.errors)
    assert tab.violations() == []


@pytest.mark.parametrize("by", ["the app", "Try again"])
def test_e_pressed_while_they_are_fetched_once_more_opens_the_field_then(
    open_tab: Open, tmp_path: Path, by: str
) -> None:
    tab = open_tab()
    page = tab.page
    held: list[Route] = []
    asked: list[int] = []

    def fail_then_hold(route: Route) -> None:
        if route.request.method != "GET" or held:
            route.continue_()
            return
        asked.append(1)
        if len(asked) > 1:
            held.append(route)
        elif by == "the app":
            route.abort()
        else:
            route.fulfill(status=503, body="{}")

    with running(folder=tmp_path) as app:
        page.route("**/corrections", fail_then_hold)
        _open(tab, app, "statement", "&at=1.1")
        expect(page.locator(".dock .where")).to_contain_text("page 1")
        if by == "Try again":
            page.get_by_role("button", name="Try again").click()
        for _ in range(500):
            if held:
                break
            page.wait_for_timeout(20)
        page.keyboard.press("e")
        expect(page.locator(".masthead .saving")).to_have_text("Opening the field…")
        held[0].continue_()
        expect(_field(page)).to_have_value("178.60")
        expect(page.locator(".masthead .saving")).to_have_text("")
        page.keyboard.press("Escape")
        # The letters are the window's again.
        page.keyboard.press("j")
        expect(page.locator(".dock .walk .at")).to_have_text("2 of 4")
    assert tab.violations() == []


@pytest.mark.parametrize("where", ["&at=1.1", "&view=one"])
def test_e_pressed_before_the_page_is_there_opens_the_field_at_the_mark(
    open_tab: Open, tmp_path: Path, where: str
) -> None:
    tab = open_tab()
    page = tab.page
    with running(folder=tmp_path) as app:
        kept = _holding(page, "**/corrections")
        read = _holding(page, "**/api/documents/statement/pages/1*")
        page.goto(f"{app.origin}/#token={TOKEN}&doc=statement{where}")
        expect(page.locator(".app .masthead")).to_be_visible()
        for _ in range(500):
            if kept and read:
                break
            page.wait_for_timeout(20)
        page.keyboard.press("e")
        saving = page.locator(".masthead .saving")
        expect(saving).to_have_text("Opening the field…")
        kept[0].continue_()
        # Which place it is is not known yet, so nothing is said of it.
        page.wait_for_timeout(300)
        expect(saving).to_have_text("Opening the field…")
        expect(page.locator(".announcer")).not_to_contain_text("nothing")
        read[0].continue_()
        expect(
            page.get_by_role("textbox", name="What the page says").first
        ).to_have_value("178.60")
    _clean(tab)


def test_a_pressed_before_the_mark_is_shown_answers_nothing_and_says_so(
    open_tab: Open, tmp_path: Path
) -> None:
    tab = open_tab()
    page = tab.page
    with running(folder=tmp_path) as app:
        read = _holding(page, "**/api/documents/statement/pages/1*")
        page.goto(f"{app.origin}/#token={TOKEN}&doc=statement&at=1.1")
        expect(page.locator(".app .masthead")).to_be_visible()
        for _ in range(500):
            if read:
                break
            page.wait_for_timeout(20)
        page.keyboard.press("a")
        expect(page.locator(".announcer")).to_contain_text("not shown yet")
        expect(page.locator(".masthead .why")).to_contain_text("not shown yet")
        read[0].continue_()
        _at_the_first_mark(page)
        assert _kept(app) == []
    _clean(tab)


_AROUND = """() => [...document.querySelectorAll(
  ".masthead h1, .masthead a, .masthead button, .switch, .desk, .one-view")]
  .map((one) => { const box = one.getBoundingClientRect();
    return [box.x, box.y, box.width, box.height].map(Math.round); })"""


@pytest.mark.parametrize("width", [1280, 390])
@pytest.mark.parametrize("view", ["", "&view=one"])
def test_why_nothing_was_done_is_seen_for_a_while_where_the_waiting_is(
    open_tab: Open, tmp_path: Path, view: str, width: int
) -> None:
    tab = open_tab()
    page = tab.page
    page.set_viewport_size({"width": width, "height": 800})
    with running(folder=tmp_path) as app:
        page.goto(f"{app.origin}/#token={TOKEN}&doc=statement&at=1.1{view}")
        expect(page.get_by_role("textbox")).to_have_count(0)
        expect(page.locator(".masthead h1")).to_be_visible()
        page.wait_for_load_state("networkidle")
        before = page.evaluate(_AROUND)
        page.keyboard.press("u")
        why = page.locator(".masthead .why")
        expect(why).to_have_text("Nothing to take back.")
        expect(why).to_be_visible()
        assert page.evaluate(_AROUND) == before, "nothing around it moves"
        box = why.bounding_box()
        assert box is not None
        assert box["x"] >= 0
        assert box["x"] + box["width"] <= width
        assert box["y"] < 130, "by the masthead"
        # Said once, by the line that is for it, and not by what is seen.
        expect(page.locator(".announcer")).to_have_text("Nothing to take back.")
        expect(why).to_have_attribute("aria-hidden", "true")
        expect(page.locator(".masthead [role=status]")).not_to_contain_text(["Nothing"])
        assert_no_finding_of_axe(tab)
        expect(why).to_have_count(0, timeout=10_000)
    assert tab.errors == []
    assert tab.violations() == []


def test_j_pressed_before_a_page_s_marks_are_fetched_goes_to_the_first(
    open_tab: Open, tmp_path: Path
) -> None:
    tab = open_tab()
    with running(folder=tmp_path) as app:
        held = _holding(tab.page, "**/api/documents/statement/pages/1*")
        page = tab.page
        page.goto(f"{app.origin}/#token={TOKEN}&doc=statement")
        expect(page.locator(".dock h2")).to_have_text("Four places need a look")
        page.keyboard.press("j")
        for _ in range(200):
            if held:
                break
            page.wait_for_timeout(20)
        held.pop().continue_()
        expect(page.locator(".dock .walk .at")).to_have_text("1 of 4")
    _clean(tab)
