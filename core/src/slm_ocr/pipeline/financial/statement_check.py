"""Whether a statement adds up, and where it does not.

Every balance is compared with the one before it and the amounts between, so that
a fault shows where it is; a balance that is stated apart takes its place at the
start or the end. Which way the lines run and which side an unsigned figure is on
are not said by every statement: of the ways to read it, the one under which the
most balances add up is taken.

A break is narrowed where the figures allow it. A balance that breaks with the
line above and, by as much the other way, with the line below is itself the odd
one. Otherwise an amount is, or a line is missing or read twice.

The sums are ``Decimal``, of what was read; the text is never changed. A check
says that something *does not add up*: the document itself may be wrong.
"""

import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from decimal import Decimal
from itertools import combinations

from slm_ocr.pipeline.financial.content import Content, Place, content_of
from slm_ocr.pipeline.financial.money import one_digit_apart
from slm_ocr.pipeline.financial.report import (
    WHY_NOT,
    Answer,
    Fits,
    Rule,
    StatementCheck,
    StatementFinding,
    StatementReport,
    Why,
)
from slm_ocr.pipeline.financial.statement_dates import newest_first
from slm_ocr.pipeline.financial.statement_kind import is_statement
from slm_ocr.pipeline.financial.statement_reading import (
    Account,
    Balance,
    Entry,
    Kind,
    Reading,
    Stated,
    StatedBalance,
    StatedTotal,
    readings,
)
from slm_ocr.result import Result

_log = logging.getLogger(__name__)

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
        return _checked(content)
    except Exception as error:
        # The type alone: a message could quote the document.
        _log.warning("a statement could not be checked: %s", type(error).__name__)
        return _not_judged("it could not be checked", ())


def _not_judged(reason: str, not_read: Sequence[str]) -> StatementReport:
    return StatementReport(
        statement=False,
        reason=reason,
        note=None,
        accounts=0,
        lines=0,
        checks=(),
        findings=(),
        not_read=tuple(not_read),
    )


# The lines that have to add up under one reading of a mark, and no other, to
# show that it is the right one.
_PROOF = 2

_PROVEN = (
    "The amounts do not show whether a mark parts thousands or decimals; the "
    "balances add up with one reading only, which is used here."
)


def _checked(content: Sequence[Content]) -> StatementReport:
    first, *others = readings(content)
    report = _report(first)
    if not others:
        return report
    reports = [report, *map(_report, others)]
    proven = [each for each in reports if _adding_up(each) >= _PROOF]
    if len(proven) == 1:
        return _said_to_be_proven(proven[0])
    return _unproven(max(reports, key=_adding_up))


def _adding_up(report: StatementReport) -> int:
    return sum(
        made.rule is Rule.RUNNING_BALANCE and made.answer is Answer.HOLDS
        for made in report.checks
    )


def _said_to_be_proven(report: StatementReport) -> StatementReport:
    findings = tuple(
        found.model_copy(update={"message": f"{found.message} {_PROVEN}"})
        for found in report.findings
    )
    return report.model_copy(update={"note": _PROVEN, "findings": findings})


def _unproven(report: StatementReport) -> StatementReport:
    """``report`` with nothing judged, as its figures may be read either way."""
    unjudged = {
        "answer": Answer.NOT_JUDGED,
        "stated": None,
        "worked_out": None,
        "why": Why.MARK_UNPROVEN,
        "why_not": WHY_NOT[Why.MARK_UNPROVEN],
    }
    checks = tuple(made.model_copy(update=unjudged) for made in report.checks)
    return report.model_copy(update={"checks": checks, "findings": ()})


def _report(reading: Reading) -> StatementReport:
    decision = is_statement(reading)
    if not decision.statement:
        return _not_judged(decision.reason, reading.not_read)
    checker = _Checker()
    for account in reading.accounts:
        checker.account(account, card=reading.card)
    accounts = [account for account in reading.accounts if account.lines]
    return StatementReport(
        statement=True,
        reason=decision.reason,
        note=None,
        accounts=len(accounts),
        lines=sum(len(account.lines) for account in accounts),
        checks=tuple(checker.checks),
        findings=tuple(checker.findings),
        not_read=tuple(reading.not_read),
    )


