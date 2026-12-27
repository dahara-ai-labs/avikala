"""The checks of a table's shape and of the totals it states."""

import pytest

from slm_ocr.pipeline.table_check import (
    Answer,
    Reason,
    Sums,
    TableChecked,
    check_result,
    check_table,
    summarise,
)
from slm_ocr.pipeline.table_grid import read_table
from slm_ocr.result import Result, TextFormat


def table_of(*rows: str, head: str = "") -> str:
    """A table with a row for each of ``rows``, its cells parted by ``|``."""

    def row(cells: str, tag: str) -> str:
        return (
            "<tr>"
            + "".join(f"<{tag}>{cell}</{tag}>" for cell in cells.split("|"))
            + "</tr>"
        )

    header = f"<thead>{row(head, 'th')}</thead>" if head else ""
    return f"<table>{header}{''.join(row(cells, 'td') for cells in rows)}</table>"


def checked(html: str) -> TableChecked:
    table = read_table(html, TextFormat.HTML)
    assert table is not None
    return check_table(table)


def reasons(html: str) -> list[tuple[Reason, tuple[int, ...]]]:
    return [(found.reason, found.rows) for found in checked(html).findings]


def answers(html: str) -> list[tuple[int, int, Answer]]:
    return [(total.row, total.column, total.answer) for total in checked(html).totals]


# Shape.


def test_a_sound_table_has_no_finding() -> None:
    html = table_of("Rent|100|200", "Water|5|6", head="Item|2023|2024")

    assert checked(html) == TableChecked(findings=(), totals=())


def test_a_row_shorter_or_longer_than_most() -> None:
    html = table_of("a|1|2", "b|1", "c|1|2", "d|1|2|3", "e|1|2")

    assert reasons(html) == [(Reason.ROW_LENGTH, (2,)), (Reason.ROW_LENGTH, (4,))]
    [first, _] = checked(html).findings
    assert (first.expected, first.found) == ("3 columns", "2 columns")


def test_rows_with_no_common_length_are_one_finding() -> None:
    html = table_of("a|1", "b|1|2", "c|1|2|3", "d|1|2|3|4")

    assert reasons(html) == [(Reason.ROW_LENGTH, (1, 2, 3))]


def test_a_header_that_does_not_fit_the_body() -> None:
    html = table_of("a|1|2", "b|3|4", head="2023|2024")

    assert reasons(html) == [(Reason.HEADER_MISMATCH, (1,))]


def test_a_short_last_row_is_a_table_cut_off() -> None:
    html = table_of("a|1|2", "b|3|4", "c|5")

    assert reasons(html) == [(Reason.CUT_OFF, (3,))]


def test_a_table_that_does_not_end_or_spans_past_its_end_is_cut_off() -> None:
    assert reasons("<table><tr><td>a</td><td>1</td></tr>") == [(Reason.CUT_OFF, (1,))]
    assert reasons(
        '<table><tr><td rowspan="3">a</td><td>1</td></tr><tr><td>2</td></tr></table>'
    ) == [(Reason.CUT_OFF, (1,))]


@pytest.mark.parametrize(
    "html",
    [
        # Section and note rows, with one cell each, and an empty row.
        table_of("Assets", "a|1|2", "b|3|4", "Audited figures only."),
        "<table><tr><td>a</td><td>1</td></tr><tr></tr><tr><td>b</td><td>2</td></tr>"
        '<tr><td colspan="2">note</td></tr></table>',
        # A multi-level header.
        '<table><tr><th rowspan="2">Item</th><th colspan="2">2023</th></tr>'
        "<tr><th>Q1</th><th>Q2</th></tr><tr><td>a</td><td>1</td><td>2</td></tr></table>",
        # Sparse.
        table_of("a||2|", "b|1||", "c|||3", head="Item|x|y|z"),
        # One row only.
        table_of("a|1|2"),
    ],
)
def test_awkward_but_sound_shapes(html: str) -> None:
    assert reasons(html) == []


def test_a_table_that_stops_at_the_label_of_a_total_is_cut_off() -> None:
    assert reasons(table_of("a|1", "b|2", "Total")) == [(Reason.CUT_OFF, (3,))]
    assert reasons(table_of("a|1", "b|2", "Audited")) == []


