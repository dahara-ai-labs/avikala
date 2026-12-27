"""What stands around the transaction lines: totals and balances stated apart,
other accounts, other lists and lost marks. A sound statement is not marked for
any of them."""

import pytest

from slm_ocr.pipeline.financial import (
    Answer,
    Rule,
    StatementReport,
    Why,
    summary_lines,
)
from statement_support import HEADINGS, Block, check, table, text


def heading(words: str) -> Block:
    return ("section_heading", words, 1)


def answers(report: StatementReport, rule: Rule) -> list[Answer]:
    return [made.answer for made in report.checks if made.rule is rule]


def whys(report: StatementReport) -> set[Why]:
    return {made.why for made in report.checks if made.why is not None}


def lines(last: str = "25.00", balance: str = "1,425.00") -> Block:
    """1,000.00, then 10.00 out, 500.00 in, 40.00 and 25.00 out."""
    return table(
        [
            HEADINGS,
            ["01 Mar", "Balance brought forward", "", "", "1,000.00"],
            ["02 Mar", "Shop", "10.00", "", "990.00"],
            ["03 Mar", "Pay", "", "500.00", "1,490.00"],
            ["04 Mar", "Rent", "40.00", "", "1,450.00"],
            ["05 Mar", "Shop", last, "", balance],
        ]
    )


def totals(money_in: str = "500.00", money_out: str = "75.00") -> Block:
    return table([["Total paid in", money_in], ["Total paid out", money_out]])


def test_totals_of_a_summary_table_are_summed_by_what_they_are() -> None:
    sound = check(totals(), lines())
    faulty = check(totals(), lines(last="26.00"))

    assert sound.findings == ()
    assert answers(sound, Rule.TOTAL_IN) == [Answer.HOLDS]
    assert answers(sound, Rule.TOTAL_OUT) == [Answer.HOLDS]
    # The total of money in is right whatever was misread among the money out.
    assert answers(faulty, Rule.TOTAL_IN) == [Answer.HOLDS]
    [_, total] = faulty.findings
    assert total.rule is Rule.TOTAL_OUT
    assert (total.expected, total.found) == ("76.00", "75.00")
    assert total.columns == (2,)


SIDE_FIGURES = {
    "rewards": [
        heading("Your rewards"),
        table([["Previous balance", "4,310"], ["New balance", "4,810"]]),
    ],
    "savings_pot": [
        heading("Your savings pot"),
        text("Opening balance: 200.00\nClosing balance: 250.00"),
    ],
    "isa": [
        heading("Your ISA"),
        table([["Opening balance", "Closing balance"], ["9,000.00", "9,010.00"]]),
    ],
    "loan": [
        heading("Your loan"),
        table([["Previous balance", "5,000.00"], ["New balance", "4,800.00"]]),
    ],
    "boxed": [
        table(
            [["Your rewards"], ["Previous balance", "4,310"], ["New balance", "4,810"]]
        )
    ],
    "current": [text("Current balance: 1,380.00")],
    "dated": [text("Balance on 1 April 2026: 1,200.00")],
    "statement": [text("Statement balance: 0.00")],
}


@pytest.mark.parametrize("side", SIDE_FIGURES)
@pytest.mark.parametrize("before", [True, False], ids=["before", "after"])
def test_a_balance_of_something_else_is_not_held_against_the_lines(
    side: str, before: bool
) -> None:
    apart = SIDE_FIGURES[side]
    blocks = [*apart, lines()] if before else [lines(), *apart]

    report = check(text("Statement of account"), *blocks)

    assert report.findings == ()
    assert answers(report, Rule.RUNNING_BALANCE) == [Answer.HOLDS] * 4


@pytest.mark.parametrize("closing", ["1,426.00", "-1,425.00"])
def test_a_slip_in_the_account_s_own_closing_balance_is_still_found(
    closing: str,
) -> None:
    report = check(
        text("Statement of account"),
        table([["Closing balance", closing]]),
        heading("Your transactions"),
        lines(),
    )

    [finding] = report.findings
    assert finding.rule is Rule.CLOSING_BALANCE


def test_the_account_s_closing_balance_is_found_however_far_off() -> None:
    [finding] = check(lines(), text("Closing balance: 4,810.00")).findings

    assert finding.rule is Rule.CLOSING_BALANCE


def test_a_balance_whose_words_are_not_certain_may_be_of_something_else() -> None:
    report = check(lines(), text("Statement balance: 4,810.00"))

    assert report.findings == ()
    assert whys(report) == {Why.SOMETHING_ELSE}


@pytest.mark.parametrize("before", [True, False], ids=["before", "after"])
def test_a_box_of_two_balances_that_both_differ_is_of_something_else(
    before: bool,
) -> None:
    box = table([["Previous balance", "4,310.00"], ["New balance", "4,810.00"]])

    report = check(*([box, lines()] if before else [lines(), box]))

    assert report.findings == ()


