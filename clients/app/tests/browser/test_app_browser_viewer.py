"""The document view in a real browser: a page beside what was read on it, and
choosing on either side."""

import os
import re
import time
from collections.abc import Generator
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import pytest
from playwright.sync_api import Page, Route, expect
from playwright.sync_api import TimeoutError as PlaywrightTimeout

from avikala_app.engine import EngineAddress
from browser.conftest import Open, Tab
from browser.viewer_support import (
    COUNT_PICTURES,
    NODES,
    assert_chosen,
    assert_no_finding_of_axe,
    box,
    median,
    open_document,
    part,
    screenshots,
    shoot,
)
from opened_support import element, files, plain_pages, result_of
from webapp_support import (
    TOKEN,
    listening,
    nothing_listens,
    opened_with,
    running,
    started,
)

# Six parts on each of thirty pages, but for the second, which is blank; one on the
# twenty-fifth was not read.
_ELEMENTS = [
    element(
        number,
        page,
        **({"status": "failed"} if (page, number) == (25, 3) else {}),
    )
    for page in range(1, 31)
    if page != 2
    for number in range(6)
]


@pytest.fixture(scope="module")
def long_document(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, Path]:
    return files(tmp_path_factory.mktemp("long"), plain_pages(30), _ELEMENTS)


def _clean(tab: Tab) -> None:
    assert tab.errors == []
    assert tab.violations() == []


def test_a_sample_opens_from_the_list_with_no_engine(open_tab: Open) -> None:
    tab = open_tab()
    with running(EngineAddress(nothing_listens())) as app:
        page = tab.page
        page.goto(f"{app.origin}/#token={TOKEN}")
        page.get_by_role("link", name="statement-march.pdf").click()

        expect(page.get_by_role("heading", level=1)).to_have_text("statement-march.pdf")
        expect(page.locator('.paper[data-page="1"] img')).to_be_visible()
        expect(page.locator(".part").first).to_be_visible()
        expect(page.locator('.paper[data-page="1"] g[data-at]')).not_to_have_count(0)
        # And back to the list.
        page.get_by_role("link", name="Documents").click()
        expect(page.get_by_role("heading", name="Samples")).to_be_visible()
        assert page.evaluate("window.__violations") == []
    # Nothing listens where the engine would be, which the server says and the
    # browser does not: the page itself is in order.
    assert tab.errors == []


def test_one_command_shows_a_document_beside_its_result(
    open_tab: Open, tmp_path: Path
) -> None:
    document, result = files(
        tmp_path, plain_pages(1), [element(0, text="Rent for March")]
    )
    tab = open_tab()
    with started(
        tmp_path,
        str(document),
        "--result",
        str(result),
        "--engine-url",
        nothing_listens(),
    ) as app:
        [address] = opened_with(tmp_path)
        tab.page.goto(address, wait_until="commit")
        tab.page.wait_for_url(f"http://127.0.0.1:{app.port}/#doc=opened")
        page = tab.page

        expect(page.get_by_role("heading", level=1)).to_have_text("statement.pdf")
        expect(page.locator('.paper[data-page="1"] img')).to_be_visible()
        expect(page.get_by_text("Rent for March")).to_be_visible()
        # The page left, what was read right.
        left = page.locator(".pagepane").bounding_box()
        right = page.locator(".textpane").bounding_box()
        assert left
        assert right
        assert left["x"] + left["width"] < right["x"]
    _clean(tab)


@pytest.fixture
def viewing(
    open_tab: Open, long_document: tuple[Path, Path]
) -> Generator[tuple[Tab, Page]]:
    tab = open_tab()
    tab.context.add_init_script(COUNT_PICTURES)
    with running(opened=long_document) as app:
        page = open_document(tab, app, "opened")
        expect(page.locator(".part").first).to_be_visible()
        yield tab, page
    _clean(tab)


def test_choosing_on_either_side_by_pointer_shows_the_other(
    viewing: tuple[Tab, Page],
) -> None:
    _, page = viewing

    page.locator(f"{box(1, 4)} rect.hit").click()
    assert_chosen(page, 1, 4)
    page.locator(part(page, 1, 1)).click()
    assert_chosen(page, 1, 1)

    # On a page that was not filled: the strip goes there.
    page.locator('.thumb[data-page="20"]').click()
    page.locator(part(page, 20, 5)).click()
    assert_chosen(page, 20, 5)
    page.locator(f"{box(20, 0)} rect.hit").click()
    assert_chosen(page, 20, 0)
    expect(page.locator(".dock")).to_contain_text("page 20")


