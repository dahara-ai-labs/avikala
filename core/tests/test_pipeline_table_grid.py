"""A table as a grid: rows and cells with their spans resolved."""

import time

import pytest

from slm_ocr.pipeline.table_grid import MAX_CHARACTERS, Table, read_table
from slm_ocr.result import TextFormat


def read(html: str) -> Table:
    table = read_table(html, TextFormat.HTML)
    assert table is not None
    return table


def texts(table: Table) -> list[list[str | None]]:
    return [[cell and cell.text for cell in row] for row in table.grid()]


def test_cells_have_their_row_column_text_and_whether_they_are_headers() -> None:
    table = read(
        "<table><caption>Costs</caption><thead><tr><td>Item</td><td>EUR</td></tr>"
        "</thead><tbody><tr><th>Rent</th><td> 1 200 </td></tr></tbody></table>"
    )

    assert [(c.row, c.column, c.text, c.header) for c in table.cells] == [
        (0, 0, "Item", True),
        (0, 1, "EUR", True),
        (1, 0, "Rent", True),
        (1, 1, "1 200", False),
    ]
    assert (table.row_count, table.column_count, table.header_rows) == (2, 2, 1)
    assert table.caption == "Costs"


def test_spans_are_resolved() -> None:
    table = read(
        '<table><tr><th rowspan="2">a</th><th colspan="2">b</th></tr>'
        "<tr><th>c</th><th>d</th></tr><tr><td>1</td><td>2</td><td>3</td></tr></table>"
    )

    assert texts(table) == [["a", "b", "b"], ["a", "c", "d"], ["1", "2", "3"]]
    assert table.widths == (3, 3, 3)
    assert table.header_rows == 2
    assert table.at(1, 0) is table.at(0, 0)
    assert table.at(9, 0) is None


def test_the_header_rows_end_at_a_row_with_no_cell() -> None:
    table = read("<table><tr><th>a</th></tr><tr></tr><tr><th>b</th></tr></table>")

    assert table.header_rows == 1
    assert read("<table><tr><th>a</th></tr></table>").header_rows == 1


def test_a_row_can_be_shorter_than_another() -> None:
    table = read("<table><tr><td>a</td><td>b</td></tr><tr><td>c</td></tr></table>")

    assert texts(table) == [["a", "b"], ["c", None]]
    assert table.widths == (2, 1)


def test_a_rowspan_past_the_last_row_is_cut_to_it_and_noted() -> None:
    table = read('<table><tr><td rowspan="3">a</td><td>b</td></tr></table>')

    assert table.row_count == 1
    assert table.cells[0].row_span == 1
    assert table.overhanging == (0,)


def test_a_span_of_zero_is_one() -> None:
    table = read('<table><tr><td rowspan="0" colspan="0">a</td></tr></table>')

    assert (table.row_count, table.column_count) == (1, 1)


def test_a_span_over_a_cell_from_above_is_clipped_and_noted() -> None:
    table = read(
        "<table><tr><td>x</td><td rowspan='2'>b</td></tr>"
        "<tr><td colspan='2'>c</td></tr></table>"
    )

    assert texts(table) == [["x", "b"], ["c", "b"]]
    assert table.clipped == (1,)
    assert read('<table><tr><td colspan="2">a</td></tr></table>').clipped == ()


def test_rows_and_cells_without_their_end_tags_are_still_parted() -> None:
    table = read("<table><tr><td>a<td>b<tr><td>c<td>d</table>")

    assert texts(table) == [["a", "b"], ["c", "d"]]


def test_a_cell_outside_a_row_starts_one() -> None:
    table = read("<table><td>a</td><td>b</td></table>")

    assert texts(table) == [["a", "b"]]


def test_a_table_inside_a_cell_is_the_text_of_the_cell() -> None:
    table = read(
        "<table><tr><td>a<table><tr><td>b</td><td>c</td></tr></table></td>"
        "<td>d</td></tr></table>"
    )

    assert texts(table) == [["a b c", "d"]]


def test_the_text_between_cells_and_of_dropped_tags_is_handled() -> None:
    table = read("<table> x <tr> y <td><b>bo</b>ld &amp; <br>new</td></tr> z </table>")

    assert texts(table) == [["bold & new"]]


def test_a_space_that_does_not_break_a_line_stays_as_read() -> None:
    table = read("<table><tr><td>\n1&nbsp;265\t </td></tr></table>")

    assert table.cells[0].text == "1\u00a0265"


def test_a_markdown_table() -> None:
    table = read_table(
        "Costs\n| Item | EUR |\n|:-----|----:|\n| a \\| b | 1 |\n| c |\n\nafter",
        TextFormat.MARKDOWN,
    )

    assert table is not None
    assert texts(table) == [["Item", "EUR"], ["a | b", "1"], ["c", None]]
    assert table.header_rows == 1
    assert [cell.header for cell in table.cells] == [True, True, False, False, False]


def test_a_markdown_table_without_outer_pipes() -> None:
    table = read_table("a | b\n--|--\n1 | 2", TextFormat.MARKDOWN)

    assert table is not None
    assert texts(table) == [["a", "b"], ["1", "2"]]


