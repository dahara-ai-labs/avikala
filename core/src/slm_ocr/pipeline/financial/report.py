"""What the statement check reports, and how it is said in words.

A **finding** is a line whose balance does not follow from the line before it. A
**note** is something to compare; it is no fault, and is not counted as one.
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
    """A balance against the one before it and the amount of its line."""


class NoteKind(StrEnum):
    OPENING_BALANCE = "opening_balance"
    CLOSING_BALANCE = "closing_balance"
    REPEATED_ROW = "repeated_row"
    """A line that may be printed twice."""


class Why(StrEnum):
    """Why a line could not be judged."""

    NO_LINE_BEFORE = "no_line_before"
    AMOUNT_UNREAD = "unreadable"
    NO_BALANCE = "no_balance"
    SEVERAL_AMOUNTS = "more_than_one_amount"
    NO_DATE = "no_date"
    NO_MARK = "a_mark_is_missing"
    NO_SIDE = "nothing_says_which_way"
    DIRECTION = "direction_unknown"
    EXCHANGED = "money_in_and_out_exchanged"
    NOT_MOVED = "balance_does_not_move"
    ROUNDING = "rounding"
    AROUND = "not_between_lines_that_follow"


WHY_NOT = {
    Why.NO_LINE_BEFORE: "the row before it is not a line read in full",
    Why.AMOUNT_UNREAD: "a figure of it could not be read",
    Why.NO_BALANCE: "it has no balance",
    Why.SEVERAL_AMOUNTS: "it has more than one amount",
    Why.NO_DATE: "it has no date, where the other lines have one",
    Why.NO_MARK: "a figure has no mark of its side, where others have one",
    Why.NO_SIDE: "nothing on it says which way its amount goes, and the other way "
    "it would follow",
    Why.DIRECTION: "its balances do not tell whether the oldest line is first",
    Why.EXCHANGED: "the balances follow only with money in and money out exchanged",
    Why.NOT_MOVED: "the balance does not move there, as at a total or a row "
    "printed twice",
    Why.ROUNDING: "it differs by one unit in the last place, as rounding leaves",
    Why.AROUND: "it does not follow, but two lines do not follow on each side of it",
}


class Fits(StrEnum):
    """The one kind of fault that the figures fit; a hint, never a correction."""

    WRONG_DIGIT = "wrong_digit"
    SIGN_OR_COLUMN = "sign_or_column"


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
    """One line against the line before it, and what came of it."""

    rule: Rule
    answer: Answer
    stated: str | None
    """The balance as written, and as the line before and the amount give it."""

    worked_out: str | None
    why: Why | None
    why_not: str | None


class StatementFinding(_Placed):
    """A balance that does not follow from the line before it."""

    rule: Rule
    message: str
    expected: str
    found: str
    """The balance as worked out, and as written."""

    fits: Fits | None


class StatementNote(_Placed):
    """Something for a person to compare. Not a fault."""

    kind: NoteKind
    message: str
    stated: str
    lines_give: str


class StatementReport(_Model):
    statement: bool
    """Whether the document was judged as a statement."""

    reason: str
    lines: int
    """The rows with an amount."""

    checks: tuple[StatementCheck, ...]
    findings: tuple[StatementFinding, ...]
    notes: tuple[StatementNote, ...]
    agreed: tuple[NoteKind, ...]
    """The figures stated apart that were compared and agree."""

    not_looked_at: tuple[str, ...]
    not_read: tuple[str, ...]
    """Tables that could not be read at all."""


LIMITS = (
    "Sums do not find two faults that cancel out, nor a wrong date or description, "
    "and no finding does not mean that the statement is right. This is not "
    "accounting advice."
)
NAMES = {
    NoteKind.OPENING_BALANCE: "opening balance",
    NoteKind.CLOSING_BALANCE: "closing balance",
    NoteKind.REPEATED_ROW: "repeated row",
}
# Reasons that the summary names; the rest are in the report.
_NAMED = 3


def _rows(rows: list[int]) -> str:
    first, last = min(rows), max(rows)
    return f"row {first}" if first == last else f"rows {first} to {last}"


def _unjudged(report: StatementReport) -> list[str]:
    """Each page and reason once, with the rows it is of."""
    found: dict[tuple[int, str], list[int]] = {}
    for made in report.checks:
        if made.why_not:
            found.setdefault((made.page, made.why_not), []).extend(made.rows)
    said = [
        f"could not be judged: page {page}, {_rows(rows)}: {why}"
        for (page, why), rows in list(found.items())[:_NAMED]
    ]
    if more := len(found) - len(said):
        said.append(f"could not be judged: {more} more, named in the report")
    return said


def _checked(report: StatementReport) -> str:
    total = len(report.checks)
    made = Counter(check.answer for check in report.checks)
    follow, fail = made[Answer.HOLDS], made[Answer.DOES_NOT_HOLD]
    return (
        f"statement: {total} {'line' if total == 1 else 'lines'}, each against the "
        f"line before it: {follow} {'follows' if follow == 1 else 'follow'}, {fail} "
        f"{'does' if fail == 1 else 'do'} not, "
        f"{made[Answer.NOT_JUDGED]} could not be judged"
    )


def summary_lines(report: StatementReport) -> list[str]:
    """``report`` in words, for a person who keeps accounts."""
    unread = [f"tables that were not read: {len(report.not_read)}"]
    if not report.not_read:
        unread = []
    if not report.statement:
        return [f"not judged as a statement: {report.reason}", *unread]
    said: list[str] = []
    for found in report.findings:
        element = "".join(c if c.isprintable() else "?" for c in found.element_id)
        place = f"page {found.page}, table {element}, {_rows(list(found.rows))}"
        said.append(f"{place}: {found.message}")
    said += (f"note: page {note.page}: {note.message}" for note in report.notes)
    said.append(_checked(report))
    said += _unjudged(report)
    if report.agreed:
        said.append(
            f"compared, and agreeing: {', '.join(NAMES[k] for k in report.agreed)}"
        )
    if report.not_looked_at:
        said.append(f"not looked at: {', '.join(report.not_looked_at)}")
    return [*said, *unread, LIMITS]