def test_choosing_by_keyboard_goes_through_the_pages(
    viewing: tuple[Tab, Page],
) -> None:
    _, page = viewing

    page.keyboard.press("ArrowDown")
    assert_chosen(page, 1, 0)
    expect(page.locator(part(page, 1, 0))).to_be_focused()
    for at in range(1, 6):
        page.keyboard.press("ArrowDown")
        assert_chosen(page, 1, at)
    # Past a blank page to the next that holds something.
    page.keyboard.press("ArrowDown")
    assert_chosen(page, 3, 0)
    page.keyboard.press("ArrowUp")
    assert_chosen(page, 1, 5)
    # A part on the page side is chosen the same way.
    page.locator(".pages").focus()
    page.keyboard.press("ArrowUp")
    assert_chosen(page, 1, 4)
    page.keyboard.press("Escape")
    expect(page.locator(".part.chosen")).to_have_count(0)


def test_a_part_on_a_page_not_yet_filled_is_brought_into_view(
    viewing: tuple[Tab, Page],
) -> None:
    _, page = viewing
    expect(page.locator('.paper[data-page="25"] img')).to_have_count(0)
    expect(page.locator(".dock h2")).to_have_text("One place was not read")

    show = page.get_by_role("button", name="Start with the first")
    show.focus()
    page.keyboard.press("Enter")

    assert_chosen(page, 25, 3)
    expect(page.locator(".dock h2")).to_have_text("Not read")
    expect(page.locator(".dock .reason")).to_contain_text(
        "could not be read. No answer came in time, so nothing of it was read."
    )
    expect(page.locator(".dock .peek img").first).to_be_visible()


def test_a_part_reached_by_tab_is_chosen_with_enter(
    viewing: tuple[Tab, Page],
) -> None:
    _, page = viewing

    page.locator(part(page, 1, 0)).focus()
    page.keyboard.press("Enter")

    assert_chosen(page, 1, 0)


def test_the_places_of_later_tasks_are_there_and_hold_nothing(
    viewing: tuple[Tab, Page],
) -> None:
    _, page = viewing
    names = ["remote", "search", "overview", "progress"]

    for name in names:
        place = page.locator(f'[data-place="{name}"]')
        expect(place).to_have_count(1)
        expect(place.locator("*")).to_have_count(0)
    page.locator(part(page, 1, 0)).click()
    # What can be done with it is there (14.8), and no mark is at hand to answer.
    expect(page.locator('[data-place="actions"]')).to_have_count(1)
    expect(page.get_by_role("button", name="Change it")).to_have_count(1)
    # So nothing is offered that does nothing.
    for name in ("Find", "Right as read"):
        expect(page.get_by_role("button", name=name)).to_have_count(0)


def test_the_page_grows_and_the_fold_moves_without_dragging(
    viewing: tuple[Tab, Page],
) -> None:
    _, page = viewing
    paper = page.locator('.paper[data-page="1"]')
    fitted = paper.bounding_box()
    assert fitted

    page.get_by_role("button", name="Larger").click()
    page.get_by_role("button", name="Larger").click()
    expect(page.get_by_role("button", name="150 %")).to_be_visible()
    larger = paper.bounding_box()
    assert larger
    assert larger["width"] == pytest.approx(1.5 * fitted["width"], abs=1)
    page.get_by_role("button", name="150 %").click()
    expect(page.get_by_role("button", name="Fit")).to_be_visible()

    fold = page.get_by_role("separator", name="Width of the page")
    fold.focus()
    page.keyboard.press("ArrowLeft")
    expect(fold).to_have_attribute("aria-valuenow", "46")
    page.get_by_role("button", name="Wider page").click()
    expect(fold).to_have_attribute("aria-valuenow", "54")
    narrower = paper.bounding_box()
    assert narrower
    assert narrower["width"] > fitted["width"]


