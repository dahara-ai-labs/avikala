"""Characters that are not seen are written in the Markdown so that they show.

Every text here is made up.
"""

import sys
import unicodedata
from html.parser import HTMLParser
from io import BytesIO

import pytest
from markdown_it import MarkdownIt
from PIL import Image

from avikala.pipeline.layout import Region
from avikala.pipeline.markdown import to_markdown, write_markdown
from avikala.pipeline.parsing import Pipeline
from avikala.pipeline.recognition import RecognisedText, RegionRef
from avikala.result import Element, ElementStatus, ElementType, TextFormat
from markdown_support import check_safe
from pipeline_support import (
    ScriptedRecogniser,
    StandInLayout,
    pipeline_config,
)

# The format characters that are kept: the two joiners that words of Indian and
# other scripts are written with, and the signs of Arabic and Kaithi writing,
# which are seen.
_JOINERS = "\u200c\u200d"
_SEEN_SIGNS = (
    "\u0600\u0601\u0602\u0603\u0604\u0605\u06dd\u070f\u0890\u0891\u08e2"
    "\U000110bd\U000110cd"
)
_KEPT = _JOINERS + _SEEN_SIGNS + "\t\n\r"


def is_unseen(character: str) -> bool:
    """Whether ``character`` is one that has to be written so that it shows."""
    return character not in _KEPT and (
        unicodedata.category(character) in ("Cc", "Cf")
        or "\U000e0000" <= character <= "\U000e007f"
    )


# One of each sort: direction, no width, joining of words, tags and controls.
_RAW = [
    "\u202e",
    "\u202c",
    "\u2066",
    "\u200e",
    "\u200f",
    "\u061c",
    "\u200b",
    "\u2060",
    "\ufeff",
    "\u00ad",
    "\U000e0001",
    "\U000e0041",
    "\U000e007f",
    "\x00",
    "\x0b",
    "\x0c",
    "\x1b",
    "\x7f",
    "\x85",
    "\x9f",
]

# A reference, in decimal, in hexadecimal and by name.
_REFERENCES = [
    "&#8238;",
    "&#x202E;",
    "&#X202e;",
    "&#0000008238;",
    "&#8203;",
    "&#xE0041;",
    "&#917569;",
    "&#27;",
    "&#x9F;",
    "&rlm;",
    "&lrm;",
    "&shy;",
    "&ZeroWidthSpace;",
    "&NoBreak;",
    "&InvisibleTimes;",
]


def name(character: str) -> str:
    return f"\u27e8U+{ord(character):04X}\u27e9"


def element(
    element_type: ElementType,
    text: str,
    *,
    text_format: TextFormat | None = None,
    position: int = 1,
    layout_label: str | None = None,
) -> Element:
    return Element(
        id=f"p1-{position}",
        type=element_type,
        page=1,
        bounding_box=(0.1, 0.1, 0.9, 0.2),
        reading_order=position - 1,
        status=ElementStatus.SUCCEEDED,
        text=text,
        text_format=text_format,
        layout_label=layout_label,
    )


def as_table(text: str) -> str:
    return f"<table><tr><td>{text}</td></tr></table>"


# Where recognised text can stand: the type, the format, the text around it and
# whether it is code there, where a reference is shown as it is written.
_PLACES: dict[str, tuple[ElementType, TextFormat | None, str, bool]] = {
    "paragraph": (ElementType.PARAGRAPH, None, "ab {} cd", False),
    "heading": (ElementType.TITLE, None, "ab {} cd", False),
    "list item": (ElementType.LIST_ITEM, None, "ab {} cd", False),
    "footnote": (ElementType.FOOTNOTE, None, "ab {} cd", False),
    "table cell": (ElementType.TABLE, TextFormat.HTML, as_table("ab {} cd"), False),
    "Markdown table": (
        ElementType.TABLE,
        TextFormat.MARKDOWN,
        "| a |\n|---|\n| ab {} cd |",
        False,
    ),
    "code block": (ElementType.CODE, None, "ab {} cd", True),
    "formula": (ElementType.FORMULA, TextFormat.LATEX, "ab {} cd", False),
    "math in text": (ElementType.PARAGRAPH, None, "so $ab {} cd$ is", False),
    "whole page": (ElementType.OTHER, TextFormat.MARKDOWN, "# ab\n\n{} cd", False),
}


