"""Tables that the check for a lost column could not judge: no mark at each and no
step to any, one line for the document under what was checked, those that should
have been looked at named there, and a way to each. The headline claims no more
than what was checked."""

import json
from pathlib import Path
from typing import Any

import pytest
from playwright.sync_api import expect

from browser.conftest import Open
from browser.viewer_support import TOKEN, open_document
from opened_support import element, files, plain_pages
from webapp_support import running

# It states its total, so that sums are said to be checked.
_TABLE = (
    "<table><tr><td>Item</td><td>Budget</td><td>Actual</td></tr>"
    "<tr><td>Pens</td><td>10.00</td><td>12.00</td></tr>"
    "<tr><td>Ink</td><td>5.00</td><td>6.00</td></tr>"
    "<tr><td>Total</td><td>15.00</td><td>18.00</td></tr></table>"
)
_SMALL = "<table><tr><td>Due</td><td>12.00</td></tr></table>"
_LOST = "This table may have lost a column in reading: compare it with the page."
_WHY = "This table was not looked at for a lost column: "
_ONE_LINE = "12 small tables were not checked for a lost column."


def _finding(page: int, element_id: str, rule: str, reason: str) -> dict[str, Any]:
    kind = "doubtful" if rule == "one_column_more" else "could_not_be_judged"
    return {
        "check": "lost_column",
        "rule": rule,
        "kind": kind,
        "page": page,
        "element": element_id,
        "reason": reason,
    }


def _opened(folder: Path, *, doubt: bool, sideways: bool) -> tuple[Path, Path]:
    """Twelve small tables on two pages, after a larger one on the first."""
    small = [(page, number) for page in (1, 2) for number in range(2, 8)]
    elements = [element(1, type="table", id="t1", text=_TABLE, text_format="html")]
    elements += [
        element(
            number,
            page,
            type="table",
            id=f"s{page}-{number}",
            text=_SMALL,
            text_format="html",
        )
        for page, number in small
    ]
    found = [_finding(1, "t1", "one_column_more", _LOST)] if doubt else []
    found += [
        _finding(page, f"s{page}-{number}", "small_table", _WHY + "it is small.")
        for page, number in small
    ]
    if sideways:
        turned = element(
            8, 2, type="table", id="turned", text=_TABLE, text_format="html"
        )
        elements.append(turned)
        found.append(_finding(2, "turned", "sideways", _WHY + "it lies on its side."))
    document, result = files(folder, plain_pages(2), elements)
    made = json.loads(result.read_bytes())
    made |= {
        "schema_version": "1.1.0",
        "findings": found,
        "checks": [{"id": "lost_column", "state": "done"}],
    }
    result.write_text(json.dumps(made))
    return document, result


@pytest.mark.parametrize("doubt", [True, False], ids=["beside a doubt", "alone"])
def test_small_tables_make_no_marks_and_one_line(
    open_tab: Open, tmp_path: Path, doubt: bool
) -> None:
    head = "One place needs a look" if doubt else "No problem found in what was checked"
    tab = open_tab()
    with running(opened=_opened(tmp_path, doubt=doubt, sideways=False)) as app:
        page = open_document(tab, app, "opened")
        expect(page.locator(".dock h2")).to_have_text(head)
        expect(page.locator(".dock")).to_contain_text(_ONE_LINE)
        # One mark or none, on the page and beside the text; nothing to step to
        # but the doubt.
        marked = 1 if doubt else 0
        expect(page.locator(".paper g[data-kind]")).to_have_count(marked)
        unjudged = page.locator("[data-kind='could_not_be_judged']")
        expect(unjudged).to_have_count(0)
        expect(page.locator("body")).not_to_contain_text("could not be judged")
        page.keyboard.press("j")
        page.keyboard.press("j")
        if doubt:
            expect(page.locator(".dock .walk .at")).to_have_text("1 of 1")
        else:
            expect(page.locator(".dock h2")).to_have_text(head)

        page.locator("button.status").click()
        panel = page.get_by_role("region", name="What was found")
        checks = panel.locator(".checks")
        expect(checks).to_contain_text(_ONE_LINE)
        expect(checks.locator("button")).to_have_count(12)
        expect(checks.locator("button").first).to_be_hidden()
        expect(panel.locator(".found-item")).to_have_count(1 if doubt else 0)
        checks.get_by_text("Show where").click()
        checks.get_by_role("button", name="Page 2, table 1", exact=True).click()

        expect(panel).to_have_count(0)
        expect(page.locator(".dock .where")).to_have_text("page 2")
        expect(page.locator(".dock")).to_contain_text(
            "Not marked. " + _WHY + "it is small."
        )
        expect(page.locator(".texts [data-page='2'] table").first).to_be_in_viewport()

        page.goto(f"{app.origin}/#token={TOKEN}")
        said = "1 place needs a look" if doubt else head
        expect(page.locator(".state").first).to_have_text(said)
    assert tab.errors == []
    assert tab.violations() == []


