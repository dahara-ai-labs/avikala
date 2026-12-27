"""Text that PDFium cannot draw, for want of a font the PDF does not embed, is
reported and never told as a blank page (#240)."""

import base64
import hashlib
import json
import subprocess
import sys
import time
import zlib
from collections.abc import Callable
from io import BytesIO
from pathlib import Path

import pypdfium2 as pdfium
import pytest
from PIL import Image

from pipeline_support import ScriptedRecogniser, StandInLayout, pipeline_config
from slm_ocr.pipeline import (
    _content,  # pyright: ignore[reportPrivateUsage]
    _undrawn,  # pyright: ignore[reportPrivateUsage]
)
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
DOCUMENT_UNCHECKED = (
    "no page of this document could be checked for text that could not be drawn"
)


def hindi(
    content: str,
    *,
    rotate: int = 0,
    crop: tuple[int, int, int, int] | None = None,
    form: str | None = None,
    depth: int = 1,
) -> bytes:
    """A page whose ``content`` can name ``H``, a font nothing can draw, and
    ``L``, the Latin Helvetica."""
    pdf = Pdf()
    pdf.identity("H", HINDI)
    pdf.latin("L", "Helvetica", "Type1")
    return pdf.page(content, rotate=rotate, crop=crop, form=form, depth=depth)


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


# Characters that draw nothing: spaces of every width, what has no width at all,
# the soft hyphen, fillers and controls.
NOTHING = {
    "full-width-spaces": "\u3000" * 3,
    "spaces": " " * 4,
    "no-break-spaces": "\u00a0" * 4,
    "em-and-thin-spaces": "\u2002\u2003\u2009\u202f",
    "zero-width": "\u200b\u200c\u200d\u2060\ufeff",
    "soft-hyphens": "\u00ad" * 4,
    "fillers": "\u3164\uffa0\u115f\u1160\u2800",
    "controls": "\u0009\u000a\u000d\u001f\u0085",
}


@pytest.mark.parametrize("characters", NOTHING.values(), ids=NOTHING.keys())
@pytest.mark.parametrize(
    ("step", "encoding"),
    [((20, 0), "UniGB-UCS2-H"), ((0, -22), "UniGB-UCS2-V")],
    ids=["across", "down"],
)
def test_what_draws_nothing_set_one_by_one_is_not_reported(
    characters: str, step: tuple[float, float], encoding: str, tmp_path: Path
) -> None:
    content = one_by_one(characters, step=step)

    assert without_fonts(chinese(content, encoding), tmp_path) is None
    assert undrawn(chinese(content, encoding)) is None


def test_spaces_between_glyphs_set_one_by_one_are_not_counted(tmp_path: Path) -> None:
    two = one_by_one("\u4e2d\u3000\u3000\u6587")
    three = one_by_one("\u4e2d\u3000\u6587\u3000\u4e2d")

    assert without_fonts(chinese(two), tmp_path) is None
    found = without_fonts(chinese(three), tmp_path)
    assert found is not None
    assert found["characters"] == 3


def watched(monkeypatch: pytest.MonkeyPatch, owner: type, name: str) -> list[object]:
    """A list that gains an entry each time ``owner.name`` is called."""
    calls: list[object] = []
    real = getattr(owner, name)

    def counted(*args: object, **named: object) -> object:
        calls.append(args[0])
        return real(*args, **named)

    monkeypatch.setattr(owner, name, counted)
    return calls


