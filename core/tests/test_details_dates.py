"""The dates that ``find_details`` takes out, and what it does not take for one."""

import pytest

from avikala.pipeline.details import find_details, summarise_dates
from details_support import dates_said, details_of, result_of, said, stated


@pytest.mark.parametrize(
    "text",
    [
        "2026-03-12",
        "2026/03/12",
        "2026.03.12",
        "2026-03-12T10:30:00",
        "12 March 2026",
        "12th March, 2026",
        "12th of March 2026",
        "the 12th day of March, 2026",
        "12 Mar 2026",
        "12-Mar-2026",
        "12/Mar/2026",
        "March 12, 2026",
        "Mar 12th 2026",
        "Mar-12-2026",
        "2026-Mar-12",
        "12 MARCH 2026",
        "12$^{th}$ March 2026",
        "12<sup>th</sup> March 2026",
        "**12 March 2026**",
        "१२ मार्च २०२६",
        "12 मार्च, 2026 को",
        "১২ মার্চ ২০২৬",
        "১২ই মার্চ, ২০২৬",
        "মার্চ ১২, ২০২৬",
        "২০২৬ সালের ১২ মার্চ",
        "12\u00a0March\u00a02026",
        "12 Ma\u200brch 2026",
    ],
)
def test_a_date_that_can_mean_one_thing_is_given(text: str) -> None:
    [one] = details_of(f"Signed on {text}.")

    assert (one.kind, one.mark, one.value) == ("date", "as_read", "2026-03-12")
    assert (one.page, one.element) == (1, "p1-1")


@pytest.mark.parametrize(
    ("text", "value"),
    [
        ("25/12/2026", "2026-12-25"),
        ("12/25/2026", "2026-12-25"),
        ("25-12-2026", "2026-12-25"),
        ("25.12.2026", "2026-12-25"),
        ("25 / 12 / 2026", "2026-12-25"),
        ("05/05/2026", "2026-05-05"),
        ("२५/१२/२०२६", "2026-12-25"),
        ("২৫/১২/২০২৬ইং", "2026-12-25"),
        ("২৫-১২-২০২৬ তারিখে", "2026-12-25"),
        ("௨௫/௧௨/௨௦௨௬", "2026-12-25"),
        ("۲۵/۱۲/۲۰۲۶", "2026-12-25"),
        ("Date-25/12/2026", "2026-12-25"),
        ("Dt.25.12.2026", "2026-12-25"),
        ("dated 25.12.2026-reg", "2026-12-25"),
        ("am 1.1.2021", "2021-01-01"),
        ("दिनांकः 25.12.2026", "2026-12-25"),
    ],
)
def test_numbers_of_which_one_is_over_12_can_mean_one_thing(
    text: str, value: str
) -> None:
    assert dates_said(text) == [value]


def test_a_date_of_two_ways_is_unsure_and_no_reading_is_picked() -> None:
    [one] = details_of("Paid on 03/04/2026.")

    assert one.mark == "unsure"
    assert one.value is None
    assert one.readings == ("2026-03-04", "2026-04-03")
    assert one.text == "03/04/2026"
    assert one.why == "day and month can be read either way"


@pytest.mark.parametrize(
    ("order", "value", "first"),
    [("dmy", "2026-04-03", "day"), ("mdy", "2026-03-04", "month")],
)
def test_the_person_can_say_the_order(order: str, value: str, first: str) -> None:
    found = find_details(result_of("Paid on 03/04/2026."), date_order=order)  # pyright: ignore[reportArgumentType]

    [one] = [d for d in found.details if d.kind == "date"]
    assert (one.mark, one.value) == ("as_read", value)
    assert one.why == f"the {first} is first, as you said"


def test_the_persons_order_does_not_change_what_can_mean_one_thing() -> None:
    found = find_details(result_of("On 25/12/2026."), date_order="mdy")

    assert [d.value for d in found.details if d.kind == "date"] == ["2026-12-25"]


def test_another_date_with_the_same_sign_shows_the_order() -> None:
    first, second = details_of("Date 12/03/2026", "Due 28/03/2026")

    assert (first.mark, first.value) == ("as_read", "2026-03-12")
    assert first.why == "order shown by 28/03/2026 on page 2"
    assert second.why is None


