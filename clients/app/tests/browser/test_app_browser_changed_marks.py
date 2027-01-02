"""A mark that a person's own change gives is answered like any other, and an
entry that the app does not keep holds up nothing (14.8, 14.9)."""

import io
import zipfile
from pathlib import Path

from playwright.sync_api import Locator, Page, Route, expect

from browser.conftest import Open, Tab
from browser.viewer_support import open_unsaved, typefaces_in
from opened_support import element, files, plain_pages
from webapp_support import TOKEN, Running, running
from xlsx_reader import read_xlsx

_ROWS = [
    ["Item", "A", "B"],
    ["x", "10.00", "1.00"],
    ["y", "20.00", "2.00"],
    ["z", "5.00", "7.00"],
    ["Total", "35.00", "10.00"],
]
_TABLE = "<table>{}</table>".format(
    "".join(
        "<tr>{}</tr>".format("".join(f"<{tag}>{text}</{tag}>" for text in row))
        for tag, row in zip(("th", "td", "td", "td", "td"), _ROWS, strict=True)
    )
)


def _document(folder: Path) -> tuple[Path, Path]:
    elements = [
        element(1, type="table", id="t1", text=_TABLE, text_format="html"),
        element(2, text="Rent for Mrach"),
    ]
    return files(folder, plain_pages(1), elements)


def _open(tab: Tab, app: Running) -> Page:
    page = tab.page
    page.goto(f"{app.origin}/#token={TOKEN}&doc=opened")
    expect(page.locator(".app .masthead")).to_be_visible()
    expect(page.locator('.part[data-page="1"]').first).to_be_attached()
    typefaces_in(page)
    return page


def _cell(page: Page, row: int, column: int) -> Locator:
    return page.locator(f'.texts [data-row="{row}"][data-column="{column}"]').first


def _text(page: Page) -> Locator:
    return page.locator(".texts .part").nth(1)


def _put(page: Page, at: Locator, text: str) -> None:
    at.click()
    page.keyboard.press("e")
    field = page.get_by_role("textbox", name="What the page says")
    field.fill(text)
    field.press("Enter")


def _saved(page: Page) -> None:
    expect(page.locator(".saving")).to_have_text("Saved")


def _take(page: Page, name: str) -> bytes:
    # The CSV is the second button of the row of the tables.
    of = "xlsx" if name == "csv" else name
    button = '[data-kind-of="csv"]' if name == "csv" else ".button.main"
    row = page.locator(f'dialog.take li[data-format="{of}"]')
    with page.expect_download() as got:
        row.locator(button).click()
    return Path(got.value.path()).read_bytes()


def test_what_is_done_after_answering_a_mark_of_a_change_is_all_there_again(
    open_tab: Open, tmp_path: Path
) -> None:
    opened, kept = _document(tmp_path), tmp_path / "kept"
    with running(opened=opened, folder=kept) as app:
        tab = open_tab()
        page = _open(tab, app)
        # A figure is changed so that a total no longer holds, and the new mark
        # is answered.
        _put(page, _cell(page, 3, 2), "12.00")
        expect(page.locator(".dock .done")).to_contain_text("still needs a look")
        page.keyboard.press("Escape")
        page.keyboard.press("j")
        expect(page.locator(".dock")).to_contain_text("figures above it add up to")
        page.keyboard.press("a")
        expect(page.locator(".app")).to_contain_text("Every mark is dealt with")
        _saved(page)
        # Three more things, and one of them taken back.
        _put(page, _cell(page, 4, 3), "2.50")
        _put(page, _text(page), "Rent for March")
        _cell(page, 2, 1).click()
        page.get_by_role("button", name="Add a row above").click()
        page.get_by_role("textbox", name="New row, Item").fill("Bank charge")
        page.keyboard.press("Enter")
        expect(page.locator(".texts tr.added")).to_contain_text("Bank charge")
        page.keyboard.press("Escape")
        page.keyboard.press("u")
        expect(page.locator(".texts tr.added")).to_have_count(0)
        _saved(page)
        expect(page.get_by_role("alert")).to_have_count(0)
        assert tab.errors == []
        page.close()

    with running(opened=opened, folder=kept) as app:
        tab = open_tab()
        page = _open(tab, app)
        expect(_cell(page, 3, 2)).to_contain_text("12.00")
        expect(_cell(page, 4, 3)).to_contain_text("2.50")
        expect(_text(page)).to_contain_text("Rent for March")
        expect(page.locator(".texts tr.added")).to_have_count(0)
        # The second figure gave a mark of its own, which is open; the answered
        # one is as it was left.
        expect(page.locator(".app")).to_contain_text("1 left as read")
        page.get_by_role("button", name="Download", exact=True).click()
        before = page.locator("dialog.take .before")
        expect(before).to_contain_text("With your 3 changes.")
        expect(before).to_contain_text("1 marked place that you left as read")
        markdown = _take(page, "markdown").decode()
        workbook = read_xlsx(_take(page, "xlsx"))
        with zipfile.ZipFile(io.BytesIO(_take(page, "csv"))) as zipped:
            findings = zipped.read("findings.csv").decode("utf-8-sig")

        for text in ("12.00", "2.50", "Rent for March", "Left as read by you"):
            assert text in markdown
        assert "Bank charge" not in markdown
        assert "Left as read by you" in findings
        said = [str(row[-1]) for row in workbook["Findings"].rows()]
        assert "Found after your changes; Left as read by you" in said
        assert tab.errors == []
        assert tab.violations() == []


