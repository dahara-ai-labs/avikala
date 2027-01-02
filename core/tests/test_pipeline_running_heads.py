"""Which running headers and footers the Markdown leaves out (C22, C27).

Every document here is made up.
"""

import random
import time

import pytest

from avikala.pipeline.markdown import page_markdown, shown_elements, to_markdown
from avikala.result import (
    Element,
    ElementError,
    ElementStatus,
    ElementType,
    TextFormat,
)
from markdown_support import check_safe

# Where a header and a footer stand, as fractions of the page's height.
_TOP, _FOOT = 0.04, 0.95


def element(
    element_type: ElementType,
    text: str,
    *,
    label: str,
    page: int = 1,
    position: int = 1,
    y: float = 0.5,
    text_format: TextFormat | None = None,
) -> Element:
    return Element(
        text_format=text_format,
        id=f"p{page}-{position}",
        type=element_type,
        layout_label=label,
        page=page,
        bounding_box=(0.1, y, 0.9, min(y + 0.02, 1.0)),
        reading_order=page * 1000 + position,
        status=ElementStatus.SUCCEEDED,
        text=text,
    )


def header(text: str, *, page: int = 1, position: int = 1, y: float = _TOP) -> Element:
    return element(
        ElementType.PAGE_HEADER,
        text,
        label="header",
        page=page,
        position=position,
        y=y,
    )


def footer(text: str, *, page: int = 1, position: int = 8, y: float = _FOOT) -> Element:
    return element(
        ElementType.PAGE_FOOTER,
        text,
        label="footer",
        page=page,
        position=position,
        y=y,
    )


def paragraph(text: str, *, page: int = 1, position: int = 3) -> Element:
    return element(
        ElementType.PARAGRAPH, text, label="text", page=page, position=position
    )


def footnote(text: str, *, page: int = 1, position: int = 6) -> Element:
    return element(
        ElementType.FOOTNOTE, text, label="footnote", page=page, position=position
    )


def failed(found: Element) -> Element:
    return found.model_copy(
        update={
            "status": ElementStatus.FAILED,
            "text": None,
            "error": ElementError(message="the engine did not answer"),
        }
    )


def blocks(elements: list[Element]) -> list[str]:
    written = to_markdown(elements).removesuffix("\n")
    return written.split("\n\n") if written else []


def test_a_header_and_a_footer_are_written_once_where_they_first_stand() -> None:
    elements = [
        header("Northfield Cooperative"),
        paragraph("One."),
        footer("Registered office: 4 Mill Lane"),
        header("Northfield Cooperative", page=2),
        paragraph("Two.", page=2),
        footer("Registered office: 4 Mill Lane", page=2),
    ]

    assert blocks(elements) == [
        "Northfield Cooperative",
        "One.",
        "Two.",
        "Registered office: 4 Mill Lane",
    ]


def test_a_header_that_no_earlier_page_had_is_written_on_a_later_page() -> None:
    elements = [
        paragraph("One."),
        header("Annex: rates", page=2),
        paragraph("Two.", page=2),
        paragraph("Three.", page=2, position=4),
    ]

    assert blocks(elements) == ["One.", "Two.", "Annex: rates", "Three."]


def test_the_same_words_twice_on_one_page_are_both_written() -> None:
    elements = [
        header("Northfield", position=1),
        paragraph("One."),
        footer("Northfield", y=_TOP),
    ]

    assert blocks(elements) == ["Northfield", "One.", "Northfield"]


@pytest.mark.parametrize(
    ("height", "written"),
    [(_TOP, 1), (_TOP + 0.019, 1), (_TOP + 0.021, 2), (_FOOT, 2)],
)
def test_a_repeat_is_the_same_words_at_the_same_height(
    height: float, written: int
) -> None:
    elements = [header("Northfield"), header("Northfield", page=2, y=height)]

    assert blocks(elements) == ["Northfield"] * written


