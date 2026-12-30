"""The lines that say in the Markdown where a figure stands (#308).

Every document here is made up.
"""

import json
import math
import random
import re
import sys
import time
import unicodedata
from collections.abc import Iterable, Sequence
from html.parser import HTMLParser
from io import BytesIO
from pathlib import Path
from typing import Any

import httpx
import pytest
from markdown_it import MarkdownIt
from PIL import Image, ImageDraw, ImageFont

from avikala.pipeline._table_html import MAX_REFERENCE_DIGITS, reduce_table_html
from avikala.pipeline.figure_lines import (
    END_OF_LETTERING,
    FIGURE_LINE,
    FURNITURE_LETTERING_ELSEWHERE,
    FURNITURE_NOT_READ,
    FURNITURE_READING_FAILED,
    LEFT_OUT,
    LETTERING_FOLLOWS,
    NOT_READ,
    PRINT_LINE,
    READING_FAILED,
)
from avikala.pipeline.layout import LabelMapping, LayoutConfig, Region
from avikala.pipeline.markdown import (
    Written,
    page_markdown,
    to_markdown,
    write_markdown,
)
from avikala.pipeline.parsing import Outcome, ParseOutcome, Pipeline
from avikala.pipeline.profiles import load_profile
from avikala.pipeline.recognition import (
    RecognisedText,
    Recognition,
    RecognitionKind,
    RegionRef,
)
from avikala.pipeline.table_grid import read_table
from avikala.result import (
    Element,
    ElementError,
    ElementStatus,
    ElementType,
    Result,
    TextFormat,
)
from markdown_support import check_safe, comments
from pipeline_support import (
    ScriptedRecogniser,
    StandInLayout,
    completion,
    pipeline_config,
)

ROOT = Path(__file__).resolve().parents[2]

# A box that covers a quarter of the page, and one of a bullet's size.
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


def test_side_text_that_is_a_figure_is_page_furniture_and_not_named() -> None:
    assert to_markdown([figure(label="aside_text")]) == ""


def furniture() -> list[Element]:
    """A logo in the header, a seal with its lettering in the footer, the words
    of both, and a picture of the footer that could not be read."""
    return [
        element(ElementType.PAGE_HEADER, "", label="header_image"),
        element(ElementType.PAGE_HEADER, "Quarterly", label="header", position=2),
        element(
            ElementType.PAGE_FOOTER,
            "APPROVED 2026",
            label="footer_image",
            position=3,
        ),
        element(ElementType.PAGE_FOOTER, "Page 1", label="footer", position=4),
        failed_figure(position=5, label="footer_image").model_copy(
            update={"type": ElementType.PAGE_FOOTER, "reading_order": 1005}
        ),
    ]


def test_a_picture_of_a_header_or_footer_has_a_line_and_none_of_its_words() -> None:
    assert to_markdown(furniture()).split("\n\n") == [
        "[Figure p1-1 on page 1: content not read, in the header or footer]",
        "Quarterly",
        "[Figure p1-3 on page 1: content not read, in the header or footer, its "
        "lettering is in the result, not here]",
        "Page 1",
        "<!-- element p1-5 failed -->\n"
        "[Figure p1-5 on page 1: content not read, in the header or footer, "
        "reading it failed]\n",
    ]


def test_the_lettering_of_a_header_s_picture_is_no_look_alike_to_count() -> None:
    logo = element(ElementType.PAGE_HEADER, _FORGED, label="header_image")

    written = write_markdown([logo])

    assert written.figure_line_lookalikes == 0
    assert "Chart" not in written.markdown


