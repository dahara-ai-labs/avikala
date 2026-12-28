"""A region that scored under the threshold is taken back where it holds print
that no kept region covers."""

import asyncio
import io

import httpx
import pytest
from PIL import Image, ImageDraw

from pipeline_support import pipeline_config
from slm_ocr.pipeline.layout import rescued
from slm_ocr.pipeline.parsing import ParseOutcome, Pipeline
from slm_ocr.pipeline.recognition import RecognisedText, RecognitionConfig
from slm_ocr.pipeline.settings import read_options
from slm_ocr.result import TextFormat
from test_pipeline_pictures import Engine
from test_pipeline_uncovered import (
    LOW,
    PRINT,
    TOP,
    Fixed,
    box_of,
    parse,
    region,
    seen,
    sheet,
    words,
)


@pytest.mark.parametrize(("y", "text", "size"), PRINT)
def test_a_box_under_the_threshold_that_holds_uncovered_print_is_read(
    y: int, text: str, size: int
) -> None:
    page, _ = sheet((100, y, text, size))
    regions = [region(TOP, 0.9, 0), region(LOW, 0.2, 1)]

    parsed, _ = parse(page, regions)

    assert seen(parsed) == [("succeeded", "read 0"), ("succeeded", "read 1")]
    assert parsed.report.regions_rescued == 1
    assert parsed.report.failures == ()


@pytest.mark.parametrize("score", [0.09, 0.0])
def test_a_box_under_a_tenth_is_not_taken_back(score: float) -> None:
    page, _ = sheet((100, 600, "Return them before Friday", 36))

    parsed, _ = parse(page, [region(TOP, 0.9, 0), region(LOW, score, 1)])

    assert seen(parsed) == [("succeeded", "read 0"), ("failed", None)]
    assert parsed.report.regions_rescued == 0


@pytest.mark.parametrize("label", ["image", "chart", "seal", "header_image"])
def test_a_picture_is_not_taken_back(label: str) -> None:
    page, _ = sheet((100, 600, "Return them before Friday", 36))

    parsed, _ = parse(page, [region(TOP, 0.9, 0), region(LOW, 0.25, 1, label)])

    assert parsed.report.regions_rescued == 0
    assert seen(parsed)[-1] == ("failed", None)


def test_the_cut_off_is_a_setting() -> None:
    page, _ = sheet((100, 600, "Return them before Friday", 36))
    regions = [region(TOP, 0.9, 0), region(LOW, 0.12, 1)]

    taken, _ = parse(page, regions)
    left, _ = parse(page, regions, rescue_score=0.15)

    assert taken.report.regions_rescued == 1
    assert left.report.regions_rescued == 0
    options = read_options(
        {"SLM_OCR_RESCUE_SCORE": "0.2"},
        flags={
            "--engine-url": "http://127.0.0.1:1",
            "--model": "none",
            "--profile": "glm-ocr",
        },
    )
    assert options.config.layout.rescue_score == 0.2


@pytest.mark.parametrize(
    ("kept", "low"),
    [
        pytest.param(
            (80.0, 400.0, 900.0, 600.0), (80.0, 560.0, 900.0, 900.0), id="from-above"
        ),
        pytest.param(
            (80.0, 720.0, 900.0, 960.0), (80.0, 580.0, 900.0, 760.0), id="from-below"
        ),
        pytest.param(
            (40.0, 500.0, 200.0, 900.0), (160.0, 580.0, 900.0, 660.0), id="from-a-side"
        ),
    ],
)
def test_a_taken_back_box_holds_the_uncovered_print_and_no_kept_region(
    kept: tuple[float, float, float, float],
    low: tuple[float, float, float, float],
) -> None:
    page, draw = sheet()
    words(draw, (240, 610), "Return them before Friday")
    regions = [region(TOP, 0.9, 0), region(kept, 0.9, 1), region(low, 0.2, 2)]

    parsed, _ = parse(page, regions)

    assert parsed.report.regions_rescued == 1
    x0, y0, x1, y1 = box_of(parsed, 2)
    assert 220 <= x0 <= 245
    assert 590 <= y0 <= 620
    assert x1 < 750
    assert 640 <= y1 <= 665


def test_of_two_boxes_on_the_same_print_the_better_one_is_read() -> None:
    page, _ = sheet((100, 600, "Return them before Friday", 36))
    regions = [
        region(TOP, 0.9, 0),
        region(LOW, 0.15, 1),
        region((90, 585, 905, 665), 0.25, 2),
    ]

    parsed, _ = parse(page, regions)

    assert seen(parsed) == [("succeeded", "read 0"), ("succeeded", "read 2")]


def test_a_box_whose_print_lies_on_both_sides_of_a_kept_region_is_not_taken_back() -> (
    None
):
    page, _ = sheet(
        (100, 510, "Return them before Friday", 36),
        (100, 650, "and keep the other half", 36),
    )
    middle = region((100.0, 570.0, 800.0, 620.0), 0.9, 1)
    around = region((80.0, 500.0, 900.0, 700.0), 0.25, 2)

    parsed, _ = parse(page, [region(TOP, 0.9, 0), middle, around])

    assert parsed.report.regions_rescued == 0
    assert seen(parsed)[-1] == ("failed", None)


