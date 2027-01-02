"""Naming the language of a document in the page (#388): where it is given, at the
document, at a mark and when it is asked; with what was typed kept, and nothing
claimed of words that no check reads."""

import json
import re
import sys
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import pytest
from playwright.sync_api import Locator, Page, Route, expect

pytest.importorskip("termios", reason="documents are read in processes of POSIX means")

from avikala_app import language
from avikala_app.engine import EngineAddress
from browser.conftest import Open, Tab
from browser.viewer_support import (
    assert_no_finding_of_axe,
    open_document,
    screenshots,
    shoot,
)
from document_support import STANDIN_READING, scripted
from engine_support import standin_engine
from library_support import read, taken
from webapp_support import TOKEN, Running, running

_COMMAND = [sys.executable, STANDIN_READING]

BENGALI = "আমাদের দেশের প্রতিটি গ্রামে একটি করে পাঠাগার থাকা দরকার বলে মনে করি"
HINDI = "हमारे देश के हर गाँव में एक पुस्तकालय होना चाहिए ऐसा हम मानते हैं"
ENGLISH = "The committee met on Tuesday and agreed the accounts of the year."
ONE_HINDI = (BENGALI, BENGALI, BENGALI, HINDI)
TWO = (BENGALI, BENGALI, BENGALI, HINDI, HINDI)
CAUTION = "Nothing was marked"
_WIDE = "document.documentElement.scrollWidth <= window.innerWidth"


def a_document(*texts: str) -> bytes:
    elements = [
        {
            "id": f"p1-{at}",
            "type": "paragraph",
            "page": 1,
            "layout_label": "text",
            "bounding_box": [0.1, 0.02 * at, 0.9, 0.02 * at + 0.015],
            "reading_order": at,
            "status": "succeeded",
            "text": text,
        }
        for at, text in enumerate(texts, 1)
    ]
    return scripted(
        [{"open": True}, {"elements": elements}, {"done": 1}, {"finish": True}]
    )


@contextmanager
def app_with(**options: Any) -> Generator[Running]:
    with standin_engine() as engine:
        options.setdefault("command", _COMMAND)
        # The app's own wait for the letters, and not the tests' long one.
        options.setdefault("language_wait", language.WAIT)
        with running(EngineAddress(engine.url), **options) as app:
            yield app


def a_read(app: Running, *texts: str) -> str:
    id_ = taken(app, a_document(*texts), "scan.pdf")
    read(app, id_)
    return id_


def remember(app: Running, code: str) -> None:
    """The language as one that was chosen before."""
    answer = app.call(
        "/api/languages",
        method="PUT",
        headers=[("Origin", app.origin), ("Content-Type", "application/json")],
        body=json.dumps({"language": code}).encode(),
    )
    assert answer.status == 204


def home(tab: Tab, app: Running) -> Page:
    page = tab.page
    page.goto(f"{app.origin}/#token={TOKEN}")
    expect(page.get_by_role("heading", name="Drop a document here.")).to_be_visible()
    return page


def line(page: Page) -> Locator:
    return page.locator(".language-line:visible")


def change(page: Page) -> Locator:
    return page.get_by_role("button", name="Change the language").first


def listed(page: Page) -> Locator:
    return page.locator("dialog.languages li button")


def choose_by_keys(page: Page, typed: str) -> None:
    search = page.get_by_role("searchbox", name="Search for a language")
    expect(search).to_be_focused()
    page.keyboard.type(typed)
    page.keyboard.press("Enter")
    expect(page.locator("dialog.languages")).to_have_count(0)


def from_the_menu(page: Page, words: str) -> None:
    page.get_by_role("button", name="More", exact=True).click()
    page.get_by_role("button", name=words).click()


def files_of(tmp_path: Path) -> list[str]:
    written: list[str] = []
    for number, text in enumerate((HINDI, BENGALI)):
        path = tmp_path / f"page-{number}.pdf"
        path.write_bytes(a_document(BENGALI, BENGALI, text))
        written.append(str(path))
    return written


def said_of_given(tab: Tab) -> list[tuple[str | None, str | None]]:
    return [
        (
            one.headers.get("x-document-language"),
            one.headers.get("x-document-language-remembered"),
        )
        for one in tab.requests
        if one.method == "POST" and one.url.endswith("/api/documents")
    ]


