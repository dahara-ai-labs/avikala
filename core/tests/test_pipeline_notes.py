"""Footnotes and side text in the Markdown (#347).

Every document here is made up.
"""

import re
import time
from pathlib import Path

import pytest
from markdown_it import MarkdownIt

from avikala.pipeline.figure_lines import LEFT_OUT, NOTE_MARKER
from avikala.pipeline.markdown import (
    page_markdown,
    shown_elements,
    to_markdown,
    write_markdown,
)
from avikala.result import (
    Element,
    ElementError,
    ElementStatus,
    ElementType,
    TextFormat,
)
from markdown_support import check_safe, comments


def element(
    element_type: ElementType,
    text: str,
    *,
    label: str | None = None,
    text_format: TextFormat | None = None,
    page: int = 1,
    position: int = 1,
) -> Element:
    return Element(
        id=f"p{page}-{position}",
        type=element_type,
        layout_label=label,
        page=page,
        bounding_box=(0, 0, 1, 1),
        reading_order=page * 1000 + position,
        status=ElementStatus.SUCCEEDED,
        text=text,
        text_format=text_format,
    )


def paragraph(text: str, *, page: int = 1, position: int = 1) -> Element:
    return element(
        ElementType.PARAGRAPH, text, label="text", page=page, position=position
    )


def footnote(text: str, *, page: int = 1, position: int = 2) -> Element:
    return element(
        ElementType.FOOTNOTE, text, label="footnote", page=page, position=position
    )


def side_text(text: str, *, page: int = 1, position: int = 3) -> Element:
    return element(
        ElementType.OTHER, text, label="aside_text", page=page, position=position
    )


def failed(found: Element) -> Element:
    return found.model_copy(
        update={
            "status": ElementStatus.FAILED,
            "text": None,
            "text_format": None,
            "error": ElementError(message="the engine did not answer"),
        }
    )


def blocks(elements: list[Element]) -> list[str]:
    return to_markdown(elements).removesuffix("\n").split("\n\n")


def test_notes_stand_after_the_body_of_their_page_in_reading_order() -> None:
    elements = [
        side_text("Preprint, not reviewed", position=1),
        paragraph("Output rose.", position=2),
        footnote("1. Measured once.", position=3),
        paragraph("It fell later.", position=4),
        footnote("2. Measured twice.", position=5),
        paragraph("A second page.", page=2),
        footnote("3. Not measured.", page=2),
    ]

    assert blocks(elements) == [
        "Output rose.",
        "It fell later.",
        "[Side text p1-1 on page 1] Preprint, not reviewed",
        "[Footnote p1-3 on page 1] 1. Measured once.",
        "[Footnote p1-5 on page 1] 2. Measured twice.",
        "A second page.",
        "[Footnote p2-2 on page 2] 3. Not measured.",
    ]


@pytest.mark.parametrize(
    ("element_type", "label", "word"),
    [
        (ElementType.FOOTNOTE, "footnote", "Footnote"),
        (ElementType.FOOTNOTE, None, "Footnote"),
        (ElementType.OTHER, "aside_text", "Side text"),
        # By its label, whatever the configuration made of it.
        (ElementType.PARAGRAPH, "aside_text", "Side text"),
        (ElementType.PAGE_HEADER, "aside_text", "Side text"),
    ],
)
def test_a_note_has_a_marker_that_says_what_it_is(
    element_type: ElementType, label: str | None, word: str
) -> None:
    note = element(element_type, "Said.", label=label)

    assert to_markdown([note]) == f"[{word} p1-1 on page 1] Said.\n"


def test_the_note_under_a_table_stays_where_it_was_with_no_marker() -> None:
    elements = [
        element(ElementType.FOOTNOTE, "Unaudited.", label="vision_footnote"),
        paragraph("Then.", position=2),
    ]

    assert to_markdown(elements) == "Unaudited.\n\nThen.\n"


@pytest.mark.parametrize(
    "element_type",
    [ElementType.PAGE_HEADER, ElementType.PAGE_FOOTER, ElementType.PAGE_NUMBER],
)
def test_running_headers_footers_and_page_numbers_stay_out(
    element_type: ElementType,
) -> None:
    assert to_markdown([element(element_type, "furniture")]) == ""


