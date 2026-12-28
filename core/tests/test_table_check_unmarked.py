"""Totals of tables that mark no heading (issue #332): a top row that looks like
a heading is read as one, so a table is judged alike with and without ``th``."""

import json
import re
from pathlib import Path

import pytest

from slm_ocr.pipeline.table_check import Answer, Reason, TableChecked, Why, check_table
from slm_ocr.pipeline.table_grid import read_table
from slm_ocr.pipeline.tables import number_heading_rows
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
    ("Item|2023|2022",),
    ("Quantity|2023|2022",),
    ("|2023*|2022*",),
    ("|31 December 2023|31 December 2022",),
    ("|1|2",),
    ("Description|2|3",),
    ("Item|1,000 EUR|1,000 EUR",),
    ("|£000|£000",),
    ("|2023|2022", "|€|€"),
    ("|2023|2022", "Description|£000|1,000 EUR"),
]


@pytest.mark.parametrize("head", HEADINGS)
@pytest.mark.parametrize("values", [DECIMALS, WHOLE])
@pytest.mark.parametrize("first", [30, 0])
def test_a_table_is_told_alike_with_its_heading_marked_or_not(
    head: tuple[str, ...], values: list[str], first: int
) -> None:
    rows = rows_of(values, first=first)

    marked = checked(*rows, head=head, marked=True)
    unmarked = checked(*rows, head=head)

    reasons = [Reason.TOTAL_DOES_NOT_ADD_UP] if first else []
    assert [reason for reason, *_ in said(marked)] == reasons
    assert said(unmarked) == said(marked)


def test_years_under_a_word_are_left_out_of_the_sum() -> None:
    rows = ["Rent|1203", "Wages|3418", "Fuel|316", "Total|6937"]

    [wrong] = said(checked("Description|2023", *rows))

    assert wrong == (Reason.TOTAL_DOES_NOT_ADD_UP, (2, 3, 4, 5), "4937")


def test_a_row_of_counts_that_rise_by_one_is_added_where_the_total_does() -> None:
    found = checked("|2023|2022", "a|1|2", "b|3|4", "Total|4|6")

    assert found.findings == ()
    assert [(t.answer, t.added) for t in found.totals] == [(Answer.HOLDS, (2, 3))] * 2


@pytest.mark.parametrize(
    ("rows", "why"),
    [
        # The year may be a value with a note.
        (
            ["|2024<sup>1</sup>", "Rent|200", "Heat|300", "Total|600"],
            Why.RAISED_DIGITS,
        ),
        (
            ["Grant|2000<sup>1</sup>", "Fees|350", "Sales|420", "Total|2770"],
            Why.RAISED_DIGITS,
        ),
        # Column numbers in brackets may be amounts taken away, or notes.
        (["|(2)", "Rent|200", "Heat|300", "Total|600"], Why.UNREADABLE),
        # A row of values that reads as years, a penny off.
        (["Opened|1998", "Rent|203.10", "Heat|418.25", "Total|2,619.36"], Why.PLACES),
        # A row of counts that reads as column numbers, a penny off.
        (
            ["Fee|1|2", "Rent|203.10|107.20", "Heat|10.00|5.00", "Total|214.11|114.20"],
            Why.PLACES,
        ),
    ],
)
def test_a_total_that_the_first_row_may_be_part_of_is_left_open(
    rows: list[str], why: Why
) -> None:
    total = checked(*rows).totals[0]

    assert (total.answer, total.why) == (Answer.NOT_JUDGED, why)


AMOUNTS = ["1,203.10", "3,418.25", "316.40", "512.00"]
NAMES = ["Rent", "Wages", "Fuel", "Travel"]
KEYS = {
    "numbered": ["1", "2", "3", "4"],
    "codes": ["4000", "4100", "4200", "4300"],
    "years": ["2019", "2020", "2021", "2022"],
    "blank": ["", "", "", ""],
}


def keyed(keys: str, total: str, *, note: str = "", head: str = "") -> list[str]:
    """A list whose first column holds ``keys``, the first amount with ``note``."""
    amounts = [AMOUNTS[0] + note, *AMOUNTS[1:]]
    rows = map("|".join, zip(KEYS[keys], NAMES, amounts, strict=True))
    return [*([head] if head else []), *rows, f"|Total|{total}"]


