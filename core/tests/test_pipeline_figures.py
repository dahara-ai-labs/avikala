"""The lines that say in the Markdown where a figure stands (#308).

Every document here is made up.
"""

import math
import re
from html.parser import HTMLParser
from io import BytesIO
from pathlib import Path

import pytest
from markdown_it import MarkdownIt
from PIL import Image, ImageDraw, ImageFont

from markdown_support import check_safe, comments
from pipeline_support import (
    ScriptedRecogniser,
    StandInLayout,
    pipeline_config,
)
from slm_ocr.pipeline.figure_lines import (
    END_OF_LETTERING,
    FIGURE_LINE,
    LETTERING_FOLLOWS,
    NOT_READ,
    READING_FAILED,
    SMALLEST_NAMED_IMAGE,
)
from slm_ocr.pipeline.layout import Region
from slm_ocr.pipeline.markdown import page_markdown, to_markdown, write_markdown
from slm_ocr.pipeline.parsing import Outcome, ParseOutcome, Pipeline
from slm_ocr.pipeline.recognition import (
    RecognisedText,
    Recognition,
    RecognitionKind,
    RegionRef,
)
from slm_ocr.result import (
    Element,
    ElementError,
    ElementStatus,
    ElementType,
    Result,
    TextFormat,
)

ROOT = Path(__file__).resolve().parents[2]

# A box that covers a quarter of the page, and one a tenth of the rule's limit.
LARGE = (0.1, 0.1, 0.6, 0.6)
SPECK = (0.1, 0.1, 0.11, 0.12)

_LINE = re.compile(FIGURE_LINE, re.MULTILINE)


def figure(
    text: str = "",
    *,
    label: str | None = "image",
    position: int = 1,
    page: int = 1,
    box: tuple[float, float, float, float] = LARGE,
) -> Element:
    return element(
        ElementType.FIGURE,
        text,
        label=label,
        position=position,
        page=page,
        box=box,
    )


def element(
    element_type: ElementType,
    text: str,
    *,
    label: str | None = None,
    position: int = 1,
    page: int = 1,
    box: tuple[float, float, float, float] = LARGE,
    text_format: TextFormat | None = None,
) -> Element:
    return Element(
        id=f"p{page}-{position}",
        type=element_type,
        layout_label=label,
        page=page,
        bounding_box=box,
        reading_order=1000 * page + position,
        status=ElementStatus.SUCCEEDED,
        text=text,
        text_format=text_format,
    )


def failed_figure(*, position: int = 1, label: str = "image") -> Element:
    return Element(
        id=f"p1-{position}",
        type=ElementType.FIGURE,
        layout_label=label,
        page=1,
        bounding_box=SPECK,
        reading_order=position,
        status=ElementStatus.FAILED,
        error=ElementError(message="the engine did not answer"),
    )


def lines(markdown: str) -> list[str]:
    """The figure lines of ``markdown``, as a program finds them."""
    return [found[0] for found in _LINE.finditer(markdown)]


# Where the lines stand, and what they say


@pytest.mark.parametrize(
    ("label", "kind"),
    [("image", "Figure"), ("chart", "Chart"), ("seal", "Seal"), (None, "Figure")],
)
def test_a_figure_with_no_lettering_is_named_with_its_kind_and_page(
    label: str | None, kind: str
) -> None:
    markdown = to_markdown([figure(label=label, position=2, page=3)])

    assert markdown == f"[{kind} p3-2 on page 3: content not read]\n"


@pytest.mark.parametrize(
    ("label", "kind"), [("image", "Figure"), ("chart", "Chart"), ("seal", "Seal")]
)
def test_lettering_stands_between_a_line_that_opens_it_and_one_that_ends_it(
    label: str, kind: str
) -> None:
    markdown = to_markdown([figure("Units shipped, 2031\n\nQ1", label=label)])

    assert markdown == (
        f"[{kind} p1-1 on page 1: content not read, "
        "the text that follows is its lettering]\n\n"
        "Units shipped, 2031\n\nQ1\n\n"
        f"[{kind} p1-1 on page 1: end of its lettering]\n"
    )


