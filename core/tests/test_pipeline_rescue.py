"""A region that scored under the threshold is taken back where it holds print
that no kept region covers."""

import pytest

from slm_ocr.pipeline.parsing import ParseOutcome
from slm_ocr.pipeline.settings import read_options
from test_pipeline_uncovered import (
    LOW,
    PRINT,
    TOP,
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
    ("kept", "low", "cut"),
    [
        pytest.param(
            (80.0, 400.0, 900.0, 600.0),
            (80.0, 560.0, 900.0, 900.0),
            (80.0, 600.0, 900.0, 900.0),
            id="from-above",
        ),
        pytest.param(
            (80.0, 720.0, 900.0, 960.0),
            (80.0, 580.0, 900.0, 760.0),
            (80.0, 580.0, 900.0, 720.0),
            id="from-below",
        ),
        pytest.param(
            (40.0, 500.0, 200.0, 900.0),
            (160.0, 580.0, 900.0, 660.0),
            (200.0, 580.0, 900.0, 660.0),
            id="from-the-left",
        ),
    ],
)
def test_a_taken_back_box_is_cut_where_a_kept_one_covers_a_side(
    kept: tuple[float, float, float, float],
    low: tuple[float, float, float, float],
    cut: tuple[float, float, float, float],
) -> None:
    page, draw = sheet()
    words(draw, (240, 610), "Return them before Friday")
    regions = [region(TOP, 0.9, 0), region(kept, 0.9, 1), region(low, 0.2, 2)]

    parsed, _ = parse(page, regions)

    assert parsed.report.regions_rescued == 1
    assert box_of(parsed, 2) == pytest.approx(cut)


def test_of_two_boxes_on_the_same_print_the_better_one_is_read() -> None:
    page, _ = sheet((100, 600, "Return them before Friday", 36))
    regions = [
        region(TOP, 0.9, 0),
        region(LOW, 0.15, 1),
        region((90, 585, 905, 665), 0.25, 2),
    ]

    parsed, _ = parse(page, regions)

    assert seen(parsed) == [("succeeded", "read 0"), ("succeeded", "read 2")]


def test_a_box_with_a_kept_region_in_its_middle_is_not_taken_back() -> None:
    page, _ = sheet((100, 650, "Return them before Friday", 36))
    middle = region((300.0, 560.0, 700.0, 620.0), 0.9, 1)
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


def test_a_page_with_only_low_boxes_is_read() -> None:
    page, _ = sheet()

    parsed, _ = parse(page, [region(TOP, 0.2, 0)])

    assert seen(parsed) == [("succeeded", "read 0")]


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
    parsed, recogniser = parse(page, regions, answers={1: text})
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
    assert box_of(parsed, 1) == pytest.approx(LOW)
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