def test_a_copy_is_compared_with_those_written_and_not_with_those_left_out() -> None:
    # Each is within 2 % of the one before, the last not of the first: nothing
    # that stands in the output is at its height.
    elements = [
        header("Northfield", y=0.040),
        header("Northfield", page=2, y=0.055),
        header("Northfield", page=3, y=0.070),
    ]

    assert [(e.page, e.text) for e in shown_elements(elements)] == [
        (1, "Northfield"),
        (3, "Northfield"),
    ]


@pytest.mark.parametrize(
    ("first", "second"),
    [
        ("Carried forward 12,400.00", "Carried forward 13,150.00"),
        ("Balance 500.00", "Balance -500.00"),
        ("Balance 500", "Balance (500)"),
        ("Balance (₹500)", "Balance ₹500"),
        ("Balance ₹500", "Balance $500"),
        ("Balance 500 Dr", "Balance 500 Cr"),
        ("Rate 5", "Rate 5%"),
        ("Total 1 200", "Total 12 00"),
        ("Total 1200", "Total 12.00"),
        ("Blood group A", "Blood group A-"),
        ("Blood group O+", "Blood group O-"),
        ("Rh", "Rh-"),
        ("Net", "Net -"),
        ("Net", "Net +"),
        ("In force from 1 March", "In force from 2 March"),
        ("Take 1 of 12 tablets", "Take 2 of 12 tablets"),
        ("Take 1 tablet", "Take 2 tablet"),
        ("Copy 1 of 3", "Copy 2 of 3"),
        ("Statement 1 of 12", "Statement 2 of 12"),
        ("Total | 1", "Total | 2"),
        ("Total: 1", "Total: 2"),
        ("Balance due\n1", "Balance due\n2"),
        ("Balance - 1", "Balance - 2"),
        ("Items on this page: 1", "Items on this page: 2"),
        ("Annexure 1", "Annexure 2"),
        ("Due 1/12", "Due 2/12"),
        ("1/12", "2/12"),
        ("(1)", "(2)"),
        ("-1", "-2"),
        ("1.00", "2.00"),
        ("Page 7", "Page 8"),
        ("Page 1.5", "Page 2.5"),
        ("Sheet 1\u00bd mm", "Sheet 2\u00bd mm"),
        ("Sheet 1\u00d74", "Sheet 2\u00d74"),
        ("Page 1-4", "Page 2-4"),
        ("Sheet 1/12mm", "Sheet 2/12mm"),
        ("Northfield report, page 1.", "Northfield report, page 2."),
        ("Annual report | 1", "Annual report | 2"),
        ("Northfield\n1", "Northfield\n2"),
        ("Page no. 1", "Page no. 2"),
        ("Northfield Ltd., Pune", "Northfield Ltd Pune"),
        ("Northfield Cooperative", "Northfield Co-operative"),
        ("NORTHFIELD", "Northfield"),
        ("To day", "Today"),
        ("पहली शाखा", "दूसरी शाखा"),
    ],
)
def test_where_in_doubt_a_line_is_written(first: str, second: str) -> None:
    elements = [footer(first), footer(second, page=2)]

    assert blocks(elements) == [first, second]


@pytest.mark.parametrize(
    ("first", "second"),
    [
        ("Northfield  Ltd,\nPune", "Northfield Ltd, Pune"),
        ("Page 1", "Page 2"),
        ("Page1", "Page2"),
        ("PAGE 1 of 9", "PAGE 2 of 9"),
        ("Page 1| Northfield", "Page 2| Northfield"),
        ("Sheet 1", "Sheet 2"),
        ("Sheet 1/12", "Sheet 2/12"),
        ("पृष्ठ १", "पृष्ठ २"),
        ("पेज 1", "पेज 2"),
        ("পৃষ্ঠা ১", "পৃষ্ঠা ২"),
        ("পাতা ১", "পাতা ২"),
        ("1 of 12", "2 of 12"),
        ("1", "2"),
        ("- 1 -", "- 2 -"),
        ("\u2014 1 \u2014", "\u2014 2 \u2014"),
    ],
)
def test_only_the_pages_own_number_does_not_count(first: str, second: str) -> None:
    elements = [footer(first), footer(second, page=2)]

    # A dash before a figure has a backslash, so that it is shown (#390).
    written = f"\\{first}" if first.startswith("- ") else first
    assert blocks(elements) == [written]


