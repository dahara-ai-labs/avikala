"""The marks in a real browser: on the page and in the text, stepped through by key
and by button, listed, and shown one at a time (task 14.7)."""

import json
import os
import re
from collections.abc import Callable, Generator
from contextlib import closing
from pathlib import Path
from typing import Any, TypedDict, cast

import pypdfium2 as pdfium
import pytest
from playwright.sync_api import Page, Route, expect

import checks_standin
from avikala_app import findings
from avikala_app.sources.recording import SAMPLES
from browser.conftest import Open, Tab
from browser.viewer_support import (
    NODES,
    assert_no_finding_of_axe,
    median,
    screenshots,
    shoot,
    typefaces_in,
)
from marks_support import finding, paragraph, recording, table
from opened_support import element, files, plain_pages
from webapp_support import TOKEN, Running, running

_SIZES = {1440: 900, 1024: 768, 390: 844}
_CORRECT = re.compile(r"\bcorrect(ly|ness)?\b", re.IGNORECASE)
# The task's bounds are for a developer's machine. A shared runner, tracing as it
# goes, can be many times slower with nothing wrong, so CI holds the times only to
# what no one would call "at once".
_SOON = 1000 if os.environ.get("CI") else 100

# The statement's four places, in order: the reason, and what has the focus when
# each is reached.
_STATEMENT = [
    (
        "178.60 was read as paid out",
        '.part[data-page="1"][data-at="5"] tr[data-row="10"] td[data-column="3"]',
    ),
    (
        "A row with 96.35 paid out may be missing above it",
        '.part[data-page="2"][data-at="1"] tr[data-row="7"] td[data-column="1"]',
    ),
    (
        "Two numbers stand in one cell",
        '.part[data-page="2"][data-at="1"] tr[data-row="13"] td[data-column="3"]',
    ),
    (
        "The answer broke off before its end",
        '.part[data-page="3"][data-at="4"]',
    ),
]


def _clean(tab: Tab) -> None:
    assert tab.errors == []
    assert tab.violations() == []


def _open(tab: Tab, app: Running, document: str, rest: str = "") -> Page:
    page = tab.page
    page.goto(f"{app.origin}/#token={TOKEN}&doc={document}{rest}")
    expect(page.locator(".app .masthead")).to_be_visible()
    typefaces_in(page)
    return page


@pytest.fixture
def statement(open_tab: Open) -> Generator[tuple[Tab, Page]]:
    tab = open_tab()
    with running() as app:
        page = _open(tab, app, "statement")
        expect(page.locator(".dock h2")).to_have_text("Four places need a look")
        expect(page.locator(".part").first).to_be_visible()
        yield tab, page
    _clean(tab)


# Whether the element lies, up and down, inside what holds it.
_IN_VIEW = """([selector, pane]) => {
  const found = document.querySelector(selector)?.getBoundingClientRect();
  const view = document.querySelector(pane).getBoundingClientRect();
  return Boolean(found) && found.top >= view.top - 1 && found.bottom <= view.bottom + 1;
}"""


def _assert_reached(page: Page, at: int, total: int = 4) -> None:
    """The statement's place ``at``, from 1: said, focused and in view with its
    page's box."""
    reason, selector = _STATEMENT[at - 1]
    expect(page.locator(".dock .walk .at")).to_have_text(f"{at} of {total}")
    expect(page.locator(".dock .reason")).to_contain_text(reason)
    expect(page.locator(".announcer")).to_contain_text(reason)
    expect(page.locator(selector)).to_be_focused()
    page.wait_for_function(_IN_VIEW, arg=[selector, ".texts"])
    chosen = ".boxes g.chosen rect.hit"
    page.wait_for_function(
        """() => {
  const box = document.querySelector(".boxes g.chosen rect.hit")
    ?.getBoundingClientRect();
  const view = document.querySelector(".pages").getBoundingClientRect();
  return Boolean(box) && box.bottom > view.top && box.top < view.bottom;
}"""
    )
    expect(page.locator(chosen)).to_have_count(1)


def test_every_mark_is_reached_in_order_by_the_keys(
    statement: tuple[Tab, Page],
) -> None:
    _, page = statement

    for at in range(1, 5):
        page.keyboard.press("j")
        _assert_reached(page, at)
    # Round to the first again: what could not be judged is not among them.
    page.keyboard.press("j")
    _assert_reached(page, 1)
    page.keyboard.press("k")
    _assert_reached(page, 4)
    page.keyboard.press("k")
    _assert_reached(page, 3)
    # Escape goes from a cell back to its part, keeping the mark, then lets go.
    page.keyboard.press("Escape")
    expect(page.locator(".dock .walk .at")).to_have_text("3 of 4")
    page.keyboard.press("Escape")
    expect(page.locator(".dock h2")).to_have_text("Four places need a look")


def test_every_mark_is_reached_by_the_buttons_with_letters_off(
    statement: tuple[Tab, Page],
) -> None:
    """With single letters off, a keyboard goes through them by the buttons."""
    _, page = statement
    page.get_by_role("button", name="Keys").click()
    page.get_by_role("checkbox", name="Use single letters").uncheck()
    page.keyboard.press("Escape")
    page.keyboard.press("j")
    expect(page.locator(".dock h2")).to_have_text("Four places need a look")
    expect(page.locator(".dock kbd")).to_have_count(0)

    start = page.get_by_role("button", name="Start with the first")
    start.focus()
    page.keyboard.press("Enter")
    for at in range(1, 5):
        _assert_reached(page, at)
        page.locator(".dock").get_by_role("button", name="Next mark").focus()
        page.keyboard.press("Enter")
    _assert_reached(page, 1)


def test_the_letters_stay_off_in_both_views_and_over_a_reload(
    statement: tuple[Tab, Page],
) -> None:
    _, page = statement
    page.keyboard.press("?")
    dialog = page.get_by_role("dialog", name="Keys")
    expect(dialog).to_be_visible()
    dialog.get_by_role("checkbox", name="Use single letters").uncheck()
    dialog.get_by_role("button", name="Close").click()

    page.get_by_role("link", name="One at a time").first.click()
    expect(page.locator(".stage h2")).to_have_text("Does not add up")
    page.keyboard.press("j")
    page.keyboard.press("v")
    expect(page.locator(".stage .walk .at")).to_have_text("1 of 4")
    page.evaluate("document.fonts.ready")
    page.reload()
    expect(page.locator(".stage h2")).to_have_text("Does not add up")
    page.keyboard.press("j")
    expect(page.locator(".stage .walk .at")).to_have_text("1 of 4")
    page.get_by_role("button", name="Keys").click()
    expect(page.get_by_role("checkbox", name="Use single letters")).not_to_be_checked()


@pytest.fixture(scope="module")
def marked_far(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, Path]:
    """A table with a wrong total on the first of thirty pages, and a part that was
    not read on the twenty-fifth."""
    wrong = (
        "<table><tr><th>Item</th><th>Amount</th></tr><tr><td>Rent</td><td>100</td></tr>"
        "<tr><td>Paper</td><td>20</td></tr><tr><td>Total</td><td>130</td></tr></table>"
    )
    elements = [
        element(
            number, page, **({"status": "failed"} if (page, number) == (25, 3) else {})
        )
        for page in range(1, 31)
        for number in range(6)
        if (page, number) != (1, 2)
    ]
    elements.append(element(2, type="table", text=wrong, text_format="html"))
    elements.sort(key=lambda one: one["reading_order"])
    return files(tmp_path_factory.mktemp("far"), plain_pages(30), elements)


def test_a_mark_on_a_page_not_yet_filled_is_reached(
    open_tab: Open, marked_far: tuple[Path, Path]
) -> None:
    tab = open_tab()
    with running(opened=marked_far) as app:
        page = _open(tab, app, "opened")
        expect(page.locator(".dock h2")).to_have_text("Two places need a look")
        expect(page.locator('.paper[data-page="25"] *')).to_have_count(0)

        page.keyboard.press("j")
        cell = '.part[data-page="1"][data-at="2"] tr[data-row="4"] td[data-column="2"]'
        expect(page.locator(cell)).to_be_focused()
        expect(page.locator(".announcer")).to_contain_text("Does not add up, 1 of 2")
        expect(page.locator(".announcer")).to_contain_text("Total")
        page.keyboard.press("j")
        failed = '.part[data-page="25"][data-at="3"]'
        expect(page.locator(failed)).to_be_focused()
        page.wait_for_function(_IN_VIEW, arg=[failed, ".texts"])
        page.wait_for_function(
            _IN_VIEW,
            arg=['.paper[data-page="25"] g[data-at="3"] rect.hit', ".pages"],
        )
        expect(page.locator(".announcer")).to_contain_text("Not read, 2 of 2, page 25")
    _clean(tab)


