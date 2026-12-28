"""Print that layout detection puts in no region it keeps is marked: a failed
element for each group of lines, which the Markdown shows to a reader."""

import asyncio
import io
import math
import random
import re
from collections.abc import Mapping, Sequence
from typing import Any

import pytest
from PIL import Image, ImageDraw, ImageFont

from avikala.pipeline.documents import PageImage
from avikala.pipeline.figure_lines import PRINT_LINE
from avikala.pipeline.layout import LayoutConfig, Region
from avikala.pipeline.markdown import write_markdown
from avikala.pipeline.parsing import ParseOutcome, Pipeline
from avikala.pipeline.recognition import (
    RecognisedText,
    RecognitionConfig,
    RegionRef,
)
from avikala.result import Element, ElementStatus, ElementType
from pipeline_support import ScriptedRecogniser, pipeline_config

SIZE = (1000, 1400)
TOP = (80.0, 180.0, 900.0, 260.0)
LOW = (80.0, 580.0, 900.0, 660.0)


def words(
    draw: ImageDraw.ImageDraw, xy: tuple[int, int], text: str, size: int = 36
) -> None:
    draw.text(xy, text, font=ImageFont.load_default(size), fill="black")


def sheet(*lines: tuple[int, int, str, int]) -> tuple[Image.Image, ImageDraw.ImageDraw]:
    page = Image.new("RGB", SIZE, "white")
    draw = ImageDraw.Draw(page)
    words(draw, (100, 200), "Ferry tickets are sold here")
    for x, y, text, size in lines:
        words(draw, (x, y), text, size)
    return page, draw


def region(
    box: tuple[float, float, float, float],
    score: float,
    order: int,
    label: str = "text",
) -> Region:
    return Region(label=label, box=box, score=score, order=order)


class Fixed:
    def __init__(self, regions: Sequence[Region]) -> None:
        self.regions = list(regions)

    def detect(self, page_image: PageImage) -> list[Region]:
        return self.regions


def parse(
    page: Image.Image,
    regions: Sequence[Region],
    *,
    answers: Mapping[int, str | RecognisedText] | None = None,
    profile: str = "glm-ocr",
    **layout: Any,
) -> tuple[ParseOutcome, ScriptedRecogniser]:
    data = io.BytesIO()
    page.save(data, "PNG")
    texts = {n: f"read {n}" for n in range(12)} | dict(answers or {})
    recogniser = ScriptedRecogniser(
        {
            RegionRef(1, n): text
            if isinstance(text, RecognisedText)
            else RecognisedText(text=text, text_format=None, attempts=1)
            for n, text in texts.items()
        }
    )
    config = pipeline_config(
        recognition=RecognitionConfig(profile=profile),
        layout=LayoutConfig(**layout),
    )
    pipeline = Pipeline(config, layout=Fixed(regions), recogniser=recogniser)
    parsed = asyncio.run(pipeline.parse(data.getvalue()))
    return parsed, recogniser


def seen(parsed: ParseOutcome) -> list[tuple[str, str | None]]:
    assert parsed.result is not None
    return [(e.status.value, e.text) for e in parsed.result.elements]


def box_of(parsed: ParseOutcome, position: int) -> tuple[float, ...]:
    assert parsed.result is not None
    x0, y0, x1, y1 = parsed.result.elements[position].bounding_box
    return (x0 * SIZE[0], y0 * SIZE[1], x1 * SIZE[0], y1 * SIZE[1])


PRINT = [
    pytest.param(600, "Return them before Friday, at the desk", 30, id="paragraph"),
    pytest.param(600, "Figure 3. Sales by quarter", 22, id="caption"),
    pytest.param(600, "see note", 18, id="margin-note"),
    pytest.param(600, "Name        Date of birth        Town", 26, id="form-row"),
]


@pytest.mark.parametrize(("y", "text", "size"), PRINT)
def test_print_in_no_region_is_marked(y: int, text: str, size: int) -> None:
    page, _ = sheet((100, y, text, size))

    parsed, _ = parse(page, [region(TOP, 0.9, 0)])

    assert seen(parsed) == [("succeeded", "read 0"), ("failed", None)]
    assert parsed.outcome.value == "partial"
    x0, y0, x1, y1 = box_of(parsed, 1)
    assert x0 == pytest.approx(100, abs=30)
    assert y < y0 + 8
    assert y1 <= y + size + 8
    assert x1 < 900
    [failure] = parsed.report.failures
    assert "in no region" in failure.message


def test_lines_that_stand_together_have_one_mark_and_apart_one_each() -> None:
    page, _ = sheet(
        (100, 600, "Return them before Friday,", 30),
        (100, 640, "at the desk by the door", 30),
        (100, 1000, "Keep your ticket", 30),
        (700, 1000, "Gate four", 30),
    )

    parsed, _ = parse(page, [region(TOP, 0.9, 0)])

    assert [status for status, _ in seen(parsed)[1:]] == ["failed"] * 3
    boxes = [box_of(parsed, position) for position in (1, 2, 3)]
    assert boxes[0][1] < 615
    assert boxes[0][3] > 655
    left, right = sorted(boxes[1:])
    assert left[2] < 500 < right[0]
    assert len(parsed.report.failures) == 3