@pytest.mark.parametrize(
    ("text", "text_format"),
    [
        ("", TextFormat.HTML),
        ("<table></table>", TextFormat.HTML),
        ("<table><tr></tr></table>", TextFormat.HTML),
        ("no table here", TextFormat.MARKDOWN),
        ("$x$", TextFormat.LATEX),
        ("x" * (MAX_CHARACTERS + 1), TextFormat.HTML),
        ('<table><tr><td colspan="9999">a</td></tr></table>', TextFormat.HTML),
        ("<table>" + "<tr><td>a</td></tr>" * 2001 + "</table>", TextFormat.HTML),
        (
            "<table><tr>"
            + '<td rowspan="999">a</td>' * 150
            + "</tr>"
            + "<tr></tr>" * 998
            + "</table>",
            TextFormat.HTML,
        ),
        ("<table><tr>" + "<td>a</td>" * 201 + "</tr></table>", TextFormat.HTML),
        ("|a|\n|-|\n" + "|b|\n" * 2001, TextFormat.MARKDOWN),
        ("|" + "a|" * 201 + "\n|" + "-|" * 201, TextFormat.MARKDOWN),
    ],
)
def test_what_holds_no_table_or_too_large_a_one_gives_none(
    text: str, text_format: TextFormat
) -> None:
    assert read_table(text, text_format) is None


def test_reading_markup_takes_time_in_proportion_to_its_length() -> None:
    # An end tag of an element that is not open is looked for among all that
    # are, which once took seconds.
    html = "<table><tr><td>" + "<td>" * 25_000 + "</tr>" * 19_000
    started = time.process_time()

    read_table(html, TextFormat.HTML)

    assert time.process_time() - started < 2


@pytest.mark.parametrize(
    "html",
    [
        "<table>" * 20_000,
        "<table><tr><td>" + "<td>" * 30_000 + "</caption>" * 8_000,
        "<table><![x[y]]><!-- <tr><?pi <!DOCTYPE",
        "<table><tr><td colspan='x' rowspan='-1'>a</td></tr></table>",
        "</td></tr></table></table><td>",
        "<table><caption>a<table><caption>b</table></table>",
        "<<<<<<>>>>>&#0;&#x110000;",
        "<table><tr><td>\x00\x1b[2J</td></tr></table>",
    ],
)
def test_hostile_markup_is_read_or_refused(html: str) -> None:
    table = read_table(html, TextFormat.HTML)

    assert table is None or table.row_count >= 1


@pytest.mark.parametrize(
    ("html", "left_out"),
    [
        ("<table><tr><td>a</td></tr></table>", ()),
        (
            "<table><caption>c</caption>\n<tr>\n<td>a</td>\n</tr>\n</table>",
            (),
        ),
        ("<table><tr><td>a</td></tr></table>\nIn thousands.", ("In thousands.",)),
        (
            "<table>before<tr>between<td>a</td>after</tr></table>",
            ("before\nbetween", "after"),
        ),
    ],
)
def test_text_of_html_that_no_cell_holds_is_listed(
    html: str, left_out: tuple[str, ...]
) -> None:
    assert read(html).left_out == left_out


@pytest.mark.parametrize(
    ("markdown", "left_out"),
    [
        ("| A |\n|---|\n| 1 |\n", ()),
        ("Amounts in EUR\n\n| A |\n|---|\n| 1 |", ("Amounts in EUR",)),
        # Lines that follow one another are one piece.
        ("| A |\n|---|\n| 1 |\n\n| 2 |\n| 3 |", ("| 2 |\n| 3 |",)),
        ("| A |\n|---|\n| 1 |\n\na\n\nb", ("a", "b")),
        (
            "| A |\n|---|\n| 1 |\n\n| B |\n|---|\n| 2 |\n  total below  ",
            ("| B |\n|---|\n| 2 |\ntotal below",),
        ),
    ],
)
def test_lines_of_markdown_outside_its_first_table_are_listed(
    markdown: str, left_out: tuple[str, ...]
) -> None:
    table = read_table(markdown, TextFormat.MARKDOWN)

    assert table is not None
    assert table.left_out == left_out


@pytest.mark.parametrize(
    ("cell", "text"),
    [
        ("12<br>500", "12\n500"),
        ("12\n500", "12\n500"),
        ("<p>12</p><p>500</p>", "12\n500"),
        ("12<sup>1</sup>", "12^1"),
        ("<table><tr><td>12</td><td>500</td></tr></table>", "12\n500"),
        # Only between digits does a break keep two things apart here.
        ("Held<br>at 12<br>noon", "Held at 12 noon"),
        ("m<sup>2</sup>", "m^2"),
        ("CO<sub>2</sub> 5", "CO_2 5"),
        ("1 265", "1 265"),
    ],
)
def test_a_line_break_between_two_digits_stays(cell: str, text: str) -> None:
    table = read(f"<table><tr><td>{cell}</td></tr></table>")

    assert table.cells[0].text == text
