"""Notes: what stands outside the lines is only ever compared, and said as a
neutral sentence that is no fault."""

import pytest

from slm_ocr.pipeline.financial import (
    NoteKind,
    StatementReport,
    Why,
    content_of,
    summary_lines,
)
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


def heading(words: str) -> Block:
    return ("section_heading", words, 1)


def lines() -> Block:
    return table([HEADINGS, *LINES])


def test_figures_outside_that_agree_are_said_to_have_been_compared() -> None:
    report = check(
        text("Statement of account"),
        table([["Total paid in", "2,266.60"], ["Total paid out", "3,059.65"]]),
        lines(),
        text("Closing balance: 1,687.10"),
    )

    assert (report.findings, report.notes) == ((), ())
    assert set(report.agreed) == {
        NoteKind.CLOSING_BALANCE,
        NoteKind.TOTAL_IN,
        NoteKind.TOTAL_OUT,
    }
    assert any(
        line.startswith("compared, and agreeing:") for line in summary_lines(report)
    )


def test_a_closing_balance_printed_apart_that_differs_is_a_note() -> None:
    report = check(lines(), text("Closing balance: 1,777.10", page=3))

    assert report.findings == ()
    [note] = report.notes
    assert note.kind is NoteKind.CLOSING_BALANCE
    assert (note.stated, note.lines_give, note.page) == ("1777.10", "1687.10", 3)
    assert note.message == (
        "The last balance of the lines is 1687.10; 'Closing balance' on page 3 "
        "says 1777.10. They may belong to different things: compare them."
    )
    said = summary_lines(report)
    assert said[0].startswith("note: page 3")
    assert "8 follow, 0 do not" in said[1]


def test_totals_that_differ_are_notes_with_both_figures() -> None:
    report = check(
        lines(),
        text("Total paid in: 2,260.60\nTotal paid out: 3,059.65"),
    )

    [note] = report.notes
    assert note.kind is NoteKind.TOTAL_IN
    assert (note.stated, note.lines_give) == ("2260.60", "2266.60")


def test_a_row_of_totals_in_the_table_is_compared_with_its_column() -> None:
    sound = check(table([HEADINGS, *LINES, ["", "Totals", "3,059.65", "2,266.60", ""]]))
    faulty = check(
        table([HEADINGS, *LINES, ["", "Totals", "3,000.00", "2,266.60", ""]])
    )

    assert sound.notes == ()
    [note] = faulty.notes
    assert (note.kind, note.rows, note.columns) == (NoteKind.TOTAL_OUT, (11,), (3,))
    assert faulty.findings == ()


def test_monthly_totals_are_each_compared_with_their_month() -> None:
    report = check(
        table(
            [
                HEADINGS,
                ["01 Jan", "Opening balance", "", "", "100.00"],
                ["02 Jan", "a", "10.00", "", "90.00"],
                ["03 Jan", "b", "10.00", "", "80.00"],
                ["", "Total for January", "20.00", "", ""],
                ["02 Feb", "c", "5.00", "", "75.00"],
                ["03 Feb", "d", "5.00", "", "70.00"],
                ["", "Total for February", "10.00", "", ""],
            ]
        )
    )

    assert (report.findings, report.notes) == ((), ())


def test_a_page_that_does_not_start_where_the_last_ended_is_a_note() -> None:
    def page(number: int, opening: str, first: str, second: str) -> Block:
        return table(
            [
                HEADINGS,
                ["01 Mar", "Brought forward", "", "", opening],
                ["02 Mar", "a", "10.00", "", first],
                ["03 Mar", "b", "10.00", "", second],
            ],
            page=number,
        )

    joined = check(
        page(1, "100.00", "90.00", "80.00"), page(2, "80.00", "70.00", "60.00")
    )
    parted = check(
        page(1, "100.00", "90.00", "80.00"), page(2, "50.00", "40.00", "30.00")
    )

    assert (joined.findings, joined.notes, len(joined.accounts)) == ((), (), 1)
    assert parted.findings == ()
    [note] = parted.notes
    assert note.kind is NoteKind.PAGE_CARRY
    assert (note.lines_give, note.stated) == ("80.00", "50.00")


