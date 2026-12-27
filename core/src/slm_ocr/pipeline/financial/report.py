"""What the statement check reports, and how it is said in words."""

from collections import Counter
from collections.abc import Sequence
from enum import StrEnum

from pydantic import BaseModel, ConfigDict


class Answer(StrEnum):
    HOLDS = "holds"
    DOES_NOT_HOLD = "does_not_hold"
    NOT_JUDGED = "not_judged"


class Rule(StrEnum):
    RUNNING_BALANCE = "running_balance"
    """A balance against the one before it and the amounts between."""

    OPENING_BALANCE = "opening_balance"
    """The opening balance stated apart against the one the table starts with."""

    PAGE_CARRY = "page_carry"
    """A balance at the top of a page against the last of the page before."""

    CLOSING_BALANCE = "closing_balance"
    """A stated closing balance against the lines before it."""

    TOTAL_IN = "total_in"
    TOTAL_OUT = "total_out"


class Why(StrEnum):
    """Why something could not be judged."""

    NOTHING_BEFORE = "no_balance_before"
    NOTHING_AFTER = "no_balance_after"
    AMOUNT_UNREAD = "unreadable_amount"
    BALANCE_UNREAD = "unreadable_balance"
    NOT_ALL_READ = "table_not_read"
    CHARGES = "charges_stated_apart"
    ANOTHER_CLOSING = "another_closing_balance"
    DIRECTION = "direction_not_shown"
    OTHER_FIGURE = "figure_in_an_unknown_column"
    UNPROVEN = "too_few_balances_hold"
    AMBIGUOUS = "more_than_one_reading"
    TOTAL_ROW = "row_that_may_be_a_total"
    ANOTHER_ACCOUNT = "perhaps_another_account"
    BALANCES_HOLD = "total_differs_while_balances_hold"
    SOMETHING_ELSE = "perhaps_of_something_else"
    LISTED_APART = "perhaps_listed_twice"
    NO_MARK = "a_mark_is_missing"


WHY_NOT = {
    Why.NOTHING_BEFORE: "there is no balance before it to start from",
    Why.NOTHING_AFTER: "there is no balance after it",
    Why.AMOUNT_UNREAD: "an amount could not be read",
    Why.BALANCE_UNREAD: "a balance could not be read",
    Why.NOT_ALL_READ: "a table was not read",
    Why.CHARGES: "charges stated apart may account for the difference",
    Why.ANOTHER_CLOSING: "another closing balance is stated too, which may be of "
    "another account",
    Why.DIRECTION: "nothing shows which amounts are money in and which money out",
    Why.OTHER_FIGURE: "{column} has figures that are not understood",
    Why.UNPROVEN: "too few balances add up for its columns to be understood",
    Why.AMBIGUOUS: "the balances add up under more than one reading of its columns",
    Why.TOTAL_ROW: "a row that may be a total stands between",
    Why.ANOTHER_ACCOUNT: "what follows may be of another account",
    Why.SOMETHING_ELSE: "it differs, and may be a figure of something else",
    Why.LISTED_APART: "a later list may show the same money again",
    Why.NO_MARK: "a figure has no mark of its side, where others have one",
    Why.BALANCES_HOLD: "it differs while the balances add up, so it may be the total "
    "of something else",
}


class Fits(StrEnum):
    """The one kind of fault that the figures of a break fit, as a hint and
    never as a correction."""

    WRONG_DIGIT = "wrong_digit"
    SIGN = "sign_or_column"
    LINE_TWICE = "line_read_twice"


