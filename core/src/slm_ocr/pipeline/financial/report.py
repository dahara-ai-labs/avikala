"""What the statement check reports, and how it is said in words.

A **finding** is a balance of a table that does not follow from the lines of the
same table. A **note** compares a figure from anywhere else with the lines; it is
no fault, and is not counted as one.
"""

from collections import Counter
from enum import StrEnum

from pydantic import BaseModel, ConfigDict


class Answer(StrEnum):
    HOLDS = "holds"
    DOES_NOT_HOLD = "does_not_hold"
    NOT_JUDGED = "not_judged"


class Rule(StrEnum):
    RUNNING_BALANCE = "running_balance"
    """A balance against the one before it and the amounts between."""


class NoteKind(StrEnum):
    """Which figure a note compares with the lines."""

    OPENING_BALANCE = "opening_balance"
    CLOSING_BALANCE = "closing_balance"
    TOTAL_IN = "total_in"
    TOTAL_OUT = "total_out"
    PAGE_CARRY = "page_carry"
    """A balance carried from one page or table to the next."""


class Why(StrEnum):
    """Why something could not be judged."""

    NOTHING_BEFORE = "no_balance_before"
    NOTHING_AFTER = "no_balance_after"
    AMOUNT_UNREAD = "unreadable_amount"
    BALANCE_UNREAD = "unreadable_balance"
    UNPROVEN = "too_few_balances_follow"
    AMBIGUOUS = "more_than_one_reading"
    OTHER_FIGURE = "figure_in_an_unknown_column"
    TOTAL_ROW = "row_that_may_be_a_total"
    NO_MARK = "a_mark_is_missing"


WHY_NOT = {
    Why.NOTHING_BEFORE: "there is no balance before it in its table",
    Why.NOTHING_AFTER: "there is no balance after it in its table",
    Why.AMOUNT_UNREAD: "an amount could not be read",
    Why.BALANCE_UNREAD: "a balance could not be read",
    Why.UNPROVEN: "too few balances of the table follow for its columns to be "
    "understood",
    Why.AMBIGUOUS: "the balances follow under more than one reading of the columns",
    Why.OTHER_FIGURE: "{column} has figures that are not understood",
    Why.TOTAL_ROW: "a row that may be a total stands between",
    Why.NO_MARK: "a figure has no mark of its side, where others have one",
}


class Fits(StrEnum):
    """The one kind of fault that the figures fit; a hint, never a correction."""

    WRONG_DIGIT = "wrong_digit"
    SIGN_OR_COLUMN = "sign_or_column"
    LINE_TWICE = "line_read_twice"


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, allow_inf_nan=False)


class _Placed(_Model):
    element_id: str
    page: int
    bounding_box: tuple[float, float, float, float]
    rows: tuple[int, ...]
    """1 for the table's first row; empty outside a table."""

    columns: tuple[int, ...]


class StatementCheck(_Placed):
    """One balance of a table against the lines before it, and what came of it."""

    rule: Rule
    answer: Answer
    lines: int
    """The transaction lines that it covers."""

    stated: str | None
    """The balance as written, and as the lines give it."""

    worked_out: str | None
    why: Why | None
    why_not: str | None


class StatementFinding(_Placed):
    """A balance that does not follow from the lines of its table."""

    rule: Rule
    message: str
    expected: str
    found: str
    """The balance as the lines give it, and as written."""

    fits: Fits | None


class StatementNote(_Placed):
    """A figure from outside the lines that differs from them. Not a fault: the
    two may be of different things."""

    kind: NoteKind
    message: str
    stated: str
    lines_give: str


class AccountFigures(_Model):
    """One run of tables whose balances follow one another."""

    lines: int
    """Transaction lines."""

    opening: str | None
    closing: str | None
    """The first and last balances of the lines, as written."""

    money_in: str | None
    money_out: str | None
    """What the lines add and take away, if every one of them follows."""


class StatementReport(_Model):
    statement: bool
    """Whether it was judged to be a statement; if not, nothing was checked."""

    reason: str
    """Why it was or was not."""

    accounts: tuple[AccountFigures, ...]
    lines: int
    """Transaction lines with a running balance."""

    checks: tuple[StatementCheck, ...]
    findings: tuple[StatementFinding, ...]
    notes: tuple[StatementNote, ...]
    agreed: tuple[NoteKind, ...]
    """Figures from outside the lines that were compared and agree."""

    not_looked_at: tuple[str, ...]
    """Figures and tables that were seen and compared with nothing."""

    not_read: tuple[str, ...]
    """Elements with tables that were not read."""


LIMITS = (
    "Sums do not find two faults that cancel out, nor a wrong date or "
    "description, and no finding does not mean that the statement is right. This "
    "is not accounting advice."
)

NAMES = {
    NoteKind.OPENING_BALANCE: "opening balance",
    NoteKind.CLOSING_BALANCE: "closing balance",
    NoteKind.TOTAL_IN: "total of money in",
    NoteKind.TOTAL_OUT: "total of money out",
    NoteKind.PAGE_CARRY: "carried balance",
}
# The places that could not be judged which a summary names.
_NAMED = 3


def _place(found: StatementFinding) -> str:
    element = "".join(c if c.isprintable() else "?" for c in found.element_id)
    said = f"page {found.page}, table {element}"
    first, last = min(found.rows), max(found.rows)
    return (
        f"{said}, row {first}" if first == last else f"{said}, rows {first} to {last}"
    )


def _checked(report: StatementReport) -> str:
    if not report.lines:
        return (
            "statement: no line has a running balance, so no line was checked by itself"
        )
    lines: Counter[Answer] = Counter()
    for made in report.checks:
        lines[made.answer] += made.lines
    follow, fail = lines[Answer.HOLDS], lines[Answer.DOES_NOT_HOLD]
    return (
        f"statement: {sum(lines.values())} lines checked, each against the balance "
        f"before it and its amount: {follow} {'follows' if follow == 1 else 'follow'}, "
        f"{fail} {'does' if fail == 1 else 'do'} not, "
        f"{lines[Answer.NOT_JUDGED]} could not be judged"
    )


def summary_lines(report: StatementReport) -> list[str]:
    """``report`` in words, for a person who keeps accounts."""
    if not report.statement:
        return [f"not judged as a statement: {report.reason}"]
    said = [f"{_place(found)}: {found.message}" for found in report.findings]
    said += (f"note: page {note.page}: {note.message}" for note in report.notes)
    said.append(_checked(report))
    unjudged = [made for made in report.checks if made.answer is Answer.NOT_JUDGED]
    said += (
        f"could not be judged: page {made.page}, "
        f"row {max(made.rows, default=0)}: {made.why_not}"
        for made in unjudged[:_NAMED]
    )
    if more := len(unjudged[_NAMED:]):
        said.append(f"could not be judged: {more} more, named in the report")
    if report.agreed:
        said.append(
            f"compared, and agreeing: {', '.join(NAMES[k] for k in report.agreed)}"
        )
    if report.not_looked_at:
        said.append(f"not looked at: {', '.join(report.not_looked_at)}")
    if report.not_read:
        said.append(f"tables that were not read: {len(report.not_read)}")
    said.append(LIMITS)
    return said
