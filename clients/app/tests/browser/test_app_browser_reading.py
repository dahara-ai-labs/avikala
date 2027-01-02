"""A document dropped on the page and watched being read (milestone 14, task 14.5).

The reading process is a stand-in that tells what each document says it should
(``standin_reading``), so that a reading can be held at any step; the engine is a
stand-in too, for the app to find ready."""

import base64
import contextlib
import hashlib
import json
import re
import sys
import threading
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import pytest
from playwright.sync_api import Locator, Page, Route, expect

pytest.importorskip("termios", reason="documents are read in processes of POSIX means")

from avikala.local import engine as local_engine
from avikala_app import language
from avikala_app.engine import EngineAddress
from browser.conftest import Open, Tab
from browser.viewer_support import (
    COUNT_PICTURES,
    NODES,
    assert_no_finding_of_axe,
    deleting,
    in_menu,
    open_document,
    screenshots,
    shoot,
)
from document_support import (
    STANDIN_READING,
    a_page,
    locked_pdf,
    scripted,
    text_pages,
)
from engine_support import local_engine_set_up, standin_engine
from library_support import page as page_of
from library_support import read, taken, until
from opened_support import element, files, plain_pages
from webapp_support import TOKEN, Running, listening, nothing_listens, running

SAMPLES = Path(__file__).resolve().parents[2] / "src/avikala_app/samples"
STATEMENT = (SAMPLES / "statement/document.pdf").read_bytes()

_COMMAND = [sys.executable, STANDIN_READING]
# The statement has one part that could not be read; the written scripts, none.
READ = "One place was not read"
SOUND = "No problem found"


@contextmanager
def app_with(**options: Any) -> Generator[Running]:
    """The app with a stand-in engine that is ready and the stand-in reading."""
    with standin_engine() as engine:
        address = options.pop("address", None) or EngineAddress(engine.url)
        options.setdefault("command", _COMMAND)
        # The app's own wait for the letters, and not the tests' long one.
        options.setdefault("language_wait", language.WAIT)
        with running(address, **options) as app:
            yield app


# A picture of a page is drawn by a process of its own, which takes a loaded or
# a slower machine longer than what is only laid out.
_DRAWN = 30_000


def replayed(gate: Path | None = None) -> bytes:
    """The sample statement, read page by page and part by part, each step held
    until ``step`` lets it go."""
    step: dict[str, object] = {"replay": "statement"}
    if gate is not None:
        step["gate"] = str(gate)
    return scripted([step], STATEMENT)


def step(gate: Path, *numbers: int) -> None:
    for number in numbers:
        Path(f"{gate}.{number}").touch()


def steps_of(page_number: int) -> tuple[int, int]:
    """The steps of the replay that lay out a page and read its last part."""
    before = 0
    for number in range(1, page_number + 1):
        file = SAMPLES / f"statement/pages/{number}.json"
        parts = len(json.loads(file.read_text())["elements"])
        if number == page_number:
            return before + 1, before + 1 + parts
        before += 1 + parts
    raise AssertionError(page_number)


def can_set_one_up(monkeypatch: pytest.MonkeyPatch, can: bool) -> None:
    """Whether the app has a command that sets up an engine, which by itself it
    has only on some computers."""

    def command(offer: object) -> str | None:
        return "uv run avikala setup" if can else None

    monkeypatch.setattr("avikala_app.engine.LocalEngine.command", command)


# What has moved, or is about to, is where it is going to stay.
_AT_REST = """async () => {
  await document.fonts.ready;
  await new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done)));
  const moving = document.getAnimations().filter(
    (one) => one.effect.getComputedTiming().iterations !== Infinity);
  await Promise.all(moving.map((one) => one.finished.catch(() => null)));
}"""


def home(tab: Tab, app: Running) -> Page:
    page = tab.page
    page.goto(f"{app.origin}/#token={TOKEN}")
    expect(page.get_by_role("heading", name="Drop a document here.")).to_be_visible()
    return page


# The start page draws a document's first page once it is within half a window of
# what is shown.
_PICTURES_DRAWN = """() => {
  const all = [...document.querySelectorAll("img[data-document]")];
  const had = performance.getEntriesByType("resource").map((one) => one.name);
  return all.length > 0 && all.every((one) => {
    const { top, bottom } = one.parentElement.getBoundingClientRect();
    const near = top < 1.5 * innerHeight - 1 && bottom > 1 - innerHeight / 2;
    if (!near && !one.dataset.shows) return true;
    if (one.hidden || !one.complete) return false;
    // One that lies on its side is asked for again, wider, once its shape is known.
    const { clientWidth, clientHeight } = one.parentElement;
    const across = one.naturalWidth / one.naturalHeight;
    const wide = Math.max(clientWidth, clientHeight * across) * devicePixelRatio;
    const asked = `/${one.dataset.shows}/pages/1/image?width=${one.dataset.wide}`;
    return Number(one.dataset.wide) >= wide && had.some((url) => url.endsWith(asked));
  });
}"""


def pictures_drawn(page: Page) -> None:
    """Wait until the start page has each picture that it asks for. A test that ends
    the server before that, and then looks at the page's errors, finds the pictures
    that could not be fetched any more among them."""
    page.wait_for_function(_PICTURES_DRAWN, timeout=_DRAWN)


_FILES = """(given) => {
  const data = new DataTransfer();
  for (const [name, content] of given) {
    const bytes = Uint8Array.from(atob(content), (one) => one.charCodeAt(0));
    data.items.add(new File([bytes], name));
  }
  return data;
}"""


def drag(page: Page, event: str, files: list[tuple[str, bytes]]) -> None:
    given = [(name, base64.b64encode(content).decode()) for name, content in files]
    data = page.evaluate_handle(_FILES, given)
    page.dispatch_event("body", event, {"dataTransfer": data})


def drop(page: Page, *files: tuple[str, bytes]) -> None:
    drag(page, "dragenter", list(files))
    drag(page, "drop", list(files))


def dock_heading(page: Page) -> Locator:
    return page.locator(".dock h2")


def test_a_dropped_document_is_watched_being_read_and_deleted(
    open_tab: Open, browser_name: str, tmp_path: Path
) -> None:
    gate = tmp_path / "go"
    tab = open_tab()
    with app_with() as app:
        page = home(tab, app)
        drop(page, ("statement-march.pdf", replayed(gate)))
        expect(dock_heading(page)).to_have_text("Reading page 1 of 3")
        expect(page.locator(".name h1")).to_have_text("statement-march.pdf")
        # Opened, and nothing laid out yet: blank sheets.
        expect(page.locator(".thumb")).to_have_count(3)
        expect(page.locator(".paper img")).to_have_count(0)

        laid_out, read = steps_of(1)
        step(gate, laid_out)
        expect(page.locator('.paper[data-page="1"] g.waiting').first).to_be_attached()
        expect(page.locator('.paper[data-page="1"] img')).to_be_visible(timeout=_DRAWN)
        expect(page.locator('.page[data-page="1"] .unread').first).to_be_visible()
        expect(page.get_by_role("button", name="Page 1, being read")).to_be_visible()
        expect(page.get_by_role("button", name="Page 2, waiting")).to_be_visible()

        step(gate, *range(laid_out + 1, laid_out + 4))
        expect(page.locator('.page[data-page="1"]')).to_contain_text("Quillhaven")
        shoot(tab, screenshots(browser_name, "reading-1440-light"))

        step(gate, *range(laid_out + 4, read + 1))
        second = steps_of(2)[0]
        step(gate, second)
        expect(dock_heading(page)).to_have_text("Reading page 2 of 3")
        expect(page.locator(".dock")).to_contain_text("One page is done")
        expect(page.get_by_role("progressbar")).to_have_attribute("aria-valuenow", "1")
        expect(page.get_by_role("button", name="Stop")).to_be_visible()

        gate.touch()
        expect(dock_heading(page)).to_have_text(READ)
        expect(page.get_by_role("progressbar")).to_have_count(0)
        expect(page.locator(".progress")).to_have_count(0)
        # The marks have a region of their own, which says nothing of the reading.
        said = page.locator("[aria-live]").filter(has_text="Read to the end")
        expect(said).to_have_count(1)
        assert_no_finding_of_axe(tab)
        shoot(tab, screenshots(browser_name, "read-1440-light"))

        only = deleting(tab, browser_name, page.url.rsplit("doc=", 1)[1])
        page.get_by_role("link", name="Documents").click()
        shelf = page.get_by_role("region", name="Your documents")
        expect(shelf).to_contain_text("statement-march.pdf")
        expect(shelf).to_contain_text("until you delete them")
        expect(shelf.locator("img").first).to_be_visible(timeout=_DRAWN)
        shelf.get_by_role("button", name="Delete statement-march.pdf").click()
        dialog = page.get_by_role("dialog")
        expect(dialog).to_contain_text("your corrections")
        expect(dialog.get_by_role("button", name="Keep it")).to_be_focused()
        shoot(tab, screenshots(browser_name, "delete-1440-light"))
        page.keyboard.press("Escape")
        expect(dialog).to_have_count(0)
        expect(shelf).to_contain_text("statement-march.pdf")
        shelf.get_by_role("button", name="Delete statement-march.pdf").click()
        dialog.get_by_role("button", name="Delete", exact=True).click()
        expect(shelf).to_have_count(0)
        pictures_drawn(page)
    only()
    assert tab.violations() == []


def test_a_reading_is_stopped_and_read_again(
    open_tab: Open, browser_name: str, tmp_path: Path
) -> None:
    gate = tmp_path / "go"
    tab = open_tab()
    with app_with() as app:
        page = home(tab, app)
        page.locator("#file").set_input_files(
            files=[
                {
                    "name": "statement.pdf",
                    "mimeType": "application/pdf",
                    "buffer": replayed(gate),
                }
            ]
        )
        laid_out, read = steps_of(1)
        step(gate, *range(laid_out, read + 1), steps_of(2)[0])
        expect(dock_heading(page)).to_have_text("Reading page 2 of 3")
        # By the keyboard: WebKit gives a button that is clicked no focus.
        page.get_by_role("button", name="Stop").focus()
        page.keyboard.press("Enter")

        expect(dock_heading(page)).to_have_text("You stopped the reading")
        expect(page.locator(".dock")).to_contain_text(
            "Page 1 was read and is kept. Pages 2 and 3 were not."
        )
        # The keyboard is not thrown out of the panel its button was in.
        expect(dock_heading(page)).to_be_focused()
        expect(page.locator('.page[data-page="1"]')).to_contain_text("Quillhaven")
        expect(page.get_by_text("No problem found")).to_have_count(0)
        shoot(tab, screenshots(browser_name, "stopped-1440-light"))
        assert_no_finding_of_axe(tab)
        page.get_by_role("button", name="Page 3, not read").click()
        expect(page.locator('.page[data-page="3"]')).to_contain_text(
            "This page was not read."
        )

        page.get_by_role("link", name="Documents").click()
        expect(page.get_by_role("region", name="Your documents")).to_contain_text(
            "Stopped, 1 of 3 pages read"
        )
        page.go_back()

        for made in gate.parent.glob("go.*"):
            made.unlink()
        page.get_by_role("button", name="Read it again").click()
        expect(dock_heading(page)).to_have_text("Reading page 1 of 3")
        gate.touch()
        expect(dock_heading(page)).to_have_text(READ)
    assert tab.errors == []