def test_a_table_that_should_have_been_looked_at_is_named(
    open_tab: Open, tmp_path: Path
) -> None:
    tab = open_tab()
    with running(opened=_opened(tmp_path, doubt=False, sideways=True)) as app:
        page = open_document(tab, app, "opened")
        expect(page.locator(".dock")).to_contain_text(
            "13 tables were not checked for a lost column."
        )
        page.locator("button.status").click()
        checks = page.get_by_role("region", name="What was found").locator(".checks")

        named = checks.locator(".gathered > ul li")
        expect(named).to_have_text(["Page 2, table 7 " + _WHY + "it lies on its side."])
        expect(checks.get_by_text("Show the others")).to_be_visible()
        named.get_by_role("button").click()

        expect(page.locator(".dock")).to_contain_text("it lies on its side.")
        expect(page.locator(".dock .where")).to_have_text("page 2")
    assert tab.errors == []
    assert tab.violations() == []


def test_reordering_characters_in_a_place_s_reason_are_shown_as_marks(
    open_tab: Open, tmp_path: Path
) -> None:
    """In the list and beside the text, as wherever a document's strings are."""
    table = element(1, type="table", id="t1", text=_TABLE, text_format="html")
    document, result = files(tmp_path, plain_pages(1), [table])
    made = json.loads(result.read_bytes())
    made |= {
        "schema_version": "1.1.0",
        "findings": [_finding(1, "t1", "sideways", "Turned \u202e00.001\u202c.")],
        "checks": [{"id": "lost_column", "state": "done"}],
    }
    result.write_text(json.dumps(made))
    tab = open_tab()
    with running(opened=(document, result)) as app:
        page = open_document(tab, app, "opened")
        page.locator("button.status").click()
        named = page.get_by_role("region", name="What was found").locator(
            ".gathered li"
        )
        expect(named.locator(".control")).to_have_count(2)
        assert "\u202e" not in named.inner_text()
        named.get_by_role("button").click()

        dock = page.locator(".dock")
        expect(dock).to_contain_text("Not marked.")
        expect(dock.locator(".control")).to_have_count(2)
        assert "\u202e" not in dock.inner_text()
    assert tab.errors == []
    assert tab.violations() == []


def test_a_place_on_a_part_that_is_not_drawn_says_why(
    open_tab: Open, tmp_path: Path
) -> None:
    """Of a very large page only so much is drawn (C321): the way to a part past
    that says so, and does not end without a word."""
    elements = [element(number, text="Line.") for number in range(1, 506)]
    elements.append(
        element(506, type="table", id="last", text=_TABLE, text_format="html")
    )
    document, result = files(tmp_path, plain_pages(1), elements)
    made = json.loads(result.read_bytes())
    made |= {
        "schema_version": "1.1.0",
        "findings": [_finding(1, "last", "sideways", _WHY + "it lies on its side.")],
        "checks": [{"id": "lost_column", "state": "done"}],
    }
    result.write_text(json.dumps(made))
    tab = open_tab()
    with running(opened=(document, result)) as app:
        page = open_document(tab, app, "opened")
        page.locator("button.status").click()
        panel = page.get_by_role("region", name="What was found")
        panel.locator(".gathered li button").click()

        # The list stays, and says why at that place.
        said = panel.locator(".gathered li [role=status]")
        expect(said).to_have_text(
            "It is not drawn here, as the page is very large. The result holds it."
        )
        expect(panel.locator(".gathered li")).to_contain_text("it lies on its side.")
    assert tab.errors == []
    assert tab.violations() == []