def test_each_figure_is_named_once_in_its_place_in_the_reading_order() -> None:
    elements = [
        element(ElementType.PARAGRAPH, "Before.", position=1),
        figure(label="chart", position=2),
        element(ElementType.CAPTION, "Figure 1. Units shipped.", position=3),
        figure("HARBOUR TRUST", label="seal", position=4),
        element(ElementType.PARAGRAPH, "Between.", position=5),
        figure(position=6),
        element(ElementType.PARAGRAPH, "After.", position=7),
    ]

    assert to_markdown(reversed(elements)).split("\n\n") == [
        "Before.",
        "[Chart p1-2 on page 1: content not read]",
        "Figure 1. Units shipped.",
        "[Seal p1-4 on page 1: content not read, the text that follows is its "
        "lettering]",
        "HARBOUR TRUST",
        "[Seal p1-4 on page 1: end of its lettering]",
        "Between.",
        "[Figure p1-6 on page 1: content not read]",
        "After.\n",
    ]


def test_the_markdown_of_one_page_names_that_page_s_figures() -> None:
    elements = [figure(page=1), figure(label="seal", page=2)]

    assert page_markdown(elements, 2) == "[Seal p2-1 on page 2: content not read]\n"


@pytest.mark.parametrize("label", ["image", "chart", "seal"])
def test_a_figure_that_failed_has_one_mark_which_says_so(label: str) -> None:
    kind = {"image": "Figure", "chart": "Chart", "seal": "Seal"}[label]

    markdown = to_markdown([failed_figure(label=label)])

    assert markdown == (
        "<!-- element p1-1 failed -->\n"
        f"[{kind} p1-1 on page 1: content not read, reading it failed]\n"
    )
    assert comments(markdown) == ["<!-- element p1-1 failed -->"]


def test_a_picture_that_is_page_furniture_is_not_named() -> None:
    header = element(ElementType.PAGE_HEADER, "", label="header_image")
    aside = figure(label="aside_text", position=2)

    assert to_markdown([header, aside]) == ""


def test_lettering_that_is_only_space_is_none() -> None:
    assert to_markdown([figure(" \n")]) == "[Figure p1-1 on page 1: content not read]\n"


def test_text_inside_a_picture_that_was_not_read_is_kept() -> None:
    # What a profile that leaves pictures unread gives once the regions inside
    # them are elements of their own.
    inside = element(
        ElementType.PARAGRAPH, "A sign on the quay.", position=2, box=SPECK
    )

    assert to_markdown([figure(), inside]) == (
        "[Figure p1-1 on page 1: content not read]\n\nA sign on the quay.\n"
    )


# Small decorations


def _square(share: float) -> tuple[float, float, float, float]:
    side = share**0.5
    return (0.0, 0.0, side, side)


def test_a_small_image_with_no_lettering_is_counted_and_not_named() -> None:
    written = write_markdown(
        [
            figure(box=_square(SMALLEST_NAMED_IMAGE * 0.9)),
            figure(box=_square(SMALLEST_NAMED_IMAGE * 1.1), position=2),
        ]
    )

    assert written.markdown == "[Figure p1-2 on page 1: content not read]\n"
    assert written.figures_not_named == 1


@pytest.mark.parametrize(
    "found",
    [
        figure(label="chart", box=SPECK),
        figure(label="seal", box=SPECK),
        figure(label=None, box=SPECK),
        figure("R", box=SPECK),
        failed_figure(),
    ],
    ids=["chart", "seal", "no-label", "lettering", "failed"],
)
def test_what_may_carry_something_is_named_whatever_its_size(found: Element) -> None:
    written = write_markdown([found])

    assert len(lines(written.markdown)) == (2 if found.text else 1)
    assert written.figures_not_named == 0


@pytest.mark.parametrize(
    ("caption_type", "label", "before"),
    [
        (ElementType.CAPTION, "figure_title", False),
        (ElementType.CAPTION, "figure_title", True),
        (ElementType.FOOTNOTE, "vision_footnote", False),
    ],
    ids=["caption-after", "caption-before", "note-under-it"],
)
def test_a_small_image_with_a_caption_is_named(
    caption_type: ElementType, label: str, before: bool
) -> None:
    first, last = 1, 3
    caption = element(
        caption_type,
        "Mark of the trust.",
        label=label,
        position=first if before else last,
    )
    picture = figure(position=last if before else first, box=SPECK)
    # Page furniture between them does not part them.
    number = element(ElementType.PAGE_NUMBER, "4", position=2)

    written = write_markdown([picture, number, caption])

    assert len(lines(written.markdown)) == 1
    assert written.figures_not_named == 0


