"""Correcting a document that the app reads itself (14.5 with 14.8): while it is
read, after a reading that was stopped, when it is read again and when it is
deleted. The reading process is a stand-in that tells what each document says it
should (``standin_reading``), so that a reading can be held at any step."""

import contextlib
import json
import re
import stat
import sys
from collections.abc import Callable, Generator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import pytest
from playwright.sync_api import APIResponse, Page, Route, expect

pytest.importorskip("termios", reason="documents are read in processes of POSIX means")

from avikala_app.engine import EngineAddress
from browser.conftest import Open, Tab
from browser.test_app_browser_reading import ENDS, drop
from browser.viewer_support import open_document, open_unsaved, screenshots, shoot
from document_support import STANDIN_READING, a_page, scripted
from engine_support import standin_engine
from library_support import page as page_of
from library_support import post, read, taken, until
from marks_support import recording
from webapp_support import TOKEN, Running, running


@contextmanager
def app_with(folder: Path, **options: Any) -> Generator[Running]:
    """The app with a stand-in engine that is ready and the stand-in reading."""
    with (
        standin_engine() as engine,
        running(
            EngineAddress(engine.url),
            folder=folder,
            command=[sys.executable, STANDIN_READING],
            **options,
        ) as app,
    ):
        yield app


def document(gate: Path) -> bytes:
    """Two parts of which the second is cut off, so that it can be read again;
    the reading waits for ``gate`` before it ends."""
    return scripted(
        [
            {"open": True},
            {"lay": 1, "parts": 3},
            {"read": 1, "part": 1},
            {"read": 1, "part": 2, "failed": True},
            {"gate": str(gate)},
            {"read": 1, "part": 3},
            {"done": 1},
            {"finish": True},
        ]
    )


def _taken(app: Running, gate: Path) -> str:
    """A document that is read to its end."""
    gate.touch()
    id_ = taken(app, document(gate))
    read(app, id_)
    return id_


def _corrections(app: Running, id_: str) -> tuple[int, Any]:
    answer = app.call(f"/api/documents/{id_}/corrections")
    return answer.status, json.loads(answer.body)


def _kept(app: Running, id_: str) -> list[str]:
    status, found = _corrections(app, id_)
    assert status == 200, found
    return [entry["now"] for entry in found["corrections"]]


def _two_read(app: Running, id_: str) -> Callable[[dict[str, Any]], bool]:
    """Whether a reading is under way that has read two of its three parts."""

    def holds(found: dict[str, Any]) -> bool:
        if found["state"] != "reading":
            return False
        parts = page_of(app, id_, 1)["elements"]
        return [one["status"] for one in parts] == ["succeeded", "failed", "waiting"]

    return holds


_FIRST = '.part[data-page="1"][data-at="0"]'


def _one_at_a_time(tab: Tab, app: Running, id_: str) -> Page:
    """The document's view, one mark at a time."""
    page = tab.page
    page.goto(f"{app.origin}/#token={TOKEN}&doc={id_}&view=one")
    expect(page.locator(".stage header")).to_be_visible()
    return page


def _choose_the_first_part(page: Page) -> None:
    page.locator(_FIRST).click()


def _type(page: Page, value: str, enter: bool = True) -> None:
    page.keyboard.press("e")
    field = page.locator(".edit:visible")
    expect(field).to_be_focused()
    field.fill(value)
    if enter:
        page.keyboard.press("Enter")


def _state(app: Running, id_: str) -> str:
    return json.loads(app.call(f"/api/documents/{id_}").body)["state"]


@contextlib.contextmanager
def _unwritable(folder: Path, id_: str) -> Generator[None]:
    """The folders of the document's results cannot be written, so that its
    corrections cannot, while the rest of it can."""
    results = [one for one in (folder / id_).iterdir() if one.is_dir()]
    assert results
    for one in results:
        one.chmod(stat.S_IRUSR | stat.S_IXUSR)
    try:
        yield
    finally:
        for one in results:
            if one.exists():
                one.chmod(stat.S_IRWXU)


def _expected_refusals_only(tab: Tab) -> None:
    assert [one for one in tab.errors if "Failed to load resource" not in one] == []
    assert tab.violations() == []


def test_nothing_is_corrected_while_it_is_read_and_it_is_after(
    open_tab: Open, tmp_path: Path
) -> None:
    gate, folder = tmp_path / "go", tmp_path / "kept"
    tab = open_tab()
    with app_with(folder) as app:
        id_ = taken(app, document(gate))
        page = open_document(tab, app, id_)
        expect(page.locator(_FIRST)).to_contain_text("Part 1 of page 1.")
        _choose_the_first_part(page)
        for key in ("e", "a", "u", "Shift+U"):
            page.keyboard.press(key)
        expect(page.locator(".edit:visible")).to_have_count(0)
        expect(page.get_by_role("button", name="Change it")).to_have_count(0)
        assert _corrections(app, id_)[0] == 404, "nothing is kept of it yet"

        gate.touch()
        read(app, id_)
        # The page hears of the end by asking, which a loaded machine is slow at.
        expect(page.get_by_role("button", name="Change it")).to_be_visible(timeout=ENDS)
        _type(page, "Part one, put right.")
        expect(page.locator(".saving")).to_have_text("Saved")
        assert _kept(app, id_) == ["Part one, put right."]
        expect(page.locator(_FIRST)).to_contain_text("Part one, put right.")
    _expected_refusals_only(tab)


