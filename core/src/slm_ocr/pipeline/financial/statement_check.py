"""Whether a statement adds up, and where it does not.

Every balance is compared with the one before it and the amounts between, so that
a fault shows where it is; a balance that is stated apart takes its place at the
start or the end. ``statement_chain`` reads the columns, and proves the reading
by the balances.

**It speaks only about what it fully understands.** A balance that does not
follow is a finding only if the reading is proven, every figure between is
accounted for, and no row there may be a total. Everything else could not be
judged, with why. A hint names a cause only if it is the one that fits.

The sums are ``Decimal``, of what was read; the text is never changed. A check
says that something *does not add up*: the document itself may be wrong.
"""

import logging
from bisect import bisect_left
from collections.abc import Sequence
from dataclasses import dataclass, replace
from decimal import Decimal
from itertools import accumulate, combinations

from slm_ocr.pipeline.financial.content import Content, Place, content_of
from slm_ocr.pipeline.financial.money import one_digit_apart
from slm_ocr.pipeline.financial.report import (
    WHY_NOT,
    AccountFigures,
    Answer,
    Fits,
    Rule,
    StatementCheck,
    StatementFinding,
    StatementReport,
    Why,
)
from slm_ocr.pipeline.financial.statement_chain import (
    Outcome,
    Proof,
    Seen,
    Segment,
    informational,
    movement_of,
    prove,
    unexplained,
)
from slm_ocr.pipeline.financial.statement_dates import newest_first
from slm_ocr.pipeline.financial.statement_kind import is_statement
from slm_ocr.pipeline.financial.statement_reading import (
    Account,
    Entry,
    Kind,
    Reading,
    Stated,
    StatedTotal,
    reading_of,
)
from slm_ocr.result import Result

_log = logging.getLogger(__name__)

_ZERO = Decimal(0)

# The charges stated apart that are tried against a difference.
_MAX_CHARGES = 6

_MAY_BE = (
    "The document may itself be wrong, or a figure may not have been read as printed."
)


def check_statement_result(result: Result) -> StatementReport:
    """Check ``result``, if it is of a statement."""
    return check_statement(content_of(result))


def check_statement(content: Sequence[Content]) -> StatementReport:
    """Check what ``content`` holds, if it is a statement. It raises for no
    text."""
    try:
        return _report(reading_of(content))
    except Exception as error:
        # The type alone: a message could quote the document.
        _log.warning("a statement could not be checked: %s", type(error).__name__)
        return _not_judged("it could not be checked", ())


def _not_judged(reason: str, not_read: Sequence[str]) -> StatementReport:
    return StatementReport(
        statement=False,
        reason=reason,
        accounts=(),
        lines=0,
        checks=(),
        findings=(),
        not_read=tuple(not_read),
    )


def _report(reading: Reading) -> StatementReport:
    decision = is_statement(reading)
    if not decision.statement:
        return _not_judged(decision.reason, reading.not_read)
    if reading.unproven_mark:
        return _not_judged(
            "nothing shows whether a mark in its amounts parts thousands or decimals",
            reading.not_read,
        )
    checker = _Checker()
    for account in reading.accounts:
        # A balance stated twice with no lines, as in a list of accounts, is not
        # a sum.
        if account.lines:
            checker.account(account, card=reading.card)
    return StatementReport(
        statement=True,
        reason=decision.reason,
        accounts=tuple(checker.accounts),
        lines=sum(figures.lines for figures in checker.accounts),
        checks=tuple(checker.checks),
        findings=tuple(checker.findings),
        not_read=tuple(reading.not_read),
    )


@dataclass(frozen=True)
class _Break:
    """A segment that does not add up, and what of it is said to be wrong."""

    fits: Fits | None
    message: str
    at: Seen
    """Where it is said to be."""

    rows: tuple[int, ...]
    columns: tuple[int, ...]


@dataclass(frozen=True)
class _Judgement:
    segment: Segment
    outcome: Outcome
    rule: Rule
    answer: Answer
    why: Why | None = None
    column: int | None = None
    """The column that has figures which are not understood."""


