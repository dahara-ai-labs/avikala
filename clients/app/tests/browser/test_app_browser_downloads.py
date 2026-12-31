"""Taking a document away in a real browser (task 14.9): the files are saved
under their names, hold what the screen says they hold, and nothing is asked of
another host; and the check of a corrected figure shows without a reload."""

import io
import json
import re
import zipfile
from pathlib import Path

import pytest
from playwright.sync_api import Page, Route, expect

from avikala.result import Result
from avikala_app.sources.recording import SAMPLES
from browser.conftest import Open, Tab
from browser.viewer_support import (
    assert_no_finding_of_axe,
    screenshots,
    shoot,
    typefaces_in,
)
from opened_support import element, files, plain_pages
from webapp_support import TOKEN, Running, running
from xlsx_reader import formulas, read_xlsx

_HOLDS = "The change is kept. Checked again: the figures add up."


def _open(tab: Tab, app: Running, document: str) -> Page:
    page = tab.page
    page.goto(f"{app.origin}/#token={TOKEN}&doc={document}")
    expect(page.locator(".app .masthead")).to_be_visible()
    expect(page.locator('.part[data-page="1"]').first).to_be_attached()
    typefaces_in(page)
    return page


def _clean(tab: Tab, app: Running) -> None:
    assert tab.errors == []
    assert tab.violations() == []
    assert [
        one.url
        for one in tab.requests
        if not one.url.startswith((app.origin, f"blob:{app.origin}"))
    ] == []


def _take(page: Page, name: str, button: str | None = None) -> tuple[str, bytes]:
    """Press the button of one format, and what the browser saved."""
    row = page.locator(f'dialog.take li[data-format="{name}"]')
    pressed = (
        row.get_by_role("button", name=button)
        if button
        else row.locator(".button.main")
    )
    with page.expect_download() as got:
        pressed.click()
    saved = got.value
    return saved.suggested_filename, Path(saved.path()).read_bytes()


def _correct(page: Page, row: int, column: int, text: str) -> None:
    page.locator(f'.part tr[data-row="{row}"] td[data-column="{column}"]').click()
    page.get_by_role("button", name="Change it").click()
    field = page.get_by_role("textbox", name="What the page says")
    field.fill(text)
    field.press("Enter")


def test_the_wrong_figure_is_put_right_and_the_document_taken_away(
    open_tab: Open, tmp_path: Path
) -> None:
    tab = open_tab()
    with running(folder=tmp_path) as app:
        page = _open(tab, app, "delivery")
        part = page.locator('.part[data-page="1"]', has=page.locator("table"))
        expect(part).to_contain_text("Does not add up")

        _correct(page, 4, 4, "48")

        # Without a reload the mark is gone, and it says that the figures hold.
        expect(page.locator(".dock .done")).to_contain_text(_HOLDS)
        expect(part).to_have_accessible_name(re.compile("adds up now"))
        expect(part).not_to_have_accessible_name(re.compile("does not add up"))
        expect(page.locator(".app")).not_to_contain_text("not checked since")
        # What is left to look at no longer counts the sum.
        expect(page.locator(".masthead")).to_contain_text("1 place was not read")
        expect(page.locator(".masthead")).not_to_contain_text("add up")

        # At the total that did not add up, the mark says so itself.
        total = next(
            one
            for one in json.loads(
                (SAMPLES / "delivery" / "pages" / "1.json").read_text("utf-8")
            )["findings"]
            if one["kind"] == "does_not_add_up"
        )
        row, column = total["rows"][0], total["columns"][0]
        page.locator(
            f'.part tr[data-row="{row}"] td[data-column="{column}"]'
        ).first.click()
        expect(page.locator(".dock")).to_contain_text("Adds up now")
        expect(page.locator(".dock")).to_contain_text(
            "Checked again: with your change, the figures add up."
        )

        page.get_by_role("button", name="Download").click()
        dialog = page.locator("dialog.take")
        expect(dialog.get_by_role("heading", level=2)).to_have_text("Take it with you.")
        expect(dialog.locator(".before")).to_contain_text(
            "A sample written by hand, not read by a recogniser."
        )
        expect(dialog.locator(".before")).to_contain_text("With your 1 change.")
        expect(dialog.locator(".before")).not_to_contain_text("does not add up")

        name, markdown = _take(page, "markdown")
        assert name == "delivery-note-4471.md"
        assert "<td>48</td>" in markdown.decode()
        name, workbook = _take(page, "xlsx")
        assert name == "delivery-note-4471.xlsx"
        assert read_xlsx(workbook)["Table 1"].value("D9") == 48
        assert formulas(workbook) == []
        name, zipped = _take(page, "xlsx", "CSV of the same tables")
        assert name == "delivery-note-4471 (CSV).zip"
        with zipfile.ZipFile(io.BytesIO(zipped)) as held:
            assert "corrections.csv" in held.namelist()
        name, result = _take(page, "json")
        assert name == "delivery-note-4471.json"
        assert result == (SAMPLES / "delivery" / "result.json").read_bytes()
        Result.model_validate_json(result)
        name, fixes = _take(page, "json", "Your changes")
        assert name == "delivery-note-4471 corrections.json"
        assert json.loads(fixes)["corrections"][0]["now"] == "48"

        dialog.get_by_role("button", name="As read").click()
        expect(dialog.locator(".before")).to_contain_text("does not add up")
        name, markdown = _take(page, "markdown")
        assert name == "delivery-note-4471 (as read).md"
        assert "<td>43</td>" in markdown.decode()
        _clean(tab, app)