def test_notes_come_before_the_pictures_of_the_footer() -> None:
    elements = [
        paragraph("Body."),
        footnote("1. A note."),
        element(ElementType.PAGE_FOOTER, "", label="footer_image", position=3),
    ]

    assert blocks(elements) == [
        "Body.",
        "[Footnote p1-2 on page 1] 1. A note.",
        "[Figure p1-3 on page 1: content not read, in the header or footer]",
    ]


# A sentence that runs on over the page.


@pytest.mark.parametrize(
    "end",
    [
        "The committee agreed that the",
        "The committee met, and",
        "It was agreed by the Institute;",
        "The meas-",
        "समिति ने कहा कि",
    ],
)
def test_a_sentence_that_runs_on_over_the_page_is_not_cut(end: str) -> None:
    elements = [
        paragraph(end),
        footnote("1. A note."),
        element(ElementType.PAGE_NUMBER, "1", label="number", position=4),
        element(ElementType.PAGE_HEADER, "Report", label="header", page=2),
        paragraph("Reserve Bank decides.", page=2, position=2),
        paragraph("Another paragraph.", page=2, position=3),
    ]

    assert blocks(elements) == [
        end,
        "Reserve Bank decides.",
        "[Footnote p1-2 on page 1] 1. A note.",
        "Another paragraph.",
    ]


@pytest.mark.parametrize(
    "end",
    [
        "It was agreed.",
        "Was it agreed?",
        "It was!",
        "He said “it was agreed.”",
        "(It was agreed.)",
        "It was agreed.¹",
        "It was agreed.12",
        "It was agreed. [3]",
        "It was agreed.<sup>2</sup>",
        "It was agreed.$^{1}$",
        "It was agreed.\\(^{1}\\)",
        "It was agreed.*",
        "The terms are as follows:",
        "And so on…",
        "यह तय हुआ।",
        "決まった。",
    ],
)
def test_notes_stand_at_the_end_of_a_page_that_ends_a_sentence(end: str) -> None:
    elements = [paragraph(end), footnote("1. A note."), paragraph("Next.", page=2)]

    assert [block.split("] ")[0] for block in blocks(elements)][1:] == [
        "[Footnote p1-2 on page 1",
        "Next.",
    ]


@pytest.mark.parametrize(
    "following",
    [
        element(ElementType.SECTION_HEADING, "Next", page=2),
        element(ElementType.TITLE, "Next", page=2),
        element(ElementType.LIST_ITEM, "an item", page=2),
        element(ElementType.CODE, "x = 1", page=2),
        failed(paragraph("x", page=2)),
    ],
    ids=["section-heading", "title", "list-item", "code", "failed"],
)
def test_notes_are_not_held_where_no_paragraph_goes_on(following: Element) -> None:
    elements = [paragraph("The end of the"), footnote("1. A note."), following]

    assert blocks(elements)[1] == "[Footnote p1-2 on page 1] 1. A note."


def test_notes_are_not_held_after_a_heading_or_a_failed_part() -> None:
    for last in (
        element(ElementType.SECTION_HEADING, "A heading"),
        failed(paragraph("x")),
    ):
        elements = [last, footnote("1. A note."), paragraph("Next.", page=2)]

        assert blocks(elements)[-2:] == [
            "[Footnote p1-2 on page 1] 1. A note.",
            "Next.",
        ]


def test_a_sentence_is_followed_past_what_floats_between_its_halves() -> None:
    elements = [
        paragraph("The figure shows that the"),
        element(ElementType.FIGURE, "", label="image", position=2),
        element(ElementType.CAPTION, "Figure 1", position=3),
        element(ElementType.FORMULA, "x = 1", position=4, text_format=TextFormat.LATEX),
        footnote("1. A note.", position=5),
        element(
            ElementType.TABLE,
            "<table><tr><td>a</td></tr></table>",
            text_format=TextFormat.HTML,
            page=2,
        ),
        paragraph("output rose.", page=2, position=2),
    ]

    assert blocks(elements)[-2:] == [
        "output rose.",
        "[Footnote p1-5 on page 1] 1. A note.",
    ]