@pytest.mark.parametrize(
    "others",
    [
        "due 28.03.2026",  # Another sign.
        "due 28/03/2026 and 03/28/2026",  # Both orders.
        "due 28/03/2026 and 03.28.2026",  # The other order with another sign.
        "due 28/03/26",  # A short year shows nothing.
        "due 2026/03/28",  # Nor does a year that stands first.
        "due 28 March 2026",
    ],
)
def test_the_order_is_not_taken_from_these(others: str) -> None:
    assert dates_said(f"On 12/03/2026, {others}")[0] == ("2026-03-12", "2026-12-03")


def test_two_dates_that_look_alike_are_not_each_others_proof() -> None:
    assert dates_said("03/04/2026 and 05/06/2026") == [
        ("2026-03-04", "2026-04-03"),
        ("2026-05-06", "2026-06-05"),
    ]


@pytest.mark.parametrize(
    "text", ["25/12/26", "25-12-26", "25.12.26", "25 Dec 26", "25-Dec-26", "25 Dec'26"]
)
def test_a_short_year_leaves_the_century_open(text: str) -> None:
    [one] = details_of(f"Dated {text}.")

    assert one.mark == "unsure"
    assert one.readings == ("1926-12-25", "2026-12-25")
    assert one.why == "the century of the year is not written"


def test_a_four_digit_date_of_the_document_leaves_one_century() -> None:
    assert dates_said("Issued 2 January 2026, paid 25/12/26") == [
        "2026-01-02",
        "2026-12-25",
    ]


@pytest.mark.parametrize("text", ["Sizes 10-12-16 mm", "lot 10.12.16", "no 25-12-26"])
def test_a_short_year_with_a_dash_and_nothing_to_say_so_is_taken_for_a_code(
    text: str,
) -> None:
    assert said(text) == []


@pytest.mark.parametrize(
    "text",
    [
        "Date: 25-12-26",
        "দিনাঙ্ক\nতারিখঃ ২৫-১২-২৬",
        "25-12-26 and 4 May 2026",
    ],
)
def test_such_a_date_is_read_where_something_says_it_is_one(text: str) -> None:
    assert "2026-12-25" in str(dates_said(text))


def test_a_short_year_of_two_ways_has_four_readings() -> None:
    assert dates_said("03/04/26") == [
        ("1926-03-04", "1926-04-03", "2026-03-04", "2026-04-03")
    ]


@pytest.mark.parametrize(
    ("text", "why"),
    [
        ("31/02/2026", "no such day"),
        ("29 February 2026", "no such day"),
        ("১৫ ফাল্গুন ১৪৩২", "a date of another calendar; not converted"),
        ("15 फाल्गुन 1947", "a date of another calendar; not converted"),
        ("12 March", "no year is written"),
        ("March 31", "no year is written"),
        ("12/03-2026", "its separators differ"),
    ],
)
def test_what_is_written_as_a_date_and_cannot_be_one_is_said(
    text: str, why: str
) -> None:
    [one] = details_of(f"Held {text}.")

    assert (one.kind, one.mark, one.value, one.readings) == ("date", "unsure", None, ())
    assert one.why is not None
    assert why in one.why


def test_both_days_of_a_span_in_words_are_dates() -> None:
    assert dates_said("Held 12-15 March 2026.") == ["2026-03-12", "2026-03-15"]


def test_a_range_of_two_dates_gives_both() -> None:
    assert dates_said("13.03.2026-25.03.2026") == ["2026-03-13", "2026-03-25"]


@pytest.mark.parametrize(
    "text",
    [
        # Versions, sections and clauses.
        "Version 3.4.2026",
        "version: 10.12.2026",
        "ver. 3.4.2026",
        "v3.4.2026",
        "Release 10.12.2026",
        "Windows 10.0.19045",
        "build 1.2.26",
        "3.4.26",
        "192.168.1.10",
        # Parts and codes.
        "Part No. 12-03-2026",
        "P/N 12/03/2026",
        "SKU: 12-03-2026",
        "Serial 12.03.2026",
        "Part numbers: 12-03-2026, 12-04-2026 and 15-08-2026",
        "Firmware 3.4.2026",
        "INV-12-03-2026",
        "AB/12/03/2026",
        "12-03-2026-A7",
        "report_12-03-2026.pdf",
        "12032026",
        "12-03-20261",
        # Telephone lists, ratios, sums and times.
        "080-2345-6789",
        "+91 98300 12345",
        "1800-12-1234",
        "ratio 16:9 and 4:3",
        "3/4 of 2026",
        "1,500,000",
        "page 3 of 12",
        "FY 2025-26",
        "between 2019-2020",
        "12.05",
        "10:30:45",
        # A month with no day.
        "March 2026",
        "in मार्च 2026",
        "মার্চ ২০২৬",
        "you may 5 times",
        "12 may be enough",
        "the 12 march past",
    ],
)
def test_what_is_no_date_gives_no_detail(text: str) -> None:
    assert said(text) == []


