"""The lines of a statement: when one is marked, and when nothing is said."""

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
from statement_support import HEADINGS, Block, check, table, text

BROUGHT = ["", "Brought forward", "", "", "1,000.00"]


def day(number: int, what: str, out: str, balance: str, into: str = "") -> list[str]:
    return [f"{number:02d} Mar", what, out, into, balance]


def lines(count: int = 12, start: int = 1000) -> list[list[str]]:
    """Sound lines, each of its own amount, from ``start``."""
    return [
        day(n, f"Shop {n}", f"{n}.00", f"{start - n * (n + 1) // 2:,}.00")
        for n in range(1, count + 1)
    ]


def statement(rows: list[list[str]], *more: Block) -> StatementReport:
    return check(table([HEADINGS, BROUGHT, *rows]), *more)


def whys(report: StatementReport) -> list[Why]:
    return [made.why for made in report.checks if made.why]


def marked(report: StatementReport) -> list[tuple[int, ...]]:
    return [finding.rows for finding in report.findings]


def followed(report: StatementReport) -> int:
    return sum(made.answer is Answer.HOLDS for made in report.checks)


def with_cell(
    rows: list[list[str]], at: int, column: int, value: str
) -> list[list[str]]:
    changed = [list(row) for row in rows]
    changed[at][column] = value
    return changed


def test_every_line_but_the_first_follows_and_nothing_is_marked() -> None:
    report = statement(lines())

    assert (report.statement, report.lines, followed(report)) == (True, 12, 11)
    assert whys(report) == [Why.NO_LINE_BEFORE]
    assert (report.findings, report.notes) == ((), ())


# Row 1 is the headings and row 2 the balance brought forward.
@pytest.mark.parametrize(
    ("column", "value", "fits", "said"),
    [
        (2, "8.00", Fits.WRONG_DIGIT, "moves by 6.00 and the amount read is 8.00"),
        (2, "51.00", None, "The difference is 45.00; what causes it is not clear"),
    ],
)
def test_a_wrong_amount_between_lines_that_follow_is_marked(
    column: int, value: str, fits: Fits | None, said: str
) -> None:
    [finding] = statement(with_cell(lines(), 5, column, value)).findings

    assert (finding.rows, finding.columns, finding.fits) == ((8,), (3, 5), fits)
    assert (finding.found, finding.page) == ("979.00", 1)
    assert said in finding.message


def test_an_amount_in_the_wrong_column_is_marked_as_that() -> None:
    rows = lines()
    rows[2][2:5] = ["", "3.00", "1,000.00"]
    for row in rows[3:]:
        row[4] = f"{float(row[4].replace(',', '')) + 6:,.2f}"
    rows[7][2:4] = ["", rows[7][2]]

    [finding] = statement(rows).findings

    assert (finding.rows, finding.fits) == ((10,), Fits.SIGN_OR_COLUMN)


@pytest.mark.parametrize(
    ("balance", "fits"),
    [
        ("919.00", Fits.WRONG_DIGIT),
        ("-979.00", Fits.SIGN_OR_COLUMN),
        ("500.00", None),
    ],
)
def test_a_wrong_balance_is_one_finding_at_its_row(
    balance: str, fits: Fits | None
) -> None:
    [finding] = statement(with_cell(lines(), 5, 4, balance)).findings

    assert (finding.rows, finding.expected, finding.fits) == ((8,), "979.00", fits)
    assert "The line after it follows from 979.00." in finding.message


def test_a_lost_line_is_marked_at_the_line_after_it() -> None:
    rows = lines()
    del rows[5]

    assert marked(statement(rows)) == [(8,)]


@pytest.mark.parametrize("at", [1, 2, 10, 11])
def test_a_break_without_two_lines_that_follow_on_each_side_is_not_marked(
    at: int,
) -> None:
    report = statement(with_cell(lines(), at, 2, "99.00"))

    assert report.findings == ()
    assert Why.AROUND in whys(report)


