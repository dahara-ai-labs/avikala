"""Text that PDFium cannot draw, for want of a font the PDF does not embed, is
reported and never told as a blank page (#240)."""

import json
import subprocess
import sys
import time
from collections.abc import Callable
from io import BytesIO
from pathlib import Path

import pypdfium2 as pdfium
import pytest
from PIL import Image

from pipeline_support import ScriptedRecogniser, StandInLayout, pipeline_config
from slm_ocr.pipeline import _undrawn  # pyright: ignore[reportPrivateUsage]
from slm_ocr.pipeline._undrawn import (  # pyright: ignore[reportPrivateUsage]
    UndrawnText,
)
from slm_ocr.pipeline.config import Shape
from slm_ocr.pipeline.documents import open_document
from slm_ocr.pipeline.layout import Region
from slm_ocr.pipeline.parsing import Outcome, ParseOutcome, Pipeline
from slm_ocr.pipeline.recognition import RecognisedText, RegionRef
from slm_ocr.result import ElementStatus, ElementType
from unembedded_fonts import (
    CHINESE,
    HEIGHT,
    HINDI,
    WIDTH,
    Pdf,
    codes,
    placed,
    text,
    ucs2,
)

ROOT = Path(__file__).resolve().parents[2]
DOCUMENTS = [
    *sorted((ROOT / "core" / "tests" / "documents").iterdir()),
    *sorted((ROOT / "contracts" / "examples" / "documents").iterdir()),
]

# What of HINDI is counted: not its two marks.
SEEN = 4

UNDRAWN = "text in a font that the PDF does not embed could not be drawn on this page"
UNCHECKED = "this page holds too much to check for text that could not be drawn"


def hindi(
    content: str,
    *,
    rotate: int = 0,
    crop: tuple[int, int, int, int] | None = None,
    form: str | None = None,
) -> bytes:
    """A page whose ``content`` can name ``H``, a font nothing can draw, and
    ``L``, the Latin Helvetica."""
    pdf = Pdf()
    pdf.identity("H", HINDI)
    pdf.latin("L", "Helvetica", "Type1")
    return pdf.page(content, rotate=rotate, crop=crop, form=form)


def word(at: tuple[float, float] = (40, 100), font: str = "H") -> str:
    return text(font, at, codes(HINDI, HINDI))


def undrawn(data: bytes) -> UndrawnText | None:
    return open_document(data).render(1).undrawn


def without_fonts(data: bytes, tmp_path: Path) -> dict[str, object] | None:
    ran = subprocess.run(  # noqa: S603 - this Python, on the tests' own module
        [sys.executable, str(Path(__file__).parent / "unembedded_fonts.py"), tmp_path],
        input=data,
        capture_output=True,
        check=True,
        timeout=120,
    )
    return json.loads(ran.stdout)


def fractions(x0: float, y0: float, x1: float, y1: float) -> tuple[float, ...]:
    """A box in points from the bottom left, as fractions of the page from the
    top left."""
    return (x0 / WIDTH, 1 - y1 / HEIGHT, x1 / WIDTH, 1 - y0 / HEIGHT)


def inside(box: tuple[float, ...], outer: tuple[float, ...]) -> bool:
    return (
        outer[0] <= box[0] < box[2] <= outer[2]
        and outer[1] <= box[1] < box[3] <= outer[3]
    )


def test_text_that_cannot_be_drawn_is_found_where_it_is() -> None:
    found = undrawn(hindi(word()))

    assert found is not None
    assert found.characters == SEEN
    # Glyphs of 20 points from (40, 100), with a type's height around them.
    assert inside(found.box, fractions(18, 78, 162, 122))
    assert inside(fractions(40, 95, 130, 118), found.box)


def test_the_box_is_of_the_page_as_displayed() -> None:
    found = undrawn(hindi(word(), rotate=90))

    assert found is not None
    # Turned a quarter clockwise: what was at the bottom is at the left, and a
    # line that read rightwards reads downwards.
    x0, y0, x1, y1 = found.box
    assert y1 - y0 > x1 - x0
    assert inside(found.box, (78 / HEIGHT, 18 / WIDTH, 122 / HEIGHT, 162 / WIDTH))