def test_the_reason_is_announced_once(statement: tuple[Tab, Page]) -> None:
    _, page = statement
    page.evaluate(
        """() => {
  window.__said = [];
  const node = document.querySelector(".announcer");
  new MutationObserver(() => node.textContent && window.__said.push(node.textContent))
    .observe(node, { childList: true, characterData: true, subtree: true });
}"""
    )

    page.keyboard.press("j")
    _assert_reached(page, 1)
    # Nothing that only draws the view again says it again.
    page.get_by_role("button", name="Larger", exact=True).click()
    page.get_by_role("button", name=re.compile("Dark|Light")).click()
    page.locator(".boxes g.chosen rect.hit").click()
    assert len(page.evaluate("window.__said")) == 1


def test_filtering_moving_on_and_switching_keep_the_place_and_the_focus(
    statement: tuple[Tab, Page],
) -> None:
    _, page = statement

    page.keyboard.press("o")
    panel = page.get_by_role("region", name="What was found")
    expect(panel.get_by_role("button", name="Close")).to_be_focused()
    only = panel.locator(".kinds button", has_text="Doubtful")
    only.focus()
    page.keyboard.press("Enter")
    expect(only).to_be_focused()
    expect(only).to_have_attribute("aria-pressed", "true")
    expect(panel.locator(".listed .found-item")).to_have_count(1)
    panel.locator(".listed .found-item").click()
    expect(panel).to_have_count(0)
    _assert_reached(page, 3)
    # The list, opened again, is as it was left, with the mark at hand in it.
    page.keyboard.press("o")
    expect(panel.locator(".listed .found-item")).to_have_attribute(
        "aria-current", "true"
    )
    page.keyboard.press("Escape")
    expect(page.locator(".masthead .status")).to_be_focused()

    page.keyboard.press("v")
    headline = page.locator(".stage h2")
    expect(headline).to_have_text("Doubtful")
    expect(headline).to_be_focused()
    page.keyboard.press("j")
    expect(headline).to_have_text("Not read")
    expect(headline).to_be_focused()
    page.keyboard.press("v")
    _assert_reached(page, 4)
    page.get_by_role("link", name="One at a time").first.click()
    expect(headline).to_have_text("Not read")
    expect(headline).to_be_focused()
    page.locator(".contents li").nth(1).get_by_role("button").click()
    expect(headline).to_be_focused()
    expect(page.locator(".stage .walk .at")).to_have_text("2 of 4")
    page.get_by_role("link", name="Side by side").first.click()
    _assert_reached(page, 2)
    # Back and forward in the browser switch the view, and keep the place.
    page.go_back()
    expect(headline).to_have_text("Does not add up")
    expect(page.locator(".stage .walk .at")).to_have_text("2 of 4")


def test_escape_lets_go_only_side_by_side(statement: tuple[Tab, Page]) -> None:
    """One at a time is always at a mark."""
    _, page = statement
    page.keyboard.press("v")
    expect(page.locator(".stage h2")).to_have_text("Does not add up")
    page.keyboard.press("Escape")
    expect(page.locator(".stage h2")).to_have_text("Does not add up")
    page.keyboard.press("j")
    expect(page.locator(".stage .walk .at")).to_have_text("2 of 4")


def test_a_page_leads_to_the_first_mark_from_that_page_on(
    statement: tuple[Tab, Page],
) -> None:
    _, page = statement
    page.locator('.thumb[data-page="3"]').click()

    page.keyboard.press("v")

    expect(page.locator(".stage h2")).to_have_text("Not read")
    expect(page.locator(".stage .walk .at")).to_have_text("4 of 4")


def test_what_could_not_be_judged_is_stepped_through_only_when_asked(
    statement: tuple[Tab, Page],
) -> None:
    _, page = statement
    expect(page.locator(".dock")).to_contain_text("1 place could not be judged.")
    page.keyboard.press("o")
    panel = page.get_by_role("region", name="What was found")
    expect(panel.locator(".unjudged .found-item")).to_contain_text(
        "The interest covers the whole year"
    )
    panel.get_by_role("checkbox", name="Step through these too").check()
    page.keyboard.press("Escape")

    seen: list[str] = []
    for _ in range(5):
        page.keyboard.press("j")
        expect(page.locator(".dock .walk .at")).to_contain_text("of 5")
        seen.append(page.locator(".dock h2").inner_text())
    assert seen == [
        "Does not add up",
        "Does not add up",
        "Doubtful",
        "Could not be judged",
        "Not read",
    ]
    expect(page.locator(".dock")).to_contain_text("5 of 5")


def test_the_view_one_at_a_time_says_what_was_not_checked(open_tab: Open) -> None:
    """With no marks, as plainly as the other view does."""
    tab = open_tab()
    with running() as app:
        page = _open(tab, app, "report-whole")
        said = [
            "Not everything was checked",
            "Not checked: shape and stated totals of tables.",
            "The page was read whole, and this check does not look into such text.",
        ]
        for words in said:
            expect(page.locator(".dock")).to_contain_text(words)
        page.get_by_role("link", name="One at a time").first.click()
        for words in said:
            expect(page.locator(".stage")).to_contain_text(words)
        assert "No problem found" not in page.locator("body").inner_text()
    _clean(tab)


def test_what_was_not_checked_is_said_first_beside_marks(
    open_tab: Open, tmp_path: Path
) -> None:
    missed = {
        "id": "sums",
        "name": "Sums of a statement",
        "state": "could_not_run",
        "why": "No opening balance was found.",
    }
    samples = recording(
        tmp_path,
        [([paragraph("p1-1", 0)], [finding("f1", "doubtful", element="p1-1")])],
        [missed],
    )
    tab = open_tab()
    with running(samples=samples) as app:
        page = _open(tab, app, "written")
        said = (
            "Not everything was checked: sums of a statement. No opening balance "
            "was found."
        )
        expect(page.locator(".dock p").first).to_contain_text(said)
        page.keyboard.press("o")
        panel = page.get_by_role("region", name="What was found")
        expect(panel.locator(".unchecked")).to_contain_text(
            "Not checked: sums of a statement. No opening balance was found."
        )
        page.keyboard.press("Escape")
        # And with a mark at hand, side by side.
        page.keyboard.press("j")
        expect(page.locator(".dock .walk .at")).to_have_text("1 of 1")
        expect(page.locator(".dock")).to_contain_text(
            "Not everything was checked: sums of a statement."
        )
        page.get_by_role("link", name="One at a time").first.click()
        expect(page.locator(".stage > :first-child")).to_contain_text(
            "Not everything was checked"
        )
        expect(page.locator(".stage > :first-child")).to_contain_text(
            "No opening balance was found."
        )
    _clean(tab)


def _text_at(sample: str, number: int, words: str) -> float:
    """How far down page ``number`` of a sample's document ``words`` stand, as a
    fraction of the page, by the document's own text."""
    # The library's calls carry no types.
    data = (SAMPLES / sample / "document.pdf").read_bytes()
    with closing(pdfium.PdfDocument(data)) as document:
        page: Any = document[number - 1]
        text: Any = page.get_textpage()
        found: Any = text.search(words).get_next()
        assert found, words
        box: Any = text.get_charbox(found[0])
        height = float(page.get_height())
    return 1 - (float(box[1]) + float(box[3])) / 2 / height


# The part of a page that is in sight in an enlarged picture, from top to bottom,
# as fractions of the page: the picture is the whole page, held so that only that
# part shows, under the headings where they stay above.
_SEEN = """(holder) => {
  const node = document.querySelector(holder);
  const image = node.querySelector(".half.left img") ?? node.querySelector("img");
  if (!image?.complete || !image.naturalWidth) return null;
  const view = node.getBoundingClientRect();
  const page = image.getBoundingClientRect();
  const crop = image.parentElement.getBoundingClientRect();
  const heads = node.querySelector(".heads .crop")?.getBoundingClientRect();
  const top = Math.max(view.top, crop.top, heads?.bottom ?? 0);
  const bottom = Math.min(view.bottom, crop.bottom);
  return [(top - page.top) / page.height, (bottom - page.top) / page.height];
}"""