def test_on_a_phone_one_side_at_a_time_and_the_place_is_kept(
    open_tab: Open, long_document: tuple[Path, Path]
) -> None:
    tab = open_tab(width=390, height=844)
    with running(opened=long_document) as app:
        page = open_document(tab, app, "opened")
        page.locator(part(page, 1, 2)).click()
        expect(page.locator(".pagepane")).to_be_hidden()

        page.get_by_role("button", name="Page", exact=True).click()

        expect(page.locator(".textpane")).to_be_hidden()
        expect(page.locator(box(1, 2))).to_have_class("chosen  ")
        assert page.evaluate("document.body.scrollWidth <= window.innerWidth")
    _clean(tab)


def test_letting_go_far_from_the_chosen_page_empties_it(
    open_tab: Open, tmp_path: Path
) -> None:
    opened = files(tmp_path, plain_pages(20), [element(0, 1)])
    tab = open_tab()
    with running(opened=opened) as app:
        page = open_document(tab, app, "opened")
        page.locator(part(page, 1, 0)).click()
        page.locator('.thumb[data-page="12"]').click()
        expect(page.locator('.paper[data-page="12"] img')).to_be_visible()
        # What is chosen keeps its page, however far one goes.
        expect(page.locator('.paper[data-page="1"] img')).to_have_count(1)

        page.keyboard.press("Escape")

        expect(page.locator('.paper[data-page="1"] *')).to_have_count(0)
        expect(page.locator('.page[data-page="1"] *')).to_have_count(0)
    _clean(tab)


@pytest.mark.parametrize("number", [2, 6, 11, 12])
def test_a_jump_fills_only_what_is_near_and_keeps_the_page_at_the_top(
    open_tab: Open, tmp_path: Path, number: int
) -> None:
    """With pages so dense that the next one's text is far off; and at the end of
    the document too, where it can be put at the top only once it has filled."""
    elements = [element(at, page) for page in range(1, 13) for at in range(40)]
    opened = files(tmp_path, plain_pages(12), elements)
    tab = open_tab()
    with running(opened=opened) as app:
        page = open_document(tab, app, "opened")
        expect(page.locator(".part").first).to_be_visible()

        page.locator(f'.thumb[data-page="{number}"]').click()

        expect(page.locator(f'.part[data-page="{number}"]').first).to_be_in_viewport()
        page.wait_for_function(
            """(number) => {
              const pane = document.querySelector(".texts").getBoundingClientRect();
              const section = document.querySelector(`.page[data-page="${number}"]`);
              const top = section.getBoundingClientRect().top - pane.top;
              return top >= -1 && top <= 12;
            }""",
            arg=number,
        )
        if number < 12:
            expect(page.locator(f'.page[data-page="{number + 1}"] *')).to_have_count(0)
    _clean(tab)


def test_five_hundred_pages_hold_few_pictures_and_few_nodes(
    open_tab: Open, tmp_path: Path
) -> None:
    """The counts of C321, from the start: wherever one is in the document, with
    pages as dense as a real one's, after jumping about and letting go."""
    elements = [element(number, page) for page in range(1, 501) for number in range(40)]
    opened = files(tmp_path, plain_pages(500), elements)
    tab = open_tab()
    tab.context.add_init_script(COUNT_PICTURES)
    with running(opened=opened) as app:
        page = open_document(tab, app, "opened")
        expect(page.locator(".part").first).to_be_visible()
        found: list[tuple[int, int]] = []
        # Every frame keeps a little once it has been filled: go to many.
        for number in range(1, 501, 9):
            page.locator(f'.thumb[data-page="{number}"]').dispatch_event("click")
            expect(page.locator(f'.part[data-page="{number}"]').first).to_be_visible()
        page.locator(part(page, 496, 3)).click()
        for number in (1, 250, 251, 400, 500, 3):
            page.locator(f'.thumb[data-page="{number}"]').dispatch_event("click")
            expect(page.locator(f'.paper[data-page="{number}"] img')).to_be_visible()
            expect(page.locator(f'.part[data-page="{number}"]').first).to_be_visible()
            page.wait_for_timeout(300)
            found.append((page.evaluate("window.__held.size"), page.evaluate(NODES)))
        # And scrolled through, a screen at a time.
        for _ in range(12):
            page.evaluate("document.querySelector('.pages').scrollTop += 700")
            page.wait_for_timeout(50)
        page.wait_for_timeout(500)
        found.append((page.evaluate("window.__held.size"), page.evaluate(NODES)))
        page.keyboard.press("Escape")
        page.wait_for_timeout(300)
        found.append((page.evaluate("window.__held.size"), page.evaluate(NODES)))
        most = page.evaluate("window.__most")
        # Far away, a page holds neither a picture nor text.
        expect(page.locator('.paper[data-page="400"] *')).to_have_count(0)
        expect(page.locator('.page[data-page="400"] *')).to_have_count(0)

    print(f"pictures held and DOM nodes: {found}; most pictures at once: {most}")
    assert most <= 12
    assert all(held <= 12 and count <= 8000 for held, count in found), found
    _clean(tab)