def test_a_part_that_was_typed_is_no_longer_said_to_be_unreadable(
    open_tab: Open, tmp_path: Path
) -> None:
    # A part that failed and has no mark, as where a check could not run.
    element = {
        "id": "p1-0",
        "type": "paragraph",
        "label": "text",
        "box": [0.1, 0.1, 0.9, 0.2],
        "status": "failed",
        "error": "cut off",
        "blocks": [],
    }
    samples = recording(tmp_path / "samples", [([element], [])])
    tab = open_tab()
    with running(samples=samples, folder=tmp_path / "kept") as app:
        page = open_document(tab, app, "written")
        page.locator(_FIRST).click()
        dock = page.locator(".dock")
        expect(dock).to_contain_text("This part could not be read: cut off")
        _type(page, "What it says.")
        expect(page.locator(".saving")).to_have_text("Saved")
        expect(dock).to_contain_text(
            "Changed by you. Not checked since you changed it."
        )
        expect(dock).not_to_contain_text("could not be read")
        expect(dock).not_to_have_attribute("data-kind", "failed")
    assert tab.errors == []


def test_a_reading_that_was_stopped_is_corrected(
    open_tab: Open, tmp_path: Path
) -> None:
    gate, folder = tmp_path / "go", tmp_path / "kept"
    tab = open_tab()
    with app_with(folder) as app:
        id_ = taken(app, document(gate))
        page = open_document(tab, app, id_)
        expect(page.locator(_FIRST)).to_contain_text("Part 1 of page 1.")
        page.get_by_role("button", name="Stop").first.click()
        expect(page.locator(".dock h2")).to_have_text("You stopped the reading")
        _choose_the_first_part(page)
        _type(page, "Put right after the stop.")
        expect(page.locator(".saving")).to_have_text("Saved")
        assert _kept(app, id_) == ["Put right after the stop."]
    _expected_refusals_only(tab)


def test_reading_again_keeps_what_an_open_field_holds_with_the_old_reading(
    open_tab: Open, tmp_path: Path, browser_name: str
) -> None:
    gate, folder = tmp_path / "go", tmp_path / "kept"
    tab = open_tab()
    with app_with(folder) as app:
        id_ = _taken(app, gate)
        page = _one_at_a_time(tab, app, id_)
        gate.unlink()
        _type(page, "Typed and not yet entered.", enter=False)
        page.get_by_role("button", name="Read it again").click()
        dialog = page.get_by_role("dialog")
        expect(dialog).to_contain_text(
            "it starts without your 1 change, which is then listed for you beside it."
        )
        expect(dialog).not_to_contain_text("saved")
        dialog.get_by_role("button", name="Read it again").click()
        expect(page.locator(".masthead .progress")).to_contain_text("Reading")
        assert _state(app, id_) == "reading"
        expect(page.locator(".edit:visible")).to_have_count(0)
        # Stopped with two of its parts read, it is another reading than the
        # first. (Stopped before it read anything, the first would stand.)
        until(app, id_, _two_read(app, id_))
        page.get_by_role("button", name="Stop").first.click()
        again = page.get_by_role("button", name="Read it again").first
        expect(again).to_be_visible(timeout=ENDS)
        assert _kept(app, id_) == []
        files = [path.read_text() for path in folder.glob(f"{id_}/*/corrections.json")]
        assert len(files) == 1
        assert "Typed and not yet entered." in files[0]
        listed = page.locator(".unsaved.earlier")
        expect(listed).to_contain_text("This one does not have those changes")
        # The field was at the part that was not read.
        expect(listed.locator("li")).to_contain_text(
            "Page 1, paragraph: nothing was read there, you had put Typed and not "
            "yet entered."
        )

        # Also after the page is loaded again, and the document left.
        page.reload()
        expect(listed).to_contain_text("Typed and not yet entered.")
        page.get_by_role("link", name="Documents").click()
        entry = page.locator(".issues li").first
        expect(entry).to_contain_text(
            "Changes of an earlier reading are not on this one"
        )
        expect(entry).not_to_contain_text("No problem found")

    # And after the app is started again, until the list is closed.
    other = open_tab()
    with app_with(folder) as app:
        page = open_document(other, app, id_)
        listed = page.locator(".unsaved.earlier")
        expect(listed).to_contain_text("Typed and not yet entered.")
        copy = listed.get_by_role("button", name="Copy")
        if browser_name == "chromium":
            page.context.grant_permissions(["clipboard-read", "clipboard-write"])
            copy.click()
            expect(listed.get_by_role("button", name="Copied")).to_be_visible()
            found = page.evaluate("() => navigator.clipboard.readText()")
            assert found == "Typed and not yet entered."
        listed.get_by_role("button", name="Close this list").click()
        expect(listed).to_have_count(0)
        page.reload()
        expect(page.locator(_FIRST)).to_be_visible()
        expect(page.locator(".saving")).to_be_attached()
        expect(listed).to_have_count(0)
        # Closing deletes nothing.
        assert len(list(folder.glob(f"{id_}/*/corrections.json"))) == 1
    _expected_refusals_only(tab)
    _expected_refusals_only(other)


def test_what_is_typed_while_reading_again_is_asked_for_is_listed(
    open_tab: Open, tmp_path: Path
) -> None:
    gate, folder = tmp_path / "go", tmp_path / "kept"
    tab = open_tab()
    held: list[Any] = []
    with app_with(folder) as app:
        id_ = _taken(app, gate)
        page = _one_at_a_time(tab, app, id_)
        gate.unlink()
        page.route("**/read*", held.append)
        with page.expect_request("**/read*"):
            page.get_by_role("button", name="Read it again").click()
        _type(page, "Typed while asking.", enter=False)
        held.pop().continue_()
        expect(page.get_by_role("alert")).to_contain_text("Typed while asking.")
        expect(page.locator(".edit")).to_have_count(0)
        gate.touch()
        read(app, id_)
    _expected_refusals_only(tab)