def _assert_shows(page: Page, holder: str, at: float) -> None:
    fits = f"""() => {{
      const seen = ({_SEEN})("{holder}");
      return seen !== null && seen[0] < {at} && {at} < seen[1];
    }}"""
    page.wait_for_function(fits)


def test_the_picture_above_a_marked_row_shows_that_row(
    statement: tuple[Tab, Page],
) -> None:
    """On all three pages, in both views; nothing says that the row's place is
    known."""
    _, page = statement
    rows = [
        (1, "Water, Eastmere Supply"),
        (2, "Card takings, 16 to 17 March"),
        (2, "Van fuel, Saltby Garage"),
        (3, "Interest earned this year"),
    ]
    page.keyboard.press("o")
    page.get_by_role("checkbox", name="Step through these too").check()
    page.keyboard.press("Escape")

    for number, words in rows:
        page.keyboard.press("j")
        expect(page.locator(".dock .where")).to_contain_text(f"page {number}")
        _assert_shows(page, ".dock .half.left", _text_at("statement", number, words))
        # A box stands around each part, and around no row.
        boxes = page.locator(f'.paper[data-page="{number}"] .boxes g')
        parts = page.locator(f'.page[data-page="{number}"] .part')
        expect(boxes).to_have_count(parts.count())

    # Past the part that was not read, round to the first, and one at a time.
    page.keyboard.press("j")
    page.keyboard.press("j")
    page.keyboard.press("v")
    for number, words in rows:
        expect(page.locator(".stage .where")).to_contain_text(f"page {number}")
        _assert_shows(page, ".stage .evidence", _text_at("statement", number, words))
        page.keyboard.press("j")


def _across(sample: str, number: int, words: str, down: float) -> list[float]:
    """From where to where across page ``number`` the ``words`` stand that are
    ``down`` it, by the document's own text."""
    data = (SAMPLES / sample / "document.pdf").read_bytes()
    with closing(pdfium.PdfDocument(data)) as document:
        page: Any = document[number - 1]
        text: Any = page.get_textpage()
        width, height = float(page.get_width()), float(page.get_height())
        search: Any = text.search(words)
        found: list[tuple[float, list[float]]] = []
        while place := search.get_next():
            first: Any = text.get_charbox(place[0])
            last: Any = text.get_charbox(place[0] + place[1] - 1)
            middle = 1 - (float(first[1]) + float(first[3])) / 2 / height
            across = [float(first[0]) / width, float(last[2]) / width]
            found.append((abs(middle - down), across))
    assert found, words
    return min(found)[1]


class _Row(TypedDict):
    """A mark of a sample that names a row of a table, and where that stands."""

    address: str
    number: int
    down: float
    """The middle of the row, down the page."""
    pitch: float
    """The height of a line of the table."""
    top: float
    bottom: float
    """Those of the table."""
    across: list[float] | None
    """Where the named cell, or else the figure the reason speaks of, stands across
    the page; None on a page that is a picture alone."""


def _marked_rows(sample: str) -> list[_Row]:
    """Each mark of ``sample`` that names a row. A row's place is by the document's
    own text, or, on a page that is a picture alone, by the table's box, of which the
    row is the last."""
    rows: list[_Row] = []
    for path in sorted((SAMPLES / sample / "pages").glob("*.json")):
        read = json.loads(path.read_text("utf-8"))
        number = int(path.stem)
        for at, one in enumerate(read["findings"], 1):
            if not one.get("rows"):
                continue
            (part,) = [e for e in read["elements"] if e["id"] == one["element"]]
            table = part["blocks"][one["block"] - 1]["table"]
            row = one["rows"][0]
            texts = {
                c["column"]: c["text"]
                for c in table["cells"]
                if c["row"] == row and c["text"]
            }
            _, top, _, bottom = part["box"]
            # A row that the reading lost is a line of the picture all the same.
            lost = sum(
                1
                for other in read["findings"]
                if other.get("missing_above") and other["element"] == one["element"]
            )
            pitch = (bottom - top) / (table["rows"] + lost)
            across = None
            if sample == "delivery":
                assert row == table["rows"]
                down = bottom - pitch / 2
            else:
                words = (
                    # Its figures stand in many rows: a row's words are its first.
                    " ".join(texts[column] for column in sorted(texts)[:4])
                    if sample == "report"
                    else max(texts.values(), key=len)
                )
                down = _text_at(sample, number, words)
                if one.get("columns"):
                    # The figure may have been read wrongly: its column's heading
                    # stands above it.
                    (named,) = [
                        c["text"]
                        for c in table["cells"]
                        if c["row"] == 1 and c["column"] == one["columns"][0]
                    ]
                    across = _across(sample, number, named, top)
                else:
                    # A figure that the reason speaks of, and not a date.
                    spoken = [
                        w for w in texts.values() if "." in w and w in one["reason"]
                    ]
                    named = spoken[0] if spoken else texts[max(texts)]
                    across = _across(sample, number, named, down)
            rows.append(
                _Row(
                    address=f"{number}.{at}",
                    number=number,
                    down=down,
                    pitch=pitch,
                    top=top,
                    bottom=bottom,
                    across=across,
                )
            )
    return rows


# What is in sight in each enlarged picture that is shown, from the upper one: the
# part of the page, top, bottom, left and right, as fractions of it; where the page
# stands on the screen; and how far down the headings above reach, where they stay.
_SEEN_IN_EACH = """(holders) => {
  const shown = [...document.querySelectorAll(holders)]
    .filter((node) => node.offsetHeight > 0)
    .sort((a, b) => a.getBoundingClientRect().top - b.getBoundingClientRect().top);
  return shown.map((node) => {
    const image = node.querySelector("img");
    if (!image?.complete || !image.naturalWidth) return null;
    const view = node.getBoundingClientRect();
    const page = image.getBoundingClientRect();
    const crop = image.parentElement.getBoundingClientRect();
    const heads = node.closest(".evidence")?.querySelector(".heads .crop")
      ?.getBoundingClientRect();
    // Above what was read, the picture scrolls as a whole and not by halves.
    const outer = node.closest(".evidence")?.getBoundingClientRect() ?? view;
    const under = heads?.height ? heads.bottom : 0;
    const top = Math.max(view.top, outer.top, crop.top, under);
    const bottom = Math.min(view.bottom, outer.bottom, crop.bottom);
    const left = Math.max(view.left, crop.left);
    const right = Math.min(view.right, crop.right);
    return {
      top: (top - page.top) / page.height,
      bottom: (bottom - page.top) / page.height,
      left: (left - page.left) / page.width,
      right: (right - page.left) / page.width,
      screen: [
        page.top,
        page.height,
        innerHeight,
        node.closest(".dock")?.getBoundingClientRect().top ?? 0,
      ],
      heads: heads?.height ? heads.height / page.height : 0,
    };
  });
}"""


def _wrong(row: _Row, seen: list[dict[str, Any] | None], side: bool) -> str:
    """What is wrong with these pictures of ``row``, or nothing."""
    if not seen or any(one is None for one in seen):
        return "no picture yet"
    shown = [one for one in seen if one is not None]
    down, pitch = row["down"], row["pitch"]
    for one in shown:
        # The row's words lie wholly in the picture.
        if one["top"] > down - 0.3 * pitch or one["bottom"] < down + 0.3 * pitch:
            return (
                f"the row at {down:.4f} is not in {one['top']:.4f}-{one['bottom']:.4f}"
            )
        # And the picture is centred on the row, as far as the table's edges allow.
        high = one["bottom"] - one["top"]
        lowest = row["top"] + one["heads"] + high / 2
        highest = max(lowest, row["bottom"] - high / 2)
        wished = min(max(down, lowest), highest)
        middle = (one["top"] + one["bottom"]) / 2
        if abs(middle - wished) > 0.45 * pitch:
            return f"centred on {middle:.4f}, not {wished:.4f}, line {pitch:.4f}"
    if across := row["across"]:
        holding = [
            one
            for one in shown
            if one["left"] <= across[0] + 0.005 and one["right"] >= across[1] - 0.005
        ]
        if not holding:
            return f"no picture holds {across}"
        # Side by side, the named cell is in the window without scrolling: of two
        # halves that do not both fit, the one that holds it stands first.
        page_top, page_height, window, panel = holding[0]["screen"]
        if side and page_top + (down + 0.3 * pitch) * page_height > window + 1:
            return "the named cell is below the window"
        if side and page_top + (down - 0.3 * pitch) * page_height < panel - 1:
            return "the named cell is scrolled out of the panel"
    return ""