def test_page_numbers_stay_left_out() -> None:
    number = element(ElementType.PAGE_NUMBER, "Page 1", label="number")

    assert to_markdown([number]) == ""


def test_the_lettering_of_a_header_picture_is_no_earlier_copy() -> None:
    picture = element(
        ElementType.PAGE_HEADER, "NORTHFIELD", label="header_image", y=_TOP
    )
    elements = [picture, header("NORTHFIELD", page=2)]

    assert blocks(elements) == [
        "[Figure p1-1 on page 1: content not read, in the header or footer, "
        "its lettering is in the result, not here]",
        "NORTHFIELD",
    ]


def test_a_failed_header_has_the_comment_of_every_failed_element() -> None:
    elements = [failed(header("x")), header("Northfield", page=2)]

    assert blocks(elements) == ["<!-- element p1-1 failed -->", "Northfield"]


def test_an_empty_header_leaves_nothing() -> None:
    assert to_markdown([header(" \n"), header("", page=2)]) == ""


def test_one_page_alone_keeps_its_header_and_footer() -> None:
    elements = [
        header("Northfield"),
        footer("Mill Lane"),
        header("Northfield", page=2),
        footer("Mill Lane", page=2),
    ]

    assert page_markdown(elements, 2) == "Northfield\n\nMill Lane\n"


def test_a_header_is_escaped_as_the_body_is() -> None:
    found = to_markdown([header("<img src=x> [a](http://b)")])

    check_safe(found)


def test_a_footnote_stands_above_the_footer_of_its_page() -> None:
    elements = [
        paragraph("Body."),
        footnote("1. A note."),
        element(ElementType.PAGE_FOOTER, "", label="footer_image", position=7, y=_FOOT),
        footer("Mill Lane"),
    ]

    assert blocks(elements) == [
        "Body.",
        "[Footnote p1-6 on page 1] 1. A note.",
        "[Figure p1-7 on page 1: content not read, in the header or footer]",
        "Mill Lane",
    ]


def test_a_header_stays_above_the_note_of_a_page_with_no_body() -> None:
    elements = [header("Northfield"), footnote("1. A note.")]

    assert blocks(elements) == ["Northfield", "[Footnote p1-6 on page 1] 1. A note."]


# A sentence that runs on over the page.


def test_a_footer_and_a_header_wait_until_the_sentence_has_ended() -> None:
    elements = [
        header("Northfield"),
        paragraph("The committee agreed that the"),
        footnote("1. A note."),
        footer("Mill Lane"),
        header("Annex", page=2),
        paragraph("reserve stands.", page=2),
        paragraph("Another.", page=2, position=4),
    ]

    assert blocks(elements) == [
        "Northfield",
        "The committee agreed that the",
        "reserve stands.",
        "[Footnote p1-6 on page 1] 1. A note.",
        "Mill Lane",
        "Annex",
        "Another.",
    ]


def test_they_wait_past_a_page_that_is_all_one_unfinished_sentence() -> None:
    elements = [
        paragraph("The committee agreed that the"),
        footer("First foot"),
        header("Second head", page=2),
        paragraph("reserve, which the members of the", page=2),
        footer("Second foot", page=2),
        header("Third head", page=3),
        paragraph("society hold, stands.", page=3),
        paragraph("Another.", page=3, position=4),
    ]

    assert blocks(elements) == [
        "The committee agreed that the",
        "reserve, which the members of the",
        "society hold, stands.",
        "First foot",
        "Second head",
        "Second foot",
        "Third head",
        "Another.",
    ]


