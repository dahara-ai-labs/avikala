"""The pictures of a document (#372): those of a header or footer shown as those
of the body are, one saved or copied by itself, and all of them taken away."""

import re
import sys
import zipfile
from io import BytesIO
from pathlib import Path

import pytest
from PIL import Image
from playwright.sync_api import Download, Locator, Page, Route, expect

from avikala.pipeline.figure_files import save_figures
from avikala.result import Result
from avikala_app import downloads
from avikala_app.engine import EngineAddress
from browser.conftest import Open, Tab
from browser.test_app_browser_reading import drop
from browser.viewer_support import assert_no_finding_of_axe, in_menu, typefaces_in
from certificate import EMBLEM, LOGO, PHOTO, certificate, document, parts
from document_support import STANDIN_READING, scripted
from engine_support import standin_engine
from opened_support import files
from test_app_taken_pictures import STANDIN_FILES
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


# The clipboard is this computer's own: what a test copies is caught, not put there.
_CAUGHT = """
window.__copied = [];
if (navigator.clipboard && window.ClipboardItem)
  navigator.clipboard.write = async (items) => {
    for (const item of items) {
      const held = await item.getType("image/png");
      window.__copied.push([held.type, held.size]);
    }
  };
"""


def _made(folder: Path) -> dict[str, bytes]:
    """The pictures as the command saves them."""
    read = Result.model_validate_json((folder / "result.json").read_bytes())
    save_figures((folder / "certificate.pdf").read_bytes(), read, folder / "made")
    return {one.name: one.read_bytes() for one in (folder / "made").glob("*.png")}


def test_one_picture_is_saved_and_copied_by_mouse_and_by_keyboard(
    open_tab: Open, tmp_path: Path, browser_name: str
) -> None:
    tab = open_tab()
    written = certificate(tmp_path)
    expected = _made(tmp_path)
    with running(opened=written) as app:
        page = tab.page
        page.add_init_script(_CAUGHT)
        _open(tab, app)
        second = page.get_by_role("button", name="Save as PNG (picture 2 of page 1)")
        with page.expect_download() as taken:
            second.click()
        assert taken.value.suggested_filename == "certificate (page 1, picture 2).png"
        assert Path(taken.value.path()).read_bytes() == expected["p1-3.png"]

        copy = page.get_by_role("button", name="Copy (picture 2 of page 1)")
        copy.click()
        expect(copy).to_have_count(0)
        expect(
            page.get_by_role("button", name="Copied (picture 2 of page 1)")
        ).to_be_visible()
        assert page.evaluate("window.__copied") == [
            ["image/png", len(expected["p1-3.png"])]
        ]

        # By the keyboard, from the part that the picture is.
        emblem = page.locator('.texts .part[data-page="1"]').nth(4)
        emblem.focus()
        page.keyboard.press("Enter")
        expect(emblem).to_have_attribute("aria-current", "true")
        page.keyboard.press("Alt+Tab" if browser_name == "webkit" else "Tab")
        third = page.get_by_role("button", name="Save as PNG (picture 3 of page 1)")
        expect(third).to_be_focused()
        with page.expect_download() as taken:
            page.keyboard.press("Enter")
        assert taken.value.suggested_filename == "certificate (page 1, picture 3).png"
        assert Path(taken.value.path()).read_bytes() == expected["p1-5.png"]
        assert tab.errors == []
        assert tab.violations() == []