@dataclass(frozen=True)
class _Counted:
    """The transaction lines of an account, once the balances have said which
    rows that may be totals are lines."""

    lines: list[Entry]
    undecided: bool
    """A row among them may be a total, and no balance settles it."""

    @classmethod
    def of(cls, account: Account, judged: Sequence[_Judgement]) -> "_Counted":
        counted: set[int] = set()
        totals: set[int] = set()
        for made in judged:
            if made.answer is Answer.HOLDS and made.segment.has_doubt:
                decided = counted if made.outcome.with_doubtful else totals
                decided.update(id(line) for line in made.segment.lines if line.doubtful)
        lines = [line for line in account.lines if id(line) not in totals]
        undecided = any(line.doubtful and id(line) not in counted for line in lines)
        return cls(lines, undecided)


class _Checker:
    def __init__(self) -> None:
        self.accounts: list[AccountFigures] = []
        self.checks: list[StatementCheck] = []
        self.findings: list[StatementFinding] = []

    def account(self, account: Account, *, card: bool) -> None:
        backwards = newest_first([line.date for line in account.lines])
        proof = prove(account, card=card, backwards=backwards)
        judged = _judged(account, proof)
        found = len(self.findings)
        self._balances(account, proof, judged)
        for other in _other_closings(proof):
            self._check(
                Rule.CLOSING_BALANCE,
                Answer.NOT_JUDGED,
                other.place,
                () if other.row is None else (other.row,),
                () if other.column is None else (other.column,),
                stated=_shown(other, proof.reading.held(other.balance), proof),
                why=Why.ANOTHER_CLOSING,
            )
        for entry, why in proof.chain.unjudged:
            self._unjudged(entry, why)
        lines = _Counted.of(account, judged)
        self._totals(account, proof, lines, broken=len(self.findings) > found)
        self.accounts.append(_figures(account, proof, lines, judged))

    def _check(
        self,
        rule: Rule,
        answer: Answer,
        place: Place,
        rows: tuple[int, ...],
        columns: tuple[int, ...],
        *,
        stated: str | None = None,
        worked_out: str | None = None,
        why: Why | None = None,
        column: int | None = None,
    ) -> None:
        why_not = None
        if why is not None:
            named = "a column" if column is None else f"column {column}"
            why_not = WHY_NOT[why].format(column=named)
        self.checks.append(
            StatementCheck(
                rule=rule,
                answer=answer,
                element_id=place.element_id,
                page=place.page,
                bounding_box=place.bounding_box,
                rows=rows,
                columns=columns,
                stated=stated,
                worked_out=worked_out,
                why=why,
                why_not=why_not,
            )
        )

    def _unjudged(self, entry: Entry, why: Why) -> None:
        assert entry.place is not None  # noqa: S101
        self._check(
            Rule.RUNNING_BALANCE,
            Answer.NOT_JUDGED,
            entry.place,
            () if entry.row is None else (entry.row,),
            tuple(figure.column + 1 for figure in entry.figures),
            why=why,
        )

    def _balances(
        self, account: Account, proof: Proof, judged: Sequence[_Judgement]
    ) -> None:
        lines = account.lines
        positions = {id(line): number for number, line in enumerate(lines)}
        explained = False
        for number, made in enumerate(judged):
            segment, outcome = made.segment, made.outcome
            rows = _rows_of(segment.lines, outcome.end.table)
            if outcome.end.row is not None and outcome.end.row not in rows:
                rows = tuple(sorted((*rows, outcome.end.row)))
            self._check(
                made.rule,
                made.answer,
                outcome.end.place,
                rows,
                () if outcome.end.column is None else (outcome.end.column,),
                stated=_shown(outcome.end, outcome.after, proof),
                worked_out=None
                if made.answer is Answer.NOT_JUDGED
                else _shown(outcome.end, outcome.expected, proof),
                why=made.why,
                column=made.column,
            )
            if made.answer is not Answer.DOES_NOT_HOLD:
                explained = False
                continue
            if explained:  # The other side of a balance already named.
                explained = False
                continue
            after = judged[number + 1] if number + 1 < len(judged) else None
            if (
                after is not None
                and outcome.end.entry is not None
                and after.outcome.start is outcome.end
                and after.answer is Answer.DOES_NOT_HOLD
                and after.outcome.difference == -outcome.difference
            ):
                explained = True
                found = _balance_break(made, proof)
            elif not segment.lines:
                found = _no_lines_break(made, proof)
            else:
                found = _amount_break(made, proof, lines, positions)
                before = judged[number - 1].outcome.end if number else None
                start = outcome.start.entry
                # The balance of a line with nothing before it stands alone.
                if before is not outcome.start and start and start.kind is Kind.LINE:
                    found = _unconfirmed(found, made, proof)
            self._finding(made.rule, found, outcome, proof)

    def _finding(
        self, rule: Rule, made: _Break, outcome: Outcome, proof: Proof
    ) -> None:
        end = outcome.end
        self.findings.append(
            StatementFinding(
                rule=rule,
                element_id=made.at.place.element_id,
                page=made.at.place.page,
                bounding_box=made.at.place.bounding_box,
                rows=made.rows,
                columns=made.columns,
                message=f"{made.message} {_MAY_BE}",
                expected=_shown(end, outcome.expected, proof),
                found=_shown(end, outcome.after, proof),
                fits=made.fits,
            )
        )

    def _totals(
        self, account: Account, proof: Proof, lines: _Counted, *, broken: bool
    ) -> None:
        """The totals the statement states. One that differs says something only
        where a balance does not add up too, and where it can be of no account
        or thing but this one."""
        sums = _Lines(account, proof, lines)
        previous: dict[int, int] = {}
        for total in account.totals:
            money_in = total.money_in
            column = total.column
            if money_in is None and column is not None:
                part = proof.reading.parts.get(column, 0)
                money_in = part > 0 if part else None
            place = total.stated_column if column is None else column + 1
            rows = () if total.row is None else (total.row,)
            columns = () if place is None else (place,)
            rule = Rule.TOTAL_IN if money_in else Rule.TOTAL_OUT
            answer, why, found = Answer.NOT_JUDGED, sums.why_not, []
            if money_in is None:
                why = Why.OTHER_FIGURE
            if why is None:
                assert money_in is not None  # noqa: S101
                found = sums.of(total, money_in=money_in, previous=previous)
                if total.value in found:
                    answer = Answer.HOLDS
                elif not total.tied:
                    why = Why.SOMETHING_ELSE
                elif not broken:
                    why = Why.BALANCES_HOLD
                else:
                    answer = Answer.DOES_NOT_HOLD
            worked_out = None
            if answer is not Answer.NOT_JUDGED:
                worked_out = str(total.value if answer is Answer.HOLDS else found[0])
            self._check(
                rule,
                answer,
                total.place,
                rows,
                columns,
                stated=str(total.value),
                worked_out=worked_out,
                why=why,
                column=place,
            )
            if answer is not Answer.DOES_NOT_HOLD:
                continue
            side = "in" if money_in else "out"
            self.findings.append(
                StatementFinding(
                    rule=rule,
                    element_id=total.place.element_id,
                    page=total.place.page,
                    bounding_box=total.place.bounding_box,
                    rows=rows,
                    columns=columns,
                    message=f"The total of money {side} does not add up: "
                    f"{total.value} is stated, but the lines give {found[0]}. "
                    f"{_MAY_BE}",
                    expected=str(found[0]),
                    found=str(total.value),
                    fits=None,
                )
            )


