"""The statement check speaks only about what it fully understands: the cases
that showed where it spoke without."""

import time

import pytest

from slm_ocr.pipeline.financial import (
    Answer,
    Rule,
    StatementReport,
    Why,
    summary_lines,
)
from statement_support import HEADINGS, LINES, Block, british, check, table, text


def sound(report: StatementReport) -> None:
    assert report.statement
    assert report.findings == ()


def whys(report: StatementReport) -> set[Why | None]:
    return {made.why for made in report.checks if made.why is not None}


def held(report: StatementReport) -> int:
    return sum(
        made.answer is Answer.HOLDS and made.rule is Rule.RUNNING_BALANCE
        for made in report.checks
    )


OPENING = ["01 Mar", "Opening balance", "", "", "1,000.00"]


def statement(*rows: list[str], headings: list[str] = HEADINGS) -> Block:
    return table([headings, *rows])


def test_a_subtotal_is_no_line() -> None:
    report = check(
        statement(
            OPENING,
            ["02 Mar", "Shop", "10.00", "", "990.00"],
            ["03 Mar", "Shop", "20.00", "", "970.00"],
            ["", "Subtotal", "30.00", "", ""],
            ["04 Mar", "Shop", "5.00", "", "965.00"],
            ["05 Mar", "Shop", "30.00", "", "935.00"],
            ["", "Total Purchases", "65.00", "", ""],
        )
    )

    sound(report)
    assert report.lines == 4
    assert held(report) == 4


def test_monthly_totals_are_of_their_month() -> None:
    report = check(
        statement(
            OPENING,
            ["05 Jan", "Shop", "10.00", "", "990.00"],
            ["12 Jan", "Shop", "20.00", "", "970.00"],
            ["", "Total for January", "30.00", "", ""],
            ["05 Feb", "Shop", "40.00", "", "930.00"],
            ["12 Feb", "Shop", "50.00", "", "880.00"],
            ["", "Total for February", "90.00", "", ""],
        )
    )

    sound(report)
    assert [made.answer for made in report.checks if made.rule is Rule.TOTAL_OUT] == [
        Answer.HOLDS,
        Answer.HOLDS,
    ]


def test_a_total_that_differs_while_every_balance_holds_is_not_judged() -> None:
    report = check(*british(), text("Total paid out: 1.00"))

    sound(report)
    assert whys(report) == {Why.BALANCES_HOLD}


def test_a_column_the_headings_do_not_name_is_proved_by_the_balances() -> None:
    headings = ["Date", "Details", "Debit", "Lodgements", "Balance"]
    report = check(
        statement(
            OPENING,
            ["02 Mar", "Shop", "10.00", "", "990.00"],
            ["03 Mar", "Cash", "", "500.00", "1,490.00"],
            ["04 Mar", "Shop", "90.00", "", "1,400.00"],
            ["05 Mar", "Cash", "", "100.00", "1,500.00"],
            headings=headings,
        )
    )

    sound(report)
    assert held(report) == 4


def test_headings_in_no_known_words_are_proved_by_the_balances() -> None:
    report = check(
        text("Extrato de conta"),
        statement(
            OPENING,
            ["02 Mar", "Mercado", "10.00", "", "990.00"],
            ["03 Mar", "Salário", "", "500.00", "1,490.00"],
            ["04 Mar", "Renda", "90.00", "", "1,400.00"],
            headings=["Data", "Descrição", "Saídas", "Entradas", "Saldo"],
        ),
    )

    sound(report)
    assert held(report) == 3


def test_two_columns_headed_the_same_way_are_told_apart_by_the_balances() -> None:
    report = check(
        statement(
            ["01 Mar", "Opening balance", "", "", "500.00"],
            ["02 Mar", "Rent", "800.00", "", "1,300.00"],
            ["03 Mar", "Received", "", "700.00", "600.00"],
            ["04 Mar", "Rent", "800.00", "", "1,400.00"],
            headings=["Date", "Details", "Charges", "Payments", "Balance"],
        )
    )

    sound(report)
    assert held(report) == 3


