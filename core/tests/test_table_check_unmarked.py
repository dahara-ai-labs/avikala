"""Totals of tables that mark no heading (issue #332): a first row of years over
amounts with cents is read as their heading."""

import pytest

from avikala.pipeline.table_check import Answer, Reason, TableChecked, Why, check_table
from avikala.pipeline.table_grid import read_table
from avikala.pipeline.tables import years_head_amounts
from avikala.result import TextFormat


def table_of(*rows: str, head: tuple[str, ...] = ()) -> str:
    """A table of ``head``, marked as heading rows, over ``rows``, the cells of
    each parted by ``|``."""

    def row(cells: str, tag: str) -> str:
        return f"<tr>{''.join(f'<{tag}>{c}</{tag}>' for c in cells.split('|'))}</tr>"

    top = "".join(row(cells, "th") for cells in head)
    return f"<table>{top}{''.join(row(cells, 'td') for cells in rows)}</table>"


def checked(*rows: str, head: tuple[str, ...] = ()) -> TableChecked:
    table = read_table(table_of(*rows, head=head), TextFormat.HTML)
    assert table is not None
    return check_table(table)


def said(found: TableChecked) -> list[tuple[Reason, tuple[int, ...], str]]:
    return [(each.reason, each.rows, each.expected) for each in found.findings]


AMOUNTS = ["Rent|1,203.10|1,107.20", "Wages|3,418.25|3,259.00", "Fuel|316.40|298.15"]
SOUND = "Total|4,937.75|4,664.35"
WRONG = "Total|4,967.75|4,664.35"


@pytest.mark.parametrize(
    "years", ["|2023|2022", "Item|2023|2022", "Quantity|2023|2022"]
)
def test_years_over_amounts_with_cents_are_told_as_a_marked_heading(
    years: str,
) -> None:
    for total, findings in ((SOUND, 0), (WRONG, 1)):
        marked = checked(*AMOUNTS, total, head=(years,))

        assert len(marked.findings) == findings
        assert said(checked(years, *AMOUNTS, total)) == said(marked)


@pytest.mark.parametrize(
    "first",
    [
        "|1|2",
        "|1,000 EUR|1,000 EUR",
        "Item|Budget|Actual",
        "|2023|Change",
        "|2023<sup>1</sup>|2022",
        "Capital|5,000|2023",
        "Item||",
    ],
)
def test_no_other_first_row_is_read_as_a_heading(first: str) -> None:
    table = read_table(table_of(first, *AMOUNTS), TextFormat.HTML)
    assert table is not None

    assert not years_head_amounts(table)


@pytest.mark.parametrize(
    "below",
    [
        "Rent|1203|1107",
        "Rent|1,203|1,107.20",
        "Rent|1,250.500|1.00",
        "Rent|12 %|1.00",
    ],
)
def test_years_over_other_figures_than_cents_head_nothing(below: str) -> None:
    table = read_table(table_of("|2023|2022", below), TextFormat.HTML)
    assert table is not None

    assert not years_head_amounts(table)


@pytest.mark.parametrize(
    ("below", "heading"),
    [
        (["Rent|1.00|2.00", "Heat|-|n/a"], True),
        (["|£|£", "Rent|1.00|(2.00)"], True),
        (["Rent|1.00<sup>1</sup>|2.00"], True),
    ],
)
def test_blank_cells_and_words_below_the_years_say_nothing(
    below: list[str], heading: bool
) -> None:
    table = read_table(table_of("|2023|2022", *below), TextFormat.HTML)
    assert table is not None

    assert years_head_amounts(table) is heading


def test_a_marked_heading_is_not_asked() -> None:
    table = read_table(table_of("a|1.00", head=("|2023",)), TextFormat.HTML)
    assert table is not None

    assert not years_head_amounts(table)


def test_whole_amounts_that_look_like_years_head_nothing() -> None:
    found = checked(
        "Deposit|2023", "Total staff costs|2097", "Training|1981", "Total|6101"
    )

    assert found.findings == ()


def test_a_total_that_counts_the_first_row_holds() -> None:
    found = checked("Opened|2023", "Rent|1,203.10", "Heat|10.00", "Total|3,236.10")

    assert found.findings == ()
    assert [(t.answer, t.added) for t in found.totals] == [(Answer.HOLDS, (1, 2, 3))]


def test_a_total_that_counts_the_first_row_but_for_rounding_is_left_open() -> None:
    [total] = checked(
        "Opened|2023", "Rent|1,203.10", "Heat|10.00", "Total|3,236.11"
    ).totals

    assert (total.answer, total.why) == (Answer.NOT_JUDGED, Why.PLACES)