def test_a_sound_invoice_has_nothing_marked_and_offers_what_it_holds(
    open_tab: Open,
) -> None:
    tab = open_tab()
    with running() as app:
        page = _open(tab, app, "invoice")
        expect(page.locator(".app")).not_to_contain_text("Does not add up")

        page.get_by_role("button", name="Download").click()
        dialog = page.locator("dialog.take")

        expect(dialog.locator("li[data-format]")).to_have_count(6)
        expect(dialog.locator(".before")).not_to_contain_text("does not add up")
        # No button for what the app does not have.
        expect(dialog).not_to_contain_text(re.compile("balance|statement check", re.I))
        # Nothing was changed: there is nothing to choose between, and no file
        # of changes.
        expect(dialog.locator(".version")).to_have_count(0)
        expect(dialog).not_to_contain_text("Your changes")
        _clean(tab, app)


def test_a_document_with_no_table_offers_no_excel_file(
    open_tab: Open, tmp_path: Path
) -> None:
    tab = open_tab()
    pages = plain_pages(1)
    opened = files(tmp_path, pages, [element(1, type="paragraph", text="A line.")])
    with running(opened=opened) as app:
        page = _open(tab, app, "opened")
        page.get_by_role("button", name="Download").click()
        dialog = page.locator("dialog.take")

        # Word, the PDF, the web page, the Markdown and the JSON.
        expect(dialog.locator("li[data-format]")).to_have_count(5)
        expect(dialog).to_contain_text("No table was read")
        _clean(tab, app)


def test_by_keyboard_alone(open_tab: Open, browser_name: str) -> None:
    tab = open_tab()
    # WebKit on a Mac reaches buttons with Option held.
    next_one = "Alt+Tab" if browser_name == "webkit" else "Tab"
    with running() as app:
        page = _open(tab, app, "delivery")
        button = page.get_by_role("button", name="Download", exact=True)
        button.focus()
        page.keyboard.press("Enter")
        dialog = page.locator("dialog.take")
        expect(dialog.locator("li[data-format]")).to_have_count(6)
        # A file is taken with Tab and Enter, and the screen is left with Escape.
        for _ in range(12):
            if page.evaluate(
                "document.activeElement.closest('li')?.dataset.format === 'xlsx'"
            ):
                break
            page.keyboard.press(next_one)
        with page.expect_download() as got:
            page.keyboard.press("Enter")
        assert got.value.suggested_filename == "delivery-note-4471.xlsx"
        expect(dialog.locator(".saved")).to_contain_text("delivery-note-4471.xlsx")
        page.keyboard.press("Escape")
        expect(dialog).to_have_count(0)
        expect(button).to_be_focused()
        _clean(tab, app)


def test_what_is_typed_is_saved_before_the_files_are_made(
    open_tab: Open, tmp_path: Path
) -> None:
    tab = open_tab()
    with running(folder=tmp_path) as app:
        page = _open(tab, app, "delivery")
        page.locator('.part tr[data-row="4"] td[data-column="4"]').click()
        page.get_by_role("button", name="Change it").click()
        page.get_by_role("textbox", name="What the page says").fill("48")

        page.get_by_role("button", name="Download", exact=True).click()

        expect(page.locator("dialog.take .before")).to_contain_text(
            "With your 1 change."
        )
        _, markdown = _take(page, "markdown")
        assert "<td>48</td>" in markdown.decode()
        _clean(tab, app)


@pytest.mark.parametrize("width", [390, 800, 1200])
@pytest.mark.parametrize("scheme", ["light", "dark"])
def test_the_screen_fits_and_reads(
    open_tab: Open,
    tmp_path: Path,
    browser_name: str,
    width: int,
    scheme: str,
) -> None:
    tab = open_tab(width=width, height=844, color_scheme=scheme)
    with running(folder=tmp_path) as app:
        page = _open(tab, app, "delivery")
        shoot(tab, screenshots(browser_name, f"download-{width}-{scheme}-before"))
        page.get_by_role("button", name="Download", exact=True).click()
        dialog = page.locator("dialog.take")
        expect(dialog.locator("li[data-format]")).to_have_count(6)

        assert dialog.evaluate("(box) => box.scrollWidth <= box.clientWidth")
        assert page.evaluate(
            "document.documentElement.scrollWidth <= window.innerWidth"
        )
        shoot(tab, screenshots(browser_name, f"download-{width}-{scheme}"))
        assert_no_finding_of_axe(tab)
        _clean(tab, app)