def _other_closings(proof: Proof) -> list[Seen]:
    """The closing balances stated besides the one compared, that differ."""
    segments = proof.chain.segments
    if not segments or len(segments[-1].ends) < 2:
        return []
    chosen = proof.reading.outcome(segments[-1]).end
    held = proof.reading.held(chosen.balance)
    return [
        other
        for other in segments[-1].ends
        if proof.reading.held(other.balance) != held
    ]


class _Lines:
    """The sums of an account's lines, added up once, so that each total is
    looked up and not added again."""

    def __init__(self, account: Account, proof: Proof, lines: _Counted) -> None:
        self.lines = lines.lines
        self.parts = proof.reading.parts
        self.why_not: Why | None = None
        if any(entry.kind is Kind.GAP for entry in account.entries):
            self.why_not = Why.NOT_ALL_READ
        elif any(line.unreadable for line in self.lines):
            self.why_not = Why.AMOUNT_UNREAD
        elif lines.undecided:
            self.why_not = Why.TOTAL_ROW
        elif proof.why_not is not None:
            self.why_not = proof.why_not
        self.places = [(line.table or 0, line.row or 0) for line in self.lines]
        self.pages = [line.place.page if line.place else 0 for line in self.lines]
        self._added: dict[tuple[int | None, bool], list[Decimal]] = {}

    def _amount(self, line: Entry, column: int | None, money_in: bool) -> Decimal:
        """What a line adds to a total: to one of a column, its figure there; to
        one stated in words, what it moved that way."""
        if column is not None:
            return sum(
                (abs(f.value) for f in line.figures if f.column == column), _ZERO
            )
        moved = movement_of(line, self.parts)
        return max(moved if money_in else -moved, _ZERO)

    def added(self, column: int | None, *, money_in: bool) -> list[Decimal]:
        key = (column, money_in)
        if key not in self._added:
            amounts = (self._amount(line, column, money_in) for line in self.lines)
            self._added[key] = list(accumulate(amounts, initial=_ZERO))
        return self._added[key]

    def of(
        self, total: StatedTotal, *, money_in: bool, previous: dict[int, int]
    ) -> list[Decimal]:
        """What a stated total may be the total of: the lines of its table, since
        the total before it, of its page, up to it, or all."""
        added = self.added(total.column, money_in=money_in)
        everything = added[-1]
        page = total.place.page
        of_page = (
            added[bisect_left(self.pages, page + 1)]
            - added[bisect_left(self.pages, page)]
        )
        if total.table is None or total.row is None or total.column is None:
            return [everything, of_page]
        here = bisect_left(self.places, (total.table, total.row))
        table = added[here] - added[bisect_left(self.places, (total.table, 0))]
        since = added[here] - added[previous.get(total.column, 0)]
        previous[total.column] = here
        return [table, since, of_page, added[here], everything]