def test_a_text_too_long_to_be_kept_is_said_and_the_rest_is_saved(
    open_tab: Open, tmp_path: Path
) -> None:
    with running(opened=_document(tmp_path), folder=tmp_path / "kept") as app:
        tab = open_tab()
        page = _open(tab, app)
        _put(page, _text(page), "y" * 200_001)
        note = page.get_by_role("alert")
        expect(note).to_contain_text("Page 1, paragraph: you had put yyy")
        expect(note).to_contain_text("longer than 200,000 characters")
        expect(note.get_by_role("button", name="Copy")).to_be_visible()
        expect(_text(page)).to_contain_text("Rent for Mrach")
        _put(page, _cell(page, 4, 3), "2.50")
        _saved(page)
        expect(note).to_contain_text("Your other changes are saved.")
        # Said on the list of documents too, and gone once closed.
        page.get_by_role("link", name="Documents").first.click()
        expect(page.get_by_role("alert")).to_contain_text("was kept")
        open_unsaved(page)
        page.get_by_role("button", name="Close").click()
        expect(page.get_by_role("alert")).to_have_count(0)
        # The one refused save is all that a browser has to say, where it says
        # that at all: Firefox writes no line for it.
        assert len(tab.errors) <= 1
        assert all("422" in error for error in tab.errors)


def test_the_numbers_agree_as_a_change_gives_a_mark_and_marks_are_settled(
    open_tab: Open, tmp_path: Path
) -> None:
    elements = [
        element(1, status="failed"),
        element(2, type="table", id="t1", text=_TABLE, text_format="html"),
    ]
    with running(opened=files(tmp_path, plain_pages(1), elements)) as app:
        tab = open_tab()
        page = _open(tab, app)
        heading = page.locator(".texts .folio")
        walk = page.locator(".dock .walk .at")
        header = page.locator(".masthead .status")
        expect(heading).to_contain_text("1 to look at")

        _put(page, _cell(page, 3, 2), "12.00")
        expect(heading).to_contain_text("2 to look at")
        expect(header).to_contain_text("2 places need a look")
        page.keyboard.press("Escape")
        page.keyboard.press("j")
        page.keyboard.press("j")
        expect(walk).to_have_text("2 of 2")
        # One answered, which leads to the other, then that: none is left to say.
        page.keyboard.press("a")
        expect(heading).to_contain_text("1 to look at")
        expect(header).to_contain_text("1 place was not read")
        expect(walk).to_have_text("1 of 2")
        page.keyboard.press("a")
        expect(heading).not_to_contain_text("to look at")
        expect(header).to_contain_text("Every mark is dealt with")
        page.keyboard.press("u")
        expect(heading).to_contain_text("1 to look at")
        # The mark of the change goes with it.
        page.keyboard.press("u")
        page.keyboard.press("u")
        expect(heading).to_contain_text("1 to look at")
        expect(header).to_contain_text("1 place was not read")
        page.keyboard.press("Escape")
        page.keyboard.press("j")
        expect(walk).to_have_text("1 of 1")
        assert tab.errors == []


def test_a_mark_of_a_change_is_counted_while_an_answer_is_saved(
    open_tab: Open, tmp_path: Path
) -> None:
    elements = [
        element(1, status="failed"),
        element(2, type="table", id="t1", text=_TABLE, text_format="html"),
    ]
    held: list[Route] = []

    def hold(route: Route) -> None:
        if route.request.method == "PUT":
            held.append(route)
        else:
            route.continue_()

    with running(opened=files(tmp_path, plain_pages(1), elements)) as app:
        page = _open(open_tab(), app)
        heading = page.locator(".texts .folio")
        walk = page.locator(".dock .walk .at")
        _put(page, _cell(page, 3, 2), "12.00")
        expect(heading).to_contain_text("2 to look at")
        page.keyboard.press("Escape")
        page.keyboard.press("j")
        page.keyboard.press("j")
        expect(walk).to_have_text("2 of 2")

        page.route("**/corrections", hold)
        page.keyboard.press("a")
        # The answer is on its way, and the mark that the change brought up
        # stands as it did: an answer changes no figure.
        expect(page.locator(".saving")).to_contain_text("Saving")
        expect(walk).to_have_text("1 of 2")
        expect(heading).to_contain_text("1 to look at")
        held[0].continue_()
        expect(page.locator(".saving")).to_have_text("Saved")
        expect(walk).to_have_text("1 of 2")