@pytest.mark.parametrize("kind", ["markdown", "json"])
def test_a_file_that_cannot_be_made_is_said_where_it_can_be_seen(
    open_tab: Open, kind: str
) -> None:
    tab = open_tab(width=390, height=700)
    with running() as app:
        page = _open(tab, app, "invoice")
        page.route(
            f"**/downloads/{kind}*",
            lambda route: route.fulfill(
                status=500, json={"error": "It took too long."}
            ),
        )
        page.get_by_role("button", name="Download").click()
        row = page.locator(f'dialog.take li[data-format="{kind}"]')
        row.locator(".button.main").click()

        alert = page.get_by_role("alert").filter(has_text="It took too long.")
        expect(alert).to_be_in_viewport(ratio=1)
        expect(alert).to_have_count(1)


def test_closing_the_screen_while_a_file_is_made_does_not_lose_it(
    open_tab: Open,
) -> None:
    tab = open_tab()
    with running() as app:
        page = _open(tab, app, "invoice")
        held = _holding_one(page, "**/downloads/markdown*")
        page.get_by_role("button", name="Download").click()
        row = page.locator('dialog.take li[data-format="markdown"]')
        row.locator(".button.main").click()
        for _ in range(200):
            if held:
                break
            page.wait_for_timeout(20)
        page.keyboard.press("Escape")
        expect(page.locator("dialog.take")).to_have_count(0)

        with page.expect_download() as got:
            held[0].continue_()

        assert got.value.suggested_filename.endswith(".md")


def test_a_file_that_fails_after_the_screen_was_closed_is_said_without_the_focus(
    open_tab: Open,
) -> None:
    tab = open_tab()
    with running() as app:
        page = _open(tab, app, "invoice")
        held = _holding_one(page, "**/downloads/markdown*")
        page.get_by_role("button", name="Download").click()
        row = page.locator('dialog.take li[data-format="markdown"]')
        row.locator(".button.main").click()
        for _ in range(200):
            if held:
                break
            page.wait_for_timeout(20)
        page.keyboard.press("Escape")
        # And one goes on to put a figure right.
        page.locator('.part tr[data-row="2"] td[data-column="2"]').click()
        page.get_by_role("button", name="Change it").click()
        field = page.get_by_role("textbox", name="What the page says")
        field.fill("ab")

        held[0].fulfill(status=500, json={"error": "It took too long."})

        said = page.get_by_role("alert").filter(has_text="could not be made")
        expect(said).to_contain_text("It took too long.")
        expect(page.locator("dialog[open]")).to_have_count(0)
        expect(field).to_be_focused()
        page.keyboard.type("c")
        expect(field).to_have_value("abc")
        # The screen is a press away, and says it too.
        field.press("Escape")
        said.get_by_role("button", name="Open downloads").click()
        dialog = page.locator("dialog.take")
        expect(dialog.get_by_role("alert")).to_contain_text("It took too long.")
        expect(said.filter(has_text="A file of")).to_have_count(0)


def test_the_word_of_a_file_not_made_stays_on_the_list_until_closed(
    open_tab: Open,
) -> None:
    tab = open_tab()
    with running() as app:
        page = _open(tab, app, "invoice")
        held = _holding_one(page, "**/downloads/markdown*")
        page.get_by_role("button", name="Download").click()
        page.locator('dialog.take li[data-format="markdown"] .button.main').click()
        for _ in range(200):
            if held:
                break
            page.wait_for_timeout(20)
        page.keyboard.press("Escape")
        page.goto(f"{app.origin}/#")
        expect(page.locator(".home")).to_be_visible()
        expect(page.locator("dialog.take")).to_have_count(0)

        held[0].fulfill(status=500, json={"error": "It took too long."})

        said = page.get_by_role("alert").filter(has_text="could not be made")
        expect(said).to_contain_text("It took too long.")
        expect(said.get_by_role("link", name="Open the document")).to_be_visible()
        said.get_by_role("button", name="Close").click()
        expect(said).to_have_count(0)


def _holding_one(page: Page, pattern: str) -> list[Route]:
    """The first fetch of ``pattern``, held until it is let through."""
    held: list[Route] = []
    page.route(pattern, held.append)
    return held


