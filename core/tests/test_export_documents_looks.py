"""How an HTML or Word file of a document looks and holds up: figures, tables
read from the right, a narrow screen, fonts, lists, and texts made to take long
(#386)."""

import re
import time
from collections.abc import Callable
from xml.etree import ElementTree

import pytest

from avikala.pipeline import table_grid
from avikala.pipeline.export_docx import to_docx
from avikala.pipeline.export_html import to_html
from document_export_support import (
    W,
    body,
    element,
    paragraphs,
    parts,
    png,
    result_of,
    visible,
)
from export_support import html as table_html

TEXT_WIDTH = 9638  # Of an A4 page with margins of 2 cm, in twentieths of a point.


def files(*elements: dict[str, object]) -> tuple[str, bytes]:
    result = result_of(*elements)
    return to_html(result).decode(), to_docx(result)


def table(text: str) -> tuple[str, bytes]:
    return files(element(text, "table"))


def word_table(document: bytes) -> ElementTree.Element:
    found = body(document).find(f"{W}tbl")
    assert found is not None
    return found


def aligned(document: bytes) -> list[list[bool]]:
    """Whether each cell of each row of the first table stands to the right."""
    made: list[list[bool]] = []
    for row in word_table(document).findall(f"{W}tr"):
        made.append(
            [
                (side := cell.find(f"{W}p/{W}pPr/{W}jc")) is not None
                and side.get(f"{W}val") == "right"
                for cell in row.findall(f"{W}tc")
            ]
        )
    return made


def test_figures_and_the_headings_over_them_stand_to_the_right() -> None:
    text = table_html(
        ["Item", "Date", "Amount"],
        ["Rent A-101", "02 Mar 2025", "1,200.00"],
        ["Rates", "03 Mar 2025", "(45.00) Cr"],
        ["Water", "04 Mar 2025", "१,२३४"],
        ["Total", "", "2,389.00"],
        head=1,
    ).replace(">2,389.00<", ">2,389.00<sup>a</sup><")
    page, document = table(text)
    right = re.findall(r'<t[dh][^>]*class="[^"]*figure[^"]*"[^>]*>(.*?)</t[dh]>', page)
    assert right == [
        "Amount",
        "1,200.00",
        "(45.00) Cr",
        "१,२३४",
        "2,389.00<sup>a</sup>",
    ]
    assert "th.figure, td.figure { text-align: right; }" in page
    assert aligned(document) == [[False, False, True]] * 5


def test_words_that_close_a_column_of_an_invoice_move_no_figure() -> None:
    text = table_html(
        ["Item", "Qty", "Unit price", "Amount"],
        ["Bolt", "4", "2.50", "10.00"],
        ["Nut", "10", "0.40", "4.00"],
        ["Pin", "1", "7.00", "7.00"],
        ["Cam", "2", "6.00", "12.00"],
        ["", "", "Subtotal", "33.00"],
        ["", "", "VAT 20 %", "6.60"],
        ["", "", "Total", "39.60"],
        head=1,
    )
    page, document = table(text)

    right = re.findall(r'<t[dh][^>]*class="[^"]*figure[^"]*"[^>]*>(.*?)</t[dh]>', page)
    assert {"Unit price", "2.50", "0.40", "7.00", "6.00"} <= set(right)
    assert not {"Item", "Subtotal", "VAT 20 %", "Total", "Bolt"} & set(right)
    stands = aligned(document)
    assert [row[2] for row in stands] == [True] * 5 + [False] * 3
    assert [row[0] for row in stands] == [False] * 8
    assert [row[3] for row in stands] == [True] * 8


def test_a_column_that_is_mostly_words_is_not_one_of_figures() -> None:
    page, document = table(table_html(["Count"], ["7"], ["seven"], ["eight"], head=1))
    # Its figure stands right all the same, and its words and heading left.
    assert re.findall(r'class="figure[^"]*"[^>]*>(.*?)</t', page) == ["7"]
    assert aligned(document) == [[False], [True], [False], [False]]