def test_a_number_of_three_parts_is_a_section_only_at_the_head_of_its_line() -> None:
    assert dates_said("The office opens 3.4.2026 for all.") == [
        ("2026-03-04", "2026-04-03")
    ]


def test_a_heading_that_starts_with_a_year_in_its_number_is_a_date() -> None:
    [one] = details_of(("section_heading", "3.4.2026 निरस्तीकरण"))

    assert (one.kind, one.mark) == ("date", "unsure")


def test_a_column_of_parts_and_versions_holds_no_date() -> None:
    table = (
        "<table><tr><th>Part No</th><th>Version</th></tr>"
        "<tr><td>12-03-2026</td><td>3.4.2026</td></tr></table>"
    )

    assert details_of(("table", table)) == []


@pytest.mark.parametrize("text", ["Rev. 03.04.2026", "Date of release: 3.4.2026"])
def test_a_date_of_a_revision_or_a_release_is_still_a_date(text: str) -> None:
    assert dates_said(text) == [("2026-03-04", "2026-04-03")]


def test_a_date_in_a_web_address_is_not_taken_out() -> None:
    assert [kind for kind, _, _ in said("https://example.com/2026-03-12/x")] == [
        "web_address"
    ]


def test_struck_out_text_is_not_stated() -> None:
    assert dates_said("~~12 March 2026~~ 15 March 2026") == ["2026-03-15"]


def test_a_label_before_a_date_is_said_with_it() -> None:
    first, second = details_of("Invoice Date: 25/03/2026   Due date - 25/04/2026")

    assert (first.label, second.label) == ("Invoice Date", "Due date")


def test_a_date_of_a_table_is_placed_by_its_cell() -> None:
    table = (
        "<table><tr><th>Item</th><th>Value Date</th></tr>"
        "<tr><td>rent</td><td>25/03/2026<sup>1</sup></td></tr></table>"
    )

    [one] = details_of(("table", table))

    assert (one.value, one.table, one.row, one.column) == ("2026-03-25", 1, 2, 2)
    assert one.label == "Value Date"


def test_text_as_printed_keeps_its_own_digits() -> None:
    [one] = details_of("তারিখ: ২৫/১২/২০২৬")

    assert one.text == "২৫/১২/২০২৬"
    assert one.label == "তারিখ"


@pytest.mark.parametrize(
    "text",
    [
        "Upgrade from 9.11.26 to 3.2.4 in one step; do not skip release 9.11.26.",
        "Upgrade from 10.1.30 to 5.5.28 in one step.",
        "Move from 3.10.38 to 3.3.23.",
        "Supported from 10.11.26 until 12.11.27.",
        "Fixed on 5.3.26 by the team.",
    ],
)
def test_versions_after_a_word_like_from_are_no_dates(text: str) -> None:
    assert said(text) == []


@pytest.mark.parametrize(
    "blocks",
    [
        "Dated 5.3.26",
        "Date: 5.3.26",
        "दिनांक 5.3.26",
        "তারিখ: ৫.৩.২৬",
        "Dt. 05.03.26",
        ("table", "<table><tr><th>Date</th></tr><tr><td>5.3.26</td></tr></table>"),
    ],
)
def test_a_word_that_names_a_date_still_makes_one_of_it(
    blocks: str | tuple[str, str],
) -> None:
    assert [one.kind for one in details_of(blocks)] == ["date"]


@pytest.mark.parametrize(
    "text",
    [
        "१९६२ की ५ मार्च को",
        "वर्ष १९६२ के ५ मार्च को",
        "५ मार्च सन् १९६२",
        "५ मार्च, सन् १९६२ ई.",
        "৫ মার্চ সন ১৯৬২",
        "সন ১৯৬২ সালের মার্চ মাসের ৫ তারিখে",
        "১৯৬২ সালের মার্চ মাসের ৫ই তারিখে",
        "१९६२ के मार्च महीने की ५ तारीख को",
    ],
)
def test_a_year_that_stands_apart_from_its_day_and_month_is_read(text: str) -> None:
    [one] = details_of(text)

    assert (one.mark, one.value) == ("as_read", "1962-03-05")