OTHER_THINGS = [
    "Your savings account",
    "Saver account",
    "Your credit card",
    "Credit card summary",
    "Fixed term deposit",
    "Interest earned",
    "Fees and charges",
    "Your deposits",
    "Your Saver",
    "Your rewards",
    "Your loan",
    "Your ISA",
]


@pytest.mark.parametrize("name", OTHER_THINGS)
def test_a_figure_of_something_else_gives_no_note(name: str) -> None:
    report = check(
        ("title", "Quillon Bank current account", 1),
        lines(),
        heading(name),
        text("Previous balance: 300.00\nClosing balance: 8,400.00"),
    )

    assert (report.findings, report.notes) == ((), ())
    assert report.not_looked_at


@pytest.mark.parametrize(
    "written",
    [
        "Balance on 9 June 2026: 1,700.00",
        "Statement balance: 1,777.10",
        "Current balance: 1,777.10",
        "Total due: 1,777.10",
    ],
)
def test_words_that_do_not_say_which_balance_give_no_note(written: str) -> None:
    report = check(lines(), text(written))

    assert (report.findings, report.notes) == ((), ())


def test_with_two_account_numbers_nothing_apart_is_compared() -> None:
    report = check(
        text("Account number 11112222"),
        lines(),
        text("Account number 33334444\nClosing balance: 49.00"),
    )

    assert (report.findings, report.notes) == ((), ())
    assert report.not_looked_at


def test_with_two_runs_of_tables_nothing_apart_is_compared() -> None:
    report = check(
        lines(),
        heading("Second"),
        table(
            [
                HEADINGS,
                ["01 Mar", "Opening balance", "", "", "50.00"],
                ["02 Mar", "a", "1.00", "", "49.00"],
                ["03 Mar", "b", "1.00", "", "48.00"],
            ]
        ),
        text("Closing balance: 1,687.10"),
    )

    assert (report.findings, report.notes, len(report.accounts)) == ((), (), 2)


def test_a_table_that_was_not_read_does_not_lose_a_closing_balance() -> None:
    report = check(
        lines(),
        table(
            [
                ["Date", "Payee", "Amount"],
                ["06 May", "Water", "38.40"],
                ["07 May", "Gas", "1.00"],
            ]
        ),
        text("Closing balance: 2,200.00"),
    )

    assert report.findings == ()
    assert [note.kind for note in report.notes] == [NoteKind.CLOSING_BALANCE]


def card(new_balance: str) -> Block:
    """A card statement that has its balances among its rows."""
    return table(
        [
            ["Date", "Details", "Amount"],
            ["", "Previous balance", "100.00"],
            ["02 Mar", "Payment", "50.00 CR"],
            ["03 Mar", "Shop", "20.00"],
            ["", "New balance", new_balance],
        ]
    )


def test_one_table_with_its_opening_and_closing_balance_is_compared() -> None:
    sound = check(card("70.00"))
    faulty = check(card("75.00"))

    assert sound.statement
    assert (sound.notes, sound.agreed) == ((), (NoteKind.CLOSING_BALANCE,))
    assert faulty.findings == ()
    [note] = faulty.notes
    assert (note.kind, note.stated, note.lines_give) == (
        NoteKind.CLOSING_BALANCE,
        "75.00",
        "70.00",
    )


def test_balances_apart_from_lines_without_balances_are_not_judged() -> None:
    report = check(
        table([["Previous balance", "100.00"], ["New balance", "75.00"]]),
        table(
            [
                ["Date", "Details", "Amount"],
                ["02 Mar", "a", "1.00"],
                ["03 Mar", "b", "2.00"],
            ]
        ),
    )

    assert not report.statement
    assert "with a running balance" in report.reason


def test_a_note_is_not_counted_as_a_fault() -> None:
    report: StatementReport = check(*british(closing="1,777.10"))

    assert report.findings == ()
    assert len(report.notes) == 1


@pytest.mark.parametrize(
    "written",
    [
        [text("Closing balance:\n1,687.10")],
        [
            text(
                "Statement\nClosing balance: 1,687.10 and more words here\n" + "x" * 300
            )
        ],
        [table([["Closing balance", "Opening balance"], ["1,687.10", "2,480.15"]])],
        [table([["Closing balance"], ["1,687.10"]])],
    ],
    ids=["line_under_the_label", "long_line", "side_by_side", "under_the_label"],
)
def test_a_figure_is_read_where_it_stands_by_its_label(written: list[Block]) -> None:
    report = check(lines(), *written)

    assert NoteKind.CLOSING_BALANCE in report.agreed