@dataclass(frozen=True)
class _Seen:
    """A balance at its place in the order the account ran."""

    held: Decimal
    balance: Balance
    place: Place
    table: int | None = None
    row: int | None = None
    column: int | None = None
    entry: Entry | None = None
    which: Stated | None = None

    @property
    def closing(self) -> bool:
        return self.which is Stated.CLOSING or (
            self.entry is not None and self.entry.closing
        )


def _seen_entry(entry: Entry, balance: Balance, view: int) -> _Seen:
    assert entry.place is not None  # noqa: S101
    return _Seen(
        balance.held(view),
        balance,
        entry.place,
        entry.table,
        entry.row,
        entry.balance_column,
        entry,
    )


def _seen_stated(stated: StatedBalance, view: int) -> _Seen:
    return _Seen(
        stated.balance.held(view),
        stated.balance,
        stated.place,
        row=stated.row,
        column=stated.column,
        which=stated.which,
    )


def _moved(lines: Sequence[Entry], sign: int) -> Decimal:
    return sum((line.movement(sign) for line in lines), Decimal(0))


@dataclass
class _Segment:
    """Two balances and the lines between them."""

    start: _Seen
    end: _Seen
    lines: list[Entry]
    given: int
    """The statement's convention for an unsigned amount, or 0 where its amounts
    carry no sign and the balances show which way each went."""

    @property
    def sign(self) -> int:
        """``given``, or the way that brings these balances closest."""
        return self.given or min(
            (1, -1),
            key=lambda sign: abs(
                self.end.held - self.start.held - _moved(self.lines, sign)
            ),
        )

    @property
    def unreadable(self) -> bool:
        return any(line.unreadable for line in self.lines)

    @property
    def undirected(self) -> bool:
        """Of several lines with no signs, which went in is not known."""
        return not self.given and len(self.lines) > 1 and self.difference != 0

    @property
    def unjudged(self) -> Why | None:
        if self.unreadable:
            return Why.AMOUNT_UNREAD
        if self.undirected:
            return Why.DIRECTION
        if self.difference and any(line.other_figures for line in self.lines):
            return Why.OTHER_FIGURE
        return None

    @property
    def expected(self) -> Decimal:
        return self.start.held + _moved(self.lines, self.sign)

    @property
    def difference(self) -> Decimal:
        return self.end.held - self.expected

    @property
    def fails(self) -> bool:
        return self.unjudged is None and self.difference != 0


@dataclass
class _Chain:
    """An account read one way."""

    view: int
    sign: int
    segments: list[_Segment] = field(default_factory=list[_Segment])
    unjudged: list[tuple[Entry, Why]] = field(default_factory=list[tuple[Entry, Why]])
    split: bool = False
    """Its balances showed it to be of more than one account."""

    others: list[_Seen] = field(default_factory=list[_Seen])
    """Closing balances stated besides the one compared, that differ from it."""

    @property
    def held(self) -> int:
        return sum(
            not segment.unreadable and not segment.difference
            for segment in self.segments
        )

    @property
    def fails(self) -> bool:
        return any(segment.fails for segment in self.segments)


def _matching(seen: Sequence[_Seen], held: Decimal) -> _Seen:
    """The balance of ``seen`` that is ``held``, or the first."""
    return next((each for each in seen if each.held == held), seen[0])


def _chain(account: Account, view: int, sign: int, *, reverse: bool) -> _Chain:
    chain = _Chain(view, sign)
    openings = [_seen_stated(s, view) for s in account.balances(Stated.OPENING)]
    closings = [_seen_stated(s, view) for s in account.balances(Stated.CLOSING)]
    entries = account.entries[::-1] if reverse else account.entries
    before: _Seen | None = None
    pending: list[Entry] = []
    gap = False

    def unjudged(why: Why) -> None:
        chain.unjudged += ((line, why) for line in pending)

    for entry in entries:
        if entry.kind is Kind.GAP:
            unjudged(Why.NOT_ALL_READ)
            before, pending, openings, gap = None, [], [], True
            continue
        if entry.kind is Kind.LINE:
            pending.append(entry)
        if entry.balance is None:
            if entry.balance_unreadable:
                chain.unjudged.append((entry, Why.BALANCE_UNREAD))
            continue
        end = _seen_entry(entry, entry.balance, view)
        start_at = end.held - _moved(pending, sign)
        if before is None and openings:
            before = _matching(openings, start_at)
            openings.remove(before)
        elif (
            before is not None
            and before.table != end.table
            and before.held != start_at
            and any(opening.held == start_at for opening in openings)
        ):
            # Another account starts here: its opening balance says so.
            chain.split = True
            if ended := [c for c in closings if c.held == before.held]:
                chain.segments.append(_Segment(before, ended[0], [], sign))
                closings.remove(ended[0])
            before = _matching(openings, start_at)
            openings.remove(before)
        if before is not None:
            chain.segments.append(_Segment(before, end, pending, sign))
        else:
            unjudged(Why.NOT_ALL_READ if gap else Why.NOTHING_BEFORE)
        before, pending = end, []

    if before is None and openings:
        before = openings[0]
    if before is not None and closings:
        closing = _matching(closings, before.held + _moved(pending, sign))
        chain.segments.append(_Segment(before, closing, pending, sign))
        if not chain.split:
            chain.others = [each for each in closings if each.held != closing.held]
    else:
        unjudged(Why.NOTHING_AFTER)
    return chain