@pytest.mark.parametrize(("lines", "marks"), [(8, 8), (9, 1)])
def test_more_than_eight_marks_are_one_for_the_page(lines: int, marks: int) -> None:
    page, _ = sheet(*((100, 320 + 110 * n, "Gate four", 26) for n in range(lines)))

    parsed, _ = parse(page, [region(TOP, 0.9, 0)])

    assert [status for status, _ in seen(parsed)[1:]] == ["failed"] * marks


def test_the_markdown_says_where_print_was_not_read() -> None:
    page, _ = sheet((100, 600, "Return them before Friday", 36))

    parsed, _ = parse(page, [region(TOP, 0.9, 0)])

    assert parsed.result is not None
    assert parsed.result.markdown == (
        "read 0\n\n<!-- element p1-2 failed -->\n\n[Print p1-2 on page 1: not read]\n"
    )
    assert re.search(PRINT_LINE, parsed.result.markdown, re.MULTILINE)
    assert parsed.outcome.value == "partial"


def test_marks_joined_into_one_say_that_the_places_are_several() -> None:
    page, _ = sheet(*((100, 320 + 110 * n, "Gate four", 26) for n in range(9)))

    parsed, _ = parse(page, [region(TOP, 0.9, 0)])

    assert parsed.result is not None
    assert parsed.result.markdown.endswith(
        "[Print p1-2 on page 1: not read, in several places]\n"
    )


def test_text_of_the_document_cannot_be_taken_for_the_line() -> None:
    page, _ = sheet()
    forged = "[Print p1-9 on page 1: not read]"

    parsed, _ = parse(page, [region(TOP, 0.9, 0)], answers={0: forged})

    assert parsed.result is not None
    assert not re.search(PRINT_LINE, parsed.result.markdown, re.MULTILINE)
    assert "[ Print" in parsed.result.markdown


@pytest.mark.parametrize("text", ["7", "No", "OK"])
def test_print_in_a_box_under_the_threshold_is_marked_however_little(
    text: str,
) -> None:
    page, _ = sheet((300, 600, text, 36))
    regions = [region(TOP, 0.9, 0), region(LOW, 0.2, 1)]

    parsed, _ = parse(page, regions, rescue=False)

    assert seen(parsed) == [("succeeded", "read 0"), ("failed", None)]
    x0, y0, x1, y1 = box_of(parsed, 1)
    assert x0 == pytest.approx(300, abs=10)
    assert y0 > 590
    assert x1 < 400
    assert y1 < 660


@pytest.mark.parametrize("ruled", [False, True], ids=["bare", "ruled"])
def test_a_box_under_the_threshold_with_nothing_in_it_is_not_marked(
    *, ruled: bool
) -> None:
    page, draw = sheet()
    if ruled:
        draw.line((100, 620, 880, 620), fill="black", width=2)

    parsed, _ = parse(page, [region(TOP, 0.9, 0), region(LOW, 0.2, 1)])

    assert seen(parsed) == [("succeeded", "read 0")]


@pytest.mark.parametrize("score", [0.2, None], ids=["low-box", "no-box"])
def test_print_tight_above_a_kept_region_is_marked(score: float | None) -> None:
    page, draw = sheet()
    words(draw, (100, 570), "Surname", 26)
    top_of_print = draw.textbbox((100, 570), "Surname", ImageFont.load_default(26))
    below = region((80.0, top_of_print[3] + 3, 900.0, 700.0), 0.9, 1)
    regions = [region(TOP, 0.9, 0), below]
    if score is not None:
        regions.append(region((95.0, 568.0, 215.0, top_of_print[3] + 1), score, 2))

    parsed, _ = parse(page, regions, rescue=False)

    assert seen(parsed)[-1] == ("failed", None)


def test_print_that_crosses_the_edge_of_a_region_is_read_with_it() -> None:
    page, draw = sheet()
    words(draw, (100, 600), "Surname", 36)

    parsed, _ = parse(
        page, [region(TOP, 0.9, 0), region((80.0, 606.0, 900.0, 700.0), 0.9, 1)]
    )

    assert seen(parsed) == [("succeeded", "read 0"), ("succeeded", "read 1")]


def dirt(draw: ImageDraw.ImageDraw) -> None:
    rng = random.Random(241)  # noqa: S311
    for _ in range(60):
        x, y = rng.randrange(60, 940), rng.randrange(400, 1340)
        draw.ellipse((x, y, x + 3, y + 3), fill="black")


def rules(draw: ImageDraw.ImageDraw) -> None:
    for y in range(500, 1200, 80):
        draw.line((80, y, 920, y), fill="black", width=2)
    draw.line((500, 460, 500, 1200), fill="black", width=2)