def test_text_of_a_document_is_text(open_tab: Open, tmp_path: Path) -> None:
    said = '<img src=x onerror="window.ran=1"><script>window.ran=2</script>'
    link = "[press](javascript:window.ran=3) https://example.invalid/"
    opened = files(
        tmp_path,
        plain_pages(1),
        [
            element(0, type="title", text=said),
            element(1, text=f"{link} 12\u202e043\u202c"),
            element(2, type="table", text=said, text_format="html"),
            element(3, type="code", text=said),
            element(4, type="formula", text=said, text_format="latex"),
            element(5, status="failed", error={"message": said}),
            element(6, id=said, layout_label=said),
        ],
        name="<b>x<i>.pdf",
    )
    tab = open_tab()
    with running(opened=opened) as app:
        page = open_document(tab, app, "opened")
        page.locator(part(page, 1, 5)).click()
        expect(page.get_by_role("heading", level=1)).to_have_text("<b>x<i>.pdf")
        expect(page.locator(".dock .reason")).to_contain_text(said)
        expect(page.locator(".control").first).to_have_text("RLO")

        made = page.evaluate(
            "[...document.querySelectorAll('.texts script, .texts img, .texts a,"
            " .texts b, .masthead b, .masthead i, .dock script, .dock a')].length"
        )
        assert made == 0
        assert page.evaluate("window.ran") is None
        assert said in (page.locator(".texts").text_content() or "")
        hosts = {
            urlsplit(request.url).netloc
            for request in tab.requests
            if request.url.startswith("http")
        }
        assert hosts == {f"127.0.0.1:{app.port}"}
    _clean(tab)


# Waits, in the page, for the next key press and then for a chosen part other than
# the one now chosen; its time is taken after the frame that shows the mark.
_TIME = """() => {
  window.__time = () => new Promise((done) => {
    const before = document.querySelector(".part.chosen");
    let from;
    addEventListener("keydown", (event) => (from = event.timeStamp),
      { capture: true, once: true });
    const watch = new MutationObserver(() => {
      const mark = document.querySelector(".part.chosen");
      if (!from || !mark || mark === before) return;
      if (!document.querySelector(".boxes g.chosen")) return;
      watch.disconnect();
      requestAnimationFrame(() => setTimeout(() => done(performance.now() - from), 0));
    });
    watch.observe(document.body, { subtree: true, childList: true, attributes: true });
  });
}"""


def _timed(page: Page, key: str) -> float:
    page.evaluate("window.__measured = window.__time(), undefined")
    page.keyboard.press(key)
    return page.evaluate("window.__measured")


# The task's bound is 100 ms on a developer's machine. A shared runner, tracing
# and taking screenshots as it goes, can be many times slower with nothing wrong,
# so CI holds the figures only to what no one would call "at once".
_SOON = 1000 if os.environ.get("CI") else 100


def test_the_mark_is_shown_soon_after_the_key(
    viewing: tuple[Tab, Page], browser_name: str
) -> None:
    """From the key press to the frame that shows the mark, the median of twenty:
    going from part to part, and going to a part of a page that holds nothing on
    the screen yet."""
    _, page = viewing
    page.evaluate(_TIME)

    near = [_timed(page, "ArrowDown") for _ in range(20)]

    far: list[float] = []
    show = page.get_by_role("button", name="Start with the first")
    for _ in range(20):
        page.keyboard.press("Escape")
        page.locator('.thumb[data-page="1"]').dispatch_event("click")
        expect(page.locator('.paper[data-page="25"] *')).to_have_count(0)
        show.focus()
        far.append(_timed(page, "Enter"))
        assert_chosen(page, 25, 3)

    for name, times in [("the next part", near), ("a part 24 pages on", far)]:
        print(
            f"{browser_name}: key to mark, {name}: median of {len(times)} "
            f"{median(times):.1f} ms, most {max(times):.1f} ms"
        )
        assert median(times) <= _SOON


