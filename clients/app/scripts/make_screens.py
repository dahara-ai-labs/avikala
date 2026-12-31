"""Make the pictures of the app's screens in ``clients/app/design/screens``.

    uv run --locked python clients/app/scripts/make_screens.py [NAME ...]

The app runs on a free port with its samples, and with a stand-in for the engine and
for the reading, as its tests run it; Chromium takes the pictures. With names, only
those are made again. Nothing of the person's own app is touched: its documents are
kept in a temporary folder, and its address is another.
"""

import sys
import tempfile
from collections.abc import Callable, Sequence
from io import BytesIO
from pathlib import Path

APP = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(APP / "tests"), str(APP.parents[1] / "core/tests")]

from PIL import Image  # noqa: E402
from playwright.sync_api import Browser, Page, expect, sync_playwright  # noqa: E402

from avikala_app.engine import EngineAddress  # noqa: E402
from document_support import STANDIN_READING, scripted, text_pages  # noqa: E402
from engine_support import standin_engine  # noqa: E402
from library_support import read, taken  # noqa: E402
from webapp_support import TOKEN, Running, running  # noqa: E402

FOLDER = APP / "design/screens"
SAMPLES = APP / "src/avikala_app/samples"

SIZES = {"1440": (1440, 900), "390": (390, 844)}
QUALITY = 82

type Do = Callable[[Page], None]


def keys(*pressed: str) -> Do:
    def do(page: Page) -> None:
        for key in pressed:
            page.keyboard.press(key)
            page.wait_for_timeout(350)

    return do


def corrected(*first: str) -> Do:
    """A mark gone to, its figure put right and saved."""

    def do(page: Page) -> None:
        keys(*first, "e")(page)
        page.keyboard.press("ControlOrMeta+a")
        page.keyboard.type("118.60")
        page.keyboard.press("Enter")
        expect(page.locator(".done")).to_contain_text("The change is kept")
        page.wait_for_timeout(600)

    return do


def row_added(page: Page) -> None:
    """The row that was not read, typed from the page's picture."""
    keys("j", "j", "e")(page)
    row = {"Date": "18 Mar", "Details": "Paper bags, Wick Packaging"}
    for name, words in {**row, "Paid out": "96.35", "Balance": "5,528.88"}.items():
        page.get_by_role("textbox", name=f"Missing row, {name}").fill(words)
    page.keyboard.press("Enter")
    expect(page.locator(".done")).to_contain_text("The change is kept")
    page.wait_for_timeout(600)


def downloads(page: Page) -> None:
    page.locator(".take-button").click()
    expect(page.locator(".formats").first).to_be_visible()


def unjudged(page: Page) -> None:
    keys("j")(page)
    page.locator(".toggle input").first.evaluate("(box) => box.click()")
    keys("k", "k")(page)


def menu(page: Page) -> None:
    keys("j")(page)
    page.locator(".others button:visible").first.click()


def question(page: Page) -> None:
    page.get_by_role("button", name="More", exact=True).click()
    page.locator("#about-document").get_by_role("button", name="Delete").click()


def nothing(page: Page) -> None:
    pass


# What is shown of the samples: its name with the size and the theme, the document
# and its view, and what is done before the picture is taken.
SCREENS: dict[str, tuple[str, Do]] = {
    "start-1440-light": ("", nothing),
    "start-1440-dark": ("", nothing),
    "start-390-light": ("", nothing),
    "document-1440-light": ("statement", nothing),
    "mark-1440-light": ("statement", keys("j")),
    "mark-1440-dark": ("statement", keys("j")),
    "mark-390-light": ("statement", keys("j")),
    "mark-390-dark": ("statement", keys("j")),
    "menu-390-light": ("statement", menu),
    "doubtful-1440-light": ("statement", keys("j", "j", "j")),
    "not-read-1440-light": ("statement", keys("j", "j", "j", "j")),
    "not-read-1440-dark": ("statement", keys("j", "j", "j", "j")),
    "unjudged-1440-light": ("statement", unjudged),
    "corrected-1440-light": ("statement", corrected("j")),
    "corrected-390-light": ("statement", corrected("j")),
    "row-added-1440-light": ("statement", row_added),
    "one-mark-1440-light": ("statement&view=one", keys("j")),
    "one-mark-1440-dark": ("statement&view=one", keys("j")),
    "one-mark-390-light": ("statement&view=one", keys("j")),
    "found-1440-light": ("statement", keys("o")),
    "keys-1440-light": ("statement", keys("?")),
    "downloads-1440-light": ("statement", downloads),
    "column-1440-light": ("report", keys("j")),
    "scan-1440-light": ("delivery", keys("j")),
    "whole-1440-light": ("report-whole", nothing),
}