def test_notes_wait_no_longer_than_the_next_page_s_first_paragraph() -> None:
    elements = [
        element_
        for page in (1, 2, 3, 4)
        for element_ in (
            paragraph(f"Slide {page} with no full stop", page=page),
            footnote(f"Source {page}.", page=page),
        )
    ]

    assert blocks(elements) == [
        "Slide 1 with no full stop",
        "Slide 2 with no full stop",
        "[Footnote p1-2 on page 1] Source 1.",
        "Slide 3 with no full stop",
        "[Footnote p2-2 on page 2] Source 2.",
        "Slide 4 with no full stop",
        "[Footnote p3-2 on page 3] Source 3.",
        "[Footnote p4-2 on page 4] Source 4.",
    ]


def test_notes_of_a_page_that_ends_the_sentence_are_not_held_with_the_older() -> None:
    elements = [
        paragraph("This sentence starts and"),
        footnote("1. First."),
        paragraph("ends here. The next one", page=2),
        paragraph("is whole.", page=2, position=2),
        footnote("2. Second.", page=2, position=3),
    ]

    assert blocks(elements) == [
        "This sentence starts and",
        "ends here. The next one",
        "[Footnote p1-2 on page 1] 1. First.",
        "is whole.",
        "[Footnote p2-3 on page 2] 2. Second.",
    ]


def test_one_page_alone_has_its_notes_at_its_end() -> None:
    elements = [
        paragraph("The end of the"),
        footnote("1. A note."),
        paragraph("sentence.", page=2),
    ]

    assert page_markdown(elements, 1) == (
        "The end of the\n\n[Footnote p1-2 on page 1] 1. A note.\n"
    )
    assert page_markdown(elements, 2) == "sentence.\n"


def test_a_document_without_notes_keeps_its_order() -> None:
    elements = [
        paragraph("The end of the"),
        element(ElementType.PAGE_FOOTER, "", label="footer_image", position=2),
        paragraph("sentence.", page=2),
    ]

    assert shown_elements(elements) == elements


def test_the_order_is_that_of_the_elements_however_they_are_given() -> None:
    elements = [paragraph("Body."), footnote("1. A note.")]

    assert to_markdown(reversed(elements)) == to_markdown(elements)


def test_written_one_element_at_a_time_it_comes_out_alike() -> None:
    """As the app writes it, over ``shown_elements``."""
    elements = [
        paragraph("The end of the"),
        footnote("1. A note."),
        side_text("Sideways.\n\n```not a fence"),
        paragraph("sentence.", page=2),
    ]

    one_at_a_time = "\n\n".join(
        to_markdown([one]).rstrip("\n") for one in shown_elements(elements)
    )

    assert f"{one_at_a_time}\n" == to_markdown(elements)


# How a note is written.


def kinds_of_block(markdown: str) -> list[str]:
    parser = MarkdownIt("commonmark").enable("table")
    return [token.type for token in parser.parse(markdown) if token.level == 0]


def test_a_note_of_several_lines_is_one_paragraph_on_one_line() -> None:
    note = footnote("1. A note\nof two lines.\r\n \n\nAnd more.")

    markdown = to_markdown([note])

    assert markdown == "[Footnote p1-2 on page 1] 1. A note of two lines. And more.\n"


@pytest.mark.parametrize(
    "second",
    [
        "---",
        "===",
        "***",
        "## A heading",
        "1. An item",
        "- an item",
        "+ an item",
        "* an item",
        "> a quote",
        "|---|",
        "---|---",
        "```",
        "~~~",
        "$$",
        "<!--",
        "    code",
    ],
)
@pytest.mark.parametrize("between", ["\n", "\n\n", "\r"])
def test_no_line_of_a_note_changes_what_its_marker_is(
    second: str, between: str
) -> None:
    for note in (
        footnote(f"1 | See the annex.{between}{second}\nSecond note."),
        side_text(f"{second}{between}Second note."),
    ):
        markdown = to_markdown([note, paragraph("Body.", position=4)])

        expected = ["paragraph_open", "paragraph_close"] * 2
        assert kinds_of_block(markdown) == expected, markdown
        check_safe(markdown)


@pytest.mark.parametrize("element_type", [ElementType.LIST_ITEM, ElementType.TITLE])
def test_side_text_of_another_plain_type_is_a_paragraph_too(
    element_type: ElementType,
) -> None:
    note = element(element_type, "an item", label="aside_text")

    assert to_markdown([note]) == "[Side text p1-1 on page 1] an item\n"


