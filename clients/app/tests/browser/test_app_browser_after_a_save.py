"""Right after a change the arrows go on from the place that was changed, while
one more Enter still leads to the next mark (14.8)."""

import contextlib
from collections.abc import Generator
from pathlib import Path

import pytest
from playwright.sync_api import Locator, Page, expect

from browser.conftest import Open
from browser.viewer_support import typefaces_in
from findings_support import kept
from opened_support import element, files, plain_pages
from webapp_support import TOKEN, Running, running

_PARTS = 5
_TABLE = "<table><tr><th>Item</th><th>Paid</th></tr>{}</table>".format(
    "".join(f"<tr><td>row {n}</td><td>{n}.00</td></tr>" for n in range(2, 6))
)


@pytest.fixture
def letter(open_tab: Open, tmp_path: Path) -> Generator[tuple[Page, Running]]:
    """Five paragraphs, and a part that was not read, so that there is a mark."""
    elements = [element(n, text=f"Part {n} as read") for n in range(1, _PARTS + 1)]
    elements.append(element(_PARTS + 1, status="failed"))
    with _opened(open_tab, files(tmp_path, plain_pages(1), elements)) as opened:
        yield opened


@pytest.fixture
def table(open_tab: Open, tmp_path: Path) -> Generator[tuple[Page, Running]]:
    elements = [
        element(1, type="table", text=_TABLE, text_format="html"),
        element(2, status="failed"),
    ]
    with _opened(open_tab, files(tmp_path, plain_pages(1), elements)) as opened:
        yield opened


@contextlib.contextmanager
def _opened(
    open_tab: Open, document: tuple[Path, Path]
) -> Generator[tuple[Page, Running]]:
    tab = open_tab()
    with running(opened=document) as app:
        page = tab.page
        page.goto(f"{app.origin}/#token={TOKEN}&doc=opened")
        expect(page.locator('.part[data-page="1"]').first).to_be_attached()
        typefaces_in(page)
        yield page, app
    assert tab.errors == []


def _field(page: Page) -> Locator:
    return page.get_by_role("textbox", name="What the page says")


def _part(page: Page, number: int) -> Locator:
    return page.locator(".texts .part").nth(number - 1)


def _cell(page: Page, row: int, column: int) -> Locator:
    return page.locator(f'.texts [data-row="{row}"][data-column="{column}"]')


def _type_anew(page: Page, text: str) -> None:
    page.keyboard.press("e")
    expect(_field(page)).to_be_focused()
    _field(page).fill(text)
    page.keyboard.press("Enter")
    # The way on has the focus, as it did.
    expect(page.locator(".dock .next")).to_be_focused()


def _nows(page: Page, app: Running) -> list[str]:
    expect(page.locator(".saving")).to_have_text("Saved")
    return [one["now"] for one in kept(app)["corrections"] if "now" in one]


def test_a_letter_is_typed_anew_with_e_enter_and_an_arrow(
    letter: tuple[Page, Running],
) -> None:
    page, app = letter
    _part(page, 1).click()
    for number in range(1, _PARTS + 1):
        _type_anew(page, f"Typed anew {number}")
        if number < _PARTS:
            page.keyboard.press("ArrowDown")
            expect(_part(page, number + 1)).to_be_focused()

    for number in range(1, _PARTS + 1):
        expect(_part(page, number)).to_contain_text(f"Typed anew {number}")
    assert _nows(page, app) == [f"Typed anew {n}" for n in range(1, _PARTS + 1)]


def test_a_table_is_typed_anew_row_by_row(table: tuple[Page, Running]) -> None:
    page, app = table
    _cell(page, 2, 2).click()
    for row in range(2, 6):
        _type_anew(page, f"{row}.50")
        if row < 5:
            page.keyboard.press("ArrowDown")
            expect(_cell(page, row + 1, 2)).to_be_focused()
    page.keyboard.press("ArrowLeft")
    expect(_cell(page, 5, 1)).to_be_focused()
    assert _nows(page, app) == ["2.50", "3.50", "4.50", "5.50"]