@pytest.mark.parametrize("width", [390, 800, 1024, 1440])
def test_every_mark_of_every_sample_has_its_row_in_each_picture(
    open_tab: Open, width: int
) -> None:
    """In the panel side by side and above what was read one at a time, both halves
    of a wide table among them."""
    height = {390: 844, 800: 900, 1024: 768, 1440: 900}[width]
    tab = open_tab(width=width, height=height)
    missed: list[str] = []
    with running() as app:
        for sample in ("delivery", "invoice", "report", "statement"):
            for row in _marked_rows(sample):
                for view, holders in (
                    ("", ".dock .peek .half"),
                    ("&view=one", ".evidence .half"),
                ):
                    tab.page.goto("about:blank")
                    page = _open(tab, app, sample, f"&at={row['address']}{view}")
                    where = ".stage .where" if view else ".dock .where"
                    expect(page.locator(where)).to_contain_text(f"page {row['number']}")
                    wrong = ""
                    for _ in range(60):
                        seen = page.evaluate(_SEEN_IN_EACH, holders)
                        wrong = _wrong(row, seen, not view)
                        if not wrong:
                            break
                        page.wait_for_timeout(50)
                    else:
                        named = f"{sample} {row['address']} {view or 'side'}"
                        missed.append(f"{named}: {wrong}")
    assert not missed, "\n".join(missed)
    _clean(tab)


def test_each_kind_of_place_is_shown_sensibly(open_tab: Open, tmp_path: Path) -> None:
    whole = paragraph(
        "p2-1",
        0,
        type="other",
        box=[0, 0, 1, 1],
        whole_page=True,
        blocks=[
            {"kind": "text", "runs": [{"text": "A page read whole."}]},
            table("unused")["blocks"][0],
        ],
    )
    samples = recording(
        tmp_path,
        [
            (
                [paragraph("p1-1", 0), table("p1-2")],
                [
                    finding("page", "doubtful"),
                    finding("part", "doubtful", element="p1-1"),
                    finding(
                        "cell",
                        "does_not_add_up",
                        element="p1-2",
                        block=1,
                        rows=[3],
                        columns=[2],
                    ),
                    finding("gone", "doubtful", element="p9-9", block=1, rows=[2]),
                    finding("norow", "doubtful", element="p1-2", block=1, rows=[99]),
                ],
            ),
            (
                [whole],
                [
                    finding(
                        "inwhole",
                        "doubtful",
                        2,
                        element="p2-1",
                        block=2,
                        rows=[2],
                        columns=[1],
                    )
                ],
            ),
        ],
    )
    tab = open_tab()
    with running(samples=samples) as app:
        page = _open(tab, app, "written")
        expect(page.locator(".dock h2")).to_have_text("Six places need a look")
        where = page.locator(".dock .where")
        reason = page.locator(".dock .reason")
        focused = page.locator(":focus")
        expected: list[tuple[str, str, str]] = [
            ("page", "page 1, the whole page", "This is about the page as a whole."),
            ("part", "page 1, Paragraph", ""),
            ("cell", "page 1, Entry 3", ""),
            ("gone", "page 1, a part that is not on this page", "is not among"),
            ("norow", "page 1, Table", "stands on more of the part"),
            ("inwhole", "page 2, Entry 2", "read in one go"),
        ]
        for at, (name, words, note) in enumerate(expected, 1):
            page.keyboard.press("j")
            expect(reason).to_have_text(f"The reason of {name}.")
            expect(where).to_have_text(words)
            expect(page.locator(".dock .walk .at")).to_have_text(f"{at} of 6")
            if note:
                expect(page.locator(".dock")).to_contain_text(note)
            expect(focused).to_have_count(1)
            assert page.evaluate("document.activeElement !== document.body")
            # Nothing is drawn as the place of what has none.
            if name in ("page", "gone"):
                expect(page.locator(".boxes g.chosen")).to_have_count(0)
                expect(focused).to_have_class(re.compile(r"\bmark-name\b"))
                expect(focused).to_contain_text(f"The reason of {name}.")
            if name == "inwhole":
                expect(page.locator('.paper[data-page="2"] .boxes g')).to_have_count(0)
                expect(focused).to_have_text(re.compile("Entry 2"))
        page.keyboard.press("v")
        headline = page.locator(".stage h2")
        expect(headline).to_be_focused()
        for _ in range(6):
            expect(page.locator(".stage .why")).to_contain_text("The reason of")
            expect(page.locator(".evidence img").first).to_be_visible()
            page.keyboard.press("j")
    _clean(tab)


def test_what_is_not_drawn_for_its_size_is_counted_listed_and_explained(
    open_tab: Open, tmp_path: Path
) -> None:
    many = [paragraph(f"p1-{at}", at) for at in range(600)]
    samples = recording(
        tmp_path,
        [
            (many, [finding("far", "doubtful", element="p1-550")]),
            (
                [table("p2-1", rows=3000)],
                [
                    finding(
                        "deep",
                        "does_not_add_up",
                        2,
                        element="p2-1",
                        block=1,
                        rows=[2900],
                        columns=[2],
                    )
                ],
            ),
        ],
    )
    tab = open_tab()
    with running(samples=samples) as app:
        page = _open(tab, app, "written")
        expect(page.locator(".dock h2")).to_have_text("Two places need a look")
        page.keyboard.press("j")
        expect(page.locator(".dock")).to_contain_text(
            "It is not drawn here, as the page is very large. The result holds it."
        )
        page.keyboard.press("j")
        expect(page.locator(".dock .reason")).to_have_text("The reason of deep.")
        expect(page.locator(".part[data-page='2']")).to_contain_text(
            "Rows that are marked and not drawn here: 1."
        )
        page.keyboard.press("v")
        # One at a time shows the rows around the mark, however far down.
        marked = page.locator(".stage td[data-kind]")
        expect(marked).to_contain_text("2900.00")
        expect(page.locator(".stage tbody tr")).to_have_count(3)
    _clean(tab)


# --- Time ---

# The time from the next key press to the frame after the one that shows the mark:
# the position among the marks has changed, and the focus is on the mark.
_TIME = """() => {
  window.__time = () => new Promise((done) => {
    const at = () => document.querySelector(
      ".app[data-mode=one] .stage .walk .at, .app[data-mode=side] .dock .walk .at",
    )?.textContent;
    const before = at();
    let from;
    addEventListener("keydown", (event) => (from = event.timeStamp),
      { capture: true, once: true });
    const watch = new MutationObserver(() => {
      if (!from || !at() || at() === before) return;
      watch.disconnect();
      requestAnimationFrame(() => setTimeout(() => done(performance.now() - from), 0));
    });
    watch.observe(document.body,
      { subtree: true, childList: true, characterData: true });
  });
}"""


def _timed(page: Page, key: str) -> float:
    page.evaluate("window.__measured = window.__time(), undefined")
    page.keyboard.press(key)
    return page.evaluate("window.__measured")