def test_a_table_read_from_the_right_is_mirrored() -> None:
    page, document = table(
        table_html(["تفصیل", "رقم"], ["کرایہ", "1,200"], ["پانی", "-45"], head=1)
    )
    assert '<table dir="rtl">' in page
    assert '<div class="scroll" dir="rtl">' in page
    # A figure is read from the left, whatever its table is.
    assert re.search(r'<td class="figure" dir="ltr">-45</td>', page)
    assert word_table(document).find(f"{W}tblPr/{W}bidiVisual") is not None
    assert aligned(document) == [[False, False], [False, True], [False, True]]


def test_a_table_with_little_from_the_right_is_not_mirrored() -> None:
    page, document = table(table_html(["Name", "Note"], ["Ravi", "ठीक"], ["x", "رقم"]))
    assert '<table dir="rtl">' not in page
    assert word_table(document).find(f"{W}tblPr/{W}bidiVisual") is None


def test_words_and_codes_are_not_broken_on_a_narrow_screen() -> None:
    long = "Card takings for the week, unit A-101, 09-00-41"
    page, _ = table(table_html([long, "A-101", "1,200"]))
    assert ".figure, .short { white-space: nowrap; }" in page
    assert ".words { min-width: 11ch; }" in page
    assert 'class="words"' in page
    assert re.search(r'<td class="short" dir="auto">A-101</td>', page)
    assert '<span class="nobreak">A-101,</span>' in page
    assert '<span class="nobreak">09-00-41</span>' in page
    # A shade at an edge says that there is more of the table there.
    assert "no-repeat local" in page
    assert "no-repeat scroll" in page


def test_a_picture_is_not_tiny_nor_drawn_far_past_its_size() -> None:
    result = result_of(element("", "figure", element_id="p1-1"))
    for width, least in ((900, 1350), (60, 90)):
        page = to_html(result, pictures={"p1-1": png(width, 20)}).decode()
        assert f"min-width:min(240px,100%,{least}px)" in page


def test_the_lines_of_a_file_name_pages_and_no_ids() -> None:
    page, document = files(
        element("", "figure", element_id="p1-1", label="seal"),
        element("in it", "figure", element_id="p1-2"),
        element("", "page_header", element_id="p1-3", label="header_image"),
        element(None, element_id="p1-4"),
        element(None, "footnote", element_id="p1-5"),
    )
    for text in (
        visible(page),
        "\n".join(one for _, one in paragraphs(document)),
    ):
        assert "A seal on page 1 was not read." in text
        assert "The text that follows is its lettering." in text
        assert "End of the picture's lettering." in text
        assert "in the header or footer of page 1 was not read." in text
        assert "This part of page 1 was not read." in text
        assert "[Footnote, page 1: not read]" in text
        assert not re.search(r"p[0-9]+-[0-9]", text)


def test_a_line_under_a_picture_that_is_there_says_above() -> None:
    result = result_of(element("", "figure", element_id="p1-1", label="chart"))
    pictures = {"p1-1": png()}
    page = to_html(result, pictures=pictures).decode()
    assert "The chart above was not read." in page
    document = to_docx(result, pictures=pictures)
    assert ("Line", "The chart above was not read.") in paragraphs(document)


def test_word_cells_have_room_and_a_wide_table_fills_the_text() -> None:
    _, document = table(table_html(["a", "b", "c", "d"], ["1", "2", "3", "4"]))
    found = word_table(document)
    margins = found.find(f"{W}tblPr/{W}tblCellMar")
    assert margins is not None
    assert {side.tag.removeprefix(W): side.get(f"{W}w") for side in margins} == {
        "top": "28",
        "left": "85",
        "bottom": "28",
        "right": "85",
    }
    width = found.find(f"{W}tblPr/{W}tblW")
    assert width is not None
    assert (width.get(f"{W}w"), width.get(f"{W}type")) == (str(TEXT_WIDTH), "dxa")


