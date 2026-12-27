"""The statement check: does a bank or card statement add up?"""

import pytest

from slm_ocr.pipeline.financial import (
    Answer,
    Fits,
    Rule,
    StatementReport,
    Why,
    summary_lines,
)
from statement_support import (
    HEADINGS,
    LINES,
    Block,
    british,
    check,
    edited,
    table,
    text,
)


def answers(report: StatementReport, rule: Rule) -> list[Answer]:
    return [made.answer for made in report.checks if made.rule is rule]


def one_finding(report: StatementReport):
    [finding] = report.findings
    return finding


def test_a_sound_statement_holds_on_every_line() -> None:
    report = check(*british())

    assert report.statement
    assert report.findings == ()
    assert answers(report, Rule.RUNNING_BALANCE) == [Answer.HOLDS] * 8
    assert answers(report, Rule.CLOSING_BALANCE) == [Answer.HOLDS]
    assert answers(report, Rule.WHOLE_STATEMENT) == [Answer.HOLDS]
    assert report.lines == 8
    assert report.accounts == 1


def test_a_wrong_digit_names_its_line() -> None:
    report = check(*british(edited(6, 3, "275.35")))

    finding = one_finding(report)
    assert finding.rule is Rule.RUNNING_BALANCE
    assert (finding.page, finding.element_id, finding.rows) == (1, "p1-3", (6,))
    assert finding.columns == (3, 5)
    assert (finding.expected, finding.found) == ("2140.40", "2139.40")
    assert finding.fits is Fits.WRONG_DIGIT
    assert "does not add up" in finding.message
    assert "276.35" in finding.message
    assert "275.35" in finding.message
    assert "misread" not in finding.message
    assert answers(report, Rule.RUNNING_BALANCE).count(Answer.DOES_NOT_HOLD) == 1


def test_a_wrong_balance_is_one_finding_on_its_own_line() -> None:
    report = check(*british(edited(6, 5, "2,189.40")))

    finding = one_finding(report)
    assert (finding.rows, finding.columns) == ((6,), (5,))
    assert (finding.expected, finding.found) == ("2139.40", "2189.40")
    assert finding.fits is Fits.WRONG_DIGIT


def test_a_lost_line_names_the_line_after_the_gap() -> None:
    lines = [line for line in LINES if line[1] != "Rent of the net loft"]

    finding = one_finding(check(*british(lines)))

    assert finding.rows == (5,)
    assert finding.fits is Fits.LINE_MISSING
    assert "950.00" in finding.message


def test_a_line_read_twice_is_said_to_be_so() -> None:
    lines = [*LINES[:4], LINES[3], *LINES[4:]]

    finding = one_finding(check(*british(lines)))

    assert finding.rows == (6,)
    assert finding.fits is Fits.LINE_TWICE


def test_an_amount_in_the_wrong_column_is_a_sign() -> None:
    lines = edited(6, 3, "")
    lines[4][3] = "276.35"

    finding = one_finding(check(*british(lines)))

    assert finding.rows == (6,)
    assert finding.fits is Fits.SIGN


def test_a_wrong_closing_balance_is_found_at_its_place() -> None:
    report = check(*british(closing="1,777.10"))

    finding = one_finding(report)
    assert finding.rule is Rule.CLOSING_BALANCE
    assert (finding.element_id, finding.rows) == ("p1-4", ())
    assert (finding.expected, finding.found) == ("1687.10", "1777.10")


def test_a_wrong_balance_on_the_last_line_is_told_from_its_amount() -> None:
    finding = one_finding(check(*british(edited(10, 5, "1,681.10"))))

    assert (finding.rows, finding.columns) == ((10,), (5,))
    assert (finding.expected, finding.found) == ("1687.10", "1681.10")


def test_the_newest_line_first() -> None:
    lines = [*reversed(LINES)]

    assert check(*british(lines)).findings == ()
    faulty = [list(line) for line in lines]
    faulty[1][3] = "95.00"
    finding = one_finding(check(*british(faulty)))
    assert finding.rows == (3,)