def _views(account: Account) -> tuple[int, ...]:
    """The sides that an unmarked balance can be on. Where the balances of one
    side are marked, those with no mark are on the other."""
    balances = [entry.balance for entry in account.entries if entry.balance]
    balances += (stated.balance for stated in account.stated)
    unmarked = [each.written for each in balances if each.signed is None]
    marked = {each.signed > 0 for each in balances if each.signed}
    if len(marked) == 1 and unmarked and min(unmarked) >= 0:
        return (-1 if marked.pop() else 1,)
    return (1, -1)


def _signs(account: Account) -> tuple[int, ...]:
    """The same for the amounts of a single column."""
    lines = account.lines
    marked = {line.side for line in lines if line.side}
    if len(marked) == 1 and min((line.unsigned for line in lines), default=0) >= 0:
        return (-marked.pop(),)
    return (1, -1)


def _no_sign_shown(account: Account) -> bool:
    """Whether no amount says, by a column, a sign or a mark, which way it
    went."""
    lines = account.lines
    return bool(lines) and all(
        not (line.side or line.paid_in or line.paid_out) and line.unsigned >= 0
        for line in lines
    )


def _read_as(account: Account, *, card: bool) -> _Chain:
    """The account read the way under which the most balances add up, and of
    equals the way that the statement's words and dates suggest."""
    usual = -1 if card else 1
    backwards = newest_first([line.date for line in account.lines])

    def usual_first(sides: tuple[int, ...]) -> list[int]:
        return sorted(sides, key=lambda side: side != usual)

    chains = (
        _chain(account, view, sign, reverse=reverse)
        for view in usual_first(_views(account))
        for sign in usual_first(_signs(account))
        for reverse in (backwards, not backwards)
    )
    best = max(chains, key=lambda chain: chain.held)
    if not (best.fails and _no_sign_shown(account)):
        return best
    either = max(
        (
            _chain(account, view, 0, reverse=reverse)
            for view in usual_first(_views(account))
            for reverse in (backwards, not backwards)
        ),
        key=lambda chain: chain.held,
    )
    return either if either.held > best.held else best


@dataclass(frozen=True)
class _Break:
    """A segment that does not add up, and what of it is said to be wrong."""

    fits: Fits | None
    message: str
    at: _Seen
    """Where it is said to be."""

    rows: tuple[int, ...]
    columns: tuple[int, ...]


