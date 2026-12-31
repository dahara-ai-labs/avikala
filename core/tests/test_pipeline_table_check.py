"""The checks of a table's shape and of the totals it states."""

import time

import pytest

from avikala.pipeline import table_check
from avikala.pipeline.table_check import (
    Answer,
    Reason,
    Sums,
    TableChecked,
    Why,
    check_result,
    check_table,
)
from avikala.pipeline.table_grid import read_table
from avikala.result import Result, TextFormat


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


def test_a_table_that_spans_past_its_end_is_cut_off() -> None:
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


def rows_of_two(*doubled: str, total: str = "Total|150.00|15.00") -> str:
    rows = ["a|10.00|1.00", "b|20.00|2.00", "c|30.00|3.00", *doubled]
    return table_of(*rows, *([total] if total else []), head="x|EUR|VAT")


def test_a_row_of_two_numbers_that_a_total_counts_is_two_rows_read_as_one() -> None:
    [found] = checked(rows_of_two("d e|40.00 50.00|4.00 5.00")).findings

    assert (found.reason, found.rows, found.columns) == (
        Reason.TWO_NUMBERS,
        (5,),
        (2, 3),
    )


def test_two_amounts_in_brackets_are_two_numbers() -> None:
    html = rows_of_two("d e|(40.00) (50.00)|(4.00) (5.00)", total="Total|-30.00|-3.00")

    assert reasons(html) == [(Reason.TWO_NUMBERS, (5,))]


def test_the_total_that_counts_both_can_follow_a_subtotal() -> None:
    html = table_of(
        "a|1.00|1.00",
        "b|2.00|2.00",
        "Subtotal|3.00|3.00",
        "c d|40.00 50.00|4.00 5.00",
        "e|6.00|6.00",
        "f|7.00|7.00",
        "Total|103.00|22.00",
    )

    assert (Reason.TWO_NUMBERS, (4,)) in reasons(html)


@pytest.mark.parametrize(
    "total",
    # No total, one that counts neither pair, and one above the row.
    ["", "Total|999.00|99.00", "Total|x|y"],
)
def test_a_lone_row_of_pairs_is_not_judged(total: str) -> None:
    html = rows_of_two("d|40.00 50.00|4.00 5.00", total=total)

    assert Reason.TWO_NUMBERS not in [reason for reason, _ in reasons(html)]


@pytest.mark.parametrize(
    "row",
    [
        # One column only, or a single number beside it.
        "d|40.00 50.00|4.00",
        # A comparison in brackets.
        "d|40.00 (50.00)|4.00 (5.00)",
        # A footnote's figure, a range and whole numbers with no mark.
        "d|40.00 1|4.00 1",
        "d|40.00 - 50.00|4.00 - 5.00",
        "d|40 50|4 5",
        "d|40.0 50.00|4.0 5.00",
        "was and now|40.00 50.00|4.00 5.00",
    ],
)
def test_a_row_that_is_not_two_rows_read_as_one(row: str) -> None:
    assert Reason.TWO_NUMBERS not in [reason for reason, _ in reasons(rows_of_two(row))]


def test_two_amounts_where_most_of_a_column_holds_two_are_not_marked() -> None:
    html = rows_of_two("d|1.00 2.00|1.00 2.00", "e|3.00 4.00|3.00 4.00")

    assert Reason.TWO_NUMBERS not in [reason for reason, _ in reasons(html)]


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
        "why": None,
        "why_not": None,
        "stated_text": None,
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
        (["a|10.00 CR", "b|20.00 DR", "Total|10.00"], "x|y", "CR or DR"),
        (["a|10", "b|25", "c|n/a", "Total|60"], "x|y", "could not be read"),
        (
            ["a|10", "of which b|5", "Total|10.5"],
            "x|y",
            "shows that it is not one to add",
        ),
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
    assert total.why_not == "the values are in several currencies"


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
    html = table_of("a|1,265", "b|1,980", "Total|3,345")

    [total] = checked(html).totals
    assert (total.answer, total.stated, total.sum) == (
        Answer.DOES_NOT_HOLD,
        "3345",
        "3245",
    )


def test_the_columns_own_decimal_mark_settles_it() -> None:
    html = table_of("a|1,265", "b|2,5", "Total|3,765")

    [total] = checked(html).totals
    assert (total.answer, total.stated) == (Answer.HOLDS, "3.765")


def test_a_whole_number_does_not_say_which_mark_another_uses() -> None:
    # 1.265 and 980 can be 1265 and 980, or 1.265 and 980: under the second the
    # column is written unevenly, which is not judged and is not called wrong.
    html = table_of("a|1.265", "b|980", "Total|2.345")

    [total] = checked(html).totals
    assert total.answer is Answer.NOT_JUDGED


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