def test_a_balance_on_some_lines_only() -> None:
    lines = [list(line) for line in LINES]
    for row in (1, 2, 5, 6):
        lines[row][4] = ""

    report = check(*british(lines))
    assert report.findings == ()
    assert answers(report, Rule.RUNNING_BALANCE) == [Answer.HOLDS] * 4

    lines[6][2] = "1,405.00"
    finding = one_finding(check(*british(lines)))
    assert finding.rows == (7, 8, 9)


def test_the_end_of_a_page_against_the_start_of_the_next() -> None:
    def pages(brought: str) -> StatementReport:
        return check(
            text("Statement of account"),
            table(
                [
                    HEADINGS,
                    *LINES[:4],
                    ["", "Balance carried forward", "", "", "2,415.75"],
                ]
            ),
            table(
                [
                    HEADINGS,
                    ["", "Balance brought forward", "", "", brought],
                    *LINES[4:],
                ],
                page=2,
            ),
            text("Closing balance: 1,687.10", page=2),
        )

    sound = pages("2,415.75")
    assert sound.findings == ()
    assert answers(sound, Rule.PAGE_CARRY) == [Answer.HOLDS]

    finding = one_finding(pages("2,475.75"))
    assert (finding.page, finding.rows, finding.columns) == (2, (2,), (5,))


def test_a_second_page_without_headings_goes_on() -> None:
    report = check(
        table([HEADINGS, *LINES[:5]]),
        table(LINES[5:], page=2),
    )

    assert report.findings == ()
    assert answers(report, Rule.RUNNING_BALANCE) == [Answer.HOLDS] * 8


def test_german_with_soll_and_haben_marks() -> None:
    def german(last: str) -> StatementReport:
        return check(
            text("Kontoauszug Nr. 3, Konto 100200300"),
            text("Alter Kontostand vom 01.03.2031: 120,00 S"),
            table(
                [
                    ["Buchungstag", "Verwendungszweck", "Umsatz", "Saldo"],
                    ["02.03.", "Miete", "850,00 S", "970,00 S"],
                    ["05.03.", "Gehalt", "2.450,10 H", "1.480,10 H"],
                    ["09.03.", "Strom", "64,90 S", last],
                ]
            ),
            text("Neuer Kontostand vom 31.03.2031: 1.415,20 H"),
        )

    assert german("1.415,20 H").findings == ()
    assert answers(german("1.415,20 H"), Rule.RUNNING_BALANCE) == [Answer.HOLDS] * 3
    assert one_finding(german("1.451,20 H")).rows == (4,)


def test_french_with_spaces_between_thousands() -> None:
    report = check(
        text("Relevé de compte n° 0012 3456 789"),
        table(
            [
                ["Date", "Libellé", "Débit", "Crédit", "Solde"],
                ["01/03", "Solde précédent", "", "", "1 204,50 €"],
                ["03/03", "Loyer", "850,00 €", "", "354,50 €"],
                ["07/03", "Virement reçu", "", "2 310,00 €", "2 664,50 €"],
                ["", "Total des mouvements", "850,00 €", "2 310,00 €", ""],
            ]
        ),
        text("Nouveau solde au 31/03/2031 : 2 664,50 €"),
    )

    assert report.findings == ()
    assert answers(report, Rule.TOTAL_OUT) == [Answer.HOLDS]
    assert answers(report, Rule.TOTAL_IN) == [Answer.HOLDS]


def test_indian_with_cr_and_dr_after_the_balance() -> None:
    def indian(balance: str) -> StatementReport:
        return check(
            text("Account Statement. A/c No: 50100 2233 4455"),
            table(
                [
                    [
                        "Txn Date",
                        "Narration",
                        "Withdrawal Amt.",
                        "Deposit Amt.",
                        "Closing Balance",
                    ],
                    ["01/03/2031", "UPI/Kirana", "1,250.00", "", "₹98,750.00 Cr"],
                    ["02/03/2031", "NEFT salary", "", "1,23,456.00", balance],
                    ["04/03/2031", "EMI", "2,50,000.00", "", "₹27,794.00 Dr"],
                ]
            ),
        )

    assert indian("₹2,22,206.00 Cr").findings == ()
    assert one_finding(indian("₹2,22,260.00 Cr")).rows == (3,)