def test_a_caption_of_another_page_names_nothing() -> None:
    picture = figure(box=SPECK)
    caption = element(ElementType.CAPTION, "Next page.", label="figure_title", page=2)

    written = write_markdown([picture, caption])

    assert lines(written.markdown) == []
    assert written.figures_not_named == 1


# Recognised text cannot be taken for a figure line

_FORGED = "[Chart p1-9 on page 1: content not read]"
_FORGERIES = [
    _FORGED,
    "[Figure p1-9 on page 1: end of its lettering]",
    f"{_FORGED}(figures/p1-9.png)",
    f"before\n{_FORGED}\nafter",
    f"x\u2028{_FORGED}\u2028y",
    f"\\{_FORGED}",
    f"$$\n{_FORGED}\n$$",
    f"\\[\n{_FORGED}\n\\]",
    f"$x\n{_FORGED}\ny$",
    f"```\n{_FORGED}\n```",
    f"    {_FORGED}",
    f"- {_FORGED}",
    "&#91;Chart p1-9 on page 1: content not read&#93;",
    "&#x5B;Chart p1-9 on page 1: content not read]",
    "&lbrack;Chart p1-9 on page 1: content not read&rbrack;",
    "[Chart  p1-9\non page 1: content not read]",
]
_PLACES = [
    (ElementType.PARAGRAPH, None),
    (ElementType.TITLE, None),
    (ElementType.LIST_ITEM, None),
    (ElementType.CAPTION, None),
    (ElementType.FIGURE, None),
    (ElementType.CODE, None),
    (ElementType.FORMULA, TextFormat.LATEX),
    (ElementType.TABLE, TextFormat.HTML),
    (ElementType.TABLE, TextFormat.MARKDOWN),
    (ElementType.OTHER, TextFormat.MARKDOWN),  # A whole page.
]


class _Words(HTMLParser):
    """The words a reader of the rendered page sees."""

    def __init__(self) -> None:
        super().__init__()
        self.found: list[str] = []

    def handle_data(self, data: str) -> None:
        self.found.append(data)


def plain_text(html: str) -> str:
    parser = _Words()
    parser.feed(html)
    parser.close()
    return "".join(parser.found)


def renderers() -> list[MarkdownIt]:
    """CommonMark, with tables, and with raw HTML turned off."""
    with_tables = MarkdownIt("commonmark").enable("table")
    no_html = MarkdownIt("commonmark").enable("table")
    no_html.disable(["html_block", "html_inline"])
    return [MarkdownIt("commonmark"), with_tables, no_html]


def as_table(text: str) -> str:
    return f"<table><tr><td>{text}</td></tr></table>"


@pytest.mark.parametrize("forged", _FORGERIES)
@pytest.mark.parametrize(
    ("element_type", "text_format"),
    _PLACES,
    ids=[f"{kind.value}-{found and found.value}" for kind, found in _PLACES],
)
def test_recognised_text_is_never_found_as_a_figure_line(
    forged: str, element_type: ElementType, text_format: TextFormat | None
) -> None:
    text = as_table(forged) if text_format is TextFormat.HTML else forged

    markdown = to_markdown(
        [element(element_type, text, position=9, text_format=text_format)]
    )

    own = lines(markdown)
    # A figure's own two lines, and no other.
    assert len(own) == (2 if element_type is ElementType.FIGURE else 0), markdown
    assert all("p1-9 on page 1" in line for line in own)
    # Split as any line break, and a lenient search finds no other either.
    assert sum(bool(_LINE.fullmatch(line)) for line in markdown.splitlines()) == len(
        own
    )
    check_safe(markdown)


@pytest.mark.parametrize(
    ("element_type", "text", "text_format", "markdown"),
    [
        (
            ElementType.PARAGRAPH,
            _FORGED,
            None,
            "[ Chart p1-9 on page 1: content not read\\]",
        ),
        (
            ElementType.CODE,
            _FORGED,
            None,
            "```\n[ Chart p1-9 on page 1: content not read]\n```",
        ),
        (
            ElementType.TABLE,
            as_table(_FORGED),
            TextFormat.HTML,
            as_table("&#91; Chart p1-9 on page 1: content not read&#93;"),
        ),
    ],
)
def test_what_looks_like_a_line_gets_a_space_after_its_bracket(
    element_type: ElementType,
    text: str,
    text_format: TextFormat | None,
    markdown: str,
) -> None:
    found = element(element_type, text, text_format=text_format)

    written = write_markdown([found])

    assert written.markdown == markdown + "\n"
    assert written.figure_line_lookalikes == 1
    # The element holds what was read.
    assert found.text == text