def test_reading_again_asks_about_what_could_not_be_saved(
    open_tab: Open, tmp_path: Path
) -> None:
    gate, folder = tmp_path / "go", tmp_path / "kept"
    tab = open_tab()
    with app_with(folder) as app:
        id_ = _taken(app, gate)
        page = _one_at_a_time(tab, app, id_)
        gate.unlink()
        with _unwritable(folder, id_):
            _type(page, "Cannot be saved.")
            expect(page.locator(".unsaved")).to_contain_text("not saved")
            again = page.get_by_role("button", name="Read it again")
            again.click()
            dialog = page.get_by_role("dialog")
            expect(dialog).to_contain_text("starts without your 1 change, which is")
            expect(dialog).to_contain_text("Not all of this is saved")
            # No letter does anything behind the question.
            for key in ("e", "a", "u"):
                page.keyboard.press(key)
            expect(page.locator(".edit:visible")).to_have_count(0)
            dialog.get_by_role("button", name="Keep it").click()
            assert _state(app, id_) == "finished"
            expect(page.locator(".stage")).to_contain_text("Cannot be saved.")

            again.click()
            dialog.get_by_role("button", name="Read it again").click()
            expect(page.locator(".masthead .progress")).to_contain_text("Reading")
        # What is not saved is listed, as said, until it is closed.
        note = page.locator(".unsaved")
        expect(note).to_contain_text("yours was Cannot be saved.")
        note.get_by_role("button", name="Close").click()
        expect(note).to_have_count(0)
        gate.touch()
        read(app, id_)
        expect(page.locator("body")).not_to_contain_text("not saved")
    _expected_refusals_only(tab)


def test_a_change_taken_back_and_not_saved_is_asked_about_and_listed(
    open_tab: Open, tmp_path: Path
) -> None:
    gate, folder = tmp_path / "go", tmp_path / "kept"
    tab = open_tab()
    with app_with(folder) as app:
        id_ = _taken(app, gate)
        page = _one_at_a_time(tab, app, id_)
        gate.unlink()
        _type(page, "Put right.")
        expect(page.locator(".saving")).to_have_text("Saved")
        with _unwritable(folder, id_):
            page.keyboard.press("u")
            expect(page.locator(".unsaved")).to_contain_text("not saved")
            page.get_by_role("button", name="Read it again").click()
            dialog = page.get_by_role("dialog")
            expect(dialog).to_contain_text("Not all of this is saved")
            dialog.get_by_role("button", name="Read it again").click()
            expect(page.locator(".masthead .progress")).to_contain_text("Reading")
        expect(page.locator(".unsaved")).to_contain_text(
            "Page 1, paragraph: you had put back what was read."
        )
        gate.touch()
        read(app, id_)
    _expected_refusals_only(tab)


def test_the_same_reading_again_shows_the_changes_and_no_list(
    open_tab: Open, tmp_path: Path
) -> None:
    gate, folder = tmp_path / "go", tmp_path / "kept"
    tab = open_tab()
    with app_with(folder) as app:
        id_ = _taken(app, gate)
        page = _one_at_a_time(tab, app, id_)
        _type(page, "Put right.")
        expect(page.locator(".saving")).to_have_text("Saved")
        gate.unlink()
        page.get_by_role("button", name="Read it again").click()
        page.get_by_role("dialog").get_by_role("button", name="Read it again").click()
        expect(page.locator(".masthead .progress")).to_contain_text("Reading")
        gate.touch()
        read(app, id_)
        # The change is there again by itself.
        expect(page.locator(".stage")).to_contain_text("1 changed.", timeout=ENDS)
        assert _kept(app, id_) == ["Put right."]
        expect(page.locator(".unsaved")).to_have_count(0)
    _expected_refusals_only(tab)


def test_a_document_deleted_elsewhere_is_named_where_it_is_open(
    open_tab: Open, tmp_path: Path
) -> None:
    gate, folder = tmp_path / "go", tmp_path / "kept"
    tab = open_tab()
    with app_with(folder) as app:
        id_ = _taken(app, gate)
        page = _one_at_a_time(tab, app, id_)
        assert post(app, f"/api/documents/{id_}", "DELETE").status == 204
        _type(page, "Typed after it went.")
        alert = page.get_by_role("alert")
        expect(alert).to_contain_text(
            "statement.pdf was deleted in another window, so your change was not saved."
        )
        expect(alert).to_contain_text("yours was Typed after it went.")
        expect(alert.get_by_role("button")).to_have_count(0)
    _expected_refusals_only(tab)


def test_a_document_that_is_only_not_there_is_not_said_to_be_deleted(
    open_tab: Open, tmp_path: Path
) -> None:
    gate, folder = tmp_path / "go", tmp_path / "kept"
    tab = open_tab()
    with app_with(folder) as app:
        id_ = _taken(app, gate)
        page = open_document(tab, app, id_)
        expect(page.locator(_FIRST)).to_be_visible()
        with _unwritable(folder, id_):
            _choose_the_first_part(page)
            _type(page, "Never saved.")
            expect(page.locator(".unsaved")).to_contain_text("not saved")
            page.get_by_role("link", name="Documents").click()
            expect(page.get_by_role("alert")).to_contain_text("are not saved yet")
        # Out of the folder for a while, and deleted by nobody.
        (folder / id_).rename(tmp_path / "aside")
        page.evaluate("() => { location.hash = 'doc=x' }")
        page.evaluate("() => { location.hash = '' }")
        alert = page.get_by_role("alert")
        expect(alert).to_contain_text("statement.pdf is not there just now")
        expect(alert).not_to_contain_text("deleted")
        (tmp_path / "aside").rename(folder / id_)
        page.evaluate("() => { location.hash = 'doc=x' }")
        page.evaluate("() => { location.hash = '' }")
        expect(page.get_by_role("alert")).to_contain_text("are not saved yet")
        open_unsaved(page)
        expect(page.locator(".saving")).to_have_text("Saved")
        assert _kept(app, id_) == ["Never saved."]
    _expected_refusals_only(tab)