def test_one_signed_column_with_brackets_and_an_overdraft() -> None:
    def american(amount: str) -> StatementReport:
        return check(
            text("Checking account statement"),
            text("Beginning balance on March 1: $210.00"),
            table(
                [
                    ["Date", "Description", "Amount", "Balance"],
                    ["03/02", "Rent", amount, "-$690.00"],
                    ["03/04", "Payroll", "$1,500.00", "$810.00"],
                    ["03/08", "Card purchase", "($45.50)", "$764.50"],
                ]
            ),
            text("Ending balance on March 31: $764.50"),
        )

    assert american("-$900.00").findings == ()
    finding = one_finding(american("$900.00"))
    assert finding.rows == (2,)
    assert finding.fits is Fits.SIGN


def card(new_balance: str = "1,045.20", payment: str = "300.00 CR"):
    return (
        text("Your credit card statement. Card ending 4417"),
        table(
            [
                ["Previous balance", "Payments", "Purchases", "New balance"],
                ["£300.00", "£300.00", "£1,045.20", f"£{new_balance}"],
            ]
        ),
        table(
            [
                ["Date", "Description", "Amount"],
                ["02 Mar", "Payment received, thank you", payment],
                ["05 Mar", "Fennick Hardware", "45.20"],
                ["19 Mar", "Lowry Rail", "1,000.00"],
            ]
        ),
    )


def test_a_card_statement_has_no_running_balance() -> None:
    report = check(*card())

    assert report.statement
    assert report.findings == ()
    assert answers(report, Rule.CLOSING_BALANCE) == [Answer.HOLDS]
    assert report.lines == 3


def test_a_card_statement_whose_new_balance_is_wrong() -> None:
    finding = one_finding(check(*card(new_balance="1,054.20")))

    assert finding.rule is Rule.CLOSING_BALANCE
    assert (finding.expected, finding.found) == ("1045.20", "1054.20")


def test_two_accounts_are_checked_apart() -> None:
    second = [
        HEADINGS,
        ["01 Mar", "Balance brought forward", "", "", "50.00"],
        ["09 Mar", "Interest", "", "0.45", "50.45"],
    ]

    report = check(*british(), text("Savings account 00991-0001"), table(second))

    assert report.findings == ()
    assert report.accounts == 2


def test_two_accounts_with_no_numbers_are_told_by_their_opening_balances() -> None:
    report = check(
        text("Opening balance: 100.00"),
        table([HEADINGS, ["01 Mar", "Fee", "1.00", "", "99.00"]]),
        text("Closing balance: 99.00"),
        text("Opening balance: 500.00"),
        table([HEADINGS, ["02 Mar", "Fee", "2.00", "", "498.00"]]),
        text("Closing balance: 498.00"),
    )

    assert report.findings == ()


def test_a_stated_total_that_the_lines_do_not_give() -> None:
    rows = [HEADINGS, *LINES, ["", "Totals", "3,059.65", "2,260.60", ""]]

    finding = one_finding(check(text("Statement"), table(rows)))

    assert finding.rule is Rule.TOTAL_IN
    assert (finding.rows, finding.columns) == ((11,), (4,))
    assert (finding.expected, finding.found) == ("2266.60", "2260.60")


def test_totals_stated_apart_from_the_table() -> None:
    sound = check(*british(), text("Total paid out: 3,059.65"))
    assert answers(sound, Rule.TOTAL_OUT) == [Answer.HOLDS]

    finding = one_finding(check(*british(), text("Total paid in: 2,266.00")))
    assert finding.rule is Rule.TOTAL_IN
    assert finding.rows == ()


def test_an_amount_that_cannot_be_read_leaves_its_line_unjudged() -> None:
    report = check(*british(edited(6, 3, "27?.35")))

    assert report.findings == ()
    unjudged = [made for made in report.checks if made.answer is Answer.NOT_JUDGED]
    assert [made.rows for made in unjudged if made.rule is Rule.RUNNING_BALANCE] == [
        (6,)
    ]
    assert unjudged[0].why_not == "an amount could not be read"