def test_a_day_of_a_month_named_as_such_without_a_year_is_said() -> None:
    [one] = details_of("মার্চ মাসের ৫ তারিখে")

    assert (one.value, one.why) == (None, "no year is written")


# What stands before and after a date.


@pytest.mark.parametrize(
    "text",
    [
        "1. 25/12/2026 Opening balance",
        "Age 34. 25/12/2026",
        "Sl 2 - 25/12/2026 NEFT",
        "Chq 45 - 25.12.2026",
        "Period 2025 - 25/12/2026",
        "Total 12.50 - 25/12/2026",
        "Qty 10/ 25-12-2026",
        "Sr. 1 . 25.12.2026",
        "Invoice 7.\t25/12/2026",
    ],
)
def test_a_number_before_a_date_does_not_eat_it(text: str) -> None:
    assert dates_said(text) == ["2026-12-25"]


def test_the_dates_of_a_numbered_statement_are_all_read() -> None:
    text = (
        "1. 13/04/2026 rent 1,200.00\n"
        "2. 14/04/2026 salary 50,000.00\n"
        "3 - 15/04/2026 fee"
    )

    assert dates_said(text) == ["2026-04-13", "2026-04-14", "2026-04-15"]


@pytest.mark.parametrize(
    "text",
    [
        "नाम--25 December 2026",
        "कर्मचन्द--२५ दिसम्बर सन् २०२६ को",
        "कर्मचन्द—२५/१२/२०२६",
        "।२५/१२/२०२६।",
        "Name-25/12/2026",
        "Signed—25/12/2026",
        "Signed⸺25 December 2026",
        "[25.12.2026]",
        "{25/12/2026}",
        "Date:25/12/2026;",
        "Rs.25/12/2026",
        "No.25 December 2026",
        "on25/12/2026",
        "dated25/12/2026",
        "25/12/2026onwards",
        "25/12/2026--end",
        "25 December 2026--कर्मचन्द",
    ],
)
def test_a_dash_a_bracket_or_a_label_before_or_after_hides_no_date(text: str) -> None:
    assert dates_said(text) == ["2026-12-25"]


@pytest.mark.parametrize(
    "text",
    [
        "AB-25-12-2026",
        "INV/25/12/2026",
        "INV-25-12-2026",
        "25-12-2026-A7",
        "x.25.12.2026",
        "a25 December 2026",
        "A1-25/12/2026",
        "part 7-25-12-2026",
    ],
)
def test_a_dash_or_a_minus_inside_a_code_still_makes_no_date(text: str) -> None:
    assert dates_said(text) == []


# Days, months and years that stand otherwise.


@pytest.mark.parametrize(
    "text",
    [
        "(ক)১৯৭১ খ্রীষ্টাব্দের মার্চ মাসের ২৬ তারিখে",
        "১৯৭১ খ্রিস্টাব্দের ২৬ মার্চ",
        "২৬শে মার্চ, ইং ১৯৭১",
        "२६ मार्च, सन् १९७१ ई०",
        "१९७१ ईस्वी के मार्च महीने की २६ तारीख",
        "26 . 03 . 1971",
        "26. 03. 1971",
        "26 ला मार्च 1971",
        "\uff12\uff16/\uff10\uff13/\uff11\uff19\uff17\uff11",  # Full width.
        "26\\.03\\.1971",
        "26&nbsp;March&nbsp;1971",
        "Dated <sup>1</sup>26/03/1971<sup>2</sup>",
    ],
)
def test_it_is_read_where_it_can_mean_one_thing(text: str) -> None:
    assert dates_said(text) == ["1971-03-26"]


@pytest.mark.parametrize(
    "blocks",
    [
        "12/03/\n2026",
        ("table", "<table><tr><td>12</td><td>March</td><td>2026</td></tr></table>"),
        ("table", "<table><tr><td>12</td><td>03</td><td>2026</td></tr></table>"),
        "Due on 13/03.",
        "3/5 March 2026",
        "1. 2. 2026",
        "12/03/1726",
        "1 January 3000",
        "12 March 2569 B.E.",
        "12/03/20261",
        ["Due by", "13/03"],
    ],
)
def test_what_cannot_be_read_safely_leaves_the_range_open(
    blocks: str | tuple[str, str] | list[str],
) -> None:
    result = result_of(blocks)

    assert summarise_dates(result, find_details(result)).dates_open == 1