def test_a_column_not_understood_leaves_the_break_beside_it_unjudged() -> None:
    headings = ["Date", "Details", "Debit", "Credit", "Levy", "Balance"]
    report = check(
        statement(
            ["01 Mar", "Opening balance", "", "", "", "1,000.00"],
            ["02 Mar", "Shop", "10.00", "", "", "990.00"],
            ["03 Mar", "Shop", "10.00", "", "", "980.00"],
            ["04 Mar", "Cash", "10.00", "", "1.50", "965.00"],
            ["05 Mar", "Shop", "10.00", "", "", "955.00"],
            headings=headings,
        )
    )

    sound(report)
    assert held(report) == 3
    [unjudged] = [made for made in report.checks if made.why is Why.OTHER_FIGURE]
    assert "column 5" in str(unjudged.why_not)


def test_the_balance_on_a_line_with_only_an_unknown_figure_is_no_bare_one() -> None:
    headings = ["Date", "Details", "Debit", "Extra", "Balance"]
    report = check(
        statement(
            OPENING,
            ["02 Mar", "Shop", "10.00", "", "990.00"],
            ["03 Mar", "Other", "", "500.00", "1,490.00"],
            ["04 Mar", "Shop", "10.00", "", "1,480.00"],
            headings=headings,
        )
    )

    sound(report)


def test_zeros_in_the_other_column_make_no_total_of_a_line() -> None:
    report = check(
        statement(
            OPENING,
            ["02 Mar", "Shop", "10.00", "0.00", "990.00"],
            ["", "Shop", "10.00", "0.00", "980.00"],
            ["", "Cash", "0.00", "50.00", "1,030.00"],
            ["03 Mar", "Shop", "10.00", "0.00", "1,020.00"],
        )
    )

    sound(report)
    assert report.lines == 4


def test_a_dated_row_of_both_totals_and_the_closing_balance_is_no_line() -> None:
    report = check(
        statement(
            OPENING,
            ["02 Mar", "Shop", "10.00", "", "990.00"],
            ["03 Mar", "Cash", "", "50.00", "1,040.00"],
            ["04 Mar", "Shop", "5.00", "", "1,035.00"],
            ["31 Mar", "Umsatztotal / Schlusssaldo", "15.00", "50.00", "1,035.00"],
        )
    )

    sound(report)
    # The row of totals stands between two balances that are the same.
    assert held(report) == 4


def test_a_description_with_the_word_total_is_a_line_if_the_balance_says_so() -> None:
    report = check(
        statement(
            OPENING,
            ["02 Mar", "Total Fuel", "10.00", "", "990.00"],
            ["03 Mar", "Shop", "10.00", "", "980.00"],
        )
    )

    sound(report)
    assert held(report) == 2


def test_a_line_of_a_few_cents_read_twice_is_found_and_nothing_fails() -> None:
    report = check(
        statement(
            OPENING,
            ["02 Mar", "Shop", "10.00", "", "990.00"],
            ["03 Mar", "Interest", "", "0.05", "990.05"],
            ["03 Mar", "Interest", "", "0.05", "990.05"],
            ["04 Mar", "Shop", "10.00", "", "980.05"],
            ["05 Mar", "Shop", "10.00", "", "970.05"],
        )
    )

    assert report.statement
    [finding] = report.findings
    assert finding.rows == (5,)
    assert "read twice" in finding.message


def test_many_rows_of_totals_are_bounded() -> None:
    rows = [
        row
        for _ in range(3_000)
        for row in (["01 Mar", "x", "1.00", "", ""], ["", "Total", "1.00", "", ""])
    ]
    blocks = [table([HEADINGS, *rows[at : at + 1_900]]) for at in (0, 1_900, 3_800)]

    start = time.perf_counter()
    check(text("Statement"), *blocks)

    assert time.perf_counter() - start < 15


def test_tables_under_headings_of_their_own_are_not_chained() -> None:
    first = [["02 Mar", "a", "-10.00", "990.00"], ["03 Mar", "b", "-10.00", "980.00"]]
    second = [
        ["02 Mar", "c", "10.00", "5,010.00"],
        ["03 Mar", "d", "-10.00", "5,000.00"],
    ]
    report = check(
        ("section_heading", "Current account", 1),
        table([["Date", "Details", "Amount", "Balance"], *first]),
        ("section_heading", "Savings account", 1),
        table([["Date", "Details", "Amount", "Balance"], *second]),
    )

    sound(report)
    assert whys(report) >= {Why.ANOTHER_ACCOUNT}