@pytest.mark.parametrize("view", ["&view=one", ""])
def test_what_was_asked_for_and_not_done_is_said_in_each_view(
    open_tab: Open, tmp_path: Path, view: str
) -> None:
    gate = tmp_path / "go"
    tab = open_tab()

    def refuse(route: Route) -> None:
        if route.request.method == "GET":
            route.continue_()
        else:
            last = route.request.url.partition("?")[0].rsplit("/", 1)[1]
            asked = "delete" if route.request.method == "DELETE" else last
            route.fulfill(status=507, json={"error": f"Refused: {asked}."})

    acts = re.compile(r".*/api/documents/[0-9a-f]{64}(/stop|/read)?(\?.*)?$")
    with app_with() as app:
        page = home(tab, app)
        drop(page, ("statement.pdf", replayed(gate)))
        laid_out, read = steps_of(1)
        step(gate, *range(laid_out, read + 1), steps_of(2)[0])
        expect(dock_heading(page)).to_contain_text("Reading page 2 of 3")
        document = page.url.rsplit("doc=", 1)[1]
        page.goto(f"{app.origin}/#token={TOKEN}&doc={document}{view}")

        def said(asked: str) -> Locator:
            words = f"It could not be done: Refused: {asked}."
            return page.get_by_role("alert").filter(has_text=words)

        stop = page.get_by_role("button", name="Stop").first
        page.route(acts, refuse)
        stop.click()
        expect(said("stop")).to_be_visible()
        page.unroute(acts)
        stop.click()
        again = page.get_by_role("button", name="Read it again").first
        expect(again).to_be_visible()
        expect(said("stop")).to_have_count(0)

        page.route(acts, refuse)
        again.click()
        expect(said("read")).to_be_visible()
        page.get_by_role("button", name="Delete").first.click()
        dialog = page.get_by_role("dialog")
        dialog.get_by_role("button", name="Delete", exact=True).click()
        expect(said("delete")).to_be_visible()
    assert all("status of 507" in one for one in tab.errors)
    assert tab.violations() == []


@pytest.mark.parametrize("where", ["list", "list, all", "&view=one", ""])
def test_a_delete_is_said_to_be_under_way_until_it_is_answered(
    open_tab: Open, browser_name: str, tmp_path: Path, where: str
) -> None:
    tab = open_tab()
    held: list[Route] = []

    def late(route: Route) -> None:
        if route.request.method == "DELETE":
            held.append(route)
        else:
            route.continue_()

    with app_with() as app:
        page = home(tab, app)
        drop(page, ("statement.pdf", replayed()))
        expect(dock_heading(page)).to_have_text(READ)
        document = page.url.rsplit("doc=", 1)[1]
        only = deleting(tab, browser_name, document)
        page.route(re.compile(r".*/api/documents(/[0-9a-f]{64})?$"), late)
        if where.startswith("list"):
            page.get_by_role("link", name="Documents").click()
            name = "Delete all" if where == "list, all" else "Delete statement.pdf"
        else:
            page.goto(f"{app.origin}/#token={TOKEN}&doc={document}{where}")
            name = "Delete"
        if where == "&view=one":
            # It opens at the mark, where Delete is behind the dots.
            in_menu(page, name).click()
        else:
            page.get_by_role("button", name=name, exact=True).first.click()
        dialog = page.get_by_role("dialog")
        dialog.get_by_role("button", name=re.compile("^Delete")).click()
        said = page.get_by_role("status").filter(has_text="Deleting…")
        expect(said).to_be_visible()
        held[0].continue_()
        expect(
            page.get_by_role("heading", name="Drop a document here.")
        ).to_be_visible()
        expect(said).to_have_count(0)
        pictures_drawn(page)
    only()
    assert tab.violations() == []


def test_a_reading_that_stopped_with_the_app_says_so_at_the_next_start(
    open_tab: Open, browser_name: str, tmp_path: Path
) -> None:
    gate, folder = tmp_path / "go", tmp_path / "kept"
    tab = open_tab()
    with app_with(folder=folder) as app:
        page = home(tab, app)
        drop(page, ("statement.pdf", replayed(gate)))
        laid_out, read = steps_of(1)
        step(gate, *range(laid_out, read + 1), steps_of(2)[0])
        expect(dock_heading(page)).to_have_text("Reading page 2 of 3")
        document = page.url.rsplit("doc=", 1)[1]
    tab.errors.clear()  # The browser's own word of the calls that failed.

    with app_with(folder=folder) as app:
        again = open_tab()
        page = again.page
        page.goto(f"{app.origin}/#token={TOKEN}&doc={document}")

        expect(dock_heading(page)).to_have_text("The app was closed while it was read")
        expect(page.locator(".dock")).to_contain_text("Page 1 was read and is kept.")
        expect(page.locator('.page[data-page="1"]')).to_contain_text("Quillhaven")
        expect(page.get_by_role("button", name="Read it again")).to_be_visible()
        # What was not read can still be looked at.
        expect(page.locator('.paper[data-page="1"] img')).to_be_visible(timeout=_DRAWN)
        expect(page.locator(".thumb img").first).to_be_visible(timeout=_DRAWN)
        shoot(again, screenshots(browser_name, "stopped-with-the-app-1440-light"))
        for made in tmp_path.glob("go.*"):
            made.unlink()
        gate.touch()
        page.get_by_role("button", name="Read it again").click()
        expect(dock_heading(page)).to_have_text(READ)
        assert again.errors == []


def test_a_page_loaded_again_in_the_middle_shows_the_same(
    open_tab: Open, tmp_path: Path
) -> None:
    gate = tmp_path / "go"
    tab = open_tab()
    with app_with() as app:
        page = home(tab, app)
        drop(page, ("statement.pdf", replayed(gate)))
        laid_out, read = steps_of(1)
        step(gate, *range(laid_out, read + 1), steps_of(2)[0])
        expect(dock_heading(page)).to_have_text("Reading page 2 of 3")
        # What was read of page 1 is fetched by itself, and may still be coming.
        expect(page.locator('.page[data-page="1"]')).to_contain_text("Quillhaven")
        before = page.locator('.page[data-page="1"]').inner_text()
        page.evaluate("document.fonts.ready")

        page.reload()

        expect(dock_heading(page)).to_have_text("Reading page 2 of 3")
        expect(page.locator('.page[data-page="1"]')).to_have_text(
            before, use_inner_text=True
        )
        # The tab is closed: the reading goes on, and a new one finds it.
        page.close()
        gate.touch()
        other = open_tab()
        again = home(other, app)
        expect(again.get_by_role("region", name="Your documents")).to_contain_text(
            "1 place was not read"
        )


def test_what_is_looked_at_does_not_move_as_text_arrives(
    open_tab: Open, tmp_path: Path
) -> None:
    gate = tmp_path / "go"
    tab = open_tab(height=500)
    with app_with() as app:
        page = home(tab, app)
        drop(page, ("statement.pdf", replayed(gate)))
        first, second = steps_of(1), steps_of(2)
        # The first page laid out and unread, and the second read, as pages may
        # finish in any order.
        step(gate, first[0])
        expect(page.locator('.page[data-page="1"] .unread').first).to_be_visible()
        page.mouse.move(1000, 200)
        page.mouse.wheel(0, 250)
        page.wait_for_function("() => document.querySelector('.texts').scrollTop > 100")
        marked = page.locator('.page[data-page="1"] .part').nth(6)
        marked.scroll_into_view_if_needed()
        top = """() => {
          const pane = document.querySelector('.texts').getBoundingClientRect().top;
          const found = [...document.querySelectorAll('.texts .part, .texts .folio')]
            .find((one) => one.getBoundingClientRect().bottom > pane + 1);
          return [found.getAttribute('data-at'), found.getBoundingClientRect().top];
        }"""
        before = page.evaluate(top)

        step(gate, *range(first[0] + 1, first[1] + 1), second[0])
        expect(dock_heading(page)).to_have_text("Reading page 2 of 3")

        after = page.evaluate(top)
        assert after[0] == before[0]
        assert abs(after[1] - before[1]) <= 2, (before, after)


def test_a_part_that_is_waiting_is_not_said_to_be_anything(
    open_tab: Open, tmp_path: Path
) -> None:
    """What layout calls it is not yet what it is: laid out as a picture, it may
    be done as text."""
    go = tmp_path / "go"
    steps = [
        {"open": True},
        {"lay": 1, "parts": 1, "type": "figure"},
        {"gate": str(go)},
        {"read": 1, "part": 1, "type": "other"},
        {"done": 1},
        {"finish": True},
    ]
    tab = open_tab()
    with app_with() as app:
        page = home(tab, app)
        drop(page, ("photograph.pdf", scripted(steps)))
        part = page.locator('.part[data-page="1"]')
        expect(part).to_have_attribute("aria-label", "Part, page 1, not read yet")
        assert "figure" not in (part.get_attribute("class") or "")
        part.click()
        expect(dock_heading(page)).to_have_text("Part")
        expect(page.locator(".dock")).to_contain_text("Not read yet.")

        go.touch()

        expect(part).to_have_attribute("aria-label", "Other text, page 1")
        expect(part).to_contain_text("Part 1 of page 1.")
        expect(dock_heading(page)).to_have_text("Other text")
    assert tab.errors == []


