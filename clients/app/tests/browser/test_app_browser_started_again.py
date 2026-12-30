"""An app that was stopped, or started again, under a page with a change that is
not saved: the page says the way back, and that way saves it."""

import json
from pathlib import Path

import pytest
from playwright.sync_api import Page, expect

from browser.conftest import Open
from browser.viewer_support import typefaces_in
from opened_support import element, files, plain_pages
from webapp_support import TOKEN, running

_NEW = "the-key-of-another-start-of-the-app-0123456789"
_PASTE = "paste the address it prints into this tab"


def _on_disk(kept: Path) -> list[str]:
    return [
        one["now"]
        for file in kept.rglob("corrections.json")
        for one in json.loads(file.read_bytes())["corrections"]
    ]


def _type(page: Page, text: str) -> None:
    page.keyboard.press("e")
    field = page.get_by_role("textbox", name="What the page says")
    field.fill(text)
    field.press("Enter")


@pytest.mark.parametrize("source", ["library", "opened"])
def test_a_change_made_while_the_app_was_stopped_is_saved_by_the_way_it_says(
    open_tab: Open, tmp_path: Path, source: str
) -> None:
    opened = (
        files(tmp_path, plain_pages(1), [element(1, text="Rent for Mrach")])
        if source == "opened"
        else None
    )
    document = "opened" if opened else "delivery"
    kept = tmp_path / "kept"
    tab = open_tab()
    page = tab.page
    with running(opened=opened, folder=kept) as app:
        port = app.port
        page.goto(f"{app.origin}/#token={TOKEN}&doc={document}")
        expect(page.locator('.part[data-page="1"]').first).to_be_attached()
        typefaces_in(page)
        origin = app.origin

    page.locator(
        ".texts .part" if opened else '.part tr[data-row="4"] td[data-column="4"]'
    ).first.click()
    _type(page, "48")
    lost = page.locator("p.lost")
    expect(lost).to_contain_text("is only in this tab")
    expect(lost).to_contain_text(f"--port {port} --no-open")
    expect(lost).to_contain_text(_PASTE)
    expect(lost).not_to_contain_text("by itself")

    with running(opened=opened, folder=kept, at_port=port, token=_NEW) as app:
        expect(lost).to_contain_text("started again", timeout=20_000)
        expect(lost).to_contain_text("paste the address that the app printed")
        page.get_by_role("button", name="Try again").click()
        said = page.locator(".unsaved").filter(has_text="Try again")
        expect(said).to_contain_text("Paste the address that the app printed")
        assert _on_disk(kept) == []
        # The address that it prints, in this tab.
        suffix = "&doc=opened" if opened else ""
        page.goto(f"{origin}/#token={_NEW}{suffix}")
        if not opened:
            expect(page.locator(".unsaved")).to_contain_text("are not saved yet")
            page.get_by_role("link", name="Open it").click()
        expect(page.locator(".saving")).to_have_text("Saved")
        expect(page.locator(".app")).to_contain_text("48")
        assert _on_disk(kept) == ["48"]


def test_with_nothing_unsaved_the_short_way_is_said(
    open_tab: Open, tmp_path: Path
) -> None:
    opened = files(tmp_path, plain_pages(40), [element(0, 1)])
    tab = open_tab()
    page = tab.page
    with running(opened=opened) as app:
        page.goto(f"{app.origin}/#token={TOKEN}&doc=opened")
        expect(page.locator('.paper[data-page="1"] img')).to_be_visible()
    # A page's picture is asked for, and there is nothing to answer.
    page.locator('.thumb[data-page="30"]').click()
    lost = page.locator("p.lost")
    expect(lost).to_contain_text("what you see is kept", timeout=20_000)
    expect(lost).to_contain_text("open the address it prints")
    expect(lost).not_to_contain_text("--port")


def test_the_start_page_says_the_way_back_to_what_is_only_in_this_tab(
    open_tab: Open, tmp_path: Path
) -> None:
    tab = open_tab()
    page = tab.page
    with running(folder=tmp_path) as app:
        port = app.port
        page.goto(f"{app.origin}/#token={TOKEN}&doc=delivery")
        expect(page.locator('.part[data-page="1"]').first).to_be_attached()
        typefaces_in(page)
    page.locator('.part tr[data-row="4"] td[data-column="4"]').first.click()
    _type(page, "48")
    expect(page.locator("p.lost")).to_contain_text("is only in this tab")
    page.get_by_role("link", name="Documents").first.click()
    expect(page.locator(".home")).to_contain_text(
        f"--port {port} --no-open", timeout=20_000
    )
    expect(page.locator(".home")).to_contain_text(_PASTE)