def test_another_window_read_it_again_and_what_was_not_saved_is_listed(
    open_tab: Open, tmp_path: Path
) -> None:
    gate, folder = tmp_path / "go", tmp_path / "kept"
    one_tab, two_tab = open_tab(), open_tab()
    with app_with(folder) as app:
        id_ = _taken(app, gate)
        one = open_document(one_tab, app, id_)
        two = open_document(two_tab, app, id_)
        expect(one.locator(_FIRST)).to_be_visible()
        gate.unlink()
        with _unwritable(folder, id_):
            _choose_the_first_part(one)
            _type(one, "Mine, not saved.")
            expect(one.locator(".unsaved")).to_contain_text("not saved")
        two.get_by_role("button", name="Read it again").click()
        expect(two.locator(".masthead .progress")).to_contain_text("Reading")

        one.get_by_role("button", name="Try again").click()
        alert = one.get_by_role("alert")
        expect(alert).to_contain_text("is being read, so nothing was saved")
        expect(alert).to_contain_text("yours was Mine, not saved.")
        expect(alert.get_by_role("button", name="Load again")).to_be_visible()
        gate.touch()
        read(app, id_)
    _expected_refusals_only(one_tab)
    _expected_refusals_only(two_tab)


def test_deleting_with_a_field_open_saves_nothing_and_holds_nothing(
    open_tab: Open, tmp_path: Path
) -> None:
    gate, folder = tmp_path / "go", tmp_path / "kept"
    tab = open_tab()
    puts: list[str] = []
    with app_with(folder) as app:
        id_ = _taken(app, gate)
        page = _one_at_a_time(tab, app, id_)
        page.on(
            "request",
            lambda sent: puts.append(sent.url) if sent.method == "PUT" else None,
        )
        _type(page, "Typed, then deleted.", enter=False)
        page.get_by_role("button", name="Delete").click()
        page.get_by_role("dialog").get_by_role("button", name="Delete").click()
        expect(
            page.get_by_role("heading", name="Drop a document here.")
        ).to_be_visible()
        expect(page.locator(".unsaved")).to_have_count(0)
        assert not (folder / id_).exists()
    assert puts == []
    _expected_refusals_only(tab)


def test_deleting_from_the_list_lets_go_of_what_was_not_saved(
    open_tab: Open, tmp_path: Path
) -> None:
    gate, folder = tmp_path / "go", tmp_path / "kept"
    tab = open_tab()
    with app_with(folder) as app:
        id_ = _taken(app, gate)
        page = open_document(tab, app, id_)
        expect(page.locator(_FIRST)).to_be_visible()
        with _unwritable(folder, id_):
            _choose_the_first_part(page)
            _type(page, "Never saved.")
            expect(page.locator(".unsaved")).to_contain_text("not saved")
            page.get_by_role("link", name="Documents").click()
            expect(page.get_by_role("alert")).to_contain_text("are not saved yet")
        page.get_by_role("button", name="Delete statement.pdf").click()
        page.get_by_role("dialog").get_by_role("button", name="Delete").click()
        expect(page.get_by_role("region", name="Your documents")).to_have_count(0)
        expect(page.locator(".unsaved")).to_have_count(0)
        assert not page.evaluate(
            "() => !window.dispatchEvent("
            "new Event('beforeunload', { cancelable: true }))"
        )
    _expected_refusals_only(tab)


def test_a_document_deleted_elsewhere_is_said_to_have_taken_what_was_not_saved(
    open_tab: Open, tmp_path: Path
) -> None:
    gate, folder = tmp_path / "go", tmp_path / "kept"
    tab = open_tab()
    with app_with(folder) as app:
        id_ = _taken(app, gate)
        page = open_document(tab, app, id_)
        expect(page.locator(_FIRST)).to_be_visible()
        with _unwritable(folder, id_):
            _choose_the_first_part(page)
            _type(page, "Never saved.")
            expect(page.locator(".unsaved")).to_contain_text("not saved")
            page.get_by_role("link", name="Documents").click()
            expect(page.get_by_role("alert")).to_contain_text("are not saved yet")
        assert post(app, f"/api/documents/{id_}", "DELETE").status == 204
        # The list is asked for anew as it is come back to.
        page.locator(".issues li a").first.click()
        page.get_by_role("link", name="Documents").click()
        alert = page.get_by_role("alert")
        expect(alert).to_contain_text("statement.pdf was deleted in another window")
        expect(alert).not_to_contain_text("not saved yet")
        alert.get_by_role("button", name="Close").click()
        expect(page.locator(".unsaved")).to_have_count(0)
    _expected_refusals_only(tab)


@contextmanager
def _left_unsaved(
    open_tab: Open, tmp_path: Path
) -> Generator[tuple[Tab, Page, Running, str]]:
    """The start page, with a change of a document that could not be saved held."""
    gate, folder = tmp_path / "go", tmp_path / "kept"
    tab = open_tab()
    with app_with(folder) as app:
        id_ = _taken(app, gate)
        page = open_document(tab, app, id_)
        with _unwritable(folder, id_):
            _choose_the_first_part(page)
            _type(page, "Never saved.")
            expect(page.locator(".unsaved")).to_contain_text("not saved")
            page.get_by_role("link", name="Documents").click()
            expect(page.get_by_role("alert")).to_contain_text("are not saved yet")
        yield tab, page, app, id_


_GONE = "statement.pdf was deleted in another window"
_ASKS_BEFORE_LEAVING = (
    "() => !window.dispatchEvent(new Event('beforeunload', { cancelable: true }))"
)