def test_two_numbers_in_brackets_in_one_cell() -> None:
    cells = ["(1.00)", "(2.00)", "(3.00) (4.00)"]

    assert reasons(table_of(*(f"x|{cell}" for cell in cells))) == [
        (Reason.TWO_NUMBERS, (3,))
    ]


def test_a_subtotal_without_a_label_is_one_in_every_column_of_the_total() -> None:
    # 20 is 12 and 8 by chance: the other column shows no such row.
    html = table_of("a|12|5.10", "b|8|7.30", "c|20|3.70", "Total|38|16.10")

    assert answers(html)[0] == (4, 2, Answer.DOES_NOT_HOLD)


def test_a_total_after_rows_that_state_nothing_in_a_column() -> None:
    html = table_of(
        "a|10|1.00",
        "Subtotal|10|",
        "Part two",
        "b|20|2.00",
        "Total|35|3.00|unaudited",
        head="Item|Units|EUR|Note",
    )

    assert answers(html) == [
        (3, 2, Answer.HOLDS),
        (6, 2, Answer.DOES_NOT_HOLD),
        (6, 3, Answer.HOLDS),
    ]


def test_a_total_at_the_top_is_compared_only_with_the_numbers_below_it() -> None:
    html = table_of(
        "Total|30", "Part one", "a|n/a", "b|10", "Total|10", "c|20", head="x|y"
    )

    assert answers(html)[0] == (2, 2, Answer.NOT_JUDGED)


def test_a_row_with_nothing_in_the_total_column_is_not_judged() -> None:
    html = table_of("a|1|2|3", "b|1|2|", "c|4|5|9", head="Item|Q1|Q2|Total")

    assert answers(html) == [(2, 4, Answer.HOLDS), (4, 4, Answer.HOLDS)]


def test_rows_of_text_above_an_unmarked_table_are_its_heading() -> None:
    html = table_of("Fee|Amount", "a|10", "b|20", "Total|45")

    assert answers(html) == [(4, 2, Answer.DOES_NOT_HOLD)]


def test_two_numbers_in_one_cell() -> None:
    html = table_of("a|10.00", "b|20.00", "c|30.00", "d e|40.00 50.00", head="Item|EUR")

    [found] = checked(html).findings
    assert (found.reason, found.rows, found.columns) == (
        Reason.TWO_NUMBERS,
        (5,),
        (2,),
    )
    assert found.found == "2 numbers"


@pytest.mark.parametrize(
    "cells",
    [
        # Most of the column holds two.
        ["1.00 2.00", "3.00 4.00", "5.00", "6.00", "7.00 8.00"],
        # A comparison in brackets.
        ["1.00", "2.00", "3.00", "4.00 (5.00)"],
        # A footnote's figure, a range, and whole numbers with no mark.
        ["1.00", "2.00", "3.00", "4.00 1"],
        ["1.00", "2.00", "3.00", "4.00 - 5.00"],
        ["1", "2", "3", "4 5"],
        ["1.00", "2.00", "3.00", "4.0 5.00"],
        # Too few single numbers to say what the column is like.
        ["1.00", "3.00 4.00"],
    ],
)
def test_a_cell_with_two_figures_that_is_not_marked(cells: list[str]) -> None:
    html = table_of(*(f"x|{cell}" for cell in cells))

    assert reasons(html) == []


# Totals of rows.


def test_a_total_that_adds_up() -> None:
    html = table_of("Rent|1,000.50", "Water|264.80", "Total|1,265.30")

    [total] = checked(html).totals
    assert total.model_dump() == {
        "answer": Answer.HOLDS,
        "sums": Sums.ROWS,
        "row": 3,
        "column": 2,
        "stated": "1265.30",
        "sum": "1265.30",
        "added": (1, 2),
        "why_not": None,
    }
    assert checked(html).findings == ()


def test_a_total_that_does_not_add_up() -> None:
    html = table_of("Rent|1,000.50", "Water|264.80", "Total|1,365.30", head="Item|EUR")

    [found] = checked(html).findings
    assert found.reason is Reason.TOTAL_DOES_NOT_ADD_UP
    assert (found.rows, found.columns) == ((2, 3, 4), (2,))
    assert (found.expected, found.found) == ("1265.30", "1365.30")
    assert found.message == (
        "The total in row 4, column 2 is stated as 1365.30, but rows 2 and 3 add up "
        "to 1265.30. The document may itself be wrong, or a figure may have been "
        "misread or be missing."
    )