@pytest.mark.parametrize(
    "between",
    [
        [],
        [element(ElementType.FIGURE, "", label="image", page=2, position=3)],
    ],
    ids=["nothing", "a figure"],
)
def test_they_wait_over_a_page_with_no_paragraph(between: list[Element]) -> None:
    elements = [
        paragraph("The committee agreed that the"),
        footer("First foot"),
        header("Second head", page=2),
        *between,
        footer("Second foot", page=2),
        header("Third head", page=3),
        paragraph("reserve stands.", page=3),
        paragraph("Another.", page=3, position=4),
    ]
    figures = ["[Figure p2-3 on page 2: content not read]"] * len(between)

    assert blocks(elements) == [
        "The committee agreed that the",
        *figures,
        "reserve stands.",
        "First foot",
        "Second head",
        "Second foot",
        "Third head",
        "Another.",
    ]


def test_a_header_above_an_unfinished_sentence_stays_where_it_is() -> None:
    elements = [
        header("Northfield"),
        paragraph("The committee agreed that the"),
        paragraph("reserve stands.", page=2),
    ]

    assert blocks(elements) == [
        "Northfield",
        "The committee agreed that the",
        "reserve stands.",
    ]


def heading(text: str, *, page: int = 1, position: int = 2) -> Element:
    return element(
        ElementType.SECTION_HEADING,
        text,
        label="paragraph_title",
        page=page,
        position=position,
    )


@pytest.mark.parametrize(
    ("end", "start"),
    [
        # A reader can write a full stop that the page does not have.
        ("The work is first referred to a mediator.", "agreed between them."),
        ("Fees are paid to Dr.", "Sen by Friday."),
        ("The members agreed;", "the reserve stands."),
        ("The work was done.", "A new one began."),
    ],
)
def test_no_line_stands_between_the_paragraphs_of_two_pages(
    end: str, start: str
) -> None:
    elements = [
        paragraph(end),
        footer("Initials"),
        header("Credit Union", page=2),
        paragraph(start, page=2),
        paragraph("More.", page=2, position=4),
    ]

    assert blocks(elements) == [end, start, "Initials", "Credit Union", "More."]


@pytest.mark.parametrize(
    ("first", "rest", "more"),
    [
        (
            "यदि कोई ठेकेदार शुल्क जमा नहीं करता",
            "है, तो अनुबंध समाप्त होगा।",
            "इस वर्ष शिकायतें कम हैं।",
        ),
        ("পরীক্ষার সময় রক্তচাপ", "124/82 ছিল।", "রোগী ভালো আছেন।"),
    ],
    ids=["devanagari", "bengali"],
)
def test_a_line_waits_past_the_rest_of_a_sentence_taken_for_a_heading(
    first: str, rest: str, more: str
) -> None:
    elements = [
        paragraph(first),
        footer("Mill Lane"),
        header("Annex", page=2),
        heading(rest, page=2),
        paragraph(more, page=2),
        paragraph("Last.", page=2, position=4),
    ]

    assert blocks(elements) == [
        first,
        f"## {rest}",
        more,
        "Mill Lane",
        "Annex",
        "Last.",
    ]


def test_a_line_in_the_middle_of_a_page_waits_for_the_sentence_to_end() -> None:
    elements = [
        paragraph("The committee agreed that the"),
        footer("Mill Lane", position=4, y=0.5),
        paragraph("reserve stands.", position=5),
        paragraph("Another.", position=6),
    ]

    assert blocks(elements) == [
        "The committee agreed that the",
        "reserve stands.",
        "Mill Lane",
        "Another.",
    ]


def test_lines_keep_their_places_among_headings_and_figures_alone() -> None:
    def figure(page: int) -> Element:
        return element(ElementType.FIGURE, "", label="image", page=page, position=3)

    elements = [
        heading("Statement"),
        figure(1),
        footer("Mill Lane"),
        header("Annex", page=2),
        figure(2),
    ]

    assert blocks(elements) == [
        "## Statement",
        "[Figure p1-3 on page 1: content not read]",
        "Mill Lane",
        "Annex",
        "[Figure p2-3 on page 2: content not read]",
    ]