def test_the_language_chosen_where_documents_are_given_holds_for_all_given(
    open_tab: Open, browser_name: str, tmp_path: Path
) -> None:
    tab = open_tab()
    with app_with() as app:
        page = home(tab, app)
        expect(line(page)).to_contain_text("Language: not named")
        change(page).click()
        expect(page.locator("dialog.languages")).to_contain_text(
            "Which language are your documents in? Parts that come back in other "
            "letters are then marked. It does not change how well they are read."
        )
        # "Not named", English, Hindi, Bengali, then by name.
        expect(listed(page).nth(0)).to_have_text("Not named")
        expect(listed(page).nth(1)).to_have_text("English")
        expect(listed(page).nth(2)).to_contain_text("Hindi")
        expect(listed(page).nth(3)).to_contain_text("Bengali")
        expect(listed(page).last).to_have_text("More than one language")
        assert_no_finding_of_axe(tab)
        choose_by_keys(page, "ব")
        expect(line(page)).to_contain_text("Language: বাংলা Bengali")
        expect(change(page)).to_be_focused()

        page.locator("#file").set_input_files(files_of(tmp_path))
        expect(page.locator(".name h1")).to_be_visible()
        assert said_of_given(tab) == [("bn", None), ("bn", None)]

        # Loaded again, it is offered, and said to be remembered.
        page = home(tab, app)
        expect(line(page)).to_contain_text("Language: বাংলা Bengali")
        page.locator("#file").set_input_files(files_of(tmp_path)[:1])
        expect(page.locator(".name h1")).to_be_visible()
        assert said_of_given(tab)[-1] == ("bn", "1")
    assert tab.errors == []


@pytest.mark.parametrize("typed", ["ben", "bangla", "Bengali"])
def test_it_is_found_by_its_names_and_code(
    open_tab: Open, browser_name: str, typed: str
) -> None:
    tab = open_tab()
    with app_with() as app:
        page = home(tab, app)
        change(page).click()
        page.keyboard.type(typed)
        expect(listed(page)).to_have_count(1)
        expect(listed(page)).to_contain_text("বাংলা")
        page.keyboard.press("Escape")
        expect(page.locator("dialog.languages")).to_have_count(0)
        expect(line(page)).to_contain_text("not named")


def test_one_not_read_well_yet_says_so_before_a_document_is_read(
    open_tab: Open, browser_name: str
) -> None:
    tab = open_tab()
    with app_with() as app:
        page = home(tab, app)
        change(page).click()
        page.keyboard.type("guj")
        expect(listed(page)).to_contain_text("Cannot be read well yet.")
        page.keyboard.press("Enter")
        expect(line(page)).to_contain_text(
            "Gujarati cannot be read well yet. Much of the text will be wrong, often "
            "in other letters, and not all of it will be marked."
        )


def test_named_at_the_document_it_is_marked_and_the_mark_offers_to_change_it(
    open_tab: Open, browser_name: str
) -> None:
    tab = open_tab()
    with app_with() as app:
        id_ = a_read(app, *ONE_HINDI)
        page = open_document(tab, app, id_)
        expect(page.locator(".dock h2")).to_have_text(CAUTION)
        expect(page.locator(".dock")).to_contain_text("No check reads the words")
        expect(line(page)).to_contain_text("Language: not named")
        change(page).press("Enter")
        expect(page.locator("dialog.languages")).to_contain_text(
            "Which language is this document in?"
        )
        choose_by_keys(page, "bn")

        expect(page.locator(".dock h2")).to_have_text("One place needs a look")
        expect(line(page)).to_contain_text("বাংলা Bengali")
        page.keyboard.press("j")
        expect(page.locator(".dock h2")).to_have_text("Doubtful")
        expect(page.locator(".dock .reason")).to_contain_text("Devanagari")
        dock = page.locator(".dock")
        expect(dock.get_by_role("button", name="Right as read")).to_be_visible()
        assert_no_finding_of_axe(tab)
        shoot(tab, screenshots(browser_name, "language-mark-1440-light"))
        dock.get_by_role("button", name="Change the language").click()
        choose_by_keys(page, "hi")
        # The other parts are the ones in other letters now; the mark is another.
        expect(page.locator(".thumb")).to_have_attribute(
            "aria-label", "Page 1, 3 places need a look"
        )
        expect(page.locator(".dock h2")).not_to_have_text("Doubtful")
        page.get_by_role("link", name="Documents").click()
        entry = page.get_by_role("region", name="Your documents")
        expect(entry).to_contain_text("3 places need a look")
    assert tab.errors == []