def broken_after(between: list[str]) -> list[list[str]]:
    """Lines, ``between``, and lines that start from another balance."""
    later = [day(n, f"Later {n}", "1.00", f"{5000 - n}.00") for n in range(13, 19)]
    return [*lines(6), between, *later]


@pytest.mark.parametrize(
    "between",
    [
        ["", "Card ending 9921", "", "", ""],
        ['<td colspan="5">Holiday pot'],
        ["", "", "", "", ""],
        ["", "Total Fitness Club", "40.00", "", "939.00"],
        ["07 Mar 08 Mar", "Books Refund", "40.00", "85.00", "939.00"],
        day(7, "Grocer", "3O.OO", "949.00"),
        ["", "Corrected balance", "", "", "5,000.00"],
        day(7, "Pending: Hotel", "15.00", ""),
    ],
    ids=[
        "a_heading",
        "a_spanning_heading",
        "a_blank_row",
        "an_undated_total",
        "two_rows_merged",
        "an_unreadable_row",
        "a_balance_alone",
        "a_row_with_no_balance",
    ],
)
def test_nothing_is_joined_across_a_row_that_is_not_a_line(
    between: list[str],
) -> None:
    report = statement(broken_after(between))

    assert report.findings == ()
    assert followed(report) == 10


def test_a_date_printed_once_a_day_is_not_asked_of_every_line() -> None:
    rows = lines()
    for row in rows[1::2]:
        row[0] = ""
    rows[5][1] = "Total Fitness Club"

    report = statement(rows)

    assert (followed(report), report.findings) == (11, ())


def test_newest_first_is_read_from_the_balances() -> None:
    newest = with_cell(lines(), 5, 2, "8.00")[::-1]

    [finding] = statement(newest).findings

    assert (finding.rows, finding.found) == ((9,), "979.00")


def test_lines_whose_balances_do_not_tell_their_order_are_not_judged() -> None:
    report = statement(
        [day(1, "a", "", "110.00", "10.00"), day(2, "b", "10.00", "100.00")]
    )

    assert whys(report) == [Why.DIRECTION] * 2


def test_money_in_and_out_exchanged_is_not_called_following() -> None:
    rows = [
        ["Date", "Details", "Debit", "Credit", "Balance"],
        day(1, "Fuel", "10.00", "990.00"),
        day(2, "Cafe", "20.00", "970.00"),
        day(3, "Grocer", "", "940.00", "30.00"),
        day(4, "Books", "40.00", "900.00"),
    ]

    report = check(table(rows))

    assert whys(report) == [Why.EXCHANGED] * 4


def test_a_card_whose_balance_is_what_is_owed() -> None:
    rows = [["Date", "Details", "Debit", "Credit", "Balance"]]
    owed = 0
    for n in range(1, 9):
        owed += n
        rows.append(day(n, "Shop", f"{n}.00", f"{owed}.00"))
    rows[5][2] = "15.00"

    [finding] = check(table(rows)).findings

    assert "10.00 plus 15.00 is 25.00, but 15.00 is stated" in finding.message


def test_a_difference_of_one_in_the_last_place_is_rounding() -> None:
    report = statement(with_cell(lines(), 5, 2, "6.01"))

    assert (report.findings, report.notes) == ((), ())
    assert Why.ROUNDING in whys(report)


def test_a_row_printed_twice_is_a_note_and_no_mark() -> None:
    rows = lines()
    rows.insert(6, list(rows[5]))

    report = statement(rows)

    assert report.findings == ()
    [note] = report.notes
    assert (note.kind, note.rows) == (NoteKind.REPEATED_ROW, (9,))
    assert note.message.startswith("Row 9 may be printed twice:")
    assert followed(report) == 11


def test_a_row_that_does_not_move_the_balance_is_passed_over() -> None:
    rows = lines()
    rows.insert(6, day(6, "Memo", "6.00", "979.00"))

    report = statement(rows)

    assert (report.findings, report.notes) == ((), ())
    assert whys(report) == [Why.NO_LINE_BEFORE, Why.NOT_MOVED]


