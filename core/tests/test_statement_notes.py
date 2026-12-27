"""Opening and closing balances stated apart: compared, never marked."""

import pytest

from slm_ocr.pipeline.financial import (
    NoteKind,
    StatementReport,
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


def lines(*rows: list[str]) -> Block:
    return table([HEADINGS, *LINES, *rows])


def test_a_closing_balance_that_agrees_is_said_to() -> None:
    report = check(*british())

    assert (report.agreed, report.notes) == ((NoteKind.CLOSING_BALANCE,), ())
    assert "compared, and agreeing: closing balance" in summary_lines(report)


def test_a_closing_balance_that_differs_is_a_note_and_no_finding() -> None:
    report = check(*british(closing="1,777.10"))

    assert report.findings == ()
    [note] = report.notes
    assert (note.kind, note.stated, note.lines_give) == (
        NoteKind.CLOSING_BALANCE,
        "1777.10",
        "1687.10",
    )
    assert note.message == (
        "By the last line, they end at 1,687.10; 'Closing balance' on page 1 says "
        "1,777.10. They may belong to different things: compare them."
    )


@pytest.mark.parametrize(
    "written",
    [
        [text("Opening balance: 2,408.15")],
        [table([["Opening balance", "2,408.15"]])],
        [table([["Opening balance"], ["2,408.15"]])],
        [text("Opening balance\n2,408.15")],
    ],
    ids=["text", "box_beside", "box_under", "line_under"],
)
def test_an_opening_balance_that_differs_is_a_note(written: list[Block]) -> None:
    [note] = check(lines(), *written).notes

    assert (note.kind, note.lines_give) == (NoteKind.OPENING_BALANCE, "2480.15")


def test_the_rows_of_the_table_are_compared_too() -> None:
    rows = [list(row) for row in LINES]
    rows[0] = ["", "Opening balance", "", "", "2,408.15"]

    report = check(table([HEADINGS, *rows, ["", "Closing balance", "", "", "9.99"]]))

    assert [note.kind for note in report.notes] == [
        NoteKind.CLOSING_BALANCE,
        NoteKind.OPENING_BALANCE,
    ]


def test_one_figure_that_agrees_is_enough() -> None:
    report = check(*british(), text("Closing balance: 500.00"))

    assert (report.agreed, report.notes) == ((NoteKind.CLOSING_BALANCE,), ())


@pytest.mark.parametrize(
    "blocks",
    [
        [lines(), lines()],
        [lines(["", "Card (pending)", "7.00", "", ""])],
        [lines(["29 Mar", "a", "n/a 1", "", "1.00"])],
    ],
    ids=["two_tables", "a_row_left_over", "a_line_not_read"],
)
def test_nothing_is_compared_where_the_table_is_not_clean(
    blocks: list[Block],
) -> None:
    report = check(*blocks, text("Closing balance: 1.00"))

    assert (report.agreed, report.notes) == ((), ())
    assert "the closing balance on page 1" in report.not_looked_at


@pytest.mark.parametrize(
    "written",
    [
        [text("Closing balance: 1,777.102")],
        [text("The closing balance was told to you")],
        [text("Closing balance\nsee overleaf")],
        [table([["Closing balance", "soon"]])],
        [text("Closing balance: 1234567890123456789.00")],
    ],
)
def test_what_states_no_figure_gives_no_note(written: list[Block]) -> None:
    assert check(lines(), *written).notes == ()


def test_figures_are_written_with_the_mark_of_the_document() -> None:
    head = ["Datum", "Verwendungszweck", "Soll", "Haben", "Saldo"]
    rows = [
        ["01.03.", "Miete", "318,40", "", "2.161,75"],
        ["02.03.", "Miete", "0,75", "", "2.161,00"],
    ]

    [note] = check(table([head, *rows]), text("neuer Saldo: 9,00")).notes

    assert "2.161,00" in note.message
    assert note.lines_give == "2161.00"


def test_marked_balances() -> None:
    head = ["Date", "Details", "Amount", "Balance"]
    rows = [["01 Mar", "a", "1.00", "9.00 CR"], ["02 Mar", "b", "-2.00", "7.00 CR"]]

    report = check(
        table([head, ["", "Opening balance", "", "8.00 CR"], *rows]),
        text("Closing balance: 8.00 DR"),
    )

    assert report.agreed == (NoteKind.OPENING_BALANCE,)
    assert [note.kind for note in report.notes] == [NoteKind.CLOSING_BALANCE]


def test_a_table_without_balances_is_named_and_not_judged() -> None:
    report = check(
        lines(),
        table(
            [
                ["Date", "Payee", "Amount"],
                ["06 May", "a", "3.00"],
                ["07 May", "b", "1.00"],
            ]
        ),
    )

    assert "a table of amounts with no balance on page 1" in report.not_looked_at


def test_a_failed_element_is_not_read() -> None:
    made = result(*british())
    failed = made.elements[0].model_copy(update={"status": "failed", "text": None})
    other = made.model_copy(update={"elements": (failed, *made.elements[1:])})

    assert len(content_of(other)) == len(content_of(made)) - 1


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
    report: StatementReport = check(lines(), *blocks)

    assert report.reason == "the document is too large to be judged"


@pytest.mark.parametrize(
    "written",
    [
        [text("Closing balance: 1.00 " + "and more words " * 20)],
        [table([["Closing balance " + "of the account " * 20, "1.00"]])],
    ],
    ids=["text", "table"],
)
def test_long_prose_is_no_label(written: list[Block]) -> None:
    assert check(lines(), *written).notes == ()


def test_the_summary_says_what_was_not_looked_at() -> None:
    said = summary_lines(check(lines(), lines(), text("Closing balance: 1.00")))

    assert "not looked at: the closing balance on page 1" in said