def test_the_list_says_that_nothing_was_marked(
    open_tab: Open, browser_name: str
) -> None:
    tab = open_tab()
    with app_with() as app:
        a_read(app, BENGALI, BENGALI)
        page = home(tab, app)
        entry = page.get_by_role("region", name="Your documents")
        expect(entry).to_contain_text(CAUTION)
        expect(entry).not_to_contain_text("No problem found")


def test_what_was_typed_is_kept_as_the_language_changes(
    open_tab: Open, browser_name: str
) -> None:
    tab = open_tab()
    with app_with() as app:
        id_ = a_read(app, *([BENGALI] * 30 + [HINDI]))
        page = open_document(tab, app, id_)
        page.locator('.part[data-page="1"][data-at="20"]').click()
        page.keyboard.press("e")
        field = page.locator(".edit")
        expect(field).to_be_focused()
        field.fill("কিছু নতুন কথা এখানে লেখা হল")
        where = page.locator(".texts").evaluate("(node) => node.scrollTop")
        assert where > 0
        # Still in the field as the list is opened from the menu.
        from_the_menu(page, "Language: not named")
        choose_by_keys(page, "bn")

        expect(line(page)).to_have_count(0)  # The part is still chosen.
        expect(page.locator(".part[data-page='1'][data-at='20']")).to_contain_text(
            "কিছু নতুন কথা"
        )
        page.get_by_role("button", name="More", exact=True).click()
        expect(page.get_by_role("button", name="Language: Bengali")).to_be_visible()
        assert page.locator(".texts").evaluate("(node) => node.scrollTop") == where
        kept = json.loads(app.call(f"/api/documents/{id_}/corrections").body)
        assert [one["now"] for one in kept["corrections"]] == ["কিছু নতুন কথা এখানে লেখা হল"]
    assert tab.errors == []


def test_an_answer_that_cannot_be_saved_holds_the_language_back(
    open_tab: Open, browser_name: str
) -> None:
    tab = open_tab()
    with app_with() as app:
        id_ = a_read(app, *ONE_HINDI)
        page = open_document(tab, app, id_)
        change(page).click()
        # The page comes anew with the marks of the language: an answer is given to
        # what is there then.
        with page.expect_response(re.compile(r"/pages/1$")):
            choose_by_keys(page, "bn")
        expect(page.locator(".dock h2")).to_have_text("One place needs a look")

        def refused(route: Route) -> None:
            if route.request.method == "PUT":
                route.fulfill(status=507, json={"error": "there is no room left."})
            else:
                route.continue_()

        page.route(re.compile(r"/corrections$"), refused)
        page.keyboard.press("j")
        expect(page.locator(".dock h2")).to_have_text("Doubtful")
        page.keyboard.press("a")
        expect(page.get_by_role("alert")).to_contain_text("there is no room left")
        from_the_menu(page, "Language: Bengali")
        choose_by_keys(page, "not named")
        asked = page.locator("dialog.ask")
        expect(asked).to_contain_text("Not all of what you typed is saved yet.")
        asked.get_by_role("button", name="Not yet").click()
        put = [one for one in tab.requests if one.url.endswith("/language")]
        assert len(put) == 1
        # Saved after all, the language changes.
        page.unroute(re.compile(r"/corrections$"))
        page.get_by_role("button", name="Try again").click()
        expect(page.get_by_role("alert")).to_have_count(0)
        from_the_menu(page, "Language: Bengali")
        choose_by_keys(page, "not named")
        expect(page.locator(".thumb")).to_have_attribute("aria-label", "Page 1")
        kept = json.loads(app.call(f"/api/documents/{id_}/corrections").body)
        assert [one["looked_at"] for one in kept["corrections"]] == [True]


def test_the_question_is_asked_once_and_takes_no_focus(
    open_tab: Open, browser_name: str
) -> None:
    tab = open_tab()
    with app_with() as app:
        id_ = a_read(app, *TWO)
        page = open_document(tab, app, id_)
        asked = page.locator(".asks")
        expect(asked).to_contain_text(
            "The text is in two kinds of letters, Bengali and Devanagari. "
            "Which language is the document in?"
        )
        expect(asked.get_by_role("button", name="বাংলা Bengali")).to_be_visible()
        expect(asked.get_by_role("button", name="हिन्दी Hindi")).to_be_visible()
        assert page.evaluate("document.activeElement === document.body")
        assert_no_finding_of_axe(tab)
        shoot(tab, screenshots(browser_name, "language-asked-1440-light"))
        asked.get_by_role("button", name="Another…").click()
        expect(listed(page).nth(1)).to_contain_text("Bengali")
        expect(listed(page).nth(2)).to_contain_text("Assamese")
        page.keyboard.press("Escape")
        asked.get_by_role("button", name="Close the question").click()
        expect(page.locator(".asks")).to_have_count(0)
        page.reload()
        expect(page.locator(".desk")).to_be_visible()
        expect(page.locator(".dock h2")).to_have_text(CAUTION)
        expect(page.locator(".asks")).to_have_count(0)