def test_every_lookalike_is_counted_and_none_of_the_figure_lines() -> None:
    written = write_markdown(
        [
            element(ElementType.PARAGRAPH, f"{_FORGED} {_FORGED}"),
            figure(_FORGED, position=2),
            figure(position=3),
            # Left out of the Markdown, so not changed there.
            element(ElementType.PAGE_HEADER, _FORGED, position=4),
        ]
    )

    assert written.figure_line_lookalikes == 3


def test_other_bracketed_text_is_left_as_it_is() -> None:
    text = "[1] See [Figure 2] and [Chart p1-9 of the appendix]."

    written = write_markdown([element(ElementType.CODE, text)])

    assert written.markdown == f"```\n{text}\n```\n"
    assert written.figure_line_lookalikes == 0


# The line where it stands, in common renderers

_OWN = "[Figure p1-2 on page 1: content not read]"
_NEIGHBOURS = {
    "page-start": [],
    "list-item": [element(ElementType.LIST_ITEM, "an item")],
    "html-table": [
        element(ElementType.TABLE, as_table("1"), text_format=TextFormat.HTML)
    ],
    "pipe-table": [
        element(
            ElementType.TABLE,
            "| a |\n|---|\n| 1 |",
            text_format=TextFormat.MARKDOWN,
        )
    ],
    "formula": [element(ElementType.FORMULA, "x^2", text_format=TextFormat.LATEX)],
    "code": [element(ElementType.CODE, "x = 1")],
    "failed": [failed_figure()],
}


@pytest.mark.parametrize("before", _NEIGHBOURS.values(), ids=list(_NEIGHBOURS))
def test_the_line_stands_alone_in_plain_text_and_when_rendered(
    before: list[Element],
) -> None:
    after = element(ElementType.LIST_ITEM, "another item", position=3)
    markdown = to_markdown([*before, figure(position=2), after])

    assert _OWN in markdown.split("\n")
    for renderer in renderers():
        rendered = renderer.render(markdown)
        # A paragraph of its own: not part of a list item, a table or code.
        assert f"<p>{_OWN}</p>\n" in rendered, rendered
        assert _OWN in plain_text(rendered).split("\n")
        outside = re.sub(r"(?s)<(ul|table|pre)\b.*?</\1>", "", rendered)
        assert f"<p>{_OWN}</p>" in outside, rendered


def test_recognised_text_cannot_make_the_line_a_link() -> None:
    # A reference definition of the line's words.
    definition = element(
        ElementType.PARAGRAPH, f"{_OWN}: https://example.test", position=3
    )
    code = element(ElementType.CODE, f"{_OWN}: https://example.test", position=4)

    check_safe(to_markdown([figure(position=2), definition, code]))


def test_the_line_with_a_path_of_ours_is_a_link_of_the_same_words() -> None:
    linked = f"{_OWN}(figures/p1-2.png)"

    assert _LINE.fullmatch(linked)
    for renderer in renderers():
        rendered = renderer.render(linked)
        assert rendered == (
            '<p><a href="figures/p1-2.png">'
            "Figure p1-2 on page 1: content not read</a></p>\n"
        )
        assert plain_text(rendered) == "Figure p1-2 on page 1: content not read\n"


# The form itself


def test_the_pattern_finds_each_state_and_gives_its_parts() -> None:
    for state in (NOT_READ, LETTERING_FOLLOWS, READING_FAILED, END_OF_LETTERING):
        found = _LINE.fullmatch(f"[Seal p12-3 on page 12: {state}]")

        assert found is not None, state
        assert found.group(1, 2, 3, 4) == ("Seal", "p12-3", "12", state)
    assert not _LINE.fullmatch(f"[Seal p12-3 on page 2: {NOT_READ}]")


def test_the_documentation_quotes_the_pattern() -> None:
    documented = (ROOT / "docs" / "pipeline.md").read_text(encoding="utf-8")

    assert f"\n{FIGURE_LINE}\n" in documented