@pytest.mark.anyio
async def test_a_parse_writes_the_markdown_once(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    written: list[int] = []

    def counted(elements: Iterable[Element], **said: Any) -> Written:
        written.append(1)
        return write_markdown(elements, **said)

    monkeypatch.setattr("avikala.pipeline.assembly.write_markdown", counted)
    pipeline = Pipeline(
        pipeline_config(),
        layout=StandInLayout(
            {1: [Region(label="image", box=(0, 0, 9, 9), score=1, order=0)]}
        ),
        recogniser=ScriptedRecogniser(
            {RegionRef(1, 0): RecognisedText(text=_FORGED, attempts=1)}
        ),
    )

    async with pipeline:
        outcome = await pipeline.parse(png(Image.new("RGB", (60, 60), "white")))

    assert outcome.report.figure_line_lookalikes == 1
    assert written == [1]


def test_a_figure_is_named_however_small_it_is() -> None:
    # A picture the recogniser was not sent may hold print at any size, and a
    # result does not say whether it was sent.
    assert to_markdown([figure(box=SPECK)]) == (
        "[Figure p1-1 on page 1: content not read]\n"
    )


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
    # Character references in their other forms, with leading zeros and,
    # as HTML reads them, without the semicolon.
    "&#091;Chart p1-9 on page 1: content not read]",
    "&#0000091;Chart p1-9 on page 1: content not read]",
    "&#x005b;Chart p1-9 on page 1: content not read]",
    "&lsqb;Chart p1-9 on page 1: content not read]",
    "&#91Chart p1-9 on page 1: content not read]",
    "[&#67;hart p1-9 on page 1: content not read]",
    "[Chart&#32;p1-9 on page 1: content not read]",
    "[Chart p1&#45;9 on page 1: content not read]",
    "[Chart p&#x31;-9 on page 1: content not read]",
    "[Chart p1-9&nbsp;on page 1: content not read]",
    # Marks that a renderer takes away.
    "[*Chart* p1-9 on page 1: content not read]",
    "[**Chart** p1-9 on page 1: content not read]",
    "[_Chart_ p1-9 on page 1: content not read]",
    "[`Chart` p1-9 on page 1: content not read]",
    "[~~Chart~~ p1-9 on page 1: content not read]",
    "[Chart p1\\-9 on page 1: content not read]",
    "[Chart p1-9 on page 1\\: content not read]",
    # Spaces and characters that look like the plain ones, or like nothing.
    "[Chart\u00a0p1-9 on\u3000page\u20091: content not read]",
    "[Chart\tp1-9 on\t\tpage 1: content not read]",
    "[\u200bChart p1\u00ad-9 on pa\u2060ge 1: content not read]",
    "\uff3bChart p1-9 on page 1: content not read\uff3d",
    "[\uff23hart \uff501-\uff19 on page \uff11: content not read]",
    "[Chart p1\u20119 on page 1: content not read]",
    # What looks like a comment or a tag is shown as written in code.
    f"<!--\n{_FORGED}\n-->",
    f"if (a<b) {{\n{_FORGED}\n}} p->q",
    f"<a\n{_FORGED}\n>",
    f'<div title="\n{_FORGED}\n">',
    f'<td colspan="\n{_FORGED}\n">',
    "<!--\n\uff3bChart p1-9 on page 1: content not read\uff3d\n-->",
    "\\[Chart p1-9 on page 1: content not read\\]",
    # Any number of leading zeros hides nothing.
    "&#" + "0" * 700 + "91;Chart p1-9 on page 1: content not read]",
    "&#x" + "0" * 700 + "5B;Chart p1-9 on page 1: content not read]",
    "&#" + "0" * 700 + "91Chart p1-9 on page 1: content not read]",
    "[Chart&#" + "0" * 700 + "32;p1-9 on page 1: content not read]",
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


# What a reader could take for a figure's line, in text that was rendered.
_SHOWN = re.compile(r"\[(Figure|Chart|Seal) p[0-9]+-[0-9]+ on page [0-9]+")


def as_read(text: str) -> str:
    """``text`` as a person reads it: the look-alike characters made plain, what
    has no width gone and every run of space made one."""
    plain = unicodedata.normalize("NFKC", text).replace("\u2010", "-")
    seen = "".join(one for one in plain if unicodedata.category(one) != "Cf")
    return re.sub(r"\s+", " ", seen)


def shown_lines(markdown: str) -> list[int]:
    """How many figure lines each renderer, and then plain text, shows."""
    return [
        len(_SHOWN.findall(as_read(plain_text(renderer.render(markdown)))))
        for renderer in renderers()
    ]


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
    # Nor when it is rendered, or turned into plain text.
    assert max(shown_lines(markdown)) <= len(own), markdown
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
            element(ElementType.PAGE_NUMBER, _FORGED, position=4),
        ]
    )

    assert written.figure_line_lookalikes == 3