class _Checker:
    def __init__(self) -> None:
        self.checks: list[StatementCheck] = []
        self.findings: list[StatementFinding] = []

    def account(self, account: Account, *, card: bool) -> None:
        # A balance stated twice with no lines, as in a list of accounts, is not
        # a sum.
        if not account.lines:
            return
        chain = _read_as(account, card=card)
        if _not_read_as_written(chain):
            for segment in chain.segments:
                self._check_segment(
                    _rule_of(segment) or Rule.RUNNING_BALANCE,
                    segment,
                    chain.view,
                    Answer.NOT_JUDGED,
                    Why.LAYOUT,
                )
            return
        self._balances(account, chain)
        for other in chain.others:
            self._check(
                Rule.CLOSING_BALANCE,
                Answer.NOT_JUDGED,
                other.place,
                () if other.row is None else (other.row,),
                () if other.column is None else (other.column,),
                stated=other.balance.shown(other.held, chain.view),
                why=Why.ANOTHER_CLOSING,
            )
        for entry, why in chain.unjudged:
            self._unjudged(Rule.RUNNING_BALANCE, entry, why)
        self._whole(account, chain)
        for total in account.totals:
            self._total(account, total, chain.sign)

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
    ) -> None:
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
                why_not=None if why is None else WHY_NOT[why],
            )
        )

    def _unjudged(self, rule: Rule, entry: Entry, why: Why) -> None:
        assert entry.place is not None  # noqa: S101
        self._check(
            rule,
            Answer.NOT_JUDGED,
            entry.place,
            () if entry.row is None else (entry.row,),
            entry.amount_columns,
            why=why,
        )

    def _balances(self, account: Account, chain: _Chain) -> None:
        segments = chain.segments
        lines = account.lines
        positions = {id(line): number for number, line in enumerate(lines)}
        explained = False
        for number, segment in enumerate(segments):
            rule = _rule_of(segment)
            if rule is None:
                continue
            after = segments[number + 1] if number + 1 < len(segments) else None
            answer, why = Answer.HOLDS, segment.unjudged
            if why is not None:
                answer = Answer.NOT_JUDGED
            elif segment.difference:
                answer = Answer.DOES_NOT_HOLD
                if rule is Rule.CLOSING_BALANCE:
                    if _charged(account, segment):
                        answer, why = Answer.NOT_JUDGED, Why.CHARGES
                    # With no balance between, amounts none of which says which
                    # way it went may only have been added the wrong way.
                    elif (
                        segment.lines
                        and _no_sign_shown(account)
                        and not any(line.balance_column for line in account.lines)
                    ):
                        answer, why = Answer.NOT_JUDGED, Why.DIRECTION
            self._check_segment(rule, segment, chain.view, answer, why)
            if answer is not Answer.DOES_NOT_HOLD:
                explained = False
                continue
            if explained:  # The other side of a balance already named.
                explained = False
                continue
            if (
                after is not None
                and after.start is segment.end
                and segment.end.entry is not None
                and after.fails
                and after.difference == -segment.difference
            ):
                explained = True
                made = _balance_break(segment, chain.view)
            else:
                made = _amount_break(rule, segment, chain.view, lines, positions)
                before = segments[number - 1].end if number else None
                start = segment.start.entry
                # The balance of a line with nothing before it stands alone.
                if before is not segment.start and start and start.kind is Kind.LINE:
                    made = _unconfirmed(made, segment, chain.view)
            self._finding(rule, made, segment, chain.view)

    def _check_segment(
        self,
        rule: Rule,
        segment: _Segment,
        view: int,
        answer: Answer,
        why: Why | None,
    ) -> None:
        end = segment.end
        rows = _rows_of(segment.lines, end.table)
        if end.row is not None and end.row not in rows:
            rows = tuple(sorted((*rows, end.row)))
        self._check(
            rule,
            answer,
            end.place,
            rows,
            () if end.column is None else (end.column,),
            stated=end.balance.shown(end.held, view),
            worked_out=None
            if answer is Answer.NOT_JUDGED
            else end.balance.shown(segment.expected, view),
            why=why,
        )

    def _finding(self, rule: Rule, made: _Break, segment: _Segment, view: int) -> None:
        end = segment.end
        self.findings.append(
            StatementFinding(
                rule=rule,
                element_id=made.at.place.element_id,
                page=made.at.place.page,
                bounding_box=made.at.place.bounding_box,
                rows=made.rows,
                columns=made.columns,
                message=f"{made.message} {_MAY_BE}",
                expected=end.balance.shown(segment.expected, view),
                found=end.balance.shown(end.held, view),
                fits=made.fits,
            )
        )

    def _whole(self, account: Account, chain: _Chain) -> None:
        """Opening balance, plus money in, less money out, is the closing one. It
        sums up what the balances between say line by line, so it is no finding
        of its own."""
        segments = chain.segments
        if chain.split or sum(bool(segment.lines) for segment in segments) < 2:
            return
        start, end = segments[0].start, segments[-1].end
        opens = start.which is Stated.OPENING or (
            start.entry is not None and start.entry.kind is Kind.BALANCE
        )
        if not (chain.sign and opens and end.closing):
            return
        lines = account.lines
        why = next((s.unjudged for s in segments if s.unjudged is not None), None)
        if any(entry.kind is Kind.GAP for entry in account.entries):
            why = Why.NOT_ALL_READ
        worked_out = start.held + _moved(lines, chain.sign)
        whole = _Segment(start, end, lines, chain.sign)
        if why is None and worked_out != end.held and _charged(account, whole):
            why = Why.CHARGES
        answer = Answer.HOLDS if worked_out == end.held else Answer.DOES_NOT_HOLD
        if why is not None:
            answer = Answer.NOT_JUDGED
        self._check(
            Rule.WHOLE_STATEMENT,
            answer,
            end.place,
            (),
            (),
            stated=end.balance.shown(end.held, chain.view),
            worked_out=None
            if why is not None
            else end.balance.shown(worked_out, chain.view),
            why=why,
        )

    def _total(self, account: Account, total: StatedTotal, sign: int) -> None:
        rule = Rule.TOTAL_IN if total.money_in else Rule.TOTAL_OUT
        rows = () if total.row is None else (total.row,)
        columns = () if total.column is None else (total.column,)
        lines = account.lines
        why = None
        if any(entry.kind is Kind.GAP for entry in account.entries):
            why = Why.NOT_ALL_READ
        elif any(line.unreadable for line in lines):
            why = Why.AMOUNT_UNREAD
        if not sign and why is None:
            why = Why.DIRECTION
        if why is not None:
            self._check(
                rule,
                Answer.NOT_JUDGED,
                total.place,
                rows,
                columns,
                stated=str(total.value),
                why=why,
            )
            return
        sums = _sums(lines, total, sign)
        answer = Answer.HOLDS if total.value in sums else Answer.DOES_NOT_HOLD
        self._check(
            rule,
            answer,
            total.place,
            rows,
            columns,
            stated=str(total.value),
            worked_out=str(total.value if answer is Answer.HOLDS else sums[0]),
        )
        if answer is Answer.HOLDS:
            return
        side = "in" if total.money_in else "out"
        self.findings.append(
            StatementFinding(
                rule=rule,
                element_id=total.place.element_id,
                page=total.place.page,
                bounding_box=total.place.bounding_box,
                rows=rows,
                columns=columns,
                message=f"The total of money {side} does not add up: {total.value} is "
                f"stated, but the lines give {sums[0]}. {_MAY_BE}",
                expected=str(sums[0]),
                found=str(total.value),
                fits=None,
            )
        )