def test_thousands_of_marks_stay_quick_and_say_what_is_not_listed(
    open_tab: Open, tmp_path: Path, browser_name: str
) -> None:
    pages = [
        (
            [paragraph(f"p{number}-{at}", at) for at in range(10)],
            [
                finding(
                    f"f{number}-{at}",
                    "doubtful",
                    number,
                    element=f"p{number}-{at % 10}",
                )
                for at in range(150)
            ],
        )
        for number in range(1, 21)
    ]
    samples = recording(tmp_path, pages)
    tab = open_tab()
    with running(samples=samples) as app:
        page = _open(tab, app, "written")
        expect(page.locator(".dock h2")).to_have_text("3000 places need a look")
        page.keyboard.press("j")
        expect(page.locator(".dock .walk .at")).to_have_text("1 of 3,000")
        expect(page.locator(".part[data-page='1'] .mark-names").first).to_contain_text(
            "10 more here."
        )
        page.keyboard.press("k")
        expect(page.locator(".dock .walk .at")).to_have_text("3,000 of 3,000")
        # From one to the next among them: a time with room for a slow machine, as
        # what is held is that it does not grow with their number.
        page.evaluate(_TIME)
        times = [_timed(page, "j" if at % 2 == 0 else "k") for at in range(20)]
        print(
            f"{browser_name}: key to mark among 3,000: median of {len(times)} "
            f"{median(times):.1f} ms, most {max(times):.1f} ms"
        )
        assert median(times) <= _SOON * 2.5
        page.keyboard.press("o")
        panel = page.get_by_role("region", name="What was found")
        expect(panel.locator(".listed li")).to_have_count(100)
        expect(panel).to_contain_text("1 to 100 of 3,000.")
        # The budget of the page's nodes, of every kind (C321).
        assert page.evaluate(NODES) <= 8000
        # The next ones take the place of these.
        panel.get_by_role("button", name="Show the next 100").click()
        expect(panel).to_contain_text("101 to 200 of 3,000.")
        expect(panel.locator(".listed li")).to_have_count(100)
        assert page.evaluate(NODES) <= 8000
        page.keyboard.press("Escape")
        page.keyboard.press("v")
        expect(page.locator(".contents li")).to_have_count(100)
        expect(page.locator(".contents")).to_contain_text("2,900 places before")
        assert page.evaluate(NODES) <= 8000
        # One at a time, the list of what was found opens beside its contents: both
        # draw what is near their sight, and no more.
        page.locator(".masthead .status").click()
        for width, height in [(1440, 900), (390, 844)]:
            page.set_viewport_size({"width": width, "height": height})
            for name, listed in [
                (".found-panel", ".listed li"),
                (".contents", "li"),
            ]:
                pane = page.locator(name)
                if not pane.is_visible():
                    continue
                last = pane.locator(listed).last
                last.scroll_into_view_if_needed()
                expect(last.get_by_role("button")).to_be_visible()
                assert page.evaluate(NODES) <= 8000, (width, name)
    _clean(tab)


def test_a_check_added_by_registering_one_function_is_shown(
    open_tab: Open, tmp_path: Path
) -> None:
    """Nothing in the browser's code knows of it."""
    checks = findings.checks()
    checks.register(
        checks_standin.long_names, identifier="long", name="Long first cells"
    )
    html = "<table><tr><th>Name</th></tr><tr><td>A long name</td></tr></table>"
    opened = files(
        tmp_path,
        plain_pages(1),
        [element(0, type="table", text=html, text_format="html")],
    )
    tab = open_tab()
    with running(opened=opened, checks=checks) as app:
        page = _open(tab, app, "opened")
        expect(page.locator(".dock h2")).to_have_text("One place needs a look")
        page.keyboard.press("j")
        expect(page.locator(".dock h2")).to_have_text("Doubtful")
        expect(page.locator(".dock .reason")).to_have_text(
            "The first cell of this table is long."
        )
        cell = page.locator("th[data-kind=doubtful]")
        expect(cell).to_be_focused()
        expect(cell).to_contain_text("Doubtful: Name")
        page.keyboard.press("o")
        expect(page.get_by_role("region", name="What was found")).to_contain_text(
            "Long first cells"
        )
    _clean(tab)


def test_the_four_meanings_differ_without_their_colours(
    statement: tuple[Tab, Page],
) -> None:
    """Each sign has a shape of its own, and each outline a line of its own."""
    _, page = statement
    page.keyboard.press("o")
    page.get_by_role("checkbox", name="Step through these too").check()
    signs: dict[str, str] = page.evaluate(
        "Object.fromEntries([...document.querySelectorAll('.found-panel .sign')]"
        ".map((one) => [one.dataset.kind, one.innerHTML.replace(/<!--.*?-->/g, '')]))"
    )
    assert sorted(signs) == [
        "could_not_be_judged",
        "does_not_add_up",
        "doubtful",
        "failed",
    ]
    assert len(set(signs.values())) == 4
    page.keyboard.press("Escape")
    lines: list[str] = []
    for at in range(5):
        page.keyboard.press("j")
        expect(page.locator(".dock .walk .at")).to_have_text(f"{at + 1} of 5")
        lines.append(
            page.evaluate(
                """() => {
  const group = document.querySelector(".boxes g.chosen");
  const edge = getComputedStyle(group.querySelector(".edge"));
  return [edge.strokeDasharray, group.querySelector(".core") !== null,
    group.querySelector(".fill") !== null].join(" ");
}"""
            )
        )
    assert len(set(lines)) == 4, lines


@pytest.mark.parametrize("view", ["side", "one"])
def test_the_next_mark_is_shown_soon_after_the_key(
    open_tab: Open,
    marked_far: tuple[Path, Path],
    browser_name: str,
    view: str,
) -> None:
    """From the key press to the frame that shows the mark, the median of twenty:
    on one page of the statement and the next, and 24 pages away."""
    tab = open_tab()
    times: dict[str, list[float]] = {}
    rest = "&view=one" if view == "one" else ""
    with running(opened=marked_far) as app:
        for name, document in [("near", "statement"), ("24 pages on", "opened")]:
            page = _open(tab, app, document, rest)
            walk = page.locator(f".{'stage' if view == 'one' else 'dock'} .walk .at")
            if view == "side":
                page.keyboard.press("j")
            expect(walk).to_contain_text("1 of")
            page.evaluate(_TIME)
            times[name] = [
                _timed(page, "j" if name == "near" or at % 2 == 0 else "k")
                for at in range(20)
            ]
            page.goto("about:blank")
    for name, measured in times.items():
        print(
            f"{browser_name}, {view}: key to mark, {name}: median of {len(measured)} "
            f"{median(measured):.1f} ms, most {max(measured):.1f} ms"
        )
        assert median(measured) <= _SOON
    _clean(tab)


# --- How each state looks, in both themes and at three widths ---


def _press(*keys: str) -> Callable[[Page], None]:
    def press(page: Page) -> None:
        for key in keys:
            page.keyboard.press(key)

    return press


def _unjudged(page: Page) -> None:
    page.keyboard.press("o")
    page.get_by_role("checkbox", name="Step through these too").check()
    page.keyboard.press("Escape")
    for at in range(1, 5):
        page.keyboard.press("j")
        expect(page.locator(".walk .at").first).to_have_text(f"{at} of 5")


# The sample, whether one at a time, what is done, and what then says it is there.
_STATES: dict[str, tuple[str, bool, Callable[[Page], None], str]] = {
    "statement-nothing-chosen": ("statement", False, _press(), ".dock h2"),
    "statement-sum": ("statement", False, _press("j"), ".dock .reason"),
    "statement-lost-row": ("statement", False, _press("j", "j"), ".dock .reason"),
    "statement-doubtful": ("statement", False, _press("j", "j", "j"), ".dock .reason"),
    "statement-not-read": (
        "statement",
        False,
        _press("j", "j", "j", "j"),
        ".dock .reason",
    ),
    "statement-unjudged": ("statement", False, _unjudged, ".dock .reason"),
    "statement-list": ("statement", False, _press("o"), ".found-panel"),
    "statement-keys": ("statement", False, _press("?"), "dialog.keys"),
    "delivery-sum": ("delivery", False, _press("j"), ".dock .reason"),
    "report-doubtful": ("report", False, _press("j"), ".dock .reason"),
    "invoice-nothing-found": ("invoice", False, _press(), ".dock h2"),
    "report-whole-not-checked": ("report-whole", False, _press(), ".dock h2"),
    "one-sum": ("statement", True, _press(), ".stage .why"),
    "one-lost-row": ("statement", True, _press("j"), ".stage .why"),
    "one-doubtful": ("statement", True, _press("j", "j"), ".stage .why"),
    "one-not-read": ("statement", True, _press("k"), ".stage .why"),
    "one-whole-page": ("statement", True, _press("z"), ".sheet-picture"),
    "one-delivery": ("delivery", True, _press(), ".stage .why"),
    "one-report": ("report", True, _press(), ".stage .why"),
    "one-nothing-found": ("invoice", True, _press(), ".stage .end"),
    "one-not-checked": ("report-whole", True, _press(), ".stage .end"),
}