@pytest.mark.parametrize("asked", ["Delete statement.pdf", "Delete all"])
def test_what_is_deleted_here_is_not_said_to_be_deleted_elsewhere(
    open_tab: Open, tmp_path: Path, asked: str
) -> None:
    with _left_unsaved(open_tab, tmp_path) as (tab, page, app, _):
        # One that is being read, so that the list is asked for while it is shown.
        waiting = [
            {"open": True},
            {"lay": 1, "parts": 1},
            {"gate": str(tmp_path / "go-2")},
            {"done": 1},
            {"finish": True},
        ]
        other = taken(app, scripted(waiting), "other.pdf")
        until(app, other, lambda found: found["state"] == "reading")
        page.get_by_role("region", name="Samples").get_by_role("link").first.click()
        expect(page.locator(".app .masthead")).to_be_visible()
        page.get_by_role("link", name="Documents").click()
        expect(page.get_by_role("button", name="Delete other.pdf")).to_be_visible()
        held: list[tuple[Route, APIResponse]] = []

        def late(route: Route) -> None:
            if route.request.method == "DELETE":
                held.append((route, route.fetch()))
            else:
                route.continue_()

        page.route(re.compile(r".*/api/documents(/[0-9a-f]{64})?$"), late)
        page.get_by_role("button", name=asked).click()
        dialog = page.get_by_role("dialog")
        dialog.get_by_role("button", name=re.compile("^Delete")).click()
        # The list is asked for anew while the answer is on its way.
        gone = page.get_by_role("button", name="Delete statement.pdf")
        expect(gone).to_have_count(0, timeout=20_000)
        expect(page.get_by_role("alert").filter(has_text=_GONE)).to_have_count(0)
        route, answer = held[0]
        route.fulfill(response=answer)
        page.wait_for_timeout(500)
        expect(page.get_by_role("alert").filter(has_text=_GONE)).to_have_count(0)
    _expected_refusals_only(tab)


def test_what_was_not_deleted_here_is_said_when_another_window_deletes_it(
    open_tab: Open, tmp_path: Path
) -> None:
    with _left_unsaved(open_tab, tmp_path) as (tab, page, app, id_):

        def refuse(route: Route) -> None:
            if route.request.method == "DELETE":
                route.fulfill(status=507, json={"error": "It is full."})
            else:
                route.continue_()

        page.route(re.compile(r".*/api/documents/[0-9a-f]{64}$"), refuse)
        page.get_by_role("button", name="Delete statement.pdf").click()
        dialog = page.get_by_role("dialog")
        dialog.get_by_role("button", name="Delete", exact=True).click()
        expect(page.get_by_role("alert").filter(has_text="It is full")).to_be_visible()
        assert post(app, f"/api/documents/{id_}", "DELETE").status == 204
        sample = page.get_by_role("region", name="Samples").get_by_role("link").first
        sample.click()
        expect(page.locator(".app .masthead")).to_be_visible()
        page.get_by_role("link", name="Documents").click()
        expect(page.get_by_role("alert").filter(has_text=_GONE)).to_be_visible()
    _expected_refusals_only(tab)


@pytest.mark.parametrize("asked", ["Delete statement.pdf", "Delete all"])
def test_a_delete_that_never_reached_the_app_hides_no_later_one(
    open_tab: Open, tmp_path: Path, asked: str
) -> None:
    with _left_unsaved(open_tab, tmp_path) as (tab, page, app, id_):

        def lose(route: Route) -> None:
            if route.request.method == "DELETE":
                route.abort()
            else:
                route.continue_()

        page.route(re.compile(r".*/api/documents(/[0-9a-f]{64})?$"), lose)
        page.get_by_role("button", name=asked).click()
        dialog = page.get_by_role("dialog")
        dialog.get_by_role("button", name=re.compile("^Delete")).click()
        said = page.get_by_role("alert").filter(has_text="The app does not answer")
        expect(said).to_be_visible()
        # The list is asked for anew, and still has it.
        sample = page.get_by_role("region", name="Samples").get_by_role("link").first
        sample.click()
        expect(page.locator(".app .masthead")).to_be_visible()
        page.get_by_role("link", name="Documents").click()
        expect(page.get_by_role("button", name="Delete statement.pdf")).to_be_visible()
        assert post(app, f"/api/documents/{id_}", "DELETE").status == 204
        sample.click()
        expect(page.locator(".app .masthead")).to_be_visible()
        page.get_by_role("link", name="Documents").click()
        expect(page.get_by_role("alert").filter(has_text=_GONE)).to_be_visible()
    _expected_refusals_only(tab)


def test_in_the_document_a_lost_delete_hides_no_later_one(
    open_tab: Open, tmp_path: Path
) -> None:
    gate, folder = tmp_path / "go", tmp_path / "kept"
    tab = open_tab()
    with app_with(folder) as app:
        id_ = _taken(app, gate)
        page = open_document(tab, app, id_)
        expect(page.locator(_FIRST)).to_be_visible()

        def lose(route: Route) -> None:
            if route.request.method == "DELETE":
                route.abort()
            else:
                route.continue_()

        page.route(re.compile(r".*/api/documents/[0-9a-f]{64}$"), lose)
        with page.expect_response(re.compile(r".*\?since=.*")):
            page.get_by_role("button", name="Delete").first.click()
            dialog = page.get_by_role("dialog")
            dialog.get_by_role("button", name="Delete", exact=True).click()
        assert post(app, f"/api/documents/{id_}", "DELETE").status == 204
        _choose_the_first_part(page)
        _type(page, "Typed after it was deleted elsewhere.")
        expect(page.locator(".unsaved")).to_contain_text(
            "statement.pdf was deleted in another window"
        )
    _expected_refusals_only(tab)