# The breaks that one or two faults can make; with more, and fewer balances that
# hold, the reading is doubted and not the document.
_FEW_BREAKS = 2


def _not_read_as_written(chain: _Chain) -> bool:
    failed = sum(segment.fails for segment in chain.segments)
    return failed > max(chain.held, _FEW_BREAKS)


def _sums(lines: Sequence[Entry], total: StatedTotal, sign: int) -> list[Decimal]:
    """What a stated total may be the total of: the lines of its table, those of
    its page, all of the account's, or those up to it."""
    scopes = [
        [
            line
            for line in lines
            if total.table is not None and line.table == total.table
        ],
        list(lines),
        [
            line
            for line in lines
            if line.place is not None and line.place.page == total.place.page
        ],
        [
            line
            for line in lines
            if total.table is not None
            and total.row is not None
            and line.table is not None
            and line.row is not None
            and (line.table, line.row) < (total.table, total.row)
        ],
    ]

    def of(line: Entry) -> Decimal:
        single = sign * line.unsigned
        if total.money_in:
            return line.paid_in + max(single, Decimal(0))
        return line.paid_out + max(-single, Decimal(0))

    return [sum(map(of, scope), Decimal(0)) for scope in scopes if scope]


def _rule_of(segment: _Segment) -> Rule | None:
    """Which rule a segment is, or ``None`` for one that says nothing: two rows
    of a page that give the same balance with no amount between."""
    if segment.end.closing:
        return Rule.CLOSING_BALANCE
    if segment.lines:
        return Rule.RUNNING_BALANCE
    if segment.start.which is Stated.OPENING:
        return Rule.OPENING_BALANCE
    if segment.start.place.page != segment.end.place.page:
        return Rule.PAGE_CARRY
    return Rule.RUNNING_BALANCE if segment.difference else None