# The same of a person's own documents, of which one is still being read.
OWN: dict[str, tuple[str, Do]] = {
    "documents-1440-light": ("", nothing),
    "documents-1440-dark": ("", nothing),
    "documents-390-light": ("", nothing),
    "reading-1440-light": ("may-2026.pdf", nothing),
    "question-1440-light": ("april-2026.pdf", question),
}


def shoot(browser: Browser, app: Running, name: str, document: str, do: Do) -> None:
    _, size, theme = name.rsplit("-", 2)
    width, height = SIZES[size]
    context = browser.new_context(
        viewport={"width": width, "height": height},
        color_scheme="dark" if theme == "dark" else "light",
        device_scale_factor=2,
        reduced_motion="reduce",
    )
    page = context.new_page()
    of = f"&doc={document}" if document else ""
    page.goto(f"{app.origin}/#token={TOKEN}{of}")
    page.wait_for_load_state("networkidle")
    page.evaluate("document.fonts.ready.then(() => null)")
    page.wait_for_timeout(700)
    do(page)
    page.wait_for_timeout(700)
    picture = Image.open(BytesIO(page.screenshot()))
    picture = picture.convert("RGB")
    if size == "1440":
        picture = picture.resize((width, height), Image.Resampling.LANCZOS)
    FOLDER.mkdir(parents=True, exist_ok=True)
    picture.save(FOLDER / f"{name}.webp", quality=QUALITY, method=6)
    context.close()
    print(name)


def replay(sample: str, number: int) -> bytes:
    """A sample's document, whose reading tells what its recording holds; each with
    a number in it, as the app holds the same bytes once."""
    document = next((SAMPLES / sample).glob("document.*")).read_bytes()
    marked = document.replace(b"%%EOF", b"%%EOF\n%% %d" % number, 1)
    return scripted([{"replay": sample}], marked)


def own(app: Running, gate: Path) -> dict[str, str]:
    """Documents of several kinds, by their names: the last taken in is first."""
    names = [
        ("invoice", "invoice-0291.pdf"),
        ("report", "Lease, 14 Corn Street.pdf"),
        ("invoice", "फ़रवरी 2026 का बिजली बिल और रसीद.pdf"),
        ("delivery", "scan0007.pdf"),
        ("statement", "হাসপাতালের ছাড়পত্র ও বিল, মার্চ ২০২৬.pdf"),
        ("invoice", "Consolidated accounts for the year 2025 to 2026, signed.pdf"),
    ]
    ids: dict[str, str] = {}
    for number, (sample, name) in enumerate(names):
        ids[name] = taken(app, replay(sample, number), name)
        read(app, ids[name])
    steps = [
        {"open": True},
        {"lay": 1, "parts": 2},
        {"read": 1, "part": 1},
        {"fail": "no_memory"},
    ]
    ids["ledger-2024.pdf"] = taken(
        app, scripted(steps, text_pages(2)), "ledger-2024.pdf"
    )
    read(app, ids["ledger-2024.pdf"])
    ids["april-2026.pdf"] = taken(app, replay("statement", 90), "april-2026.pdf")
    read(app, ids["april-2026.pdf"])
    statement = (SAMPLES / "statement/document.pdf").read_bytes()
    held = scripted([{"replay": "statement", "gate": str(gate)}], statement)
    ids["may-2026.pdf"] = taken(app, held, "may-2026.pdf")
    # The first page, and the second laid out and read in part.
    for number in range(1, 14):
        Path(f"{gate}.{number}").touch()
    return ids


def main(wanted: Sequence[str]) -> None:
    known = {*SCREENS, *OWN}
    if unknown := [name for name in wanted if name not in known]:
        sys.exit(f"No such screen: {', '.join(unknown)}")
    chosen = set(wanted) or known
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        for name, (document, do) in SCREENS.items():
            if name in chosen:
                # An app of its own, so that no change of one picture is in another.
                with running() as app:
                    shoot(browser, app, name, document, do)
        if chosen & {*OWN}:
            with (
                tempfile.TemporaryDirectory() as folder,
                standin_engine() as engine,
                running(
                    EngineAddress(engine.url), command=[sys.executable, STANDIN_READING]
                ) as app,
            ):
                gate = Path(folder) / "gate"
                ids = own(app, gate)
                for name, (document, do) in OWN.items():
                    if name in chosen:
                        shoot(browser, app, name, ids.get(document, ""), do)
                for number in range(1, 60):
                    Path(f"{gate}.{number}").touch()
        browser.close()


if __name__ == "__main__":
    main(sys.argv[1:])