def test_two_documents_of_one_name_are_each_said_and_closed(
    open_tab: Open, tmp_path: Path
) -> None:
    gates, folder = [tmp_path / "go-1", tmp_path / "go-2"], tmp_path / "kept"
    tab = open_tab()
    with app_with(folder) as app:
        ids = [_taken(app, gate) for gate in gates]
        assert ids[0] != ids[1]
        page = open_document(tab, app, ids[0])
        with _unwritable(folder, ids[0]), _unwritable(folder, ids[1]):
            for id_ in ids:
                page.evaluate("(id) => { location.hash = `doc=${id}`; }", id_)
                expect(page.locator(_FIRST)).to_be_visible()
                _choose_the_first_part(page)
                _type(page, "Never saved.")
                expect(page.locator(".unsaved")).to_contain_text("not saved")
                page.get_by_role("link", name="Documents").click()
                expect(page.get_by_role("alert").first).to_contain_text("not saved yet")
            assert page.evaluate(_ASKS_BEFORE_LEAVING)
        for id_ in ids:
            assert post(app, f"/api/documents/{id_}", "DELETE").status == 204
        sample = page.get_by_role("region", name="Samples").get_by_role("link").first
        sample.click()
        expect(page.locator(".app .masthead")).to_be_visible()
        page.get_by_role("link", name="Documents").click()
        notes = page.get_by_role("alert").filter(has_text=_GONE)
        expect(notes).to_have_count(2)
        notes.first.get_by_role("button", name="Close").click()
        expect(notes).to_have_count(1)
        sample.click()
        expect(page.locator(".app .masthead")).to_be_visible()
        expect(notes).to_have_count(1)
        notes.get_by_role("button", name="Close").click()
        expect(notes).to_have_count(0)
    _expected_refusals_only(tab)


def test_what_went_with_a_deleted_document_is_said_until_it_is_closed(
    open_tab: Open, tmp_path: Path
) -> None:
    """The list is asked for after the deletion, and then every page is gone to."""
    with _left_unsaved(open_tab, tmp_path) as (tab, page, app, id_):
        sample = page.get_by_role("region", name="Samples").get_by_role("link").first
        assert post(app, f"/api/documents/{id_}", "DELETE").status == 204
        sample.click()
        expect(page.locator(".app .masthead")).to_be_visible()
        page.get_by_role("link", name="Documents").click()
        alert = page.get_by_role("alert")
        expect(alert).to_contain_text(_GONE)
        # Nothing is left that closing the window would lose: the browser does not
        # ask, as it does for a change that can still be saved.
        assert not page.evaluate(_ASKS_BEFORE_LEAVING)
        # On another document, and back.
        sample.click()
        expect(page.locator(".app .masthead")).to_be_visible()
        expect(alert).to_contain_text(_GONE)
        page.get_by_role("link", name="Documents").click()
        expect(alert).to_contain_text(_GONE)
        alert.get_by_role("button", name="Close").click()
        expect(page.locator(".unsaved")).to_have_count(0)
        sample.click()
        expect(page.locator(".app .masthead")).to_be_visible()
        expect(page.locator(".unsaved")).to_have_count(0)
    _expected_refusals_only(tab)


def test_an_older_list_that_arrives_late_takes_nothing_back(
    open_tab: Open, tmp_path: Path
) -> None:
    """One list is asked for before the deletion and answered after one that was
    asked for after it."""
    with _left_unsaved(open_tab, tmp_path) as (tab, page, app, id_):
        held: list[Route] = []

        def hold(route: Route) -> None:
            if held:
                route.continue_()
            else:
                held.append(route)

        page.get_by_role("region", name="Samples").get_by_role("link").first.click()
        expect(page.locator(".app .masthead")).to_be_visible()
        page.route("**/api/documents", hold)
        page.get_by_role("link", name="Documents").click()
        for _ in range(200):
            if held:
                break
            page.wait_for_timeout(20)
        old = held[0].fetch()
        assert post(app, f"/api/documents/{id_}", "DELETE").status == 204
        # A file that is refused has the list asked for anew.
        page.locator("#file").set_input_files(
            files=[{"name": "no.txt", "mimeType": "text/plain", "buffer": b"no"}]
        )
        gone = page.get_by_role("alert").filter(has_text=_GONE)
        expect(gone).to_be_visible()
        held[0].fulfill(response=old)
        page.wait_for_timeout(300)
        expect(gone).to_be_visible()
        expect(page.get_by_role("region", name="Your documents")).to_have_count(0)
        gone.get_by_role("button", name="Close").click()
        expect(page.locator(".unsaved")).to_have_count(0)
    assert all("status of" in one for one in tab.errors)
    assert tab.violations() == []


def _print_and_a_table(folder: Path) -> Path:
    """Print that no layout region covers, and cells whose text says a mark."""
    error = "print here is in no region that layout detection found: not read"
    cells = [
        {"row": 1, "column": 1, "text": "Figure", "header": True},
        {"row": 2, "column": 1, "text": "10^6"},
        {"row": 3, "column": 1, "text": "~~850.00~~ 900.00"},
    ]
    elements = [
        {
            "id": "p1-0",
            "type": "other",
            "box": [0.1, 0.05, 0.9, 0.1],
            "status": "failed",
            "error": error,
            "blocks": [],
        },
        {
            "id": "p1-1",
            "type": "table",
            "label": "table",
            "box": [0.1, 0.2, 0.9, 0.6],
            "status": "succeeded",
            "blocks": [
                {
                    "kind": "table",
                    "table": {
                        "rows": 3,
                        "columns": 1,
                        "header_rows": 1,
                        "cells": cells,
                    },
                }
            ],
        },
    ]
    mark = {
        "id": "f1",
        "check": "tables",
        "kind": "failed",
        "page": 1,
        "element": "p1-0",
        "reason": "Print here was not read.",
    }
    return recording(folder, [(elements, [mark])])