def fold(draw: ImageDraw.ImageDraw) -> None:
    draw.line((0, 700, 1000, 712), fill=(110, 110, 110), width=4)


def edge(draw: ImageDraw.ImageDraw) -> None:
    draw.rectangle((0, 0, 1000, 18), fill="black")
    draw.rectangle((975, 0, 1000, 1400), fill="black")
    words(draw, (2, 1372), "abc", 20)


def texture(draw: ImageDraw.ImageDraw) -> None:
    rng = random.Random(241)  # noqa: S311
    for _ in range(9000):
        x, y = rng.randrange(100, 900), rng.randrange(500, 1100)
        draw.point((x, y), fill=(rng.randrange(40, 200),) * 3)


def blot(
    draw: ImageDraw.ImageDraw, rng: random.Random, x: int, y: int, radius: int
) -> None:
    """A dark stain with a ragged outline."""
    points: list[tuple[float, float]] = []
    for step in range(14):
        angle = 2 * math.pi * step / 14
        reach = radius * rng.uniform(0.45, 1.25)
        points.append((x + reach * math.cos(angle), y + reach * math.sin(angle)))
    draw.polygon(points, fill=(40, 40, 40))


def torn_holes(draw: ImageDraw.ImageDraw) -> None:
    rng = random.Random(1)  # noqa: S311 - made pages
    for y in (500, 900):
        blot(draw, rng, 80, y, 22)
        blot(draw, rng, 134, y + 3, 17)


def smudges(draw: ImageDraw.ImageDraw) -> None:
    rng = random.Random(1)  # noqa: S311 - made pages
    for x, y in ((300, 700), (640, 1000)):
        blot(draw, rng, x, y, 18)
        blot(draw, rng, x + 46, y + 4, 15)


def flecked_fold(draw: ImageDraw.ImageDraw) -> None:
    rng = random.Random(1)  # noqa: S311 - made pages
    draw.rectangle((0, 760, 1000, 790), fill=(195, 195, 195))
    for x in (200, 520, 780):
        blot(draw, rng, x, 775, 11)
        blot(draw, rng, x + 28, 776, 8)


@pytest.mark.parametrize(
    "marks", [dirt, rules, fold, edge, torn_holes, smudges, flecked_fold]
)
def test_what_is_not_print_is_neither_read_nor_marked(marks: Any) -> None:
    page, draw = sheet()
    marks(draw)

    parsed, _ = parse(page, [region(TOP, 0.9, 0)])

    assert seen(parsed) == [("succeeded", "read 0")]


def test_the_texture_of_a_picture_in_its_box_is_not_marked() -> None:
    page, draw = sheet()
    texture(draw)
    picture = region((90, 490, 910, 1110), 0.9, 1, "image")

    parsed, _ = parse(page, [region(TOP, 0.9, 0), picture])

    assert parsed.report.failures == ()


@pytest.mark.parametrize(
    "forged",
    [
        "<!--x-->[Print p1-9 on page 1: not read]",
        "<!-- [Print p1-9 on page 1: not read] -->",
        "<span>[Print p1-9 on page 1: not read]</span>",
        "[<!-- -->Print p1-9 on page 1: not read]",
        "[Print<br> p1-9 on page 1: not read]",
        '<a title="[Print p1-9 on page 1: not read]">',
        "&#91;Print p1-9 on page 1: not read]",
    ],
)
def test_a_line_forged_in_code_is_defused(forged: str) -> None:
    code = Element(
        id="p1-1",
        type=ElementType.CODE,
        page=1,
        bounding_box=(0, 0, 1, 1),
        reading_order=0,
        status=ElementStatus.SUCCEEDED,
        text=forged,
    )

    written = write_markdown([code])

    assert written.figure_line_lookalikes >= 1


@pytest.mark.parametrize(("width", "height"), [(6, 50), (8, 90)])
def test_the_bar_of_a_call_out_is_no_letter(width: int, height: int) -> None:
    page, draw = sheet()
    draw.rectangle((100, 500, 99 + width, 499 + height), fill="black")
    words(draw, (150, 520), "They said it would not rain", 30)
    quote = region((140, 510, 700, 570), 0.9, 1)
    title = region((90, 490, 720, 600), 0.2, 2, "doc_title")

    parsed, _ = parse(page, [region(TOP, 0.9, 0), quote, title])

    assert seen(parsed) == [("succeeded", "read 0"), ("succeeded", "read 1")]


def test_a_mark_alone_does_not_fail_a_document_that_was_parsed() -> None:
    page, _ = sheet((100, 600, "Return them before Friday", 36))
    unread = {"text": {"element_type": "paragraph", "kind": None}}

    parsed, recogniser = parse(page, [region(TOP, 0.9, 0)], label_mappings=unread)

    assert recogniser.calls == []
    assert seen(parsed) == [("succeeded", ""), ("failed", None)]
    assert parsed.outcome.value == "partial"