def test_a_message_names_a_run_of_rows_or_each_of_them() -> None:
    run = table_of("a|1.00", "b|2.50", "c|4.00", "Total|8.50")
    apart = table_of("a|1.00", "Part", "b|2.50", "c|4.00", "Total|8.50", head="x|y")

    assert "rows 1 to 3 add up" in checked(run).findings[0].message
    assert "rows 2, 4 and 5 add up" in checked(apart).findings[0].message


@pytest.mark.parametrize(
    "rows",
    [
        # Subtotal, tax and total.
        ["a|10.00", "b|20.00", "Subtotal|30.00", "VAT 20%|6.00", "Total|36.00"],
        # Subtotals and a grand total of them.
        ["a|1", "b|2", "Subtotal|3", "c|4", "d|5", "Subtotal|9", "Grand total|12"],
        # A grand total of every row, over subtotals.
        ["a|1", "b|2", "Subtotal|3", "c|4", "Total|7"],
        # Sections, each with its own total, and totals of totals.
        [
            "Assets",
            "a|10",
            "b|20",
            "Total current assets|30",
            "c|40",
            "d|50",
            "Total fixed assets|90",
            "Total assets|120",
            "e|100",
            "f|20",
            "Total liabilities|120",
        ],
        # A section of which only the part since the heading is summed.
        ["a|100", "Costs", "b|1", "c|2", "Total|3"],
        # Negative numbers in brackets, and a dash for nothing.
        ["a|10.00", "b|(2.50)", "c|-", "Total|7.50"],
    ],
)
def test_totals_that_hold(rows: list[str]) -> None:
    html = table_of(*rows, head="Item|EUR")

    assert {total.answer for total in checked(html).totals} == {Answer.HOLDS}
    assert checked(html).findings == ()


def test_a_total_at_the_top_holds_or_is_not_judged() -> None:
    holds = table_of("Total|30", "North|10", "South|20")
    part = table_of("Total|30", "North|10", "of which new|4", "South|20")
    wrong = table_of("Total|35", "North|10", "South|20")
    more = table_of("Total|30", "North|10", "South|20", "Subtotal|30")

    assert answers(holds) == [(1, 2, Answer.HOLDS)]
    assert answers(part) == [(1, 2, Answer.NOT_JUDGED)]
    assert answers(wrong) == [(1, 2, Answer.NOT_JUDGED)]
    assert answers(more)[0] == (1, 2, Answer.HOLDS)


@pytest.mark.parametrize(
    ("rows", "head", "why"),
    [
        (["a|40%", "b|50%", "Total|100%"], "x|Share", "percentages"),
        (["a|40", "b|50", "Total|100"], "x|Share %", "heading"),
        (["a|$10", "b|€20", "Total|$40"], "x|y", "several currencies"),
        (["a|10 CR", "b|20 DR", "Total|10"], "x|y", "CR or DR"),
        (["a|10", "b|25", "c|n/a", "Total|60"], "x|y", "could not be read"),
        (["a|10", "of which b|5", "Total|10.5"], "x|y", "not one to add"),
        (["a|10", "b|20", "Net total|25"], "x|y", "not a plain sum"),
        (["a|1.2", "b|2.3", "Total|3.6"], "x|y", "rounding"),
        (
            ["Europe|30", "France|10", "Spain|20", "Asia|7", "Total|37.5"],
            "x|y",
            "subtotal without a label",
        ),
        (
            ["France|10", "Spain|20", "Europe|30", "Asia|7", "Total|99"],
            "x|y",
            "subtotal without a label",
        ),
        (["a|10", "Total|40"], "x|y", "fewer than two"),
        (["Revenue|500", "Staff|12", "Total assets|900"], "x|y", "names a figure"),
    ],
)
def test_a_total_that_cannot_be_judged(rows: list[str], head: str, why: str) -> None:
    html = table_of(*rows, head=head)

    [total] = checked(html).totals
    assert total.answer is Answer.NOT_JUDGED
    assert total.why_not is not None
    assert why in total.why_not
    assert checked(html).findings == ()