class _Model(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class _Placed(_Model):
    element_id: str
    page: int
    bounding_box: tuple[float, float, float, float]

    rows: tuple[int, ...]
    """Rows of the table, from 1; empty for what is stated in text."""

    columns: tuple[int, ...]


class StatementCheck(_Placed):
    """One rule applied at one place."""

    rule: Rule
    answer: Answer
    stated: str | None
    worked_out: str | None
    why: Why | None
    why_not: str | None


class StatementFinding(_Placed):
    """Somewhere the figures do not add up."""

    rule: Rule
    message: str
    expected: str
    found: str
    fits: Fits | None


class AccountFigures(_Model):
    """One account's figures, as far as they are known."""

    lines: int
    """Transaction lines."""

    opening: str | None
    closing: str | None
    """The balances as written."""

    money_in: str | None
    money_out: str | None
    """What the lines add and take away, if they were all read and the reading of
    them is proven."""


class StatementReport(_Model):
    statement: bool
    """Whether it was judged to be a statement; if not, nothing was checked."""

    reason: str
    """Why it was or was not."""

    accounts: tuple[AccountFigures, ...]
    lines: int
    """Transaction lines."""

    checks: tuple[StatementCheck, ...]
    findings: tuple[StatementFinding, ...]
    not_read: tuple[str, ...]
    """The elements whose table of transactions was not read."""


LIMITS = (
    "Sums do not find two faults that cancel out, nor a wrong date or "
    "description, and no finding does not mean that the statement is right. This "
    "is not accounting advice."
)

_NAMES = {
    Rule.OPENING_BALANCE: "opening balance",
    Rule.CLOSING_BALANCE: "closing balance",
    Rule.PAGE_CARRY: "carried between pages",
    Rule.TOTAL_IN: "stated total of money in",
    Rule.TOTAL_OUT: "stated total of money out",
}
# What a statement often states, and a reader expects to have been checked.
_SOUGHT = {
    Rule.CLOSING_BALANCE: "closing balance",
    Rule.TOTAL_IN: "total of money in",
    Rule.TOTAL_OUT: "total of money out",
}


def _count(number: int, one: str, many: str) -> str:
    return f"{number} {one if number == 1 else many}"


def _place(found: StatementFinding) -> str:
    # The ID comes from the file, and could hold a terminal's control codes.
    name = found.element_id if found.element_id.isprintable() else None
    name = name or repr(found.element_id)
    if not found.rows:
        return f"page {found.page}, element {name}"
    rows = f"row {found.rows[0]}"
    if len(found.rows) > 1:
        rows = f"rows {found.rows[0]} to {found.rows[-1]}"
    return f"page {found.page}, table {name}, {rows}"


def _counted(checks: Sequence[StatementCheck]) -> str:
    answers = Counter(made.answer for made in checks)
    said: list[str] = []
    if held := answers[Answer.HOLDS]:
        said.append(_count(held, "holds", "hold"))
    if failed := answers[Answer.DOES_NOT_HOLD]:
        said.append(_count(failed, "does not add up", "do not add up"))
    if unjudged := answers[Answer.NOT_JUDGED]:
        said.append(f"{unjudged} could not be judged")
    return ", ".join(said)


def summary_lines(report: StatementReport) -> list[str]:
    """``report`` in words, for a person who keeps accounts."""
    if not report.statement:
        return [f"not judged as a statement: {report.reason}"]
    said = [f"{_place(found)}: {found.message}" for found in report.findings]
    said.append(
        f"statement: {_count(len(report.accounts), 'account', 'accounts')}, "
        f"{_count(report.lines, 'transaction line', 'transaction lines')}"
    )
    by_rule: dict[Rule, list[StatementCheck]] = {}
    for made in report.checks:
        by_rule.setdefault(made.rule, []).append(made)
    running = Counter(made.answer for made in by_rule.pop(Rule.RUNNING_BALANCE, ()))
    if running:
        failed = running[Answer.DOES_NOT_HOLD]
        said.append(
            f"running balances: "
            f"{_count(running[Answer.HOLDS], 'holds', 'hold')}, "
            f"{_count(failed, 'does not add up', 'do not add up')}, "
            f"{running[Answer.NOT_JUDGED]} could not be judged"
        )
    else:
        said.append("running balances: none printed")
    said += (
        f"{name}: {_counted(by_rule[rule])}"
        for rule, name in _NAMES.items()
        if rule in by_rule
    )
    checked = {made.rule for made in report.checks}
    if unfound := [name for rule, name in _SOUGHT.items() if rule not in checked]:
        said.append(f"not checked, as none was found: {', '.join(unfound)}")
    whys = Counter(made.why_not for made in report.checks if made.why_not)
    said += (f"could not be judged: {why} ({number})" for why, number in whys.items())
    if report.not_read:
        said.append(f"tables that were not read: {len(report.not_read)}")
    said.append(LIMITS)
    return said