def test_print_that_was_not_read_is_answered_by_typing_what_stands_there(
    open_tab: Open, tmp_path: Path
) -> None:
    samples = _print_and_a_table(tmp_path / "samples")
    tab = open_tab()
    with running(samples=samples, folder=tmp_path / "kept") as app:
        page = open_document(tab, app, "written")
        expect(page.locator(_FIRST)).to_contain_text("Print here was not read.")
        page.keyboard.press("j")
        expect(page.locator(".dock .reason")).to_have_text("Print here was not read.")
        _type(page, "Paid in cash")
        expect(page.locator(".saving")).to_have_text("Saved")
        expect(page.locator(_FIRST)).to_contain_text("What a person typed:")
        expect(page.locator(_FIRST)).to_contain_text("Paid in cash")
        expect(page.locator(".dock")).to_contain_text("Changed by you")
        (entry,) = _corrections(app, "written")[1]["corrections"]
        assert (entry["read"], entry["now"]) == ("", "Paid in cash")
    assert tab.errors == []


@pytest.mark.parametrize(
    ("row", "said", "put"),
    [(2, "10^6", "10^7"), (3, "~~850.00~~ 900.00", "~~850.00~~ 950.00")],
)
def test_a_cell_that_says_a_mark_is_typed_and_taken_back_as_it_says(
    open_tab: Open, tmp_path: Path, row: int, said: str, put: str
) -> None:
    samples = _print_and_a_table(tmp_path / "samples")
    tab = open_tab()
    with running(samples=samples, folder=tmp_path / "kept") as app:
        page = open_document(tab, app, "written")
        cell = page.locator(f'.texts tr[data-row="{row}"] td')
        cell.click()
        page.keyboard.press("e")
        expect(page.locator(".edit:visible")).to_have_value(said)
        page.locator(".edit:visible").fill(put)
        page.keyboard.press("Enter")
        expect(page.locator(".saving")).to_have_text("Saved")
        (entry,) = _corrections(app, "written")[1]["corrections"]
        assert (entry["read"], entry["now"]) == (said, put)
        expect(cell.locator(".now")).to_have_text(put)

        page.keyboard.press("u")
        expect(page.locator(".saving")).to_have_text("Saved")
        expect(cell.locator(".now")).to_have_count(0)
        expect(cell).to_contain_text(said)
        assert _corrections(app, "written")[1]["corrections"] == []
    assert tab.errors == []


def test_a_stopped_document_with_changes_is_asked_about_when_given_again(
    open_tab: Open, tmp_path: Path
) -> None:
    gate, folder = tmp_path / "go", tmp_path / "kept"
    tab = open_tab()
    with app_with(folder) as app:
        content = document(gate)
        id_ = taken(app, content)
        page = open_document(tab, app, id_)
        expect(page.locator(_FIRST)).to_contain_text("Part 1 of page 1.")
        page.get_by_role("button", name="Stop").first.click()
        expect(page.locator(".dock h2")).to_have_text("You stopped the reading")
        _choose_the_first_part(page)
        _type(page, "Put right before it is given again.")
        expect(page.locator(".saving")).to_have_text("Saved")
        page.get_by_role("link", name="Documents").click()

        def give() -> None:
            page.locator("#file").set_input_files(
                files=[
                    {
                        "name": "statement.pdf",
                        "mimeType": "application/pdf",
                        "buffer": content,
                    }
                ]
            )

        give()
        dialog = page.get_by_role("dialog")
        expect(dialog).to_contain_text("A new reading starts without your 1 change.")
        dialog.get_by_role("button", name="Keep it").click()
        # The document is opened as it stands.
        expect(page.locator(_FIRST)).to_contain_text("Put right before it is given")
        assert _state(app, id_) == "stopped"

        page.get_by_role("link", name="Documents").click()
        give()
        dialog.get_by_role("button", name="Read it again").click()
        expect(page.locator(".masthead .progress")).to_contain_text("Reading")
        assert _state(app, id_) == "reading"
    _expected_refusals_only(tab)


def test_the_list_of_an_earlier_reading_is_folded_to_give_the_page_room(
    open_tab: Open, tmp_path: Path
) -> None:
    gate, folder = tmp_path / "go", tmp_path / "kept"
    tab = open_tab()
    with app_with(folder) as app:
        id_ = _taken(app, gate)
        page = _one_at_a_time(tab, app, id_)
        gate.unlink()
        _type(page, "Typed and not yet entered.", enter=False)
        page.get_by_role("button", name="Read it again").click()
        page.get_by_role("dialog").get_by_role("button", name="Read it again").click()
        until(app, id_, _two_read(app, id_))
        page.get_by_role("button", name="Stop").first.click()
        listed = page.locator(".unsaved.earlier")
        expect(listed).to_contain_text("Typed and not yet entered.")

        masthead = page.locator(".masthead")
        unfolded = masthead.bounding_box()
        listed.get_by_role("button", name="Fold the list").click()
        expect(listed).to_contain_text(
            "1 change of an earlier reading is not in this one."
        )
        expect(listed.locator("li")).to_have_count(0)
        folded = masthead.bounding_box()
        assert unfolded is not None
        assert folded is not None
        assert folded["height"] < unfolded["height"]

        listed.get_by_role("button", name="Show them").click()
        expect(listed).to_contain_text("Typed and not yet entered.")
    _expected_refusals_only(tab)


def test_a_stopped_document_with_an_unsaved_change_is_asked_about_when_dropped(
    open_tab: Open, tmp_path: Path
) -> None:
    """Nothing of the change is on the disk: only the page knows of it, and it is
    dropped on the document that holds it."""
    gate, folder = tmp_path / "go", tmp_path / "kept"
    tab = open_tab()
    with app_with(folder) as app:
        content = document(gate)
        id_ = taken(app, content)
        page = open_document(tab, app, id_)
        expect(page.locator(_FIRST)).to_contain_text("Part 1 of page 1.")
        page.get_by_role("button", name="Stop").first.click()
        expect(page.locator(".dock h2")).to_have_text("You stopped the reading")
        # Through the list, after which the page knows the limits and sends a
        # file at once.
        page.get_by_role("link", name="Documents").click()
        page.locator(".issues li a").first.click()
        expect(page.locator(".dock h2")).to_have_text("You stopped the reading")
        with _unwritable(folder, id_):
            _choose_the_first_part(page)
            _type(page, "Put right and not saved.")
            expect(page.locator(".unsaved").first).to_be_visible()
            drop(page, ("statement.pdf", content))
            dialog = page.get_by_role("dialog")
            expect(dialog).to_contain_text(
                "A new reading starts without what you did and have not saved"
            )
            dialog.get_by_role("button", name="Keep it").click()
            expect(page.locator(_FIRST)).to_contain_text("Put right and not saved.")
            assert _state(app, id_) == "stopped"
    assert tab.errors == [] or all("status of 5" in one for one in tab.errors)