def _figures(
    account: Account, proof: Proof, counted: _Counted, judged: Sequence[_Judgement]
) -> AccountFigures:
    """The opening and closing balances of an account and what was paid in and
    out, as far as they are known."""
    segments = proof.chain.segments
    lines = counted.lines
    opening = closing = money_in = money_out = None
    if segments:
        start = proof.reading.outcome(segments[0]).start
        end = proof.reading.outcome(segments[-1]).end
        if start.which is Stated.OPENING or (
            start.entry is not None and start.entry.kind is Kind.BALANCE
        ):
            opening = _shown(start, proof.reading.held(start.balance), proof)
        closing = _shown(end, proof.reading.held(end.balance), proof)
    complete = (
        proof.why_not is None
        and not counted.undecided
        and not proof.chain.unjudged
        and all(made.answer is Answer.HOLDS for made in judged if made.segment.lines)
        and not any(
            entry.kind is Kind.GAP or entry.unreadable for entry in account.entries
        )
    )
    if complete:
        moved = [movement_of(line, proof.reading.parts) for line in lines]
        money_in = str(sum((m for m in moved if m > 0), _ZERO))
        money_out = str(sum((-m for m in moved if m < 0), _ZERO))
    return AccountFigures(
        lines=len(lines),
        opening=opening,
        closing=closing,
        money_in=money_in,
        money_out=money_out,
    )


def _shown(seen: Seen, held: Decimal, proof: Proof) -> str:
    return seen.balance.shown(held, proof.reading.view)


def _judged(account: Account, proof: Proof) -> list[_Judgement]:
    """What each segment says, and nothing where it is not fully understood."""
    known = informational(proof)
    openings = {
        proof.reading.held(stated.balance)
        for stated in account.balances(Stated.OPENING)
    }
    outcomes = [
        (segment, proof.reading.outcome(segment)) for segment in proof.chain.segments
    ]
    # Balances of the tables that hold bear out what the lines say.
    running = any(
        segment.lines
        and not outcome.difference
        and outcome.start.entry is not None
        and outcome.end.entry is not None
        for segment, outcome in outcomes
    )
    judged: list[_Judgement] = []
    for segment, outcome in outcomes:
        rule = _rule_of(segment, outcome)
        if rule is None:
            continue
        judged.append(
            _judgement(account, proof, segment, outcome, rule, known, openings, running)
        )
    return judged