@pytest.mark.parametrize(
    "case",
    sorted(path.parent.name for path in ROOT.glob("core/tests/golden/*/case.json")),
)
def test_a_saved_result_gives_its_markdown_again_byte_for_byte(case: str) -> None:
    saved = (ROOT / "core/tests/golden" / case / "expected.json").read_text("utf-8")

    result = Result.model_validate_json(saved)

    assert to_markdown(result.elements).encode() == result.markdown.encode()


# Through the pipeline, on documents of our own


def png(image: Image.Image) -> bytes:
    out = BytesIO()
    image.save(out, format="PNG")
    return out.getvalue()


@pytest.mark.anyio
async def test_the_report_counts_the_decorations_and_the_lookalikes() -> None:
    page = Image.new("RGB", (600, 600), "white")
    regions = [
        Region(label="text", box=(40, 40, 560, 140), score=0.9, order=0),
        Region(label="image", box=(40, 200, 60, 220), score=0.9, order=1),
        Region(label="image", box=(100, 300, 500, 500), score=0.9, order=2),
    ]
    answers = {
        RegionRef(1, order): RecognisedText(text=text, attempts=1)
        for order, text in enumerate((_FORGED, "", ""))
    }
    pipeline = Pipeline(
        pipeline_config(),
        layout=StandInLayout({1: regions}),
        recogniser=ScriptedRecogniser(answers),
    )

    async with pipeline:
        outcome = await pipeline.parse(png(page))

    assert outcome.outcome is Outcome.SUCCEEDED
    assert outcome.result is not None
    assert outcome.report.figures_not_named == 1
    assert outcome.report.figure_line_lookalikes == 1
    assert lines(outcome.result.markdown) == [
        "[Figure p1-3 on page 1: content not read]"
    ]
    # The element holds what was read, without the space.
    assert outcome.result.elements[0].text == _FORGED
    saved = Result.model_validate_json(outcome.result.model_dump_json())
    assert to_markdown(saved.elements).encode() == saved.markdown.encode()


def _print(draw: ImageDraw.ImageDraw, at: tuple[int, int], words: str) -> None:
    draw.text(at, words, font=ImageFont.load_default(size=30), fill="black")