@pytest.mark.parametrize("ended", ["stopped", "engine_stopped", "crashed", "app"])
def test_what_was_found_and_not_read_is_said_where_it_stands(
    open_tab: Open, browser_name: str, tmp_path: Path, ended: str
) -> None:
    """A reading that ends in the middle of a page keeps what was read, and names
    the rest as not read for that reason, on both sides, apart from what failed."""
    go, folder = tmp_path / "go", tmp_path / "kept"
    last: object = {
        "stopped": {"hang": True},
        "engine_stopped": {"fail": "engine_stopped"},
        "crashed": {"crash": True},
        "app": {"hang": True},
    }[ended]
    steps = [
        {"open": True},
        {"lay": 1, "parts": 4},
        {"read": 1, "part": 1},
        {"read": 1, "part": 2},
        {"gate": str(go)},
        last,
    ]
    content = scripted(steps)
    tab = open_tab()
    with app_with(folder=folder) as app:
        page = home(tab, app)
        drop(page, ("letter.pdf", content))
        expect(page.locator(".page[data-page='1']")).to_contain_text("Part 2 of")
        go.touch()
        if ended == "stopped":
            page.get_by_role("button", name="Stop").click()
        if ended != "app":
            expect(page.get_by_role("button", name="Read it again")).to_be_visible()
            _assert_said_as_not_read(page, ended)
            shoot(tab, screenshots(browser_name, f"part-read-{ended}-1440-light"))
            assert_no_finding_of_axe(tab)
            page.get_by_role("link", name="Documents").click()
            expect(page.get_by_role("region", name="Your documents")).to_contain_text(
                "part of 1 page read"
            )
        document = hashlib.sha256(content).hexdigest()
    if ended == "app":
        tab.errors.clear()
        with app_with(folder=folder) as app:
            again = open_tab()
            page = again.page
            page.goto(f"{app.origin}/#token={TOKEN}&doc={document}")
            expect(page.get_by_role("button", name="Read it again")).to_be_visible()
            _assert_said_as_not_read(page, ended)
            assert again.errors == []


def _assert_said_as_not_read(page: Page, ended: str) -> None:
    dock = page.locator(".dock")
    expect(dock).to_contain_text(
        "Part of page 1 was read and is kept. The rest was not. "
        "Two parts that were found were not read."
    )
    expect(dock).not_to_contain_text("Nothing of it had been read")
    text = page.locator(".page[data-page='1']")
    expect(text.locator(".folio")).to_contain_text("partly read, 2 parts not read")
    # On the text's side, each where it stands.
    expect(text.locator(".part")).to_have_count(4)
    unread = text.get_by_role("group", name="Part, page 1, not read: the reading ended")
    expect(unread).to_have_count(2)
    expect(unread.first).to_contain_text(
        "Not read: the reading ended before this part."
    )
    # Not the grey bar that stands for what is still coming.
    expect(text.locator(".unread")).to_have_count(0)
    expect(text.locator(".part-failed")).to_have_count(0)
    # On the page's side, marked apart from a part that failed.
    paper = page.locator(".paper[data-page='1']")
    expect(paper.locator('g[data-kind="unread"]')).to_have_count(2)
    expect(paper.locator('g[data-kind="failed"]')).to_have_count(0)
    pins = paper.get_by_title("Not read: the reading ended")
    expect(pins).to_have_count(2)
    pins.first.click()
    expect(dock.locator("h2")).to_have_text("Part")
    expect(dock).to_contain_text("The reading ended before this part was read.")
    page.keyboard.press("Escape")


def test_one_document_waits_for_another_and_says_so(
    open_tab: Open, browser_name: str, tmp_path: Path
) -> None:
    gate = tmp_path / "go"
    tab = open_tab()
    with app_with() as app:
        page = home(tab, app)
        drop(page, ("first.pdf", replayed(gate)))
        expect(page.locator(".name h1")).to_have_text("first.pdf")
        page.get_by_role("link", name="Documents").click()
        drop(page, ("second.pdf", scripted([{"open": True}], text_pages(2))))

        expect(dock_heading(page)).to_have_text("Waiting for its turn")
        expect(page.locator(".dock")).to_contain_text("first.pdf is being read now")
        shoot(tab, screenshots(browser_name, "waiting-1440-light"))
        page.get_by_role("button", name="Do not read it").click()
        expect(dock_heading(page)).to_have_text("You stopped the reading")
        gate.touch()


def test_a_file_dropped_while_a_document_is_shown_is_taken(
    open_tab: Open, browser_name: str
) -> None:
    whole = [{"open": True}, *a_page(1), {"finish": True}]
    tab = open_tab()
    with app_with(forget=True) as app:
        page = home(tab, app)
        drop(page, ("one.pdf", scripted(whole)))
        expect(dock_heading(page)).to_have_text(SOUND)

        drag(page, "dragenter", [("two.pdf", scripted(whole, text_pages(2)))])
        expect(page.locator(".drop")).to_be_visible()
        shoot(tab, screenshots(browser_name, "drag-over-a-document-1440-light"))
        drag(page, "dragleave", [("two.pdf", b"")])
        expect(page.locator(".drop")).to_be_hidden()

        steps = [{"open": True}, *a_page(1), *a_page(2), {"finish": True}]
        drop(page, ("two.pdf", scripted(steps, text_pages(2))))
        expect(page.locator(".name h1")).to_have_text("two.pdf")
        expect(dock_heading(page)).to_have_text(SOUND)
        # With --forget the list says how long they are kept.
        page.get_by_role("link", name="Documents").click()
        expect(page.get_by_role("region", name="Your documents")).to_contain_text(
            "removed when the app stops"
        )
    assert tab.errors == []


@pytest.mark.parametrize(
    ("name", "content", "heading", "said"),
    [
        (
            "figures.xlsx",
            b"PK\x03\x04 not a picture",
            "figures.xlsx is not a PDF or a picture",
            "PDF, PNG and JPEG",
        ),
        ("payslip.pdf", locked_pdf(), "payslip.pdf cannot be opened", "password"),
        (
            "minutes.pdf",
            text_pages(3),
            "minutes.pdf has too many pages",
            "more than 2 pages",
        ),
        ("nothing.pdf", b"", "nothing.pdf is not a PDF or a picture", "It is empty"),
        (
            '<img src=x onerror="window.__ran=1">.pdf',
            b"not a document",
            '<img src=x onerror="window.__ran=1">.pdf is not a PDF or a picture',
            "PDF, PNG and JPEG",
        ),
    ],
    ids=["another kind", "a password", "too many pages", "empty", "a name of markup"],
)
def test_a_refusal_is_said_in_words(
    open_tab: Open,
    browser_name: str,
    request: pytest.FixtureRequest,
    name: str,
    content: bytes,
    heading: str,
    said: str,
) -> None:
    request_id = request.node.callspec.id.split("-", 1)[-1].replace(" ", "-")
    tab = open_tab()
    with app_with(flags={"--max-pages": "2"}) as app:
        page = home(tab, app)
        drop(page, (name, content))

        alert = page.get_by_role("alert")
        expect(alert.get_by_role("heading")).to_have_text(heading)
        expect(alert).to_contain_text(said)
        expect(page.get_by_role("button", name="Choose another file")).to_be_visible()
        assert page.evaluate("window.__ran === undefined")
        assert page.locator(".cover img").count() == 0
        if name == "payslip.pdf":
            assert_no_finding_of_axe(tab)
        page.evaluate("document.fonts.ready")
        shoot(tab, screenshots(browser_name, f"refused-{request_id}-1440-light"))
    # A refused upload is an answer of the app, which the browser notes.
    assert [one for one in tab.errors if "status of" not in one] == []
    assert tab.violations() == []


def test_back_leads_home_from_a_refusal(open_tab: Open) -> None:
    whole = [{"open": True}, *a_page(1), {"finish": True}]
    tab = open_tab()
    with app_with() as app:
        page = home(tab, app)
        here = page.get_by_role("heading", name="Drop a document here.")
        refused = page.get_by_role("alert")

        # Two refusals, one after the other, are one step back from home.
        for name in ("figures.xlsx", "letters.docx"):
            drop(page, (name, b"not a document"))
            expect(refused).to_contain_text(name)
        page.go_back()
        expect(here).to_be_visible()
        expect(refused).to_have_count(0)
        assert page.url == f"{app.origin}/"

        # Dropped over a document: home too, not the document left behind.
        drop(page, ("one.pdf", scripted(whole)))
        expect(dock_heading(page)).to_have_text(SOUND)
        drop(page, ("figures.xlsx", b"not a document"))
        expect(refused).to_contain_text("figures.xlsx")
        page.go_back()
        expect(here).to_be_visible()
        expect(refused).to_have_count(0)
    assert [one for one in tab.errors if "status of" not in one] == []


def test_a_file_too_large_is_refused_before_it_is_sent(
    open_tab: Open, browser_name: str
) -> None:
    tab = open_tab()
    with app_with() as app:
        page = home(tab, app)
        # One byte more than is taken, made in the page and not sent to it.
        data = page.evaluate_handle(
            """(size) => {
              const data = new DataTransfer();
              data.items.add(new File([new Uint8Array(size)], 'annual-accounts.pdf'));
              return data;
            }""",
            100 * 1024**2 + 1,
        )
        for event in ("dragenter", "drop"):
            page.dispatch_event("body", event, {"dataTransfer": data})

        alert = page.get_by_role("alert")
        expect(alert).to_contain_text("annual-accounts.pdf is too large")
        expect(alert).to_contain_text("up to 100 MB")
        shoot(tab, screenshots(browser_name, "refused-too-large-1440-light"))
    assert not any(
        request.method == "POST" and request.url.endswith("/api/documents")
        for request in tab.requests
    )


@pytest.mark.parametrize(
    ("why", "heading", "starts_one"),
    [
        ("no_engine", "No engine is running", True),
        ("no_engine", "No engine is running", False),
        ("engine_not_answering", "The engine does not answer", True),
        ("engine_stopped", "The engine stopped", True),
        ("engine_wrong_model", "The engine serves another model", True),
        ("layout_model_missing", "The layout model is not here", False),
    ],
)
def test_a_reading_that_cannot_run_says_what_to_do(
    open_tab: Open,
    browser_name: str,
    monkeypatch: pytest.MonkeyPatch,
    why: str,
    heading: str,
    starts_one: bool,
) -> None:
    can_set_one_up(monkeypatch, starts_one)
    tab = open_tab()
    with standin_engine() as engine:
        # That it serves another model is said so of an engine that was named: at
        # the default address it is something else that listens.
        address = EngineAddress(engine.url, named=why == "engine_wrong_model")
        with app_with(address=address) as app:
            page = home(tab, app)
            drop(page, ("letter.pdf", scripted([{"open": True}, {"fail": why}])))

            expect(dock_heading(page)).to_have_text(heading)
            # The layout model is fetched by a command on every computer; an engine
            # that is not answering is not one to set up.
            if (starts_one and why == "no_engine") or why == "layout_model_missing":
                expect(page.locator(".dock code")).not_to_be_empty()
            else:
                expect(page.locator(".dock code")).to_have_count(0)
            if why == "no_engine" and not starts_one:
                expect(page.locator(".dock")).to_contain_text("No engine is running at")
            expect(page.get_by_role("button", name="Read it again")).to_be_visible()
            expect(page.get_by_role("button", name="Delete")).to_be_visible()
            name = why if starts_one else f"{why}-no-command"
            shoot(tab, screenshots(browser_name, f"{name}-1440-light"))
    assert tab.errors == []


