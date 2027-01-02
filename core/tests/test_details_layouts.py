"""Layouts that a birth date or a personal number hides in, and text that only
looks like markup."""

import time

import pytest

from avikala.pipeline.details import count_contents, find_details, summarise_dates
from avikala.result import Result
from details_support import result_of, stated

# Text that only looks like markup.


def test_a_less_than_sign_takes_no_text_away() -> None:
    result = result_of("Valid if age<limit by 31/03/2026 or qty>5")

    found = find_details(result)

    assert [one.value for one in stated(found)] == ["2026-03-31"]


def test_an_address_in_angle_brackets_is_still_counted() -> None:
    found = find_details(result_of("Asha <asha@namuna.example> wrote."))

    assert [(one.kind, one.count) for one in found.left_out] == [("email", 1)]


def test_code_is_counted_as_it_stands() -> None:
    code = "#include <stdio.h>\n#include <stdlib.h>"

    counts = count_contents(result_of([("code", code)]))

    assert counts.characters == len(code) - 1
    assert count_contents(result_of([("code", "__init__")])).characters == 8
    markup = '<div class="a">x</div>'
    assert count_contents(result_of([("code", markup)])).characters == len(markup)


# Tables as the default reader writes them: cells of one kind alone.


def table(*rows: str) -> Result:
    """A table of ``td`` cells; a row is its cells parted by ``|``."""
    held = "".join(
        "<tr>" + "".join(f"<td>{cell}</td>" for cell in row.split("|")) + "</tr>"
        for row in rows
    )
    return result_of([("table", f"<table>{held}</table>")])


DATES = ("12/03/1990", "04/11/1985", "25/07/1979", "19/01/2001", "30/09/1996")
ISO = {"1990-03-12", "1985-11-04", "1979-07-25", "2001-01-19", "1996-09-30"}


def born_is_left_out(result: Result, count: int = 5) -> None:
    found = find_details(result)
    plain = {
        reading
        for one in stated(found)
        if one.kind == "date"
        for reading in (one.readings or (str(one.value),))
    }

    assert plain.isdisjoint(ISO), plain
    assert sum(one.count for one in found.left_out if one.kind == "birth_date") == count
    facts = summarise_dates(result, found)
    assert (facts.date_first or 0) > 20100000 or facts.dates == 0
    assert facts.dates_open == 1


@pytest.mark.parametrize(
    "label", ["Date of Birth", "DOB", "जन्म तिथि", "জন্ম তারিখ", "D.O.B."]
)
def test_a_column_is_ruled_under_a_title_row(label: str) -> None:
    rows = ["Nominees|", f"Name|{label}"] + [f"Asha|{d}" for d in DATES]

    born_is_left_out(table(*rows))


def test_a_column_is_ruled_under_two_titles() -> None:
    rows = ["Namuna Society|", "List of members|", "Name|Date of Birth"]
    rows += [f"Asha|{d}" for d in DATES]

    born_is_left_out(table(*rows))


@pytest.mark.parametrize("label", ["Date of Birth", "जन्म तिथि", "জন্ম তারিখ"])
def test_a_row_is_ruled_to_its_end(label: str) -> None:
    born_is_left_out(table(f"{label}|" + "|".join(DATES)))


@pytest.mark.parametrize(
    "heads", [("Date of", "Birth"), ("Date", "of Birth"), ("জন্ম", "তারিখ")]
)
def test_a_heading_over_two_rows_is_one(heads: tuple[str, str]) -> None:
    rows = [f"Name|{heads[0]}", f"|{heads[1]}"] + [f"Asha|{d}" for d in DATES]

    born_is_left_out(table(*rows))


def test_a_label_over_rows_of_a_row_label_is_one() -> None:
    born_is_left_out(table("Date of|Birth|" + "|".join(DATES)))


def test_another_date_label_takes_the_column_over() -> None:
    result = table(
        "Name|Date of Birth|Date of Joining",
        "Asha|12/03/1990|21/04/2020",
        "Date of Issue||25/05/2021",
    )

    found = find_details(result)

    assert [one.value for one in stated(found)] == ["2020-04-21", "2021-05-25"]


