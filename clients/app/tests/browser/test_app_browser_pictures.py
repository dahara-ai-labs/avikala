"""The pictures of a document (#372): those of a header or footer shown as those
of the body are, one saved or copied by itself, and all of them taken away."""

from io import BytesIO
from pathlib import Path

import pytest
from PIL import Image
from playwright.sync_api import Locator, Page, expect

from browser.conftest import Open, Tab
from browser.viewer_support import typefaces_in
from certificate import EMBLEM, LOGO, PHOTO, certificate
from webapp_support import TOKEN, Running, running


def _open(tab: Tab, app: Running, rest: str = "") -> Page:
    page = tab.page
    page.goto(f"{app.origin}/#token={TOKEN}&doc=opened{rest}")
    expect(page.locator(".app .masthead")).to_be_visible()
    expect(page.locator('.part[data-page="1"]').first).to_be_attached()
    typefaces_in(page)
    return page


def _shot(tab: Tab, crop: Locator) -> bytes:
    """A screenshot of a part of the page, without what taking it makes the page
    complain of, as ``viewer_support.shoot``."""
    violations = len(tab.violations())
    errors = len(tab.errors)
    taken = crop.screenshot()
    tab.page.evaluate(f"window.__violations.length = {violations}")
    del tab.errors[errors:]
    return taken


def _assert_colour(tab: Tab, crop: Locator, colour: tuple[int, int, int]) -> None:
    """The picture is drawn, and is the block of this colour."""
    expect(crop.locator("img")).to_be_visible()
    crop.scroll_into_view_if_needed()
    crop.page.wait_for_function(
        "image => image.complete && image.naturalWidth > 0",
        arg=crop.locator("img").element_handle(),
    )
    seen = Image.open(BytesIO(_shot(tab, crop))).convert("RGB")
    middle = seen.getpixel((seen.width // 2, seen.height // 2))
    assert isinstance(middle, tuple)
    assert all(abs(a - b) < 40 for a, b in zip(middle, colour, strict=True)), middle


@pytest.mark.parametrize(
    ("width", "theme"), [(1440, "light"), (390, "dark")], ids=["wide", "phone"]
)
def test_the_pictures_of_the_header_and_footer_stand_in_their_places(
    open_tab: Open, tmp_path: Path, width: int, theme: str
) -> None:
    tab = open_tab(width=width, height=900)
    with running(opened=certificate(tmp_path)) as app:
        page = tab.page
        page.emulate_media(color_scheme=theme)  # pyright: ignore[reportArgumentType]
        _open(tab, app)
        if width < 600:
            page.get_by_role("button", name="Text", exact=True).click()
        parts = page.locator('.texts .part[data-page="1"]')
        for at, colour in ((0, LOGO), (2, PHOTO), (4, EMBLEM)):
            part = parts.nth(at)
            part.scroll_into_view_if_needed()
            expect(part).to_contain_text("What this picture shows was not read.")
            expect(part).not_to_contain_text("Nothing to read here")
            _assert_colour(tab, part.locator(".picture .crop"), colour)
        assert page.evaluate("document.body.scrollWidth <= window.innerWidth")
        assert tab.errors == []
        assert tab.violations() == []
