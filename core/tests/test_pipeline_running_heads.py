"""Which running headers and footers the Markdown leaves out (C22, C27).

Every document here is made up.
"""

import itertools
import random
import time

import pytest

from avikala.pipeline.markdown import page_markdown, shown_elements, to_markdown
from avikala.result import Element, ElementError, ElementStatus, ElementType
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
) -> Element:
    return Element(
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
        "Registered office: 4 Mill Lane",
        "Two.",
    ]


def test_a_header_that_no_earlier_page_had_is_written_on_a_later_page() -> None:
    elements = [
        paragraph("One."),
        header("Annex: rates", page=2),
        paragraph("Two.", page=2),
    ]

    assert blocks(elements) == ["One.", "Annex: rates", "Two."]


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

    assert blocks(elements) == [first]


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


def _made(label: str, text: str, *, page: int, position: int) -> Element:
    if label == "header":
        return header(text, page=page, position=position)
    if label == "footer":
        return footer(text, page=page, position=position)
    if label == "text":
        return paragraph(text, page=page, position=position)
    if label == "footnote":
        return footnote(text, page=page, position=position)
    return element(
        ElementType.PAGE_FOOTER,
        text,
        label="footer_image",
        y=_FOOT,
        page=page,
        position=position,
    )


def _made_up_document(seed: int) -> list[Element]:
    chance = random.Random(seed)  # noqa: S311 - not for secrets
    elements: list[Element] = []
    for page in range(1, chance.randint(2, 6)):
        found: list[tuple[str, str]] = []
        if chance.random() < 0.7:
            found.append(("header", chance.choice(["Northfield", f"Head {page}"])))
        for number in range(chance.choice([0, 1, 1, 2, 3])):
            end = chance.choice([".", " and the"])
            found.append(("text", f"Body {page}.{number}{end}"))
        if chance.random() < 0.4:
            found.append(("footnote", f"Note {page}."))
        if chance.random() < 0.4:
            found.append(("footer_image", ""))
        if chance.random() < 0.7:
            found.append(("footer", chance.choice(["Mill Lane", f"Foot {page}"])))
        for position, (label, text) in enumerate(found, start=1):
            elements.append(_made(label, text, page=page, position=position))
    return elements


@pytest.mark.parametrize("seed", range(300))
def test_made_up_documents_lose_no_words_and_gain_lines_alone(seed: int) -> None:
    elements = _made_up_document(seed)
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
    # None stands inside a sentence that runs over to a later page.
    body = [e for e in elements if e.layout_label == "text"]
    for before, after in itertools.pairwise(body):
        first, second = before.text or "", after.text or ""
        if before.page < after.page and first.endswith(" and the"):
            start = written.index(first)
            end = written.index(second)
            assert not lines & set(written[start:end])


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