def test_only_the_first_two_hundred_stated_totals_are_judged() -> None:
    totals = checked(table_of(*["a|1", "Total|1"] * 201)).totals

    assert [total.answer for total in totals[199:]] == [
        Answer.HOLDS,
        Answer.NOT_JUDGED,
    ]
    assert totals[200].why_not == "the table states more totals than are judged"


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
        ("c|6|n/a|18", "Item|Q1|Q2|Total", "could not be read"),
        ("c|6|7|$18", "Item|Q1|Q2|Total", None),
        ("c|6|7|18%", "Item|Q1|Q2|Total", "percentages"),
        ("Average|6|7|18", "Item|Q1|Q2|Total", "shows that it is not one to add"),
        ("c|6.4|7.5|14.0", "Item|Q1|Q2|Total", "rounding"),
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


def test_only_the_first_eight_total_columns_are_judged() -> None:
    head = "|".join(["x", "y"] + ["Total"] * 9)
    html = table_of("|".join(["1"] * 11), head=head)

    totals = checked(html).totals
    assert [total.why_not for total in totals][-1] == (
        "the table states more totals than are judged"
    )
    assert len(totals) == 9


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
    assert [total.answer for total in report.totals] == [
        Answer.DOES_NOT_HOLD,
        Answer.HOLDS,
        Answer.DOES_NOT_HOLD,
    ]


def test_no_message_quotes_the_words_of_the_document() -> None:
    html = table_of(
        "SECRET\x1b[2J|1.00", "b|2.00", "Total SECRET|4.00", "Total|9.00", "c"
    )

    said = check_result(result_of(element(1, text=html))).model_dump_json()

    assert "SECRET" not in said


# Sound tables that look wrong.


@pytest.mark.parametrize(
    "rows",
    [
        # A date or a position number beside the column says nothing of its mark.
        ["1.1|Aushub|1.265", "1.2|Beton|980", "|Summe|2.245"],
        ["12.03|Miete|1.265", "15.03|Strom|980", "|Summe|2.245"],
        # Deductions, included tax, counts and memo rows written as positive
        # figures.
        ["a|100.00", "b|40.00", "Subtotal|140.00", "Loyalty|14.00", "Total|126.00"],
        ["a|80.00", "b|10.00", "c|20.00", "Total|70.00"],
        ["a|3.00", "b|4.00", "c|2", "Total|7.00"],
        ["a|1,200", "b|8,000", "c|300", "Total|9,200"],
        # Sub-items under a total.
        ["a|900", "b|600", "c|100", "Total|1,000"],
        # An overall ratio, average or unit price.
        ["a|100|0.50", "b|300|0.20", "Total|400|0.28"],
        ["a|10|31,0", "b|20|28,0", "c|10|30,0", "Summe|40|29,3"],
    ],
)
def test_a_sound_table_with_an_awkward_total_has_no_finding(rows: list[str]) -> None:
    assert reasons(table_of(*rows)) == []


@pytest.mark.parametrize(
    ("rows", "head"),
    [
        (["a|610|540|1150", "b|40|35|75", "c (%)|65.0|57.5|61.2"], "x|M|F|Total"),
        (["a|1|2|3", "b|4|5|9", "c|52.0|53.0|52.4"], "x|Q1|Q2|Total"),
        (["a|2|2.00|4.00", "b|2|2.00|4.00", "c|3|5.00|15.00"], "x|Qty|Price|Total"),
        (["a|40|45|85", "b|30|35|65", "c|20|25|50"], "x|P1|P2|Total (with bonus)"),
    ],
)
def test_a_sound_table_with_an_awkward_total_column_has_no_finding(
    rows: list[str], head: str
) -> None:
    assert reasons(table_of(*rows, head=head)) == []


@pytest.mark.parametrize(
    "cells",
    [
        # A time of two buses, a price that was, and two currencies.
        ["x|7.15", "x|7.30", "x|7.45 8.15", "x|9.00"],
        ["x|25.00", "x|30.00", "x|45.00 35.00", "x|20.00"],
        ["x|$10.00", "x|$20.00", "x|$30.00 £24.00", "x|$40.00"],
        ["x|1.20|2.00", "x|1.35|2.10", "Range|1.10 1.45|2.00 2.20", "x|1.0|2.05"],
        ["x|$1.00|$2.00", "x|$1.00|$2.00", "x|$1.00 £2.00|$1.00 £2.00"],
    ],
)
def test_two_values_in_a_cell_on_purpose(cells: list[str]) -> None:
    assert reasons(table_of(*cells)) == []


def test_a_note_row_narrower_than_the_table() -> None:
    html = table_of("a|1|2|3", "b|3|4|5", "*|restated", head="x|y|z|w")

    assert reasons(html) == []


def test_two_values_taken_from_a_total_explain_it() -> None:
    html = table_of("a|500.00", "b|400.00", "c|30.00", "d|20.00", "Total|850.00")

    [total] = checked(html).totals
    assert total.why_not is not None
    assert total.why_not.startswith("one or two of the values")


def test_a_total_that_is_one_value_of_its_row_times_another_is_not_judged() -> None:
    html = table_of("a|1|2|3", "b|4|5|9", "c|6|7|42", head="x|A|B|Total")

    total = checked(html).totals[-1]
    assert total.why_not == "it is one value of the row times another"