def test_a_reading_that_was_asked_for_and_refused_is_said(
    open_tab: Open, tmp_path: Path
) -> None:
    gate, folder = tmp_path / "go", tmp_path / "kept"
    tab = open_tab()
    with app_with(folder) as app:
        content = document(gate)
        id_ = taken(app, content)
        page = open_document(tab, app, id_)
        expect(page.locator(_FIRST)).to_contain_text("Part 1 of page 1.")
        page.get_by_role("button", name="Stop").first.click()
        expect(page.locator(".dock h2")).to_have_text("You stopped the reading")
        _choose_the_first_part(page)
        _type(page, "Put right before it is given again.")
        expect(page.locator(".saving")).to_have_text("Saved")
        page.get_by_role("link", name="Documents").click()
        page.route("**/read*", lambda route: route.fulfill(status=409, body="{}"))
        drop(page, ("statement.pdf", content))
        page.get_by_role("dialog").get_by_role("button", name="Read it again").click()
        expect(page.locator(".notice[role=alert]")).to_have_text(
            "statement.pdf was not read again. Another copy of the app on this "
            "computer is reading it."
        )
        assert _state(app, id_) == "stopped"


def test_a_refusal_that_comes_after_the_list_was_left_is_said_on_it(
    open_tab: Open, tmp_path: Path
) -> None:
    gate, folder = tmp_path / "go", tmp_path / "kept"
    tab = open_tab()
    held: list[Route] = []
    with app_with(folder) as app:
        content = document(gate)
        id_ = taken(app, content)
        page = open_document(tab, app, id_)
        expect(page.locator(_FIRST)).to_contain_text("Part 1 of page 1.")
        page.get_by_role("button", name="Stop").first.click()
        expect(page.locator(".dock h2")).to_have_text("You stopped the reading")
        _choose_the_first_part(page)
        _type(page, "Put right before it is given again.")
        expect(page.locator(".saving")).to_have_text("Saved")
        page.get_by_role("link", name="Documents").click()
        page.route("**/read*", held.append)
        drop(page, ("statement.pdf", content))
        page.get_by_role("dialog").get_by_role("button", name="Read it again").click()
        sample = page.get_by_role("region", name="Samples").get_by_role("link").first
        sample.click()
        expect(page.locator(".app .masthead")).to_be_visible()
        with page.expect_response("**/read*"):
            held[0].fulfill(status=409, body="{}")
        said = page.locator(".notice[role=alert]")
        page.get_by_role("link", name="Documents").click()
        expect(said).to_contain_text("statement.pdf was not read again.")
        # Once it has been seen, leaving the list lets it go.
        sample.click()
        expect(page.locator(".app .masthead")).to_be_visible()
        page.get_by_role("link", name="Documents").click()
        expect(page.get_by_role("region", name="Your documents")).to_be_visible()
        expect(said).to_have_count(0)


def test_a_change_saved_since_it_was_given_is_asked_about_all_the_same(
    open_tab: Open, tmp_path: Path
) -> None:
    """The app did not count it, and none is held here by now; a new reading
    would still start without it."""
    tab = open_tab()
    with app_with(tmp_path) as app:
        page = tab.page
        page.goto(f"{app.origin}/#token={TOKEN}")
        expect(page.locator(".home")).to_be_visible()
        page.evaluate("""() => {
          import("./reading/acts.js").then(({ askAgain }) =>
            askAgain("k", fetch, "none", { changed: 0, left: 0 }, true));
        }""")
        expect(page.get_by_role("dialog")).to_contain_text(
            "A new reading starts without what you did and have not saved"
        )
        page.get_by_role("button", name="Keep it").click()
        expect(page.get_by_role("dialog")).to_have_count(0)
    assert tab.errors == []
    assert tab.violations() == []


@pytest.mark.parametrize("width", [1440, 390])
def test_a_whole_reading_with_a_change_says_what_a_new_one_does_to_it(
    open_tab: Open, tmp_path: Path, browser_name: str, width: int
) -> None:
    folder = tmp_path / "kept"
    tab = open_tab(width=width, height=844 if width == 390 else 900)
    with app_with(folder) as app:
        content = scripted([{"open": True}, *a_page(1), {"finish": True}])
        id_ = taken(app, content)
        read(app, id_)
        page = open_document(tab, app, id_)
        _choose_the_first_part(page)
        _type(page, "Put right.")
        expect(page.locator(".saving")).to_have_text("Saved")
        page.goto(f"{app.origin}/#token={TOKEN}&doc={id_}&view=one")

        page.get_by_role("button", name="Read it again", exact=True).click()
        dialog = page.get_by_role("dialog")
        expect(dialog.locator("p")).to_have_text(
            "The new reading takes this one\u2019s place. Unless it reads exactly as "
            "this one does, it starts without your 1 change, which is then "
            "listed for you beside it. If it stops part way, only what it had "
            "read by then is there."
        )
        shoot(tab, screenshots(browser_name, f"read-again-changed-{width}"))
        dialog.get_by_role("button", name="Keep it").click()
        assert _state(app, id_) == "finished"
        assert _kept(app, id_) == ["Put right."]
    _expected_refusals_only(tab)