@pytest.mark.parametrize("state", list(_STATES))
def test_a_state_of_the_marks_shows_as_designed(
    open_tab: Open, browser_name: str, state: str
) -> None:
    sample, one, act, sign = _STATES[state]
    tab = open_tab()
    with running() as app:
        page = _open(tab, app, sample, "&view=one" if one else "")
        if one:
            expect(page.locator(".stage h2")).to_be_visible()
        else:
            expect(page.locator(".part").first).to_be_visible()
            expect(page.locator('.paper[data-page="1"] img')).to_be_visible()
        act(page)
        expect(page.locator(sign).first).to_be_visible()
        words: list[str] = []
        for theme in ("light", "dark"):
            page.emulate_media(color_scheme=theme)  # pyright: ignore[reportArgumentType]
            for width, height in _SIZES.items():
                page.set_viewport_size({"width": width, "height": height})
                page.evaluate("document.fonts.ready")
                page.wait_for_timeout(250)
                assert page.evaluate(
                    "document.body.scrollWidth <= window.innerWidth"
                ), f"sideways scrolling at {width}"
                shoot(tab, screenshots(browser_name, f"marks-{state}-{theme}-{width}"))
                assert_no_finding_of_axe(tab)
                words.append(page.locator("body").inner_text())
        # Nothing anywhere says that something is correct.
        words += page.evaluate(
            "[...document.querySelectorAll('[aria-label], [title], [alt]')].map((n) =>"
            " ['aria-label', 'title', 'alt'].map((a) => n.getAttribute(a)).join(' '))"
        )
        words.append(page.title())
        assert not _CORRECT.search(" ".join(words))
    _clean(tab)


def test_on_a_phone_the_third_tab_is_one_at_a_time_and_the_page_keeps_its_side(
    open_tab: Open,
) -> None:
    tab = open_tab(width=390, height=844)
    with running() as app:
        page = _open(tab, app, "statement")
        expect(page.locator(".part").first).to_be_visible()
        page.get_by_role("button", name="Page", exact=True).click()
        page.keyboard.press("j")
        # The page stays on the screen, and the focus is on the mark's panel.
        expect(page.locator(".textpane")).to_be_hidden()
        expect(page.locator(".dock h2")).to_be_focused()
        expect(page.locator(".boxes g.chosen")).to_have_count(1)

        page.locator(".switch.tabs").get_by_role("link", name="One at a time").click()
        expect(page.locator(".stage h2")).to_have_text("Does not add up")
        expect(page.locator(".stage h2")).to_be_focused()
        page.get_by_role("button", name="Next mark").first.click()
        expect(page.locator(".stage .walk .at")).to_have_text("2 of 4")

        page.get_by_role("button", name="Text", exact=True).click()
        expect(page.locator(".textpane")).to_be_visible()
        expect(page.locator(".dock .walk .at")).to_have_text("2 of 4")
        assert page.evaluate("document.body.scrollWidth <= window.innerWidth")
    _clean(tab)


@pytest.mark.parametrize("width", [1440, 1024, 390])
def test_nothing_of_the_other_view_takes_a_press(open_tab: Open, width: int) -> None:
    """The view side by side is kept, hidden, under the one that is shown, and no
    press anywhere lands in it."""
    tab = open_tab(width=width, height=_SIZES[width])
    with running() as app:
        page = _open(tab, app, "statement", "&view=one")
        expect(page.locator(".stage h2")).to_be_visible()
        expect(page.locator(".desk .boxes g").first).to_be_attached()
        hit = page.evaluate(
            """() => {
  const found = [];
  for (let x = 5; x < innerWidth; x += 13) {
    for (let y = 5; y < innerHeight; y += 13) {
      const node = document.elementFromPoint(x, y);
      if (node?.closest(".desk")) found.push(`${x},${y} ${node.localName}`);
    }
  }
  return found.slice(0, 5);
}"""
        )
        assert hit == []
    _clean(tab)


# The strip is shown from 1241 px.
@pytest.mark.parametrize("width", [1440, 1280])
def test_the_signs_on_the_strip_are_whole(open_tab: Open, width: int) -> None:
    tab = open_tab(width=width, height=800)
    with running() as app:
        page = _open(tab, app, "statement")
        for number in (1, 2, 3):
            expect(
                page.locator(f'.thumb[data-page="{number}"] .sign').first
            ).to_be_visible()
        # Each sign is the topmost thing at its middle and towards its sides.
        covered = page.evaluate(
            """() => [...document.querySelectorAll(".thumb .sign")].flatMap((sign) => {
  const { left, top, width, height } = sign.getBoundingClientRect();
  return [[0.5, 0.5], [0.15, 0.5], [0.85, 0.5], [0.5, 0.15], [0.5, 0.85]]
    .map(([x, y]) => document.elementFromPoint(left + x * width, top + y * height))
    .filter((node) => !sign.contains(node))
    .map((node) => `${sign.closest(".thumb").dataset.page}: ${node?.localName}`);
})"""
        )
        assert covered == []
    _clean(tab)


# How the focused element is drawn beyond its own words.
_DRAWN_FOCUS = """() => {
  const drawn = getComputedStyle(document.activeElement);
  const none = drawn.outlineStyle === "none" || drawn.outlineWidth === "0px";
  return {
    name: document.activeElement.localName,
    outline: none ? "none" : drawn.outlineStyle,
    boxShadow: drawn.boxShadow,
    textDecorationLine: drawn.textDecorationLine,
    borderBottomStyle: drawn.borderBottomStyle,
  };
}"""
_PLAIN = {
    "name": "h2",
    "outline": "none",
    "boxShadow": "none",
    "textDecorationLine": "none",
    "borderBottomStyle": "none",
}


def test_a_headline_with_the_focus_does_not_look_like_a_link(
    open_tab: Open,
) -> None:
    tab = open_tab()
    with running() as app:
        page = _open(tab, app, "statement", "&view=one")
        expect(page.locator(".stage h2")).to_be_visible()
        page.keyboard.press("j")
        expect(page.locator(".stage h2")).to_be_focused()
        assert page.evaluate(_DRAWN_FOCUS) == _PLAIN
        # On a phone that shows the page, the panel's headline takes the focus.
        page.set_viewport_size({"width": 390, "height": 844})
        page.keyboard.press("v")
        page.get_by_role("button", name="Page", exact=True).click()
        page.keyboard.press("j")
        expect(page.locator(".dock h2")).to_be_focused()
        assert page.evaluate(_DRAWN_FOCUS) == _PLAIN
    _clean(tab)


# What of the page's picture a holder shows, as fractions of the page.
_SHOWN = """([holder, picture]) => {
  const view = document.querySelector(holder).getBoundingClientRect();
  const page = document.querySelector(picture).getBoundingClientRect();
  return [
    (view.left - page.left) / page.width, (view.top - page.top) / page.height,
    (view.right - page.left) / page.width, (view.bottom - page.top) / page.height,
  ];
}"""


def _assert_little_around(page: Page, holder: str, box: list[float]) -> None:
    """The holder shows the part at ``box`` with a little around it: no less than
    the part, and no more than a fiftieth of the page beyond it."""
    picture = f"{holder} img"
    expect(page.locator(picture)).to_be_visible()
    page.wait_for_function(
        """([holder, picture, box]) => {
  const view = document.querySelector(holder).getBoundingClientRect();
  const page = document.querySelector(picture).getBoundingClientRect();
  const shown = [
    (view.left - page.left) / page.width, (view.top - page.top) / page.height,
    (view.right - page.left) / page.width, (view.bottom - page.top) / page.height,
  ];
  const beyond = [
    box[0] - shown[0], box[1] - shown[1], shown[2] - box[2], shown[3] - box[3],
  ];
  return beyond.every((by) => by > 0.002 && by < 0.02);
}""",
        arg=[holder, picture, box],
        timeout=5000,
    )