@pytest.mark.parametrize("width", [1440, 390], ids=["wide", "phone"])
def test_a_picture_with_a_mark_is_taken_one_at_a_time(
    open_tab: Open, tmp_path: Path, width: int
) -> None:
    """The photograph and the emblem could not be read: each has the ways above it."""
    tab = open_tab(width=width, height=900 if width == 1440 else 844)
    found = parts()
    error = {"message": "the engine did not answer in time"}
    for at in (2, 4):
        found[at].pop("text")
        found[at].update(status="failed", error=error)
    with running(opened=files(tmp_path, document(), found, "certificate.pdf")) as app:
        page = tab.page
        page.add_init_script(_CAUGHT)
        _open(tab, app, "&view=one")
        expect(page.locator(".stage h2")).to_have_text("Not read")
        line = page.locator(".stage .label").first
        copy = line.get_by_role("button", name="Copy (picture 2 of page 1)")
        copy.click()
        expect(line.get_by_role("button", name=re.compile("^Copied"))).to_be_visible()

        page.keyboard.press("j")
        save = line.get_by_role("button", name="Save as PNG (picture 3 of page 1)")
        # What was said of the one before is not said of this one.
        expect(line.get_by_role("button", name=re.compile("^Copied"))).to_have_count(0)
        with page.expect_download() as taken:
            save.click()
        assert taken.value.suggested_filename == "certificate (page 1, picture 3).png"
        box = line.bounding_box()
        assert box
        for button in line.get_by_role("button").all():
            at = button.bounding_box()
            assert at
            assert at["x"] >= box["x"] - 1
            assert at["x"] + at["width"] <= box["x"] + box["width"] + 1
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        assert_no_finding_of_axe(tab)
    assert tab.errors == []
    assert tab.violations() == []


def test_one_at_a_time_a_picture_s_buttons_stand_still_and_keep_its_own_word(
    open_tab: Open, tmp_path: Path
) -> None:
    tab = open_tab()
    found = parts()
    error = {"message": "the engine did not answer in time"}
    for at in (2, 4):
        found[at].pop("text")
        found[at].update(status="failed", error=error)
    held: list[Route] = []
    with running(opened=files(tmp_path, document(), found, "certificate.pdf")) as app:
        page = tab.page
        page.add_init_script(_CAUGHT)
        page.route("**/pictures/p1-3", lambda route: held.append(route))
        _open(tab, app, "&view=one")
        line = page.locator(".stage .label").first
        copy = line.locator(".ways button", has_text="(picture 2 of page 1)").last

        def places() -> list[list[float]]:
            return line.evaluate(
                """(line) => [...line.querySelectorAll("button")].map((button) => {
              const at = button.getBoundingClientRect();
              return [at.left, at.top, at.width, at.height];
            })"""
            )

        expect(copy).to_be_visible()
        before = places()
        copy.click()
        expect(copy).to_contain_text("Making it…")
        assert places() == before
        held.pop().continue_()
        expect(copy).to_contain_text("Copied")
        assert places() == before

        copy.click()
        expect(copy).to_contain_text("Making it…")
        held.pop().fulfill(status=500, json={"error": "Not this one."})
        said = line.locator(".said")
        expect(said).to_have_text("Not this one.")
        # It stays at that picture, and is not at the next one.
        page.keyboard.press("j")
        expect(line).to_contain_text("(picture 3 of page 1)")
        expect(said).to_have_text("")
        page.keyboard.press("k")
        expect(line).to_contain_text("(picture 2 of page 1)")
        expect(said).to_have_text("Not this one.")
    del tab.errors[:]  # The browser's own word of the failed call.
    assert tab.violations() == []


def test_a_sample_offers_no_picture_to_take(open_tab: Open) -> None:
    tab = open_tab()
    with running() as app:
        page = tab.page
        page.goto(f"{app.origin}/#token={TOKEN}&doc=statement")
        expect(page.locator(".texts .picture").first).to_be_attached()
        expect(page.get_by_role("button", name="Save as PNG")).to_have_count(0)
        expect(page.get_by_role("button", name="Copy (picture")).to_have_count(0)


def test_a_picture_that_cannot_be_taken_is_said_at_the_picture(
    open_tab: Open, tmp_path: Path
) -> None:
    tab = open_tab()
    written = certificate(tmp_path)
    with running(opened=written) as app:
        page = tab.page
        page.add_init_script(
            "if (navigator.clipboard) navigator.clipboard.write = async () => "
            "{ throw new DOMException('no', 'NotAllowedError'); };"
        )
        _open(tab, app)
        first = page.locator('.texts .part[data-page="1"]').first
        first.get_by_role("button", name="Copy (picture 1 of page 1)").click()
        expect(first.get_by_role("status")).to_have_text(
            "The browser did not copy it. Save it as PNG instead."
        )
        written[0].write_bytes(written[0].read_bytes() + b"\n% more")
        first.get_by_role("button", name="Save as PNG (picture 1 of page 1)").click()
        expect(first.get_by_role("status")).to_have_text(
            "It could not be made: the document's file has changed or is not there."
        )