def test_a_file_that_goes_away_is_said(open_tab: Open, tmp_path: Path) -> None:
    document, result = files(tmp_path, plain_pages(12), [element(0, status="failed")])
    tab = open_tab()
    with running(opened=(document, result)) as app:
        page = open_document(tab, app, "opened")
        expect(page.locator('.paper[data-page="1"] img')).to_be_visible()
        expect(page.locator(".pin")).to_have_count(1)
        document.unlink()

        page.locator('.thumb[data-page="9"]').click()

        expect(
            page.locator('.paper[data-page="9"]').get_by_text(
                "The file is no longer where it was"
            )
        ).to_be_visible()
        # Nothing is drawn where nothing is printed, and nothing offered of it.
        expect(page.locator(".boxes, .pin, .bands .tie")).to_have_count(0)
        # What was read is kept.
        page.locator('.thumb[data-page="1"]').click()
        page.locator(part(page, 1, 0)).click()
        expect(page.locator(".dock .reason")).to_be_visible()
        expect(page.get_by_role("button", name="Show larger")).to_have_count(0)
    # The browser's own word of the answers that say it is gone.
    tab.errors.clear()
    assert tab.violations() == []


def test_the_strip_still_works_as_the_file_goes_away(
    open_tab: Open, tmp_path: Path
) -> None:
    """A press on a page of the strip, released after the file was found to be
    gone, still takes you there, and the pages keep their numbers."""
    document, result = files(tmp_path, plain_pages(12), [element(0)])
    tab = open_tab()
    with running(opened=(document, result)) as app:
        page = open_document(tab, app, "opened")
        third = page.locator('.thumb[data-page="3"]')
        expect(third.locator("img")).to_be_visible()
        third.locator("img").hover()
        page.mouse.down()
        expect(page.locator('.paper[data-page="1"] img')).to_be_visible()

        document.unlink()
        # A wider picture is asked for at 200 %, and the strip stays where it is.
        for _ in range(3):
            page.get_by_role("button", name="Larger").dispatch_event("click")
        expect(page.get_by_text("The file is no longer").first).to_be_visible()
        page.mouse.up()

        expect(third).to_have_attribute("aria-current", "page")
        expect(third).to_have_text("3")
        expect(third.locator("img")).to_be_hidden()
    tab.errors.clear()
    assert tab.violations() == []


# Where the ribbon of this kind starts, and the box it starts from, as
# [left, top, bottom]: over the page, the box's right edge, held inside the pane.
_RIBBON = """(how) => {
  const tie = document.querySelector(`.bands .tie.${how}`);
  const box = document.querySelector(
    `.boxes g.${how === "now" ? "chosen" : "hover"} rect.hit`,
  );
  if (!tie || !box) return null;
  const pane = document.querySelector(".pages").getBoundingClientRect();
  const sheet = box.closest(".paper").getBoundingClientRect();
  const [x, y, width, height] = ["x", "y", "width", "height"].map(
    (name) => Number(box.getAttribute(name)),
  );
  const top = sheet.top + y * sheet.height;
  const held = (x) => Math.min(pane.right, Math.max(pane.left, x));
  // The band over the page, or all of it where the box is at the pane's edge.
  // (Firefox pads the rectangle of anything stroked, so not the group's.)
  const over = tie.querySelector(".over")?.getBoundingClientRect();
  const start = over ?? tie.querySelector(".body").getBoundingClientRect();
  return {
    start: [start.left, over?.top, over?.bottom],
    box: [held(sheet.left + (x + width) * sheet.width), top,
      top + height * sheet.height],
  };
}"""


def _assert_ribbon_starts_at_its_box(page: Page, how: str) -> None:
    fits = f"""() => {{
      const at = ({_RIBBON})("{how}");
      return at && at.start.every((value, i) =>
        value === undefined || Math.abs(value - at.box[i]) <= 1.5);
    }}"""
    try:
        page.wait_for_function(fits, timeout=3000)
    except PlaywrightTimeout:
        found = page.evaluate(f'({_RIBBON})("{how}")')
        zoom = page.locator(".zoom .fit").text_content()
        raise AssertionError(f"{how} ribbon at {zoom}: {found}") from None