def _judgement(
    account: Account,
    proof: Proof,
    segment: Segment,
    outcome: Outcome,
    rule: Rule,
    known: set[int],
    openings: set[Decimal],
    running: bool,
) -> _Judgement:
    def unjudged(why: Why, column: int | None = None) -> _Judgement:
        return _Judgement(segment, outcome, rule, Answer.NOT_JUDGED, why, column)

    if segment.unreadable:
        return unjudged(Why.AMOUNT_UNREAD)
    if segment.unmarked:
        return unjudged(Why.NO_MARK)
    if not outcome.difference:
        return _Judgement(segment, outcome, rule, Answer.HOLDS)
    if segment.boundary:
        return unjudged(Why.ANOTHER_ACCOUNT)
    if rule is Rule.CLOSING_BALANCE and _charged(account, outcome.difference):
        return unjudged(Why.CHARGES)
    if _something_else(account, proof, outcome, running=running):
        return unjudged(Why.SOMETHING_ELSE)
    if _listed_twice(account, proof, segment, outcome):
        return unjudged(Why.LISTED_APART)
    if proof.why_not is not None:
        return unjudged(proof.why_not)
    if unknown := unexplained(proof, segment, known):
        return unjudged(Why.OTHER_FIGURE, unknown[0] + 1)
    if segment.has_doubt:
        return unjudged(Why.TOTAL_ROW)
    # Lines in another table, after a balance that closed an account, or that
    # another stated opening would account for: another account's lines.
    if (
        segment.lines
        and outcome.start.closing
        and outcome.start.table != outcome.end.table
    ):
        return unjudged(Why.ANOTHER_ACCOUNT)
    if (
        segment.lines
        and outcome.start.table != outcome.end.table
        and outcome.after - outcome.movement in openings
    ):
        return unjudged(Why.ANOTHER_ACCOUNT)
    return _Judgement(segment, outcome, rule, Answer.DOES_NOT_HOLD)


def _something_else(
    account: Account, proof: Proof, outcome: Outcome, *, running: bool
) -> bool:
    """Whether a balance stated apart from the lines, that differs from them, may
    be of something else. It is not held against them unless its place ties it to
    this account; nor, where the lines' own balances hold, if the figure stated
    with it for the other end differs too, or if its words are not certain and it
    is not a slip away from them."""
    apart = [seen for seen in (outcome.start, outcome.end) if seen.entry is None]
    if not apart:
        return False
    if not all(seen.tied for seen in apart):
        return True
    if not running:
        return False
    if any(seen.vague and not _a_slip(outcome, seen) for seen in apart):
        return True
    return any(_pair_differs(account, proof, seen) for seen in apart)


def _a_slip(outcome: Outcome, seen: Seen) -> bool:
    """Whether the figure is a wrong sign or digit away from the one that the
    lines give."""
    wanted, said = outcome.expected, outcome.after
    if seen is outcome.start:
        wanted, said = outcome.after - outcome.movement, outcome.before
    return _fits_a_balance(said, wanted) is not None


def _pair_differs(account: Account, proof: Proof, seen: Seen) -> bool:
    """Whether the balance for the other end, stated in the same place, differs
    from the lines as well: then both are likely of something else."""
    other = Stated.CLOSING if seen.which is Stated.OPENING else Stated.OPENING
    pair = [
        each
        for each in account.balances(other)
        if each.place.element_id == seen.place.element_id
    ]
    balances = [entry for entry in account.entries if entry.balance is not None]
    if not pair or not balances:
        return False
    if newest_first([line.date for line in account.lines]):
        balances = balances[::-1]
    end = balances[-1] if other is Stated.CLOSING else balances[0]
    assert end.balance is not None  # noqa: S101
    held = proof.reading.held(end.balance)
    if other is Stated.OPENING and end.kind is Kind.LINE:
        held -= movement_of(end, proof.reading.parts)
    return all(proof.reading.held(each.balance) != held for each in pair)


def _listed_twice(
    account: Account, proof: Proof, segment: Segment, outcome: Outcome
) -> bool:
    """Whether, with no running balances to say what the lines are, a later table
    may list money again: without it the sum works."""
    if not segment.lines or any(entry.balance for entry in account.entries):
        return False
    moved: dict[int, Decimal] = {}
    for line in segment.lines:
        table = line.table or 0
        moved[table] = moved.get(table, _ZERO) + movement_of(line, proof.reading.parts)
    del moved[min(moved)]
    return any(outcome.difference == -amount for amount in moved.values() if amount)


def _rule_of(segment: Segment, outcome: Outcome) -> Rule | None:
    """Which rule a segment is, or ``None`` for one that says nothing: two rows
    of a page that give the same balance with no amount between."""
    if outcome.end.closing:
        return Rule.CLOSING_BALANCE
    if segment.lines:
        return Rule.RUNNING_BALANCE
    if outcome.start.which is Stated.OPENING:
        return Rule.OPENING_BALANCE
    if outcome.start.place.page != outcome.end.place.page:
        return Rule.PAGE_CARRY
    return Rule.RUNNING_BALANCE if outcome.difference else None


