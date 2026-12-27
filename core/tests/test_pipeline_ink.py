"""What counts as ink on a page image (#239): evidence of print, not paper, ruled
lines, dirt, the edge of a scan, the marks of a sheet or a faint background."""

import hashlib
from collections.abc import Callable

import pytest
from PIL import Image, ImageChops, ImageDraw, ImageFont

from ink_pages import BLANK, PRINT, judged
from slm_ocr.pipeline.ink import PageInk, line_boxes

# An A4 page at 200 DPI, as a PDF page is rendered.
SIZE = (1654, 2339)


def sheet(background: str | int = "white", size: tuple[int, int] = SIZE) -> Image.Image:
    return Image.new("RGB", size, background)


def words(
    image: Image.Image,
    text: str,
    *,
    at: tuple[int, int] = (200, 300),
    size: float = 28,
    fill: str | tuple[int, int, int] = "black",
) -> Image.Image:
    ImageDraw.Draw(image).text(at, text, font=ImageFont.load_default(size), fill=fill)
    return image


def blank() -> Image.Image:
    return sheet()


def coloured_paper() -> Image.Image:
    return sheet("#e8dfc8")


def ruled() -> Image.Image:
    image = sheet()
    draw = ImageDraw.Draw(image)
    for y in range(200, 2200, 90):
        draw.line((100, y, 1550, y), fill="black", width=3)
    draw.line((150, 100, 150, 2250), fill="red", width=3)
    return image


def crooked_rules() -> Image.Image:
    """Lines of a page scanned a degree off."""
    image = sheet()
    draw = ImageDraw.Draw(image)
    for y in range(300, 2000, 200):
        draw.line((100, y, 1550, y + 25), fill="black", width=3)
    return image


def thick_separator() -> Image.Image:
    image = sheet()
    ImageDraw.Draw(image).rectangle((200, 1100, 1450, 1118), fill="black")
    return image


def border() -> Image.Image:
    image = sheet()
    ImageDraw.Draw(image).rectangle((90, 90, 1560, 2250), outline="black", width=5)
    return image


def empty_grid() -> Image.Image:
    image = sheet()
    draw = ImageDraw.Draw(image)
    for y in range(400, 1001, 100):
        draw.line((150, y, 1500, y), fill="black", width=3)
    for x in range(150, 1501, 270):
        draw.line((x, 400, x, 1000), fill="black", width=3)
    return image


def scanner_edges() -> Image.Image:
    """The black a scanner leaves where the sheet did not cover the glass."""
    image = sheet()
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, 0, 70, 2338), fill="black")
    draw.polygon([(0, 2339), (1654, 2339), (1654, 2285)], fill="black")
    return image


def dirt(seed: int = 0) -> Image.Image:
    """Specks of up to 4 pixels all over, about one in every 4,000 pixels."""
    image = sheet()
    draw = ImageDraw.Draw(image)
    digest = hashlib.shake_256(f"slm-ocr dirt {seed}".encode()).digest(5 * 900)
    for n in range(900):
        x = int.from_bytes(digest[5 * n : 5 * n + 2]) % SIZE[0]
        y = int.from_bytes(digest[5 * n + 2 : 5 * n + 4]) % SIZE[1]
        side = digest[5 * n + 4] % 4
        draw.rectangle((x, y, x + side, y + side), fill="black")
    return image


def punch_holes() -> Image.Image:
    image = sheet()
    draw = ImageDraw.Draw(image)
    for y in (700, 1600):
        draw.ellipse((75, y, 122, y + 47), fill="black")
    return image


def blots() -> Image.Image:
    """Round spots of ink, from 1.5 to 4 mm across."""
    image = sheet()
    draw = ImageDraw.Draw(image)
    for n, side in enumerate((12, 18, 24, 32)):
        draw.ellipse((300 + 250 * n, 900, 300 + 250 * n + side, 900 + side), "black")
    return image


def watermark() -> Image.Image:
    return words(sheet(), "CONFIDENTIAL", size=180, fill=(225, 225, 225))