@pytest.mark.parametrize("keys", KEYS)
@pytest.mark.parametrize("head", ["", "Key|Item|Amount", "|Item|Amount"])
def test_a_list_keyed_by_numbers_or_nothing_is_read_row_for_row(
    keys: str, head: str
) -> None:
    for total, note in (
        ("5,449.76", ""),  # A penny off: rounding.
        ("5,449.75", "<sup>1</sup>"),
        ("5,449.76", "<sup>1</sup>"),
    ):
        assert checked(*keyed(keys, total, note=note, head=head)).findings == ()

    [wrong] = checked(*keyed(keys, "5,549.75", head=head)).findings

    assert wrong.expected == "5449.75"


@pytest.mark.parametrize(
    "rows",
    [
        ["Capital|5,000", "Wages|3,418.25", "Fuel|316.40", "Total|8,734.66"],
        ["|900.00", "Rent|1,203.10", "Wages|3,418.25", "Total|5,521.36"],
        # A first row of values that look like years, counted by the total.
        ["Opened|1998", "Rent|203", "Heat|418", "Total|2,619"],
        ["Opened|1998", "Rent|203", "Heat|418", "Total|2,620"],
        # "Years" in no order head nothing, whatever note one has.
        ["Hosting|2006|2014|2034<sup>2</sup>", "Rent|1|2|3", "Total|2007|2016|2037"],
        # One column of one number is no numbering.
        ["Goods|7", "a|203", "b|418", "Total|628"],
    ],
)
def test_a_first_row_that_may_be_a_value_makes_no_false_alarm(
    rows: list[str],
) -> None:
    assert checked(*rows).findings == ()


def test_a_total_that_counts_no_first_row_is_reported_over_all_the_rows() -> None:
    rows = ["Rent|1,203.10", "Wages|3,418.25", "Fuel|316.40", "Total|3,947.75"]

    [wrong] = said(checked(*rows))

    assert wrong == (Reason.TOTAL_DOES_NOT_ADD_UP, (1, 2, 3, 4), "4937.75")


@pytest.mark.parametrize(
    ("rows", "heading"),
    [
        (["|2023|2022", "Rent|1.00|2.00"], 1),
        (["|2022|2023|2022|2023", "Rent|1.00|2.00|3.00|4.00"], 1),
        (["|2023|2022", "|£|£"], 2),
        (["|2023", "Description|USD 1,000,000", "Rent|5"], 2),
        # Only the first row, and a row of units below it.
        (["|2023", "||", "|€"], 1),
        (["|2023", "Rent|see note"], 1),
        (["|2023", "|2022", "Rent|5"], 1),
        (["Item|Budget", "|2023", "Rent|10"], 0),
        (["|£000", "|2023", "Rent|10"], 0),
        # Amounts, years in no order and lone numbers head nothing.
        (["Capital|5,000", "Rent|10"], 0),
        (["Capital|1,000", "Rent|10"], 0),
        (["Item|£5m|2023", "Rent|10|20"], 0),
        (["Item|1,203.10 approx|2023", "Rent|1|2"], 0),
        (["|2023|2019|2021", "Rent|1|2|3"], 0),
        (["|1|3", "Rent|1|2"], 0),
        (["|23|22", "Rent|1|2"], 0),
        (["|12 %", "Rent|1"], 0),
    ],
)
def test_the_rows_taken_for_headings(rows: list[str], heading: int) -> None:
    html = "".join(
        f"<tr>{''.join(f'<td>{c}</td>' for c in row.split('|'))}</tr>" for row in rows
    )
    table = read_table(f"<table>{html}</table>", TextFormat.HTML)
    assert table is not None

    assert number_heading_rows(table) == heading


SETS = Path(__file__).resolve().parent / "table_sets"


@pytest.mark.parametrize("path", sorted(SETS.glob("*.json")), ids=lambda p: p.stem)
def test_the_kept_sets_are_told_alike_with_their_headings_unmarked(path: Path) -> None:
    def told(html: str) -> list[tuple[Reason, tuple[int, ...], str]]:
        table = read_table(html, TextFormat.HTML)
        return [] if table is None else said(check_table(table))

    for case in json.loads(path.read_text(encoding="utf-8")):
        unmarked = re.sub(r"(</?)th\b", r"\1td", case["html"])

        assert told(unmarked) == told(case["html"]), case["id"]