def test_a_rescued_region_takes_its_place_in_the_reading_order() -> None:
    page, _ = sheet(
        (100, 600, "Return them before Friday", 36), (100, 900, "Keep your ticket", 30)
    )
    regions = [
        region(TOP, 0.9, 0),
        region(LOW, 0.2, 1),
        region((80, 880, 900, 960), 0.9, 2),
    ]

    parsed, _ = parse(page, regions)

    assert seen(parsed) == [
        ("succeeded", "read 0"),
        ("succeeded", "read 1"),
        ("succeeded", "read 2"),
    ]


def test_a_page_with_no_kept_region_is_judged_as_one_with_none() -> None:
    page, _ = sheet()

    parsed, recogniser = parse(page, [region(TOP, 0.2, 0)])

    assert recogniser.calls == []
    assert parsed.outcome.value == "failed"
    assert parsed.report.regions_rescued == 0


def test_turned_off_nothing_is_taken_back_and_the_print_is_marked() -> None:
    page, _ = sheet((100, 600, "Return them before Friday", 36))

    parsed, _ = parse(page, [region(TOP, 0.9, 0), region(LOW, 0.2, 1)], rescue=False)

    assert seen(parsed) == [("succeeded", "read 0"), ("failed", None)]


def test_where_nothing_is_taken_back_the_requests_are_the_same() -> None:
    page, _ = sheet()
    regions = [region(TOP, 0.9, 0), region(LOW, 0.2, 1)]

    on = (parse(page, regions))[1].calls
    off = (parse(page, regions, rescue=False))[1].calls

    assert on == off
    assert len(on) == 1


def answered(label: str, text: str) -> ParseOutcome:
    """A page with a region that was kept and one taken back, in which ``text``
    is read."""
    page, _ = sheet((100, 600, "Return them before Friday", 36))
    regions = [region(TOP, 0.9, 0), region(LOW, 0.2, 1, label)]
    written = {"table": TextFormat.HTML, "display_formula": TextFormat.LATEX}
    answer = RecognisedText(text=text, text_format=written.get(label), attempts=1)
    parsed, recogniser = parse(page, regions, answers={1: answer})
    assert len(recogniser.calls) == 2
    return parsed


@pytest.mark.parametrize(
    ("label", "text"),
    [
        ("text", ""),
        ("text", "4"),
        ("text", "17"),
        ("text", "OK"),
        ("text", "\u4e2d"),
        ("text", " . ! - "),
        ("text", "$\\triangle$"),
        ("table", "<table><tr><td>4</td></tr></table>"),
    ],
)
def test_an_answer_of_under_three_letters_or_digits_is_not_written(
    label: str, text: str
) -> None:
    parsed = answered(label, text)

    assert seen(parsed) == [("succeeded", "read 0"), ("failed", None)]
    assert parsed.result is not None
    mark = parsed.result.elements[1]
    assert mark.layout_label == label
    x0, y0, x1, y1 = box_of(parsed, 1)
    assert LOW[0] <= x0 < x1 <= LOW[2]
    assert LOW[1] <= y0 < y1 <= LOW[3]
    assert parsed.result.markdown.endswith("[Print p1-2 on page 1: not read]\n")
    assert parsed.outcome.value == "partial"
    assert parsed.report.regions_rescued == 0


@pytest.mark.parametrize("text", ["Yes", "123", "No. 5"])
def test_a_longer_answer_of_a_taken_back_region_is_written(text: str) -> None:
    parsed = answered("text", text)

    assert seen(parsed) == [("succeeded", "read 0"), ("succeeded", text)]
    assert parsed.report.regions_rescued == 1


def test_a_short_answer_of_a_kept_region_is_written() -> None:
    page, _ = sheet()

    parsed, _ = parse(page, [region(TOP, 0.9, 0)], answers={0: "4"})

    assert seen(parsed) == [("succeeded", "4")]


@pytest.mark.parametrize(
    ("label", "score"), [("number", 0.2), ("text", 0.15)], ids=["page-number", "fleck"]
)
def test_a_sheet_that_holds_only_that_stays_a_success(label: str, score: float) -> None:
    page = Image.new("RGB", (1000, 1400), "white")
    words(ImageDraw.Draw(page), (480, 1300), "7", 30)

    parsed, recogniser = parse(page, [region((460, 1290, 520, 1345), score, 0, label)])

    assert recogniser.calls == []
    assert parsed.outcome.value == "succeeded"
    assert seen(parsed) == []