def forgery(rng: random.Random) -> str:
    """A figure line written in a way of its own, at random."""
    line = "[Chart p1-9 on page 1: content not read]"
    written: list[str] = []
    for one in line:
        pick = rng.random()
        if pick < 0.05:
            written.append(f"&#{ord(one):0{rng.choice([1, 3, 6])}};")
        elif pick < 0.08:
            written.append(f"&#{rng.choice('xX')}{ord(one):0{rng.choice([1, 4])}x};")
        elif one == " " and pick < 0.4:
            spaces = ["  ", "\u00a0", "\u3000", "\u2009", "\t", "\n", "&#32;", "&nbsp;"]
            written.append(rng.choice(spaces))
        elif not one.isalnum() and one != " " and pick < 0.2:
            written.append("\\" + one)
        elif one != " " and pick < 0.12:
            written.append(chr(ord(one) + 0xFEE0))  # Its full-width form.
        elif pick < 0.16:
            written.append(one + rng.choice(["\u200b", "\u00ad", "\u2060", "\ufeff"]))
        else:
            written.append(one)
    text = "".join(written)
    for word in ("Chart", "p1-9", "on", "page", "content not", "read"):
        if rng.random() < 0.15:
            mark = rng.choice(["*", "**", "_", "`", "~~"])
            text = text.replace(word, f"{mark}{word}{mark}", 1)
    return text


def test_no_forgery_made_at_random_is_shown_as_a_figure_line() -> None:
    rng = random.Random(308)  # noqa: S311 - repeatable, not a secret
    would_have_been = 0
    for number in range(600):
        forged = forgery(rng)
        element_type, text_format = _PLACES[number % len(_PLACES)]
        text = as_table(forged) if text_format is TextFormat.HTML else forged
        found = element(element_type, text, position=9, text_format=text_format)
        own = 2 if element_type is ElementType.FIGURE else 0

        markdown = to_markdown([found])

        assert max(shown_lines(markdown)) <= own, (forged, markdown)
        would_have_been += max(shown_lines(forged)) > 0
    # The forgeries are worth something: many would be read as a line as written.
    assert would_have_been > 200


def test_a_bracket_in_one_cell_and_its_words_in_the_next_are_no_line() -> None:
    table = (
        "<table><tr><td>[</td><td>Chart p1-9 on page 1: content not read]</td></tr>"
        "</table>"
    )

    markdown = to_markdown(
        [element(ElementType.TABLE, table, text_format=TextFormat.HTML)]
    )

    # Text taken out of the tags, with nothing put between the cells.
    assert max(shown_lines(markdown)) == 0, markdown


# What recognised text can be made of, for the lines to be looked for in.
_FORGED_PRINT = "[Print p1-9 on page 1: not read]"

_FRAGMENTS = [
    "<!--",
    "-->",
    "<",
    ">",
    "if (a<b) {",
    "} p->q",
    '<div title="',
    '">',
    "<a ",
    "</td>",
    '<td colspan="',
    "```",
    "~~~",
    "$$",
    "$",
    "\\[",
    "\\]",
    "\n",
    "\n",
    "\n",
    "\n\n",
    " ",
    "x",
    "|",
    "- ",
    "> ",
    "# ",
    "    ",
    "&lt;",
    "&#91;",
    "[",
    "]",
    "`",
    "\\",
]


def _random_text(rng: random.Random) -> str:
    parts: list[str] = []
    for _ in range(rng.randrange(1, 12)):
        pick = rng.random()
        if pick < 0.25:
            parts.append(rng.choice([_FORGED, _FORGED_PRINT, *_FORGERIES]))
        elif pick < 0.32:
            parts.append(forgery(rng))
        else:
            parts.append(rng.choice(_FRAGMENTS))
    return "".join(parts)