def test_with_several_accounts_a_balance_apart_is_tied_to_none() -> None:
    report = check(
        text("Account number 11112222"),
        lines(),
        text("Account number 33334444"),
        table(
            [
                HEADINGS,
                ["01 Mar", "Opening balance", "", "", "50.00"],
                ["02 Mar", "Shop", "1.00", "", "49.00"],
                ["03 Mar", "Shop", "1.00", "", "48.00"],
            ]
        ),
        text("Closing balance: 49.00"),
    )

    assert report.findings == ()


def card(*around: Block, closing: str = "70.00") -> StatementReport:
    """A card statement: no balance on its lines."""
    return check(
        text("Credit card statement"),
        table([["Previous balance", "100.00"], ["New balance", closing]]),
        *around,
        table(
            [
                ["Date", "Details", "Amount"],
                ["02 Mar", "Payment", "50.00 CR"],
                ["03 Mar", "Shop", "20.00"],
            ]
        ),
    )


def test_a_card_s_closing_balance_is_still_checked() -> None:
    assert card().findings == ()
    assert answers(card(heading("Transactions")), Rule.CLOSING_BALANCE) == [
        Answer.HOLDS
    ]
    [finding] = card(closing="75.00").findings
    assert finding.rule is Rule.CLOSING_BALANCE


def test_a_card_s_balance_under_another_heading_is_not_held_against_it() -> None:
    box = table([["Previous balance", "4,310"], ["New balance", "4,810"]])

    report = card(heading("Your rewards"), box)

    assert report.findings == ()


def test_a_line_that_the_balances_prove_is_counted_in_totals() -> None:
    def statement(last: str) -> StatementReport:
        return check(
            table(
                [
                    HEADINGS,
                    ["01 Mar", "Opening balance", "", "", "1,000.00"],
                    ["02 Mar", "Shop", "10.00", "", "990.00"],
                    ["03 Mar", "Shop", "15.00", "", "975.00"],
                    ["04 Mar", "Shop", "25.00", "", "950.00"],
                    ["05 Mar", "Shop", "100.00", "", "850.00"],
                    ["06 Mar", "Shop", "5.00", "", "845.00"],
                    ["07 Mar", "Shop", "5.00", "", "840.00"],
                    ["08 Mar", "Shop", last, "", "830.00"],
                ]
            ),
            text("Total paid out: 170.00"),
        )

    sound = statement("10.00")
    faulty = statement("11.00")

    assert answers(sound, Rule.TOTAL_OUT) == [Answer.HOLDS]
    assert sound.accounts[0].money_out == "170.00"
    assert sound.accounts[0].lines == 7
    assert faulty.findings[-1].expected == "171.00"
    assert faulty.accounts[0].money_out is None


def test_an_undecided_row_leaves_the_totals_unjudged() -> None:
    report = check(
        table(
            [
                HEADINGS,
                ["01 Mar", "Opening balance", "", "", "1,000.00"],
                ["02 Mar", "Shop", "10.00", "", "990.00"],
                ["03 Mar", "Shop", "15.00", "", "975.00"],
                ["04 Mar", "Shop", "25.00", "", "111.00"],
                ["05 Mar", "Shop", "1.00", "", "110.00"],
                ["06 Mar", "Shop", "1.00", "", "109.00"],
            ]
        ),
        text("Total paid out: 27.00"),
    )

    assert answers(report, Rule.TOTAL_OUT) == [Answer.NOT_JUDGED]


@pytest.mark.parametrize(
    "second",
    [
        "Deposit account",
        "Credit card account",
        "Savings account transactions",
        "Holiday fund activity",
    ],
)
def test_a_new_heading_may_start_another_account(second: str) -> None:
    report = check(
        heading("Current account"),
        table(
            [
                HEADINGS,
                ["01 Mar", "Opening balance", "", "", "1,000.00"],
                ["02 Mar", "Shop", "25.00", "", "975.00"],
                ["03 Mar", "Shop", "10.00", "", "965.00"],
            ]
        ),
        heading(second),
        table(
            [
                HEADINGS,
                ["02 Mar", "Pay", "", "10.00", "5,000.00"],
                ["03 Mar", "Shop", "20.00", "", "4,980.00"],
                ["04 Mar", "Shop", "5.00", "", "4,975.00"],
            ]
        ),
    )

    assert report.findings == ()
    assert Why.ANOTHER_ACCOUNT in whys(report)


def test_a_heading_that_only_goes_on_does_not_hide_a_fault() -> None:
    report = check(
        heading("Transactions"),
        table(
            [
                HEADINGS,
                ["01 Mar", "Opening balance", "", "", "1,000.00"],
                ["02 Mar", "Shop", "25.00", "", "975.00"],
                ["03 Mar", "Shop", "10.00", "", "965.00"],
            ]
        ),
        heading("Transactions (continued)"),
        table(
            [
                HEADINGS,
                ["04 Mar", "Shop", "20.00", "", "940.00"],
                ["05 Mar", "Shop", "5.00", "", "935.00"],
            ]
        ),
    )

    assert len(report.findings) == 1