def test_a_named_total_is_judged_where_another_total_adds_up() -> None:
    html = table_of(
        "a|10", "b|20", "Total current|30", "c|40", "d|50", "Total other|95"
    )

    assert answers(html) == [(3, 2, Answer.HOLDS), (6, 2, Answer.DOES_NOT_HOLD)]


def test_a_table_with_a_column_of_currencies_has_no_sum_found_wrong() -> None:
    html = table_of("a|USD|10", "b|EUR|20", "Total||40")

    [total] = checked(html).totals
    assert total.why_not == "the table lists several currencies"


@pytest.mark.parametrize(
    "rows",
    [
        # A grouping mark or a decimal mark: the sum says neither.
        ["a|1,265", "b|980", "Total|2,245"],
        ["a|1,250", "b|2,125", "Total|3,375"],
        ["a|1.265", "b|980", "Total|2.245"],
    ],
)
def test_a_total_that_adds_up_under_one_decimal_mark_holds(rows: list[str]) -> None:
    assert answers(table_of(*rows))[0][2] is Answer.HOLDS


def test_a_total_that_adds_up_under_no_decimal_mark_does_not_hold() -> None:
    html = table_of("a|1,265", "b|980", "Total|2,345")

    [total] = checked(html).totals
    assert (total.answer, total.stated, total.sum) == (
        Answer.DOES_NOT_HOLD,
        "2345",
        "2245",
    )


def test_the_tables_own_decimal_mark_settles_it() -> None:
    html = table_of("a|1,265|1,5", "b|2,000|2,0", "Total|3265|3,5")

    assert [total.column for total in checked(html).totals] == [2, 3]
    # 1.265 + 2.000 is not 3265, whatever it would be with a grouping mark.
    assert checked(html).totals[0].answer is Answer.DOES_NOT_HOLD


def test_only_a_stated_number_is_checked() -> None:
    html = table_of("a|x|1", "b|y|2", "Total||n/a", "Totals are unaudited|y|")

    assert checked(html).totals == ()


def test_a_cell_over_several_rows_or_columns_counts_once() -> None:
    down = (
        "<table><tr><td>a</td><td rowspan='2'>5</td></tr><tr><td>b</td></tr>"
        "<tr><td>c</td><td>6</td></tr><tr><td>Total</td><td>11</td></tr></table>"
    )
    across = (
        "<table><tr><td>a</td><td colspan='2'>5</td></tr><tr><td>b</td><td>1</td>"
        "<td>2</td></tr><tr><td>Total</td><td>6</td><td>9</td></tr></table>"
    )

    assert answers(down) == [(4, 2, Answer.HOLDS)]
    assert answers(across) == [(3, 2, Answer.HOLDS), (3, 3, Answer.NOT_JUDGED)]


def test_leading_years_of_an_unmarked_heading_are_not_added() -> None:
    html = table_of("Item|2023|2024", "a|1|2", "b|3|4", "Total|4|6")

    assert [total.answer for total in checked(html).totals] == [Answer.HOLDS] * 2


def test_only_the_first_hundred_total_rows_are_judged() -> None:
    html = table_of(*["a|1", "Total|1"] * 101)

    assert len(checked(html).totals) == 100


# Totals of columns.


def test_a_total_column_that_does_not_add_up_in_one_row() -> None:
    html = table_of("a|1|2|3", "b|4|5|9", "c|6|7|18", head="Item|Q1|Q2|Total")

    assert answers(html) == [
        (2, 4, Answer.HOLDS),
        (3, 4, Answer.HOLDS),
        (4, 4, Answer.DOES_NOT_HOLD),
    ]
    [found] = checked(html).findings
    assert (found.rows, found.columns) == ((4,), (2, 3, 4))
    assert "columns 2 and 3 of the row add up to 13" in found.message


def test_a_total_column_left_of_its_parts() -> None:
    html = table_of("a|3|1|2", "b|9|4|5", "c|18|6|7", head="Item|Total|Q1|Q2")

    assert [total.answer for total in checked(html).totals][2] is Answer.DOES_NOT_HOLD


def test_total_columns_of_halves_and_of_them() -> None:
    html = table_of(
        "a|1|2|3|3|4|7|10",
        "b|2|3|5|4|5|9|14",
        "c|1|1|2|1|1|2|4",
        head="Item|Q1|Q2|Total|Q3|Q4|Total|Total",
    )

    assert {total.answer for total in checked(html).totals} == {Answer.HOLDS}