@pytest.mark.parametrize(
    "text",
    [
        "Cut at 3/4 of an inch",
        "Mix in the ratio 1/2 by weight",
        "Lines 12\nof the text of 2026",
        "Pages 12-13 of 2026",
        "Total 12\n2026 units",
    ],
)
def test_a_fraction_or_a_count_leaves_the_range_closed(text: str) -> None:
    result = result_of(text)

    assert summarise_dates(result, find_details(result)).dates_open == 0


@pytest.mark.parametrize(
    "other",
    ["shipped 03/25/26", "shipped 03.25.2026", "shipped 3/25/26"],
)
def test_a_date_of_the_other_order_cancels_whatever_its_year(other: str) -> None:
    text = f"Paid 13/03/2026, {other}, due 04/05/2026."

    assert dates_said(text)[-1] == ("2026-04-05", "2026-05-04")


@pytest.mark.parametrize(
    "blocks",
    [
        ("table", "<table><tr><td>1</td><td>10</td><td>2000</td></tr></table>"),
        ("table", "<table><tr><td>3</td><td>12</td><td>1850</td></tr></table>"),
        ["Page 3", "March in review"],
        (
            "table",
            "<table><tr><td>Room 12</td></tr><tr><td>March past</td></tr></table>",
        ),
    ],
)
def test_numbers_that_only_stand_together_leave_the_range_closed(
    blocks: str | tuple[str, str] | list[str],
) -> None:
    result = result_of(blocks)

    assert summarise_dates(result, find_details(result)).dates_open == 0


def test_a_date_broken_over_two_rows_after_its_separator_is_said() -> None:
    result = result_of(
        ("table", "<table><tr><td>12/03/</td></tr><tr><td>2026</td></tr></table>")
    )

    assert summarise_dates(result, find_details(result)).dates_open == 1


@pytest.mark.parametrize(
    "text",
    [
        "w.e.f.25/03/2026",
        "i.e.25/03/2026",
        "D.O.J.25/03/2026",
    ],
)
def test_an_abbreviation_run_on_before_a_date_hides_it_not(text: str) -> None:
    assert dates_said(text) == ["2026-03-25"]


def test_both_ends_of_a_span_run_on_with_a_word_are_read() -> None:
    assert dates_said("25/03/2026to28/03/2026") == ["2026-03-25", "2026-03-28"]


# A range of days before a date.


@pytest.mark.parametrize(
    "text",
    [
        "12-14/07/2026",
        "12-14.07.2026",
        "12\u201314/07/2026",
        "Camp 12 to 14/07/2026",
        "12 \u0938\u0947 14/07/2026",
        "on 12 and 14/07/2026",
        "from 12 - 14/07/2026",
        "12.07 - 14.07.2026",
        "12/07-14/07/2026",
        "12/07 to 14/07/2026",
    ],
)
def test_both_ends_of_a_range_of_days_are_dates(text: str) -> None:
    result = result_of(text)
    found = find_details(result)

    assert [one.value for one in stated(found)] == ["2026-07-12", "2026-07-14"]
    assert summarise_dates(result, found).dates_open == 0


def test_a_range_over_two_months_is_read() -> None:
    assert dates_said("14.06 - 18.07.2026") == ["2026-06-14", "2026-07-18"]


@pytest.mark.parametrize(
    "text",
    ["3-5/07/2026", "30-14/07/2026", "28.12 - 14.01.2026", "Camp 3 to 5/07/2026"],
)
def test_a_range_that_cannot_be_read_safely_leaves_the_range_open(text: str) -> None:
    result = result_of(text)

    assert summarise_dates(result, find_details(result)).dates_open == 1


@pytest.mark.parametrize(
    "text",
    ["Sl 2 - 25/12/2026", "Room 12 - 25/12/2026", "Qty 10/ 25-12-2026"],
)
def test_a_number_and_a_dash_before_a_date_start_no_range(text: str) -> None:
    result = result_of(text)
    found = find_details(result)

    assert [one.value for one in stated(found)] == ["2026-12-25"]
    assert summarise_dates(result, found).dates_open == 0


# A date in words over two lines.


@pytest.mark.parametrize(
    "text",
    [
        "14th\nJuly, 2026",
        "14 July,\n2026",
        "Date: 14\nJuly 2026",
        "July\n14, 2026",
        "14\nJuly\n2026",
        "\u09e7\u09ea\n\u099c\u09c1\u09b2\u09be\u0987 \u09e8\u09e6\u09e8\u09ec",
    ],
)
def test_a_line_break_is_a_space_for_a_date_in_words(text: str) -> None:
    assert dates_said(text) == ["2026-07-14"]