def test_answering_the_question_marks_the_parts(
    open_tab: Open, browser_name: str
) -> None:
    tab = open_tab()
    with app_with() as app:
        id_ = a_read(app, *TWO)
        page = open_document(tab, app, id_)
        page.locator(".asks").get_by_role("button", name="বাংলা Bengali").click()
        expect(page.locator(".asks")).to_have_count(0)
        expect(page.locator(".dock h2")).to_have_text("Two places need a look")


def test_a_remembered_language_taken_for_english_is_said_quietly(
    open_tab: Open, browser_name: str
) -> None:
    tab = open_tab()
    with app_with() as app:
        remember(app, "bn")
        id_ = a_read(app, f"{ENGLISH} " * 3)
        page = open_document(tab, app, id_)
        expect(page.locator(".dock h2")).to_have_text("No problem found")
        expect(line(page)).to_contain_text("Language: not named")
        expect(line(page)).to_contain_text("nearly all of this is in Latin letters")
        change(page).click()
        choose_by_keys(page, "bn")
        expect(page.locator(".dock h2")).to_have_text("One place needs a look")


@pytest.mark.parametrize("scheme", ["light", "dark"])
def test_the_list_and_the_question_fit_a_narrow_screen(
    open_tab: Open, browser_name: str, scheme: str
) -> None:
    tab = open_tab(width=320, height=640, color_scheme=scheme)
    with app_with() as app:
        id_ = a_read(app, *TWO)
        page = home(tab, app)
        assert page.evaluate(_WIDE)
        change(page).click()
        dialog = page.locator("dialog.languages")
        assert dialog.evaluate("(node) => node.scrollWidth <= node.clientWidth")
        assert dialog.bounding_box() == {"x": 0, "y": 0, "width": 320, "height": 640}
        assert_no_finding_of_axe(tab)
        shoot(tab, screenshots(browser_name, f"language-list-320-{scheme}"))
        page.keyboard.press("Escape")

        open_document(tab, app, id_)
        expect(page.locator(".asks")).to_be_visible()
        assert page.evaluate(_WIDE)
        assert_no_finding_of_axe(tab)
        shoot(tab, screenshots(browser_name, f"language-asked-320-{scheme}"))
        page.locator(".asks").get_by_role("button", name="Another…").click()
        choose_by_keys(page, "urd")
        expect(page.locator(".asks")).to_have_count(0)
        assert page.evaluate(_WIDE)


@pytest.mark.parametrize("code", ["mni", "ml", "kok", "sat", "as", "gu"])
def test_the_line_where_documents_are_given_stays_one_line_on_a_phone(
    open_tab: Open, browser_name: str, code: str
) -> None:
    tab = open_tab(width=390, height=844)
    with app_with() as app:
        remember(app, code)
        page = home(tab, app)
        said = page.locator(".language-line p").first
        expect(said).not_to_contain_text("not named")
        one_line = (
            "(node) => node.getBoundingClientRect().height < "
            "2 * parseFloat(getComputedStyle(node).lineHeight)"
        )
        assert said.evaluate(one_line)
        press = page.get_by_role("button", name="Change the language").bounding_box()
        assert press is not None
        assert press["height"] >= 44
        assert press["width"] >= 44
        shoot(tab, screenshots(browser_name, f"language-line-390-{code}"))


def test_marks_that_come_after_the_document_are_taken_in(
    open_tab: Open, browser_name: str, tmp_path: Path
) -> None:
    slow = tmp_path / "slow.py"
    slow.write_text(
        "import runpy, time\ntime.sleep(3)\n"
        "runpy.run_module('avikala_app.language', run_name='__main__')\n"
    )
    command = (sys.executable, str(slow))
    tab = open_tab()
    with app_with(language_command=command, language_wait=0.1) as app:
        id_ = a_read(app, *ONE_HINDI)
        remember(app, "gu")
        page = open_document(tab, app, id_)
        change(page).click()
        choose_by_keys(page, "bn")
        expect(page.locator(".dock h2")).to_have_text("Checking the letters…")
        expect(page.locator(".dock h2")).to_have_text("One place needs a look")
        expect(page.locator(".thumb")).to_have_attribute(
            "aria-label", "Page 1, 1 place needs a look"
        )
        # One not read well yet says so at the document too.
        from_the_menu(page, "Language: Bengali")
        choose_by_keys(page, "guj")
        expect(line(page)).to_contain_text("Gujarati cannot be read well yet. Much of")
    assert tab.errors == []


