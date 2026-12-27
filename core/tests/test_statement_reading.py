"""What the statement check makes of layouts, of what it cannot read and of
input no statement would hold."""

import time
from decimal import Decimal

import pytest

from slm_ocr.pipeline.financial import (
    Answer,
    Fits,
    Rule,
    StatementReport,
    TextBlock,
    Why,
    check_statement,
    content_of,
    statement_check,
    summary_lines,
)
from slm_ocr.pipeline.financial.money import (
    decimal_mark_in,
    one_digit_apart,
    read_amount,
)
from slm_ocr.pipeline.financial.statement_dates import newest_first
from slm_ocr.result import ElementStatus
from statement_support import (
    HEADINGS,
    LINES,
    Block,
    british,
    check,
    result,
    table,
    text,
)


def answers(report: StatementReport, rule: Rule) -> list[Answer]:
    return [made.answer for made in report.checks if made.rule is rule]


def whys(report: StatementReport) -> set[Why | None]:
    return {made.why for made in report.checks if made.why is not None}


SIGNED = ["Date", "Details", "Amount", "Balance"]


def signed(*lines: list[str], opening: str = "100.00") -> Block:
    return table([SIGNED, ["01 Mar", "Opening balance", "", opening], *lines])


def test_one_column_headed_for_both_sides() -> None:
    report = check(
        table(
            [
                ["Date", "Details", "Debit/Credit", "Balance"],
                ["01 Mar", "Opening balance", "", "100.00"],
                ["02 Mar", "Fee", "-1.00", "99.00"],
            ]
        )
    )

    assert answers(report, Rule.RUNNING_BALANCE) == [Answer.HOLDS]


def test_a_table_of_shares_is_no_table_of_transactions() -> None:
    report = check(
        text("Account statement"),
        table(
            [
                ["Date", "Shares", "Amount", "Balance"],
                ["01 Mar", "10", "5.00", "50.00"],
            ]
        ),
    )

    assert report.reason == "no table of transactions was found"


@pytest.mark.parametrize(
    "rows",
    [
        [
            ["01 Mar", "Fee", "-1.00", "99.00"],
            ["02 Mar", "Fee", "-2.00", "97.00"],
            ["03 Mar", "Pay", "10.00", "107.00"],
            ["04 Mar", "Fee", "-1.00", "106.00"],
        ],
        [
            ["01 Mar", "Fee", "1.00", "", "99.00"],
            ["02 Mar", "Fee", "2.00", "", "97.00"],
            ["03 Mar", "Pay", "", "10.00", "107.00"],
            ["04 Mar", "Fee", "1.00", "", "106.00"],
        ],
    ],
    ids=["one_column_of_amounts", "two"],
)
def test_a_table_with_no_headings_at_all(rows: list[list[str]]) -> None:
    report = check(table(rows))

    assert report.findings == ()
    # The first line has no balance before it.
    assert answers(report, Rule.RUNNING_BALANCE) == [
        *[Answer.HOLDS] * 3,
        Answer.NOT_JUDGED,
    ]


def test_a_table_with_no_headings_that_shows_too_little_is_left_alone() -> None:
    dated_text = table([["01 Mar", "a"], ["02 Mar", "b"], ["03 Mar", "c"]])
    one_amount = table([["01 Mar", "1.00"], ["02 Mar", "2.00"], ["03 Mar", "3.00"]])

    assert not check(dated_text).statement
    report = check(one_amount)
    assert not report.statement
    assert report.not_read == ("p1-1",)


def test_a_line_of_text_too_long_to_be_a_label_is_not_one() -> None:
    long = "Closing balance: 9.00" + " and so on" * 30

    assert check(*british(), text(long)).findings == ()


def test_a_figure_on_the_line_under_its_label() -> None:
    report = check(*british()[:3], text("Closing balance\n1,697.10"))

    [finding] = report.findings
    assert finding.rule is Rule.CLOSING_BALANCE


def test_a_balance_carried_forward_in_text() -> None:
    report = check(
        signed(["02 Mar", "Fee", "-1.00", "99.00"]),
        text("Balance carried forward: 89.00"),
    )

    [finding] = report.findings
    assert (finding.expected, finding.found) == ("99.00", "89.00")
    assert finding.fits is Fits.WRONG_DIGIT