def test_triage_and_the_check_each_load_the_text_once(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    loaded = watched(monkeypatch, pdfium.PdfPage, "get_textpage")
    estimated = watched(monkeypatch, _content.Content, "characters_within")
    document = open_document(hindi(LATIN + word((40, 60))))

    content = document.page_content(1)
    assert len(loaded) == 1
    found = document.render(1).undrawn

    assert len(loaded) == 2
    assert len(estimated) == 1
    assert content.text_characters
    assert found is not None
    assert found.characters == SEEN


def test_a_page_with_nothing_to_lose_loads_no_text_to_be_checked(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    loaded = watched(monkeypatch, pdfium.PdfPage, "get_textpage")
    # Invisible text, as of a scanned page, is not to be seen.
    document = open_document(hindi("BT 3 Tr ET " + word()))

    assert document.render(1).undrawn is None
    assert loaded == []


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


# Forms one inside another are followed 15 deep.
@pytest.mark.parametrize("depth", [2, 15], ids=["two", "as-deep-as-the-count-goes"])
def test_text_in_forms_inside_forms_is_found(depth: int) -> None:
    found = undrawn(hindi("/Fm Do", form=word(), depth=depth))

    assert found is not None
    assert found.checked
    assert found.characters == SEEN


@pytest.mark.parametrize("depth", [16, 24])
def test_a_page_with_forms_nested_too_deep_is_not_judged(
    depth: int,
) -> None:
    data = hindi("/Fm Do", form=word(), depth=depth)
    document = open_document(data)

    assert document.page_content(1).text_characters is None
    found = document.render(1).undrawn
    assert found is not None
    assert not found.checked


def latin(
    content: str,
    *,
    form: str | None = None,
    filtering: str | None = None,
    each: int = 1,
    replaced: str | None = None,
) -> bytes:
    """A page whose ``content`` can name ``L``, the Latin Helvetica; ``M``, a
    font whose map gives ``each`` characters for one code; and ``P``, properties
    that give ``replaced`` as the text of what they mark."""
    pdf = Pdf()
    pdf.latin("L", "Helvetica", "Type1")
    pdf.identity("M", HINDI, each=each)
    if replaced is not None:
        pdf.replacement("P", replaced)
    return pdf.page(content, form=form, filtering=filtering)


def lines(count: int, font: str = "L", string: str = "(abcdefghij)") -> str:
    return "".join(text(font, (10, 180 - 12 * n), string, size=9) for n in range(count))


def lzw(data: bytes) -> bytes:
    """``data`` in LZW, a code to a byte."""
    codes: list[int] = []
    for at in range(0, len(data), 200):
        codes += [256, *data[at : at + 200]]
    bits = "".join(f"{code:09b}" for code in [*codes, 257])
    bits += "0" * (-len(bits) % 8)
    return int(bits, 2).to_bytes(len(bits) // 8)


def run_length(data: bytes) -> bytes:
    runs = (data[at : at + 128] for at in range(0, len(data), 128))
    return b"".join(bytes([len(run) - 1]) + run for run in runs) + b"\x80"


ENCODINGS: dict[str, tuple[str, Callable[[bytes], bytes]]] = {
    "ascii85": ("/ASCII85Decode", lambda data: base64.a85encode(data) + b"~>"),
    "hexadecimal": ("/ASCIIHexDecode", lambda data: data.hex().encode() + b">"),
    "run-length": ("/RunLengthDecode", run_length),
    "lzw": ("/LZWDecode", lzw),
    "two-filters": (
        "[/ASCIIHexDecode /RunLengthDecode]",
        lambda data: run_length(data).hex().encode() + b">",
    ),
}


def encoded(content: str, encoding: str) -> bytes:
    name, encode = ENCODINGS[encoding]
    data = encode(content.encode("latin-1"))
    return latin(data.decode("latin-1"), filtering=name)


# Text of 200 characters and more, in each way that a page can hold it.
LONG = {
    "strings": latin(lines(20)),
    "hexadecimal-strings": latin(lines(20, string="<" + "61" * 10 + ">")),
    # PDFium passes over what is no digit.
    "hexadecimal-strings-with-others": latin(
        lines(20, string="<" + "61 z " * 10 + ">")
    ),
    "nested-parentheses": latin(lines(20, string="((abc)\\) (de))")),
    "a-form-drawn-again": latin("/Fm Do " * 10, form=lines(2)),
    "a-font-map": latin(lines(1, "M", codes(HINDI[:2], HINDI)), each=100),
    "marked-text": latin(
        "".join(
            f"/Span << /ActualText ({'x' * 40}) >> BDC {line} EMC\n"
            for line in lines(6).splitlines()
        )
    ),
    "marked-by-name": latin(
        "".join(f"/Span /P BDC {line} EMC\n" for line in lines(6).splitlines()),
        replaced="x" * 40,
    ),
    "a-key-written-by-its-number": latin(
        f"/Span << /Actual#54ext %\n ({'x' * 200}) >> BDC {lines(6)} EMC"
    ),
    **{name: encoded(lines(20), name) for name in ENCODINGS},
}


@pytest.mark.parametrize("data", LONG.values(), ids=LONG.keys())
def test_a_page_with_more_text_than_the_limit_is_not_loaded(
    data: bytes, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(_: pdfium.PdfPage) -> None:
        raise AssertionError("the text was loaded")

    monkeypatch.setattr(pdfium.PdfPage, "get_textpage", refuse)
    monkeypatch.setattr(_undrawn, "_MOST_CHARACTERS", 150)
    document = open_document(data)

    assert document.page_content(1).text_characters is None
    found = document.render(1).undrawn
    assert found is not None
    assert not found.checked


def locked(content: str) -> bytes:
    """A page of Helvetica whose PDF is encrypted, and opens with no password,
    as many are that only forbid copying."""

    def rc4(key: bytes, data: bytes) -> bytes:
        state, j = list(range(256)), 0
        for i in range(256):
            j = (j + state[i] + key[i % len(key)]) % 256
            state[i], state[j] = state[j], state[i]
        out, i, j = bytearray(), 0, 0
        for byte in data:
            i = (i + 1) % 256
            j = (j + state[i]) % 256
            state[i], state[j] = state[j], state[i]
            out.append(byte ^ state[(state[i] + state[j]) % 256])
        return bytes(out)

    def digest(data: bytes) -> bytes:
        return hashlib.md5(data).digest()  # noqa: S324 - what the format uses

    pad = bytes.fromhex(
        "28BF4E5E4E758A4164004E56FFFA01082E2E00B6D0683E802F0CA9FE6453697A"
    )
    owner = rc4(digest(pad)[:5], pad)
    identifier = bytes(16)
    key = digest(pad + owner + (-4).to_bytes(4, "little", signed=True) + identifier)[:5]
    body = rc4(
        digest(key + (5).to_bytes(3, "little") + bytes(2))[:10], content.encode()
    )
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 300 200] /Contents 5 0 R "
        b"/Resources << /Font << /L 4 0 R >> >> >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        f"<< /Length {len(body)} >>\nstream\n".encode() + body + b"\nendstream",
        f"<< /Filter /Standard /V 1 /R 2 /P -4 /O <{owner.hex()}> "
        f"/U <{rc4(key, pad).hex()}> >>".encode(),
    ]
    out = BytesIO()
    out.write(b"%PDF-1.7\n")
    offsets: list[int] = []
    for number, found in enumerate(objects, start=1):
        offsets.append(out.tell())
        out.write(f"{number} 0 obj\n".encode() + found + b"\nendobj\n")
    table = out.tell()
    out.write(f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode())
    out.write("".join(f"{offset:010d} 00000 n \n" for offset in offsets).encode())
    out.write(
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R /Encrypt 6 0 R "
        f"/ID [<{identifier.hex()}> <{identifier.hex()}>] >>\n"
        f"startxref\n{table}\n%%EOF\n".encode()
    )
    return out.getvalue()


# Content of less than the limit, in each shape a PDF is likely to take.
SHORT = {
    "plain": (latin(lines(5)), 50),
    # PDFium gives the replacement once, for all that one mark covers.
    "one-replacement-over-many-lines": (
        latin(f"/Span << /ActualText ({'x' * 40}) >> BDC {lines(5)} EMC"),
        40,
    ),
    "a-form-of-no-text-drawn-often": (
        latin(lines(5) + "/Fm Do " * 500, form="0 0 10 10 re f"),
        50,
    ),
    "much-drawing": (latin("0 0 10 10 re f\n" * 500 + lines(5)), 50),
    "a-map-of-ligatures": (latin(lines(1, "M", codes(HINDI[:2], HINDI)), each=3), 6),
    "encrypted": (locked(lines(5)), 50),
    **{name: (encoded(lines(5), name), 50) for name in ENCODINGS},
}


@pytest.mark.parametrize(("data", "count"), SHORT.values(), ids=SHORT.keys())
def test_a_page_within_the_limit_has_its_text_counted(
    data: bytes, count: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(_undrawn, "_MOST_CHARACTERS", 150)

    characters = open_document(data).page_content(1).text_characters

    assert characters is not None
    # PDFium adds a few spaces and line breaks of its own.
    assert count <= characters <= count + 30


def predicted(content: str) -> bytes:
    """``content`` with a predictor before its compression, which content
    hardly ever has and which changes the bytes once more."""
    data = content.encode("latin-1")
    data += b" " * (-len(data) % 4)
    rows = b"".join(b"\x00" + data[at : at + 4] for at in range(0, len(data), 4))
    return latin(
        zlib.compress(rows).decode("latin-1"),
        filtering="/FlateDecode /DecodeParms << /Predictor 12 /Columns 4 >>",
    )


def words(count: int, *, replaced: tuple[int, int]) -> bytes:
    """A page of ``count`` short words, those of ``replaced``, from one to
    before another, marked with 250 characters to be read in their place."""
    each = [
        text("L", (10 + 25 * (n % 11), 8 + 4 * (n // 11 % 48)), "(ab)", size=3)
        for n in range(count)
    ]
    first, past = replaced
    each[first] = f"/Span << /ActualText ({'x' * 250}) >> BDC {each[first]}"
    each[past - 1] += " EMC\n"
    return latin("".join(each))


def labelled(labels: int, unused: str) -> bytes:
    """A page that draws a small form, a label, ``labels`` times, and names
    another, of the content ``unused``, which it never draws."""
    pdf = Pdf()
    pdf.latin("L", "Helvetica", "Type1")
    pdf.stamp("Label", text("L", (0, 0), "(a label)", size=4))
    pdf.stamp("Unused", unused)
    return pdf.page(
        "".join(
            f"q 1 0 0 1 {10 + 28 * (n % 10)} {10 + 15 * (n // 10)} cm /Label Do Q\n"
            for n in range(labels)
        )
    )


@pytest.mark.parametrize(
    "data",
    [
        words(2000, replaced=(0, 1)),
        words(2000, replaced=(0, 2000)),
        labelled(120, text("L", (10, 10), f"({'u' * 5000})")),
        labelled(120, text("L", (10, 10), "(unused)") * 700),
    ],
    ids=[
        "many-words-and-one-replacement",
        "many-words-under-one-replacement",
        "labels-beside-a-form-of-a-long-string",
        "labels-beside-a-form-of-many-strings",
    ],
)
def test_a_sound_page_of_many_small_things_is_judged(data: bytes) -> None:
    document = open_document(data)

    assert document.page_content(1).text_characters is not None
    found = document.render(1).undrawn
    assert found is None or found.checked


def three_pages(data: bytes) -> bytes:
    """``data``, a PDF of one page, three times over."""
    pdf = pdfium.PdfDocument.new()
    for _ in range(3):
        pdf.import_pages(pdfium.PdfDocument(data))
    out = BytesIO()
    pdf.save(out)
    return out.getvalue()


def test_a_document_that_cannot_be_measured_is_said_so_once(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(_content, "_MOST_ENTRIES", 3)
    document = open_document(three_pages(latin(lines(1))))

    assert [document.page_content(n).text_characters for n in (1, 2, 3)] == [None] * 3
    found = [document.render(n).undrawn for n in (1, 2, 3)]

    assert found[0] is not None
    assert (found[0].checked, found[0].document) == (False, True)
    assert found[1:] == [None, None]
    # The same page says it again if it is rendered again.
    assert document.render(1).undrawn == found[0]


@pytest.mark.anyio
async def test_the_result_says_once_that_the_document_could_not_be_checked(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(_content, "_MOST_ENTRIES", 3)

    pipeline = Pipeline(
        pipeline_config(),
        layout=StandInLayout({page: [LATIN_REGION] for page in (1, 2, 3)}),
        recogniser=ScriptedRecogniser(
            {
                RegionRef(page, 0): RecognisedText(text="Total: 42", attempts=1)
                for page in (1, 2, 3)
            }
        ),
    )

    parse = await pipeline.parse(
        three_pages(latin(text("L", (40, 160), "(Total: 42)")))
    )

    assert parse.outcome is Outcome.PARTIAL
    assert parse.result is not None
    said = [
        (element.page, element.error.message)
        for element in parse.result.elements
        if element.error is not None
    ]
    assert [page for page, message in said if message == DOCUMENT_UNCHECKED] == [1]
    assert UNCHECKED not in [message for _, message in said]


def test_a_document_slow_to_write_again_is_measured_all_the_same(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    written = _content._written  # pyright: ignore[reportPrivateUsage]

    def slowly(pdf: pdfium.PdfDocument) -> bytes:
        time.sleep(0.3)
        return written(pdf)

    monkeypatch.setattr(_content, "_written", slowly)
    monkeypatch.setattr(_undrawn, "_MOST_COUNTING_SECONDS", 0.2)
    monkeypatch.setattr(_undrawn, "_MOST_SECONDS", 0.2)
    document = open_document(three_pages(latin(lines(1))))

    for number in (1, 2, 3):
        assert document.page_content(number).text_characters is not None


def signed(digits: int) -> bytes:
    """A page whose PDF holds a long run of digits, as a signed one does."""
    pdf = Pdf()
    pdf.latin("L", "Helvetica", "Type1")
    pdf.picture("I")
    data = pdf.page(lines(1) + placed("I", 10, 10, 5, 5))
    held = b"/Width 1 /Held <" + b"0" * digits + b">"
    return data.replace(b"/Width 1", held, 1)


def test_a_long_run_of_digits_does_not_hold_the_count_up() -> None:
    document = open_document(signed(400_000))

    assert document.page_content(1).text_characters == 10


def test_content_that_cannot_be_measured_is_not_loaded() -> None:
    assert open_document(predicted(lines(1))).page_content(1).text_characters is None


def test_a_document_of_more_objects_than_the_limit_is_not_followed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(_content, "_MOST_ENTRIES", 3)

    assert open_document(latin(lines(1))).page_content(1).text_characters is None


def test_each_page_of_a_document_has_its_own_text_counted(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(_undrawn, "_MOST_CHARACTERS", 150)
    pdf = pdfium.PdfDocument.new()
    for data in (
        latin(lines(5)),
        latin(lines(20)),
        latin("/Fm Do " * 2, form=lines(2)),
    ):
        pdf.import_pages(pdfium.PdfDocument(data))
    out = BytesIO()
    pdf.save(out)
    document = open_document(out.getvalue())

    counted = [document.page_content(n).text_characters for n in (1, 2, 3)]

    assert counted[1] is None
    assert counted[0] is not None
    assert counted[2] is not None
    assert 50 <= counted[0] <= 80
    assert 40 <= counted[2] <= 60


def test_no_more_of_a_page_is_decoded_than_the_limit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(_content, "_MOST_BYTES", 200)
    document = open_document(latin(lines(20)))

    assert document.page_content(1).text_characters is None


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