def _charged(account: Account, segment: _Segment) -> bool:
    """Whether charges stated apart from the lines make up the difference."""
    charges = account.charges[:_MAX_CHARGES]
    return any(
        sum(some, Decimal(0)) == abs(segment.difference)
        for size in range(1, len(charges) + 1)
        for some in combinations(charges, size)
    )


def _by(change: Decimal) -> str:
    return f"{'plus' if change >= 0 else 'less'} {abs(change)}"


def _sense(segment: _Segment, view: int) -> int:
    """1 if the balances are written rising as money comes in, and -1 if they are
    written as what is owed."""
    return view if segment.end.balance.signed is None else 1


def _sum_said(segment: _Segment, view: int) -> str:
    """``x less y is z, but w is stated``, for the balances of a segment."""
    end = segment.end.balance
    start = segment.start.balance.shown(segment.start.held, view)
    expected = end.shown(segment.expected, view)
    found = end.shown(segment.end.held, view)
    change = _sense(segment, view) * _moved(segment.lines, segment.sign)
    if not segment.lines:
        return (
            f"{expected} comes before it with no amount between, but {found} is stated"
        )
    if len(segment.lines) == 1:
        return f"{start} {_by(change)} is {expected}, but {found} is stated"
    lines = f"the {len(segment.lines)} lines before it"
    if len({line.table for line in segment.lines}) == 1:
        rows = sorted(line.row for line in segment.lines if line.row is not None)
        lines = f"the {len(segment.lines)} lines of rows {rows[0]} to {rows[-1]}"
    return f"{start} and {lines} give {expected}, but {found} is stated"


def _rows_of(lines: Sequence[Entry], table: int | None) -> tuple[int, ...]:
    """The rows of those ``lines`` that are of ``table``, from the top."""
    return tuple(sorted(line.row for line in lines if line.table == table and line.row))


def _columns_of(segment: _Segment) -> tuple[int, ...]:
    end = () if segment.end.column is None else (segment.end.column,)
    amounts = (column for line in segment.lines for column in line.amount_columns)
    return tuple(sorted({*amounts, *end}))


def _balance_fits(segment: _Segment) -> Fits | None:
    found, expected = segment.end.held, segment.expected
    if found == -expected:
        return Fits.SIGN
    if (found < 0) == (expected < 0) and one_digit_apart(found, expected):
        return Fits.WRONG_DIGIT
    return None


_OF_A_BALANCE = {
    Fits.SIGN: " This fits a wrong sign of the balance.",
    Fits.WRONG_DIGIT: " This fits a wrong digit in the balance.",
    None: "",
}


def _balance_break(segment: _Segment, view: int) -> _Break:
    """The balance is the odd one: the next follows from the one worked out."""
    end = segment.end
    fits = _balance_fits(segment)
    expected = end.balance.shown(segment.expected, view)
    message = (
        f"The balance does not add up: {_sum_said(segment, view)}. The balance "
        f"after it follows from {expected}.{_OF_A_BALANCE[fits]}"
    )
    rows = () if end.row is None else (end.row,)
    columns = () if end.column is None else (end.column,)
    return _Break(fits, message, end, rows, columns)


def _unconfirmed(made: _Break, segment: _Segment, view: int) -> _Break:
    """The same, where nothing before the balance it starts from confirms that
    one: it may be the wrong one."""
    start = segment.start
    if not segment.lines:
        return made
    shown = start.balance.shown(start.held, view)
    rows = made.rows
    if start.table == made.at.table and start.row is not None and rows:
        rows = tuple(sorted({start.row, *rows}))
    return replace(
        made,
        fits=None,
        rows=rows,
        message=f"{made.message} Nothing before the {shown} confirms it, so that "
        "balance may be the wrong one.",
    )


def _twice(line: Entry, before: Entry | None) -> bool:
    return before is not None and (
        line.label == before.label
        and line.paid_in == before.paid_in
        and line.paid_out == before.paid_out
        and line.unsigned == before.unsigned
    )