def test_leaving_a_document_closes_what_was_asked_of_it(
    open_tab: Open, browser_name: str
) -> None:
    tab = open_tab()
    with app_with() as app:
        id_ = a_read(app, *ONE_HINDI)
        page = home(tab, app)
        page.get_by_role("region", name="Your documents").get_by_role("link").click()
        expect(page.locator(".desk")).to_be_visible()
        change(page).click()
        expect(page.locator("dialog.languages")).to_be_visible()
        page.go_back()
        expect(page.locator(".cover")).to_be_visible()
        expect(page.locator("dialog[open]")).to_have_count(0)
        # The one of the start page goes the same way.
        change(page).click()
        expect(page.locator("dialog.languages")).to_be_visible()
        page.evaluate("(id) => { location.hash = `doc=${id}`; }", id_)
        expect(page.locator(".desk")).to_be_visible()
        expect(page.locator("dialog[open]")).to_have_count(0)

        # And the question of what is not saved.
        page.route(
            re.compile(r"/corrections$"),
            lambda route: (
                route.fulfill(status=507, json={"error": "no room."})
                if route.request.method == "PUT"
                else route.continue_()
            ),
        )
        page.locator('.part[data-page="1"][data-at="2"]').click()
        page.keyboard.press("e")
        page.locator(".edit").fill("কিছু নতুন কথা")
        from_the_menu(page, "Language: not named")
        choose_by_keys(page, "bn")
        expect(page.locator("dialog.ask")).to_be_visible()
        page.go_back()
        expect(page.locator(".desk")).to_have_count(0)
        expect(page.locator("dialog[open]")).to_have_count(0)
        put = [one for one in tab.requests if one.url.endswith("/language")]
        assert put == []


def test_after_the_question_the_keyboard_is_on_the_headline_and_it_is_said(
    open_tab: Open, browser_name: str
) -> None:
    tab = open_tab()
    with app_with() as app:
        first = a_read(app, *TWO)
        second = a_read(app, *TWO, BENGALI)
        page = open_document(tab, app, first)
        answer = page.locator(".asks").get_by_role("button", name="বাংলা Bengali")
        answer.focus()
        page.keyboard.press("Enter")
        expect(page.locator(".asks")).to_have_count(0)
        expect(page.locator(".dock h2")).to_have_text("Two places need a look")
        expect(page.locator(".dock h2")).to_be_focused()
        said = page.locator("[aria-live]").filter(has_text="Two places need a look")
        expect(said).to_have_count(1)

        open_document(tab, app, second)
        page.locator(".asks").get_by_role("button", name="Close the question").focus()
        page.keyboard.press("Enter")
        expect(page.locator(".asks")).to_have_count(0)
        expect(page.locator(".dock h2")).to_be_focused()
        said = page.locator("[aria-live]").filter(has_text=CAUTION)
        expect(said).to_have_count(1)


def test_a_slow_save_holds_the_language_back_and_the_line_says_so(
    open_tab: Open, browser_name: str
) -> None:
    tab = open_tab()
    with app_with() as app:
        id_ = a_read(app, *ONE_HINDI)
        page = open_document(tab, app, id_)
        held: list[Route] = []
        released: list[bool] = []

        def hold(route: Route) -> None:
            if route.request.method == "PUT" and not released:
                held.append(route)
            else:
                route.continue_()

        page.route(re.compile(r"/corrections$"), hold)
        page.locator('.part[data-page="1"][data-at="1"]').click()
        page.keyboard.press("e")
        page.locator(".edit").fill("কিছু নতুন কথা")
        from_the_menu(page, "Language: not named")
        choose_by_keys(page, "bn")
        page.keyboard.press("Escape")
        waiting = "Language: বাংলা Bengali, once your change is saved"
        expect(line(page)).to_contain_text(waiting)
        # Still to be changed, to another, while it waits.
        change(page).click()
        choose_by_keys(page, "hi")
        expect(line(page)).to_contain_text("Language: हिन्दी Hindi, once your change")
        assert [one for one in tab.requests if one.url.endswith("/language")] == []

        released.append(True)
        for route in held:
            route.continue_()
        expect(line(page)).not_to_contain_text("once your change")
        expect(line(page)).to_contain_text("Language: हिन्दी Hindi")
        sent = [one for one in tab.requests if one.url.endswith("/language")]
        assert [one.post_data_json for one in sent] == [{"language": "hi"}]


