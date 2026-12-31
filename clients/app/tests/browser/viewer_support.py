"""What the browser tests of the document view share: opening a document, and
looking at what is chosen and what is held."""

import io
import os
import re
import statistics
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

import pytest
from PIL import Image, ImageChops
from playwright.sync_api import ConsoleMessage, Locator, Page, Request, Response, expect

from browser.conftest import RESULTS, Tab
from webapp_support import TOKEN, Running

AXE = Path(__file__).resolve().parents[2] / "node_modules/axe-core/axe.min.js"

# Counts the pictures the page holds: those made less those released (C321).
COUNT_PICTURES = """
window.__held = new Set();
window.__most = 0;
const make = URL.createObjectURL.bind(URL);
const drop = URL.revokeObjectURL.bind(URL);
URL.createObjectURL = (blob) => {
  const url = make(blob);
  window.__held.add(url);
  window.__most = Math.max(window.__most, window.__held.size);
  return url;
};
URL.revokeObjectURL = (url) => {
  window.__held.delete(url);
  drop(url);
};
"""


# Every node of the page, of any kind, as C321 counts them.
NODES = """(() => {
  const walk = document.createTreeWalker(document, NodeFilter.SHOW_ALL);
  let count = 0;
  while (walk.nextNode()) count += 1;
  return count;
})()"""


def typefaces_in(page: Page) -> None:
    """Wait for the faces of what is drawn now. They come after the first drawing
    and change widths, so that what is measured before them is not where it
    stays; the layout asked for first is what has them fetched."""
    page.evaluate(
        "async () => { document.body.getBoundingClientRect(); "
        "await document.fonts.ready; }"
    )


def open_document(
    tab: Tab, app: Running, document: str, timeout: float | None = None
) -> Page:
    """``timeout`` in milliseconds, for a document that takes long to open."""
    page = tab.page
    page.goto(f"{app.origin}/#token={TOKEN}&doc={document}")
    expect(page.locator(".desk")).to_be_visible(timeout=timeout)
    typefaces_in(page)
    return page


def part(page: Page, number: int, at: int) -> str:
    """The selector of a part of the text, by its page and place."""
    return f'.part[data-page="{number}"][data-at="{at}"]'


def box(number: int, at: int) -> str:
    """The selector of the box of that part on the page."""
    return f'.paper[data-page="{number}"] g[data-at="{at}"]'


# Whether the element lies, up and down, inside what holds it.
_IN_VIEW = """([selector, pane]) => {
  const found = document.querySelector(selector)?.getBoundingClientRect();
  const view = document.querySelector(pane).getBoundingClientRect();
  return Boolean(found) && found.top >= view.top - 1 && found.bottom <= view.bottom + 1;
}"""


def assert_chosen(page: Page, number: int, at: int) -> None:
    """The part is marked on both sides, and both are in sight."""
    expect(page.locator(part(page, number, at))).to_have_class(
        __import__("re").compile(r"\bchosen\b")
    )
    expect(page.locator(box(number, at))).to_have_class(
        __import__("re").compile(r"\bchosen\b")
    )
    expect(page.locator(".part.chosen")).to_have_count(1)
    expect(page.locator(".boxes g.chosen")).to_have_count(1)
    for selector, pane in [
        (part(page, number, at), ".texts"),
        (f"{box(number, at)} rect.hit", ".pages"),
    ]:
        page.wait_for_function(_IN_VIEW, arg=[selector, pane])


def shoot(tab: Tab, path: Path) -> None:
    """A screenshot, without what taking it makes the page complain of: to take
    one, Playwright's WebKit adds a style to the page, which the policy refuses."""
    violations = len(tab.violations())
    errors = len(tab.errors)
    tab.page.screenshot(path=path)
    tab.page.evaluate(f"window.__violations.length = {violations}")
    del tab.errors[errors:]


# What a browser writes of a picture that its document, going, no longer has.
_NO_PICTURE = ("status of 404 (Not Found)", "status of 410 (Gone)")