@pytest.mark.parametrize(
    "rows",
    [
        # A price times a quantity: no columns add up to it in most rows.
        ["a|2|2|4", "b|3|10|30", "c|5|7|35"],
        # Too few rows to show what it sums.
        ["a|1|2|3", "b|4|5|10"],
    ],
)
def test_a_total_column_that_no_columns_add_up_to_is_not_judged(
    rows: list[str],
) -> None:
    html = table_of(*rows, head="Item|A|B|Total")

    assert {total.answer for total in checked(html).totals} == {Answer.NOT_JUDGED}
    assert checked(html).findings == ()


@pytest.mark.parametrize(
    ("last", "head", "why"),
    [
        ("c|6|n/a|18", "Item|Q1|Q2|Total", "could be read"),
        ("c|6|7|$18", "Item|Q1|Q2|Total", None),
        ("c|6|7|18%", "Item|Q1|Q2|Total", "percentages"),
        ("Average|6|7|18", "Item|Q1|Q2|Total", "not one to add"),
        ("c|6.4|7.4|14", "Item|Q1|Q2|Total", "rounding"),
        ("c|6|7|18", "Item|Hours|Extra|Total", "not for adding"),
    ],
)
def test_a_row_of_a_total_column_that_cannot_be_judged(
    last: str, head: str, why: str | None
) -> None:
    html = table_of("a|1|2|3", "b|4|5|9", last, head=head)

    total = checked(html).totals[-1]
    if why is None:
        assert total.answer is Answer.DOES_NOT_HOLD
    else:
        assert total.answer is Answer.NOT_JUDGED
        assert total.why_not is not None
        assert why in total.why_not


def test_a_table_too_wide_has_no_total_column_judged() -> None:
    head = "|".join(["x"] * 40 + ["Total"])
    html = table_of("|".join(["1"] * 41), head=head)

    assert checked(html).totals == ()


# A result.


def element(number: int, **fields: object) -> dict[str, object]:
    return {
        "id": f"p1-{number}",
        "type": "table",
        "page": 1,
        "bounding_box": [0.1, 0.1, 0.9, 0.2],
        "reading_order": number,
        "status": "succeeded",
        "text_format": "html",
    } | fields


def result_of(*elements: dict[str, object]) -> Result:
    return Result.model_validate(
        {
            "schema_version": "1.0.0",
            "pages": [{"number": 1, "width": 595, "height": 842, "unit": "point"}],
            "markdown": "",
            "elements": list(elements),
        }
    )


def test_the_tables_of_a_result_are_checked() -> None:
    wrong = table_of("a|1.00", "b|2.00", "Total|4.00")
    markdown = "| Item | EUR |\n|---|---|\n| a | 1 |\n| b | 2 |\n| Total | 3 |"
    result = result_of(
        element(1, text=wrong),
        element(2, text=markdown, text_format="markdown"),
        element(3, type="other", text=wrong),
        element(4, text=""),
        element(5, status="failed", text_format=None, error={"message": "cut off"}),
        element(6, type="other", text="A page.\n\n" + wrong, text_format="markdown"),
        element(7, type="other", text=markdown, text_format="markdown"),
        element(8, type="paragraph", text="No table.", text_format=None),
        element(9, type="other", text="A page.", text_format="markdown"),
    )

    report = check_result(result)

    assert report.tables == 3
    assert report.not_read == ("p1-4", "p1-5", "p1-6", "p1-7")
    assert [found.element_id for found in report.findings] == ["p1-1", "p1-3"]
    assert [total.element_id for total in report.totals] == ["p1-1", "p1-2", "p1-3"]
    assert report.findings[0].page == 1
    assert report.findings[0].bounding_box == (0.1, 0.1, 0.9, 0.2)
    assert summarise(report).model_dump(mode="json") == {
        "tables": 3,
        "not_read": 4,
        "findings": {"total_does_not_add_up": 2},
        "totals": {"does_not_hold": 2, "holds": 1},
    }


def test_no_message_quotes_the_words_of_the_document() -> None:
    html = table_of(
        "SECRET\x1b[2J|1.00", "b|2.00", "Total SECRET|4.00", "Total|9.00", "c"
    )

    said = check_result(result_of(element(1, text=html))).model_dump_json()

    assert "SECRET" not in said