@pytest.mark.parametrize("width", [1440, 390])
def test_the_enlarged_picture_shows_the_part_and_a_little_around_it(
    open_tab: Open, width: int
) -> None:
    result = json.loads((SAMPLES / "delivery" / "pages" / "1.json").read_text("utf-8"))
    (part,) = [one for one in result["elements"] if one["status"] == "failed"]
    tab = open_tab(width=width, height=_SIZES[width])
    with running() as app:
        page = _open(tab, app, "delivery")
        expect(page.locator(".part").first).to_be_visible()
        # From a table's mark, whose picture is cut to whole rows.
        page.keyboard.press("j")
        expect(page.locator(".dock .walk .at")).to_have_text("1 of 2")
        shown = page.locator(".dock .half:visible")
        expect(shown).to_have_count(1)
        # On a phone the half with the figures, elsewhere all of it.
        side = "right" if width == 390 else "left"
        expect(shown).to_have_class(re.compile(rf"\b{side}\b"))
        expect(shown.locator("img")).to_be_visible()
        page.keyboard.press("j")
        expect(page.locator(".dock .walk .at")).to_have_text("2 of 2")
        _assert_little_around(page, ".dock .half.left", part["box"])
        page.keyboard.press("v")
        expect(page.locator(".stage h2")).to_have_text("Not read")
        _assert_little_around(page, ".stage .evidence", part["box"])
    _clean(tab)


def test_a_row_that_may_be_missing_is_drawn_where_the_finding_says_so(
    open_tab: Open, tmp_path: Path
) -> None:
    place: dict[str, Any] = {"element": "p1-0", "block": 1, "found": "12.00"}
    samples = recording(
        tmp_path,
        [
            (
                [table("p1-0")],
                [
                    finding(
                        "said", "does_not_add_up", rows=[2], missing_above=True, **place
                    ),
                    # The same from the check of a statement, with nothing said.
                    finding("unsaid", "does_not_add_up", rows=[3], **place)
                    | {"check": "statement"},
                ],
            )
        ],
    )
    tab = open_tab()
    with running(samples=samples) as app:
        page = _open(tab, app, "written")
        expect(page.locator('.part tr[data-row="3"][data-kind]')).to_be_visible()
        expect(page.locator(".part tr.gap")).to_have_count(1)
        expect(page.locator('.part tr[data-row="2"]')).to_have_class(
            re.compile(r"\bgap\b")
        )
        page.keyboard.press("j")
        expect(page.locator(".dock .reason")).to_have_text("The reason of said.")
        expect(page.locator(".dock .figures")).to_have_count(0)
    _clean(tab)


def test_places_that_were_all_not_read_are_called_so(
    open_tab: Open, tmp_path: Path
) -> None:
    elements = [
        paragraph(f"p1-{at}", at, status="failed", error="Nothing.", blocks=[])
        for at in range(2)
    ]
    found = [finding(f"f{at}", "failed", element=f"p1-{at}") for at in range(2)]
    samples = recording(tmp_path, [(elements, found)])
    tab = open_tab()
    with running(samples=samples) as app:
        page = _open(tab, app, "written")
        said = "Two places were not read"
        expect(page.locator(".dock h2")).to_have_text(said)
        expect(
            page.get_by_role("button", name="2 places were not read", exact=True)
        ).to_be_visible()
        expect(page.locator('.thumb[data-page="1"]')).to_have_attribute(
            "aria-label", "Page 1, 2 places were not read"
        )
        page.goto(f"{app.origin}/#token={TOKEN}")
        expect(page.locator(".state").first).to_have_text("2 places were not read")
    _clean(tab)


def test_a_page_that_was_not_read_at_all_is_said_as_the_whole_page(
    open_tab: Open, tmp_path: Path
) -> None:
    # A failed page is one failed element whose box is the page.
    lost = paragraph(
        "p1-0",
        0,
        type="other",
        box=[0, 0, 1, 1],
        status="failed",
        error="Nothing came back.",
        blocks=[],
    )
    lost.pop("label")
    samples = recording(tmp_path, [([lost], [finding("f0", "failed", element="p1-0")])])
    tab = open_tab()
    with running(samples=samples) as app:
        page = _open(tab, app, "written")
        page.keyboard.press("j")
        expect(page.locator(".dock .where")).to_have_text("page 1, the whole page")
        page.keyboard.press("v")
        expect(page.locator(".stage .where")).to_have_text("page 1, the whole page")
        # There is no part of the page to turn from to the whole of it.
        expect(page.locator(".stage .sheet-picture")).to_be_visible()
        expect(page.locator(".stage .half-page .label button")).to_have_count(0)
    _clean(tab)


def test_a_document_with_only_places_not_judged_does_not_say_no_problem(
    open_tab: Open, tmp_path: Path
) -> None:
    samples = recording(
        tmp_path,
        [
            (
                [paragraph("p1-1", 0)],
                [finding("f1", "could_not_be_judged", element="p1-1")],
            )
        ],
    )
    tab = open_tab()
    with running(samples=samples) as app:
        page = _open(tab, app, "written")
        said = "One place could not be judged"
        expect(page.locator(".dock h2")).to_have_text(said)
        expect(page.get_by_role("button", name=said, exact=True)).to_be_visible()
        assert "No problem found" not in page.locator("body").inner_text()
        page.get_by_role("link", name="One at a time").first.click()
        expect(page.locator(".stage h2")).to_have_text(said)
        page.goto(f"{app.origin}/#token={TOKEN}")
        expect(page.locator(".state").first).to_have_text("1 place could not be judged")
    _clean(tab)


def _lost_row() -> _Row:
    """The row that the reading of the statement lost, by the document's own text."""
    (_, second, *_) = _marked_rows("statement")
    down = _text_at("statement", 2, "Paper bags, Wick Packaging")
    return _Row({**second, "down": down, "across": None})


def _wait_for_picture(page: Page, row: _Row) -> None:
    wrong = ""
    for _ in range(100):
        wrong = _wrong(row, page.evaluate(_SEEN_IN_EACH, ".dock .peek .half"), True)
        if not wrong:
            return
        page.wait_for_timeout(50)
    raise AssertionError(wrong)


@pytest.mark.parametrize("width", [390, 800, 1440])
def test_the_cell_that_is_changed_is_in_the_panel_s_picture(
    open_tab: Open, tmp_path: Path, width: int
) -> None:
    height = {390: 844, 800: 900, 1440: 900}[width]
    tab = open_tab(width=width, height=height)
    with running(folder=tmp_path) as app:
        page = _open(tab, app, "statement", "&at=1.1")
        expect(page.locator(".dock .where")).to_contain_text("page 1")
        page.keyboard.press("e")
        page.get_by_role("textbox", name="What the page says").fill("118.60")
        page.keyboard.press("Enter")
        expect(page.locator(".dock .done")).to_be_visible()
        (first, *_) = _marked_rows("statement")
        _wait_for_picture(page, first)
        # The row that was lost, once it is added, is what the picture is on.
        page.get_by_role("button", name="Next mark").last.click()
        expect(page.locator(".dock .where")).to_contain_text("page 2")
        page.get_by_role("button", name="Add the missing row").click()
        page.get_by_role("textbox", name="Missing row, Paid out").fill("96.35")
        page.keyboard.press("Enter")
        expect(page.locator(".dock .done")).to_be_visible()
        _wait_for_picture(page, _lost_row())
    _clean(tab)


# Holds back what a picture is asked for with, and what it is shown from.
# A browser has the picture from when its address is given, and shows it also where
# the address is let go before it is drawn: so one that is let go while it is late is
# held until then. One that was let go before it was given is not to be had, as ever.
_LATE_PICTURES = """(() => {
  const source = Object.getOwnPropertyDescriptor(HTMLImageElement.prototype, "src");
  const letGo = URL.revokeObjectURL.bind(URL);
  const late = new Map();
  const over = new Set();
  URL.revokeObjectURL = (url) => { if (late.has(url)) over.add(url); else letGo(url); };
  Object.defineProperty(HTMLImageElement.prototype, "src", {
    get() { return source.get.call(this); },
    set(url) {
      if (over.has(url)) throw new Error("a picture was given that was let go");
      late.set(url, (late.get(url) ?? 0) + 1);
      setTimeout(async () => {
        source.set.call(this, url);
        await this.decode().catch(() => {});
        late.set(url, late.get(url) - 1);
        if (late.get(url)) return;
        late.delete(url);
        if (over.delete(url)) letGo(url);
      }, 400);
    },
  });
})()"""


