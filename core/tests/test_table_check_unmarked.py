"""Totals of tables that mark no heading (issue #332): a first row of numbers may
be a heading or values, so a total is judged with it and without it."""

import pytest

from slm_ocr.pipeline.table_check import Answer, Reason, TableChecked, Why, check_table
from slm_ocr.pipeline.table_grid import read_table
from slm_ocr.result import TextFormat


def checked(
    *rows: str, head: tuple[str, ...] = (), marked: bool = False
) -> TableChecked:
    """A table of ``head`` over ``rows``, the cells of each parted by ``|``; its
    heading rows marked as such only if ``marked``."""

    def row(cells: str, tag: str) -> str:
        return f"<tr>{''.join(f'<{tag}>{c}</{tag}>' for c in cells.split('|'))}</tr>"

    top = "".join(row(cells, "th" if marked else "td") for cells in head)
    body = "".join(row(cells, "td") for cells in rows)
    table = read_table(f"<table>{top}{body}</table>", TextFormat.HTML)
    assert table is not None
    return check_table(table)


def said(found: TableChecked) -> list[tuple[Reason, tuple[int, ...], str]]:
    return [(each.reason, each.rows, each.expected) for each in found.findings]


def answers(found: TableChecked) -> list[tuple[int, int, Answer, Why | None]]:
    return [(t.row, t.column, t.answer, t.why) for t in found.totals]


DECIMALS = ["Rent|1,203.10|1,107.20", "Wages|3,418.25|3,259.00", "Fuel|316.40|298.15"]
WHOLE = ["Rent|203|107", "Wages|418|259", "Fuel|316|298"]


def rows_of(values: list[str], first: int = 0) -> list[str]:
    """``values`` with their total, the first column wrong by ``first``."""
    columns = zip(*(row.split("|")[1:] for row in values), strict=True)
    totals = [sum(float(v.replace(",", "")) for v in column) for column in columns]
    totals[0] += first
    places = 2 if "." in values[0] else 0
    return [*values, "Total|" + "|".join(f"{total:,.{places}f}" for total in totals)]


HEADINGS = [
    ("|2023|2022",),
    ("|1|2",),
    ("|1,000 EUR|1,000 EUR",),
    ("|10|11",),
    ("|£000|£000",),
    ("|£m|£m", "|2023|2022"),
    ("|2023|2022", "|£000|£000"),
    ("Item|Budget|Actual", "1|2|3"),
    ("Goods|101|102",),
    ("|2023|2022", "|1|2"),
]


@pytest.mark.parametrize("head", HEADINGS)
@pytest.mark.parametrize("values", [DECIMALS, WHOLE])
def test_a_wrong_total_is_found_with_its_heading_marked_or_not(
    head: tuple[str, ...], values: list[str]
) -> None:
    wrong = rows_of(values, first=30)

    marked = checked(*wrong, head=head, marked=True)
    unmarked = checked(*wrong, head=head)

    assert [reason for reason, *_ in said(marked)] == [Reason.TOTAL_DOES_NOT_ADD_UP]
    assert said(unmarked) == said(marked)


@pytest.mark.parametrize("head", HEADINGS)
@pytest.mark.parametrize("values", [DECIMALS, WHOLE])
def test_a_sound_total_holds_with_its_heading_marked_or_not(
    head: tuple[str, ...], values: list[str]
) -> None:
    for marked in (True, False):
        found = checked(*rows_of(values), head=head, marked=marked)

        assert found.findings == ()
        assert [answer for *_, answer, _ in answers(found)] == [Answer.HOLDS] * 2


@pytest.mark.parametrize("values", [DECIMALS, WHOLE])
def test_a_first_row_that_is_a_value_is_counted_where_its_total_counts_it(
    values: list[str],
) -> None:
    sound = checked(*rows_of(values))

    assert sound.findings == ()
    assert [(t.answer, t.added) for t in sound.totals] == [
        (Answer.HOLDS, (1, 2, 3))
    ] * 2
    [wrong] = said(checked(*rows_of(values, first=30)))
    assert wrong[:2] == (Reason.TOTAL_DOES_NOT_ADD_UP, (1, 2, 3, 4))


@pytest.mark.parametrize("values", [DECIMALS, WHOLE])
def test_a_first_row_that_is_a_value_need_not_be_counted(values: list[str]) -> None:
    opening = "Opening|500.00|500.00" if values is DECIMALS else "Opening|500|500"

    found = checked(opening, *rows_of(values))

    assert found.findings == ()
    assert [answer for *_, answer, _ in answers(found)] == [Answer.HOLDS] * 2