def test_an_engine_elsewhere_is_named_while_a_document_is_read(
    open_tab: Open, browser_name: str, tmp_path: Path
) -> None:
    gate = tmp_path / "go"
    tab = open_tab()
    with standin_engine() as engine:
        port = engine.url.rsplit(":", 1)[1]
        # Not a loopback address, and yet nothing leaves this computer.
        address = EngineAddress(f"http://0.0.0.0:{port}", named=True)
        with running(address, command=_COMMAND) as app:
            page = home(tab, app)
            drop(page, ("statement.pdf", replayed(gate)))
            step(gate, steps_of(1)[0])
            sent = page.locator(".sent")
            expect(sent).to_have_text(f"Pictures of its parts go to 0.0.0.0:{port}")
            expect(sent).to_be_visible()
            shoot(tab, screenshots(browser_name, "remote-1440-light"))
            page.set_viewport_size({"width": 390, "height": 844})
            expect(sent).to_be_visible()
            gate.touch()
            expect(dock_heading(page)).to_have_text(READ)
            # A part was not read, so there is a button that would send it again.
            expect(sent).to_have_text(
                f"If it is read again, pictures of its parts go to 0.0.0.0:{port}"
            )


def test_an_engine_the_app_did_not_start_is_named_once(
    open_tab: Open, browser_name: str, tmp_path: Path
) -> None:
    gate = tmp_path / "go"
    tab = open_tab()
    with app_with() as app:
        page = home(tab, app)
        drop(page, ("statement.pdf", replayed(gate)))
        step(gate, steps_of(1)[0])
        said = page.get_by_text(re.compile(r"^Read by the engine at 127\.0\.0\.1:\d+$"))
        expect(said).to_be_visible()
        expect(said).to_have_count(1)
        expect(page.locator(".sent")).to_have_count(0)
        gate.touch()
        expect(dock_heading(page)).to_have_text(READ)
        shoot(tab, screenshots(browser_name, "read-at-1440-light"))
        page.set_viewport_size({"width": 390, "height": 844})
        expect(said).to_be_visible()
        assert page.evaluate("document.body.scrollWidth <= window.innerWidth")
        shoot(tab, screenshots(browser_name, "read-at-390-light"))
    assert tab.errors == []


def test_budgets_hold_while_500_pages_arrive(open_tab: Open, tmp_path: Path) -> None:
    """C321: at most 12 pictures and 8,000 nodes, also while pages keep coming."""
    gate = tmp_path / "go"
    steps: list[object] = [{"open": True}]
    for number in range(1, 501):
        steps += a_page(number, 3)
        if number in (1, 250):
            steps.append({"gate": f"{gate}.{number}"})
    steps.append({"finish": True})
    tab = open_tab()
    tab.context.add_init_script(COUNT_PICTURES)
    with app_with() as app:
        page = home(tab, app)
        drop(page, ("minutes.pdf", scripted(steps, text_pages(500))))
        expect(page.locator(".thumb")).to_have_count(500, timeout=60_000)
        expect(page.locator('.page[data-page="1"]')).to_contain_text(
            "Part 1 of page 1.", timeout=60_000
        )
        assert page.evaluate(NODES) <= 8000
        step(gate, 1)
        expect(page.get_by_role("progressbar")).to_have_attribute(
            "aria-valuenow", "250", timeout=60_000
        )
        filled = page.evaluate(
            """() => {
              const bar = document.querySelector('.dock .bar');
              return bar.querySelector('.done').getBoundingClientRect().width
                / bar.getBoundingClientRect().width;
            }"""
        )
        assert abs(filled - 0.5) < 0.02
        page.locator(".thumb").nth(200).click()
        expect(page.locator('.page[data-page="201"]')).to_contain_text(
            "Part 1 of page 201.", timeout=60_000
        )
        assert page.evaluate(NODES) <= 8000
        assert page.evaluate("window.__most") <= 12
        step(gate, 250)
        expect(dock_heading(page)).to_have_text(SOUND, timeout=60_000)
        assert page.evaluate(NODES) <= 8000
        assert page.evaluate("window.__most") <= 12
    assert tab.errors == []


@pytest.mark.parametrize("theme", ["light", "dark"])
@pytest.mark.parametrize("width", [1440, 390])
def test_each_state_is_drawn(
    open_tab: Open,
    browser_name: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    width: int,
    theme: str,
) -> None:
    """The screenshots that are looked at beside the design's."""
    can_set_one_up(monkeypatch, True)
    gate = tmp_path / "go"
    tab = open_tab(width=width, height=900 if width > 1000 else 844, color_scheme=theme)

    def shot(name: str) -> None:
        tab.page.evaluate(_AT_REST)
        shoot(tab, screenshots(browser_name, f"{name}-{width}-{theme}"))

    with app_with() as app:
        page = home(tab, app)
        shot("home")
        drag(page, "dragenter", [("a.pdf", b"")])
        shot("home-drag-over")
        drag(page, "dragleave", [("a.pdf", b"")])

        drop(page, ("statement-march.pdf", replayed(gate)))
        expect(page.locator(".thumb")).to_have_count(3)
        shot("opened")
        laid_out, read = steps_of(1)
        step(gate, *range(laid_out, laid_out + 6))
        expect(page.locator('.page[data-page="1"]')).to_contain_text("Quillhaven")
        if width > 1000:
            expect(page.locator('.paper[data-page="1"] img')).to_be_visible()
        shot("reading-midway")
        if width < 1000:
            page.get_by_role("button", name="Page", exact=True).click()
            expect(page.locator('.paper[data-page="1"] img')).to_be_visible()
            shot("reading-the-page")
            page.get_by_role("button", name="Text", exact=True).click()
        step(gate, *range(laid_out + 6, read + 1), steps_of(2)[0])
        expect(dock_heading(page)).to_have_text("Reading page 2 of 3")
        page.get_by_role("button", name="Stop").click()
        expect(dock_heading(page)).to_have_text("You stopped the reading")
        shot("stopped")
        for made in tmp_path.glob("go.*"):
            made.unlink()
        gate.touch()
        page.get_by_role("button", name="Read it again").click()
        expect(dock_heading(page)).to_have_text(READ)
        shot("read")
        page.get_by_role("link", name="Documents").click()
        expect(page.get_by_role("region", name="Your documents")).to_be_visible()
        shot("home-with-documents")
        assert_no_finding_of_axe(tab)

        drop(page, ("payslip.pdf", locked_pdf()))
        expect(page.get_by_role("alert")).to_be_visible()
        shot("refused")

        fails = scripted([{"open": True}, {"fail": "no_engine"}], text_pages(2))
        drop(page, ("letter.pdf", fails))
        expect(dock_heading(page)).to_have_text("No engine is running")
        expect(page.locator(".dock code")).to_be_visible()
        shot("no-engine")
    assert [one for one in tab.errors if "status of" not in one] == []


def test_reading_it_again_keeps_what_was_read_on_the_screen(
    open_tab: Open, tmp_path: Path
) -> None:
    gate = tmp_path / "go"
    gate.touch()
    tab = open_tab()
    with app_with() as app:
        page = home(tab, app)
        drop(page, ("statement.pdf", replayed(gate)))
        expect(dock_heading(page)).to_have_text(READ)
        gate.unlink()

        page.get_by_role("button", name="Read it again").click()

        expect(dock_heading(page)).to_have_text("Reading page 1 of 3")
        expect(page.locator('.page[data-page="1"]')).to_contain_text("Quillhaven")
        expect(page.locator('.paper[data-page="1"] img')).to_be_visible(timeout=_DRAWN)
        expect(page.locator(".thumb img").first).to_be_visible(timeout=_DRAWN)
        # Until the new reading has found a page's parts.
        step(gate, steps_of(1)[0])
        expect(page.locator('.page[data-page="2"] .part')).to_have_count(0)
        gate.touch()
        expect(dock_heading(page)).to_have_text(READ)
    assert tab.errors == []


def test_a_page_that_was_not_read_is_marked_in_the_strip_and_focus_is_kept(
    open_tab: Open, browser_name: str, tmp_path: Path
) -> None:
    gate = tmp_path / "go"
    tab = open_tab()
    with app_with() as app:
        page = home(tab, app)
        steps = [{"open": True}, *a_page(1), {"gate": str(gate)}]
        drop(page, ("two.pdf", scripted(steps, text_pages(2))))
        first = page.locator('.page[data-page="1"] .part').first
        expect(first).to_contain_text("Part 1 of page 1.")
        # By the keyboard alone. With a part chosen the reading is stopped from the
        # masthead.
        first.focus()
        page.keyboard.press("Enter")
        stop = page.locator("header.masthead").get_by_role("button", name="Stop")
        stop.focus()

        page.keyboard.press("Enter")

        expect(page.locator(".progress")).to_have_text("Stopped")
        expect(dock_heading(page)).to_be_focused()
        outline = "getComputedStyle(document.activeElement).outlineStyle"
        assert page.evaluate(outline) != "none"
        unread = page.locator('.thumb[data-page="2"]')
        expect(unread.locator(".signs .ended")).to_be_visible()
        expect(page.locator('.thumb[data-page="1"] .signs .ended')).to_have_count(0)
        shoot(tab, screenshots(browser_name, "stopped-strip-1440-light"))
    assert tab.errors == []