@pytest.mark.parametrize(
    "written",
    [
        "<sup>2</sup>6.00",
        "6<sup>2</sup>",
        "<s>99.00</s> 6.00",
        "<del>6.00</del>",
        "6.00<sub>1</sub>",
        "$6.00^{2}$",
        "~~6.00~~",
    ],
)
def test_a_cell_with_raised_or_struck_text_is_not_read(written: str) -> None:
    report = statement(with_cell(lines(), 5, 2, written))

    assert report.findings == ()
    assert Why.AMOUNT_UNREAD in whys(report)


def test_a_figure_finer_than_the_money_beside_it_is_not_read() -> None:
    report = statement(with_cell(lines(), 5, 2, "6.002"))

    assert report.findings == ()
    assert Why.AMOUNT_UNREAD in whys(report)


@pytest.mark.parametrize(
    ("column", "value", "why"),
    [
        (4, "", Why.NO_BALANCE),
        (3, "7.00", Why.SEVERAL_AMOUNTS),
        (0, "", Why.NO_DATE),
        (4, "n/a 1", Why.AMOUNT_UNREAD),
    ],
)
def test_a_line_not_read_in_full_says_why(column: int, value: str, why: Why) -> None:
    report = statement(with_cell(lines(), 5, column, value))

    assert report.findings == ()
    assert why in whys(report)


def test_a_mark_that_is_missing_leaves_its_line_out() -> None:
    rows = [[*row[:4], f"{row[4]} CR"] for row in lines()]
    rows[5][4] = rows[5][4].removesuffix(" CR")

    report = statement(rows)

    assert report.findings == ()
    assert Why.NO_MARK in whys(report)


def test_each_lone_break_of_a_table_is_marked() -> None:
    rows = lines(20)
    for at in (4, 14):
        rows[at][2] = "99.00"

    assert marked(statement(rows)) == [(7,), (17,)]


def test_breaks_close_together_mark_nothing() -> None:
    rows = lines(20)
    for at in (8, 10):
        rows[at][2] = "99.00"

    assert statement(rows).findings == ()


def test_the_summary_says_what_was_checked() -> None:
    said = summary_lines(statement(with_cell(lines(), 5, 2, "8.00")))

    assert said[0].startswith("page 1, table p1-1, row 8: The balance does not add up:")
    assert said[1] == (
        "statement: 12 lines, each against the line before it: 10 follow, 1 does not, "
        "1 could not be judged"
    )
    assert said[2] == (
        "could not be judged: page 1, row 3: the row before it is not a line read "
        "in full"
    )
    assert said[-1].endswith("This is not accounting advice.")


def test_one_line_is_said_as_one_line() -> None:
    said = summary_lines(statement([day(1, "a", "1.00", "999.00")]))

    assert said[0].startswith("statement: 1 line, ")


def test_a_long_summary_says_how_many_more_could_not_be_judged() -> None:
    pages = [table([HEADINGS, *lines(2)], page=page) for page in range(1, 6)]

    assert "could not be judged: 2 more, named in the report" in summary_lines(
        check(*pages)
    )


@pytest.mark.parametrize(
    "written",
    [
        [text("Invoice 7\nTotal: 10.00")],
        [table([["Qty", "Price"], ["1", "2.00"]])],
        [table([["Date", "Balance"], ["01 Mar", "1.00"], ["02 Mar", "2.00"]])],
        [table([["a", "b"]] * 3_000)],
    ],
    ids=["text", "a_price_list", "daily_balances", "too_long_a_table"],
)
def test_what_is_no_statement_is_not_judged(written: list[Block]) -> None:
    report = check(*written)

    assert not report.statement
    assert summary_lines(report)[0].startswith("not judged as a statement:")


def test_a_table_that_was_not_read_is_named() -> None:
    report = check(table([["a", "b"]] * 3_000))

    assert "tables that were not read: 1" in summary_lines(report)