def test_an_empty_place_of_a_word_table_is_as_high_as_its_cells() -> None:
    _, document = table(table_html(["a", "b"], ["c"]))
    for cell in word_table(document).iter(f"{W}tc"):
        style = cell.find(f"{W}p/{W}pPr/{W}pStyle")
        assert style is not None
        assert style.get(f"{W}val") == "Cell"


def test_two_marks_one_after_the_other_are_not_read_as_one_number() -> None:
    page, document = table("<table><tr><td>$x^2$<sup>1</sup></td></tr></table>")
    for text in (visible(page), "\n".join(one for _, one in paragraphs(document))):
        assert "x^{2}^1" in text
        assert "x^21" not in text
    assert "<sup>21</sup>" not in page


def test_a_row_of_dashes_of_a_large_table_of_markdown_is_kept(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(table_grid, "MAX_ROWS", 1)
    text = "| a | b |\n|---|---|\n| - | - |\n| 1 | 2 |"
    page, document = files(element(text, "table", text_format="markdown"))
    assert "-\t-" in page
    xml = parts(document)["word/document.xml"].decode()
    assert xml.count("<w:tab/>") == 3
    assert "---" not in xml


def widths(document: bytes) -> list[int]:
    columns = word_table(document).findall(f"{W}tblGrid/{W}gridCol")
    return [int(column.get(f"{W}w", "0")) for column in columns]


def test_the_columns_of_a_word_table_are_as_wide_as_what_is_in_them() -> None:
    long = "A description that goes on over more than one line " * 3
    _, document = table(table_html([long, "1,234,567.00", "No"]))
    text, figure, mark = widths(document)
    assert text > 3 * figure > 3 * mark
    # A figure has the room for all of it.
    assert figure >= len("1,234,567.00") * 100
    _, narrow = table(table_html(["a", "b"]))
    assert sum(widths(narrow)) < TEXT_WIDTH / 2


def test_word_names_its_fonts_and_holds_none() -> None:
    _, document = files(element("नमस्ते বাংলা اردو"))
    held = parts(document)
    fonts = held["word/fontTable.xml"].decode()
    for name, other in (
        ("Arial", "Helvetica"),
        ("Mangal", "Devanagari Sangam MN"),
        ("Vrinda", "Bangla Sangam MN"),
    ):
        assert f'<w:font w:name="{name}"><w:altName w:val="{other}"/>' in fonts
    styles = held["word/styles.xml"].decode()
    normal = styles[styles.index('w:styleId="Normal"') :]
    assert 'w:ascii="Arial"' in normal[: normal.index("</w:style>")]
    xml = held["word/document.xml"].decode()
    for font in ("Mangal", "Vrinda", "Arial"):
        assert f'<w:rFonts w:cs="{font}"/>' in xml
    assert "fontTable.xml" in held["word/_rels/document.xml.rels"].decode()
    assert "/word/fontTable.xml" in held["[Content_Types].xml"].decode()
    assert not [name for name in held if name.startswith("word/fonts")]


def test_an_item_read_from_the_right_stands_at_the_right_in_every_browser() -> None:
    page, _ = files(element("اردو", "list_item"))
    assert "li { text-align: start; }" in page


@pytest.mark.parametrize(
    "text",
    ["- apples", "• pears", "apples"],
)
def test_a_bullet_stands_for_a_sign_that_is_surely_one(text: str) -> None:
    page, _ = files(element(text, "list_item"))
    assert re.search(r"<li[^>]*>(apples|pears)</li>", page)


def test_stars_that_are_one_after_another_are_bullets() -> None:
    page, _ = files(
        element("* apples", "list_item", element_id="p1-1"),
        element("* pears", "list_item", element_id="p1-2"),
        element("+ one\n+ two", "other", element_id="p1-3", text_format="markdown"),
    )
    assert re.findall(r"<li[^>]*>(.*?)</li>", page) == [
        "apples",
        "pears",
        "one",
        "two",
    ]


def test_strong_marks_of_a_page_are_taken_and_runs_of_signs_are_not() -> None:
    text = "a **b** and __c d__, x__y__z, **** 1234, ******** and ________"
    page, _ = files(element(text, "other", text_format="markdown"))
    assert "a b and c d, x__y__z, **** 1234, ******** and ________" in visible(page)


def test_a_line_of_signs_is_no_list() -> None:
    page, _ = files(element("* * *\n\n- - -", "other", text_format="markdown"))
    assert "<li" not in page
    assert "* * *" in visible(page)
    assert "- - -" in visible(page)


def test_a_table_that_is_only_a_caption_is_not_said_to_be_too_large() -> None:
    page, document = table("<table><caption>Nothing to show</caption></table>")
    for text in (visible(page), "\n".join(one for _, one in paragraphs(document))):
        assert "Nothing to show" in text
        assert "too large" not in text


def test_a_table_past_words_columns_keeps_each_value_in_its_column() -> None:
    first = "".join(f"<td>c{n}</td>" for n in range(1, 64))
    text = (
        f"<table><tr><td rowspan='2'>tall</td>{first}</tr>"
        "<tr><td>under c1</td></tr>"
        "<tr><td colspan='3'>wide</td><td>fourth</td></tr></table>"
    )
    _, document = table(text)
    lines = next(one for style, one in paragraphs(document) if style == "Code")
    xml = parts(document)["word/document.xml"].decode()
    assert "too large" not in lines
    # A tab for each place, those a cell from above or the left covers too.
    code = xml[xml.index('<w:pStyle w:val="Code"/>') :]
    second = code.split("<w:br/>")[1]
    assert second.index("<w:tab/>") < second.index("under c1")
    third = code.split("<w:br/>")[2]
    assert third.split("fourth")[0].count("<w:tab/>") == 3


@pytest.mark.parametrize("number", [32_767, 32_768, 400_001])
def test_a_number_past_what_word_counts_to_is_written(number: int) -> None:
    _, document = files(element(f"{number}. item", "list_item"))
    numbering = parts(document)["word/numbering.xml"].decode()
    starts = [int(n) for n in re.findall(r'startOverride w:val="(\d+)"', numbering)]
    if number <= 32_767:
        assert starts == [number]
    else:
        assert starts == []
        assert ("", f"{number}. item") in paragraphs(document)


# Texts that a reader takes long over if it looks back from every place.
SLOW: dict[str, Callable[[int], str]] = {
    "a heading of spaces": lambda n: "# a" + " " * n + "x",
    "a heading of marks": lambda n: "# a" + " #" * n + "x",
    "strong marks never closed": lambda n: "**a " * n,
    "underscores never closed": lambda n: "__a " * n,
    "blocks of code never closed": lambda n: "```x\n" * n,
    "blocks in an item never closed": lambda n: "- a\n" + "  ```x\n" * n,
    "dollars": lambda n: "$a " * n,
    "rounds": lambda n: r"\(a " * n,
    "squares": lambda n: r"\[a " * n,
    "words of formulas": lambda n: r"$\text{" * n + "$",
    "commands that take commands": lambda n: "$" + r"\bar" * n + "$",
    "many tables": lambda n: "| a |\n|---|\n| b |\n\n" * (n // 4),
    "tables never closed": lambda n: "<table>" * n,
}


@pytest.mark.parametrize("size", [5_000, 40_000])
@pytest.mark.parametrize("made", SLOW)
@pytest.mark.parametrize("kind", ["other", "table"])
def test_no_text_takes_long(made: str, size: int, kind: str) -> None:
    if kind == "table" and "tables" not in made:
        pytest.skip("the text of a page")
    result = result_of(element(SLOW[made](size), kind, text_format="markdown"))
    started = time.perf_counter()
    to_html(result)
    to_docx(result)
    # Far more than it takes, and far less than a square of the size would.
    assert time.perf_counter() - started < 20
