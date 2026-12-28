"""OTSL, the table notation of PaddleOCR-VL, turned into HTML, strictly."""

import pytest

from slm_ocr.pipeline.otsl import OtslError, otsl_to_html
from slm_ocr.pipeline.table_grid import (
    MAX_CHARACTERS,
    MAX_COLUMNS,
    MAX_PLACES,
    MAX_ROWS,
    Table,
    read_table,
)
from slm_ocr.result import TextFormat


def grid(answer: str) -> Table:
    table = read_table(otsl_to_html(answer), TextFormat.HTML)
    assert table is not None
    return table


def texts(table: Table) -> list[list[str]]:
    return [[cell.text if cell else "" for cell in row] for row in table.grid()]


def test_a_plain_table_is_its_rows_of_cells() -> None:
    assert otsl_to_html("<fcel>a<fcel>b<nl><fcel>c<fcel>d<nl>") == (
        "<table><tr><td>a</td><td>b</td></tr><tr><td>c</td><td>d</td></tr></table>"
    )


def test_cells_merged_across_and_down_keep_their_places() -> None:
    # Two header rows: "Region" spans both, and each year two columns.
    answer = (
        "<fcel>Region<fcel>2025<lcel><fcel>2026<lcel><nl>"
        "<ucel><fcel>First<fcel>Second<fcel>First<fcel>Second<nl>"
        "<fcel>East<fcel>33<fcel>35<fcel>not reported<lcel><nl>"
        "<fcel>West<fcel>7<fcel>8<ucel><xcel><nl>"
    )

    html = otsl_to_html(answer)

    assert html.startswith(
        '<table><tr><td rowspan="2">Region</td><td colspan="2">2025</td>'
        '<td colspan="2">2026</td></tr><tr><td>First</td>'
    )
    assert '<td colspan="2" rowspan="2">not reported</td>' in html
    assert html.endswith("<tr><td>West</td><td>7</td><td>8</td></tr></table>")
    table = grid(answer)
    assert (table.row_count, table.column_count) == (4, 5)
    assert not table.overhanging
    assert not table.clipped
    merged = table.at(3, 4)
    assert merged is not None
    assert (merged.row, merged.column, merged.text) == (2, 3, "not reported")


def test_a_merged_cell_can_cover_whole_rows() -> None:
    answer = "<fcel>a<fcel>b<nl><ucel><ucel><nl><fcel>c<fcel>d<nl>"

    assert otsl_to_html(answer) == (
        '<table><tr><td rowspan="2">a</td><td rowspan="2">b</td></tr><tr></tr>'
        "<tr><td>c</td><td>d</td></tr></table>"
    )
    assert texts(grid(answer)) == [["a", "b"], ["a", "b"], ["c", "d"]]


def test_an_empty_cell_stays_a_cell_and_can_be_merged() -> None:
    answer = "<fcel>a<ecel><fcel><nl><ecel><lcel><fcel>b<nl>"

    assert otsl_to_html(answer) == (
        "<table><tr><td>a</td><td></td><td></td></tr>"
        '<tr><td colspan="2"></td><td>b</td></tr></table>'
    )


def test_the_text_of_a_cell_is_escaped_and_otherwise_kept() -> None:
    answer = r"<fcel> p<n & \(x^2\) <fcel></td><script>alert(1)</script><nl>"

    assert otsl_to_html(answer) == (
        r"<table><tr><td>p&lt;n &amp; \(x^2\)</td>"
        "<td>&lt;/td&gt;&lt;script&gt;alert(1)&lt;/script&gt;</td></tr></table>"
    )


@pytest.mark.parametrize(
    ("text", "written"),
    [
        ("1,200<sup>2</sup>", "1,200<sup>2</sup>"),
        ("H<sub>2</sub>O", "H<sub>2</sub>O"),
        ("<s>850</s> <del>900</del>", "<s>850</s> <del>900</del>"),
        ("x<sup><s>1</s></sup>", "x<sup><s>1</s></sup>"),
        # A tag with no partner, or across another, stays printed characters.
        ("a<sup>b", "a&lt;sup&gt;b"),
        ("</s>a<s>", "&lt;/s&gt;a&lt;s&gt;"),
        ("<s><sup>x</s></sup>", "&lt;s&gt;<sup>x&lt;/s&gt;</sup>"),
        ("<sup id=1>2</sup>", "&lt;sup id=1&gt;2&lt;/sup&gt;"),
        ("&lt;sup&gt;2", "&amp;lt;sup&amp;gt;2"),
    ],
)
def test_the_tags_that_raise_lower_or_strike_out_text_are_kept(
    text: str, written: str
) -> None:
    assert otsl_to_html(f"<fcel>{text}<nl>") == (
        f"<table><tr><td>{written}</td></tr></table>"
    )