def test_a_ribbon_starts_at_its_box(open_tab: Open) -> None:
    """Only the part chosen or pointed at has a ribbon, and it starts at that
    part's box, or at the pane's edge where the box is scrolled past it."""
    tab = open_tab()
    with running() as app:
        page = tab.page
        page.set_viewport_size({"width": 1440, "height": 900})
        page.goto(f"{app.origin}/#token={TOKEN}&doc=delivery")
        expect(page.locator('.paper[data-page="1"] img')).to_be_visible()
        failed = page.locator(".part[data-kind=failed]")
        expect(failed).to_be_visible()
        page.evaluate(
            "new Promise((done) => requestAnimationFrame(() => "
            "requestAnimationFrame(done)))"
        )
        # A part that was not read, neither chosen nor pointed at: no ribbon.
        expect(page.locator(".bands .tie")).to_have_count(0)

        for zoom, button, presses in [
            ("Fit", "Larger", 0),
            ("50 %", "Smaller", 2),
            ("200 %", "Larger", 3),
            ("400 %", "Larger", 5),
        ]:
            fit = page.locator(".zoom .fit")
            if fit.text_content() != "Fit":
                fit.click()
            for _ in range(presses):
                page.get_by_role("button", name=button, exact=True).click()
            expect(fit).to_have_text(zoom)
            page.keyboard.press("Escape")
            failed.click()
            _assert_ribbon_starts_at_its_box(page, "now")
            expect(page.locator(".bands .tie")).to_have_count(1)

            if zoom in ("Fit", "50 %"):
                # Enlarged, the other part is off the screen.
                page.locator(".part").first.hover()
                _assert_ribbon_starts_at_its_box(page, "hover")
                page.mouse.move(1, 1)

        # Scrolled sideways until the box is out of the pane.
        page.locator(".pages").evaluate("(pane) => pane.scrollLeft = pane.scrollWidth")
        _assert_ribbon_starts_at_its_box(page, "now")
    _clean(tab)


def test_a_page_that_could_not_be_drawn_can_be_tried_again(
    open_tab: Open, tmp_path: Path
) -> None:
    opened = files(tmp_path, plain_pages(2), [element(0, status="failed")])
    tab = open_tab()
    failing = [True]
    asked: list[str] = []

    def answer(route: Route) -> None:
        asked.append(route.request.url)
        if failing[0]:
            route.fulfill(status=500, json={"error": "failed"})
        else:
            route.continue_()

    with running(opened=opened) as app:
        tab.context.route("**/pages/1/image?*", answer)
        page = open_document(tab, app, "opened")
        paper = page.locator('.paper[data-page="1"]')
        expect(paper.get_by_text("This page could not be drawn.")).to_be_visible()
        # Nothing to bound where nothing is printed (C307).
        expect(paper.locator(".boxes, .pin")).to_have_count(0)
        page.locator(part(page, 1, 0)).click()
        expect(page.get_by_role("button", name="Show larger")).to_have_count(0)
        expect(page.locator(".bands .tie")).to_have_count(0)

        failing[0] = False
        paper.get_by_role("button", name="Try again").click()

        expect(paper.locator("img")).to_be_visible()
        expect(paper.locator(".boxes, .pin")).not_to_have_count(0)
        expect(page.locator('.thumb[data-page="1"] img')).to_be_visible()
        expect(page.get_by_role("button", name="Show larger")).to_be_visible()
        assert [url.endswith("&again=1") for url in asked].count(True) == 1
    # The browser's own word of the answers that failed.
    tab.errors.clear()
    assert tab.violations() == []