# A year of four digits in the third place makes a date of it.


@pytest.mark.parametrize(
    "text",
    [
        "1.3.2026 Payment received from the tenant",
        "5.3.2026 Minutes",
        "Section 3\n1.3.2026 Minutes",
    ],
)
def test_a_date_at_the_start_of_a_line_numbers_no_section(text: str) -> None:
    [[first, last]] = dates_said(text)

    assert (first[:4], last[:4]) == ("2026", "2026")


# What names a time and no day.


@pytest.mark.parametrize(
    "text",
    [
        "Report for March 2026",
        "Statement: Dec, 2025",
        "মার্চ ২০২৬ প্রতিবেদন",
        "मार्च 2026 की रिपोर्ट",
        "২০২৬ সালের মার্চ",
        "Minutes of 2026-March",
        "Due on 12/03",
        "மார்ச் 2026 அறிக்கை",
        "ગુજરાત અહેવાલ વર્ષ ૨૦૨૬ માટે",
    ],
)
def test_a_month_or_a_day_that_is_not_whole_leaves_the_range_open(text: str) -> None:
    result = result_of(text)
    found = find_details(result)

    assert dates_said(text) == []
    assert summarise_dates(result, found).dates_open == 1
    looked = {one.kind: one for one in found.looked_for}
    assert looked["date"].why == "something that may be a date was not taken for one"


@pytest.mark.parametrize(
    "text",
    [
        "March past the stand",
        "You may 2026 times try",
        "அறிக்கை பற்றிய குறிப்பு",
        "A long report in English with one word, அறிக்கை, and the year 2026.",
        "Folio 20260312",
    ],
)
def test_no_month_of_a_year_leaves_the_range_closed(text: str) -> None:
    result = result_of(text)

    assert summarise_dates(result, find_details(result)).dates_open == 0


# A short year that nothing settles.


def test_a_date_of_an_open_century_is_listed_and_is_not_in_the_range() -> None:
    result = result_of("Signed 12/03/26.")
    found = find_details(result)

    [one] = stated(found)
    facts = summarise_dates(result, found)

    assert len(one.readings) == 4
    assert (facts.dates, facts.dates_unsure, facts.dates_open) == (0, 0, 1)
    assert (facts.date_first, facts.date_last) == (None, None)


def test_a_date_of_two_orders_stays_in_the_range() -> None:
    result = result_of("Signed 03/04/2026.")
    facts = summarise_dates(result, find_details(result))

    assert (facts.date_first, facts.date_last) == (20260304, 20260403)


@pytest.mark.parametrize(
    "text",
    [
        "3.4.2026 Termination of this agreement",
        "3.4.1 Scope\nas set out in 3.4.2026 here",
    ],
)
def test_a_year_of_four_digits_makes_no_section_number(text: str) -> None:
    assert dates_said(text) == [("2026-03-04", "2026-04-03")]


@pytest.mark.parametrize("text", ["Section 3.4.26", "see clause 3.4.26 above"])
def test_a_section_with_a_short_number_is_still_no_date(text: str) -> None:
    assert details_of(text) == []


# Days that share a month or a year.