def test_a_page_that_starts_with_another_balance_than_the_last_ended_with() -> None:
    carried = [SIGNED, ["", "Balance carried forward", "", "99.00"]]
    report = check(
        signed(["02 Mar", "Fee", "-1.00", "99.00"]),
        table(carried),
        table([SIGNED, ["", "Balance brought forward", "", "89.00"]], page=2),
    )

    [finding] = report.findings
    assert finding.rule is Rule.PAGE_CARRY
    assert finding.page == 2


def test_the_opening_balance_apart_and_the_one_in_the_table() -> None:
    report = check(
        text("Opening balance: 110.00"),
        signed(["02 Mar", "Fee", "-1.00", "99.00"]),
    )

    [finding] = report.findings
    assert finding.rule is Rule.OPENING_BALANCE
    assert (finding.expected, finding.found) == ("110.00", "100.00")


def test_two_rows_of_a_page_with_no_amount_between_them() -> None:
    report = check(
        signed(
            ["02 Mar", "Fee", "-1.00", "99.00"],
            ["02 Mar", "Interest rate changed", "", "-99.00"],
        )
    )

    [finding] = report.findings
    assert finding.rule is Rule.RUNNING_BALANCE
    assert finding.fits is Fits.SIGN


def test_a_page_header_that_names_the_first_account_goes_on_with_it() -> None:
    first = text("Account number 11112222")
    report = check(
        first,
        signed(["02 Mar", "Fee", "-1.00", "99.00"]),
        text("Account number 33334444"),
        signed(["02 Mar", "Fee", "-1.00", "499.00"], opening="500.00"),
        first,
        table([SIGNED, ["03 Mar", "Fee", "-1.00", "98.00"]]),
    )

    assert report.findings == ()
    assert report.accounts == 2


def test_a_row_that_names_an_account_starts_it() -> None:
    report = check(
        text("Account number 11112222"),
        signed(
            ["02 Mar", "Fee", "-1.00", "99.00"],
            ["", "Savings account 33334444", "", ""],
            ["02 Mar", "Fee", "-1.00", "499.00"],
        ),
    )

    assert report.findings == ()
    assert report.accounts == 2


@pytest.mark.parametrize(
    "blocks",
    [
        [table([HEADINGS, *([LINES[1]] * 1_999)]) for _ in range(11)],
        [text("Total paid in: 1.00\n" * 101)],
        [text("closing balance\n" * 2_001)],
        [text(f"Account number {10_000 + number}") for number in range(101)],
        [
            *(text(f"Account number {10_000 + number}") for number in range(101)),
            text("Account number 10000"),
        ],
    ],
    ids=["lines", "stated", "labels", "accounts", "and_back"],
)
def test_a_document_too_large_to_judge_is_said_to_be(blocks: list[Block]) -> None:
    report = check(table([HEADINGS, LINES[1]]), *blocks, table([HEADINGS, LINES[1]]))

    assert report.reason == "the document is too large to be judged"


def test_the_largest_statement_that_is_judged_takes_seconds() -> None:
    rows = [["01 Mar", "x", "", "1.00", "7.00"]] * 1_990
    blocks = [table([HEADINGS, *rows]) for _ in range(9)]

    start = time.perf_counter()
    report = check(text("Statement"), *blocks)

    assert report.statement
    assert time.perf_counter() - start < 30