def test_no_cause_is_named_that_the_figures_do_not_show() -> None:
    lines = [line for line in LINES if line[1] != "Rent of the net loft"]

    [finding] = check(*british(lines)).findings

    assert finding.fits is None
    assert "what causes it is not clear" in finding.message
    assert "missing" not in finding.message


def test_too_few_balances_adding_up_say_nothing() -> None:
    report = check(
        statement(
            OPENING,
            ["02 Mar", "Shop", "10.00", "", "990.00"],
            ["03 Mar", "Shop", "10.00", "", "981.00"],
            ["04 Mar", "Shop", "10.00", "", "961.00"],
            ["05 Mar", "Shop", "10.00", "", "951.00"],
        )
    )

    sound(report)
    assert Why.UNPROVEN in whys(report)


def test_the_figures_of_each_account_are_in_the_report() -> None:
    [account] = check(*british()).accounts

    assert (account.opening, account.closing) == ("2480.15", "1687.10")
    assert (account.money_in, account.money_out) == ("2266.60", "3059.65")
    assert account.lines == 8


def test_the_summary_has_no_sum_of_the_whole_that_seems_to_contradict() -> None:
    lines = [line for line in LINES if line[1] != "Rent of the net loft"]

    said = summary_lines(check(*british(lines)))

    assert not any("money in - money out" in line for line in said)


def test_a_german_amount_with_its_sign_after_it() -> None:
    report = check(
        text("Kontoauszug"),
        table(
            [
                ["Datum", "Text", "Betrag", "Saldo"],
                ["01.03.", "Alter Kontostand", "", "1.000,00+"],
                ["02.03.", "Miete", "100,00-", "900,00+"],
                ["03.03.", "Gehalt", "1.463,01+", "2.363,01+"],
            ]
        ),
    )

    sound(report)
    assert held(report) == 2


def test_dutch_af_and_bij_say_the_side() -> None:
    report = check(
        table(
            [
                ["Datum", "Omschrijving", "Bedrag", "Af/Bij", "Saldo"],
                ["01-03", "Beginsaldo", "", "", "100,00"],
                ["02-03", "Huur", "10,00", "Af", "90,00"],
                ["03-03", "Salaris", "50,00", "Bij", "140,00"],
            ]
        ),
    )

    sound(report)
    assert held(report) == 2


def test_a_column_with_its_first_figure_on_a_later_page() -> None:
    paid_in = ["04 Mar", "Salary", "", "500.00", "1,460.00"]
    report = check(
        table(
            [
                ["a", "b", "c", "d", "e"],
                ["01 Mar", "Opening balance", "", "", "1,000.00"],
                ["02 Mar", "Shop", "10.00", "", "990.00"],
                ["03 Mar", "Shop", "10.00", "", "980.00"],
            ],
            page=1,
        ),
        table([["03 Mar", "Shop", "20.00", "", "960.00"], paid_in], page=2),
    )

    sound(report)
    assert held(report) == 4


def test_figures_with_no_date_and_no_words_may_be_a_total() -> None:
    report = check(
        table(
            [
                HEADINGS,
                ["01 Mar", "Opening balance", "", "", "1,000.00"],
                ["02 Mar", "Shop", "10.00", "", "990.00"],
                ["03 Mar", "Shop", "10.00", "", "980.00"],
                ["", "", "99.00", "", ""],
                ["04 Mar", "Shop", "10.00", "", "970.00"],
            ]
        )
    )

    sound(report)


@pytest.mark.parametrize("heading", ["Pending transactions", "Recent activity"])
def test_lines_that_no_balance_includes_yet(heading: str) -> None:
    report = check(
        text("Statement of account"),
        table(
            [
                HEADINGS,
                ["01 Mar", "Opening balance", "", "", "1,000.00"],
                ["02 Mar", "Shop", "10.00", "", "990.00"],
                ["03 Mar", "Shop", "10.00", "", "980.00"],
                ["04 Mar", "Shop", "10.00", "", "970.00"],
            ]
        ),
        ("section_heading", heading, 1),
        table(
            [
                ["Date", "Description", "Amount"],
                ["05 Mar", "Shop", "12.00"],
                ["06 Mar", "Cafe", "3.00"],
            ]
        ),
        text("Closing balance: 970.00"),
    )

    sound(report)
    assert held(report) >= 3
    # A table with no balance, in an account with balances, is set aside and said.
    assert report.not_read == (() if heading.startswith("Pending") else ("p1-4",))