def _amount_break(
    rule: Rule,
    segment: _Segment,
    view: int,
    lines: Sequence[Entry],
    positions: Mapping[int, int],
) -> _Break:
    """An amount is the odd one, or a line is missing or read twice."""
    end = segment.end
    if not segment.lines:
        return _no_lines_break(rule, segment, view)
    what = "closing balance" if rule is Rule.CLOSING_BALANCE else "balance"
    opening = f"The {what} does not add up: {_sum_said(segment, view)}."
    rows = _rows_of(segment.lines, end.table)
    at = end
    if len(segment.lines) == 1:
        position = positions[id(segment.lines[0])]
        fits, hint = _one_line(segment, view, lines, position)
    else:
        fits, hint, line = _among_lines(segment)
        if line is not None and line.row is not None and line.place is not None:
            rows = (line.row,)
            at = _Seen(
                end.held, end.balance, line.place, line.table, line.row, end.column
            )
    if not rows and end.row is not None:
        rows = (end.row,)
    if rule is Rule.CLOSING_BALANCE and at is end and len(segment.lines) > 1:
        # Of a whole statement's lines, none is singled out: the figure that
        # does not agree with them is.
        rows = () if end.row is None else (end.row,)
    columns = _columns_of(segment)
    if at.row is None:
        columns = ()
    return _Break(fits, f"{opening}{hint}", at, rows, columns)


def _one_line(
    segment: _Segment, view: int, lines: Sequence[Entry], position: int
) -> tuple[Fits | None, str]:
    """What fits a break over a single line."""
    [line] = segment.lines
    amount = line.movement(segment.sign)
    needed = amount + segment.difference
    fitting: list[Fits] = []
    neighbours = lines[max(position - 1, 0) : position + 2]
    if segment.difference == -amount and any(
        other is not line and _twice(line, other) and other.balance == line.balance
        for other in neighbours
    ):
        fitting.append(Fits.LINE_TWICE)
    if needed == -amount:
        fitting.append(Fits.SIGN)
    elif (needed < 0) == (amount < 0) and one_digit_apart(needed, amount):
        fitting.append(Fits.WRONG_DIGIT)
    sense = _sense(segment, view)
    if not fitting:
        missing = abs(segment.difference)
        return Fits.LINE_MISSING, (
            f" This fits a line of {missing} missing between it and the balance "
            "before, or an amount that is not as printed."
        )
    # A line read twice leaves nothing for its own amount to be, so no other
    # hint fits it too.
    [fits] = fitting
    change = sense * (segment.end.held - segment.start.held)
    hints = {
        Fits.LINE_TWICE: " This line is like the one next to it: this fits a line "
        "read twice.",
        Fits.SIGN: " It would add up with the amount the other way: this fits a "
        "wrong sign or column.",
        Fits.WRONG_DIGIT: f" The balance {'rises' if change >= 0 else 'falls'} by "
        f"{abs(change)} and the amount read is {abs(amount)}: this fits a wrong "
        "digit.",
    }
    return fits, hints[fits]


def _among_lines(segment: _Segment) -> tuple[Fits | None, str, Entry | None]:
    """What fits a break over several lines, and the one line it singles out."""
    sign, difference = segment.sign, segment.difference
    turned = [
        line
        for line in segment.lines
        if line.movement(sign) and -2 * line.movement(sign) == difference
    ]
    doubled = [
        line
        for before, line in zip(segment.lines, segment.lines[1:], strict=False)
        if line.movement(sign) == -difference and _twice(line, before)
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
    return None, f" The difference is {abs(difference)}.", None


def _no_lines_break(rule: Rule, segment: _Segment, view: int) -> _Break:
    """Two balances with no amount between that are not the same."""
    end = segment.end
    fits = _balance_fits(segment)
    expected = end.balance.shown(segment.expected, view)
    found = end.balance.shown(end.held, view)
    said = {
        Rule.CLOSING_BALANCE: "The closing balance does not add up: "
        f"{found} is stated, but the balance before it is {expected}.",
        Rule.OPENING_BALANCE: "The opening balance does not agree: "
        f"{expected} is stated apart, and the table starts with {found}.",
        Rule.PAGE_CARRY: "The balance does not add up across the page: "
        f"{expected} is left at the end of one page, and {found} starts the next.",
        Rule.RUNNING_BALANCE: f"The balance does not add up: {found} follows "
        f"{expected} with no amount between.",
    }[rule]
    rows = () if end.row is None else (end.row,)
    columns = () if end.column is None else (end.column,)
    return _Break(fits, f"{said}{_OF_A_BALANCE[fits]}", end, rows, columns)