@pytest.mark.parametrize(
    "matrix",
    ["0 1 -1 0 150 20", "0 -1 1 0 150 180", "-1 0 0 -1 250 100", ".7 .7 -.7 .7 90 20"],
    ids=["up", "down", "upside-down", "slanted"],
)
def test_turned_text_that_cannot_be_drawn_is_found(matrix: str) -> None:
    content = f"BT /H 20 Tf {matrix} Tm {codes(HINDI, HINDI)} Tj ET"

    found = undrawn(hindi(content))

    assert found is not None
    assert found.characters == SEEN


def test_the_part_of_a_line_that_cannot_be_drawn_is_found() -> None:
    # "TOTAL" is drawn by a fallback for the font, and the rest by nothing.
    alphabet = "TOAL " + HINDI
    pdf = Pdf()
    pdf.identity("F", alphabet)
    content = text("F", (20, 100), codes("TOTAL " + HINDI, alphabet))

    found = undrawn(pdf.page(content))

    assert found is not None
    assert found.characters == SEEN
    assert found.box[0] > 70 / WIDTH  # Right of the word that was drawn.


def test_text_in_a_form_that_cannot_be_drawn_is_found() -> None:
    found = undrawn(hindi("/Fm Do", form="0 0 300 200 re W n\n" + word()))

    assert found is not None
    assert inside(fractions(50, 100, 100, 110), found.box)


def test_what_is_behind_the_text_does_not_count_as_drawing_it() -> None:
    found = undrawn(hindi("0.5 g 0 0 300 200 re f 0 g\n" + word()))

    assert found is not None


@pytest.mark.parametrize(
    "data",
    [
        lambda: hindi(word(font="L").replace(codes(HINDI, HINDI), "(Total: 42)")),
        lambda: hindi("BT /H 20 Tf 40 100 Td 3 Tr " + codes(HINDI, HINDI) + " Tj ET"),
        lambda: hindi(word((400, 100))),
        lambda: hindi(word((40, 20)), crop=(0, 60, 300, 200)),
        lambda: hindi(text("L", (40, 100), "(     )")),
        lambda: hindi("BT /L 20 Tf 0 1 -1 0 150 20 Tm (     ) Tj ET"),
        lambda: hindi(""),
    ],
    ids=[
        "latin-drawn-by-fallback",
        "invisible",
        "off-the-page",
        "outside-the-crop-box",
        "spaces",
        "turned-spaces",
        "no-text",
    ],
)
def test_text_that_was_not_to_be_seen_or_was_drawn_is_not_reported(
    data: Callable[[], bytes],
) -> None:
    assert undrawn(data()) is None


@pytest.mark.parametrize(
    "document", DOCUMENTS, ids=lambda path: f"{path.parent.name}/{path.name}"
)
def test_no_fixture_is_reported_with_or_without_fonts(
    document: Path, tmp_path: Path
) -> None:
    data = document.read_bytes()
    try:
        opened = open_document(data)
    except Exception:  # The fixtures that are to be refused.
        pytest.skip("not a document that can be opened")
    for page in opened.pages:
        assert opened.render(page.number).undrawn is None
    if document.suffix == ".pdf":
        assert without_fonts(data, tmp_path) is None


@pytest.mark.parametrize(
    "encoding", ["UniGB-UCS2-H", "UniGB-UCS2-V"], ids=["across", "down"]
)
def test_chinese_text_with_no_font_for_it_is_found(
    encoding: str, tmp_path: Path
) -> None:
    pdf = Pdf()
    pdf.chinese("C", encoding)

    found = without_fonts(pdf.page(text("C", (100, 150), ucs2(CHINESE))), tmp_path)

    assert found is not None
    assert found["characters"] == len(CHINESE)


def layered(content: str) -> bytes:
    """A page whose ``content`` can also draw ``Im``, a picture, and set ``GS``,
    half transparent, or ``Z``, wholly."""
    pdf = Pdf()
    pdf.identity("H", HINDI)
    pdf.picture("Im")
    pdf.see_through("GS", 0.5)
    pdf.see_through("Z", 0)
    pdf.see_through("Multiply", 1, "Multiply")
    pdf.see_through("Darken", 1, "Darken")
    return pdf.page(content)


