"""What the page says is so: of a mark that one's own change brought up, of the
original typed back, of a new line, and of an app that keeps nothing or was given
a document."""

from pathlib import Path

from playwright.sync_api import Locator, Page, expect

from browser.conftest import Open, Tab
from browser.viewer_support import typefaces_in
from opened_support import element, files, plain_pages
from webapp_support import TOKEN, Running, running

_ROWS = [["Item", "A"], ["x", "10.00"], ["y", "20.00"], ["Total", "30.00"]]
_TABLE = "<table>{}</table>".format(
    "".join(
        "<tr>{}</tr>".format("".join(f"<{tag}>{text}</{tag}>" for text in row))
        for tag, row in zip(("th", "td", "td", "td"), _ROWS, strict=True)
    )
)


def _given(folder: Path) -> tuple[Path, Path]:
    elements = [
        element(1, type="table", id="t1", text=_TABLE, text_format="html"),
        element(2, text="Rent for March"),
    ]
    return files(folder, plain_pages(1), elements)


def _open(tab: Tab, app: Running, document: str = "opened") -> Page:
    page = tab.page
    page.goto(f"{app.origin}/#token={TOKEN}&doc={document}")
    expect(page.locator(".app .masthead")).to_be_visible()
    expect(page.locator('.part[data-page="1"]').first).to_be_attached()
    typefaces_in(page)
    return page


def _figure(page: Page) -> Locator:
    return page.locator('.texts [data-row="2"][data-column="2"]').first


def _text(page: Page) -> Locator:
    return page.locator(".texts .part").nth(1)


def _type(page: Page, at: Locator, text: str) -> None:
    at.click()
    page.keyboard.press("e")
    field = page.get_by_role("textbox", name="What the page says")
    field.fill(text)
    field.press("Enter")
    expect(page.locator(".saving")).to_have_text("Saved")


def test_a_mark_of_ones_own_change_is_not_said_to_be_of_what_was_read(
    open_tab: Open, tmp_path: Path
) -> None:
    with running(opened=_given(tmp_path)) as app:
        page = _open(open_tab(), app)
        walk = page.locator(".dock .walk .at")
        _type(page, _figure(page), "12.00")
        expect(page.locator(".masthead .status")).to_contain_text("1 place needs")
        page.keyboard.press("Escape")
        page.keyboard.press("j")
        expect(walk).to_have_text("1 of 1")
        page.keyboard.press("a")
        expect(page.locator(".masthead .status")).to_contain_text("dealt with")
        page.keyboard.press("Escape")
        page.keyboard.press("j")

        dock = page.locator(".dock")
        expect(dock.locator("h2")).to_have_text("Left as read")
        expect(dock).to_contain_text("That is what was found with your changes in it.")
        expect(dock).not_to_contain_text("found in what was read")
        page.keyboard.press("v")
        one = page.locator(".one-view")
        expect(one).to_contain_text("That is what was found with your changes in it.")
        expect(one).not_to_contain_text("found in what was read")


def test_the_original_typed_back_is_not_said_to_be_a_change_that_is_kept(
    open_tab: Open, tmp_path: Path
) -> None:
    with running(opened=_given(tmp_path)) as app:
        page = _open(open_tab(), app)
        for at, other, read in (
            (_text(page), "Rent for Mrach", "Rent for March"),
            (_figure(page), "11.00", "10.00"),
        ):
            _type(page, at, other)
            expect(page.locator("body")).to_contain_text("The change is kept.")
            _type(page, at, read)

            expect(page.locator(".done").first).to_have_text(
                "It is as it was read again: no change of yours is kept there."
            )
            expect(page.locator("body")).not_to_contain_text("The change is kept.")


def test_how_to_begin_a_new_line_is_said(open_tab: Open, tmp_path: Path) -> None:
    said = "Shift + Enter makes a new line."
    with running(opened=_given(tmp_path)) as app:
        page = _open(open_tab(), app)
        _text(page).click()
        page.keyboard.press("e")
        field = page.get_by_role("textbox", name="What the page says")
        expect(page.locator(".dock")).to_contain_text(said)
        field.press("Shift+Enter")
        field.press_sequentially("twice")
        assert field.input_value() == "Rent for March\ntwice"
        field.press("Escape")

        # A cell of a table takes one line, and Enter with Shift saves it.
        _figure(page).click()
        page.keyboard.press("e")
        expect(field).to_be_visible()
        expect(page.locator(".dock")).not_to_contain_text(said)
        field.press("Escape")

        page.keyboard.press("?")
        keys = page.get_by_role("dialog", name="Keys")
        expect(keys).to_contain_text("New line while typing a text")


def test_a_page_of_an_app_that_keeps_nothing_offers_no_way_to_save(
    open_tab: Open,
) -> None:
    tab = open_tab()
    page = tab.page
    with running(forget=True) as app:
        _open(tab, app, "delivery")
    page.locator('.part tr[data-row="4"] td[data-column="4"]').first.click()
    page.keyboard.press("e")
    field = page.get_by_role("textbox", name="What the page says")
    field.fill("48")
    field.press("Enter")

    def says_so(said: Locator) -> None:
        expect(said).to_contain_text("started with --forget", timeout=20_000)
        expect(said).to_contain_text("cannot be saved")
        expect(said).not_to_contain_text("paste the address")
        expect(said).not_to_contain_text("--port")

    says_so(page.locator("p.lost"))
    page.get_by_role("link", name="Documents").first.click()
    says_so(page.locator(".home"))


def test_a_stopped_app_that_was_given_a_document_is_started_with_it(
    open_tab: Open, tmp_path: Path
) -> None:
    tab = open_tab()
    page = tab.page
    with running(opened=_given(tmp_path)) as app:
        _open(tab, app)
    page.get_by_role("link", name="Documents").first.click()

    expect(page.locator(".home")).to_contain_text(
        "avikala app DOCUMENT --result RESULT.json", timeout=20_000
    )


def test_a_check_that_ran_on_part_of_the_changes_is_said_to_have(
    open_tab: Open, tmp_path: Path
) -> None:
    with running(opened=_given(tmp_path)) as app:
        page = _open(open_tab(), app)
        _type(page, _figure(page), "11.00")
        page.keyboard.press("Escape")
        _type(page, _text(page), "Rent for Mrach")
        page.locator(".masthead .status").click()

        found = page.get_by_role("region", name="What was found")
        expect(found).to_contain_text("did not run on all of what you changed.")