def test_where_pictures_go_is_said_of_this_start_s_engine(
    open_tab: Open, tmp_path: Path
) -> None:
    folder, gate = tmp_path / "kept", tmp_path / "go"
    tab = open_tab()
    content = scripted([{"open": True}, *a_page(1), {"gate": str(gate)}], text_pages(2))
    with standin_engine() as engine:
        port = engine.url.rsplit(":", 1)[1]
        elsewhere = EngineAddress(f"http://0.0.0.0:{port}", named=True)
        with app_with(address=elsewhere, folder=folder) as app:
            page = home(tab, app)
            drop(page, ("letter.pdf", content))
            expect(page.locator('.page[data-page="1"]')).to_contain_text("Part 1")
            document = page.url.rsplit("doc=", 1)[1]
    tab.errors.clear()  # The browser's own word of the calls that failed.

    def opened(app: Running) -> Locator:
        again = open_tab()
        again.page.goto(f"{app.origin}/#token={TOKEN}&doc={document}")
        expect(again.page.get_by_role("button", name="Read it again")).to_be_visible()
        return again.page.locator(".sent")

    with app_with(folder=folder) as app:
        went = f"Pictures of its parts went to 0.0.0.0:{port}"
        expect(opened(app)).to_have_text(went)
    other = EngineAddress("http://engine.example:9", named=True)
    with app_with(address=other, folder=folder) as app:
        expect(opened(app)).to_have_text(
            "If it is read again, pictures of its parts go to engine.example:9; "
            f"before, they went to 0.0.0.0:{port}"
        )


def test_the_list_stays_while_the_app_does_not_answer(
    open_tab: Open, tmp_path: Path
) -> None:
    gate = tmp_path / "go"
    tab = open_tab()
    with app_with() as app:
        page = home(tab, app)
        drop(page, ("statement.pdf", replayed(gate)))
        expect(dock_heading(page)).to_have_text("Reading page 1 of 3")
        page.get_by_role("link", name="Documents").click()
        kept = page.get_by_role("region", name="Your documents")
        expect(kept).to_contain_text("statement.pdf")

        page.route(f"{app.origin}/api/documents", lambda route: route.abort())
        expect(page.get_by_text("The app does not answer.")).to_be_visible()
        expect(kept).to_contain_text("statement.pdf")
        page.unroute(f"{app.origin}/api/documents")
        gate.touch()

        expect(page.get_by_text("The app does not answer.")).to_have_count(0)
        expect(kept).to_contain_text("1 place was not read")


def test_opening_a_document_or_a_sample_asks_an_engine_elsewhere_nothing(
    open_tab: Open,
) -> None:
    with listening(200) as engine:
        # Not a loopback address, and yet nothing leaves this computer.
        address = EngineAddress(f"http://0.0.0.0:{engine.port}", named=True)
        with running(address, command=_COMMAND) as app:
            content = scripted([{"open": True}, *a_page(1), {"finish": True}])
            kept = taken(app, content)
            read(app, kept)
            assert engine.asked == []
            for document in ("statement", kept):
                tab = open_tab()
                tab.page.goto(f"{app.origin}/#token={TOKEN}&doc={document}")
                expect(tab.page.locator(".part").first).to_be_visible()
                assert tab.errors == []
            # What a part that was not read can be sent to is still named.
            expect(tab.page.locator(".name h1")).to_be_visible()

    assert engine.asked == []


# Counts the writes to where an element is scrolled to, and what each would move.
_WRITES = """
window.__writes = [];
const place = Object.getOwnPropertyDescriptor(Element.prototype, "scrollTop");
Object.defineProperty(Element.prototype, "scrollTop", {
  configurable: true,
  get: place.get,
  set(to) {
    window.__writes.push([this.classList[1] ?? this.classList[0],
      to - place.get.call(this)]);
    place.set.call(this, to);
  },
});
"""


def test_nothing_is_scrolled_as_text_arrives_below_what_is_looked_at(
    open_tab: Open, tmp_path: Path
) -> None:
    """A write to where a pane is scrolled, even one that moves nothing, ends a
    scroll that the person's hand began and that is still gliding."""
    gate = tmp_path / "go"
    tab = open_tab(height=500)
    tab.context.add_init_script(_WRITES)
    with app_with() as app:
        page = home(tab, app)
        drop(page, ("statement.pdf", replayed(gate)))
        first, second = steps_of(1), steps_of(2)
        step(gate, *range(first[0], first[1] + 1))
        expect(page.locator('.page[data-page="1"]')).to_contain_text("Quillhaven")
        expect(dock_heading(page)).to_have_text("Reading page 2 of 3")
        # The person looks at the end of the first page, the second below it.
        page.mouse.move(1000, 200)
        page.mouse.wheel(0, 1)
        page.evaluate(
            """() => {
              const next = document.querySelector('.page[data-page="2"]');
              document.querySelector('.texts').scrollTop = next.offsetTop - 250;
            }"""
        )
        page.evaluate(_AT_REST)
        page.evaluate("window.__writes.length = 0")

        step(gate, *range(second[0], second[1] + 1))
        expect(dock_heading(page)).to_have_text("Reading page 3 of 3")
        expect(page.locator('.page[data-page="2"] .part').first).to_be_attached()
        page.evaluate(_AT_REST)

        writes = page.evaluate("window.__writes")
    assert [one for one in writes if one[0] in ("texts", "strip")] == []


def test_the_strip_stays_where_the_person_scrolled_it(
    open_tab: Open, tmp_path: Path
) -> None:
    tab = open_tab(height=500)
    with app_with() as app:
        page = home(tab, app)
        steps = [{"open": True}, {"gate": str(tmp_path / "never")}]
        drop(page, ("long.pdf", scripted(steps, text_pages(30))))
        expect(page.locator(".thumb")).to_have_count(30)
        page.evaluate("document.querySelector('.strip').scrollTop = 600")
        page.evaluate(_AT_REST)
        before = page.evaluate("document.querySelector('.strip').scrollTop")

        # The pages move under it, and the one on the screen is still the first.
        page.evaluate("document.querySelector('.pages').scrollTop = 8")
        page.evaluate(_AT_REST)

        assert before > 0
        assert page.evaluate("document.querySelector('.strip').scrollTop") == before