def test_enter_still_leads_to_the_next_mark_and_tab_through_the_buttons(
    letter: tuple[Page, Running], browser_name: str
) -> None:
    # Safari moves between buttons with Option held.
    tab = "Alt+Tab" if browser_name == "webkit" else "Tab"
    page, _ = letter
    _part(page, 2).click()
    _type_anew(page, "Typed")
    page.keyboard.press("Enter")
    expect(page.locator(".dock .walk .at")).to_have_text("1 of 1")

    _part(page, 2).click()
    _type_anew(page, "Typed again")
    # Gone to by hand, a button keeps the arrows, also where one comes back.
    page.keyboard.press(tab)
    expect(page.locator(".dock .next")).not_to_be_focused()
    page.keyboard.press(f"Shift+{tab}")
    expect(page.locator(".dock .next")).to_be_focused()
    page.keyboard.press("ArrowDown")
    expect(page.locator(".dock .next")).to_be_focused()


def test_after_escape_an_arrow_goes_on_from_where_one_was(
    letter: tuple[Page, Running],
) -> None:
    page, _ = letter
    _part(page, 3).click()
    _type_anew(page, "Typed")
    page.keyboard.press("Escape")
    page.keyboard.press("ArrowDown")
    expect(_part(page, 4)).to_be_focused()
    # And so with the focus on the part itself.
    page.keyboard.press("Escape")
    page.keyboard.press("ArrowUp")
    expect(_part(page, 3)).to_be_focused()


@pytest.mark.parametrize("key", ["u", "Shift+U", "a"])
def test_after_undo_redo_and_an_answer_the_arrows_go_on(
    table: tuple[Page, Running], key: str
) -> None:
    page, app = table
    _cell(page, 3, 2).click()
    _type_anew(page, "3.50")
    if key == "a":
        # The one mark, answered from where the change left the window: the keys
        # without a pause, and the answer is of the mark that Enter leads to.
        page.keyboard.press("Enter")
        page.keyboard.press("a")
        expect(page.locator(".announcer")).to_contain_text("Left as it was read.")
        expect(page.locator(".saving")).to_have_text("Saved")
        (answer,) = [
            one["finding"] for one in kept(app)["corrections"] if "finding" in one
        ]
        assert answer.startswith("reading-")
        page.keyboard.press("ArrowUp")
        expect(page.locator(".texts :focus")).to_be_attached()
        return
    page.keyboard.press("u")
    if key == "Shift+U":
        page.keyboard.press(key)
    page.keyboard.press("ArrowDown")
    expect(_cell(page, 4, 2)).to_be_focused()
    assert _nows(page, app) == (["3.50"] if key == "Shift+U" else [])


def test_one_at_a_time_the_arrows_go_on_in_the_table(
    open_tab: Open, tmp_path: Path
) -> None:
    with _opened_one(open_tab, tmp_path) as (page, app):
        # The total that does not add up is the mark at hand.
        page.keyboard.press("e")
        expect(_field(page)).to_have_value("40.00")
        _field(page).fill("41.00")
        page.keyboard.press("Enter")
        # There is no way on beside it here: the focus is on the place.
        expect(
            page.locator('.stage .reading [data-row="5"][data-column="2"]')
        ).to_be_focused()
        page.keyboard.press("ArrowUp")
        expect(
            page.locator('.stage .reading [data-row="4"][data-column="2"]')
        ).to_be_focused()
        assert _nows(page, app) == ["41.00"]


@contextlib.contextmanager
def _opened_one(open_tab: Open, tmp_path: Path) -> Generator[tuple[Page, Running]]:
    rows = [("x", "10.00"), ("y", "20.00"), ("z", "5.00"), ("Total", "40.00")]
    wrong = "<table><tr><th>Item</th><th>Paid</th></tr>{}</table>".format(
        "".join(f"<tr><td>{name}</td><td>{paid}</td></tr>" for name, paid in rows)
    )
    elements = [element(1, type="table", text=wrong, text_format="html")]
    tab = open_tab()
    with running(opened=files(tmp_path, plain_pages(1), elements)) as app:
        page = tab.page
        page.goto(f"{app.origin}/#token={TOKEN}&doc=opened&view=one")
        expect(page.locator(".stage .reading")).to_be_visible()
        typefaces_in(page)
        yield page, app
    assert tab.errors == []