# Boxes around ``word()``, which is from (40, 100) to about (140, 118).
OVER = "20 80 180 60 re f"
STRIPS = "".join(placed("Im", 0, y, 300, 4) for y in range(0, 200, 4))


@pytest.mark.parametrize(
    "content",
    [
        word() + placed("Im", 0, 0, 300, 200),
        word() + STRIPS,
        word() + "1 g " + OVER,
        word() + "0 g " + OVER,
        "q 200 0 80 60 re W n\n" + word() + "Q",
        "1 g " + word(),
        "1 g 0 0 300 200 re f\n" + word().replace("BT", "BT 1 g"),
        "0.9 g 0 0 300 200 re f\n" + word().replace("BT", "BT 0.93 g"),
        "q /Z gs " + word() + "Q",
        word() + "q /Multiply gs 0 g " + OVER + " Q",
    ],
    ids=[
        "under-a-picture",
        "under-a-picture-in-strips",
        "under-a-white-box",
        "under-a-black-box",
        "clipped-away",
        "white-on-the-paper",
        "white-on-a-white-box",
        "pale-on-pale",
        "fully-see-through",
        "under-black-multiplied",
    ],
)
def test_text_that_would_not_have_been_seen_is_not_reported(content: str) -> None:
    assert undrawn(layered(content)) is None


@pytest.mark.parametrize(
    "content",
    [
        "0 g 20 80 180 60 re f\n" + word().replace("BT", "BT 1 g"),
        placed("Im", 0, 0, 300, 200) + word(),
        word() + "q /GS gs 1 g " + OVER + " Q",
        word() + "1 g 20 80 180 8 re f",
        "q 0 0 300 200 re W n\n" + word() + "Q",
        word() + "1 g 200 0 100 80 re f",
        word() + "q /Multiply gs 1 1 0 rg " + OVER + " Q",
        word() + "q /Darken gs 1 1 0 rg " + OVER + " Q",
        word() + "q /Multiply gs " + placed("Im", 0, 0, 300, 200) + "Q",
    ],
    ids=[
        "white-on-a-black-bar",
        "over-a-picture",
        "under-a-see-through-box",
        "a-box-below-it",
        "clipped-to-the-page",
        "a-box-beside-it",
        "highlighted-by-multiplying",
        "highlighted-by-darkening",
        "under-a-multiplied-picture",
    ],
)
def test_text_that_would_have_been_seen_is_reported(content: str) -> None:
    found = undrawn(layered(content))

    assert found is not None
    assert found.characters == SEEN
    assert found.checked


def test_only_the_text_that_would_have_been_seen_is_in_the_box() -> None:
    # A line under a picture, and a line below the picture's edge.
    content = word((40, 150)) + placed("Im", 0, 100, 300, 100) + word((40, 40))

    found = undrawn(layered(content))

    assert found is not None
    assert found.characters == SEEN
    assert found.box[1] > 0.6


def test_hidden_text_in_a_form_is_not_reported() -> None:
    pdf = Pdf()
    pdf.identity("H", HINDI)

    assert undrawn(pdf.page("/Fm Do 1 g " + OVER, form=word())) is None
    assert undrawn(pdf.page("/Fm Do", form="200 0 80 60 re W n\n" + word())) is None


def test_a_form_counts_where_it_is_drawn() -> None:
    # The form's two boxes are over the first word, and under the second.
    pdf = Pdf()
    pdf.identity("H", HINDI)
    content = word((40, 150)) + "/Fm Do\n" + word((40, 40))

    found = undrawn(pdf.page(content, form="1 g " + OVER + " 20 140 180 40 re f"))

    assert found is not None
    assert found.characters == SEEN
    assert found.box[1] > 0.6


def one_by_one(
    characters: str, *, step: tuple[float, float] = (20, 0), size: int = 20
) -> str:
    """``characters`` in the Chinese font ``C``, each a text object of its own,
    ``step`` apart."""
    return "".join(
        text("C", (40 + step[0] * n, 150 + step[1] * n), ucs2(character), size=size)
        for n, character in enumerate(characters)
    )


def chinese(content: str, encoding: str = "UniGB-UCS2-H") -> bytes:
    pdf = Pdf()
    pdf.chinese("C", encoding)
    return pdf.page(content)