@pytest.mark.parametrize(
    "written",
    [
        [text("Closing balance: 1,777.102")],
        [table([["Statement balance", "1,777.10"]])],
        [table([["Closing balance", "Total paid in", "1,777.10"]])],
    ],
    ids=["finer_than_cents", "vague_in_a_box", "of_the_other_label"],
)
def test_what_is_no_closing_figure_gives_no_note(written: list[Block]) -> None:
    report = check(lines(), *written)

    assert [
        note.kind for note in report.notes if note.kind is NoteKind.CLOSING_BALANCE
    ] == []


def test_a_row_of_totals_under_headings_that_are_not_known_is_compared() -> None:
    rows = [["a", "b", "c", "d", "e"], *LINES, ["", "Summe", "1.00", "2,266.60", ""]]

    [note] = check(table(rows)).notes

    assert (note.kind, note.stated) == (NoteKind.TOTAL_OUT, "1.00")


def test_a_balance_without_its_lines_around_it_is_not_compared() -> None:
    # One line, and a closing row: nothing before the line's balance to join.
    report = check(
        table(
            [
                HEADINGS,
                ["02 Mar", "a", "1.00", "", "9.00"],
                ["03 Mar", "Closing balance", "", "", "4.00"],
            ]
        )
    )

    assert (report.findings, report.notes) == ((), ())


@pytest.mark.parametrize(
    "heading_row",
    [["Date", "Details", "Sum"], ["Date", "Details", "Amount"]],
    ids=["unknown_heading", "unreadable_amount"],
)
def test_one_table_that_does_not_say_what_its_lines_come_to(
    heading_row: list[str],
) -> None:
    amount = "20.00" if heading_row[-1] == "Sum" else "2O.0"
    report = check(
        table(
            [
                [*heading_row, "Paid in"],
                ["", "Previous balance", "100.00", ""],
                ["02 Mar", "Shop", amount, ""],
                ["03 Mar", "Pay", "", "1.00"],
                ["", "New balance", "75.00", ""],
            ]
        )
    )

    assert report.notes == ()
    assert not report.statement or report.not_looked_at


def test_a_long_summary_says_how_many_more_could_not_be_judged() -> None:
    rows = [HEADINGS, ["01 Mar", "Opening balance", "", "", "1.00"]]
    rows += [["02 Mar", "a", "x1", "", "1.00"] for _ in range(5)]
    rows += [["03 Mar", "b", "", "1.00", "2.00"], ["03 Mar", "c", "", "1.00", "3.00"]]

    said = summary_lines(
        check(table(rows), table([["a note", "b"], ["1", "2"]]), ("table", "<td>", 1))
    )

    assert "could not be judged: 2 more, named in the report" in said


def test_a_card_has_no_line_checked_by_itself() -> None:
    said = summary_lines(check(card("75.00")))

    assert said[1] == (
        "statement: no line has a running balance, so no line was checked by itself"
    )


@pytest.mark.parametrize(
    "blocks",
    [
        [text("Closing balance: 1.00\n" * 3_000)],
        [table([["Closing balance", "1.00"]] * 500)] * 5,
    ],
    ids=["text", "table"],
)
def test_a_document_of_too_many_stated_figures_is_not_judged(
    blocks: list[Block],
) -> None:
    report = check(lines(), *blocks)

    assert not report.statement
    assert "too large" in report.reason


def test_a_table_under_a_heading_of_pending_lines_is_left_out() -> None:
    report = check(
        lines(),
        heading("Pending transactions"),
        table([HEADINGS, ["29 Mar", "a", "1.00", "", "5.00"]]),
    )

    assert (report.findings, report.notes, report.lines) == ((), (), 8)


def test_an_account_number_in_a_table_counts_as_one() -> None:
    report = check(
        table([["Account number 11112222"], ["x"]]),
        text("Account number 33334444"),
        lines(),
        text("Closing balance: 1.00"),
    )

    assert report.notes == ()