@pytest.mark.parametrize("starts", [True, False], ids=["starts", "does not start"])
def test_the_view_says_that_the_engine_is_starting(
    starts: bool,
    open_tab: Open,
    browser_name: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    go = threading.Event()
    run = local_engine.running

    @contextlib.contextmanager
    def held(*args: Any, **kwargs: Any) -> Generator[Any]:
        go.wait(60)
        with run(*args, **kwargs) as engine:
            yield engine

    monkeypatch.setattr(local_engine, "running", held)
    if not starts:
        monkeypatch.setenv("STANDIN_MODE", "exit")
    cache = tmp_path / "engine"
    cache.mkdir()
    said = "The first time after a start this takes a moment."
    tab = open_tab()
    with local_engine_set_up(cache, layout_files=()) as local:
        address = EngineAddress(nothing_listens())
        with running(address, command=_COMMAND, local=local) as app:
            page = home(tab, app)
            drop(page, ("letter.pdf", scripted([{"open": True}, *a_page(1)])))

            expect(dock_heading(page)).to_have_text("Starting the engine")
            expect(page.locator(".dock")).to_contain_text(said)
            expect(page.locator(".progress")).to_have_text("Starting the engine")
            expect(page.locator("[aria-live]").filter(has_text=said)).to_have_count(1)
            shoot(tab, screenshots(browser_name, "engine-starting-1440-light"))
            go.set()

            if starts:
                expect(page.locator(".progress")).not_to_have_text(
                    "Starting the engine"
                )
                expect(page.locator(".dock")).not_to_contain_text(said)
            else:
                expect(dock_heading(page)).to_have_text("The engine did not start")
                expect(page.locator(".dock")).to_contain_text("Read the document again")
                expect(page.get_by_role("button", name="Read it again")).to_be_visible()
    assert tab.errors == []


def test_both_views_follow_a_reading_and_the_marks_come_at_its_end(
    open_tab: Open, browser_name: str, tmp_path: Path
) -> None:
    gate = tmp_path / "go"
    tab = open_tab(height=600)
    with app_with() as app:
        page = home(tab, app)
        drop(page, ("statement.pdf", replayed(gate)))
        step(gate, steps_of(1)[0])
        one = page.locator(".one-view")
        masthead = page.locator(".masthead")
        found = page.locator(".masthead .status")
        expect(dock_heading(page)).to_have_text("Reading page 1 of 3")

        # One at a time while it is read: how the reading stands, and no mark.
        page.keyboard.press("v")
        expect(one).to_be_visible()
        expect(one.get_by_role("heading")).to_have_text("Reading page 1 of 3")
        expect(masthead.get_by_role("button", name="Stop")).to_be_visible()
        expect(found).to_have_count(0)
        # The letters do nothing where there is no mark, and take nothing away.
        for key in ("j", "k", "z"):
            page.keyboard.press(key)
        expect(one.get_by_role("heading")).to_have_text("Reading page 1 of 3")
        masthead.get_by_role("button", name="Stop").click()

        # Stopped with nothing read: still no mark, and nothing is said of it.
        expect(one.get_by_role("heading")).to_have_text("You stopped the reading")
        expect(one.get_by_role("button", name="Read it again")).to_be_visible()
        expect(found).to_have_count(0)
        expect(page.locator("body")).not_to_contain_text("No problem found")
        shoot(tab, screenshots(browser_name, "one-stopped-1440-light"))
        # A letter pressed on a button, or behind a question, does not act.
        one.get_by_role("button", name="Delete").click()
        asked = page.get_by_role("dialog")
        expect(asked).to_be_visible()
        page.keyboard.press("v")
        expect(asked).to_be_visible()
        page.keyboard.press("Escape")
        expect(asked).to_be_hidden()
        expect(one).to_be_visible()

        # Read again, to its end: the marks come, and it goes to the first.
        one.get_by_role("button", name="Read it again").click()
        expect(one.get_by_role("heading")).to_have_text("Reading page 1 of 3")
        gate.touch()
        expect(found).to_be_visible()
        one.get_by_role("button", name="Start with the first").click()
        expect(one.locator(".why")).to_contain_text("could not be read")
        expect(one).not_to_contain_text("You can look at each page")
        shoot(tab, screenshots(browser_name, "one-read-1440-light"))
        page.keyboard.press("v")
        expect(page.locator(".one-view .why")).to_be_hidden()
    assert tab.errors == []


_SCROLL_AT_REST = """() => new Promise((done) => {
  const pane = document.querySelector('.texts');
  let last = -1;
  let same = 0;
  const look = () => {
    same = pane.scrollTop === last ? same + 1 : 0;
    last = pane.scrollTop;
    if (same > 20) done(); else requestAnimationFrame(look);
  };
  look();
})"""


def test_marks_arrive_without_moving_what_is_looked_at(
    open_tab: Open, tmp_path: Path
) -> None:
    gate = tmp_path / "go"
    tab = open_tab(height=500)
    with app_with() as app:
        page = home(tab, app)
        drop(page, ("statement.pdf", replayed(gate)))
        step(gate, *range(1, steps_of(2)[1] + 1))
        expect(dock_heading(page)).to_have_text("Reading page 3 of 3")
        page.mouse.move(1000, 200)
        page.mouse.wheel(0, 500)
        page.wait_for_function("() => document.querySelector('.texts').scrollTop > 300")
        # A wheel is followed by scrolling that is still under way.
        page.evaluate(_SCROLL_AT_REST)
        top = """() => {
          const pane = document.querySelector('.texts').getBoundingClientRect().top;
          const found = [...document.querySelectorAll('.texts .part, .texts .folio')]
            .find((one) => one.getBoundingClientRect().bottom > pane + 1);
          return [found.getAttribute('data-page'), found.getAttribute('data-at'),
                  found.getBoundingClientRect().top];
        }"""
        before = page.evaluate(top)
        expect(page.locator(".masthead .status")).to_have_count(0)

        gate.touch()
        expect(page.locator(".masthead .status")).to_be_visible()
        page.wait_for_load_state("networkidle")
        after = page.evaluate(top)

        assert after[:2] == before[:2]
        assert abs(after[2] - before[2]) <= 2, (before, after)
    assert tab.errors == []


def test_a_page_whose_text_is_on_its_way_is_not_said_to_be_empty(
    open_tab: Open, tmp_path: Path
) -> None:
    gate = tmp_path / "go"
    tab = open_tab()
    held: list[Route] = []
    holding = False

    def answer(route: Route) -> None:
        if holding:
            held.append(route)
        else:
            route.continue_()

    with app_with() as app:
        page = home(tab, app)
        page.route("**/pages/1", answer)
        drop(page, ("statement.pdf", replayed(gate)))
        first = page.locator('.page[data-page="1"]')
        expect(dock_heading(page)).to_have_text("Reading page 1 of 3")
        expect(first).to_be_visible()
        holding = True
        laid_out, read = steps_of(1)
        step(gate, *range(laid_out, read + 1), steps_of(2)[0])
        expect(dock_heading(page)).to_have_text("Reading page 2 of 3")

        # What is held of page 1 is of before anything was found on it.
        expect(first.get_by_role("img", name="Not here yet")).to_be_visible()
        expect(first).not_to_contain_text("Nothing was found")

        holding = False
        while held:
            held.pop().continue_()
        expect(first).to_contain_text("Quillhaven")
        gate.touch()
    assert tab.errors == []


def _a_part_fails_first(gate: Path) -> bytes:
    """A page of three parts of which the first fails, and the others are read
    once there is the file."""
    return scripted(
        [
            {"open": True},
            {"lay": 1, "parts": 3},
            {"read": 1, "part": 1, "failed": True},
            {"gate": str(gate)},
            {"read": 1, "part": 2},
            {"read": 1, "part": 3},
            {"done": 1},
            {"finish": True},
        ]
    )


def test_a_part_that_failed_is_no_mark_while_the_rest_is_read(
    open_tab: Open, tmp_path: Path
) -> None:
    tab = open_tab()
    with app_with() as app:
        page = home(tab, app)
        drop(page, ("statement.pdf", _a_part_fails_first(tmp_path / "go")))
        read = page.locator('.page[data-page="1"]')
        expect(read).to_contain_text("could not be read")
        # Nothing to step to or to list, as nothing has been checked.
        expect(page.locator(".dock").get_by_role("button", name="Stop")).to_be_visible()
        expect(page.get_by_role("button", name="See them all")).to_have_count(0)
        page.keyboard.press("o")
        expect(page.get_by_role("region", name="What was found")).to_have_count(0)

        page.keyboard.press("v")
        one = page.locator(".one-view")
        expect(one.get_by_role("heading", name="Reading it")).to_be_visible()
        expect(one.get_by_role("button", name="Stop")).to_be_visible()
        page.locator(".masthead").get_by_role("button", name="Stop").click()

        # Stopped in this view: how it stands, what can be done, the way to marks.
        stopped = one.get_by_role("heading", name="You stopped the reading")
        expect(stopped).to_be_visible()
        expect(one.get_by_role("button", name="Read it again")).to_be_visible()
        expect(one.get_by_role("button", name="Delete")).to_be_visible()
        expect(page.locator(".announcer")).to_have_text("")
        one.get_by_role("button", name="Start with the first").click()
        expect(one.locator(".why")).to_contain_text("could not be read")
        # At a mark too.
        expect(stopped).to_be_visible()
        expect(one.get_by_role("button", name="Read it again")).to_be_visible()
        expect(one.get_by_role("button", name="Delete")).to_be_visible()
    assert tab.errors == []


def test_a_reading_that_ends_in_one_at_a_time_offers_its_marks(
    open_tab: Open, tmp_path: Path
) -> None:
    gate = tmp_path / "go"
    tab = open_tab()
    with app_with() as app:
        page = home(tab, app)
        drop(page, ("statement.pdf", _a_part_fails_first(gate)))
        expect(page.locator('.page[data-page="1"]')).to_contain_text("could not")
        page.keyboard.press("v")
        one = page.locator(".one-view")
        expect(one.get_by_role("heading", name="Reading it")).to_be_visible()
        gate.touch()

        head = one.get_by_role("heading", name="One place was not read")
        expect(head).to_be_visible()
        expect(one.get_by_role("button", name="Read it again")).to_be_visible()
        expect(one.get_by_role("button", name="Delete")).to_be_visible()
        # One thing is said of the end, not two at once.
        expect(page.locator(".announcer")).to_have_text("")
        page.keyboard.press("j")
        expect(one.locator(".why")).to_contain_text("could not be read")
        # At a mark they are behind the dots above.
        expect(in_menu(page, "Read it again")).to_be_visible()
    assert tab.errors == []


def test_print_that_no_part_was_found_for_is_named_as_print(
    open_tab: Open, tmp_path: Path
) -> None:
    around = "print {}is in no region that layout detection found: not read"
    elements = [
        element(
            number,
            type="other",
            status="failed",
            error={"message": around.format(where)},
        )
        for number, where in enumerate(("here ", "in several places of this page "), 1)
    ]
    opened = files(tmp_path, plain_pages(1), elements)
    one_place = "Print here was not read."
    several = "Print in several places here was not read."
    tab = open_tab()
    with running(opened=opened) as app:
        page = open_document(tab, app, "opened")
        read = page.locator('.page[data-page="1"]')
        expect(read.get_by_role("group", name="Print, page 1, not read")).to_have_count(
            2
        )
        expect(read).to_contain_text(f"{one_place} Look at it on the page.")
        expect(read).to_contain_text(f"{several} Look at it on the page.")

        page.keyboard.press("o")
        listed_places = page.get_by_role("region", name="What was found")
        expect(listed_places.locator(".found-item")).to_have_count(2)
        expect(listed_places.locator(".found-item").first).to_contain_text("Print")
        page.keyboard.press("o")

        page.keyboard.press("j")
        expect(page.locator(".dock .reason")).to_have_text(one_place)
        page.keyboard.press("v")
        why = page.locator(".one-view .why")
        expect(why).to_have_text(one_place)
        page.keyboard.press("j")
        expect(why).to_have_text(several)
        expect(page.locator("body")).not_to_contain_text("layout detection")
    assert tab.errors == []


@pytest.mark.usefixtures("layout_weights")
def test_a_mark_of_the_old_reading_is_let_go_when_it_is_read_again(
    open_tab: Open,
) -> None:
    tab = open_tab()
    with (
        standin_engine() as engine,
        running(EngineAddress(engine.url), flags={"--concurrency": "1"}) as app,
    ):
        page = home(tab, app)
        # The stand-in cuts off the first text it is ever asked for, so that the
        # second reading reads every part.
        drop(page, ("statement.pdf", text_pages(2)))
        status = page.locator(".masthead .status")
        expect(status).to_contain_text("not read")
        page.keyboard.press("v")
        one = page.locator(".one-view")
        expect(one.locator(".why")).to_contain_text("could not be read")

        in_menu(page, "Read it again").click()

        # The header loses what was not read only as the second reading ends. What
        # it then says of the sums, as the stand-in's table states no total, stood
        # beside the mark before.
        expect(status).to_have_text("Not everything was checked")
        expect(one).to_contain_text("so no sums were checked")
        expect(one.locator(".why")).to_have_count(0)
        expect(page.locator("body")).not_to_contain_text("could not be read")
        page.keyboard.press("v")
        expect(dock_heading(page)).to_have_text("Not everything was checked")
        expect(page.locator(".dock .reason")).to_have_count(0)
    assert tab.errors == []


def _read_whole(tab: Tab, app: Running) -> Page:
    """A one-page document of the app's own, read to its end with nothing left."""
    page = home(tab, app)
    drop(page, ("letter.pdf", scripted([{"open": True}, *a_page(1), {"finish": True}])))
    expect(dock_heading(page)).to_have_text(SOUND)
    return page


def _posted(tab: Tab) -> list[str]:
    posted = (one.url for one in tab.requests)
    return [url for url in posted if urlsplit(url).path.endswith("/read")]


_WHOLE = (
    "The new reading takes this one\u2019s place. If it stops part way, only what it "
    "had read by then is there."
)


@pytest.mark.parametrize(
    ("width", "view"), [(1440, ""), (1440, "&view=one"), (390, ""), (390, "&view=one")]
)
def test_a_whole_reading_can_be_read_again_after_a_question(
    open_tab: Open, browser_name: str, width: int, view: str
) -> None:
    tab = open_tab(width=width, height=844 if width == 390 else 900)
    with app_with() as app:
        page = _read_whole(tab, app)
        document = page.url.rsplit("doc=", 1)[1]
        page.goto(f"{app.origin}/#token={TOKEN}&doc={document}{view}")
        again = in_menu(page, "Read it again")
        # Quiet, beside Delete and before it.
        expect(again).to_have_class("button plain")
        menu = page.locator("#about-document")
        expect(menu.get_by_role("button", name="Delete")).to_be_visible()
        box = again.bounding_box()
        assert box is not None
        assert box["x"] >= 0
        assert box["x"] + box["width"] <= width

        again.click()
        dialog = page.get_by_role("dialog")
        expect(dialog.get_by_role("heading")).to_have_text("Read it again?")
        expect(dialog.locator("p")).to_have_text(_WHOLE)
        name = f"read-again-{width}{'-one' if view else ''}"
        shoot(tab, screenshots(browser_name, name))
        assert_no_finding_of_axe(tab)
        dialog.get_by_role("button", name="Keep it").click()
        expect(dialog).to_have_count(0)
        assert _posted(tab) == []
        expect(page.get_by_role("button", name="More", exact=True)).to_be_focused()

        in_menu(page, "Read it again").click()
        with page.expect_response(re.compile(r"/read(\?|$)")) as answer:
            dialog.get_by_role("button", name="Read it again").click()
        assert answer.value.status == 202
        # Read again to its end: nothing changed, and it is offered as before.
        until(app, document, lambda found: found["state"] == "finished")
        expect(in_menu(page, "Read it again")).to_be_visible()
        assert len(_posted(tab)) == 1
    assert tab.errors == []
    assert tab.violations() == []


@pytest.mark.parametrize("view", ["", "&view=one"])
def test_a_refused_reading_of_a_whole_document_is_said(
    open_tab: Open, view: str
) -> None:
    tab = open_tab()
    with app_with() as app:
        page = _read_whole(tab, app)
        document = page.url.rsplit("doc=", 1)[1]
        page.goto(f"{app.origin}/#token={TOKEN}&doc={document}{view}")
        page.route(
            re.compile(r".*/read(\?.*)?$"),
            lambda route: route.fulfill(status=409, json={"error": "held"}),
        )
        in_menu(page, "Read it again").click()
        page.get_by_role("dialog").get_by_role("button", name="Read it again").click()
        expect(page.get_by_role("alert")).to_have_text(
            "Another copy of the app on this computer is reading it."
        )
    assert all("status of 409" in one for one in tab.errors)


def test_a_sample_and_a_result_that_was_opened_are_not_offered_to_be_read(
    open_tab: Open, tmp_path: Path
) -> None:
    opened = files(tmp_path, plain_pages(1), [element(1)])
    tab = open_tab()
    with running(opened=opened) as app:
        for document in ("statement", "opened"):
            page = open_document(tab, app, document)
            expect(page.locator(".part").first).to_be_visible()
            expect(page.locator(".dock h2")).to_be_visible()
            expect(page.get_by_role("button", name="Read it again")).to_have_count(0)
    assert tab.errors == []


@pytest.mark.parametrize("view", ["", "&view=one"])
def test_a_whole_result_that_a_new_reading_left_is_asked_about_again(
    open_tab: Open, tmp_path: Path, view: str
) -> None:
    gate = tmp_path / "go"
    gate.touch()
    content = scripted(
        [{"open": True}, {"gate": str(gate)}, *a_page(1), {"finish": True}]
    )
    tab = open_tab()
    with app_with() as app:
        page = home(tab, app)
        drop(page, ("letter.pdf", content))
        expect(dock_heading(page)).to_have_text(SOUND)
        document = page.url.rsplit("doc=", 1)[1]
        page.goto(f"{app.origin}/#token={TOKEN}&doc={document}{view}")
        again = page.get_by_role("button", name="Read it again", exact=True)
        dialog = page.get_by_role("dialog")

        # Read again, and stopped before anything of it was told.
        gate.unlink()
        in_menu(page, "Read it again").click()
        dialog.get_by_role("button", name="Read it again").click()
        page.get_by_role("button", name="Stop").first.click()
        heading = page.get_by_role("heading", name="You stopped the reading")
        expect(heading).to_be_visible()

        # What is shown is the whole result still, and it is asked about.
        again.click()
        expect(dialog.locator("p")).to_have_text(_WHOLE)
        dialog.get_by_role("button", name="Keep it").click()
        expect(dialog).to_have_count(0)
        assert len(_posted(tab)) == 1
    assert tab.errors == []
    assert tab.violations() == []


@pytest.mark.parametrize(
    ("name", "action"), [("Read it again", "Read it again"), ("Delete", "Delete")]
)
def test_a_button_pressed_twice_asks_once(
    open_tab: Open, name: str, action: str
) -> None:
    tab = open_tab()
    with app_with() as app:
        page = _read_whole(tab, app)
        in_menu(page, name).evaluate("button => { button.click(); button.click(); }")
        dialog = page.get_by_role("dialog")
        expect(dialog.get_by_role("button", name=action, exact=True)).to_be_visible()
        dialog.get_by_role("button", name="Keep it").click()
        expect(page.locator("dialog.ask")).to_have_count(0)
        assert _posted(tab) == []
    assert tab.errors == []
    assert tab.violations() == []


def test_a_second_press_that_is_answered_late_asks_nothing_more(open_tab: Open) -> None:
    """What was changed is asked for at each press: the second answer comes only
    after the question of the first was answered."""
    tab = open_tab()
    with app_with() as app:
        page = _read_whole(tab, app)
        held: list[Route] = []

        def hold(route: Route) -> None:
            held.append(route)
            if len(held) == 1:
                route.continue_()

        counted = re.compile(r"/corrections\?count$")
        page.route(counted, hold)
        in_menu(page, "Read it again").evaluate(
            "button => { button.click(); button.click(); }"
        )
        dialog = page.get_by_role("dialog")
        dialog.get_by_role("button", name="Keep it").click()
        assert held
        for late in held[1:]:
            late.continue_()
        page.wait_for_timeout(300)
        expect(page.locator("dialog.ask")).to_have_count(0)
        assert _posted(tab) == []

        # Another press asks again.
        page.unroute(counted)
        in_menu(page, "Read it again").click()
        expect(dialog.get_by_role("button", name="Keep it")).to_be_visible()
        dialog.get_by_role("button", name="Keep it").click()
        expect(page.locator("dialog.ask")).to_have_count(0)
    assert tab.errors == []
    assert tab.violations() == []


def test_a_window_that_missed_the_news_is_shown_what_stands(
    open_tab: Open, tmp_path: Path
) -> None:
    gate = tmp_path / "go"
    content = scripted(
        [
            {"open": True},
            {"lay": 1, "parts": 2},
            {"read": 1, "part": 1},
            {"gate": str(gate)},
            {"read": 1, "part": 2},
            {"done": 1},
            {"finish": True},
        ]
    )
    gate.touch()
    tab, other = open_tab(), open_tab()
    with app_with() as app:
        page = home(tab, app)
        drop(page, ("letter.pdf", content))
        expect(dock_heading(page)).to_have_text(SOUND)
        document = page.url.rsplit("doc=", 1)[1]
        behind = open_document(other, app, document)
        expect(behind.locator(".dock h2")).to_have_text(SOUND)

        # Read anew in the first window, and stopped with a part of it read.
        gate.unlink()
        in_menu(page, "Read it again").click()
        page.get_by_role("dialog").get_by_role("button", name="Read it again").click()
        until(
            app,
            document,
            lambda _: (
                [one["status"] for one in page_of(app, document, 1)["elements"]]
                == ["succeeded", "waiting"]
            ),
        )
        page.get_by_role("button", name="Stop").first.click()
        expect(dock_heading(page)).to_have_text("You stopped the reading")

        # The other still shows the first reading, and asks from it.
        in_menu(behind, "Read it again").click()
        dialog = behind.get_by_role("dialog")
        dialog.get_by_role("button", name="Read it again").click()

        expect(behind.get_by_role("alert")).to_have_text(
            "It was read anew meanwhile: what stands now is shown."
        )
        expect(behind.locator(".dock h2")).to_have_text("You stopped the reading")
        expect(dock_heading(page)).to_have_text("You stopped the reading")
    assert [one for one in other.errors if "status of 412" not in one] == []
    assert tab.errors == []
    assert tab.violations() == other.violations() == []


_KEPT_LINE = "This file was read before: this is the reading that was kept."


@pytest.mark.parametrize(
    ("width", "view"), [(1440, ""), (1440, "&view=one"), (390, ""), (390, "&view=one")]
)
def test_a_file_given_again_says_that_its_kept_reading_was_opened(
    open_tab: Open, browser_name: str, width: int, view: str
) -> None:
    tab = open_tab(width=width, height=844 if width == 390 else 900)
    content = scripted([{"open": True}, *a_page(1), {"finish": True}])
    with app_with() as app:
        page = home(tab, app)
        drop(page, ("letter.pdf", content))
        expect(page.locator(".masthead .status")).to_contain_text(SOUND)
        expect(page.locator(".again")).to_have_count(0)
        document = page.url.rsplit("doc=", 1)[1]
        page.goto(f"{app.origin}/#token={TOKEN}")
        drop(page, ("letter.pdf", content))
        line = page.locator(".masthead .again")
        expect(line).to_contain_text(_KEPT_LINE)
        page.goto(f"{app.origin}/#token={TOKEN}&doc={document}{view}")
        expect(line).to_contain_text(_KEPT_LINE)
        again = line.get_by_role("button", name="Read it again")
        box = again.bounding_box()
        assert box is not None
        assert box["x"] + box["width"] <= width
        kind = "-one" if view else ""
        shoot(tab, screenshots(browser_name, f"given-again-{width}{kind}"))
        assert_no_finding_of_axe(tab)

        again.click()
        dialog = page.get_by_role("dialog")
        expect(dialog.locator("p")).to_have_text(_WHOLE)
        dialog.get_by_role("button", name="Keep it").click()
        assert _posted(tab) == []

        # It can be closed, and it is told once: left and opened again, the
        # document says nothing of it.
        line.get_by_role("button", name="Close").click()
        expect(line).to_have_count(0)
        page.reload()
        expect(page.locator(".masthead .status")).to_contain_text(SOUND)
        expect(line).to_have_count(0)
        page.goto(f"{app.origin}/#token={TOKEN}")
        drop(page, ("letter.pdf", content))
        expect(line).to_contain_text(_KEPT_LINE)
        again.click()
        dialog.get_by_role("button", name="Read it again").click()
        expect(line).to_have_count(0)
        until(app, document, lambda found: found["state"] == "finished")
        page.reload()
        expect(page.locator(".desk, .one-view").first).to_be_attached()
        expect(line).to_have_count(0)
    assert tab.errors == []
    assert tab.violations() == []


@pytest.mark.parametrize("name", ["Delete", "Read it again"])
def test_a_question_from_the_menu_gives_the_focus_back_to_the_menu_s_button(
    open_tab: Open, name: str
) -> None:
    tab = open_tab()
    with app_with() as app:
        page = _read_whole(tab, app)
        more = page.get_by_role("button", name="More", exact=True)
        # By the keyboard alone.
        more.focus()
        page.keyboard.press("Enter")
        page.locator("#about-document").get_by_role("button", name=name).focus()
        page.keyboard.press("Enter")
        expect(page.locator("dialog.ask")).to_be_visible()
        page.keyboard.press("Escape")
        expect(page.locator("dialog.ask")).to_have_count(0)
        expect(more).to_be_focused()
    assert tab.errors == []


_SAMPLE_INVOICE = (
    Path(__file__).parents[2] / "src/avikala_app/samples/invoice/document.pdf"
)


def _own(app: Running, count: int, name: str = "own-{}.pdf") -> list[str]:
    """The IDs of so many documents of a person's own, read."""
    found: list[str] = []
    for at in range(count):
        # Each another file, as the app would open the one it has.
        held = _SAMPLE_INVOICE.read_bytes().replace(b"%%EOF", b"%%%%EOF\n%%%d" % at, 1)
        found.append(
            taken(app, scripted([{"replay": "invoice"}], held), name.format(at))
        )
        read(app, found[-1])
    return found


_AT = """(selector) => {
  const { left, top, right, bottom } =
    document.querySelector(selector).getBoundingClientRect();
  return { left, top: top + scrollY, right, bottom: bottom + scrollY };
}"""


@pytest.mark.parametrize("width", [1440, 1100, 390])
def test_one_document_of_one_s_own_stands_under_its_heading(
    open_tab: Open, width: int
) -> None:
    """It is not one of our samples, whose row is beside it, and what is said of
    keeping and of deleting all is with it."""
    tab = open_tab(width=width, height=844 if width == 390 else 900)
    with app_with() as app:
        page = home(tab, app)
        samples = page.get_by_role("region", name="Samples")
        expect(samples.get_by_role("link")).to_have_count(5)
        stood = page.evaluate(_AT, "section[aria-label='Samples'] h2")

        _own(app, 1)
        page.reload()
        shelf = page.get_by_role("region", name="Your documents")
        heading = shelf.get_by_role("heading", name="Your documents")
        expect(heading).to_be_visible()
        expect(shelf.locator("img")).to_be_visible(timeout=_DRAWN)
        above = page.evaluate(_AT, "section[aria-label='Your documents'] .about-shelf")
        front = page.evaluate(_AT, "section[aria-label='Your documents'] .front")
        kept = page.evaluate(_AT, "section[aria-label='Your documents'] p.quiet")
        assert abs(above["left"] - front["left"]) < 2
        assert 8 <= front["top"] - above["bottom"] <= 32
        assert above["top"] <= kept["top"]
        assert kept["bottom"] <= front["top"]
        expect(shelf.get_by_role("button", name="Delete all")).to_be_visible()
        if width > 899:
            # Neither the samples nor the words move for it.
            now = page.evaluate(_AT, "section[aria-label='Samples'] h2")
            assert abs(now["top"] - stood["top"]) < 2
            words = page.evaluate(_AT, "main.cover h1")
            assert above["left"] >= words["right"] or above["top"] >= words["bottom"]
    assert tab.errors == []


_PLAIN_TO_SEE = """(node) => {
  let seen = 1;
  for (let at = node; at; at = at.parentElement)
    seen *= Number(getComputedStyle(at).opacity);
  const { width, height } = node.getBoundingClientRect();
  return { seen, width, height };
}"""


@pytest.mark.parametrize("width", [1440, 390])
def test_delete_is_always_to_be_seen_at_each_document(
    open_tab: Open, width: int
) -> None:
    tab = open_tab(width=width, height=844 if width == 390 else 900)
    with app_with() as app:
        _own(app, 3)
        page = home(tab, app)
        shelf = page.get_by_role("region", name="Your documents")
        page.mouse.move(2, 2)
        for at in range(3):
            button = shelf.get_by_role("button", name=f"Delete own-{at}.pdf")
            expect(button).to_have_count(1)
            found = button.evaluate(_PLAIN_TO_SEE)
            assert found["seen"] == 1
            least = 44 if width == 390 else 28
            assert min(found["width"], found["height"]) >= least
            # Beside its document's name, and not over it.
            name = (
                shelf.locator("li").filter(has_text=f"own-{at}.pdf").locator("strong")
            )
            apart = button.evaluate(
                """(button, name) => {
              const range = document.createRange();
              range.selectNodeContents(name);
              const sign = button.querySelector("svg").getBoundingClientRect();
              return [...range.getClientRects()].every(
                (one) => one.right <= sign.left || one.bottom <= sign.top);
            }""",
                name.element_handle(),
            )
            assert apart
        samples = page.get_by_role("region", name="Samples")
        expect(samples.get_by_role("button")).to_have_count(0)
        assert_no_finding_of_axe(tab)
        # The pictures are in: one still asked for would find its document gone.
        for at in range(3):
            one = shelf.locator("li").filter(has_text=f"own-{at}.pdf")
            one.scroll_into_view_if_needed()
            expect(one.locator("img")).to_be_visible()
        shelf.get_by_role("button", name="Delete own-1.pdf").click()
        page.get_by_role("dialog").get_by_role(
            "button", name="Delete", exact=True
        ).click()
        expect(shelf.get_by_role("link")).to_have_count(2)
        expect(shelf.get_by_role("link", name="own-1.pdf")).to_have_count(0)
    assert tab.errors == []


# Names from right to left, from left to right, and of both, long and short.
_NAMES = [
    "بینک-اسٹیٹمنٹ-مارچ-۲۰۲۶.pdf",
    "بل.pdf",
    "بینک کا کھاتہ statement March 2026 برائے مکان نمبر 14 Corn Street.pdf",
    "Statement بینک اسٹیٹمنٹ مارچ of the joint savings account.pdf",
    "statement-of-account-for-the-joint-savings-account-2026.pdf",
]


@pytest.mark.parametrize("width", [1440, 1100, 390, 320])
def test_no_name_in_any_script_runs_under_the_sign_to_delete(
    open_tab: Open, width: int
) -> None:
    """A press at the start of a name is to open the document."""
    tab = open_tab(width=width, height=844)
    with app_with() as app:
        for at, name in enumerate(_NAMES):
            held = _SAMPLE_INVOICE.read_bytes().replace(
                b"%%EOF", b"%%%%EOF\n%%%d" % at, 1
            )
            read(app, taken(app, scripted([{"replay": "invoice"}], held), name))
        page = home(tab, app)
        entries = page.get_by_role("region", name="Your documents").get_by_role(
            "listitem"
        )
        expect(entries).to_have_count(len(_NAMES))
        for entry in entries.all():
            over = entry.evaluate(
                """(entry) => {
              const name = document.createRange();
              name.selectNodeContents(entry.querySelector("strong"));
              const sign = entry.querySelector(".bin").getBoundingClientRect();
              return [...name.getClientRects()].filter((one) =>
                one.right > sign.left && one.left < sign.right
                && one.bottom > sign.top && one.top < sign.bottom).length;
            }"""
            )
            assert over == 0, entry.inner_text()
    assert tab.errors == []


def test_the_documents_pictures_are_as_large_as_shown_and_come_as_they_are_near(
    open_tab: Open,
) -> None:
    tab = open_tab(width=1100, height=700)
    asked: list[tuple[str, int]] = []

    def note(url: str) -> None:
        at = urlsplit(url)
        if at.path.endswith("/image"):
            asked.append((at.path.split("/")[3], int(at.query.split("width=")[1])))

    with app_with() as app:
        own = _own(app, 14)
        page = tab.page
        page.on("request", lambda one: note(one.url))
        home(tab, app)
        shelf = page.get_by_role("region", name="Your documents")
        expect(shelf.get_by_role("link")).to_have_count(14)
        expect(shelf.locator("img").first).to_be_visible(timeout=_DRAWN)
        page.wait_for_load_state("networkidle")
        # The oldest is some windows below.
        assert own[0] not in {id_ for id_, _ in asked}
        shelf.get_by_role("link", name="own-0.pdf").scroll_into_view_if_needed()
        last = shelf.locator("li").filter(has_text="own-0.pdf").locator("img")
        expect(last).to_be_visible(timeout=_DRAWN)
        assert own[0] in {id_ for id_, _ in asked}

        for image in shelf.locator("img:visible").all():
            shown, drawn = image.evaluate(
                "(one) => [one.clientWidth * devicePixelRatio, one.naturalWidth]"
            )
            assert shown <= drawn <= shown + 80, "not the size that is shown"
        # Each is asked for once.
        assert len(asked) == len(set(asked)) == len({id_ for id_, _ in asked})
    assert tab.errors == []


@pytest.mark.parametrize("width", [1440, 1100, 390])
def test_what_can_be_done_with_a_whole_document_is_at_the_panel_s_foot_too(
    open_tab: Open, width: int
) -> None:
    """Where a person looks who has just read that nothing was found."""
    tab = open_tab(width=width, height=844 if width == 390 else 900)
    with app_with() as app:
        page = home(tab, app)
        (id_,) = _own(app, 1)
        page.goto(f"{app.origin}/#token={TOKEN}&doc={id_}")
        dock = page.locator(".dock")
        again = dock.get_by_role("button", name="Read it again")
        delete = dock.get_by_role("button", name="Delete")
        expect(again).to_be_visible()
        expect(delete).to_be_visible()
        # In this order, side by side, and below all that is said there.
        one, other = again.bounding_box(), delete.bounding_box()
        assert one is not None
        assert other is not None
        assert abs(one["y"] - other["y"]) < 1
        assert one["x"] + one["width"] <= other["x"]
        lowest = dock.evaluate(
            "(dock) => Math.max(...[...dock.querySelectorAll('h2, p')]"
            ".map((one) => one.getBoundingClientRect().bottom))"
        )
        assert lowest <= one["y"]
        assert "main" not in (again.get_attribute("class") or "").split()
        # Its word stands at the edge the other words stand at.
        edge = dock.evaluate(
            """(dock) => {
          const left = (node) => {
            const range = document.createRange();
            range.selectNodeContents(node);
            return range.getBoundingClientRect().left;
          };
          const again = dock.querySelector(".of-whole .button");
          return left(again) - left(dock.querySelector("h2"));
        }"""
        )
        assert abs(edge) < 6

        # Behind the dots as well, which say what they are where there is room.
        more = page.get_by_role("button", name="More", exact=True)
        said = more.evaluate("(one) => one.innerText.trim()")
        assert said == ("More" if width >= 1100 else "")
        expect(in_menu(page, "Read it again")).to_be_visible()
        page.keyboard.press("Escape")

        # At a part that is chosen the panel is the part's.
        page.locator(".part").first.click()
        expect(dock.get_by_role("button", name="Read it again")).to_have_count(0)
        expect(more).to_be_visible()
        page.keyboard.press("Escape")
        expect(again).to_be_visible()
        again.click()
        dialog = page.get_by_role("dialog", name="Read it again?")
        dialog.get_by_role("button", name="Keep it").click()
        expect(dialog).to_have_count(0)
        assert_no_finding_of_axe(tab)
    assert tab.errors == []