def page_of_figures() -> bytes:
    """A made A4 page at 200 DPI: a chart, a photograph and a seal between
    paragraphs."""
    page = Image.new("RGB", (1654, 2339), "white")
    draw = ImageDraw.Draw(page)
    for top in (120, 1000, 1750):
        for row in range(4):
            _print(
                draw,
                (150, top + row * 45),
                "The harbour trust measures the river each spring and autumn.",
            )
    # A chart, with its labels.
    draw.line((200, 450, 200, 850), fill="black", width=3)
    draw.line((200, 850, 800, 850), fill="black", width=3)
    for bar, value in enumerate((40, 70, 55, 90, 65)):
        left = 240 + bar * 108
        draw.rectangle((left, 850 - value * 4, left + 68, 850), fill=(60, 120, 180))
        _print(draw, (left, 860), f"Q{bar + 1}")
    _print(draw, (300, 400), "Units shipped, 2031")
    # A photograph: a sky, a sun and hills, with a camera's grain.
    photograph = Image.new("RGB", (700, 500))
    scene = ImageDraw.Draw(photograph)
    for row in range(500):
        scene.line((0, row, 700, row), fill=(120 + row // 7, 170 + row // 10, 230))
    scene.ellipse((490, 50, 590, 150), fill=(250, 220, 90))
    hills = [(0, 500), (0, 330), (180, 250), (380, 380), (560, 280), (700, 340)]
    scene.polygon([*hills, (700, 500)], fill=(60, 100, 70))
    grain = Image.effect_noise((700, 500), 18).convert("RGB")
    page.paste(Image.blend(photograph, grain, 0.18), (150, 1200))
    # A seal, with its ring of words. Near the foot of a page it is taken for a
    # picture of the footer.
    red = (160, 30, 40)
    draw.ellipse((1180, 1390, 1300, 1510), outline=red, width=4)
    draw.ellipse((1199, 1409, 1281, 1491), outline=red, width=2)
    words = "HARBOUR TRUST OF MERIDEW * "
    small = ImageFont.load_default(size=11)
    for place, letter in enumerate(words):
        angle = 2 * math.pi * place / len(words) - math.pi / 2
        at = (1240 + 50 * math.cos(angle), 1450 + 50 * math.sin(angle))
        draw.text(at, letter, font=small, fill=red, anchor="mm")
    seal = ImageFont.load_default(size=18)
    draw.text((1240, 1450), "SEAL", font=seal, fill=red, anchor="mm")
    return png(page)


class _Lettering(ScriptedRecogniser):
    """Reads ``lettering`` in every figure, and words everywhere else."""

    def __init__(self, lettering: str) -> None:
        super().__init__({})
        self._lettering = lettering

    async def recognise(
        self,
        payload: bytes,
        *,
        kind: RecognitionKind,
        element_type: ElementType,
        ref: RegionRef,
    ) -> Recognition:
        figure = element_type is ElementType.FIGURE
        return RecognisedText(text=self._lettering if figure else "Words.", attempts=1)


@pytest.mark.anyio
@pytest.mark.parametrize("lettering", ["", "LETTERING"])
async def test_a_made_page_s_chart_photograph_and_seal_are_each_named_once(
    layout_weights: Path, lettering: str
) -> None:
    async with Pipeline(pipeline_config(), recogniser=_Lettering(lettering)) as made:
        outcome: ParseOutcome = await made.parse(page_of_figures())

    assert outcome.result is not None
    figures = [
        found for found in outcome.result.elements if found.type is ElementType.FIGURE
    ]
    assert [found.layout_label for found in figures] == ["chart", "image", "seal"]
    states = [LETTERING_FOLLOWS, END_OF_LETTERING] if lettering else [NOT_READ]
    assert lines(outcome.result.markdown) == [
        f"[{kind} {found.id} on page 1: {state}]"
        for kind, found in zip(("Chart", "Figure", "Seal"), figures, strict=True)
        for state in states
    ]
    assert outcome.report.figures_not_named == 0


def page_of_small_things() -> bytes:
    """A made A4 page at 200 DPI: a divider of three small diamonds, a photograph
    of 20 by 15 mm and a seal 15 mm across."""
    page = Image.new("RGB", (1654, 2339), "white")
    draw = ImageDraw.Draw(page)
    _print(draw, (150, 120), "Notice to members")
    for row in range(8):
        _print(
            draw,
            (150, 250 + row * 45),
            "The harbour trust measures the river each spring and autumn.",
        )
    for place in range(3):
        left = 780 + place * 50
        draw.polygon(
            [(left, 720), (left + 20, 700), (left + 40, 720), (left + 20, 740)],
            fill=(120, 120, 120),
        )
    for row in range(8):
        _print(
            draw,
            (150, 820 + row * 45),
            "The harbour trust measures the river each spring and autumn.",
        )
    photograph = Image.new("RGB", (160, 120), (120, 170, 230))
    scene = ImageDraw.Draw(photograph)
    hills = [(0, 120), (40, 55), (85, 90), (130, 45), (160, 120)]
    scene.polygon(hills, fill=(60, 100, 70))
    scene.ellipse((110, 12, 138, 40), fill=(250, 220, 90))
    page.paste(photograph, (150, 1350))
    red = (160, 30, 40)
    draw.ellipse((1180, 1390, 1300, 1510), outline=red, width=4)
    draw.ellipse((1199, 1409, 1281, 1491), outline=red, width=2)
    seal = ImageFont.load_default(size=18)
    draw.text((1240, 1450), "SEAL", font=seal, fill=red, anchor="mm")
    # Words under them, so that they do not read as pictures of the footer.
    for row in range(12):
        _print(
            draw,
            (150, 1600 + row * 45),
            "The harbour trust measures the river each spring and autumn.",
        )
    return png(page)


@pytest.mark.anyio
async def test_a_made_divider_is_left_out_and_a_small_photograph_and_seal_are_not(
    layout_weights: Path,
) -> None:
    async with Pipeline(pipeline_config(), recogniser=_Lettering("")) as made:
        outcome = await made.parse(page_of_small_things())

    assert outcome.result is not None
    shares = {
        found.id: (found.bounding_box[2] - found.bounding_box[0])
        * (found.bounding_box[3] - found.bounding_box[1])
        for found in outcome.result.elements
        if found.type is ElementType.FIGURE and found.layout_label != "footer_image"
    }
    print({name: f"{share:.3%}" for name, share in shares.items()})
    below = [name for name, share in shares.items() if share < SMALLEST_NAMED_IMAGE]
    assert len(shares) == 3
    assert len(below) == 1
    assert len(lines(outcome.result.markdown)) == 2
    assert outcome.report.figures_not_named == 1