def test_a_form_of_two_pairs_a_row_keeps_the_other_date() -> None:
    result = table("Date of Birth|12/03/1990|Date of Joining|21/04/2020")

    found = find_details(result)

    assert [one.value for one in stated(found)] == ["2020-04-21"]


@pytest.mark.parametrize("heading", ["Aadhaar No.", "आधार संख्या", "আধার নম্বর", "PAN"])
def test_the_other_personal_kinds_are_ruled_as_far(heading: str) -> None:
    value = "ABCPK1234L" if heading == "PAN" else "999923998862"
    rows = ["Members|", f"Name|{heading}"] + [f"Asha|{value}"] * 5

    found = find_details(table(*rows))

    assert [one for one in stated(found) if value in str(one.value)] == []
    assert sum(one.count for one in found.left_out) == 5


def test_a_row_of_numbers_is_ruled_to_its_end() -> None:
    found = find_details(table("Aadhaar No.|" + "|".join(["999923998862"] * 5)))

    assert sum(one.count for one in found.left_out) == 5


# A page read whole, as Markdown.


def whole_page(markdown: str) -> Result:
    data = result_of("x").model_dump(mode="json")
    data["elements"][0] |= {
        "type": "other",
        "text": markdown,
        "text_format": "markdown",
    }
    return Result.model_validate(data, strict=False)


def test_a_page_read_whole_is_counted_by_its_marks() -> None:
    result = whole_page(
        "# A\n\n## B\n\n![seal](s.png)\n\nSee [the terms](http://a.example/t) "
        "and **pay** `now`.\n\n$$x = 1$$\n\n```\n# not a heading\n```"
    )

    counts = count_contents(result)

    assert (counts.headings, counts.pictures, counts.pictures_not_read) == (2, 1, 1)
    assert (counts.formulas, counts.code_blocks) == (1, 1)
    plain = ["A", "B", "See the terms and pay now.", "x = 1", "# not a heading"]
    assert counts.characters == sum(map(len, plain))


# SVG, a Vue template and a list in capitals are no HTML or SQL.


@pytest.mark.parametrize(
    "text",
    [
        '<svg viewBox="0 0 1 1"><path d="M0 0"/></svg>',
        '<template>\n  <div v-if="ok">{{ name }}</div>\n</template>',
        "SELECT ONE FROM THE LIST BELOW",
    ],
)
def test_what_only_looks_like_html_or_sql_has_no_name(text: str) -> None:
    counts = count_contents(result_of([("code", text)]))

    assert counts.code_language is None


@pytest.mark.parametrize(
    "rows",
    [
        ("12/03/1990|Date of Birth",),
        ("12/03/1990|जन्म तिथि",),
        ("Asha|12/03/1990", "|Date of Birth"),
    ],
)
def test_a_label_after_its_date_rules_it(rows: tuple[str, ...]) -> None:
    born_is_left_out(table(*rows), 1)


def test_a_label_after_a_date_of_another_kind_does_not() -> None:
    found = find_details(table("Invoice date|21/04/2020|Date of Birth|12/03/1990"))

    assert [one.value for one in stated(found)] == ["2020-04-21"]


def test_a_number_before_its_label_is_left_out() -> None:
    found = find_details(table("999923998862|Aadhaar No."))

    assert [(one.kind, one.count) for one in found.left_out] == [("aadhaar", 1)]


# A table that goes on without headings.


def table_text(*rows: str) -> str:
    return (
        "<table>"
        + "".join(
            "<tr>" + "".join(f"<td>{cell}</td>" for cell in row.split("|")) + "</tr>"
            for row in rows
        )
        + "</table>"
    )


HEADED = table_text("Name|Date of Birth", "Asha|12/03/1990")
MORE = table_text("Ravi|04/11/1985", "Mina|25/07/1979", "Joy|19/01/2001")


@pytest.mark.parametrize(
    "between",
    [[], [("page_footer", "Page 1")], [("paragraph", "Contd.")]],
    ids=["next", "after a footer", "after a note"],
)
def test_a_birth_column_goes_on_in_a_table_without_headings(
    between: list[tuple[str, str]],
) -> None:
    result = result_of([("table", HEADED), *between], [("table", MORE)])

    born_is_left_out(result, 4)