def _charged(account: Account, difference: Decimal) -> bool:
    """Whether charges stated apart from the lines make up the difference."""
    charges = account.charges[:_MAX_CHARGES]
    return any(
        sum(some, _ZERO) == abs(difference)
        for size in range(1, len(charges) + 1)
        for some in combinations(charges, size)
    )


def _by(change: Decimal) -> str:
    return f"{'plus' if change >= 0 else 'less'} {abs(change)}"


def _sense(made: _Judgement, proof: Proof) -> int:
    """1 if the balances are written rising as money comes in, and -1 if they are
    written as what is owed."""
    return proof.reading.view if made.outcome.end.balance.signed is None else 1


def _rows_of(lines: Sequence[Entry], table: int | None) -> tuple[int, ...]:
    """The rows of those ``lines`` that are of ``table``, from the top."""
    return tuple(sorted(line.row for line in lines if line.table == table and line.row))


def _sum_said(made: _Judgement, proof: Proof) -> str:
    """``x less y is z, but w is stated``, for the balances of a segment."""
    outcome, lines = made.outcome, made.segment.lines
    start = _shown(outcome.start, outcome.before, proof)
    expected = _shown(outcome.end, outcome.expected, proof)
    found = _shown(outcome.end, outcome.after, proof)
    change = _sense(made, proof) * outcome.movement
    if not lines:
        return (
            f"{expected} comes before it with no amount between, but {found} is stated"
        )
    if len(lines) == 1:
        return f"{start} {_by(change)} is {expected}, but {found} is stated"
    said = f"the {len(lines)} lines before it"
    if len({line.table for line in lines}) == 1:
        rows = sorted(line.row for line in lines if line.row is not None)
        said = f"the {len(lines)} lines of rows {rows[0]} to {rows[-1]}"
    return f"{start} and {said} give {expected}, but {found} is stated"


def _columns_of(made: _Judgement) -> tuple[int, ...]:
    end = () if made.outcome.end.column is None else (made.outcome.end.column,)
    amounts = (f.column + 1 for line in made.segment.lines for f in line.figures)
    return tuple(sorted({*amounts, *end}))


def _unclear(difference: Decimal) -> str:
    return f" The difference is {abs(difference)}; what causes it is not clear."


def _fits_a_balance(found: Decimal, expected: Decimal) -> Fits | None:
    if found == -expected:
        return Fits.SIGN
    if (
        found
        and expected
        and (found < 0) == (expected < 0)
        and one_digit_apart(found, expected)
    ):
        return Fits.WRONG_DIGIT
    return None


_OF_A_BALANCE = {
    Fits.SIGN: " This fits a wrong sign of the balance.",
    Fits.WRONG_DIGIT: " This fits a wrong digit in the balance.",
}


def _balance_hint(made: _Judgement, fits: Fits | None) -> str:
    return _unclear(made.outcome.difference) if fits is None else _OF_A_BALANCE[fits]


def _at_end(made: _Judgement, fits: Fits | None, message: str) -> _Break:
    end = made.outcome.end
    rows = () if end.row is None else (end.row,)
    columns = () if end.column is None else (end.column,)
    return _Break(fits, message, end, rows, columns)


def _balance_break(made: _Judgement, proof: Proof) -> _Break:
    """The balance is the odd one: the next follows from the one worked out."""
    fits = _fits_a_balance(made.outcome.after, made.outcome.expected)
    expected = _shown(made.outcome.end, made.outcome.expected, proof)
    message = (
        f"The balance does not add up: {_sum_said(made, proof)}. The balance "
        f"after it follows from {expected}.{_balance_hint(made, fits)}"
    )
    return _at_end(made, fits, message)


def _no_lines_break(made: _Judgement, proof: Proof) -> _Break:
    """Two balances with no amount between that are not the same."""
    fits = _fits_a_balance(made.outcome.after, made.outcome.expected)
    expected = _shown(made.outcome.end, made.outcome.expected, proof)
    found = _shown(made.outcome.end, made.outcome.after, proof)
    said = {
        Rule.CLOSING_BALANCE: "The closing balance does not add up: "
        f"{found} is stated, but the balance before it is {expected}.",
        Rule.OPENING_BALANCE: "The opening balance does not agree: "
        f"{expected} is stated apart, and the table starts with {found}.",
        Rule.PAGE_CARRY: "The balance does not add up across the page: "
        f"{expected} is left at the end of one page, and {found} starts the next.",
        Rule.RUNNING_BALANCE: f"The balance does not add up: {found} follows "
        f"{expected} with no amount between.",
    }[made.rule]
    return _at_end(made, fits, f"{said}{_balance_hint(made, fits)}")


