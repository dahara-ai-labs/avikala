"""A result at the contract's bounds: thousands of findings on one table and
beside it, the longest texts, and texts that look like markup. The view stays
quick, nothing is hidden by the rest, and what a result says is only ever
drawn as text."""

import json
import time
from pathlib import Path
from typing import Any

import pytest
from playwright.sync_api import Page, expect

from browser.conftest import Open
from browser.viewer_support import TOKEN
from opened_support import element, files, plain_pages
from webapp_support import running

_TABLE = (
    "<table><tr><td>Item</td><td>Budget</td></tr>"
    "<tr><td>Pens</td><td>10.00</td></tr></table>"
)
# Seconds, as for the other sizes (see the hostile documents).
_SECONDS = 10.0


def _finding(element_id: str, rule: str, reason: str, **more: Any) -> dict[str, Any]:
    return {
        "check": "made_up",
        "rule": rule,
        "kind": "doubtful",
        "page": 1,
        "element": element_id,
        "reason": reason,
        **more,
    }


def _opened(
    folder: Path, found: list[dict[str, Any]], checks: list[dict[str, Any]]
) -> tuple[Path, Path]:
    elements = [
        element(1, type="table", id="t1", text=_TABLE, text_format="html"),
        element(2, id="words", text="Paid in full."),
    ]
    document, result = files(folder, plain_pages(1), elements)
    made = json.loads(result.read_bytes())
    made |= {"schema_version": "1.1.0", "findings": found, "checks": checks}
    result.write_text(json.dumps(made))
    return document, result


def _painted(page: Page) -> None:
    page.evaluate(
        "() => new Promise((done) => requestAnimationFrame(() => setTimeout(done)))"
    )


@pytest.mark.parametrize("kind", ["doubtful", "could_not_be_judged"])
def test_thousands_on_one_table_neither_slow_the_view_nor_hide_the_rest(
    open_tab: Open, tmp_path: Path, kind: str, browser_name: str
) -> None:
    found = [
        _finding("t1", f"r{number}", f"Finding {number}.", kind=kind)
        for number in range(4999)
    ]
    found.append(_finding("words", "last", "The one beside them."))
    done = [{"id": "made_up", "state": "done"}]
    tab = open_tab()
    with running(opened=_opened(tmp_path, found, done)) as app:
        page = tab.page
        start = time.perf_counter()
        page.goto(f"{app.origin}/#token={TOKEN}&doc=opened")
        expect(page.locator("table.grid")).to_be_visible(timeout=60_000)
        expect(page.locator("#block-p1-1-words, .texts")).not_to_have_count(0)
        _painted(page)
        shown = time.perf_counter() - start

        # The one beside them is marked, and said when it is chosen.
        start = time.perf_counter()
        page.locator(".texts").get_by_text("Paid in full.").click()
        expect(page.locator(".dock .reason")).to_have_text("The one beside them.")
        _painted(page)
        page.keyboard.press("j")
        _painted(page)
        page.keyboard.press("o")
        panel = page.get_by_role("region", name="What was found")
        expect(panel).to_be_visible()
        _painted(page)
        answered = time.perf_counter() - start

        print(f"{browser_name}: {kind}: shown {shown:.1f} s, used {answered:.1f} s")
        assert shown <= _SECONDS
        assert answered <= _SECONDS
        expect(panel).to_contain_text("5,000" if kind == "doubtful" else "4,999")
    assert tab.errors == []


def test_thousands_counted_under_their_check_stay_quick(
    open_tab: Open, tmp_path: Path, browser_name: str
) -> None:
    # Rules that are not known, so that each is a place of its own, and named.
    found = [
        _finding(
            "t1",
            f"r{number}",
            "Not looked at.",
            check="lost_column",
            kind="could_not_be_judged",
        )
        for number in range(5000)
    ]
    done = [{"id": "lost_column", "state": "done"}]
    tab = open_tab()
    with running(opened=_opened(tmp_path, found, done)) as app:
        page = tab.page
        start = time.perf_counter()
        page.goto(f"{app.origin}/#token={TOKEN}&doc=opened")
        expect(page.locator("table.grid")).to_be_visible(timeout=60_000)
        _painted(page)
        shown = time.perf_counter() - start

        start = time.perf_counter()
        page.locator("button.status").click()
        panel = page.get_by_role("region", name="What was found")
        expect(panel.locator(".gathered")).to_contain_text(
            "1 table was not checked for a lost column."
        )
        _painted(page)
        answered = time.perf_counter() - start

        print(f"{browser_name}: gathered: shown {shown:.1f} s, used {answered:.1f} s")
        assert shown <= _SECONDS
        assert answered <= _SECONDS
        # A hundred are drawn, and the rest are counted.
        expect(panel.locator(".gathered li")).to_have_count(100)
        expect(panel.locator(".gathered")).to_contain_text("And 4,900 more.")
    assert tab.errors == []


_LONG = "x" * 1000
_MARKUP = '<img src=y onerror="window.zq7=1"><b>bold</b>&amp; {{a}}'


@pytest.mark.parametrize("text", [_LONG, _MARKUP], ids=["long", "markup"])
@pytest.mark.parametrize("width", [390, 1200])
def test_what_a_result_says_is_drawn_as_text_and_wraps(
    open_tab: Open, tmp_path: Path, text: str, width: int
) -> None:
    found = [
        _finding(
            "t1",
            "one",
            text,
            kind="does_not_add_up",
            rows=[2],
            columns=[2],
            found=text,
            expected=text,
        ),
        _finding("t1", "two", text, kind="could_not_be_judged"),
    ]
    checks = [{"id": "made_up", "state": "incomplete", "why": text}]
    tab = open_tab(width=width, height=800)
    with running(opened=_opened(tmp_path, found, checks)) as app:
        page = tab.page
        page.goto(f"{app.origin}/#token={TOKEN}&doc=opened")
        expect(page.locator("table.grid")).to_be_visible()

        def whole() -> None:
            _painted(page)
            # No panel is wider than its place, and nothing was made of the text.
            over = page.evaluate(
                """() => [...document.querySelectorAll(
                  '.dock, .found-panel, .stage, .texts, body')]
                  .filter((node) => node.clientWidth
                    && node.scrollWidth > node.clientWidth + 1)
                  .map((node) => node.className)"""
            )
            assert over == []
            assert page.evaluate("() => window.zq7") is None
            expect(page.locator("#app b, #app img[src='y']")).to_have_count(0)

        whole()
        page.keyboard.press("j")
        expect(page.locator(".dock .reason")).to_contain_text(text[:40])
        whole()
        page.keyboard.press("o")
        panel = page.get_by_role("region", name="What was found")
        expect(panel.locator(".unchecked")).to_contain_text(text[:40])
        whole()
        page.keyboard.press("Escape")
        page.keyboard.press("v")
        expect(page.locator(".stage .why")).to_contain_text(text[:40])
        whole()
    assert tab.errors == []
    assert tab.violations() == []