# With the recogniser of the profile, which is what holds pictures back.
@pytest.mark.parametrize("profile", ["glm-ocr", "paddleocr-vl-1.8"])
def test_a_fleck_taken_back_does_not_keep_a_picture_from_being_read(
    profile: str,
) -> None:
    page = Image.new("RGB", (1000, 1400), "white")
    draw = ImageDraw.Draw(page)
    words(draw, (150, 200), "Corner shop, two coffees", 30)
    words(draw, (150, 260), "Paid with thanks", 30)
    words(draw, (500, 1200), "7", 30)
    data = io.BytesIO()
    page.save(data, "PNG")
    picture = region((100, 100, 900, 600), 0.9, 0, "image")
    fleck = region((480, 1190, 540, 1245), 0.15, 1)

    async def read() -> ParseOutcome:
        async with Pipeline(
            pipeline_config(recognition=RecognitionConfig(profile=profile)),
            layout=Fixed([picture, fleck]),
            transport=httpx.MockTransport(Engine("7")),
        ) as pipeline:
            return await pipeline.parse(data.getvalue())

    parsed = asyncio.run(read())

    # The picture is all the page holds but the fleck, so it is sent.
    assert seen(parsed) == [("succeeded", "7"), ("failed", None)]
    assert parsed.outcome.value == "partial"


@pytest.mark.parametrize(
    ("kept_answer", "outcome"), [(None, "partial"), ("", "failed")]
)
def test_what_is_taken_back_does_not_decide_the_outcome(
    kept_answer: str | None, outcome: str
) -> None:
    page, _ = sheet((100, 600, "Return them before Friday", 36))
    answers = {1: "7"} | ({} if kept_answer is None else {0: kept_answer})
    regions = [region(TOP, 0.9, 0), region(LOW, 0.2, 1)]

    parsed, _ = parse(page, regions, answers=answers)

    assert parsed.outcome.value == outcome


@pytest.mark.parametrize("label", ["number", "formula_number"])
def test_a_label_short_by_nature_is_neither_taken_back_nor_marked(label: str) -> None:
    page, _ = sheet((480, 1200, "12", 30))
    low = region((470, 1190, 540, 1250), 0.2, 1, label)

    parsed, recogniser = parse(page, [region(TOP, 0.9, 0), low])

    assert len(recogniser.calls) == 1
    assert seen(parsed) == [("succeeded", "read 0")]
    assert parsed.outcome.value == "succeeded"


@pytest.mark.parametrize(
    ("label", "text"),
    [
        ("text", "a<b and c>d"),
        ("text", "p<0.05 and n>3"),
        ("display_formula", "\\[ \\alpha + \\beta = \\gamma \\]"),
        ("table", "<table><tr><td>a&lt;b</td><td>7</td></tr></table>"),
    ],
)
def test_a_long_answer_is_written_whatever_signs_it_holds(
    label: str, text: str
) -> None:
    parsed = answered(label, text)

    assert parsed.report.regions_rescued == 1
    assert seen(parsed)[1][0] == "succeeded"


@pytest.mark.parametrize(
    ("label", "text"),
    [
        ("table", "<table><tr><td>&nbsp;</td></tr></table>"),
        ("display_formula", "\\[ \\alpha + \\beta \\]"),
    ],
)
def test_an_answer_of_markup_and_signs_is_not_written(label: str, text: str) -> None:
    parsed = answered(label, text)

    assert seen(parsed)[1] == ("failed", None)


def test_a_line_of_a_kept_region_is_not_sent_again_with_what_runs_below_it() -> None:
    page, draw = sheet()
    for n in range(4):
        words(draw, (100, 500 + 40 * n), "Read by the region that was kept", 30)
    for n in range(4):
        words(draw, (100, 700 + 40 * n), "and these lines were in no region of it", 30)
    paragraph = region((90, 495, 560, 660), 0.9, 1)
    low = region((80, 615, 900, 870), 0.2, 2)

    parsed, _ = parse(page, [region(TOP, 0.9, 0), paragraph, low])

    assert parsed.report.regions_rescued == 1
    assert box_of(parsed, 2)[1] > 670


def test_what_is_left_of_a_line_under_a_kept_region_is_marked_and_not_read() -> None:
    page, draw = sheet()
    words(draw, (100, 600), "Heading of the table below", 40)
    table = region((80, 628, 900, 900), 0.9, 1)
    low = region((90, 598, 700, 650), 0.2, 2)

    parsed, recogniser = parse(page, [region(TOP, 0.9, 0), table, low])

    assert len(recogniser.calls) == 2
    assert parsed.report.regions_rescued == 0
    assert seen(parsed)[-1] == ("failed", None)


@pytest.mark.parametrize(("of_the_page", "looks"), [(1.0, 5), (0.5, 10), (0.01, 50)])
def test_the_ink_is_looked_at_again_for_boxes_of_five_pages_at_most(
    of_the_page: float, looks: int
) -> None:
    low = [region((0.0, 0.0, 1000.0, 1000.0 * of_the_page), 0.2, n) for n in range(50)]
    printed = [(1.0, 1.0, 9.0, 9.0)]
    looked: list[tuple[float, ...]] = []

    def nothing(box: tuple[float, float, float, float]) -> None:
        looked.append(box)

    taken, left = rescued(low, [], printed, 0.1, nothing, (1000, 1000))

    assert len(looked) == looks
    # Print in a box that was not looked at is marked, as any that is not read.
    assert (taken, left) == ([], printed)