def deleting(tab: Tab, browser_name: str, document: str) -> Callable[[], None]:
    """Watch ``tab`` from before ``document`` is deleted. What is returned fails for
    any error of the page, saying each with its address, but the two that deleting
    a document while its pictures are fetched gives rise to: a 404, or a 410 while
    its files are being removed, for a picture of that document, once its delete
    had been asked for and if it was then done, and, in WebKit alone, its word of
    a picture let go of while it was still being loaded."""
    picture = re.compile(rf"/api/documents/{document}/pages/\d+/image(\?|$)")
    asked: list[Request] = []
    done: list[Response] = []
    missing: list[str] = []
    elsewhere: list[tuple[str, str]] = []  # Every other line, and its address.

    def sent(request: Request) -> None:
        path = request.url.split("?")[0]
        of_it = path.endswith(("/api/documents", f"/api/documents/{document}"))
        if request.method == "DELETE" and of_it:
            asked.append(request)

    def answered(response: Response) -> None:
        if response.request in asked and response.ok:
            done.append(response)

    def said(message: ConsoleMessage) -> None:
        url = message.location["url"]
        if (
            asked
            and any(one in message.text for one in _NO_PICTURE)
            and picture.search(url)
        ):
            missing.append(message.text)
        else:
            elsewhere.append((message.text, url))

    tab.page.on("request", sent)
    tab.page.on("response", answered)
    tab.page.on("console", said)

    def only() -> None:
        errors = list(tab.errors)
        for one in missing if done else []:
            errors.remove(one)
        if browser_name == "webkit":
            errors = [one for one in errors if "WebKitBlobResource error 1" not in one]
        addressed = [(one, url) for one, url in elsewhere if one in errors]
        assert errors == [], f"left over: {errors}; with their addresses: {addressed}"

    return only


def screenshots(browser_name: str, name: str) -> Path:
    return RESULTS / "screenshots" / browser_name / f"{name}.png"


def assert_no_finding_of_axe(tab: Tab) -> None:
    """axe-core, put in by the test tool itself, which the page's policy does not
    bind, finds nothing."""
    if not AXE.is_file():
        if os.environ.get("AVIKALA_REQUIRE_BROWSERS"):
            pytest.fail("axe-core is not installed: just check-app")
        pytest.skip("axe-core is not installed: just check-app")
    page = tab.page
    violations = len(tab.violations())
    errors = len(tab.errors)
    page.evaluate(AXE.read_text(encoding="utf-8"))
    found: list[dict[str, Any]] = page.evaluate(
        "axe.run(document).then((run) => run.violations.map((one) =>"
        " ({ id: one.id, nodes: one.nodes.slice(0, 3).map((n) => n.html) })))"
    )
    # What axe tries for itself, and the policy refuses, is not the page's.
    page.evaluate(f"window.__violations.length = {violations}")
    del tab.errors[errors:]
    assert found == [], found


def median(times: Sequence[float]) -> float:
    return statistics.median(times)


def differ(one: bytes, other: bytes) -> bool:
    """Whether two pictures differ by more than the smoothing of an edge."""
    first, second = (Image.open(io.BytesIO(data)).convert("L") for data in (one, other))
    changed = ImageChops.difference(first, second).histogram()
    return first.size != second.size or sum(changed[97:]) > 4


def to_next_mark(page: Page) -> None:
    """Press J and wait for the mark it leads to: a page's text is fetched by
    itself and may still be on its way, and a key pressed before the mark is
    there would act on nothing, or on the mark before."""
    at = page.locator(".walk .at")
    expect(at).to_be_visible()
    before = at.inner_text()
    page.keyboard.press("j")
    expect(at).to_have_text(re.compile(r"\d+ of \d+"))
    expect(at).not_to_have_text(before)


def in_menu(page: Page, name: str) -> Locator:
    """What can be done with a document that was read to its end, from the menu
    behind the three dots of the masthead, which is opened for it."""
    page.get_by_role("button", name="More", exact=True).click()
    return page.locator("#about-document").get_by_role("button", name=name)


def open_unsaved(page: Page) -> None:
    """Follow the start page's link to the document with a change that is not saved
    yet, once the page stands still: its note is there before the state of the
    engine above it and the list below, and moves as they come."""
    expect(page.locator(".masthead .engine span").last).to_be_visible()
    expect(page.locator(".issues li").first).to_be_visible()
    page.get_by_role("link", name="Open it").click()