# Where the panel is cut short by what stays at its foot, and where it ends.
_PANEL_ENDS = """() => {
  const panel = document.querySelector(".dock").getBoundingClientRect();
  const foot = document.querySelector(".dock .foot")?.getBoundingClientRect();
  return Math.min(panel.bottom, foot?.top ?? panel.bottom);
}"""


def _way_and_cell_are_seen(page: Page, row: _Row) -> None:
    """After a change: the way on lies within the panel, and the changed line in
    its picture, which nothing covers."""
    _wait_for_picture(page, row)
    assert page.evaluate(_IN_VIEW, [".dock .done", ".dock"]), "what is said of it"
    assert page.evaluate(_IN_VIEW, [".dock button.next", ".dock"]), "Next mark"
    across = row["across"]
    assert across
    (named,) = [
        one
        for one in page.evaluate(_SEEN_IN_EACH, ".dock .peek .half")
        if one["left"] <= across[0] + 0.005 and one["right"] >= across[1] - 0.005
    ][:1]
    page_top, page_height, _, _ = named["screen"]
    bottom = page_top + (row["down"] + 0.3 * row["pitch"]) * page_height
    assert bottom <= page.evaluate(_PANEL_ENDS) + 1, "the named cell is covered"


# A reason of three lines and more, as a longer one from a check would be.
_LONG = (
    " The figures above it were added up once more, each against what the page "
    "shows of it, and the difference stays the same however they are taken."
)


def _lengthen(value: object) -> None:
    if isinstance(value, dict):
        entries = cast("dict[str, object]", value)
        if isinstance(reason := entries.get("reason"), str):
            entries["reason"] = reason + _LONG
        for one in entries.values():
            _lengthen(one)
    elif isinstance(value, list):
        for one in cast("list[object]", value):
            _lengthen(one)


def _with_long_reasons(route: Route) -> None:
    answer = route.fetch()
    body = answer.json()
    _lengthen(body)
    route.fulfill(response=answer, json=body)


def _scrolled(page: Page) -> int:
    return page.evaluate("() => document.querySelector('.dock').scrollTop")


@pytest.mark.parametrize("text", [100, 115, 130, 150])
# The last is too low for the line in both pictures of it at their height.
@pytest.mark.parametrize(
    "size", [(390, 844), (800, 900), (1024, 768), (1440, 900), (1440, 720), (800, 700)]
)
def test_after_a_change_the_way_on_and_the_cell_are_both_to_be_seen(
    open_tab: Open, tmp_path: Path, size: tuple[int, int], text: int
) -> None:
    """Whatever the browser does with the focus, with pictures that arrive late,
    whether or not anything is drawn after the change, with larger text, and with
    a long reason above the picture."""
    width, height = size
    tab = open_tab(width=width, height=height)
    tab.page.add_init_script(_LATE_PICTURES)
    tab.page.add_init_script(
        "addEventListener('DOMContentLoaded', () => {"
        f" document.documentElement.style.fontSize = '{text}%'; }});"
    )
    tab.page.route("**/api/documents/statement/pages/*", _with_long_reasons)
    (first, *_) = _marked_rows("statement")
    held: list[Route] = []

    def hold(route: Route) -> None:
        if route.request.method == "PUT" and not held:
            held.append(route)
        else:
            route.continue_()

    with running(folder=tmp_path) as app:
        page = _open(tab, app, "statement", "&at=1.1")
        expect(page.locator(".dock .where")).to_contain_text("page 1")
        page.route("**/corrections", hold)
        page.keyboard.press("e")
        page.get_by_role("textbox", name="What the page says").fill("118.60")
        page.keyboard.press("Enter")
        # No answer to the save yet, and so nothing drawn after the change.
        expect(page.locator(".dock .done")).to_have_text("Saving the change…")
        _way_and_cell_are_seen(page, first)
        held.pop().continue_()
        expect(page.locator(".dock .done")).to_contain_text("The change is kept.")
        _way_and_cell_are_seen(page, first)

        page.keyboard.press("u")
        expect(page.locator(".dock .done")).to_have_count(0)
        _wait_for_picture(page, first)
        page.keyboard.press("Shift+U")
        _wait_for_picture(page, first)
    _clean(tab)


@pytest.mark.parametrize("size", [(390, 844), (800, 900), (1440, 720)])
def test_a_save_that_arrives_later_does_not_move_the_panel(
    open_tab: Open, tmp_path: Path, size: tuple[int, int]
) -> None:
    """The pictures are measured anew as the panel is drawn, and it is shorter
    meanwhile."""
    width, height = size
    tab = open_tab(width=width, height=height)
    held: list[Route] = []

    def hold(route: Route) -> None:
        if route.request.method == "PUT" and not held:
            held.append(route)
        else:
            route.continue_()

    (first, *_) = _marked_rows("statement")
    with running(folder=tmp_path) as app:
        page = _open(tab, app, "statement", "&at=1.1")
        expect(page.locator(".dock .where")).to_contain_text("page 1")
        page.route("**/corrections", hold)
        page.keyboard.press("e")
        page.get_by_role("textbox", name="What the page says").fill("118.60")
        page.keyboard.press("Enter")
        _way_and_cell_are_seen(page, first)
        # The person reads on to the end of the panel, and is at nothing there.
        page.evaluate(
            "() => { document.activeElement.blur();"
            " document.querySelector('.dock').scrollTop = 10000; }"
        )
        at = _scrolled(page)
        held.pop().continue_()
        expect(page.locator(".dock .done")).to_contain_text("The change is kept.")
        assert abs(_scrolled(page) - at) <= 1
    _clean(tab)


@pytest.mark.parametrize("width", [390, 800, 1440])
def test_the_next_mark_after_right_as_read_is_shown_from_its_top(
    open_tab: Open, tmp_path: Path, width: int
) -> None:
    height = {390: 844, 800: 900, 1440: 900}[width]
    tab = open_tab(width=width, height=height)
    rows = _marked_rows("statement")
    with running(folder=tmp_path) as app:
        page = _open(tab, app, "statement", f"&at={rows[0]['address']}")
        expect(page.locator(".dock .where")).to_contain_text("page 1")
        _wait_for_picture(page, rows[0])
        page.evaluate("() => { document.querySelector('.dock').scrollTop = 10000; }")
        page.keyboard.press("a")
        expect(page.locator(".dock .where")).to_contain_text("page 2")
        assert _scrolled(page) == 0
        assert page.evaluate(_IN_VIEW, [".dock .head", ".dock"])
    _clean(tab)


# The mark at hand is written into the address a while after the last step. This
# holds what was put off so long, to be done at the worst moment: after a press has
# set another address, and before the page has been told of it.
_PUT_OFF = """(() => {
  const later = window.setTimeout;
  window.__off = [];
  window.setTimeout = (run, after, ...rest) => {
    if (after === 300) window.__off.push(run);
    return later(run, after, ...rest);
  };
})()"""


@pytest.mark.parametrize("way", ["the key", "the link", "back to the documents"])
def test_a_press_is_not_lost_as_the_address_is_written(
    open_tab: Open, way: str
) -> None:
    tab = open_tab()
    with running() as app:
        page = tab.page
        page.add_init_script(_PUT_OFF)
        _open(tab, app, "statement")
        page.keyboard.press("j")
        expect(page.locator(".dock .walk .at")).to_have_text("1 of 4")
        held = page.evaluate(
            """(way) => {
          const link = (name) => [...document.querySelectorAll(".masthead a")]
            .find((one) => (one.getAttribute("aria-label") ?? one.textContent)
              .trim() === name);
          if (way === "the key") document.body.dispatchEvent(
            new KeyboardEvent("keydown", { key: "v", bubbles: true }));
          else link(way === "the link" ? "One at a time" : "Documents").click();
          // What was held back until now, comes after the press.
          const held = window.__off.length;
          for (const run of window.__off) run();
          return held;
        }""",
            way,
        )
        assert held, "no write of the address was held back: nothing was tried"
        if way == "back to the documents":
            expect(page.locator(".home")).to_be_visible(timeout=5000)
        else:
            expect(page.locator(".stage h2")).to_be_visible(timeout=5000)
    _clean(tab)