def test_going_back_from_the_document_closes_its_screen(open_tab: Open) -> None:
    tab = open_tab()
    with running() as app:
        page = _open(tab, app, "invoice")
        page.get_by_role("button", name="Download").click()
        expect(page.locator("dialog.take")).to_be_visible()

        # As with the browser's own button, which the screen does not stop.
        page.evaluate("location.hash = ''")

        expect(page.locator(".home")).to_be_visible()
        expect(page.locator("dialog.take")).to_have_count(0)
    assert tab.errors == []


def test_a_double_click_on_download_opens_one_screen(
    open_tab: Open, tmp_path: Path
) -> None:
    opened = files(tmp_path, plain_pages(1), [element(0, text="Rent for April")])
    tab = open_tab()
    with running(opened=opened) as app:
        page = _open(tab, app, "opened")
        page.get_by_role("button", name="Download").dblclick()

        expect(page.locator("dialog.take li").first).to_be_visible()
        expect(page.locator("dialog.take")).to_have_count(1)
        page.keyboard.press("Escape")
        expect(page.locator("dialog.take")).to_have_count(0)
        # And it opens again.
        page.get_by_role("button", name="Download").click()
        expect(page.locator("dialog.take")).to_have_count(1)
        _clean(tab, app)


def _everything(folder: Path) -> tuple[Path, Path]:
    """A document with all that gives a row: a table, a picture and a part that
    was not read."""
    table = (
        "<table><tr><td>Item</td><td>Sum</td></tr>"
        "<tr><td>Tea</td><td>4</td></tr></table>"
    )
    elements = [
        element(1, type="paragraph", text="A line."),
        element(2, type="table", text=table, text_format="html"),
        element(3, type="figure", text="", layout_label="chart"),
        element(4, status="failed"),
    ]
    return files(folder, plain_pages(1), elements)


# Each row of the files, and the screen it stands on: how high its foot is.
_FEET = """(dialog) => [...dialog.querySelectorAll('li[data-format]')].map(
  (row) => [row.dataset.format, row.getBoundingClientRect().bottom])"""


@pytest.mark.parametrize("size", [(1280, 800), (390, 844)], ids=["wide", "phone"])
@pytest.mark.parametrize("scheme", ["light", "dark"])
def test_what_there_is_to_take_is_seen_at_one_look(
    open_tab: Open,
    tmp_path: Path,
    browser_name: str,
    size: tuple[int, int],
    scheme: str,
) -> None:
    width, height = size
    tab = open_tab(width=width, height=height, color_scheme=scheme)
    with running(opened=_everything(tmp_path)) as app:
        page = _open(tab, app, "opened")
        page.get_by_role("button", name="Download", exact=True).click()
        dialog = page.locator("dialog.take")
        expect(dialog.locator("li[data-format]")).to_have_count(7)
        typefaces_in(page)
        shoot(tab, screenshots(browser_name, f"take-all-{width}-{scheme}"))

        feet = dict(dialog.evaluate(_FEET))
        assert list(feet) == [
            "docx",
            "pdf",
            "html",
            "xlsx",
            "markdown",
            "pictures",
            "json",
        ]
        if width == 1280:
            # All of them, without scrolling.
            assert max(feet.values()) <= height - 16, feet
        else:
            # The first group whole, and the second begun.
            assert feet["html"] <= height, feet
            top = dialog.locator('li[data-format="xlsx"]').bounding_box()
            assert top
            assert top["y"] < height, top
        assert dialog.evaluate("(box) => box.scrollWidth <= box.clientWidth")
        assert_no_finding_of_axe(tab)
        _clean(tab, app)


def test_the_word_file_and_the_web_page_are_taken_and_open_quietly(
    open_tab: Open, tmp_path: Path
) -> None:
    tab = open_tab()
    with running(opened=_everything(tmp_path)) as app:
        page = _open(tab, app, "opened")
        page.get_by_role("button", name="Download", exact=True).click()
        dialog = page.locator("dialog.take")

        name, word = _take(page, "docx")
        assert name == "statement.docx"
        with zipfile.ZipFile(io.BytesIO(word)) as held:
            assert "word/document.xml" in held.namelist()
        expect(dialog.locator(".saved")).to_contain_text("statement.docx")
        name, web = _take(page, "html")
        assert name == "statement.html"
        _clean(tab, app)

    # The web page on its own, with nothing to fetch and nothing to run.
    saved = tmp_path / name
    saved.write_bytes(web)
    alone = open_tab().page
    asked: list[str] = []
    alone.on("request", lambda request: asked.append(request.url))
    alone.goto(saved.as_uri())
    expect(alone.locator("body")).to_contain_text("A line.")
    expect(alone.locator("table")).to_be_visible()
    expect(alone.locator("img")).to_have_count(1)
    assert alone.locator("img").evaluate("(one) => one.naturalWidth > 0")
    assert [url for url in asked if not url.startswith(("file:", "data:"))] == []
    assert alone.locator("script").count() == 0