def test_a_failed_element_is_not_read() -> None:
    made = result(*british())
    failed = made.elements[0].model_copy(update={"status": "failed", "text": None})
    other = made.model_copy(update={"elements": (failed, *made.elements[1:])})

    assert len(content_of(other)) == len(content_of(made)) - 1


def test_a_row_of_totals_over_lines_not_all_read_is_not_compared() -> None:
    rows = [HEADINGS, *LINES[:2], ["04 Mar", "a", "n/a 1", "", "3,365.75"], *LINES[3:]]

    report = check(table([*rows, ["", "Totals", "1.00", "", ""]]))

    assert report.notes == ()
    assert "a row of totals on page 1" in report.not_looked_at


def test_a_closing_row_of_a_table_that_is_not_proven_is_not_compared() -> None:
    report = check(
        table(
            [
                HEADINGS,
                ["02 Mar", "a", "1.00", "", "9.00"],
                ["03 Mar", "b", "1.00", "", "3.00"],
                ["", "Totals", "2.00", "", ""],
                ["03 Mar", "Closing balance", "", "", "4.00"],
            ]
        )
    )

    assert (report.findings, report.notes) == ((), ())


def test_an_empty_table_under_a_label_states_nothing() -> None:
    report = check(lines(), table([["", "Closing balance"], ["", "n/a"]]))

    assert (report.notes, report.agreed) == ((), ())


def test_a_total_of_a_column_of_amounts_both_ways_is_not_compared() -> None:
    report = check(
        table(
            [
                ["Date", "Details", "Amount", "Balance"],
                ["01 Mar", "Opening balance", "", "10.00"],
                ["02 Mar", "a", "-1.00", "9.00"],
                ["03 Mar", "b", "-1.00", "8.00"],
                ["", "Totals", "-7.00", ""],
            ]
        )
    )

    assert (report.notes, report.agreed) == ((), ())


def test_a_closing_row_after_lines_that_could_not_be_read_is_not_compared() -> None:
    rows = [HEADINGS, *LINES, ["29 Mar", "a", "n/a 1", "", ""]]

    report = check(table([*rows, ["29 Mar", "Closing balance", "", "", "4.00"]]))

    assert report.notes == ()


def test_a_row_that_may_be_a_total_and_fits_neither_way_is_not_marked() -> None:
    lines_ = [*LINES[:4], ["09 Mar", "Total so far", "9.00", "", ""], *LINES[4:]]
    lines_[5] = [*lines_[5][:4], "2,100.00"]

    report = check(*british(lines_))

    assert any(made.why is Why.TOTAL_ROW for made in report.checks)


def test_the_summary_says_what_was_not_looked_at_or_read() -> None:
    said = summary_lines(
        check(
            lines(),
            table([["Date", "Payee", "Amount"], ["06 May", "Water", "38.40"]]),
            table([["Date", "x"], ["06 May", "38.40"], ["07 May", "1.00"]]),
        )
    )

    assert any(line.startswith("not looked at: a table of amounts") for line in said)
    assert "tables that were not read: 1" in said


@pytest.mark.parametrize(
    "written",
    [
        [text("Closing balance: 1234567890123456789.00")],
        [table([["Statement balance", "n/a"], ["Total due", "5.00"]])],
    ],
    ids=["too_many_digits", "vague_labels_in_a_box"],
)
def test_figures_that_cannot_be_used_give_no_note(written: list[Block]) -> None:
    assert check(lines(), *written).notes == ()


def test_a_table_with_too_many_rows_is_not_judged() -> None:
    rows = [["01 Mar", "x", "1.00", "", "1.00"]] * 1_900
    report = check(*[table([HEADINGS, *rows]) for _ in range(12)])

    assert not report.statement


def test_a_table_too_large_to_be_read_is_named() -> None:
    report = check(lines(), table([["a", "b"]] * 3_000))

    assert report.not_read == ("p1-2",)


def test_a_last_column_with_few_figures_is_no_balance() -> None:
    report = check(
        lines(),
        table(
            [
                ["a", "b", "c", "d"],
                ["01 Mar", "x", "10.00", ""],
                ["02 Mar", "y", "10.00", ""],
                ["03 Mar", "z", "10.00", "1.00"],
            ]
        ),
        table([["Total due", "1.00002"]]),
    )

    assert (report.findings, report.notes) == ((), ())