def test_how_sure_the_reader_was_is_said_and_never_claimed(
    open_tab: Open, browser_name: str
) -> None:
    """That of much of a page it was not sure (#311), as the headline; and of a
    reading made before, what would help, beside the button that does it."""
    finding = {
        "check": "unsure_reading",
        "rule": "mostly_unsure",
        "kind": "doubtful",
        "page": 1,
        "reason": "The reader was not sure of much of this page.",
    }
    ran = {"id": "unsure_reading", "state": "done"}
    elements = [
        {
            "id": "p1-1",
            "type": "paragraph",
            "page": 1,
            "layout_label": "text",
            "bounding_box": [0.1, 0.1, 0.9, 0.2],
            "reading_order": 1,
            "status": "succeeded",
            "text": BENGALI,
        }
    ]
    finish = {"finish": True, "findings": [finding], "checks": [ran]}
    steps = [{"open": True}, {"elements": elements}, {"done": 1}, finish]
    tab = open_tab()
    with app_with(how_sure=True) as app:
        unsure = taken(app, scripted(steps), "note.pdf")
        read(app, unsure)
        before = a_read(app, BENGALI)
        page = open_document(tab, app, unsure)
        expect(page.locator(".dock h2")).to_have_text(
            "The reader was not sure of much of this page"
        )
        expect(page.locator(".dock")).to_contain_text("Compare it with the page.")
        assert_no_finding_of_axe(tab)
        # Answered, it is no longer the headline: only open marks make that.
        page.keyboard.press("j")
        page.keyboard.press("a")
        expect(page.locator(".saving")).to_have_text("Saved")
        page.keyboard.press("Escape")
        expect(page.locator(".dock h2")).to_have_text("Every mark is dealt with")

        open_document(tab, app, before)
        dock = page.locator(".dock")
        expect(dock).to_contain_text(
            "Whether the reader was sure was not checked: read before this was "
            "possible. Read it again to have it."
        )
        expect(dock.get_by_role("button", name="Read it again")).to_be_visible()
        expect(dock.locator("h2")).to_have_text(CAUTION)
    assert tab.errors == []


def test_the_verdict_follows_the_language_where_lines_are_corrected(
    open_tab: Open,
) -> None:
    tab = open_tab()
    with app_with() as app:
        id_ = a_read(app, BENGALI, BENGALI, HINDI, HINDI)
        page = open_document(tab, app, id_)
        from_the_menu(page, "Language: not named")
        choose_by_keys(page, "bn")
        top = page.locator("button.status")
        headline = page.locator(".dock h2").first
        thumb = page.locator(".thumb")
        expect(top).to_have_accessible_name("2 places need a look")
        # Both marked lines are written anew, and nothing is marked any more.
        for at in (2, 3):
            page.locator(".read .part").nth(at).click()
            page.keyboard.press("e")
            page.locator(".edit:visible").fill("নতুন লেখা")
            page.keyboard.press("Enter")
            expect(page.locator(".saving")).to_have_text("Saved")
        page.keyboard.press("Escape")
        expect(top).to_have_accessible_name("Not everything was checked")

        # In Hindi the two others are marked, without the page being loaded anew.
        from_the_menu(page, "Language: Bengali")
        choose_by_keys(page, "hi")
        expect(top).to_have_accessible_name(
            "2 places need a look. Not everything was checked"
        )
        expect(headline).to_have_text("Two places need a look")
        expect(thumb).to_have_attribute("aria-label", "Page 1, 2 places need a look")

        from_the_menu(page, "Language: Hindi")
        choose_by_keys(page, "bn")
        expect(top).to_have_accessible_name("Not everything was checked")
        expect(headline).to_have_text("Not everything was checked")
        expect(thumb).to_have_attribute("aria-label", "Page 1")
        # The list of documents says the same as the page did.
        page.get_by_role("link", name="Documents").click()
        entry = page.get_by_role("region", name="Your documents")
        expect(entry.locator(".state")).to_have_text("2 places marked. Changed by you")