def shadow() -> Image.Image:
    """A photographed sheet, darker to one side."""
    ramp = Image.linear_gradient("L").rotate(90).resize(SIZE)
    # Black to white becomes white to a third darker.
    return ramp.point([255 - value // 3 for value in range(256)]).convert("RGB")


def grain() -> Image.Image:
    """Paper grain: every pixel a little off white."""
    noise = hashlib.shake_256(b"slm-ocr grain").digest(SIZE[0] * SIZE[1])
    grey = Image.frombytes("L", SIZE, noise).point(
        [225 + value % 31 for value in range(256)]
    )
    return grey.convert("RGB")


@pytest.mark.parametrize(
    "page",
    [
        blank,
        coloured_paper,
        ruled,
        crooked_rules,
        thick_separator,
        border,
        empty_grid,
        scanner_edges,
        dirt,
        punch_holes,
        blots,
        watermark,
        shadow,
        grain,
    ],
)
def test_a_page_with_nothing_written_on_it_has_no_ink(
    page: Callable[[], Image.Image],
) -> None:
    assert not PageInk.of(page()).on_page()


def page_number() -> Image.Image:
    return words(sheet(), "128", at=(820, 2180), size=24)


def a_lone_figure() -> Image.Image:
    return words(sheet(), "7", at=(820, 2180), size=24)


def one_word() -> Image.Image:
    return words(sheet(), "Approved", size=22)


def heading() -> Image.Image:
    return words(sheet(), "ANNUAL REPORT", size=130)


def grey_print() -> Image.Image:
    return words(sheet(), "printed in light grey", fill=(150, 150, 150))


def inverted() -> Image.Image:
    return words(sheet("black"), "white on black", fill="white")


def white_on_a_bar() -> Image.Image:
    """A page header set in white on a black bar."""
    image = sheet()
    ImageDraw.Draw(image).rectangle((150, 200, 1500, 262), fill="black")
    return words(image, "INVESTIGATIONS / RESEARCH", at=(170, 212), fill="white")


def white_on_grey() -> Image.Image:
    """A watermark of a preprint: white on a light grey band."""
    image = sheet()
    ImageDraw.Draw(image).rectangle((150, 200, 1500, 262), fill=(195, 195, 195))
    return words(image, "ARTICLE IN PRESS", at=(170, 212), size=40, fill="white")


def a_bold_letter() -> Image.Image:
    image = words(sheet(), "B", at=(800, 1000), size=36)
    ImageDraw.Draw(image).text(
        (800, 1000), "B", font=ImageFont.load_default(36), stroke_width=2, fill="black"
    )
    return image


def words_beside_a_dark_picture() -> Image.Image:
    """A figure's label, close under the dark picture it labels."""
    image = sheet()
    ImageDraw.Draw(image).rectangle((150, 300, 1500, 900), fill=(40, 40, 40))
    return words(image, "(b)", at=(800, 912), size=26, fill=(90, 90, 90))


def words_on_ruled_paper() -> Image.Image:
    return words(ruled(), "a note on a line", at=(200, 255))


def words_in_a_grid() -> Image.Image:
    return words(empty_grid(), "42.00", at=(180, 430))


def words_on_a_dirty_scan() -> Image.Image:
    return words(ImageChops.darker(dirt(), scanner_edges()), "Total due: 42 EUR")


def words_in_a_shadow() -> Image.Image:
    return words(shadow(), "Total due: 42 EUR")


def solid_block() -> Image.Image:
    """A filled square 2 cm a side: too large to be a punched hole."""
    image = sheet()
    ImageDraw.Draw(image).rectangle((700, 1000, 860, 1160), fill="black")
    return image


def picture() -> Image.Image:
    image = sheet()
    draw = ImageDraw.Draw(image)
    for n in range(12):
        left, top = 300 + 80 * (n % 4), 700 + 90 * (n // 4)
        draw.ellipse((left, top, left + 60, top + 50), outline="black", width=8)
    return image


@pytest.mark.parametrize(
    "page",
    [
        page_number,
        one_word,
        heading,
        grey_print,
        inverted,
        white_on_a_bar,
        words_on_ruled_paper,
        words_in_a_grid,
        words_on_a_dirty_scan,
        words_in_a_shadow,
    ],
)
def test_a_page_with_something_written_on_it_has_ink(
    page: Callable[[], Image.Image],
) -> None:
    assert PageInk.of(page()).on_page()


@pytest.mark.parametrize(
    "page", [a_lone_figure, a_bold_letter, white_on_grey, solid_block, picture]
)
def test_a_single_mark_pale_print_and_a_drawing_are_not_noticed(
    page: Callable[[], Image.Image],
) -> None:
    # What is given up so that no mark on a sheet fails a page with no print.
    assert not PageInk.of(page()).on_page()


@pytest.mark.parametrize("seed", range(10))
def test_no_dirt_is_taken_for_print(seed: int) -> None:
    assert not PageInk.of(dirt(seed)).on_page()


# Small print that is missed for some of the made pages (``docs/pipeline.md``).
_SOMETIMES_MISSED = {"line_3pt", "line_4pt", "dashed_number"}

# The made pages with nothing to read whose marks count in a box for the seeds
# tried here: little ink is enough there. Such a page fails an element only if
# layout detection puts a region on the marks and the recogniser answers it with
# nothing.
_COUNTED_IN_A_BOX = {
    "speck_small",
    "speck_1mm",
    "speck_large",
    "specks_a_few",
    "round_spot",
    "irregular_blot",
    "staple",
    "staple_holes",
    "binder_holes",
    "punched_holes",
    "punched_holes_ringed",
    "ragged_edge",
    "scan_wedge",
    "broken_scan_edge",
    "fold_across",
    "fold_down",
    "dashed_line",
    "perforated_line",
    "empty_signature_line",
    "crop_marks",
    "registration_marks",
    "corner_ornaments",
    "one_checkbox",
    "checkbox_form",
    "comb_field",
    "fill_in_lines",
    "show_through_160",
    "show_through_175",
    "show_through_190",
    "tape",
    "smudge",
    "paper_clip",
}

_SEEDS = range(3)


@pytest.mark.parametrize("name", BLANK)
def test_a_made_page_with_nothing_to_read_has_no_ink(name: str) -> None:
    for seed in _SEEDS:
        page, box = judged(name, BLANK[name], seed)
        assert not page, seed
        if name not in _COUNTED_IN_A_BOX:
            assert not box, seed


@pytest.mark.parametrize("name", PRINT)
def test_a_made_page_with_print_has_ink(name: str) -> None:
    for seed in _SEEDS:
        page, box = judged(name, PRINT[name], seed)
        assert box, seed
        assert page or name in _SOMETIMES_MISSED, seed


def a_bullet() -> Image.Image:
    image = sheet()
    ImageDraw.Draw(image).ellipse((300, 300, 314, 314), fill="black")
    return image


@pytest.mark.parametrize(
    ("page", "box"),
    [
        (a_lone_figure, (800, 2160, 860, 2220)),
        (a_bold_letter, (790, 990, 850, 1050)),
        (a_bullet, (290, 290, 325, 325)),
        (lambda: words(sheet(), "(3)", at=(1400, 900)), (1390, 890, 1460, 950)),
        (lambda: words(sheet(), "12", at=(1600, 20), size=24), (1590, 10, 1650, 60)),
        (white_on_grey, (150, 200, 1500, 262)),
    ],
    ids=[
        "a-lone-figure",
        "a-letter",
        "a-bullet",
        "a-formula-number",
        "in-the-margin",
        "white-on-light-grey",
    ],
)
def test_little_ink_is_enough_in_a_box(
    page: Callable[[], Image.Image], box: tuple[int, int, int, int]
) -> None:
    assert PageInk.of(page()).in_box(box)


@pytest.mark.parametrize("scale", [0.25, 0.5, 1.0, 1.5], ids=str)
def test_words_are_ink_at_any_size_of_page_image(scale: float) -> None:
    size = (round(SIZE[0] * scale), round(SIZE[1] * scale))
    image = words(
        sheet(size=size),
        "Total due: 42 EUR",
        at=(size[0] // 8, size[1] // 8),
        size=max(28 * scale, 12),
    )

    assert PageInk.of(image).on_page()
    assert not PageInk.of(sheet(size=size)).on_page()


def test_a_box_is_looked_at_on_its_own() -> None:
    ink = PageInk.of(words(sheet(), "Total due: 42 EUR"))

    assert ink.in_box((190, 290, 520, 345))
    assert not ink.in_box((190, 1000, 520, 1100))


def test_a_box_as_tight_as_its_word_has_ink() -> None:
    image = words(sheet(), "42", size=28)
    box = ImageChops.invert(image.convert("L")).getbbox()
    assert box is not None

    assert PageInk.of(image).in_box(box)


@pytest.mark.parametrize(
    ("page", "box"),
    [
        (white_on_a_bar, (150, 200, 1500, 262)),
        (words_beside_a_dark_picture, (795, 910, 845, 946)),
    ],
    ids=["white-on-a-bar", "beside-a-dark-picture"],
)
def test_writing_beside_something_dark_is_ink_in_its_box(
    page: Callable[[], Image.Image], box: tuple[int, int, int, int]
) -> None:
    assert PageInk.of(page()).in_box(box)


def test_a_box_of_one_pixel_has_no_ink() -> None:
    assert not PageInk.of(words(sheet(), "42")).in_box((200, 300, 201, 301))


def test_a_picture_is_asked_for_print_outside_what_is_read() -> None:
    page = PageInk.of(words(sheet(), "Total due: 42 EUR"))
    picture = (150.0, 250.0, 900.0, 400.0)

    assert page.in_picture(picture)
    assert not page.in_picture(picture, without=[(190.0, 290.0, 520.0, 350.0)])
    # Read whole, there is nothing left to ask about.
    assert not page.in_picture(picture, without=[picture])
    assert not page.in_picture((150.0, 1000.0, 900.0, 1100.0))


def test_the_share_of_the_print_in_a_picture_that_nothing_reads() -> None:
    image = sheet()
    words(image, "Total due: 42 EUR", at=(200, 300))
    words(image, "Total due: 42 EUR", at=(200, 600))
    page = PageInk.of(image)
    picture = (150.0, 250.0, 900.0, 700.0)
    first = (190.0, 290.0, 520.0, 350.0)
    second = (190.0, 590.0, 520.0, 650.0)

    assert page.unread_share(picture, read=[]) == 1.0
    assert page.unread_share(picture, read=[first]) == pytest.approx(0.5, abs=0.05)
    assert page.unread_share(picture, read=[first, second]) == 0.0
    # Where there is no print, none of it is unread.
    assert page.unread_share((150.0, 1000.0, 900.0, 1100.0), read=[]) == 0.0


def test_an_image_that_is_all_edge_has_no_print() -> None:
    assert not PageInk.of(sheet(size=(1, 1))).on_page()


def test_the_lines_of_a_page_are_found_as_boxes() -> None:
    image = sheet(size=(1654, 2339))
    draw = ImageDraw.Draw(image)
    font = ImageFont.load_default(36)
    draw.text((200, 300), "Total due: 42 EUR, payable now.", font=font, fill="black")
    draw.text((200, 360), "A second line of the same letter", font=font, fill="black")
    draw.text((1200, 300), "Beside it", font=font, fill="black")
    draw.line((150, 500, 1500, 500), fill="black", width=3)  # A rule.
    draw.rectangle((300, 800, 900, 1400), fill="black")  # A shape, no letter.

    found = sorted(line_boxes(image), key=lambda box: (box[1], box[0]))

    written = [
        draw.textbbox((200, 300), "Total due: 42 EUR, payable now.", font=font),
        draw.textbbox((1200, 300), "Beside it", font=font),
        draw.textbbox((200, 360), "A second line of the same letter", font=font),
    ]
    assert len(found) == len(written)
    for box, (x0, y0, x1, y1) in zip(found, written, strict=True):
        assert box == pytest.approx((x0, y0, x1, y1), abs=6)


def test_a_page_with_nothing_written_has_no_line() -> None:
    assert line_boxes(sheet(size=(400, 600))) == []