def table(text: str, *, page: int = 1, position: int = 4) -> Element:
    return element(
        ElementType.TABLE,
        text,
        label="table",
        page=page,
        position=position,
        text_format=TextFormat.MARKDOWN,
    )


def test_a_statements_lines_stand_between_its_tables() -> None:
    elements = [
        header("Northfield Bank"),
        heading("Account statement"),
        paragraph("Account 00417752,"),
        table("| March |"),
        footer("Page 1 of 3", position=8),
        header("Northfield Bank. Account 00417752", page=2),
        table("| April |", page=2),
        footer("Page 2 of 3", page=2),
        header("Northfield Bank. Account 00417752", page=3),
        table("| May |", page=3),
        heading("Summary", page=3, position=5),
        footer("Page 3 of 3", page=3),
    ]

    assert blocks(elements) == [
        "Northfield Bank",
        "## Account statement",
        "Account 00417752,",
        "| March |",
        "Page 1 of 3",
        "Northfield Bank. Account 00417752",
        "| April |",
        "| May |",
        "## Summary",
    ]


@pytest.mark.parametrize(
    ("tables", "expected"),
    [
        ([1], ["| 1 |", "reserve stands.", "Mill Lane", "Annex"]),
        ([2], ["| 2 |", "reserve stands.", "Mill Lane", "Annex"]),
        ([1, 2], ["| 1 |", "Mill Lane", "Annex", "| 2 |", "reserve stands."]),
    ],
    ids=["a table before the break", "a table after it", "a table on each side"],
)
def test_no_line_stands_beside_the_halves_of_a_sentence_around_a_table(
    tables: list[int], expected: list[str]
) -> None:
    elements = [
        paragraph("The committee agreed that the"),
        *(table(f"| {page} |", page=page) for page in tables),
        footer("Mill Lane"),
        header("Annex", page=2),
        paragraph("reserve stands.", page=2, position=5),
    ]

    assert blocks(elements) == ["The committee agreed that the", *expected]


# Words and ends of sentences in three scripts, and ends that are none.
_SCRIPTS = {
    "latin": ("Northfield", "Body", (".", "?", " and the", ";", ",", "")),
    "devanagari": ("नगर निगम", "बैठक", ("।", "॥", " और", ",", ".", "")),
    "bengali": ("হাসপাতাল", "রোগী", ("।", "?", " এবং", ",", ".", "")),
}
_ENDS = (".", "?", "।", "॥")


def _made_up_document(seed: int, script: str) -> list[Element]:
    chance = random.Random(seed)  # noqa: S311 - not for secrets
    head, word, ends = _SCRIPTS[script]
    elements: list[Element] = []
    for page in range(1, chance.randint(2, 7)):
        found: list[tuple[str, str]] = []
        if chance.random() < 0.7:
            found.append(("header", chance.choice([head, f"{head} H{page}"])))
        if chance.random() < 0.2:
            found.append(("heading", f"{word} T{page}"))
        for number in range(chance.choice([0, 1, 1, 2, 3])):
            found.append(("text", f"{word} {page}.{number}{chance.choice(ends)}"))
            if chance.random() < 0.2:
                found.append(("footer", f"{head} M{page}.{number}"))
        for kind in ("table", "figure", "caption"):
            if chance.random() < 0.25:
                place = chance.randint(0, len(found))
                found.insert(place, (kind, f"{kind} {page} |"))
        if chance.random() < 0.4:
            found.append(("footnote", f"Note {page}."))
        if chance.random() < 0.4:
            found.append(("footer_image", ""))
        if chance.random() < 0.7:
            found.append(("footer", chance.choice([f"{head} F", f"{head} F{page}"])))
        for position, (label, text) in enumerate(found, start=1):
            if label == "header":
                elements.append(header(text, page=page, position=position))
            elif label == "footer":
                elements.append(footer(text, page=page, position=position))
            elif label == "text":
                elements.append(paragraph(text, page=page, position=position))
            elif label == "heading":
                elements.append(heading(text, page=page, position=position))
            elif label == "footnote":
                elements.append(footnote(text, page=page, position=position))
            elif label == "table":
                elements.append(table(text, page=page, position=position))
            elif label == "figure":
                elements.append(
                    element(
                        ElementType.FIGURE,
                        "",
                        label="image",
                        page=page,
                        position=position,
                    )
                )
            elif label == "caption":
                elements.append(
                    element(
                        ElementType.CAPTION,
                        text,
                        label="figure_title",
                        page=page,
                        position=position,
                    )
                )
            else:
                elements.append(
                    element(
                        ElementType.PAGE_FOOTER,
                        text,
                        label=label,
                        y=_FOOT,
                        page=page,
                        position=position,
                    )
                )
    return elements