@pytest.mark.parametrize(
    ("content", "encoding"),
    [
        (one_by_one(CHINESE), "UniGB-UCS2-H"),
        (one_by_one(CHINESE, step=(0, -22)), "UniGB-UCS2-V"),
        (one_by_one(CHINESE * 3, step=(20, 0)), "UniGB-UCS2-H"),
    ],
    ids=["across", "down", "a-long-line"],
)
def test_glyphs_set_one_by_one_with_no_font_for_them_are_found(
    content: str, encoding: str, tmp_path: Path
) -> None:
    found = without_fonts(chinese(content, encoding), tmp_path)

    assert found is not None
    characters = found["characters"]
    assert isinstance(characters, int)
    assert characters >= len(CHINESE)


@pytest.mark.parametrize(
    "content",
    [
        one_by_one(CHINESE[:2]),
        one_by_one(CHINESE, step=(60, 0)),
        "".join(text("L", (40 + 12 * n, 100), "( )") for n in range(6)),
        "".join(text("L", (40 + 40 * n, 100), "( )") for n in range(6)),
        # Empty lines of one space each, a line's height apart.
        "".join(text("L", (40, 160 - 23 * n), "( )") for n in range(6)),
        "".join(text("L", (40 + 20 * n, 100), "( )") for n in range(6)),
    ],
    ids=[
        "two",
        "far-apart",
        "spaces-side-by-side",
        "spaces-far-apart",
        "spaces-on-empty-lines",
        "spaces-a-character-apart",
    ],
)
def test_a_few_glyphs_or_spaces_set_one_by_one_are_not_reported(
    content: str, tmp_path: Path
) -> None:
    pdf = Pdf()
    pdf.chinese("C")
    pdf.latin("L", "Courier", "Type1")

    assert without_fonts(pdf.page(content), tmp_path) is None