def test_space_around_the_answer_is_not_part_of_it() -> None:
    assert otsl_to_html("\n <fcel>a<nl>\n") == "<table><tr><td>a</td></tr></table>"


@pytest.mark.parametrize(
    ("answer", "reason"),
    [
        ("", "no table token"),
        ("Region 2025 2026 North 12 15", "no table token"),
        ("Here is the table: <fcel>a<nl>", "text before its first token"),
        # Cut off: in a row, or after one.
        ("<fcel>a<fcel>b<nl><fcel>c", "last row is not ended"),
        ("<fcel>a<fcel>b<nl><fcel>c<fc", "last row is not ended"),
        ("<fcel>a<fcel>b", "last row is not ended"),
        # Ragged.
        ("<fcel>a<fcel>b<nl><fcel>c<nl>", "rows are not of one length"),
        ("<fcel>a<nl><fcel>b<fcel>c<nl>", "rows are not of one length"),
        ("<nl>", "a row has no cell"),
        ("<fcel>a<nl><nl>", "a row has no cell"),
        # Text that no cell takes.
        ("<fcel>a<ecel>b<nl>", "text where no cell takes it"),
        ("<fcel>a<lcel>b<nl>", "text where no cell takes it"),
        ("<fcel>a<nl>b", "text where no cell takes it"),
        # A part of a merged cell with no cell to belong to.
        ("<lcel><fcel>a<nl>", "belongs to no cell"),
        ("<ucel><fcel>a<nl>", "belongs to no cell"),
        ("<fcel>a<fcel>b<nl><fcel>c<xcel><nl>", "belongs to no cell"),
        ("<fcel>a<lcel><nl><ucel><fcel>b<nl>", "not a rectangle"),
        ("<fcel>a<lcel><nl><ucel><lcel><nl>", "not a rectangle"),
        ("<fcel>a<lcel><nl><fcel>b<xcel><nl>", "belongs to no cell"),
        # Nothing was read of it.
        ("<ecel><ecel><nl>", "no cell has text"),
        ("<fcel> <nl>", "no cell has text"),
    ],
)
def test_what_is_not_one_whole_table_is_refused_with_its_reason(
    answer: str, reason: str
) -> None:
    with pytest.raises(OtslError, match=reason):
        otsl_to_html(answer)


def test_a_reason_quotes_nothing_of_the_answer() -> None:
    with pytest.raises(OtslError) as raised:
        otsl_to_html("<fcel>confidential<lcel>secret<nl>")

    assert "confidential" not in str(raised.value)
    assert "secret" not in str(raised.value)


@pytest.mark.parametrize(
    "answer",
    [
        "<fcel>" + "a" * MAX_CHARACTERS + "<nl>",
        "<fcel>a" + "<lcel>" * MAX_COLUMNS + "<nl>",
        "<fcel>a<nl>" * (MAX_ROWS + 1),
        ("<fcel>a" * MAX_COLUMNS + "<nl>") * (MAX_PLACES // MAX_COLUMNS + 1),
    ],
    ids=["characters", "columns", "rows", "places"],
)
def test_a_table_larger_than_is_read_is_refused(answer: str) -> None:
    with pytest.raises(OtslError, match="too large"):
        otsl_to_html(answer)


@pytest.mark.parametrize(
    ("answer", "rows", "columns"),
    [
        # One cell over every place there may be.
        (
            "<fcel>a"
            + "<lcel>" * (MAX_COLUMNS - 1)
            + "<nl>"
            + ("<ucel>" + "<xcel>" * (MAX_COLUMNS - 1) + "<nl>")
            * (MAX_PLACES // MAX_COLUMNS - 1),
            MAX_PLACES // MAX_COLUMNS,
            MAX_COLUMNS,
        ),
        ("<fcel>a<nl>" * MAX_ROWS, MAX_ROWS, 1),
    ],
    ids=["one merged cell", "rows"],
)
def test_a_table_at_the_limits_is_read_as_the_grid_reads_it(
    answer: str, rows: int, columns: int
) -> None:
    table = grid(answer)

    assert (table.row_count, table.column_count) == (rows, columns)


def test_a_table_whose_html_is_longer_than_is_read_is_refused() -> None:
    # Fewer characters as answered than the limit, and more as HTML.
    answer = ("<fcel>a" * 10 + "<nl>") * MAX_ROWS
    assert len(answer) <= MAX_CHARACTERS

    with pytest.raises(OtslError, match="too large"):
        otsl_to_html(answer)