def test_an_unknown_column_next_to_a_headed_amount_is_no_balance() -> None:
    report = check(
        text("Previous balance: 100.00\nNew balance: 70.00"),
        table(
            [
                ["Date", "Description", "Amount", "Points"],
                ["02 Mar", "Payment", "-30.00", "61.66"],
                ["03 Mar", "Shop", "10.00", ""],
                ["04 Mar", "Payment", "-10.00", "4.50"],
            ]
        ),
    )

    sound(report)


def test_lines_after_a_closing_balance_may_be_of_another_account() -> None:
    report = check(
        table(
            [
                HEADINGS,
                ["01 Mar", "Opening balance", "", "", "1,000.00"],
                ["02 Mar", "Shop", "10.00", "", "990.00"],
                ["03 Mar", "Shop", "10.00", "", "980.00"],
                ["03 Mar", "Closing balance", "", "", "980.00"],
            ]
        ),
        table(
            [
                HEADINGS,
                ["02 Mar", "Shop", "1.00", "", "49.00"],
                ["03 Mar", "Shop", "1.00", "", "48.00"],
                ["04 Mar", "Shop", "1.00", "", "47.00"],
            ]
        ),
    )

    sound(report)
    assert Why.ANOTHER_ACCOUNT in {made.why for made in report.checks}


@pytest.mark.no_cover
def test_a_long_statement_with_many_columns_is_bounded() -> None:
    rows = [
        ["01 Mar", "x", "1.00", "2.00", "3.00", "4.00", "5.00", f"{i % 11}.00"]
        for i in range(1200)
    ]
    head = ["Date", "Details", "p", "q", "r", "s", "t", "Balance"]
    blocks = [table([head, *rows]) for _ in range(14)]

    started = time.perf_counter()
    report = check(*blocks)

    assert time.perf_counter() - started < 15
    assert report.statement
    assert report.findings == ()


def test_tables_in_two_currencies_are_two_accounts() -> None:
    def account(sign: str, opening: int) -> Block:
        return table(
            [
                HEADINGS,
                ["01 Mar", "Opening balance", "", "", f"{sign}{opening}.00"],
                ["02 Mar", "Shop", f"{sign}10.00", "", f"{sign}{opening - 10}.00"],
                ["03 Mar", "Shop", f"{sign}10.00", "", f"{sign}{opening - 20}.00"],
            ]
        )

    report = check(account("£", 100), account("€", 500))

    sound(report)
    assert [made.lines for made in report.accounts] == [2, 2]


def test_a_total_like_row_with_no_running_balance_leaves_it_unjudged() -> None:
    rows = [
        ["Date", "Details", "Paid out", "Paid in"],
        ["02 Mar", "Shop", "10.00", ""],
        ["03 Mar", "Shop", "20.00", ""],
        ["04 Mar", "Total Fuel", "30.00", ""],
    ]

    report = check(
        text("Opening balance: 100.00"), table(rows), text("Closing balance: 10.00")
    )

    sound(report)
    assert {made.why for made in report.checks} == {Why.TOTAL_ROW}


def test_a_last_column_with_few_figures_is_no_balance() -> None:
    report = check(
        text("Statement of account"),
        table(
            [
                ["a", "b", "c", "d"],
                ["01 Mar", "Shop", "10.00", ""],
                ["02 Mar", "Shop", "10.00", ""],
                ["03 Mar", "Shop", "10.00", "1.00"],
            ]
        ),
    )

    assert report.findings == ()
    assert not report.statement


def test_a_row_with_only_nothing_in_its_columns_is_no_line() -> None:
    report = check(
        table(
            [
                HEADINGS,
                ["01 Mar", "Opening balance", "", "", "100.00"],
                ["02 Mar", "Shop", "10.00", "", "90.00"],
                ["02 Mar", "Card check", "0.00", "", ""],
                ["03 Mar", "Shop", "10.00", "", "80.00"],
            ]
        )
    )

    sound(report)
    assert report.lines == 2