@pytest.mark.parametrize(
    ("text", "days"),
    [
        ("10 to 24 November 2025", ["11-10", "11-24"]),
        ("2\u201314 August 2026", ["08-02", "08-14"]),
        ("Dates of visit: 10, 12 and 22 December 2025", ["12-10", "12-12", "12-22"]),
        ("4 and 18 December 2024", ["12-04", "12-18"]),
        ("1 August to 15 October 2025", ["08-01", "10-15"]),
        ("17 June \u2013 28 July 2024", ["06-17", "07-28"]),
        ("७ से १४ मार्च २०२५", ["03-07", "03-14"]),
        ("सत्र 7, 9 और 21 मार्च 2024 को हुए।", ["03-07", "03-09", "03-21"]),
        ("१, ६ और २६ फरवरी २०२५", ["02-01", "02-06", "02-26"]),
        ("10 सितंबर से 28 नवंबर 2025", ["09-10", "11-28"]),
        ("৩ থেকে ১৭ এপ্রিল ২০২৬", ["04-03", "04-17"]),
        ("২১, ২৩ ও ২৬ নভেম্বর ২০২৬", ["11-21", "11-23", "11-26"]),
        ("১৫ মে থেকে ২০ জুলাই ২০২৫", ["05-15", "07-20"]),
        ("5, 6 ও 8 ফেব্রুয়ারি 2026", ["02-05", "02-06", "02-08"]),
        ("২২শে ও ২৪শে মার্চ, ২০২৬", ["03-22", "03-24"]),
        ("Sessions on March 7, 9 and 21, 2024.", ["03-07", "03-09", "03-21"]),
        ("March 3-5, 2026", ["03-03", "03-05"]),
        ("August 1 to October 15, 2025", ["08-01", "10-15"]),
        ("७ मार्च से ९ अप्रैल तक, २०२६", ["03-07", "04-09"]),
        ("4th, 5th & 23rd May 2026", ["05-04", "05-05", "05-23"]),
    ],
)
def test_each_day_of_a_list_is_a_date(text: str, days: list[str]) -> None:
    result = result_of(text)
    found = find_details(result)

    values = [one.value for one in stated(found)]
    assert [str(value)[5:] for value in values] == days
    assert {one.mark for one in stated(found)} == {"as_read"}
    assert summarise_dates(result, found).dates_open == 0


def test_the_days_of_a_list_are_quoted_as_printed() -> None:
    found = details_of("Visits: 10, 12 and 22 December 2025.")

    assert [one.text for one in found] == ["10", "12", "22 December 2025"]


@pytest.mark.parametrize(
    "text",
    [
        "10, 12 and 22 items by December 2025",
        "Room 3 and 12 March 2026",
        "Page 3 to 5 March 2026",
        "Ward 5, 12 March 2026",
        "Rs. 5 and 10 March 2026",
        "Sl 2 - 14 August 2026",
        "22, 10 and 5 December 2025",
        "28 December to 5 January 2026",
        "Items 3/5 March 2026",
        "Classes 1 and 12 March 2026",
        "Invoices 3 and 12 March 2026",
        "Tickets 4 to 12 March 2026",
    ],
)
def test_a_number_that_may_be_no_day_is_no_date(text: str) -> None:
    result = result_of(text)
    found = find_details(result)

    given = [str(one.value) for one in stated(found) if one.value]
    assert all(
        value[5:] in ("03-12", "03-05", "03-10", "08-14", "12-05", "01-05")
        for value in given
    )
    assert len(given) <= 1
    assert summarise_dates(result, found).dates_open == 1


def test_a_span_after_a_date_written_as_numbers_opens_nothing() -> None:
    result = result_of("2025-07-16 থেকে ২২শে নভেম্বর, ২০২৭ পর্যন্ত")
    found = find_details(result)

    assert [one.value for one in stated(found)] == ["2025-07-16", "2027-11-22"]
    assert summarise_dates(result, found).dates_open == 0


# A number of a paragraph or a rule.


@pytest.mark.parametrize(
    "text",
    [
        "The limits in paragraph 8.3.2024 apply.",
        "Section 5.7.2025",
        "see clause 3.4.2026 above",
        "Clause 7.2.2027 overrides clause 1.5.2025.",
        "paragraphs 4.4.2024 and 5.4.2025",
        "para 8.3.2024, rule 2.8.2028, article 1.2.2025",
        "Annex 1.2.2025 and item 5.3.2026",
        "Version 3.4.2026, No. 12.03.2026, § 3.4.2026",
        "अनुच्छेद 8.2.2025 की सीमाएँ",
        "खंड 2.8.2028 खंड 4.10 से ऊपर, धारा 5.3.2028, नियम 1.2.2025",
        "অনুচ্ছেদ \u09eb.\u09ea.\u09e8\u09e6\u09e8\u09eb অনুচ্ছেদ "
        "\u09ea.\u09ea.\u09e8\u09e6\u09e8\u09ea-এর উপরে",
        "ধারা 5.8.2028-এ দেখুন, খণ্ড নয়, বিধি 2.3.2026",
    ],
)
def test_a_number_right_after_a_word_of_reference_is_no_date(text: str) -> None:
    result = result_of(text)
    found = find_details(result)

    assert stated(found) == []
    # It has the shape of a whole date, so it is not left without a word.
    assert summarise_dates(result, found).dates_open == 1