# The second button of the row of the Markdown.
_WITH_PICTURES = "With pictures of the Markdown, in a zip"


def _take_away(page: Page, button: str) -> tuple[str, list[str]]:
    """The file that a button of the download screen gives: its name, and what the
    zip holds."""
    with page.expect_download() as taken:
        page.get_by_role("button", name=button, exact=True).click()
    with zipfile.ZipFile(taken.value.path()) as held:
        return taken.value.suggested_filename, sorted(held.namelist())


@pytest.mark.parametrize("width", [1440, 390], ids=["wide", "phone"])
def test_the_pictures_are_taken_away_from_the_download_screen(
    open_tab: Open, tmp_path: Path, width: int
) -> None:
    tab = open_tab(width=width, height=900)
    with running(opened=certificate(tmp_path)) as app:
        page = _open(tab, app)
        page.get_by_role("button", name="Download", exact=True).click()
        screen = page.get_by_role("dialog")
        row = screen.locator('li[data-format="pictures"]')
        expect(row).to_contain_text("3 pictures, cut from the pages, in one zip.")
        names = [f"p1-{one}.png" for one in (1, 3, 5)]

        assert _take_away(page, "Download Pictures") == (
            "certificate (pictures).zip",
            ["figures.json", *names],
        )
        expect(screen.locator(".saved")).to_have_text(
            "Downloaded certificate (pictures).zip."
        )
        assert _take_away(page, _WITH_PICTURES) == (
            "certificate (with pictures).zip",
            [
                "certificate.md",
                "figures/figures.json",
                *(f"figures/{one}" for one in names),
            ],
        )
        assert page.evaluate("document.body.scrollWidth <= window.innerWidth")
        assert tab.errors == []
        assert tab.violations() == []