def test_a_page_is_tried_again_once_with_its_small_picture_still_waiting(
    open_tab: Open, tmp_path: Path
) -> None:
    opened = files(tmp_path, plain_pages(4), [element(0, status="failed")])
    tab = open_tab()
    failing = [True]
    asked: list[str] = []
    ahead: list[Route] = []
    late: list[Route] = []

    def answer(route: Route) -> None:
        asked.append(route.request.url)
        if failing[0]:
            route.fulfill(status=500, json={"error": "failed"})
        else:
            route.continue_()

    with running(opened=opened) as app:
        tab.context.route("**/pages/1/image?*", answer)
        # The other pages' pictures take every place there is, so that what is asked
        # for next waits.
        tab.context.route(re.compile(r"/pages/[2-4]/image\?"), ahead.append)
        # What was read arrives after that, and with it the small picture is asked for
        # once more.
        tab.context.route("**/pages/1", late.append)
        page = open_document(tab, app, "opened")
        paper = page.locator('.paper[data-page="1"]')
        expect(paper.get_by_text("This page could not be drawn.")).to_be_visible()
        until = time.monotonic() + 10
        while len(ahead) < 2 or not late:
            assert time.monotonic() < until, (len(ahead), len(late))
            page.wait_for_timeout(20)
        late[0].continue_()
        page.locator(part(page, 1, 0)).click()
        failing[0] = False
        paper.get_by_role("button", name="Try again").click()
        page.wait_for_timeout(100)
        tab.context.unroute(re.compile(r"/pages/[2-4]/image\?"))
        for route in ahead:
            route.continue_()

        expect(paper.locator("img")).to_be_visible()
        expect(page.locator('.thumb[data-page="1"] img')).to_be_visible()
        assert [url.endswith("&again=1") for url in asked].count(True) == 1


def test_an_app_that_stops_is_said_to_have_and_is_picked_up_again(
    open_tab: Open, tmp_path: Path
) -> None:
    opened = files(tmp_path, plain_pages(40), [element(0, 1), element(0, 30)])
    tab = open_tab()
    picture = tab.page.locator('.paper[data-page="1"] img')
    with running(opened=opened) as app:
        page = open_document(tab, app, "opened")
        expect(picture).to_be_visible()
        expect(page.get_by_role("alert")).to_have_count(0)
        port = app.port

    # A larger picture is asked for, and there is nothing to answer.
    page.get_by_role("button", name="Larger").click()
    said = page.get_by_role("alert")
    expect(said).to_contain_text("The app has stopped")
    expect(said).to_contain_text("uv run avikala app DOCUMENT --result RESULT.json")
    # What was shown is kept, and a page not had says why.
    expect(picture).to_be_visible()
    page.locator('.thumb[data-page="30"]').click()
    paper = page.locator('.paper[data-page="30"]')
    expect(paper).to_contain_text("Not shown: the app has stopped.")
    expect(paper.locator(".boxes, button")).to_have_count(0)
    expect(page.get_by_text("could not be drawn")).to_have_count(0)

    # It comes back, with the same key: the page carries on by itself.
    with running(opened=opened, at_port=port):
        expect(said).to_have_count(0, timeout=15_000)
        expect(paper.locator("img")).to_be_visible()
        expect(page.locator('.thumb[data-page="30"] img')).to_be_visible()
    tab.errors.clear()
    assert tab.violations() == []


def test_an_app_started_again_with_another_key_is_to_be_opened_again(
    open_tab: Open, tmp_path: Path
) -> None:
    opened = files(tmp_path, plain_pages(40), [element(0)])
    tab = open_tab()
    with running(opened=opened) as app:
        page = open_document(tab, app, "opened")
        expect(page.locator('.paper[data-page="1"] img')).to_be_visible()
        port = app.port

    with running(opened=opened, at_port=port, token="another" * 6):
        page.locator('.thumb[data-page="30"]').click()

        said = page.get_by_role("alert")
        expect(said).to_contain_text("was started again")
        expect(said).to_contain_text("Open the address it printed")
        expect(page.locator('.paper[data-page="30"]')).to_contain_text("Not shown")
    tab.errors.clear()
    assert tab.violations() == []


def test_a_page_that_fails_to_load_once_is_asked_for_again(
    open_tab: Open, tmp_path: Path
) -> None:
    opened = files(tmp_path, plain_pages(3), [element(0, 1)])
    tab = open_tab()
    asked: list[str] = []

    def answer(route: Route) -> None:
        asked.append(route.request.url)
        if len(asked) < 3:
            route.fulfill(status=500, json={"error": "failed"})
        else:
            route.continue_()

    with running(opened=opened) as app:
        tab.context.route("**/documents/opened/pages/1", answer)
        page = open_document(tab, app, "opened")

        expect(page.get_by_text("Paragraph 0 of page 1.")).to_be_visible(timeout=15_000)
        # Nothing is wrong with the app, and it is not said to be.
        expect(page.get_by_role("alert")).to_have_count(0)
    tab.errors.clear()
    assert tab.violations() == []


# --- How each state looks, in both themes and at three widths ---

_SIZES = {1440: 900, 1024: 768, 390: 844}