@pytest.mark.parametrize("script", _SCRIPTS)
@pytest.mark.parametrize("seed", range(300))
def test_made_up_documents_lose_no_words_and_gain_lines_alone(
    seed: int, script: str
) -> None:
    elements = _made_up_document(seed, script)
    running = [e for e in elements if e.layout_label in ("header", "footer")]
    written = blocks(elements)
    lines = {e.text for e in running}

    # Every header and footer's words stand in the output.
    assert lines <= set(written)
    # Without the lines of headers and footers it is as if each were a page
    # number, which is left out: nothing else moves.
    number = {"type": ElementType.PAGE_NUMBER, "layout_label": "number"}
    without = [e.model_copy(update=number) if e in running else e for e in elements]
    assert [block for block in written if block not in lines] == blocks(without)
    _no_line_stands_in_a_sentence(elements, written, lines)


def _no_line_stands_in_a_sentence(
    elements: list[Element], written: list[str], lines: set[str | None]
) -> None:
    """A line of a header or footer stands after a paragraph and before the next
    paragraph or heading only on one page, and after the end of a sentence, or
    where a table, figure or caption is before it and one of these, a heading or
    nothing after it."""
    paragraphs = {e.text: e.page for e in elements if e.layout_label == "text"}
    after = dict(paragraphs)
    headings: set[str] = set()
    for e in elements:
        if e.layout_label == "paragraph_title":
            after[f"## {e.text}"] = e.page
            headings.add(f"## {e.text}")
    floats = {e.text for e in elements if e.layout_label in ("table", "figure_title")}
    floats |= {
        f"[Figure {e.id} on page {e.page}: content not read]"
        for e in elements
        if e.layout_label == "image"
    }

    def is_line(block: str) -> bool:
        return block in lines or block.endswith("in the header or footer]")

    for place, block in enumerate(written):
        if block not in lines:
            continue
        before = [one for one in written[:place] if not is_line(one)]
        following = [one for one in written[place:] if not is_line(one)]
        between = not following or following[0] in floats | headings
        if before and before[-1] in floats and between:
            continue
        earlier = [one for one in written[:place] if one in paragraphs]
        later = [one for one in written[place:] if one in after]
        if earlier and later:
            assert paragraphs[earlier[-1]] == after[later[0]], written
            assert earlier[-1].endswith(_ENDS), written


@pytest.mark.parametrize(
    "text",
    [
        "page " + " " * 200_000 + "x",
        "page no. " * 20_000,
        "1 " * 100_000,
        "1" * 200_000,
        "page " + "1" * 200_000,
        ". " * 100_000 + "1",
        "1 of " * 30_000,
        "- " * 100_000,
    ],
)
def test_no_header_takes_long(text: str) -> None:
    elements = [header(text), header(text, page=2)]

    started = time.perf_counter()
    shown_elements(elements)

    assert time.perf_counter() - started < 3