def _alike(line: Entry, before: Entry) -> bool:
    return line.label == before.label and line.figures == before.figures


def _amount_break(
    made: _Judgement,
    proof: Proof,
    lines: Sequence[Entry],
    positions: dict[int, int],
) -> _Break:
    """An amount is the odd one, or a line is missing or read twice."""
    segment, outcome = made.segment, made.outcome
    end = outcome.end
    what = "closing balance" if made.rule is Rule.CLOSING_BALANCE else "balance"
    opening = f"The {what} does not add up: {_sum_said(made, proof)}."
    rows = _rows_of(segment.lines, end.table)
    at = end
    if len(segment.lines) == 1:
        position = positions[id(segment.lines[0])]
        fits, hint = _one_line(made, proof, lines, position)
    else:
        fits, hint, line = _among_lines(made, proof)
        if line is not None and line.row is not None and line.place is not None:
            rows = (line.row,)
            at = replace(end, place=line.place, table=line.table, row=line.row)
        elif made.rule is Rule.CLOSING_BALANCE:
            # Of a whole statement's lines, none is singled out: the figure that
            # does not agree with them is.
            rows = () if end.row is None else (end.row,)
    if not rows and end.row is not None:
        rows = (end.row,)
    columns = () if at.row is None else _columns_of(made)
    return _Break(fits, f"{opening}{hint}", at, rows, columns)


def _one_line(
    made: _Judgement, proof: Proof, lines: Sequence[Entry], position: int
) -> tuple[Fits | None, str]:
    """What fits a break over a single line."""
    [line] = made.segment.lines
    amount = made.outcome.movement
    needed = amount + made.outcome.difference
    neighbours = lines[max(position - 1, 0) : position + 2]
    change = _sense(made, proof) * (made.outcome.after - made.outcome.before)
    if not needed and any(
        other is not line and _alike(line, other) and other.balance == line.balance
        for other in neighbours
    ):
        return Fits.LINE_TWICE, (
            " This line is like the one next to it: this fits a line read twice."
        )
    if amount and needed == -amount:
        return Fits.SIGN, (
            " It would add up with the amount the other way: this fits a wrong sign "
            "or column."
        )
    if (
        amount
        and needed
        and (needed < 0) == (amount < 0)
        and one_digit_apart(needed, amount)
    ):
        return Fits.WRONG_DIGIT, (
            f" The balance {'rises' if change >= 0 else 'falls'} by {abs(change)} and "
            f"the amount read is {abs(amount)}: this fits a wrong digit."
        )
    return None, _unclear(made.outcome.difference)


def _among_lines(
    made: _Judgement, proof: Proof
) -> tuple[Fits | None, str, Entry | None]:
    """What fits a break over several lines, and the one line it singles out."""
    difference = made.outcome.difference
    lines = made.segment.lines
    moved = [movement_of(line, proof.reading.parts) for line in lines]
    turned = [
        line
        for line, amount in zip(lines, moved, strict=True)
        if amount and -2 * amount == difference
    ]
    doubled = [
        line
        for before, line, amount in zip(lines, lines[1:], moved[1:], strict=False)
        if amount == -difference and _alike(line, before)
    ]
    if len(turned) == 1 and not doubled:
        return (
            Fits.SIGN,
            f" Row {turned[0].row} the other way round would make it add up: this "
            "fits a wrong sign or column.",
            turned[0],
        )
    if len(doubled) == 1 and not turned:
        return (
            Fits.LINE_TWICE,
            f" Row {doubled[0].row} is like the one before it: this fits a line "
            "read twice.",
            doubled[0],
        )
    return None, _unclear(difference), None


def _unconfirmed(found: _Break, made: _Judgement, proof: Proof) -> _Break:
    """The same, where nothing before the balance it starts from confirms that
    one: it may be the wrong one."""
    start = made.outcome.start
    shown = _shown(start, made.outcome.before, proof)
    rows = found.rows
    if start.table == found.at.table and start.row is not None and rows:
        rows = tuple(sorted({start.row, *rows}))
    return replace(
        found,
        fits=None,
        rows=rows,
        message=f"{found.message} Nothing before the {shown} confirms it, so that "
        "balance may be the wrong one.",
    )
