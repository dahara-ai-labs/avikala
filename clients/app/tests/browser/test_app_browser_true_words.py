"""What the page says is so: of a mark that one's own change brought up, of the
original typed back, of a new line, and of an app that keeps nothing or was given
a document."""

import re
import sys
from pathlib import Path

from playwright.sync_api import Locator, Page, Route, expect

from avikala_app.engine import EngineAddress
from browser.conftest import Open, Tab
from browser.viewer_support import typefaces_in
from document_support import STANDIN_READING, a_page, scripted
from engine_support import standin_engine
from library_support import post, read, taken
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
        expect(dock).to_contain_text("The app found this with your changes counted in.")
        expect(dock).not_to_contain_text("when it read the page")
        page.keyboard.press("v")
        one = page.locator(".one-view")
        expect(one).to_contain_text("The app found this with your changes counted in.")
        expect(one).not_to_contain_text("when it read the page")


def test_the_original_typed_back_is_not_said_to_be_a_change_that_is_kept(
    open_tab: Open, tmp_path: Path
) -> None:
    with running(opened=_given(tmp_path)) as app:
        page = _open(open_tab(), app)
        for at, other, first in (
            (_text(page), "Rent for Mrach", "Rent for March"),
            (_figure(page), "11.00", "10.00"),
        ):
            _type(page, at, other)
            expect(page.locator("body")).to_contain_text("The change is kept.")
            _type(page, at, first)

            expect(page.locator(".done").first).to_have_text(
                "Back to what was read: no change of yours is kept there."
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
    # No way is offered that cannot lead anywhere, and nothing is said to be on
    # its way to being saved.
    expect(page.get_by_role("button", name="Try again")).to_have_count(0)
    expect(page.locator(".dock")).to_contain_text("not saved, and cannot be")
    expect(page.locator("body")).not_to_contain_text("not saved yet")
    page.get_by_role("link", name="Documents").first.click()
    says_so(page.locator(".home"))
    expect(page.locator(".home")).to_contain_text("are not saved, and cannot be")
    expect(page.locator("body")).not_to_contain_text("not saved yet")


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


def test_a_key_that_still_waits_is_taken_back_by_download(
    open_tab: Open, tmp_path: Path
) -> None:
    tab = open_tab()
    held: list[Route] = []
    with running(opened=_given(tmp_path)) as app:
        page = tab.page
        # What was changed before is long in coming.
        late = re.compile(r".*/corrections$")
        waiting = [True]
        page.route(
            late,
            lambda route: held.append(route) if waiting[0] else route.continue_(),
        )
        _open(tab, app)
        _figure(page).click()
        page.keyboard.press("e")
        page.get_by_role("button", name="Download").first.click()
        waiting[0] = False
        for route in held:
            route.continue_()
        dialog = page.get_by_role("dialog")
        expect(dialog.get_by_role("button", name="Download").first).to_be_visible()

        expect(page.locator(".edit")).to_have_count(0)
        assert tab.errors == []


def test_the_files_of_a_document_that_was_deleted_say_that_it_was(
    open_tab: Open, tmp_path: Path
) -> None:
    said = "It was deleted in another window."
    tab = open_tab()
    with (
        standin_engine() as engine,
        running(
            EngineAddress(engine.url),
            folder=tmp_path,
            command=[sys.executable, STANDIN_READING],
        ) as app,
    ):
        content = scripted([{"open": True}, *a_page(1), {"finish": True}])
        document = taken(app, content)
        read(app, document)
        page = tab.page
        page.goto(f"{app.origin}/#token={TOKEN}&doc={document}")
        take = page.get_by_role("button", name="Download").first
        take.click()
        dialog = page.get_by_role("dialog")
        markdown = dialog.locator('li[data-format="markdown"] .button.main')
        expect(markdown).to_be_visible()

        assert post(app, f"/api/documents/{document}", "DELETE").status == 204
        markdown.click()
        expect(dialog.get_by_role("alert")).to_contain_text(said)


def test_a_total_put_right_beside_a_table_left_unsummed_runs_nothing_short(
    open_tab: Open, tmp_path: Path
) -> None:
    # An invoice with its details, a table of amounts with no total, and the one
    # with the total, which was misread.
    head = "<tr><th>{}</th><th>{}</th></tr>"
    row = "<tr><td>{}</td><td>{}</td></tr>"
    made = [
        [("Charge", "Amount"), ("Freight", "5.00"), ("Packing", "2.50")],
        [("Item", "Amount"), ("Rice", "10.00"), ("Oil", "20.00"), ("Total", "31.00")],
    ]
    elements = [
        element(
            at,
            type="table",
            id=f"t{at}",
            text="<table>"
            + head.format(*rows[0])
            + "".join(row.format(*each) for each in rows[1:])
            + "</table>",
            text_format="html",
        )
        for at, rows in enumerate(made, 1)
    ]
    with running(opened=files(tmp_path, plain_pages(1), elements)) as app:
        page = _open(open_tab(), app)
        total = page.locator('.texts table [data-row="4"][data-column="2"]').first
        _type(page, total, "30.00")

        expect(page.locator(".done").first).to_contain_text("the figures add up")
        expect(page.locator("body")).to_contain_text("no stated total was recognised")
        expect(page.locator("body")).not_to_contain_text("did not run again")
        page.reload()
        dock = page.locator(".dock")
        expect(dock).to_contain_text("no stated total was recognised")
        expect(page.locator("body")).not_to_contain_text("did not run again")


def test_a_mark_that_a_change_took_away_is_not_said_any_more(
    open_tab: Open, tmp_path: Path
) -> None:
    # A row that may be a subtotal leaves the total unjudged until it is put right.
    rows = [("Rice", "10.00"), ("Oil", "20.00"), ("Salt", "30.00")]
    rows += [("Sugar", "40.00"), ("Total", "110.00")]
    text = (
        "<table><tr><th>Item</th><th>Amount</th></tr>"
        + "".join(f"<tr><td>{item}</td><td>{amount}</td></tr>" for item, amount in rows)
        + "</table>"
    )
    elements = [element(1, type="table", id="t1", text=text, text_format="html")]
    with running(opened=files(tmp_path, plain_pages(1), elements)) as app:
        page = _open(open_tab(), app)
        total = page.locator('.texts table [data-row="6"][data-column="2"]').first
        dock = page.locator(".dock")
        total.click()
        expect(dock).to_contain_text("could not be judged")
        _type(page, total, "100.00")

        expect(dock).to_contain_text("Its table was checked again.")
        expect(dock).not_to_contain_text("could not be judged")
        expect(dock).not_to_contain_text("not again since")


def test_a_press_is_answered_though_the_check_answers_while_it_is_held(
    open_tab: Open, tmp_path: Path
) -> None:
    held: list[Route] = []
    # Its total is wrong as it was read, and stays wrong with what is typed.
    wrong = _TABLE.replace("<td>30.00</td>", "<td>31.00</td>")
    elements = [element(1, type="table", id="t1", text=wrong, text_format="html")]
    with running(opened=files(tmp_path, plain_pages(1), elements)) as app:
        page = _open(open_tab(), app)
        page.route("**/corrections/checked", held.append)
        _type(page, _figure(page), "12.00")
        page.locator(".masthead .status").click()
        panel = page.locator(".found-panel")
        entry = panel.locator(".found-item").first
        # What has not run again is said above the entry, until the check answers.
        expect(panel.locator(".unchecked")).to_be_visible()
        box = entry.bounding_box()
        assert box is not None
        page.mouse.move(box["x"] + 40, box["y"] + 12)
        page.mouse.down()
        with page.expect_response("**/corrections/checked") as answered:
            held[0].continue_()
        answered.value.finished()
        page.wait_for_timeout(100)
        page.mouse.up()

        # The press went to what it was on, and then the answer is drawn.
        expect(panel).to_have_count(0)
        expect(page.locator(".dock")).to_contain_text("Does not add up")
        page.locator(".masthead .status").click()
        expect(panel.locator(".unchecked")).to_have_count(0)


def test_an_answered_mark_says_in_plain_words_what_it_was_found_in(
    open_tab: Open,
) -> None:
    with running() as app:
        page = _open(open_tab(), app, "statement")
        page.keyboard.press("j")
        page.keyboard.press("a")
        page.keyboard.press("k")

        dock = page.locator(".dock")
        expect(dock.locator("h2")).to_have_text("Left as read")
        expect(dock).to_contain_text("The app found this when it read the page.")


def test_after_the_keys_are_closed_the_arrows_walk_the_parts_again(
    open_tab: Open,
) -> None:
    with running() as app:
        page = _open(open_tab(), app, "statement")
        page.get_by_role("button", name="Keys").click()
        expect(page.locator("dialog.keys")).to_be_visible()
        page.keyboard.press("Escape")
        expect(page.locator("dialog.keys")).to_be_hidden()
        page.keyboard.press("ArrowDown")

        expect(page.locator(".part.chosen")).to_have_count(1)


def test_a_sign_says_that_text_is_reordered_only_of_what_reorders(
    open_tab: Open, tmp_path: Path
) -> None:
    elements = [element(1, text="in\u00advoice \u200bno \u202e12")]
    with running(opened=files(tmp_path, plain_pages(1), elements)) as app:
        page = _open(open_tab(), app)
        signs = page.locator(".texts .part .control")

        expect(signs).to_have_text(["U+00AD", "U+200B", "RLO"])
        expect(signs.nth(0)).to_have_attribute(
            "title", "A character that is not seen, U+00AD"
        )
        expect(signs.nth(1)).to_have_attribute(
            "title", "A character that is not seen, U+200B"
        )
        expect(signs.nth(2)).to_have_attribute(
            "title", "An invisible character that reorders text"
        )