@pytest.mark.parametrize(
    "text",
    [
        "Figure 3.10.2027 shows the seal",
        "Table 9.12.27 lists the fees",
        "Fig. 2.4.2026 and Figs. 4.10.2027",
        "Tables: 3.10.2027",
        "see Chapter #4.11.2026",
        "Part 3.4.2026 of the manual",
        "Appendix 1.2.2025, Appendices 3.4.2025",
        "Exhibit 4.5.2026 and Drawing 7.8.2025",
        "Plate 1.1.2026, Equation 2.3.2025, eqn. 2.4.2025",
        "Page 3.4.2026, pp. 3.5.2026",
        "Sheet 5.6.2027 and Step 6.7.2026",
        "Releases 3.4.2026, Build: 10.12.2026, firmware # 3.6.2026",
        "Schedule 3.4.2026 lists the goods",
        "चित्र 3.10.2027, सारणी 9.12.2027, तालिका: 9.11.2027",
        "अध्याय 3.4.2026, परिशिष्ट 3.5.2026, पृष्ठ 3.6.2026",
        "চিত্র 3.10.2027, সারণি 9.12.2027, সারণী 9.11.2027",
        "অধ্যায় 3.4.2026, পরিশিষ্ট 3.5.2026, পৃষ্ঠা 3.6.2026",
    ],
)
def test_a_number_of_a_figure_or_a_page_is_no_date(text: str) -> None:
    assert details_of(text) == []


@pytest.mark.parametrize(
    "text",
    [
        "The schedule for 25.12.2026 is fixed.",
        "Work on the schedule on 25.12.2026.",
        "Note 25.12.2026",
        "Figure 25/12/2026",
        "See page: 25/12/2026",
        "Part 25/12/2026",
        "Chapter 25 December 2026",
        "Page 25 December 2026",
        "Date of release: 25.12.2026",
        "Date of build: 25.12.2026",
        "The partner signed 25.12.2026",
        "Signed S. P. 25.12.2026",
    ],
)
def test_a_date_after_such_a_word_otherwise_written_is_still_a_date(text: str) -> None:
    assert dates_said(text) == ["2026-12-25"]


def test_a_schedule_of_days_names_them_all() -> None:
    assert dates_said("Schedule: 10 and 12 March 2026") == ["2026-03-10", "2026-03-12"]


# Whatever stands beside a whole date, it is found, or said to be passed over.

_WHOLE_DATES = (
    "2026-06-10",
    "03/04/2026",
    "10.06.2026",
    "10-06-2026",
    "10 June 2026",
    "June 10, 2026",
    "৯ এপ্রিল ২০২৪",
    "12 मार्च 2026",
)
_BEFORE = (
    "",
    "Extend clause 2 to ",
    "page 2. To ",
    "from 3 to ",
    "clause 4-",
    "Nos. 2 bis ",
    "धारा 2 और ",
    "धारा 2 से ",
    "ধারা 2 থেকে ",
    "Invoice ",
    "Ref. ",
    "Part no. ",
    "version ",
    "Figs. 4.4.2024 and ",
    "section ",
    "§ ",
    "No. 5 & ",
    "sl.no.3 ",
    "model ",
    "serial 7 / ",
    "items 1-",
    "Room 4, 5 and ",
    "between 5 and ",
    "1. ",
    "12, ",
    "2025-",
    "Rs. 500 on ",
    "w.e.f.",
    "date of ",
    "A-",
    "x",
    "(",
)
_AFTER = ("", ".", " to 5", "-5", "/2", " onwards", ".1", " 10:30", ",", ")", " and 4")


@pytest.mark.parametrize("date", _WHOLE_DATES)
def test_a_whole_date_is_found_or_said_to_be_passed_over(date: str) -> None:
    lost: list[str] = []
    for before in _BEFORE:
        for after in _AFTER:
            if before == "x" and date[0].isalpha():
                continue  # ``xJune`` is another word.
            text = f"{before}{date}{after}"
            found = find_details(result_of(text))
            given = [one.text or "" for one in found.details if one.kind == "date"]
            said = (
                found.passed_over and summarise_dates(result_of(text), found).dates_open
            )
            if not (any(date[-4:] in one for one in given) or said):
                lost.append(text)

    assert lost == []


@pytest.mark.parametrize(
    "before", ["Extend clause 2 to ", "page 2. To ", "धारा 2 और ", "from 3 to "]
)
def test_a_reference_by_a_bare_number_does_not_reach_a_date(before: str) -> None:
    found = find_details(result_of(f"{before}2026-06-10."))

    assert [one.value for one in stated(found) if one.kind == "date"] == ["2026-06-10"]