def test_a_failure_inside_the_check_is_said_and_not_raised(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    def fail(_: object) -> None:
        raise RuntimeError("secret figures")

    monkeypatch.setattr(statement_check, "readings", fail)
    report = check_statement([])

    assert report.reason == "it could not be checked"
    assert "RuntimeError" in caplog.text
    assert "secret" not in caplog.text


def test_text_alone_is_read_without_a_table() -> None:
    place = check(*british()).checks[0]

    report = check_statement([TextBlock(place, "Closing balance: 1.00")])  # pyright: ignore[reportArgumentType]

    assert not report.statement


def test_lines_with_no_dates_are_not_judged() -> None:
    lines = [["", *line[1:]] for line in LINES[1:]]
    report = check(table([HEADINGS, ["01 Mar", *LINES[0][1:]], *lines]))

    assert report.reason == "the lines of its tables are not dated"


def test_a_dated_balance_in_a_summary_table() -> None:
    def card(closing: str) -> StatementReport:
        return check(
            text("Relevé de carte bancaire, compte courant"),
            table(
                [["Solde au 30/04/2031", "Total des crédits", "Solde au 31/05/2031"]]
            ),
            table([["100,00", "45,00", closing]]),
            table(
                [
                    ["Solde au 30/04/2031", "100,00"],
                    ["Solde au 31/05/2031", closing],
                ]
            ),
            table([["Date", "Libellé", "Montant"], ["02/05", "Virement", "45,00 CR"]]),
        )

    assert answers(card("145,00"), Rule.CLOSING_BALANCE) == [Answer.HOLDS]


def test_a_label_next_to_another_takes_the_figure_under_it() -> None:
    report = check(
        table(
            [
                ["Opening balance", "Closing balance"],
                ["100.00", "109.00"],
            ]
        ),
        table([["Date", "Details", "Amount"], ["02 Mar", "Pay", "10.00 CR"]]),
    )

    [finding] = report.findings
    assert (finding.expected, finding.found) == ("110.00", "109.00")


def test_a_statement_with_no_column_of_balances() -> None:
    report = check(
        text("Current account"),
        table(
            [
                ["Date", "Details", "Money out", "Money in"],
                ["01 Mar", "Opening balance", "", "100.00"],
                ["02 Mar", "Fee", "1.00", ""],
                ["03 Mar", "Closing balance", "99.00", ""],
                ["", "Balance forward", "", ""],
                ["", "Balance brought forward", "see note 1", ""],
            ]
        ),
    )

    assert answers(report, Rule.CLOSING_BALANCE) == [Answer.HOLDS]


def test_a_row_of_totals_that_states_the_closing_balance() -> None:
    report = check(
        table(
            [
                HEADINGS,
                ["01 Mar", "Opening balance", "", "", "100.00"],
                ["02 Mar", "Fee", "1.00", "", "99.00"],
                ["", "Totals", "1.00", "0.00", "99.00"],
            ]
        )
    )

    assert report.findings == ()
    assert answers(report, Rule.CLOSING_BALANCE) == [Answer.HOLDS]


def test_a_listing_with_no_balances_is_set_aside() -> None:
    report = check(
        *british(),
        table([["Date", "Cheque", "Amount"], ["03 Mar", "101", "318.40"]]),
        table([["Date", "Cheque", "Amount"], ["05 Mar", "102", "318.40"]]),
    )

    assert report.findings == ()
    assert report.lines == 8
    assert report.not_read == ("p1-5", "p1-6")


def test_of_two_balance_columns_the_account_s_own_is_read() -> None:
    report = check(
        table(
            [
                ["Date", "Details", "Amount", "Balance", "Available balance"],
                ["01 Mar", "Opening balance", "", "100.00", "600.00"],
                ["02 Mar", "Fee", "-1.00", "99.00", "599.00"],
            ]
        ),
        text("Closing balance: 99.00"),
    )

    assert report.findings == ()


def test_of_two_amount_columns_the_one_filled_on_every_line_is_read() -> None:
    rows = [
        ["Date", "Details", "Original amount", "Amount", "Balance"],
        ["01 Mar", "Opening balance", "", "", "100.00"],
        ["02 Mar", "Fee", "", "-1.00", "99.00"],
        ["03 Mar", "Shop abroad", "-3.00", "-2.50", "96.50"],
    ]

    assert check(table(rows)).findings == ()


def test_a_figure_in_a_column_not_understood_is_no_fault_of_the_balance() -> None:
    def fees(balance: str) -> StatementReport:
        return check(
            table(
                [
                    ["Date", "Details", "Amount", "Surcharge", "Balance"],
                    ["01 Mar", "Opening balance", "", "", "100.00"],
                    ["02 Mar", "Cash", "-10.00", "1.50", balance],
                    ["03 Mar", "Pay", "5.00", "", "93.50"],
                ]
            )
        )

    unsure = fees("88.50")
    assert unsure.findings == ()
    assert whys(unsure) == {Why.OTHER_FIGURE}
    assert answers(unsure, Rule.RUNNING_BALANCE) == [Answer.NOT_JUDGED, Answer.HOLDS]


def test_charges_stated_apart_are_no_fault_of_the_closing_balance() -> None:
    def card(*summary: str) -> StatementReport:
        return check(
            text("Credit card statement"),
            text("\n".join(["Previous balance: 100.00", *summary])),
            table(
                [
                    ["Date", "Details", "Amount"],
                    ["02 Mar", "Payment", "100.00 CR"],
                    ["03 Mar", "Shop", "10.00"],
                ]
            ),
            text("New balance: 12.50"),
        )

    assert whys(card("Interest charged: 2.50")) == {Why.CHARGES}
    assert card().findings != ()


def test_purchases_alone_with_no_sign_are_not_judged_when_they_do_not_add_up() -> None:
    def card(closing: str) -> StatementReport:
        return check(
            text("Credit card statement"),
            text("Previous balance: 100.00"),
            table(
                [
                    ["Date", "Details", "Amount"],
                    ["02 Mar", "Shop", "20.00"],
                    ["03 Mar", "Shop", "10.00"],
                ]
            ),
            text(f"New balance: {closing}"),
        )

    assert answers(card("130.00"), Rule.CLOSING_BALANCE) == [Answer.HOLDS]
    unsure = card("30.00")
    assert unsure.findings == ()
    assert whys(unsure) == {Why.DIRECTION}


def test_amounts_with_no_sign_go_the_way_the_balances_show() -> None:
    def statement(last: str, *more: str) -> StatementReport:
        return check(
            signed(
                ["02 Mar", "Fee", "1.00", "99.00"],
                ["03 Mar", "Pay", "10.00", "109.00"],
                ["04 Mar", "Fee", "2.00", ""],
                ["05 Mar", "Pay", "4.00", last],
            ),
            *map(text, more),
        )

    assert statement("111.00").findings == ()
    several = statement("100.00", "Total paid in: 14.00")
    assert several.findings == ()
    assert whys(several) == {Why.DIRECTION}
    assert answers(several, Rule.TOTAL_IN) == [Answer.NOT_JUDGED]


def test_most_balances_not_adding_up_puts_the_reading_in_doubt() -> None:
    report = check(
        signed(
            ["02 Mar", "a", "-1.00", "5.00"],
            ["03 Mar", "b", "-1.00", "17.00"],
            ["04 Mar", "c", "-1.00", "3.00"],
            ["05 Mar", "d", "-1.00", "64.00"],
        )
    )

    assert report.statement
    assert report.findings == ()
    assert whys(report) == {Why.LAYOUT}


def test_a_line_read_twice_among_lines_with_no_balance_between() -> None:
    report = check(
        signed(
            ["02 Mar", "Fee", "-1.00", ""],
            ["02 Mar", "Fee", "-1.00", ""],
            ["03 Mar", "Pay", "5.00", "104.00"],
        )
    )

    [finding] = report.findings
    assert finding.fits is Fits.LINE_TWICE
    assert finding.rows == (4,)


def test_a_sign_among_lines_with_no_balance_between() -> None:
    report = check(
        signed(
            ["02 Mar", "Fee", "-1.00", ""],
            ["03 Mar", "Pay", "-5.00", "104.00"],
        )
    )

    [finding] = report.findings
    assert finding.fits is Fits.SIGN
    assert finding.rows == (4,)


def test_a_total_over_lines_that_were_not_all_read() -> None:
    report = check(
        table([HEADINGS, *LINES[:4]]),
        ("table", "", 1),
        table([HEADINGS, *LINES[6:]]),
        text("Total paid out: 1.00"),
    )

    assert answers(report, Rule.TOTAL_OUT) == [Answer.NOT_JUDGED]
    assert answers(report, Rule.WHOLE_STATEMENT) == []
    said = summary_lines(report)
    assert "tables that were not read: 1" in said
    assert "stated total of money out: 1 could not be judged" in said


def test_the_summary_of_a_statement_with_no_running_balance() -> None:
    report = check(
        text("Current account"),
        text("Opening balance: 10.00\nClosing balance: 9.00"),
        table([["Date", "Details", "Amount"], ["02 Mar", "Fee", "-2.00"]]),
    )

    said = summary_lines(report)
    assert said[0].startswith("page 1, element p1-2: The closing balance")
    assert "running balances: none printed" in said
    assert "closing balance: 1 does not add up" in said


def test_an_unprintable_element_id_is_not_written_as_it_is() -> None:
    report = check(*british())
    finding = check(*british(closing="1.00")).findings[0]
    unprintable = finding.model_copy(update={"element_id": "p\x1b[2J", "rows": ()})

    said = summary_lines(report.model_copy(update={"findings": (unprintable,)}))

    assert "\x1b" not in said[0]


@pytest.mark.parametrize(
    "written", ["1" * 41, "5 %", "1,234,567,890,123,456,789.00", "abc", ""]
)
def test_what_is_not_an_amount(written: str) -> None:
    assert read_amount(written, ".") is None


def test_an_amount_in_bold_with_its_mark() -> None:
    amount = read_amount("**1,234.00 (Cr)**", ".")

    assert amount is not None
    assert (amount.value, amount.mark) == (Decimal("1234.00"), "CR")


@pytest.mark.parametrize(
    ("shown", "mark"),
    [
        (["1.00", "2.50", "3,00"], "."),
        (["1.234.567", "x" * 41], ","),
        (["1,234,567"], "."),
        (["1.00", "3,00"], None),
        (["1.250", "2"], None),
    ],
)
def test_the_decimal_mark_of_a_document(shown: list[str], mark: str | None) -> None:
    assert decimal_mark_in(shown) == mark


@pytest.mark.parametrize(
    ("first", "second", "apart"),
    [
        ("276.35", "275.35", True),
        ("12.00", "120.00", True),
        ("21.00", "12.00", True),
        ("12.00", "12.00", False),
        ("12.34", "43.21", False),
        ("1.00", "100.00", False),
    ],
)
def test_one_slip_of_a_digit(first: str, second: str, apart: bool) -> None:
    assert one_digit_apart(Decimal(first), Decimal(second)) is apart


@pytest.mark.parametrize(
    ("dates", "newest"),
    [
        (["2031-03-02", "2031-03-01"], True),
        (["01/02/2031", "01/03/2031", "01/04/2031"], False),
        (["03/28/2031", "03/02/2031"], True),
        (["2 Juin", "1 Juin"], True),
        (["5 Juillet 2031", "1 Juin 2031"], True),
        (["1 Xyz", "7", "", "13/13"], False),
    ],
)
def test_the_order_that_dates_show(dates: list[str], newest: bool) -> None:
    assert newest_first(dates) is newest


def test_a_balance_that_cannot_be_read_is_passed_over() -> None:
    report = check(
        signed(
            ["02 Mar", "Fee", "-1.00", "9?.00"],
            ["03 Mar", "Fee", "-1.00", "98.00"],
        )
    )

    assert report.findings == ()
    assert whys(report) == {Why.BALANCE_UNREAD}
    assert answers(report, Rule.RUNNING_BALANCE) == [Answer.HOLDS, Answer.NOT_JUDGED]


def test_two_accounts_told_apart_only_by_where_their_balances_start() -> None:
    header = ["Date", "Details", "Amount", "Balance"]
    report = check(
        text("Opening balance: 100.00"),
        table([header, ["02 Mar", "Fee", "-1.00", "99.00"]]),
        text("Opening balance: 500.00"),
        table([header, ["02 Mar", "Fee", "-2.00", "498.00"]]),
        text("Closing balance: 99.00"),
        text("Closing balance: 498.00"),
    )

    assert report.findings == ()
    assert answers(report, Rule.CLOSING_BALANCE) == [Answer.HOLDS] * 2
    assert answers(report, Rule.WHOLE_STATEMENT) == []


def test_an_opening_balance_after_a_closing_one_in_the_table() -> None:
    report = check(
        signed(
            ["02 Mar", "Fee", "-1.00", "99.00"],
            ["", "Closing balance", "", "99.00"],
            ["", "Opening balance", "", "500.00"],
            ["02 Mar", "Fee", "-2.00", "498.00"],
        )
    )

    assert report.findings == ()
    assert report.accounts == 2


def test_the_first_line_s_balance_has_nothing_to_confirm_it() -> None:
    report = check(
        table(
            [
                SIGNED,
                ["02 Mar", "Fee", "-1.00", "99.50"],
                ["03 Mar", "Fee", "-2.00", "97.00"],
                ["04 Mar", "Fee", "-3.00", "94.00"],
            ]
        )
    )

    [finding] = report.findings
    assert finding.rows == (2, 3)
    assert finding.fits is None
    assert "Nothing before the 99.50 confirms it" in finding.message


def test_a_column_that_says_which_side_an_amount_is_on() -> None:
    report = check(
        table(
            [
                ["Date", "Details", "Amount", "Dr/Cr", "Balance"],
                ["01 Mar", "Opening balance", "", "", "100.00"],
                ["02 Mar", "Fee", "1.00", "Dr", "99.00"],
                ["Date", "Details", "Amount", "Dr/Cr", "Balance"],
                ["03 Mar", "Pay", "5.00", "CR.", "104.00"],
            ]
        )
    )

    assert report.findings == ()
    assert report.lines == 2


def test_lines_with_no_balance_after_them() -> None:
    report = check(
        signed(["02 Mar", "Fee", "-1.00", "99.00"], ["03 Mar", "Fee", "-1.00", ""])
    )

    assert whys(report) == {Why.NOTHING_AFTER}


def test_a_figure_beyond_another_label_is_that_label_s() -> None:
    report = check(
        table([["Opening balance", "Closing balance", "7.00"]]),
        *british()[2:3],
    )

    assert [found.rule for found in report.findings] == [Rule.CLOSING_BALANCE]
    assert answers(report, Rule.OPENING_BALANCE) == []


def test_a_word_in_a_cell_that_spans_is_no_unreadable_amount() -> None:
    report = check(
        (
            "table",
            "<table><tr><td>Date</td><td>Details</td><td>Amount</td><td>Balance</td></tr>"
            "<tr><td>01 Mar</td><td>Opening balance</td><td></td><td>100.00</td></tr>"
            "<tr><td>02 Mar</td><td>Fee</td><td>-1.00</td><td>99.00</td></tr>"
            "<tr><td></td><td></td><td colspan='2'>see page 2</td></tr></table>",
            1,
        )
    )

    assert report.findings == ()
    assert report.lines == 1


def test_whole_and_totals_say_why_they_were_not_judged() -> None:
    report = check(
        text("Opening balance: 100.00\nClosing balance: 98.00"),
        table(
            [
                SIGNED,
                ["02 Mar", "Fee", "-1.00", "99.00"],
                ["03 Mar", "Fee", "-1?00", "98.00"],
            ]
        ),
        text("Total paid out: 2.00"),
    )

    assert answers(report, Rule.WHOLE_STATEMENT) == [Answer.NOT_JUDGED]
    assert answers(report, Rule.TOTAL_OUT) == [Answer.NOT_JUDGED]
    assert whys(report) == {Why.AMOUNT_UNREAD}


def test_lines_of_two_tables_between_two_balances() -> None:
    report = check(
        signed(["02 Mar", "Fee", "-1.00", ""]),
        table([SIGNED, ["03 Mar", "Fee", "-1.00", "97.00"]]),
    )

    [finding] = report.findings
    assert "the 2 lines before it give 98.00" in finding.message


def test_a_break_that_two_kinds_of_fault_fit_names_neither() -> None:
    report = check(
        signed(
            ["02 Mar", "Refund", "5.00", "105.00"],
            ["02 Mar", "Refund", "-5.00", "105.00"],
            ["02 Mar", "Refund", "5.00", "105.00"],
            ["03 Mar", "Fee", "-1.00", "104.00"],
        )
    )

    assert report.findings[0].rows == (4,)


def test_a_table_aside_twice_is_listed_once() -> None:
    report = check(
        *british(),
        table(
            [
                ["Date", "Cheque", "Amount"],
                ["03 Mar", "101", "318.40"],
                ["04 Mar", "102", "1.00"],
            ]
        ),
    )

    assert report.not_read == ("p1-5",)


def test_a_cell_too_long_to_be_a_label_is_not_one() -> None:
    description = "Closing balance " + "of the thing " * 20
    report = check(*british([*LINES, ["29 Mar", description, "1.00", "", "1,686.10"]]))

    assert report.lines == 9


def test_a_failed_element_that_is_no_table_is_passed_over() -> None:
    read = result(*british())
    failed = read.elements[0].model_copy(
        update={
            "id": "p1-9",
            "reading_order": 9,
            "status": ElementStatus.FAILED,
            "text": None,
        }
    )
    more = read.model_copy(update={"elements": (*read.elements, failed)})

    assert [each.place.element_id for each in content_of(more)] == [
        element.id for element in read.elements
    ]


def test_a_second_account_with_no_closing_balance_of_the_first() -> None:
    header = ["Date", "Details", "Amount", "Balance"]
    report = check(
        text("Opening balance: 100.00\nOpening balance: 500.00"),
        table([header, ["02 Mar", "Fee", "-1.00", "99.00"]]),
        table([header, ["02 Mar", "Fee", "-2.00", "498.00"]]),
    )

    assert report.findings == ()
    assert answers(report, Rule.RUNNING_BALANCE) == [Answer.HOLDS] * 2


def test_balances_marked_as_credit_leave_the_others_owed() -> None:
    report = check(
        table(
            [
                SIGNED,
                ["01 Mar", "Opening balance", "", "5.00 CR"],
                ["02 Mar", "Shop", "10.00", "5.00"],
                ["03 Mar", "Shop", "1.00", "6.00"],
            ]
        )
    )

    assert report.findings == ()


def test_the_first_line_against_the_closing_balance() -> None:
    report = check(
        table([SIGNED, ["02 Mar", "Fee", "-1.00", "99.00"]]),
        text("Closing balance: 90.00"),
    )

    [finding] = report.findings
    assert finding.rows == ()


def test_the_first_line_s_balance_and_a_line_of_the_next_table() -> None:
    report = check(
        table([SIGNED, ["02 Mar", "Fee", "-1.00", "99.50"]]),
        table([SIGNED, ["03 Mar", "Fee", "-2.00", "97.00"]]),
    )

    [finding] = report.findings
    assert finding.rows == (2,)
    assert "Nothing before" in finding.message


@pytest.mark.parametrize(
    "blocks",
    [
        # Nothing says what the statement started with.
        [signed(["02 Mar", "Fee", "-1.00", "99.00"], opening="")],
        # Its amounts carry no sign, so their sum is not known.
        [signed(["02 Mar", "Fee", "1.00", "99.00"], ["03 Mar", "Pay", "2.00", "101"])],
    ],
)
def test_no_whole_statement_without_its_ends_and_signs(blocks: list[Block]) -> None:
    report = check(*blocks, text("Closing balance: 101.00"))

    assert answers(report, Rule.WHOLE_STATEMENT) == []


def test_no_whole_statement_over_lines_that_were_not_read() -> None:
    report = check(
        text("Opening balance: 100.00\nClosing balance: 90.00"),
        signed(["02 Mar", "Fee", "-1.00", "99.00"]),
        ("table", "", 1),
        table(
            [
                SIGNED,
                ["05 Mar", "Fee", "-1.00", "91.00"],
                ["06 Mar", "Fee", "-1.00", "90.00"],
            ]
        ),
    )

    assert report.findings == ()
    assert answers(report, Rule.WHOLE_STATEMENT) == [Answer.NOT_JUDGED]


def test_many_account_numbers_in_one_text_are_too_many() -> None:
    numbers = "\n".join(f"Account number {10_000 + n}" for n in range(300))

    report = check(table([HEADINGS, LINES[1]]), text(numbers))

    assert report.reason == "the document is too large to be judged"


def test_a_balance_that_says_no_date_is_not_placed() -> None:
    report = check(text("Solde créditeur : 1,00 €"), *british())

    assert report.findings == ()


def test_a_balance_stated_twice_with_no_lines_is_no_sum() -> None:
    report = check(
        *british(),
        text("Account number 99990000\nOpening balance: 1.00\nClosing balance: 2.00"),
    )

    assert report.findings == ()


def test_a_second_closing_balance_that_differs_is_not_judged() -> None:
    report = check(*british(), text("Closing balance: 9.00"))

    assert report.findings == ()
    assert whys(report) == {Why.ANOTHER_CLOSING}


def test_charges_stated_apart_and_a_whole_statement() -> None:
    report = check(
        text("Opening balance: 100.00\nClosing balance: 95.50\nFees charged: 2.50"),
        signed(
            ["02 Mar", "Fee", "-1.00", "99.00"],
            ["03 Mar", "Fee", "-1.00", "98.00"],
        ),
    )

    assert report.findings == ()
    assert whys(report) == {Why.CHARGES}
    assert answers(report, Rule.WHOLE_STATEMENT) == [Answer.NOT_JUDGED]


def test_amounts_with_no_balance_anywhere_are_not_judged() -> None:
    report = check(
        text("Current account"),
        table([["Date", "Details", "Amount"], ["02 Mar", "Fee", "-2.00"]]),
    )

    assert report.reason == "no balance was found to check the transactions against"


def test_a_finding_over_several_rows_says_which() -> None:
    report = check(
        signed(
            ["02 Mar", "Fee", "-1.00", ""],
            ["03 Mar", "Fee", "-1.00", ""],
            ["04 Mar", "Fee", "-1.00", "90.00"],
        )
    )

    assert summary_lines(report)[0].startswith("page 1, table p1-1, rows 3 to 5: ")


@pytest.mark.parametrize(
    "headings",
    [
        ["Date", "Particulars", "Amount", "Dr/Cr", "Balance", "Bal Type"],
        ["Date", "Opération", "Montant", "Sens", "Solde", "Sens du solde"],
    ],
)
def test_balances_with_their_side_in_a_column_of_its_own(headings: list[str]) -> None:
    point = "." if headings[1] == "Particulars" else ","
    report = check(
        table(
            [
                headings,
                ["01/03", "", "", "", f"86{point}00", "D"],
                ["03/03", "Fee", f"11{point}00", "D", f"97{point}00", "D"],
                ["05/03", "Pay", f"300{point}00", "C", f"203{point}00", "C"],
            ]
        )
    )

    assert report.findings == ()
    assert answers(report, Rule.RUNNING_BALANCE) == [Answer.HOLDS] * 2


@pytest.mark.parametrize(
    ("date", "placed"),
    [("28.02.", Rule.RUNNING_BALANCE), ("31.03.", Rule.CLOSING_BALANCE)],
)
def test_one_balance_on_a_date_before_or_after_every_line(
    date: str, placed: Rule
) -> None:
    def statement(stated: str) -> StatementReport:
        return check(
            text("Kontoauszug"),
            text(f"Kontostand am {date}: {stated}"),
            table(
                [
                    ["Datum", "Verwendungszweck", "Betrag", "Saldo"],
                    ["01.03.", "Miete", "-1,00", "99,00"],
                    ["02.03.", "Miete", "-1,00", "98,00"],
                ]
            ),
        )

    right = "100,00" if placed is Rule.RUNNING_BALANCE else "98,00"
    assert statement(right).findings == ()
    assert [found.rule for found in statement("5,00").findings] == [placed]


@pytest.mark.parametrize(
    "date",
    # Among the lines, or a year's end away from them.
    ["02.03.", "31.12."],
)
def test_one_balance_on_a_date_that_says_no_side_is_left_out(date: str) -> None:
    report = check(
        text("Kontoauszug"),
        text(f"Kontostand am {date}: 5,00"),
        table(
            [
                ["Datum", "Verwendungszweck", "Betrag", "Saldo"],
                ["01.03.", "Miete", "-1,00", "99,00"],
                ["03.03.", "Miete", "-1,00", "98,00"],
            ]
        ),
    )

    assert report.findings == ()


def test_a_balance_on_a_date_where_no_line_has_a_date_that_reads() -> None:
    report = check(
        text("Kontoauszug"),
        text("Kontostand am 01.03.: 5,00"),
        table([["Datum", "Betrag", "Saldo"], ["", "-1,00", "99,00"]]),
    )

    assert report.findings == ()


def test_a_card_s_number_under_a_line_is_no_other_account() -> None:
    report = check(
        text("Account number 11112222"),
        signed(
            ["02 Mar", "Cafe", "-1.00", "99.00"],
            ["", "Card 4410", "", ""],
            ["Ref", "Savings account 99990000", "", ""],
            ["02 Mar", "Cafe", "-1.00", "98.00"],
        ),
    )

    assert report.accounts == 1
    assert answers(report, Rule.RUNNING_BALANCE) == [Answer.HOLDS] * 2


def test_a_row_across_the_table_is_a_section_and_no_heading() -> None:
    report = check(
        (
            "table",
            "<table><tr><td>Date</td><td>Details</td><td>Amount</td></tr>"
            "<tr><td colspan='3'>Payments and other credits</td></tr>"
            "<tr><td>02 Mar</td><td>Pay</td><td>-5.00</td></tr></table>",
            1,
        ),
        text("Previous balance: 10.00\nNew balance: 5.00"),
        text("Credit card statement"),
    )

    assert report.findings == ()
    assert report.lines == 1