def test_nothing_is_checked_across_a_table_that_was_not_read() -> None:
    report = check(
        table([HEADINGS, *LINES[:4]]),
        ("table", "", 1),
        table([HEADINGS, *LINES[6:]], page=1),
    )

    assert report.findings == ()
    assert report.not_read == ("p1-2",)


def test_an_invoice_is_not_judged() -> None:
    report = check(
        text("Invoice 2031-0312"),
        table(
            [
                ["Description", "Qty", "Unit price", "Amount"],
                ["Pallet hire", "12", "6.25", "75.00"],
                ["Balance due", "", "", "75.00"],
            ]
        ),
    )

    assert not report.statement
    assert report.checks == ()
    assert report.findings == ()
    assert "transactions" in report.reason


def test_a_loan_schedule_is_not_judged() -> None:
    report = check(
        text("Loan statement"),
        table(
            [
                ["Date", "Payment", "Interest", "Principal", "Balance"],
                ["01/01", "500.00", "100.00", "400.00", "9,600.00"],
                ["01/02", "500.00", "96.00", "404.00", "9,196.00"],
            ]
        ),
    )

    assert not report.statement
    assert report.findings == ()


def test_the_summary_is_short_and_says_what_sums_cannot_find() -> None:
    said = summary_lines(check(*british(edited(6, 3, "275.35"))))

    assert said[0].startswith("page 1, table p1-3, row 6: The balance does not add up")
    assert said[1:] == [
        "statement: 1 account, 8 transaction lines",
        "running balances: 7 hold, 1 does not add up, 0 could not be judged",
        "opening + money in - money out = closing: does not add up",
        "closing balance: 1 holds",
        "Sums do not find two faults that cancel out, nor a wrong date or "
        "description. This is not accounting advice.",
    ]


def test_the_summary_says_why_something_could_not_be_judged() -> None:
    said = summary_lines(check(*british(edited(6, 3, "27?.35"))))

    assert "could not be judged: an amount could not be read (2)" in said


def test_the_summary_of_what_is_not_a_statement() -> None:
    said = summary_lines(check(text("Dear Sir")))

    assert said == ["not judged as a statement: no table of transactions was found"]


def whole_numbers(*lines: list[str]) -> StatementReport:
    """A statement written with no cents, so that nothing in its amounts shows
    whether ``1.250`` is a thousand and more or a little over one."""
    opening = ["01 Mar", "Opening balance", "", "", "10.000"]
    return check(text("Statement of account"), table([HEADINGS, opening, *lines]))


def test_a_mark_that_the_balances_prove_is_used_and_said() -> None:
    sound = whole_numbers(
        ["02 Mar", "Rent", "1.250", "", "8.750"],
        ["03 Mar", "Fee", "2", "", "8.748"],
        ["04 Mar", "Takings", "", "500", "9.248"],
    )

    assert sound.findings == ()
    assert answers(sound, Rule.RUNNING_BALANCE) == [Answer.HOLDS] * 3
    assert sound.note is not None
    assert "parts thousands" in sound.note
    assert sound.note in summary_lines(sound)

    finding = one_finding(
        whole_numbers(
            ["02 Mar", "Rent", "1.250", "", "8.750"],
            ["03 Mar", "Fee", "2", "", "8.748"],
            ["04 Mar", "Takings", "", "600", "9.248"],
            ["05 Mar", "Fee", "8", "", "9.240"],
        )
    )
    assert finding.rows == (5,)
    assert "parts thousands" in finding.message


def test_a_mark_that_nothing_proves_leaves_the_statement_unjudged() -> None:
    report = whole_numbers(
        ["02 Mar", "Rent", "1.250", "", "8.750"],
        ["03 Mar", "Wages", "2.000", "", "6.750"],
        ["04 Mar", "Takings", "", "1.500", "9.999"],
    )

    assert report.statement
    assert report.findings == ()
    assert {made.answer for made in report.checks} == {Answer.NOT_JUDGED}
    assert {made.why for made in report.checks} == {Why.MARK_UNPROVEN}
    assert all(made.stated is None for made in report.checks)


def test_one_line_that_holds_is_no_proof() -> None:
    report = whole_numbers(["02 Mar", "Fee", "2", "", "9.998"])

    assert {made.answer for made in report.checks} == {Answer.NOT_JUDGED}