def test_a_table_of_its_own_headings_or_width_is_not_that_one() -> None:
    other = table_text("Item|Due date", "Rent|21/04/2020")
    narrow = table_text("21/05/2020")

    for second in (other, narrow):
        found = find_details(result_of([("table", HEADED), ("table", second)]))

        assert [one.kind for one in stated(found) if one.kind == "date"] == ["date"]


@pytest.mark.parametrize("heads", [("Date of", "Birth"), ("জন্ম", "তারিখ")])
def test_a_row_label_over_two_rows_is_one(heads: tuple[str, str]) -> None:
    rows = [f"{heads[0]}|12/03/1990|04/11/1985", f"{heads[1]}|25/07/1979|19/01/2001"]

    born_is_left_out(table(*rows), 4)


# A list under a label.


@pytest.mark.parametrize("label", ["Date of birth:", "Dates of birth", "DOB"])
def test_the_whole_list_under_a_label_is_of_births(label: str) -> None:
    result = result_of(
        [
            ("section_heading", label),
            ("list_item", "Asha - 12/03/1990"),
            ("list_item", "Ravi - 04/11/1985"),
            "Mina 25/07/1979",
            "19/01/2001",
            "30/09/1996",
            ("section_heading", "Meetings"),
            "Held on 21/04/2020.",
        ]
    )

    found = find_details(result)

    assert [one.value for one in stated(found)] == ["2020-04-21"]
    assert summarise_dates(result, found).dates_open == 1


def test_a_list_ends_at_a_paragraph_that_is_none() -> None:
    result = result_of(
        [
            "Date of birth:",
            "12/03/1990",
            "The parties agree that this contract starts on 21/04/2020 and ends "
            "on 25/05/2021, unless either of them ends it sooner in writing.",
        ]
    )

    found = find_details(result)

    assert [one.value for one in stated(found)] == ["2020-04-21", "2021-05-25"]


# A label is a cell of its own words.


@pytest.mark.parametrize(
    "prose",
    [
        "Costs born by the tenant",
        "All taxes are born by the lessee",
        "The date of birth of the holder is not held.",
    ],
)
def test_a_word_in_a_sentence_rules_no_column(prose: str) -> None:
    found = find_details(table(f"Clause|{prose}", "Start|21/04/2020", "End|25/05/2021"))

    assert [one.value for one in stated(found)] == ["2020-04-21", "2021-05-25"]


@pytest.mark.parametrize(
    "label", ["Born", "Born on", "Date of birth of the nominee", "DOB (dd/mm/yyyy)"]
)
def test_a_short_label_still_rules(label: str) -> None:
    born_is_left_out(table(f"Name|{label}", *[f"Asha|{d}" for d in DATES]))


# Pieces of a long table.


def test_a_piece_of_a_long_table_takes_little_time() -> None:
    def spent(rows: int) -> float:
        held = table_text(*["Paid 21/04/2020|500|in March 2026"] * rows)
        result = result_of([("table", held)])
        found = find_details(result)
        started = time.process_time()
        for first in range(1, rows, 5):
            chosen = {"p1-1": range(first, min(first + 5, rows + 1))}
            count_contents(result, result.elements, rows=chosen)
            summarise_dates(result, found, result.elements, rows=chosen)
        return time.process_time() - started

    small, large = spent(500), spent(2000)

    assert large < 8 * small + 0.5


# The markup of a page read whole.


def test_code_and_tables_of_a_page_read_whole_are_counted_as_the_docs_say() -> None:
    code = "a = x<b>y</b> and __init__ &amp; z"
    page = f"| Item | Rs |\n|---|---|\n| Tea | 5 |\n\n```\n{code}\n```"

    counts = count_contents(whole_page(page))

    assert counts.characters == len("Item Rs") + len("Tea 5") + len(code)
    html_page = "<table><tr><td>Tea</td><td>5</td></tr></table>"
    assert count_contents(whole_page(html_page)).characters == len("Tea 5")