def _random_document(texts: Sequence[str], order: Sequence[int]) -> list[Element]:
    """An element of every kind, each with one of ``texts``, among two figures,
    one with lettering, and a picture of the footer, in ``order``."""
    kinds: list[tuple[ElementType, TextFormat | None, str | None]] = [
        (ElementType.PARAGRAPH, None, None),
        (ElementType.CODE, None, None),
        (ElementType.TABLE, TextFormat.HTML, None),
        (ElementType.TABLE, TextFormat.MARKDOWN, None),
        (ElementType.FORMULA, TextFormat.LATEX, None),
        (ElementType.FIGURE, None, "chart"),
        (ElementType.CAPTION, None, None),
        (ElementType.OTHER, TextFormat.MARKDOWN, None),  # A whole page.
        (ElementType.TITLE, None, None),
        (ElementType.LIST_ITEM, None, None),
        (ElementType.PAGE_FOOTER, None, "footer_image"),
    ]
    elements = [figure(position=len(kinds) + 1)]
    for position, ((kind, text_format, label), text) in enumerate(
        zip(kinds, texts, strict=True), start=1
    ):
        if text_format is TextFormat.HTML:
            text = as_table(text)
        elif kind is ElementType.TABLE:
            text = f"| a |\n|---|\n| {text} |"
        elements.append(
            element(kind, text, label=label, position=position, text_format=text_format)
        )
    return [
        elements[place].model_copy(update={"reading_order": number})
        for number, place in enumerate(order)
    ]


def test_the_pattern_finds_the_lines_that_were_written_and_no_others() -> None:
    rng = random.Random(313)  # noqa: S311 - repeatable, not a secret
    # The mark of print that no region covers, whose line has its own pattern.
    mark = element(ElementType.OTHER, "", position=13).model_copy(
        update={
            "status": ElementStatus.FAILED,
            "text": None,
            "error": ElementError(message=LEFT_OUT),
        }
    )
    marked = re.compile(PRINT_LINE, re.MULTILINE)
    for _ in range(1500):
        # None empty: a figure with no lettering has another line.
        texts = [
            text if text.strip() else "x"
            for text in (_random_text(rng) for _ in range(11))
        ]
        order = rng.sample(range(12), 12)

        written = to_markdown([*_random_document(texts, order), mark])

        # The same document with nothing in it that could be taken for a line.
        own = lines(to_markdown(_random_document(["x"] * 11, order)))
        assert len(own) == 4
        assert [found[0] for found in marked.finditer(written)] == [
            "[Print p1-13 on page 1: not read]"
        ], (texts, written)
        assert lines(written) == own, (texts, written)
        # And split at every line break a program may know.
        split = [one for one in written.splitlines() if _LINE.fullmatch(one)]
        assert split == own, (texts, written)


@pytest.mark.parametrize("label", ["header_image", "footer_image"])
def test_a_header_picture_s_label_mapped_to_the_body_keeps_its_words(
    label: str,
) -> None:
    mapped = element(ElementType.PARAGRAPH, "Said in the body.", label=label)

    assert to_markdown([mapped]) == "Said in the body.\n"


def test_an_unclosed_comment_many_times_over_is_read_quickly() -> None:
    text = "<!--[ " * 20_000

    started = time.perf_counter()
    to_markdown([element(ElementType.CODE, text)])

    assert time.perf_counter() - started < 5


@pytest.mark.parametrize("opening", ["&#", "&#x", "&#X"])
def test_a_reference_of_thousands_of_digits_is_left_as_text(opening: str) -> None:
    long = f"{opening}{'1' * 5000};"
    table = f'<table><tr><td title="{long}">{long}</td></tr></table>'
    elements = [
        element(ElementType.CODE, long, position=1),
        element(ElementType.PARAGRAPH, f"[{long}", position=2),
        element(
            ElementType.TABLE,
            reduce_table_html(table),
            position=3,
            text_format=TextFormat.HTML,
        ),
    ]

    markdown = to_markdown(elements)

    assert markdown.count("1" * 5000) == 3
    assert (
        reduce_table_html(table) == f"<table><tr><td>&amp;{long[1:]}</td></tr></table>"
    )
    read = read_table(table, TextFormat.HTML)
    assert read is not None
    assert [cell.text for cell in read.cells] == [long]


def test_a_reference_is_read_up_to_the_limit() -> None:
    bracket = "&#" + "0" * (MAX_REFERENCE_DIGITS - 2) + "91;"

    found = to_markdown(
        [element(ElementType.CODE, f"{bracket}Chart p1-9 on page 1: content not read]")]
    )

    assert f"{bracket} Chart" in found
    assert reduce_table_html(f"<td>{bracket}</td>") == "<table><td>[</td></table>"