@pytest.mark.parametrize("shown", ["2.00", "1.234.567,0"])
def test_cents_anywhere_in_the_amounts_show_the_mark(shown: str) -> None:
    decimal = "." if shown == "2.00" else ","
    one = f"1{decimal}250"
    after = f"8{decimal}750"

    report = check(
        text("Statement of account"),
        table(
            [
                HEADINGS,
                ["01 Mar", "Opening balance", "", "", f"10{decimal}000"],
                ["02 Mar", "Rent", one, "", after],
                ["03 Mar", "Fee", shown, "", ""],
            ]
        ),
    )

    assert report.note is None
    assert answers(report, Rule.RUNNING_BALANCE)[0] is Answer.HOLDS


def test_a_row_of_totals_with_no_known_words_is_no_line() -> None:
    rows = [HEADINGS, *LINES, ["", "Amounts this sheet", "3,059.65", "2,266.60", ""]]

    report = check(text("Statement"), table(rows))

    assert report.findings == ()
    assert report.lines == 8
    assert answers(report, Rule.TOTAL_OUT) == [Answer.HOLDS]


def test_a_balance_carried_in_words_not_listed_is_no_line() -> None:
    report = check(
        table(
            [HEADINGS, *LINES[:4], ["", "Saldo to the next sheet", "", "", "2,415.75"]]
        ),
        table(
            [
                HEADINGS,
                ["", "Balance from the sheet before", "", "", "2,415.75"],
                *LINES[4:],
            ],
            page=2,
        ),
    )

    assert report.findings == ()
    assert report.lines == 8


@pytest.mark.parametrize(
    ("opening", "closing"),
    [
        (
            "Kontostand am 01.03.2031, Auszug Nr. 2: 100,00 EUR",
            "Saldo zum 31.03.2031: ",
        ),
        ("Solde créditeur au 01/03/2031 : 100,00 €", "Solde au 31/03/2031 : "),
        ("Balance on 1 March 2031: £100.00", "Balance on 31 March 2031: "),
    ],
)
def test_of_two_balances_on_a_date_the_earlier_opens(
    opening: str, closing: str
) -> None:
    point = "." if "£" in opening else ","

    def dated(last: str) -> StatementReport:
        return check(
            text("Statement of account"),
            text(f"{closing}{last}"),
            text(opening),
            table(
                [
                    ["Date", "Details", "Amount"],
                    ["02 Mar", "Rent", f"-30{point}00"],
                    ["03 Mar", "Takings", f"45{point}00"],
                ]
            ),
        )

    assert answers(dated(f"115{point}00"), Rule.CLOSING_BALANCE) == [Answer.HOLDS]
    assert one_finding(dated(f"151{point}00")).rule is Rule.CLOSING_BALANCE


def test_balances_on_a_date_that_do_not_follow_are_of_another_account() -> None:
    def account(opening: str, amount: str, closing: str) -> Block:
        return table(
            [
                ["Date", "Libellé", "Débit", "Crédit"],
                ["", "Solde au 30/04/2031", "", opening],
                ["03/05", "Loyer", amount, ""],
                ["", "Solde au 31/05/2031", "", closing],
            ]
        )

    report = check(
        text("Relevé de compte"),
        account("100,00", "1,00", "99,00"),
        account("500,00", "2,00", "498,00"),
    )

    assert report.findings == ()
    assert report.accounts == 2


def test_dates_without_a_year_and_balances_with_their_mark_in_brackets() -> None:
    report = check(
        text("Current Account"),
        table(
            [
                ["Date", "Narration", "Withdrawal (Dr)", "Deposit (Cr)", "Balance"],
                ["02.11", "B/F", "", "", "1,000.00(Dr)"],
                ["03.11", "Cash deposit", "", "1,500.00", "500.00(Cr)"],
                ["06, Nov", "Cheque", "700.00", "", "200.00(Dr)"],
            ]
        ),
        text("Closing balance as on 30 Nov, 2031: 200.00(Dr)"),
    )

    assert report.findings == ()
    assert answers(report, Rule.RUNNING_BALANCE) == [Answer.HOLDS] * 2