def test_the_screen_says_what_a_zip_of_pictures_leaves_out(
    open_tab: Open, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(downloads, "PICTURE_BYTES", 2000)
    tab = open_tab()
    with running(opened=certificate(tmp_path, pages=4)) as app:
        page = _open(tab, app)
        page.get_by_role("button", name="Download", exact=True).click()
        _, held = _take_away(page, "Download Pictures")
        saved = len(held) - 1
        assert 0 < saved < 12
        expect(page.get_by_role("dialog").locator(".saved")).to_have_text(
            f"Downloaded certificate (pictures).zip. {saved} of 12 pictures. Not in "
            f"it: {12 - saved} (the document's pictures would be over 2,000 bytes)."
        )


def test_of_a_sample_the_download_screen_says_why_there_are_no_pictures(
    open_tab: Open,
) -> None:
    tab = open_tab()
    with running() as app:
        page = tab.page
        page.goto(f"{app.origin}/#token={TOKEN}&doc=statement")
        page.get_by_role("button", name="Download", exact=True).click()
        screen = page.get_by_role("dialog")
        expect(screen).to_contain_text("A sample holds only pictures of its pages.")
        expect(screen.locator('li[data-format="pictures"]')).to_have_count(0)


def test_a_certificate_is_read_its_pictures_taken_and_its_words_put_right(
    open_tab: Open, tmp_path: Path, browser_name: str
) -> None:
    pytest.importorskip("termios", reason="documents are read in POSIX processes")
    steps = [{"open": True}, {"elements": parts()}, {"done": 1}, {"finish": True}]
    content = scripted(steps, document())
    tab = open_tab()
    with (
        standin_engine() as engine,
        running(
            EngineAddress(engine.url),
            folder=tmp_path / "kept",
            command=[sys.executable, STANDIN_READING],
        ) as app,
    ):
        page = tab.page
        page.add_init_script(_CAUGHT)
        page.goto(f"{app.origin}/#token={TOKEN}")
        drop(page, ("certificate.pdf", content))
        typefaces_in(page)
        emblem = page.get_by_role("button", name="Save as PNG (picture 3 of page 1)")
        with page.expect_download() as taken:
            emblem.click()
        assert taken.value.suggested_filename == "certificate (page 1, picture 3).png"
        picture = Path(taken.value.path()).read_bytes()

        copy = page.get_by_role("button", name="Copy (picture 1 of page 1)")
        copy.click()
        expect(
            page.get_by_role("button", name="Copied (picture 1 of page 1)")
        ).to_be_visible()

        # A word is put right, and the pictures' Markdown holds it.
        sentence = page.locator('.texts .part[data-page="1"]').nth(3)
        sentence.focus()
        page.keyboard.press("Enter")
        page.keyboard.press("e")
        field = page.locator(".edit:visible")
        expect(field).to_be_focused()
        field.fill("Awarded to you.")
        page.keyboard.press("Enter")
        expect(sentence).to_contain_text("Awarded to you.")

        page.get_by_role("button", name="Download", exact=True).click()
        screen = page.get_by_role("dialog")
        name = _WITH_PICTURES
        with page.expect_download() as taken:
            screen.get_by_role("button", name=name, exact=True).click()
        with zipfile.ZipFile(taken.value.path()) as held:
            assert "Awarded to you." in held.read("certificate.md").decode()
            assert held.read("figures/p1-5.png") == picture
        screen.get_by_role("button", name="As read").click()
        with page.expect_download() as taken:
            screen.get_by_role("button", name=name, exact=True).click()
        assert taken.value.suggested_filename == (
            "certificate (as read) (with pictures).zip"
        )
        with zipfile.ZipFile(taken.value.path()) as held:
            text = held.read("certificate (as read).md").decode()
            assert "Awarded to nobody at all." in text
        screen.get_by_role("button", name="Close").click()

        # Come back to later: the pictures are there, and can still be taken.
        page.get_by_role("link", name="Documents").click()
        page.get_by_role("link", name="certificate.pdf").first.click()
        with page.expect_download() as taken:
            emblem.click()
        assert Path(taken.value.path()).read_bytes() == picture
        elsewhere = [
            request.url
            for request in tab.requests
            if not request.url.startswith((app.origin, "blob:", "data:"))
        ]
        assert elsewhere == []
        assert tab.errors == []
        assert tab.violations() == []


def test_a_person_is_told_when_a_page_takes_too_long_to_draw(
    open_tab: Open, tmp_path: Path
) -> None:
    tab = open_tab()
    with running(
        opened=certificate(tmp_path, pages=2),
        files_command=(sys.executable, "-P", STANDIN_FILES),
        files_time_limit=8.0,
    ) as app:
        page = _open(tab, app)
        page.get_by_role("button", name="Download", exact=True).click()
        screen = page.get_by_role("dialog")
        downloads_made: list[Download] = []
        page.on("download", downloads_made.append)
        row = screen.locator('li[data-format="pictures"]')
        button = row.locator(".button.main")
        button.click()
        expect(button).to_contain_text("Making it…")
        expect(row.get_by_role("alert")).to_have_text(
            "It could not be made: it took too long.", timeout=30_000
        )
        expect(button).to_have_text("Download Pictures")
        assert downloads_made == []
        # The plain Markdown is still to be had.
        with page.expect_download() as taken:
            screen.get_by_role("button", name="Download Markdown", exact=True).click()
        assert taken.value.suggested_filename == "certificate.md"
        screen.get_by_role("button", name="Close").click()

        second = page.get_by_role("button", name="Save as PNG (picture 1 of page 2)")
        second.click()
        said = second.locator("..").get_by_role("status")
        expect(said).to_have_text(
            "It could not be made: it took too long.", timeout=30_000
        )
        expect(second).not_to_have_attribute("aria-disabled", "true")
        assert len(downloads_made) == 1


def test_the_buttons_at_a_picture_move_nothing_when_the_reading_ends(
    open_tab: Open, tmp_path: Path
) -> None:
    pytest.importorskip("termios", reason="documents are read in POSIX processes")
    gate = tmp_path / "go"
    steps = [
        {"open": True},
        {"elements": parts()},
        {"done": 1},
        {"gate": str(gate)},
        {"finish": True},
    ]
    tab = open_tab()
    with (
        standin_engine() as engine,
        running(
            EngineAddress(engine.url),
            folder=tmp_path / "kept",
            command=[sys.executable, STANDIN_READING],
        ) as app,
    ):
        page = tab.page
        page.goto(f"{app.origin}/#token={TOKEN}")
        drop(page, ("certificate.pdf", scripted(steps, document())))
        sentence = page.locator('.texts .part[data-page="1"]').nth(3)
        expect(sentence).to_contain_text("Awarded to nobody at all.")
        expect(page.locator(".texts .picture img").nth(1)).to_be_visible()
        save = page.get_by_role("button", name="Save as PNG (picture 2 of page 1)")
        expect(save).to_have_count(0)
        before = sentence.bounding_box()

        gate.touch()
        expect(save).to_be_visible()
        after = sentence.bounding_box()

        assert before
        assert after
        assert after["y"] == before["y"]


def test_a_picture_that_waits_for_another_file_says_that_it_is_being_made(
    open_tab: Open, tmp_path: Path
) -> None:
    tab = open_tab()
    with running(
        opened=certificate(tmp_path, pages=2),
        files_command=(sys.executable, "-P", STANDIN_FILES),
        files_time_limit=8.0,
    ) as app:
        page = _open(tab, app)
        page.get_by_role("button", name="Download", exact=True).click()
        screen = page.get_by_role("dialog")
        # The second page is never drawn: the process is busy until its limit.
        screen.locator('li[data-format="pictures"] .button.main').click()
        screen.get_by_role("button", name="Close").click()

        save = page.locator('.texts .part[data-page="1"] .ways button').first
        with page.expect_download(timeout=40_000) as taken:
            save.click()
            expect(save).to_have_text("Making it… (picture 1 of page 1)", timeout=1000)
            expect(save).to_have_attribute("aria-disabled", "true")
            save.click(force=True)
            save.press("Enter")

        assert taken.value.suggested_filename == "certificate (page 1, picture 1).png"
        expect(save).to_have_text("Save as PNG (picture 1 of page 1)")
        expect(save).not_to_have_attribute("aria-disabled", "true")
        asked = [one.url for one in tab.requests if "/pictures/p1-1" in one.url]
        assert len(asked) == 1


def test_one_word_at_a_time_is_said_at_the_picture_that_it_is_of(
    open_tab: Open, tmp_path: Path
) -> None:
    tab = open_tab()
    with running(opened=certificate(tmp_path)) as app:
        page = tab.page
        page.add_init_script(_CAUGHT)
        _open(tab, app)
        parts_ = page.locator('.texts .part[data-page="1"]')
        first, second = parts_.nth(0), parts_.nth(2)
        copied = page.locator(".texts .ways button", has_text="Copied")

        first.locator(".ways button", has_text="Copy").click()
        expect(copied).to_have_count(1)
        second.locator(".ways button", has_text="Copy").click()
        expect(second.locator(".ways button", has_text="Copied")).to_have_count(1)
        expect(copied).to_have_count(1)
        expect(first.get_by_role("status")).to_have_text("")

        with page.expect_download():
            first.locator(".ways button", has_text="Save").click()
        expect(copied).to_have_count(0)
        expect(second.get_by_role("status")).to_have_text("")


def test_what_was_said_at_a_picture_is_gone_with_a_new_reading(
    open_tab: Open, tmp_path: Path
) -> None:
    pytest.importorskip("termios", reason="documents are read in POSIX processes")
    steps = [{"open": True}, {"elements": parts()}, {"done": 1}, {"finish": True}]
    tab = open_tab()
    with (
        standin_engine() as engine,
        running(
            EngineAddress(engine.url),
            folder=tmp_path / "kept",
            command=[sys.executable, STANDIN_READING],
        ) as app,
    ):
        page = tab.page
        page.add_init_script(_CAUGHT)
        page.goto(f"{app.origin}/#token={TOKEN}")
        drop(page, ("certificate.pdf", scripted(steps, document())))
        copy = page.get_by_role("button", name="Copy (picture 1 of page 1)")
        copy.click()
        copied = page.locator(".texts .ways button", has_text="Copied")
        expect(copied).to_have_count(1)
        page.route(
            "**/pictures/p1-3",
            lambda route: route.fulfill(status=500, json={"error": "Not this one."}),
        )
        page.get_by_role("button", name="Save as PNG (picture 2 of page 1)").click()
        why = page.locator(".texts .ways .said", has_text="Not this one.")
        expect(why).to_have_count(1)

        in_menu(page, "Read it again").click()
        asked = page.get_by_role("dialog", name="Read it again?")
        asked.get_by_role("button", name="Read it again").click()

        expect(copy).to_be_visible()
        expect(copied).to_have_count(0)
        expect(why).to_have_count(0)


def test_a_picture_of_a_document_deleted_elsewhere_says_so(
    open_tab: Open, tmp_path: Path
) -> None:
    pytest.importorskip("termios", reason="documents are read in POSIX processes")
    steps = [{"open": True}, {"elements": parts()}, {"done": 1}, {"finish": True}]
    tab = open_tab()
    with (
        standin_engine() as engine,
        running(
            EngineAddress(engine.url),
            folder=tmp_path / "kept",
            command=[sys.executable, STANDIN_READING],
        ) as app,
    ):
        page = tab.page
        page.goto(f"{app.origin}/#token={TOKEN}")
        drop(page, ("certificate.pdf", scripted(steps, document())))
        save = page.get_by_role("button", name="Save as PNG (picture 1 of page 1)")
        expect(save).to_be_visible()
        id_ = page.url.split("doc=")[1].split("&")[0]
        app.call(
            f"/api/documents/{id_}",
            method="DELETE",
            headers=[("Origin", app.origin)],
        )

        save.click()

        first = page.locator('.texts .part[data-page="1"]').first
        expect(first.get_by_role("status")).to_have_text(
            "It was deleted in another window."
        )


def test_an_answer_that_arrives_under_a_press_on_the_next_button_loses_it_not(
    open_tab: Open, tmp_path: Path
) -> None:
    tab = open_tab()
    held: list[Route] = []

    def hold(route: Route) -> None:
        if held:
            route.continue_()
        else:
            held.append(route)

    with running(opened=certificate(tmp_path)) as app:
        page = tab.page
        page.add_init_script(_CAUGHT)
        _open(tab, app)
        page.route("**/pictures/p1-1", hold)
        first = page.locator('.texts .part[data-page="1"]').first
        save, copy = first.locator(".ways button").all()
        at_first = copy.bounding_box()
        assert at_first

        save.click()
        expect(save).to_have_attribute("aria-disabled", "true")
        # A button keeps its room whatever it says.
        assert copy.bounding_box() == at_first

        page.mouse.move(at_first["x"] + 8, at_first["y"] + at_first["height"] / 2)
        page.mouse.down()
        with page.expect_download():
            held[0].continue_()
        page.wait_for_timeout(200)
        assert copy.bounding_box() == at_first
        page.mouse.up()

        expect(first.locator(".ways button", has_text="Copied")).to_have_count(1)


def test_why_a_picture_was_not_had_stays_until_it_is_tried_again(
    open_tab: Open, tmp_path: Path
) -> None:
    tab = open_tab()
    with running(opened=certificate(tmp_path)) as app:
        page = tab.page
        _open(tab, app)
        page.route(
            "**/pictures/p1-1",
            lambda route: route.fulfill(status=500, json={"error": "Not this one."}),
        )
        parts_ = page.locator('.texts .part[data-page="1"]')
        first, second = parts_.nth(0), parts_.nth(2)
        first.locator(".ways button", has_text="Save").click()
        expect(first.get_by_role("status")).to_have_text("Not this one.")

        with page.expect_download():
            second.locator(".ways button", has_text="Save").click()
        expect(second.get_by_role("status")).to_contain_text("Downloaded")
        expect(first.get_by_role("status")).to_have_text("Not this one.")

        page.unroute("**/pictures/p1-1")
        with page.expect_download():
            first.locator(".ways button", has_text="Save").click()
        expect(first.get_by_role("status")).to_contain_text("Downloaded")
        # One word of what was had, at the picture it is of.
        expect(second.get_by_role("status")).to_have_text("")


def test_on_a_phone_a_picture_s_buttons_are_not_over_the_page(
    open_tab: Open, tmp_path: Path
) -> None:
    """The text lies under the page there, unseen, and its buttons with it."""
    tab = open_tab(width=390, height=844)
    with running(opened=certificate(tmp_path)) as app:
        page = _open(tab, app)
        ways = page.locator(".texts .picture .ways")
        expect(ways.first).to_be_visible()
        page.get_by_role("button", name="Page", exact=True).click()
        expect(page.locator(".pagepane")).to_be_visible()
        expect(page.locator(".texts .picture .ways:visible")).to_have_count(0)
        page.get_by_role("button", name="Text", exact=True).click()
        expect(ways.first).to_be_visible()
    assert tab.errors == []