def test_amounts_whose_decimal_mark_nothing_shows_are_not_judged() -> None:
    rows = [
        ["01 Mar", "a", "1,000", "", "5,000"],
        ["02 Mar", "b", "1,000", "", "4,000"],
    ]

    report = check(table([HEADINGS, *rows]))

    assert "parts thousands or decimals" in report.reason


@pytest.mark.parametrize(
    "written", ["**6.00**", "1234567890123456789.00", "1.234.567", "9" * 50]
)
def test_amounts_of_odd_shapes_raise_nothing(written: str) -> None:
    report = statement(with_cell(lines(), 5, 2, written))

    assert report.reason != "it could not be checked"


def test_a_hostile_document_takes_a_bounded_time() -> None:
    wide = ["Date", "Out", "In", "Out", "In", "Balance"]
    rows = [["01 Mar", "1.00", "", "", "", "2.00"]] * 1_900

    started = time.perf_counter()
    report = check(*[table([wide, *rows]) for _ in range(10)])

    assert report.statement
    assert time.perf_counter() - started < 30


def test_a_document_of_too_many_rows_is_not_judged() -> None:
    report = check(*[table([HEADINGS, *lines(1_900, 9_999_999)]) for _ in range(12)])

    assert report.reason == "the document is too large to be judged"


def test_an_error_inside_is_not_raised(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(_: object) -> None:
        raise ZeroDivisionError

    monkeypatch.setattr("slm_ocr.pipeline.financial.statement_check.reading_of", fail)

    assert statement(lines()).reason == "it could not be checked"


def test_one_column_of_debits_and_credits() -> None:
    rows = [["Date", "Details", "Debit/Credit", "Balance"]]
    rows += [
        [f"0{n} Mar", "a", f"-{n}.00", f"{100 - n * (n + 1) // 2}.00"]
        for n in range(1, 6)
    ]

    assert followed(check(table(rows))) == 4


def test_a_last_column_with_few_figures_is_no_balance() -> None:
    rows = [["a", "b", "c", "d"], ["01 Mar", "x", "10.00", ""]]
    rows += [["02 Mar", "y", "10.00", ""], ["03 Mar", "z", "10.00", "1.00"]]

    assert not check(table(rows)).statement


def one_amount(rows: int, *, out: str = "") -> Block:
    """Lines of one column of amounts, all but the sixth taking money out."""
    body = [["Date", "Details", "Amount", "Balance"]]
    balance = 1000
    for n in range(1, rows + 1):
        balance += n if n == 6 else -n
        body.append([f"{n:02d} Mar", "a", f"{out}{n}.00", f"{balance:,}.00"])
    return table(body)


def test_an_amount_whose_side_nothing_says_is_not_marked() -> None:
    report = check(one_amount(12))

    assert report.findings == ()
    assert Why.NO_SIDE in whys(report)


def test_a_lost_sign_is_marked_where_other_amounts_are_signed() -> None:
    [finding] = check(one_amount(12, out="-")).findings

    assert (finding.rows, finding.fits) == ((7,), Fits.SIGN_OR_COLUMN)


def test_long_text_full_of_labels_takes_a_bounded_time() -> None:
    words = ("Closing balance " + "1 " * 90 + "\n") * 20_000

    started = time.perf_counter()
    report = statement(lines(), text(words))

    assert report.reason == "the document is too large to be judged"
    assert time.perf_counter() - started < 10


def test_thousands_parted_in_some_cells_only_are_the_same_amounts() -> None:
    # A recogniser may drop the comma from one figure and keep it in the next.
    rows = [
        ["", "Brought forward", "", "", "4218.36"],
        day(1, "a", "1200.00", "3,018.36"),
        day(2, "b", "", "5018.36", "2,000.00"),
        day(3, "c", "18.36", "5,000.00"),
        day(4, "d", "", "6,000.00", "1000.00"),
        day(5, "e", "1,000.00", "5000.00"),
    ]

    report = check(table([HEADINGS, *rows]))

    assert followed(report) == 4
    assert whys(report) == [Why.NO_LINE_BEFORE]
