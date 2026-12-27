"""Marks: a running balance, proven on its table, that does not follow from the
row before and its amount. Nothing else marks."""

import time

import pytest

from slm_ocr.pipeline.financial import (
    Answer,
    Fits,
    NoteKind,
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


def answers(report: StatementReport) -> list[Answer]:
    return [made.answer for made in report.checks]


def whys(report: StatementReport) -> set[Why]:
    return {made.why for made in report.checks if made.why is not None}


def marked_rows(report: StatementReport) -> list[tuple[int, ...]]:
    return [finding.rows for finding in report.findings]


def test_a_sound_statement_holds_on_every_line() -> None:
    report = check(*british())

    assert report.statement
    assert (report.findings, report.notes) == ((), ())
    assert answers(report) == [Answer.HOLDS] * 8
    assert report.lines == 8
    [account] = report.accounts
    assert (account.opening, account.closing) == ("2480.15", "1687.10")
    assert (account.money_in, account.money_out) == ("2266.60", "3059.65")


def test_a_wrong_digit_names_its_line() -> None:
    report = check(*british(edited(6, 3, "275.35")))

    [finding] = report.findings
    assert (finding.element_id, finding.rows) == ("p1-3", (6,))
    assert finding.columns == (3, 5)
    assert finding.fits is Fits.WRONG_DIGIT
    assert (finding.expected, finding.found) == ("2140.40", "2139.40")
    assert answers(report).count(Answer.HOLDS) == 7
    assert report.accounts[0].money_out is None


def test_a_wrong_balance_is_one_mark_at_its_own_row() -> None:
    report = check(*british(edited(6, 5, "2,189.40")))

    assert marked_rows(report) == [(6,)]


def test_a_lost_line_is_marked() -> None:
    lines = [line for line in LINES if line[1] != "Rent of the net loft"]

    assert len(check(*british(lines)).findings) == 1


def test_an_amount_in_the_wrong_column_is_marked_as_that() -> None:
    lines = edited(5, 2, "")
    lines[3] = ["09 Mar", "Rent of the net loft", "", "950.00", "2,415.75"]

    [finding] = check(*british(lines)).findings

    assert finding.fits is Fits.SIGN_OR_COLUMN


def test_no_cause_is_named_that_the_figures_do_not_show() -> None:
    lines = [line for line in LINES if line[1] != "Rent of the net loft"]

    [finding] = check(*british(lines)).findings

    assert finding.fits is None
    assert "what causes it is not clear" in finding.message


def test_the_newest_line_first() -> None:
    lines = [*reversed(LINES)]

    assert check(*british(lines)).findings == ()
    faulty = [list(line) for line in lines]
    faulty[1][3] = "95.00"
    assert len(check(*british(faulty)).findings) == 1


def test_headings_in_words_that_are_not_known_are_proved_by_the_balances() -> None:
    rows = [["Data", "Descrição", "Saídas", "Entradas", "Saldo"], *LINES]

    assert answers(check(text("Extrato"), table(rows))) == [Answer.HOLDS] * 8
    rows[5] = [*rows[5][:2], "275.35", *rows[5][3:]]
    assert len(check(table(rows)).findings) == 1


def test_too_few_balances_that_follow_mark_nothing() -> None:
    report = check(
        table(
            [
                HEADINGS,
                ["01 Mar", "Opening balance", "", "", "100.00"],
                ["02 Mar", "a", "10.00", "", "70.00"],
                ["03 Mar", "b", "10.00", "", "20.00"],
                ["04 Mar", "c", "10.00", "", "10.00"],
            ]
        )
    )

    assert report.findings == ()
    assert whys(report) == {Why.UNPROVEN}


def test_a_column_that_nothing_explains_is_named_and_not_marked() -> None:
    rows = [
        ["Date", "Details", "Paid out", "Levy", "Balance"],
        ["01 Mar", "Opening balance", "", "", "100.00"],
        ["02 Mar", "a", "10.00", "", "90.00"],
        ["03 Mar", "b", "10.00", "", "80.00"],
        ["04 Mar", "c", "10.00", "1.50", "69.00"],
        ["05 Mar", "d", "10.00", "", "59.00"],
    ]

    report = check(table(rows))

    assert report.findings == ()
    [made] = [made for made in report.checks if made.answer is Answer.NOT_JUDGED]
    assert made.why is Why.OTHER_FIGURE
    assert made.why_not is not None
    assert "column 4" in made.why_not


def test_a_row_that_may_be_a_total_is_counted_only_where_the_sum_needs_it() -> None:
    lines = [*LINES[:4], ["", "Total so far", "1,268.40", "", ""], *LINES[4:]]

    report = check(*british(lines))

    assert report.findings == ()
    assert report.lines == 8


@pytest.mark.parametrize(("credit", "debit"), [("Cr", "Dr"), ("H", "S")])
def test_a_balance_that_lost_its_mark_is_not_held(credit: str, debit: str) -> None:
    def statement(third: str) -> StatementReport:
        amounts = ["10.00", "1,200.00", "500.00", "25.00"]
        sides = ["DR", "DR", "CR", "DR"]
        balances = [f"990.00 {credit}", third, f"290.00 {credit}", f"265.00 {credit}"]
        return check(
            table(
                [
                    ["Date", "Details", "Amount", "Balance"],
                    ["01 Mar", "Opening balance", "", f"1,000.00 {credit}"],
                    *[
                        ["02 Mar", "a", f"{amount} {side}", balance]
                        for amount, side, balance in zip(
                            amounts, sides, balances, strict=True
                        )
                    ],
                ]
            )
        )

    assert answers(statement(f"210.00 {debit}")) == [Answer.HOLDS] * 4
    report = statement("210.00")
    assert report.findings == ()
    assert answers(report).count(Answer.NOT_JUDGED) == 2
    assert whys(report) == {Why.NO_MARK}


@pytest.mark.parametrize(
    ("label", "figure"),
    [
        ("Overdraft limit", "500.00"),
        ("Available balance", "2,765.46"),
        ("Average balance", "500.00"),
        ("Interest rate", "500.00"),
        ("Closing balance", "2,480.00"),
    ],
)
@pytest.mark.parametrize("at", ["head", "foot"])
def test_a_row_with_a_figure_and_no_amount_marks_nothing(
    label: str, figure: str, at: str
) -> None:
    row = ["", label, "", "", figure]
    rows = [HEADINGS, row, *LINES] if at == "head" else [HEADINGS, *LINES, row]

    report = check(table(rows))

    assert report.findings == ()
    assert answers(report) == [Answer.HOLDS] * 8


def account(*balances: str, opening: str, page: int = 1) -> Block:
    """A table of lines of 10.00 out, each with its balance."""
    rows = [[f"0{n + 2} Mar", "Shop", "10.00", "", b] for n, b in enumerate(balances)]
    start = [["01 Mar", "Brought forward", "", "", opening]] if opening else []
    return table([HEADINGS, *start, *rows], page=page)


def test_another_table_is_never_marked_against_the_one_before() -> None:
    report = check(
        text("EUR account"),
        account("990.00", "980.00", "970.00", opening="1,000.00"),
        text("USD account"),
        account("4,990.00", "4,980.00", "4,970.00", opening="5,000.00"),
        table(
            [
                ["Date", "Payment", "Balance"],
                ["01 Jun", "250.00", "4,000.00"],
                ["01 Jul", "250.00", "3,750.00"],
                ["01 Aug", "250.00", "3,500.00"],
            ]
        ),
    )

    assert report.findings == ()


def test_a_fault_in_a_second_table_is_marked_in_it() -> None:
    report = check(
        account("990.00", "980.00", opening="1,000.00"),
        account("970.00", "965.00", "955.00", opening="980.00", page=2),
    )

    assert [(f.element_id, f.rows) for f in report.findings] == [("p2-2", (4,))]


@pytest.mark.parametrize(
    "written",
    [
        "1,200<sup>2</sup>",
        "1,2002",
        "1,200.002",
        "1,200<br>2",
        "850.00 900.00",
        "$1,200^{2}$",
    ],
)
@pytest.mark.parametrize("where", ["amount", "balance"])
def test_a_figure_with_a_mark_joined_to_it_is_not_judged(
    written: str, where: str
) -> None:
    amount, balance = "1,200.00", "3,700.00"
    if where == "amount":
        amount = written
    else:
        balance = written.replace("1,200", "3,700")

    report = check(
        table(
            [
                HEADINGS,
                ["01 Mar", "Opening balance", "", "", "5,000.00"],
                ["02 Mar", "Shop", "50.00", "", "4,950.00"],
                ["03 Mar", "Shop", "50.00", "", "4,900.00"],
                ["04 Mar", "Rent", amount, "", balance],
                ["05 Mar", "Shop", "50.00", "", "3,650.00"],
                ["06 Mar", "Shop", "50.00", "", "3,600.00"],
            ]
        )
    )

    assert report.findings == ()
    assert whys(report) & {Why.AMOUNT_UNREAD, Why.BALANCE_UNREAD}


def test_a_column_of_rates_keeps_its_decimals() -> None:
    report = check(
        table(
            [
                ["Date", "Details", "Exchange rate", "Amount", "Balance"],
                ["01 Mar", "Opening balance", "", "", "100.00"],
                ["02 Mar", "Hotel", "1.2309", "-10.00", "90.00"],
                ["03 Mar", "Hotel", "1.2149", "-10.00", "80.00"],
                ["04 Mar", "Hotel", "1.2050", "-10.00", "70.00"],
            ]
        )
    )

    assert answers(report) == [Answer.HOLDS] * 3


def test_a_mark_that_nothing_shows_leaves_the_statement_unjudged() -> None:
    rows = [
        HEADINGS,
        ["01 Mar", "Opening balance", "", "", "10.000"],
        ["02 Mar", "Rent", "1.250", "", "8.750"],
    ]

    report = check(table(rows))

    assert not report.statement
    assert "parts thousands or decimals" in report.reason


@pytest.mark.parametrize(
    "blocks",
    [
        [text("Dear customer")],
        [table([["Item", "Qty", "Price"], ["Hinge", "5", "65.68"]])],
        [
            table(
                [
                    ["Date", "Interest", "Principal", "Balance"],
                    ["01 Mar", "1.00", "2.00", "97.00"],
                    ["01 Apr", "1.00", "2.00", "95.00"],
                ]
            )
        ],
    ],
    ids=["letter", "price_list", "loan_schedule"],
)
def test_what_is_not_a_statement_is_not_judged(blocks: list[Block]) -> None:
    report = check(*blocks)

    assert not report.statement
    assert (report.checks, report.findings, report.notes) == ((), (), ())


def test_a_long_statement_with_many_columns_is_bounded() -> None:
    rows = [
        ["01 Mar", "x", "1.00", "2.00", "3.00", "4.00", "5.00", f"{i % 11}.00"]
        for i in range(1200)
    ]
    head = ["Date", "Details", "p", "q", "r", "s", "t", "Balance"]
    blocks = [table([head, *rows]) for _ in range(4)]

    started = time.perf_counter()
    report = check(*blocks)

    assert time.perf_counter() - started < 30
    assert report.statement
    assert report.findings == ()


def test_a_document_of_too_many_lines_is_not_judged() -> None:
    rows = [["01 Mar", "x", "1.00", "", "1.00"]] * 1_900
    report = check(*[table([HEADINGS, *rows]) for _ in range(12)])

    assert not report.statement
    assert "too large" in report.reason


def test_a_failure_inside_the_check_is_said_and_not_raised(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from slm_ocr.pipeline.financial import statement_check

    def fail(*_: object) -> None:
        raise RuntimeError("1,234.56")

    monkeypatch.setattr(statement_check, "reading_of", fail)

    report = check(*british())

    assert not report.statement
    assert report.reason == "it could not be checked"


def test_the_summary_says_what_was_checked_and_never_that_it_is_right() -> None:
    said = summary_lines(check(*british(edited(6, 3, "275.35"))))

    assert said[0].startswith("page 1, table p1-3, row 6: The balance does not add up")
    assert said[1] == (
        "statement: 8 lines, each against the balance before it and its amount: "
        "7 follow, 1 does not, 0 could not be judged"
    )
    assert "does not mean that the statement is right" in said[-1]
    assert not any(word in " ".join(said).lower() for word in ("correct", "verified"))


def test_the_summary_names_where_something_could_not_be_judged() -> None:
    said = summary_lines(check(*british(edited(6, 3, "n/a 1"))))

    assert any(line.startswith("could not be judged: page 1, row 6") for line in said)


@pytest.mark.parametrize(
    "written",
    ["**275.35**", "1234567890123456789.00", "1.234.567", "9" * 50],
)
def test_amounts_of_odd_shapes_raise_nothing(written: str) -> None:
    report = check(*british(edited(6, 3, written)))

    assert report.reason != "it could not be checked"


def test_a_balance_that_fits_no_slip_is_named_without_a_cause() -> None:
    [finding] = check(*british(edited(6, 5, "7,001.00"))).findings

    assert finding.fits is None
    assert "what causes it is not clear" in finding.message


def test_a_carried_row_without_a_figure_and_long_labels_change_nothing() -> None:
    lines = [*LINES[:4], ["", "Balance carried forward", "", "", ""], *LINES[4:]]
    lines.append(["29 Mar", "word " * 60, "", "", ""])

    report = check(*british(lines))

    assert answers(report) == [Answer.HOLDS] * 8


def test_one_column_of_debits_and_credits() -> None:
    rows = [["Date", "Details", "Debit/Credit", "Balance"]]
    rows += [["01 Mar", "Opening balance", "", "10.00"]]
    rows += [["02 Mar", "a", "-1.00", "9.00"], ["03 Mar", "b", "-1.00", "8.00"]]

    assert answers(check(table(rows))) == [Answer.HOLDS] * 2


def test_a_list_of_daily_balances_is_not_called_a_table_of_quantities() -> None:
    report = check(
        table([["Date", "Balance"], ["03/01", "4,165.09"], ["03/03", "5,441.07"]])
    )

    assert not report.statement
    assert "quantities" not in report.reason


def day(number: int, what: str, out: str, balance: str, into: str = "") -> list[str]:
    return [f"{number:02d} Mar", what, out, into, balance]


OPENING = ["", "Opening balance", "", "", "100.00"]
TAIL = [day(8, "a", "1.00", "59.00"), day(9, "b", "1.00", "58.00")]


def sound(rows: list[list[str]], *more: Block) -> StatementReport:
    report = check(table([HEADINGS, *rows]), *more)
    assert report.findings == ()
    return report


@pytest.mark.parametrize(
    "written",
    [
        "<sup>2</sup>5.00",
        "250<sup>2</sup>",
        "<s>99.00</s> 5.00",
        "<del>5.00</del>",
        "5.00<sub>1</sub>",
        "$5.00^{2}$",
        "~~5.00~~",
    ],
)
def test_a_cell_with_raised_or_struck_text_is_never_judged(written: str) -> None:
    report = sound(
        [
            OPENING,
            day(1, "Grocer", "10.00", "90.00"),
            day(2, "Water", "20.00", "70.00"),
            day(3, "Rent", written, "65.00"),
            day(4, "Gym", "10.00", "55.00"),
            day(5, "Shop", "5.00", "50.00"),
        ]
    )

    assert Why.AMOUNT_UNREAD in whys(report)


@pytest.mark.parametrize(
    "label", ["Corrected balance", "Balance adjustment", "New balance", "Note"]
)
def test_a_balance_with_no_amount_is_not_marked_across(label: str) -> None:
    report = sound(
        [
            OPENING,
            day(1, "Grocer", "10.00", "90.00"),
            day(2, "Water", "20.00", "70.00"),
            day(3, label, "", "85.00"),
            day(4, "Rent", "5.00", "80.00"),
            day(5, "Gym", "10.00", "70.00"),
            day(6, "Shop", "5.00", "65.00"),
        ]
    )

    assert answers(report).count(Answer.HOLDS) == 5


@pytest.mark.parametrize("balance", ["", "70.00"])
def test_a_pending_row_between_booked_lines_marks_nothing(balance: str) -> None:
    sound(
        [
            OPENING,
            day(1, "Grocer", "10.00", "90.00"),
            day(2, "Water", "20.00", "70.00"),
            day(3, "Pending: Hotel", "15.00", balance),
            day(4, "Rent", "5.00", "65.00"),
            day(5, "Gym", "1.00", "64.00"),
            day(6, "Shop", "1.00", "63.00"),
            day(7, "Shop", "4.00", "59.00"),
        ]
    )


@pytest.mark.parametrize(
    "between",
    [
        HEADINGS,
        ["", "Savings account", "", "", ""],
        ['<td colspan="5">Account number 55667788'],
        ['<td colspan="5">Everyday saver, second section'],
        ["", "EUR account", "", "", ""],
    ],
    ids=["headings_again", "account_row", "number_row", "spanning", "currency"],
)
def test_two_accounts_in_one_table_are_not_marked_at_the_join(
    between: list[str],
) -> None:
    report = sound(
        [
            OPENING,
            day(1, "a", "10.00", "90.00"),
            day(2, "b", "10.00", "80.00"),
            day(3, "c", "10.00", "70.00"),
            between,
            day(4, "d", "12.00", "38.00"),
            day(5, "e", "1.00", "37.00"),
            day(6, "f", "1.00", "36.00"),
            day(7, "g", "1.00", "35.00"),
        ]
    )

    assert Why.SECTION in whys(report)


def lines_of(count: int) -> list[list[str]]:
    return [
        day(n, f"Shop {n}", f"{n}.00", f"{5000 - n * (n + 1) // 2}.00")
        for n in range(1, count + 1)
    ]


def test_two_lines_in_another_order_are_not_marked() -> None:
    rows = lines_of(40)
    rows[8], rows[9] = rows[9], rows[8]

    report = sound([["", "Opening balance", "", "", "5000.00"], *rows])

    assert Why.CLUSTER in whys(report)


def test_several_breaks_close_together_mark_none_and_are_said_once() -> None:
    rows = lines_of(30)
    for at in (10, 12, 13):
        rows[at][2] = "999.00"

    report = sound([["", "Opening balance", "", "", "5000.00"], *rows])

    said = [line for line in summary_lines(report) if "close together" in line]
    assert len(said) == 1


def test_a_lone_fault_among_lines_that_follow_is_marked() -> None:
    rows = lines_of(30)
    rows[10][2] = "999.00"

    report = check(table([HEADINGS, ["", "Opening balance", "", "", "5000.00"], *rows]))

    assert [finding.rows for finding in report.findings] == [(13,)]


def test_a_row_printed_twice_is_a_note_and_no_mark() -> None:
    rows = list(LINES)
    rows.insert(4, LINES[3])

    report = check(*british(rows))

    assert report.findings == ()
    [note] = report.notes
    assert note.kind is NoteKind.REPEATED_ROW
    assert note.rows == (6,)
    assert note.message == (
        "Row 6 may be printed twice: the balances follow without it."
    )


def test_a_row_that_may_not_be_counted_is_not_marked() -> None:
    report = sound(
        [
            OPENING,
            day(1, "a", "10.00", "90.00"),
            day(2, "b", "20.00", "70.00"),
            day(3, "c", "5.00", "70.00"),
            day(4, "d", "5.00", "65.00"),
            day(5, "e", "5.00", "60.00"),
            *TAIL[1:],
        ][:6]
    )

    assert Why.LEFT_OUT in whys(report)


def test_a_correction_row_is_not_marked() -> None:
    report = sound(
        [
            OPENING,
            day(1, "a", "10.00", "90.00"),
            day(2, "b", "20.00", "70.00"),
            day(3, "Correction of 02 Mar", "5.00", "80.00"),
            day(4, "d", "5.00", "75.00"),
            day(5, "e", "5.00", "70.00"),
        ]
    )

    assert Why.CORRECTION in whys(report)


def test_a_pending_heading_does_not_drop_the_booked_table() -> None:
    booked = table([HEADINGS, OPENING, day(1, "a", "10.00", "90.00"), *[]])
    report = check(
        ("section_heading", "Pending transactions", 1),
        table([["Date", "Details", "Amount"], ["09 Mar", "Hotel", "15.00"]]),
        booked,
    )

    assert report.statement
    assert report.lines == 1
    assert "a table of pending transactions on page 1" in report.not_looked_at


def test_a_table_that_was_not_read_is_named_when_nothing_is_judged() -> None:
    report = check(table([["a", "b"]] * 3_000))

    assert not report.statement
    assert "tables that were not read: 1" in summary_lines(report)


def test_a_last_balance_that_is_worked_out_is_not_called_printed() -> None:
    rows = [*LINES, ["29 Mar", "Card (pending)", "7.00", "", ""]]

    agreeing = check(*british(rows, closing="1,687.10"))
    differing = check(*british(rows, closing="1,000.00"))

    assert agreeing.notes == ()
    assert agreeing.accounts[0].closing == "1687.10"
    [note] = differing.notes
    assert note.message.startswith(
        "The last printed balance is 1,687.10 and the rows after it give 1,680.10;"
    )


def test_figures_are_written_with_the_mark_of_the_document() -> None:
    rows = [
        ["", "Alter Kontostand", "", "", "2.480,15"],
        ["01.03.", "Miete", "318,40", "", "2.161,75"],
        ["02.03.", "Miete", "0,75", "", "2.161,00"],
        ["03.03.", "Miete", "1,00", "", "2.160,00"],
        ["04.03.", "Miete", "1,00", "", "2.158,00"],
        ["05.03.", "Miete", "1,00", "", "2.157,00"],
    ]
    head = ["Datum", "Verwendungszweck", "Soll", "Haben", "Saldo"]

    [finding] = check(table([head, *rows])).findings

    assert "2.160,00" in finding.message
    assert "2.159,00" in finding.message
    assert finding.expected == "2159.00"


def test_one_line_is_said_as_one_line() -> None:
    said = summary_lines(
        check(table([HEADINGS, OPENING, day(1, "a", "1.00", "99.00")]))
    )

    assert said[0].startswith("statement: 1 line, ")


def test_amounts_that_follow_the_other_way_round_are_not_marked() -> None:
    rows = lines_of(20)
    rows[8][2], rows[9][2] = rows[9][2], rows[8][2]

    report = sound([["", "Opening balance", "", "", "5000.00"], *rows])

    assert Why.ORDER in whys(report)


@pytest.mark.parametrize(
    ("between", "why"),
    [
        (day(3, "Brought back", "", "42.00"), Why.BALANCE_ONLY),
        (day(3, "Pending: Hotel", "15.00", ""), Why.PENDING),
    ],
)
def test_a_break_across_such_a_row_is_not_marked(between: list[str], why: Why) -> None:
    report = sound(
        [
            OPENING,
            day(1, "a", "10.00", "90.00"),
            day(2, "b", "20.00", "70.00"),
            between,
            day(4, "d", "5.00", "58.00"),
            day(5, "e", "1.00", "57.00"),
            day(6, "f", "1.00", "56.00"),
            day(7, "g", "1.00", "55.00"),
        ]
    )

    assert why in whys(report)


def test_a_row_of_totals_between_lines_is_not_counted_as_a_line() -> None:
    rows = [
        OPENING,
        day(1, "a", "10.00", "90.00"),
        day(2, "b", "20.00", "70.00"),
        ["", "Total so far", "30.00", "", ""],
        day(3, "c", "5.00", "65.00"),
    ]

    said = summary_lines(check(table([HEADINGS, *rows])))

    assert said[0].startswith("statement: 3 lines, ")