class _Words(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.found: list[str] = []

    def handle_data(self, data: str) -> None:
        self.found.append(data)


def shown(markdown: str) -> list[str]:
    """The text of ``markdown`` as CommonMark shows it, with tables, and with raw
    HTML turned off."""
    renderers = [MarkdownIt("commonmark"), MarkdownIt("commonmark").enable("table")]
    renderers.append(MarkdownIt("commonmark").disable(["html_block", "html_inline"]))
    texts: list[str] = []
    for renderer in renderers:
        parser = _Words()
        parser.feed(renderer.render(markdown))
        parser.close()
        texts.append("".join(parser.found))
    return texts


def written(place: str, inserted: str) -> tuple[str, int]:
    element_type, text_format, around, _ = _PLACES[place]
    text = around.format(inserted)
    found = element(element_type, text, text_format=text_format)

    result = write_markdown([found])

    assert found.text == text  # The element holds what was read.
    check_safe(result.markdown)
    return result.markdown, result.unseen_characters_shown


@pytest.mark.parametrize("place", _PLACES)
@pytest.mark.parametrize("character", _RAW, ids=[f"U+{ord(c):04X}" for c in _RAW])
def test_an_unseen_character_is_written_by_its_number(
    place: str, character: str
) -> None:
    markdown, count = written(place, character)

    assert name(character) in markdown
    assert character not in markdown
    assert count == 1


@pytest.mark.parametrize("place", _PLACES)
@pytest.mark.parametrize("reference", _REFERENCES)
def test_a_reference_to_an_unseen_character_is_shown_as_it_is_printed(
    place: str, reference: str
) -> None:
    markdown, count = written(place, reference)

    for text in shown(markdown):
        assert not any(map(is_unseen, text)), markdown
    if _PLACES[place][3]:  # A reference in code is shown as it is written.
        assert reference in markdown
        assert count == 0
    else:
        assert reference not in markdown
        assert count == 1


@pytest.mark.parametrize(
    ("place", "expected"),
    [
        ("paragraph", "ab &amp;#x202E; cd\n"),
        ("table cell", as_table("ab &amp;#x202E; cd") + "\n"),
        ("code block", "```\nab &#x202E; cd\n```\n"),
        ("formula", "$$\nab & #x202E; cd\n$$\n"),
        ("math in text", "so $ab & #x202E; cd$ is\n"),
    ],
)
def test_how_a_reference_is_written(place: str, expected: str) -> None:
    assert written(place, "&#x202E;")[0] == expected


@pytest.mark.parametrize(
    "reference", ["&#8238", "&#x202E", "&shy", "&shyness", "&rlm;"]
)
def test_a_reference_that_html_reads_in_a_table_is_shown_as_printed(
    reference: str,
) -> None:
    markdown, count = written("table cell", reference)

    assert f"&amp;{reference[1:]}" in markdown
    assert count == 1


@pytest.mark.parametrize(
    "text",
    [
        # Words that are written with a joiner: Hindi, Bengali, Sinhala, Persian.
        "\u0915\u094d\u200d\u0937",
        "\u0915\u094d\u200c\u0937",
        "\u09b0\u200d\u09cd\u09af",
        "\u0986\u09ae\u09bf\u200c \u09ac\u09be\u0982\u09b2\u09be",
        "\u0dc1\u0dca\u200d\u0dbb\u0dd3",
        "\u0645\u06cc\u200c\u062e\u0648\u0627\u0647\u0645",
        "&zwj; &zwnj; &#8204; &#x200D;",
        # Signs of Arabic writing that are format characters, and are seen.
        "\u0600\u0661\u0662 \u06dd\u0663 \u0602",
        "a\tb",
        # References to characters that are seen, and what is no reference.
        "&amp; &copy; &nbsp; &#65; &#x20B9; &notaname; & rlm; R&D &#; &#x;",
        r"\&#x202E; and &amp;#x202E;",
    ],
)
@pytest.mark.parametrize("place", ["paragraph", "table cell", "code block"])
def test_what_is_seen_and_the_joiners_stay_as_they_are(place: str, text: str) -> None:
    if place == "table cell" and text.startswith(("&amp;", "\\&")):
        pytest.skip("in a table a backslash escapes nothing, tried above")
    markdown, count = written(place, text)

    assert text in markdown
    assert "\u27e8" not in markdown
    assert count == 0


def test_every_control_and_format_character_and_tag_is_named_and_no_other() -> None:
    every = [chr(n) for n in range(sys.maxunicode + 1) if not 0xD800 <= n <= 0xDFFF]
    unseen = [one for one in every if is_unseen(one)]
    # Without what Markdown reads as more than itself.
    others = "".join(
        one for one in every if not is_unseen(one) and one not in "\\`~$<[]&\r\n"
    )

    named = to_markdown([element(ElementType.PARAGRAPH, "x".join(unseen))])
    kept = to_markdown([element(ElementType.CODE, f"x{others}x")])

    assert named == "x".join(map(name, unseen)) + "\n"
    assert kept == f"```\nx{others}x\n```\n"


def test_the_places_of_all_elements_that_are_written_are_counted() -> None:
    result = write_markdown(
        [
            element(ElementType.PARAGRAPH, "a\u202eb\u202cc &rlm; \\&rlm;"),
            element(ElementType.CODE, "d\u200be &rlm;", position=2),
            element(
                ElementType.TABLE,
                as_table("\u200f &lrm;"),
                text_format=TextFormat.HTML,
                position=3,
            ),
            # Left out of the Markdown, so nothing is written there.
            element(ElementType.PAGE_NUMBER, "\u202e", position=4),
        ]
    )

    assert result.unseen_characters_shown == 6


def test_a_table_of_a_whole_page_counts_each_reference_once() -> None:
    page = element(
        ElementType.OTHER,
        as_table("&#x202E;") + "\n\n&#x202E;",
        text_format=TextFormat.MARKDOWN,
    )

    result = write_markdown([page])

    assert name("\u202e") in result.markdown
    assert "&amp;#x202E;" in result.markdown
    assert result.unseen_characters_shown == 2


def test_code_that_a_whole_page_holds_keeps_its_references() -> None:
    page = element(
        ElementType.OTHER,
        "```\n&rlm; \u200b\n```",
        text_format=TextFormat.MARKDOWN,
    )

    assert to_markdown([page]) == f"```\n&rlm; {name(chr(0x200B))}\n```\n"


def test_an_element_of_nothing_but_unseen_characters_is_seen() -> None:
    markdown = to_markdown([element(ElementType.PARAGRAPH, "\u200b")])

    assert markdown == name("\u200b") + "\n"


def test_a_name_opens_no_link_after_a_printed_bracket() -> None:
    text = "[pay\u200b(http://example.test) [\u200b]: http://example.test"

    markdown = to_markdown([element(ElementType.PARAGRAPH, text)])

    check_safe(markdown)


@pytest.mark.anyio
async def test_the_parse_report_counts_the_places() -> None:
    page = BytesIO()
    Image.new("RGB", (60, 60), "white").save(page, format="png")
    pipeline = Pipeline(
        pipeline_config(),
        layout=StandInLayout(
            {1: [Region(label="text", box=(0, 0, 40, 9), score=1, order=0)]}
        ),
        recogniser=ScriptedRecogniser(
            {RegionRef(1, 0): RecognisedText(text="a\u202eb &rlm;", attempts=1)}
        ),
    )

    async with pipeline:
        outcome = await pipeline.parse(page.getvalue())

    assert outcome.result is not None
    assert name("\u202e") in outcome.result.markdown
    assert outcome.result.elements[0].text == "a\u202eb &rlm;"
    assert outcome.report.unseen_characters_shown == 2


def tags(letters: str) -> str:
    return "".join(chr(0xE0000 + ord(letter)) for letter in letters)


_BLACK_FLAG = "\U0001f3f4"
_CANCEL = "\U000e007f"
# The flags of England, Scotland and Wales, the only ones that are tags.
_FLAGS = [
    _BLACK_FLAG + tags(region) + _CANCEL for region in ("gbeng", "gbsct", "gbwls")
]


@pytest.mark.parametrize("flag", _FLAGS, ids=["England", "Scotland", "Wales"])
@pytest.mark.parametrize("place", _PLACES)
def test_the_flags_that_are_written_with_tags_stay(place: str, flag: str) -> None:
    markdown, count = written(place, f"{flag}{flag}")

    assert f"{flag}{flag}" in markdown
    assert count == 0


@pytest.mark.parametrize(
    "text",
    [
        _BLACK_FLAG + tags("gbeng"),  # Not closed.
        _BLACK_FLAG + tags("gben") + _CANCEL,  # Not complete.
        _BLACK_FLAG + tags("usca") + _CANCEL,  # No flag that is shown.
        _BLACK_FLAG + tags("GBENG") + _CANCEL,
        _BLACK_FLAG + tags("gbeng run") + _CANCEL,
        tags("gbeng") + _CANCEL,  # No black flag.
        "a" + tags("gbeng") + _CANCEL,
    ],
)
def test_tags_that_form_no_flag_are_named(text: str) -> None:
    hidden = [one for one in text if "\U000e0000" <= one <= "\U000e007f"]

    markdown, count = written("paragraph", text)

    assert all(name(one) in markdown for one in hidden)
    assert not any(one in markdown for one in hidden)
    assert count == len(hidden)


def test_tags_after_a_flag_are_named() -> None:
    markdown, count = written("paragraph", _FLAGS[0] + tags("x") + _CANCEL)

    assert f"{_FLAGS[0]}{name(tags('x'))}{name(_CANCEL)}" in markdown
    assert count == 2


@pytest.mark.parametrize(
    "text",
    [
        "\u1828\u180e\u1820",
        "\u182d\u180b\u180e\u1820",  # With a variation selector of the letter.
        "\u1828\u180e\u1820 \u1835\u180e\u1821",
    ],
)
def test_the_mongolian_vowel_separator_stays_between_letters(text: str) -> None:
    markdown, count = written("paragraph", text)

    assert text in markdown
    assert count == 0


@pytest.mark.parametrize(
    "text",
    [
        "a\u180eb",
        "\u1828\u180e",
        "\u180e\u1820",
        "\u1828\u180e\u180e",
        "\u1828 \u180e\u1820",
        "\u1810\u180e\u1810",  # Digits, not letters.
    ],
)
def test_the_mongolian_vowel_separator_is_named_elsewhere(text: str) -> None:
    markdown, count = written("paragraph", text)

    assert "\u180e" not in markdown
    assert count == text.count("\u180e")


_AS_PAGE = (ElementType.OTHER, TextFormat.MARKDOWN)


@pytest.mark.parametrize(
    ("element_type", "text_format", "text"),
    [
        (ElementType.PARAGRAPH, None, "hello\x0c"),
        (ElementType.PARAGRAPH, None, "hello\x85"),
        (ElementType.PARAGRAPH, None, "\x0c"),
        (ElementType.FOOTNOTE, None, "a\x1c\nb"),
        (*_AS_PAGE, "<table><tr><td title='\u200b\u200b'>a</td></tr></table>"),
        (*_AS_PAGE, "<table><tr><td title='&rlm;'>a</td></tr></table>"),
        (*_AS_PAGE, "<table><tr><td>a&#1;b</td></tr></table>"),
        (*_AS_PAGE, "<table><tr><td>a<script>\u202e</script></td></tr></table>"),
    ],
)
def test_what_is_not_written_is_not_counted(
    element_type: ElementType, text_format: TextFormat | None, text: str
) -> None:
    result = write_markdown([element(element_type, text, text_format=text_format)])

    assert "\u27e8" not in result.markdown
    assert "&amp;" not in result.markdown
    assert result.unseen_characters_shown == 0


@pytest.mark.parametrize(
    "zeros", [2, 7, 700, 5000], ids=lambda number: f"{number} zeros"
)
@pytest.mark.parametrize(
    "number", ["{}8238;", "x{}202E;", "{}8238", "X{}202e"], ids=str
)
@pytest.mark.parametrize("place", _PLACES)
def test_leading_zeros_hide_no_reference(place: str, number: str, zeros: int) -> None:
    reference = "&#" + number.format("0" * zeros)

    markdown, _ = written(place, reference)

    for text in shown(markdown):
        assert "\u202e" not in text
    if not _PLACES[place][3]:
        assert reference not in markdown


@pytest.mark.parametrize(
    "reference",
    [
        "&#" + "0" * 700 + "65;",
        "&#1114112;",
        "&#x110000;",
        "&#99999999;",
        "&#" + "0" * 700 + "99999999;",
        "&#" + "9" * 700 + ";",
    ],
)
def test_a_reference_to_no_unseen_character_stays(reference: str) -> None:
    markdown, count = written("paragraph", reference)

    assert reference in markdown
    assert count == 0
