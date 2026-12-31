"""The figures of a piece of a long table: those of its rows."""

from collections.abc import Collection

import pytest

from avikala.pipeline.details import (
    Contents,
    DateSummary,
    count_contents,
    find_details,
    summarise_dates,
)
from avikala.result import Result
from details_support import result_of

TABLE = (
    "<table><caption>Statement of 1 April 2025</caption>"
    "<tr><th>Date</th><th>Particulars</th></tr>"
    "<tr><td>03/01/2026</td><td>Opening entry</td></tr>"
    "<tr><td>15/02/2026</td><td>আমার মাসের বেতন ব্যাংকে জমা পড়েছে</td></tr>"
    "<tr><td>20/03/2026</td><td>Rent paid</td></tr>"
    "</table>"
)


def table_result(table: str = TABLE) -> Result:
    return result_of([("table", table), "Printed on 31/12/2026"])


def piece(result: Result, rows: Collection[int]) -> tuple[Contents, DateSummary]:
    elements = result.elements[:1]
    chosen = {"p1-1": rows}
    found = find_details(result)
    return (
        count_contents(result, elements, rows=chosen),
        summarise_dates(result, found, elements, rows=chosen),
    )


def test_a_piece_holds_the_dates_and_words_of_its_rows_alone() -> None:
    counts, dates = piece(table_result(), [3, 4])

    assert (dates.date_first, dates.date_last) == (20260215, 20260320)
    assert (dates.dates, dates.dates_open) == (2, 0)
    assert (counts.words, counts.tables) == (10, 1)
    assert counts.scripts == "Bengali, Latin"


def test_the_caption_goes_with_the_first_row() -> None:
    _, first = piece(table_result(), [1, 2])

    assert (first.date_first, first.dates) == (20250401, 2)


def test_the_rows_sum_to_the_table() -> None:
    result = table_result()
    found = find_details(result)
    whole_counts = count_contents(result, result.elements[:1])
    whole_dates = summarise_dates(result, found, result.elements[:1])

    pieces = [piece(result, [row]) for row in (1, 2, 3, 4)]

    assert sum(c.words or 0 for c, _ in pieces) == whole_counts.words
    assert sum(c.characters for c, _ in pieces) == whole_counts.characters
    assert sum(d.dates for _, d in pieces) == whole_dates.dates
    firsts = [d.date_first for _, d in pieces if d.date_first is not None]
    lasts = [d.date_last for _, d in pieces if d.date_last is not None]
    assert (min(firsts), max(lasts)) == (whole_dates.date_first, whole_dates.date_last)
    empty = {c.page_empty_percent for c, _ in pieces}
    assert empty == {whole_counts.page_empty_percent}


def test_a_birth_date_or_a_thing_not_taken_opens_only_its_rows() -> None:
    result = table_result(
        "<table><tr><td>Invoice 12/03/2026</td></tr>"
        "<tr><td>DOB 25/03/1990</td></tr>"
        "<tr><td>Paid in March 2026</td></tr>"
        "<tr><td>3 March 2026</td></tr>"
        "<tr><td>Nothing here</td></tr></table>"
    )
    found = find_details(result)
    assert [(one.element, one.row) for one in found.passed_over_rows] == [("p1-1", 3)]

    opened = [piece(result, [row])[1].dates_open for row in range(1, 6)]

    assert opened == [0, 1, 1, 0, 0]
    assert piece(result, range(1, 6))[1].dates_open == 1


def test_rows_are_of_a_table_that_was_read_and_has_them() -> None:
    result = table_result()

    with pytest.raises(ValueError, match="table that was read"):
        count_contents(result, rows={"p1-2": [1]})
    with pytest.raises(ValueError, match="no such row"):
        count_contents(result, rows={"p1-1": [9]})
    with pytest.raises(ValueError, match="no such row"):
        summarise_dates(result, find_details(result), rows={"p1-1": [0]})


def test_rows_of_a_table_elsewhere_change_nothing() -> None:
    result = table_result()
    text = result.elements[1:]

    assert count_contents(result, text, rows={"p1-1": [2]}) == count_contents(
        result, text
    )


def test_what_was_not_taken_in_a_caption_opens_row_1_alone() -> None:
    result = table_result(
        "<table><caption>Accounts of March 2026</caption>"
        "<tr><td>Rent</td></tr><tr><td>Fees</td></tr></table>"
    )

    assert [piece(result, [row])[1].dates_open for row in (1, 2)] == [1, 0]


def test_a_table_read_unsurely_leaves_every_piece_of_it_open() -> None:
    result = table_result()
    doubted = Result.model_validate(
        result.model_dump(mode="json")
        | {
            "findings": [
                {
                    "check": "unsure_reading",
                    "rule": "unsure_part",
                    "kind": "doubtful",
                    "page": 1,
                    "element": "p1-1",
                    "reason": "doubted",
                }
            ]
        },
        strict=False,
    )

    for rows in ([1, 2], [3, 4]):
        assert piece(doubted, rows)[1].dates_open == 1