@pytest.mark.parametrize(
    "html",
    [
        # A label, or a cell, longer than any that is one.
        table_of("a|1", "b|2", "Total " + "x" * 100 + "|9"),
        table_of("a|1.00", "b|2.00", "c|" + "3.00 " * 30),
        # Rows of no common length, none of them with a number.
        table_of("a|b", "c|d|e", "f|g|h|i"),
        # A title over part of the headings, two columns out.
        "<table><tr><th>a</th><th>b</th></tr><tr><th>c</th><th>d</th><th>e</th>"
        "<th>f</th></tr><tr><td>g</td><td>1</td><td>2</td><td>3</td></tr>"
        "<tr><td>h</td><td>1</td><td>2</td><td>3</td></tr></table>",
    ],
)
def test_what_is_left_alone(html: str) -> None:
    assert checked(html) == TableChecked(findings=(), totals=())


def test_a_span_over_a_cell_from_above_is_a_finding() -> None:
    html = (
        "<table><tr><td>x</td><td rowspan='2'>b</td></tr>"
        "<tr><td colspan='2'>c</td></tr></table>"
    )

    assert reasons(html) == [(Reason.SPAN_OVERLAP, (2,))]


def test_markup_that_does_not_end_is_no_finding() -> None:
    """A result holds no table whose markup does not end: normalisation closes
    it (C28)."""
    assert reasons("<table><tr><td>a</td><td>1</td></tr>") == []


@pytest.mark.parametrize(
    ("rows", "cell"),
    [
        # The largest whose totals are judged: many total rows over ambiguous
        # numbers, and many total columns.
        (1899, "<td>(1,265)" * 4),
        (889, "<td>1" * 9),
    ],
)
def test_a_table_at_the_limits_is_judged_quickly(rows: int, cell: str) -> None:
    head = "<tr><th>x" + "<th>Total" * cell.count("<td>")
    total = "<tr><td>Total" + "<td>3" * cell.count("<td>")
    html = f"<table>{head}{f'<tr><td>a{cell}' * rows}{total * 100}</table>"
    table = read_table(html, TextFormat.HTML)
    assert table is not None
    started = time.process_time()

    checked_table = check_table(table)

    # About a second on a developer's machine at most, and with coverage a few.
    assert time.process_time() - started < 8
    assert Why.TOO_LARGE not in {total.why for total in checked_table.totals}


def test_a_check_that_fails_leaves_the_table_unread(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fail(table: object) -> None:
        raise ValueError("SECRET")

    monkeypatch.setattr(table_check, "check_table", fail)

    report = check_result(result_of(element(1, text=table_of("a|1", "b|2"))))

    assert (report.tables, report.not_read) == (0, ("p1-1",))


def test_a_circled_footnote_mark_fails_nothing() -> None:
    html = table_of("a|1,234.5\u2460", "b|2.00", "Total|3.00")

    assert answers(html) == [(3, 2, Answer.NOT_JUDGED)]


# What adds up in another base, and what is too large.


@pytest.mark.parametrize(
    "rows",
    [
        # Hours and minutes, overs, innings and feet and inches.
        ["a|1.45", "b|2.30", "c|3.50", "Total|8.05"],
        ["a|4.3", "b|5.4", "c|3.5", "Total|14.0"],
        ["a|5.11", "b|6.08", "c|2.10", "Total|15.05"],
    ],
)
def test_a_total_that_counts_in_another_base_is_not_judged(rows: list[str]) -> None:
    [total] = checked(table_of(*rows)).totals

    assert total.why is Why.OTHER_BASE
    assert total.answer is Answer.NOT_JUDGED


@pytest.mark.parametrize("head", ["x|Overs", "x|IP", "x|Length (ft.in)", "x|h:mm"])
def test_a_column_that_counts_in_another_base_is_not_judged(head: str) -> None:
    [total] = checked(table_of("a|6.2", "b|1.2", "Total|9.0", head=head)).totals

    assert total.why is Why.HEADING


def test_a_table_too_large_to_judge_lists_its_totals_as_not_judged() -> None:
    head = "|".join(["x", "Total", *["y"] * 198])
    rows = ["|".join(["1"] * 9)] * 150 + ["Total|9"]

    checked_table = checked(table_of(*rows, head=head))

    assert {total.why for total in checked_table.totals} == {Why.TOO_LARGE}
    assert {total.sums for total in checked_table.totals} == {Sums.ROWS, Sums.COLUMNS}
    # Those of the total column, and the total row's own.
    assert len(checked_table.totals) == 152


def test_no_more_totals_than_are_judged_are_listed_of_a_large_table() -> None:
    head = "|".join(["x", "Total", *["y"] * 198])
    rows = ["|".join(["1"] * 9)] * 300

    assert len(checked(table_of(*rows, head=head)).totals) == 200


@pytest.mark.parametrize(
    "rows",
    [
        ["a|12<br>500", "b|1 000,00", "Total|13 500,00"],
        ["a|3 100", "b|200", "Total|300"],
        ["a|(1)", "b|200", "c|100", "Total|300"],
    ],
)
def test_a_total_over_a_reading_that_nothing_proves_is_not_called_wrong(
    rows: list[str],
) -> None:
    checked_table = checked(table_of(*rows))

    assert checked_table.findings == ()