def test_a_page_read_and_then_rendered_gives_both(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    loaded: list[object] = []
    load = pdfium.PdfPage.get_textpage

    def counted(page: pdfium.PdfPage) -> pdfium.PdfTextPage:
        loaded.append(page)
        return load(page)

    monkeypatch.setattr(pdfium.PdfPage, "get_textpage", counted)
    document = open_document(hindi(LATIN + word((40, 60))))

    content = document.page_content(1)
    found = document.render(1).undrawn

    assert len(loaded) == 1
    assert content.text_characters
    assert found is not None
    assert found.characters == SEEN


def words_on_a_page(count: int) -> bytes:
    """``count`` text objects, none of which can be drawn."""
    one = codes(HINDI * 3, HINDI)
    return hindi(
        "".join(
            text("H", (5 + n % 70 * 4, 5 + n // 70 % 40 * 4), one, size=4)
            for n in range(count)
        )
    )


def test_the_time_to_check_grows_with_the_number_of_objects(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(_undrawn, "_MOST_SECONDS", 600.0)

    def seconds_each(count: int) -> float:
        document = open_document(words_on_a_page(count))
        taken: list[float] = []
        for _ in range(3):
            started = time.perf_counter()
            found = document.render(1).undrawn
            taken.append(time.perf_counter() - started)
            assert found is not None
            assert found.checked
        return min(taken) / count

    assert seconds_each(4_000) < 3 * seconds_each(500)


@pytest.mark.parametrize(
    ("limit", "value"),
    [
        ("_MOST_OBJECTS", 3),
        ("_MOST_CHARACTERS", 3),
        ("_MOST_SECONDS", 0.0),
    ],
    ids=["objects", "characters", "time"],
)
def test_a_page_with_too_much_to_check_says_so(
    limit: str, value: float, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(_undrawn, limit, value)

    found = undrawn(hindi(word() * 8))

    assert found is not None
    assert not found.checked
    assert (found.box, found.characters) == ((0.0, 0.0, 1.0, 1.0), 0)


@pytest.mark.anyio
async def test_a_page_that_could_not_be_checked_has_a_failed_element(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(_undrawn, "_MOST_OBJECTS", 0)

    outcome = await parsed(hindi(LATIN), [LATIN_REGION], read())

    assert outcome.outcome is Outcome.PARTIAL
    assert outcome.result is not None
    latin, unchecked = outcome.result.elements
    assert latin.text == "Total: 42"
    assert unchecked.status is ElementStatus.FAILED
    assert unchecked.error is not None
    assert unchecked.error.message == UNCHECKED
    assert unchecked.bounding_box == (0.0, 0.0, 1.0, 1.0)


def test_an_image_has_no_text_to_draw() -> None:
    out = BytesIO()
    Image.new("RGB", (60, 40), "white").save(out, format="PNG")

    assert undrawn(out.getvalue()) is None


async def parsed(
    data: bytes,
    regions: list[Region],
    recogniser: ScriptedRecogniser,
    shape: Shape = Shape.TWO_STAGE,
) -> ParseOutcome:
    layout = StandInLayout({1: regions}) if shape is Shape.TWO_STAGE else None
    pipeline = Pipeline(
        pipeline_config(shape=shape), layout=layout, recogniser=recogniser
    )
    return await pipeline.parse(data)


def read(order: int = 0) -> ScriptedRecogniser:
    return ScriptedRecogniser(
        {RegionRef(1, order): RecognisedText(text="Total: 42", attempts=1)}
    )


LATIN = text("L", (40, 160), "(Total: 42)")
# The Latin line's box, in the pixels of the page image at 200 DPI.
LATIN_REGION = Region(label="text", box=(100, 50, 420, 120), score=0.9, order=0)


@pytest.mark.anyio
async def test_undrawn_text_is_a_failed_element_of_its_page() -> None:
    outcome = await parsed(hindi(LATIN + word((40, 60))), [LATIN_REGION], read())

    assert outcome.outcome is Outcome.PARTIAL
    assert outcome.result is not None
    latin, lost = outcome.result.elements
    assert (latin.status, latin.text) == (ElementStatus.SUCCEEDED, "Total: 42")
    assert (lost.id, lost.reading_order) == ("p1-2", 1)
    assert (lost.type, lost.layout_label) == (ElementType.OTHER, None)
    assert (lost.status, lost.text) == (ElementStatus.FAILED, None)
    assert lost.error is not None
    assert lost.error.message == UNDRAWN
    assert inside(fractions(50, 60, 100, 70), lost.bounding_box)
    assert outcome.result.markdown.endswith("<!-- element p1-2 failed -->\n")
    (failure,) = outcome.report.failures
    assert (failure.element_id, failure.nothing_read, failure.attempts) == (
        "p1-2",
        True,
        0,
    )
    assert (outcome.report.regions, outcome.report.recognition_requests) == (1, 1)


@pytest.mark.anyio
async def test_a_page_left_blank_by_a_missing_font_is_no_success() -> None:
    outcome = await parsed(hindi(word()), [], ScriptedRecogniser({}))

    assert outcome.outcome is Outcome.FAILED
    assert outcome.error is not None
    assert outcome.error.message == f"nothing could be read; the first: {UNDRAWN}"


@pytest.mark.anyio
async def test_a_single_stage_parse_reports_undrawn_text_too() -> None:
    outcome = await parsed(
        hindi(LATIN + word((40, 60))), [], read(), shape=Shape.SINGLE_STAGE
    )

    assert outcome.outcome is Outcome.PARTIAL
    assert outcome.result is not None
    assert [(e.id, e.status) for e in outcome.result.elements] == [
        ("p1-1", ElementStatus.SUCCEEDED),
        ("p1-2", ElementStatus.FAILED),
    ]


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("data", "checked"),
    [
        (hindi(LATIN + word((40, 60))), False),
        # Invisible text, which nothing is asked of.
        (hindi("BT 3 Tr /L 20 Tf 40 160 Td (Total) Tj (42) Tj ET"), True),
    ],
    ids=["with-text-to-check", "with-none"],
)
async def test_a_page_over_a_limit_is_still_recognised(
    data: bytes, checked: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(_undrawn, "_MOST_TEXT_OBJECTS", 1)

    def refuse(page: object) -> None:
        raise AssertionError(page)

    monkeypatch.setattr(pdfium.PdfPage, "get_textpage", refuse)

    outcome = await parsed(data, [LATIN_REGION], read())

    assert outcome.result is not None
    assert outcome.result.elements[0].text == "Total: 42"
    assert [signals.text_characters for signals in outcome.report.triage] == [None]
    messages = [e.error.message for e in outcome.result.elements if e.error]
    assert messages == ([] if checked else [UNCHECKED])