def test_two_rows_of_values_leave_a_wrong_total_reported() -> None:
    [wrong] = said(checked("Rent|100.00", "Heat|200.00", "Total|400.00"))

    assert wrong == (Reason.TOTAL_DOES_NOT_ADD_UP, (1, 2, 3), "300.00")


def test_years_in_the_middle_are_no_values_of_a_sound_total() -> None:
    found = checked(
        "|2023|2022", "Rent|100.00|90.00", "Heat|200.00|80.00",
        "Total|300.00|170.00", "|2023|2022", "Water|10.00|20.00",
        "Gas|30.00|40.00", "Total|40.00|60.00",
    )  # fmt: skip

    assert found.findings == ()


def test_years_that_are_values_make_no_false_alarm() -> None:
    found = checked("Rent|2050|1990", "Heat|300|200", "Total|2,350|2,190")

    assert found.findings == ()


def test_a_total_column_named_in_a_row_of_years_is_still_judged() -> None:
    found = checked(
        "Item|2023|2022|Total", "Rent|1.00|2.00|3.00", "Heat|2.00|3.00|5.00",
        "Fuel|3.00|3.00|19.00", "Post|1.00|1.00|2.00",
    )  # fmt: skip

    assert [(each.reason, each.rows) for each in found.findings] == [
        (Reason.TOTAL_DOES_NOT_ADD_UP, (4,))
    ]


@pytest.mark.parametrize(
    ("rows", "why"),
    [
        # What stands in the way without the first row is what is said.
        (["|2023", "Rent|1 %", "Heat|2 %", "Total|4 %"], Why.PERCENTAGES),
        (["|7", "Rent|1.00", "Heat|2.0", "Total|4.00"], Why.PLACES),
    ],
)
def test_the_reason_names_what_stands_in_the_way(rows: list[str], why: Why) -> None:
    [total] = checked(*rows).totals

    assert (total.answer, total.why) == (Answer.NOT_JUDGED, why)


def test_a_named_row_under_a_heading_is_read_as_a_value_alone() -> None:
    # Without it, the rows left are written alike and would not add up.
    rows = [
        "Rent|461", "Wages|4,483", "Fuel|5,818", "Paper|3,230", "Travel|2,273",
        "Total|16,275",
    ]  # fmt: skip

    marked = checked(*rows, head=("Item|Budget",), marked=True)
    unmarked = checked(*rows, head=("Item|Budget",))

    assert answers(marked)[0][2:] == (Answer.NOT_JUDGED, Why.PLACES)
    assert answers(unmarked) == answers(marked)


@pytest.mark.parametrize(
    "head",
    [
        ("Item|Budget|Actual", "Year|2023|2022"),
        ("|2023|2022", "|£000|£000", "|Q1|Q2"),
    ],
)
def test_the_rows_that_head_a_table_are_all_left_out_of_the_second_reading(
    head: tuple[str, ...],
) -> None:
    wrong = rows_of(DECIMALS, first=30)

    marked = checked(*wrong, head=head, marked=True)

    assert [reason for reason, *_ in said(marked)] == [Reason.TOTAL_DOES_NOT_ADD_UP]
    assert said(checked(*wrong, head=head)) == said(marked)


def test_a_row_without_a_name_that_a_total_counts_still_holds() -> None:
    found = checked("|203", "Wages|418", "Fuel|316", "Total|937")

    assert found.findings == ()
    assert [(t.answer, t.added) for t in found.totals] == [(Answer.HOLDS, (1, 2, 3))]


def test_a_mismatch_with_the_first_row_is_none_where_without_it_it_may_be() -> None:
    # Without the first row the sum differs by no more than rounding can.
    [total] = checked("Goods|101", "a|203", "b|418", "Total|622").totals

    assert (total.answer, total.why) == (Answer.NOT_JUDGED, Why.ROUNDING)


@pytest.mark.parametrize(
    "first", ["45<sup>c</sup>", "45<sup>d</sup>", "45<sup>¶</sup>", "<s>40</s> 45"]
)
def test_a_first_row_with_any_mark_makes_no_false_alarm(first: str) -> None:
    for total in ("545", "600"):
        found = checked(f"Rent|{first}", "Heat|200", "Water|300", f"Total|{total}")

        assert found.findings == ()
        assert answers(found) == [(4, 2, Answer.NOT_JUDGED, Why.UNREADABLE)]