def test_a_second_listing_of_the_same_money_is_no_fault() -> None:
    report = check(
        text("Statement of account"),
        text("Opening balance: 1,000.00"),
        table(
            [
                ["Date", "Description", "Debit", "Credit"],
                ["02 Mar", "Rent", "400.00", ""],
                ["03 Mar", "Salary", "", "900.00"],
                ["05 Mar", "Water", "30.00", ""],
            ]
        ),
        text("Closing balance: 1,470.00"),
        heading("Your Direct Debits"),
        table([["Date", "Payee", "Debit"], ["05 Mar", "Water", "30.00"]]),
    )

    assert report.findings == ()
    assert answers(report, Rule.CLOSING_BALANCE) == [Answer.NOT_JUDGED]
    assert report.accounts[0].money_out is None


def marked(*balances: str) -> Block:
    amounts = ["", "10.00", "1,200.00", "500.00", "25.00"]
    sides = ["", "DR", "DR", "CR", "DR"]
    return table(
        [
            ["Date", "Details", "Amount", "Balance"],
            *[
                [f"0{number + 1} Mar", "Line", f"{amount} {side}".strip(), balance]
                for number, (amount, side, balance) in enumerate(
                    zip(amounts, sides, balances, strict=True)
                )
            ],
        ]
    )


@pytest.mark.parametrize(("credit", "debit"), [("Cr", "Dr"), ("H", "S")])
def test_a_balance_that_lost_its_mark_is_not_held(credit: str, debit: str) -> None:
    sound = [f"1,000.00 {credit}", f"990.00 {credit}", f"210.00 {debit}"]
    sound += [f"290.00 {credit}", f"265.00 {credit}"]
    lost = [*sound[:2], "210.00", *sound[3:]]

    assert (
        answers(check(text("Statement"), marked(*sound)), Rule.RUNNING_BALANCE)
        == [Answer.HOLDS] * 4
    )
    report = check(text("Statement"), marked(*lost))
    assert answers(report, Rule.RUNNING_BALANCE).count(Answer.NOT_JUDGED) == 2
    assert whys(report) == {Why.NO_MARK}


def test_an_amount_that_lost_its_mark_is_not_held() -> None:
    def statement(second: str) -> StatementReport:
        return check(
            text("Statement"),
            table(
                [
                    ["Date", "Details", "Amount", "Af Bij", "Balance"],
                    ["01 Mar", "Opening balance", "", "", "100.00"],
                    ["02 Mar", "Shop", "10.00", "Af", "90.00"],
                    ["03 Mar", "Pay", "20.00", second, "110.00"],
                    ["04 Mar", "Shop", "5.00", "Af", "105.00"],
                    ["05 Mar", "Shop", "5.00", "Af", "100.00"],
                ]
            ),
        )

    assert answers(statement("Bij"), Rule.RUNNING_BALANCE) == [Answer.HOLDS] * 4
    lost = statement("")
    assert answers(lost, Rule.RUNNING_BALANCE).count(Answer.NOT_JUDGED) == 1
    assert whys(lost) == {Why.NO_MARK}


def test_the_summary_says_what_was_not_checked_and_never_that_it_is_right() -> None:
    said = summary_lines(check(lines()))

    assert (
        "not checked, as none was found: closing balance, total of money in, "
        "total of money out" in said
    )
    assert "does not mean that the statement is right" in said[-1]
    whole = summary_lines(check(totals(), lines(), text("Closing balance: 1,425.00")))
    assert not any(line.startswith("not checked") for line in whole)


def test_a_total_of_a_column_that_plays_no_part_is_not_judged() -> None:
    report = check(
        table(
            [
                [*HEADINGS, "Points"],
                ["01 Mar", "Opening balance", "", "", "100.00", ""],
                ["02 Mar", "Shop", "10.00", "", "90.00", "1.50"],
                ["03 Mar", "Shop", "10.00", "", "80.00", "2.25"],
                ["", "Totals", "20.00", "", "", "3.75"],
            ]
        )
    )

    assert report.findings == ()
    assert answers(report, Rule.TOTAL_OUT) == [Answer.HOLDS, Answer.NOT_JUDGED]
    assert Why.OTHER_FIGURE in whys(report)


def test_a_total_under_a_heading_of_something_else_is_not_held_against() -> None:
    report = check(
        lines(last="26.00"),
        heading("Your loan"),
        text("Total paid out: 9,000.00"),
    )

    [finding] = report.findings
    assert finding.rule is Rule.RUNNING_BALANCE
    assert answers(report, Rule.TOTAL_OUT) == [Answer.NOT_JUDGED]
    assert Why.SOMETHING_ELSE in whys(report)