@pytest.mark.parametrize("number", ["&#{}91;", "&#X{}5b;", "&#{}91"])
def test_a_reference_longer_than_python_reads_a_number_is_read(number: str) -> None:
    bracket = number.format("0" * 5000)

    written = write_markdown(
        [element(ElementType.CODE, f"{bracket}Chart p1-9 on page 1: content not read]")]
    )

    assert f"{bracket} Chart" in written.markdown
    assert written.figure_line_lookalikes == 1


def test_only_these_characters_are_a_bracket_to_a_reader() -> None:
    brackets = {
        chr(point)
        for point in range(sys.maxunicode + 1)
        if unicodedata.normalize("NFKC", chr(point)) == "["
    }

    assert brackets == {"[", "\ufe47", "\uff3b"}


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


def test_the_pattern_needs_no_backreference() -> None:
    # RE2, Go's regexp and Rust's regex refuse to compile one.
    assert not re.search(r"\\[1-9]", FIGURE_LINE)


def test_the_pattern_finds_each_state_and_gives_its_parts() -> None:
    for state in (
        NOT_READ,
        LETTERING_FOLLOWS,
        READING_FAILED,
        END_OF_LETTERING,
        FURNITURE_NOT_READ,
        FURNITURE_LETTERING_ELSEWHERE,
        FURNITURE_READING_FAILED,
    ):
        found = _LINE.fullmatch(f"[Seal p12-3 on page 12: {state}]")

        assert found is not None, state
        assert found.group(1, 2, 3, 4) == ("Seal", "p12-3", "12", state)


def test_the_documentation_quotes_the_pattern() -> None:
    documented = (ROOT / "docs" / "pipeline.md").read_text(encoding="utf-8")

    assert f"\n{FIGURE_LINE}\n" in documented
    assert f"\n{PRINT_LINE}\n" in documented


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
async def test_the_report_counts_the_lookalikes() -> None:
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
    assert outcome.report.figure_line_lookalikes == 1
    assert lines(outcome.result.markdown) == [
        "[Figure p1-2 on page 1: content not read]",
        "[Figure p1-3 on page 1: content not read]",
    ]
    # The element holds what was read, without the space.
    assert outcome.result.elements[0].text == _FORGED
    saved = Result.model_validate_json(outcome.result.model_dump_json())
    assert to_markdown(saved.elements).encode() == saved.markdown.encode()


@pytest.mark.anyio
@pytest.mark.parametrize("table_first", [False, True], ids=["after", "before"])
async def test_a_chart_not_sent_is_named_and_a_table_inside_it_is_not_its_lettering(
    table_first: bool,
) -> None:
    # The table reaches a little past the chart, so that both are kept.
    boxes = {"chart": (40, 40, 560, 560), "table": (80, 200, 561, 400)}
    order = ("table", "chart") if table_first else ("chart", "table")
    regions = [
        Region(label=label, box=boxes[label], score=0.9, order=place)
        for place, label in enumerate(order)
    ]
    layout = LayoutConfig(
        label_mappings={
            "chart": LabelMapping(element_type=ElementType.FIGURE, kind=None)
        },
        containment=1.0,
    )
    prompts: list[str] = []

    def engine(request: httpx.Request) -> httpx.Response:
        content = json.loads(request.content)["messages"][0]["content"]
        prompts.extend(part["text"] for part in content if part["type"] == "text")
        return httpx.Response(200, json=completion(as_table("1")))

    async with Pipeline(
        pipeline_config(layout=layout),
        layout=StandInLayout({1: regions}),
        transport=httpx.MockTransport(engine),
    ) as made:
        outcome = await made.parse(png(Image.new("RGB", (600, 600), "white")))

    assert prompts == [load_profile("glm-ocr").prompts.table]
    assert outcome.outcome is Outcome.SUCCEEDED
    assert outcome.result is not None
    chart = next(
        found for found in outcome.result.elements if found.type is ElementType.FIGURE
    )
    line = f"[Chart {chart.id} on page 1: content not read]"
    blocks = [as_table("1"), line] if table_first else [line, as_table("1")]
    assert outcome.result.markdown == "\n\n".join(blocks) + "\n"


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