def _states(folder: Path) -> dict[str, tuple[bytes, list[dict[str, Any]], bytes]]:
    """Each state's document, elements and, where it is not theirs, result."""
    two = plain_pages(2)
    return {
        "nothing-found": (two, [element(0), element(0, 2)], b""),
        "failed-element": (two, [element(0), element(1, status="failed")], b""),
        "blank-page": (two, [element(0)], b""),
        "turned-page": (
            (
                Path(__file__).resolve().parents[1]
                / "../src/avikala_app/samples/delivery/document.pdf"
            )
            .resolve()
            .read_bytes(),
            [element(0, bounding_box=[0.08, 0.11, 0.35, 0.16])],
            b"",
        ),
        "refused": (two, [], result_of(plain_pages(1), [])),
    }


@pytest.mark.parametrize(
    "state",
    ["nothing-found", "failed-element", "blank-page", "turned-page", "refused"],
)
def test_a_state_of_a_document_shows_as_designed(
    open_tab: Open, browser_name: str, tmp_path: Path, state: str
) -> None:
    content, elements, result = _states(tmp_path)[state]
    document, written = files(tmp_path, content, elements)
    if result:
        written.write_bytes(result)
    tab = open_tab()
    with running(opened=(document, written)) as app:
        page = tab.page
        page.goto(f"{app.origin}/#token={TOKEN}&doc=opened")
        if state == "refused":
            expect(page.get_by_role("alert")).to_contain_text(
                "The result is not of statement.pdf"
            )
            expect(page.get_by_role("heading", level=1)).to_be_visible()
        else:
            expect(page.locator('.paper[data-page="1"] img')).to_be_visible()
            expect(page.locator(".dock h2")).to_be_visible()
        if state == "nothing-found":
            expect(page.locator(".dock h2")).to_have_text("No problem found")
        if state == "failed-element":
            page.get_by_role("button", name="Start with the first").click()
            expect(page.locator(".dock h2")).to_have_text("Not read")
        if state == "blank-page":
            expect(page.locator('.page[data-page="2"]')).to_contain_text(
                "Nothing was found on this page"
            )
        for theme in ("light", "dark"):
            page.emulate_media(color_scheme=theme)  # pyright: ignore[reportArgumentType]
            for width, height in _SIZES.items():
                page.set_viewport_size({"width": width, "height": height})
                page.evaluate("document.fonts.ready")
                page.wait_for_timeout(200)
                assert page.evaluate(
                    "document.body.scrollWidth <= window.innerWidth"
                ), f"sideways scrolling at {width}"
                shoot(tab, screenshots(browser_name, f"{state}-{theme}-{width}"))
                if width != 1024:
                    assert_no_finding_of_axe(tab)
        assert page.locator("body").inner_text().lower().count("correct") == 0
    _clean(tab)


@pytest.mark.parametrize("sample", ["", "statement", "delivery", "report-whole"])
def test_the_list_and_the_samples_show_in_both_themes(
    open_tab: Open, browser_name: str, sample: str
) -> None:
    """With a part chosen, where there is one that was not read, or a table."""
    tab = open_tab()
    with listening(200) as engine, running(EngineAddress(engine.url)) as app:
        page = tab.page
        address = f"{app.origin}/#token={TOKEN}"
        page.goto(f"{address}&doc={sample}" if sample else address)
        if sample:
            expect(page.locator('.paper[data-page="1"] img')).to_be_visible()
            expect(page.locator(".part").first).to_be_visible()
        else:
            expect(page.get_by_role("link")).to_have_count(5)
            expect(page.locator(".front img:visible")).to_have_count(5)
        if sample == "delivery":
            page.locator(".part[data-kind=failed]").click()
        if sample == "statement":
            page.locator(".part.table").first.click()
        for theme in ("light", "dark"):
            page.emulate_media(color_scheme=theme)  # pyright: ignore[reportArgumentType]
            for width, height in _SIZES.items():
                page.set_viewport_size({"width": width, "height": height})
                page.evaluate("document.fonts.ready")
                page.wait_for_timeout(200)
                assert page.evaluate("document.body.scrollWidth <= window.innerWidth")
                name = f"sample-{sample or 'list'}-{theme}-{width}"
                shoot(tab, screenshots(browser_name, name))
                if width != 1024:
                    assert_no_finding_of_axe(tab)
        assert "correct" not in page.locator("body").inner_text().lower()
    _clean(tab)