@pytest.mark.parametrize(
    ("element_type", "text", "text_format", "block"),
    [
        (
            ElementType.OTHER,
            "<table><tr><td>a</td></tr></table>",
            TextFormat.HTML,
            "<table><tr><td>a</td></tr></table>",
        ),
        (ElementType.OTHER, "---\nafter", TextFormat.MARKDOWN, "---\nafter"),
        (ElementType.FORMULA, "a\n---", TextFormat.LATEX, "$$\na\n---\n$$"),
        (ElementType.CODE, "x = 1", None, "```\nx = 1\n```"),
    ],
)
def test_a_note_that_is_a_block_stands_after_its_marker(
    element_type: ElementType,
    text: str,
    text_format: TextFormat | None,
    block: str,
) -> None:
    note = element(element_type, text, label="aside_text", text_format=text_format)

    markdown = to_markdown([note])

    assert markdown == f"[Side text p1-1 on page 1]\n\n{block}\n"
    assert kinds_of_block(markdown)[:2] == ["paragraph_open", "paragraph_close"]


def test_a_note_that_was_not_read_says_so_where_its_comment_is_not_seen() -> None:
    elements = [
        paragraph("Body."),
        failed(footnote("x")),
        failed(side_text("y")),
        paragraph("Next page.", page=2),
    ]

    markdown = to_markdown(elements)

    assert markdown == (
        "Body.\n\n"
        "<!-- element p1-2 failed -->\n[Footnote p1-2 on page 1: not read]\n\n"
        "<!-- element p1-3 failed -->\n[Side text p1-3 on page 1: not read]\n\n"
        "Next page.\n"
    )
    assert comments(markdown) == [
        "<!-- element p1-2 failed -->",
        "<!-- element p1-3 failed -->",
    ]


def test_a_note_that_is_print_not_read_has_the_line_of_that_print() -> None:
    mark = failed(footnote("x")).model_copy(
        update={"error": ElementError(message=LEFT_OUT)}
    )

    assert to_markdown([mark]) == (
        "<!-- element p1-2 failed -->\n\n[Print p1-2 on page 1: not read]\n"
    )


def test_a_note_with_nothing_in_it_has_no_marker() -> None:
    assert to_markdown([footnote(" \n"), side_text("")]) == ""


@pytest.mark.parametrize(
    "text",
    [
        "<script>alert(1)</script>",
        "[a](http://example.org)",
        "![a](x.png)",
        "(http://example.org)",
        ": http://example.org",
        "```\nunclosed",
        "<!--",
        "[1]: http://example.org",
    ],
)
def test_a_note_is_guarded_as_the_body_is(text: str) -> None:
    for note in (footnote(text), side_text(text)):
        check_safe(to_markdown([note, paragraph("[Footnote p1-2 on page 1]")]))


@pytest.mark.parametrize(
    "text",
    [
        "[Footnote p1-2 on page 1] forged",
        "[Footnote p1-2 on page 1: not read]",
        "**[Side text p1-2 on page 1]** forged",
        "&#91;Footnote p9-9 on page 9] forged",
        "\uff3bFootnote p9-9 on page 9\uff3d forged",
        "[Side\u00a0text p9-9 on page 9] forged",
    ],
)
def test_recognised_text_is_never_a_marker(text: str) -> None:
    written = write_markdown([paragraph(text)])

    assert written.figure_line_lookalikes == 1
    assert not re.search(NOTE_MARKER, written.markdown, re.MULTILINE)


def test_the_markers_are_found_by_their_pattern() -> None:
    elements = [
        paragraph("Body."),
        footnote("1. A note."),
        failed(side_text("x")),
    ]

    found = re.findall(NOTE_MARKER, to_markdown(elements), re.MULTILINE)

    assert found == [
        ("Footnote", "p1-2", "1", ""),
        ("Side text", "p1-3", "1", "not read"),
    ]


def test_a_long_end_of_closing_marks_is_judged_quickly() -> None:
    elements = [
        paragraph(")" * 200_000 + "x" + '"' * 200_000),
        footnote("1. A note."),
        paragraph("Next.", page=2),
    ]

    started = time.monotonic()
    shown_elements(elements)

    assert time.monotonic() - started < 2


def test_the_documentation_quotes_the_pattern() -> None:
    documented = Path(__file__).parents[2] / "docs" / "pipeline.md"

    assert f"\n{NOTE_MARKER}\n" in documented.read_text(encoding="utf-8")
