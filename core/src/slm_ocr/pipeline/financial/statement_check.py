"""Whether a statement's lines add up, and what else can be compared with them.

**A mark comes only from the lines.** A balance of a table, proven on that table,
that does not follow from the row before it and its amount is a finding. Nothing
else is. A figure from anywhere else, whether an opening or closing balance, a
total, or the balance of another page, is at most compared, and a difference is
a note.

And a mark is only for **a lone break in a chain that otherwise holds**, which
nothing about the order and kind of the rows explains: a pending, corrected or
repeated row, a row that may not be counted, rows in another order, another
account. Several breaks close together mean the table was not understood, and
none of it is marked.

The sums are ``Decimal``, of what was read; the text is never changed.
"""

import logging
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field, replace
from decimal import Decimal
from itertools import pairwise

from slm_ocr.pipeline.financial import words
from slm_ocr.pipeline.financial.content import Content, Place, content_of
from slm_ocr.pipeline.financial.money import grouped, one_digit_apart
from slm_ocr.pipeline.financial.report import (
    NAMES,
    WHY_NOT,
    AccountFigures,
    Answer,
    Fits,
    NoteKind,
    Rule,
    StatementCheck,
    StatementFinding,
    StatementNote,
    StatementReport,
    Why,
)
from slm_ocr.pipeline.financial.statement_chain import (
    Outcome,
    Proof,
    Reading,
    Segment,
    informational,
    movement_of,
    prove,
    unexplained,
)
from slm_ocr.pipeline.financial.statement_columns import Heading
from slm_ocr.pipeline.financial.statement_figures import Stated, of_something_else
from slm_ocr.pipeline.financial.statement_reading import Document, Sheet, reading_of
from slm_ocr.pipeline.financial.statement_rows import Balance, Row, RowKind
from slm_ocr.result import Result

_log = logging.getLogger(__name__)

_ZERO = Decimal(0)

_MAY_BE = (
    "The document may itself be wrong, a figure may not have been read as "
    "printed, or rows that do not belong together may stand in one table."
)
_COMPARE = "They may belong to different things: compare them."
# Breaks with no more lines than this between them are close together.
_APART = 3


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
        notes=(),
        agreed=(),
        not_looked_at=(),
        not_read=tuple(not_read),
    )


def _report(document: Document) -> StatementReport:
    if document.too_large:
        return _not_judged("the document is too large to be judged", document.not_read)
    running = [sheet for sheet in document.sheets if sheet.running]
    alone = [
        sheet
        for sheet in document.sheets
        if not sheet.running and _opens_and_closes(sheet)
    ]
    if not running and not alone:
        reason = (
            "no table of transactions with a running balance was found, nor one with "
            "its opening and closing balance among its rows"
        )
        if document.schedule:
            reason = (
                "a table of it is a schedule of interest and principal, whose balance "
                "does not move by each row's figures"
            )
        elif document.quantities:
            reason = "a table of it is of quantities or shares"
        return _not_judged(reason, document.not_read)
    if document.unproven_mark:
        return _not_judged(
            "nothing shows whether a mark in its amounts parts thousands or decimals",
            document.not_read,
        )
    checker = _Checker(document.mark)
    for sheet in running:
        checker.sheet(sheet)
    for sheet in alone:
        checker.alone(sheet)
    checker.unused(set(document.sheets) - {*running, *alone})
    checker.outside(document)
    return StatementReport(
        statement=True,
        reason="a table of transactions with a balance"
        if running
        else "a table of transactions between an opening and a closing balance",
        accounts=tuple(checker.accounts()),
        lines=sum(run.lines for run in checker.runs),
        checks=tuple(checker.checks),
        findings=tuple(checker.findings),
        notes=tuple(checker.notes),
        agreed=tuple(sorted(checker.agreed)),
        not_looked_at=tuple(
            dict.fromkeys(
                [
                    *checker.not_looked_at,
                    *(
                        f"a table of pending transactions on page {page}"
                        for page in document.left_out
                    ),
                ]
            )
        ),
        not_read=tuple(document.not_read),
    )


def _opens_and_closes(sheet: Sheet) -> bool:
    kinds = {row.kind for row in sheet.rows if row.balance}
    return {RowKind.START, RowKind.CLOSE} <= kinds and any(
        row.kind is RowKind.LINE for row in sheet.rows
    )


@dataclass
class _Run:
    """Tables whose balances follow one another."""

    sheet: Sheet
    """The last of them."""

    reading: Reading
    proven: bool
    first: Decimal | None
    last: Decimal | None
    brought: bool
    """It starts with a balance brought from before."""

    start: Balance | None
    end: Balance | None
    lines: int = 0
    money_in: Decimal = _ZERO
    money_out: Decimal = _ZERO
    complete: bool = True
    sums: dict[int, Decimal] = field(default_factory=dict[int, Decimal])
    """What each column of its lines adds up to."""

    def shown(self, held: Decimal) -> str:
        balance = self.end or Balance(None, held)
        return balance.shown(held, self.reading.view)

    @property
    def printed(self) -> Decimal | None:
        """The last balance that is printed on a line."""
        return None if self.end is None else self.reading.held(self.end)

    def last_said(self, mark: str | None) -> str:
        assert self.last is not None  # noqa: S101
        gave = grouped(self.shown(self.last), mark)
        if self.printed in (None, self.last):
            return f"The last balance of the lines is {gave}"
        printed = grouped(self.shown(self.printed), mark)
        return (
            f"The last printed balance is {printed} and the rows after it give {gave}"
        )


@dataclass(frozen=True)
class _Judgement:
    segment: Segment
    outcome: Outcome
    answer: Answer
    why: Why | None = None
    column: int | None = None
    """The column that has figures which are not understood."""

    twice: Row | None = None
    """A row that may be printed twice."""


class _Checker:
    def __init__(self, mark: str | None) -> None:
        self.mark = mark
        self.checks: list[StatementCheck] = []
        self.findings: list[StatementFinding] = []
        self.notes: list[StatementNote] = []
        self.agreed: set[NoteKind] = set()
        self.not_looked_at: list[str] = []
        self.runs: list[_Run] = []
        self.alone_figures: list[AccountFigures] = []

    def accounts(self) -> Iterable[AccountFigures]:
        for run in self.runs:
            whole = run.proven and run.complete
            yield AccountFigures(
                lines=run.lines,
                opening=None
                if run.start is None or run.first is None
                else run.start.shown(run.first, run.reading.view),
                closing=None
                if run.printed is None or run.last is None
                else run.shown(run.printed),
                money_in=str(run.money_in) if whole else None,
                money_out=str(run.money_out) if whole else None,
            )
        yield from self.alone_figures

    def note(
        self,
        kind: NoteKind,
        place: Place,
        rows: tuple[int, ...],
        columns: tuple[int, ...],
        stated: str,
        lines_give: str,
        message: str,
    ) -> None:
        self.notes.append(
            StatementNote(
                kind=kind,
                element_id=place.element_id,
                page=place.page,
                bounding_box=place.bounding_box,
                rows=rows,
                columns=columns,
                stated=stated,
                lines_give=lines_give,
                message=message
                if kind is NoteKind.REPEATED_ROW
                else f"{message} {_COMPARE}",
            )
        )

    def sheet(self, sheet: Sheet) -> None:
        headings = dict(sheet.columns.money)
        proof = prove(sheet.rows, headings)
        judged = _judged(proof)
        self._lines(sheet, proof, judged)
        counted, undecided = _counted(sheet, judged)
        run = self._run(sheet, proof)
        complete = (
            proof.why_not is None
            and not undecided
            and not proof.chain.unjudged
            and all(made.answer is Answer.HOLDS for made in judged)
        )
        run.complete &= complete
        run.lines += len(counted)
        readable = proof.why_not is None and not undecided
        readable &= not any(line.unreadable for line in counted)
        self._stated_in_rows(sheet, run, counted, readable, proof.chain.trailing)
        for line in counted:
            moved = movement_of(line, run.reading.parts)
            run.money_in += max(moved, _ZERO)
            run.money_out += max(-moved, _ZERO)
            for figure in line.figures:
                run.sums[figure.column] = run.sums.get(figure.column, _ZERO) + abs(
                    figure.value
                )

    def _run(self, sheet: Sheet, proof: Proof) -> _Run:
        """The run that a table goes on with, or a new one."""
        before = self.runs[-1] if self.runs else None
        alike = before is not None and _alike(before.sheet, sheet)
        reading = proof.reading
        if before is not None and alike and proof.why_not is not None:
            reading = before.reading
        first, last, start, end, brought = _ends(sheet, proof, reading)
        if before is not None and alike and before.last is not None:
            if first == before.last:
                before.sheet, before.last, before.end = sheet, last, end
                before.proven |= proof.why_not is None
                return before
            page = sheet.place.page
            if before.proven and first is not None and page > before.sheet.place.page:
                stated = before.shown(first)
                gave = before.shown(before.last)
                self.note(
                    NoteKind.PAGE_CARRY,
                    sheet.place,
                    (),
                    (),
                    stated,
                    gave,
                    f"The last balance on page {before.sheet.place.page} comes to "
                    f"{grouped(gave, self.mark)}; page {page} starts with "
                    f"{grouped(stated, self.mark)}.",
                )
        run = _Run(
            sheet, reading, proof.why_not is None, first, last, brought, start, end
        )
        self.runs.append(run)
        return run

    def _lines(self, sheet: Sheet, proof: Proof, judged: Sequence[_Judgement]) -> None:
        column = sheet.columns.balance
        assert column is not None  # noqa: S101
        for made in judged:
            end = made.segment.end
            self._check(
                sheet,
                made.answer,
                tuple(sorted(line.number for line in made.segment.lines)),
                (column + 1,),
                lines=_line_count(made),
                stated=_shown(end, made.outcome.after, proof),
                worked_out=None
                if made.answer is Answer.NOT_JUDGED
                else _shown(end, made.outcome.expected, proof),
                why=made.why,
                column=made.column,
            )
            if made.twice:
                row = made.twice.number
                self.note(
                    NoteKind.REPEATED_ROW,
                    sheet.place,
                    (row,),
                    (),
                    _shown(end, made.outcome.after, proof),
                    _shown(end, made.outcome.expected, proof),
                    f"Row {row} may be printed twice: the balances follow without it.",
                )
        for found in _breaks(judged):
            made, at = judged[found[0]], found[0]
            if len(found) > 1:
                finding = _balance_break(sheet, made, proof, self.mark)
            else:
                finding = _amount_break(sheet, made, proof, self.mark)
                before = judged[at - 1].segment if at else None
                # The balance of a line with nothing before it stands alone.
                if (
                    before is None or before.end is not made.segment.start
                ) and made.segment.start.kind is RowKind.LINE:
                    finding = _unconfirmed(finding, made, proof, self.mark)
            self.findings.append(finding)
        for row, why in proof.chain.unjudged:
            self._check(
                sheet,
                Answer.NOT_JUDGED,
                (row.number,),
                tuple(figure.column + 1 for figure in row.figures),
                lines=1,
                why=why,
            )

    def _check(
        self,
        sheet: Sheet,
        answer: Answer,
        rows: tuple[int, ...],
        columns: tuple[int, ...],
        *,
        lines: int,
        stated: str | None = None,
        worked_out: str | None = None,
        why: Why | None = None,
        column: int | None = None,
    ) -> None:
        why_not = None
        if why is not None:
            named = "a column" if column is None else f"column {column}"
            why_not = WHY_NOT[why].format(column=named)
        place = sheet.place
        self.checks.append(
            StatementCheck(
                rule=Rule.RUNNING_BALANCE,
                answer=answer,
                element_id=place.element_id,
                page=place.page,
                bounding_box=place.bounding_box,
                rows=rows,
                columns=columns,
                lines=lines,
                stated=stated,
                worked_out=worked_out,
                why=why,
                why_not=why_not,
            )
        )

    def _stated_in_rows(
        self,
        sheet: Sheet,
        run: _Run,
        counted: Sequence[Row],
        readable: bool,
        trailing: Sequence[Row],
    ) -> None:
        """Compare what a table's own rows state, a closing or carried balance
        or a row of totals, with its lines."""
        headings = dict(sheet.columns.money)
        since: dict[int, Decimal] = {}
        here: dict[int, Decimal] = {}
        day: dict[int, Decimal] = {}
        date = ""
        lines = {line.number for line in counted}
        carried_out = {row.number for row in trailing}
        for row in sheet.rows:
            if row.number in lines:
                if row.date and row.date != date:
                    day, date = {}, row.date
                for figure in row.figures:
                    amount = abs(figure.value)
                    day[figure.column] = day.get(figure.column, _ZERO) + amount
                    since[figure.column] = since.get(figure.column, _ZERO) + amount
                    here[figure.column] = here.get(figure.column, _ZERO) + amount
                continue
            if row.kind is RowKind.CLOSE or row.number in carried_out:
                kind = (
                    NoteKind.CLOSING_BALANCE
                    if row.kind is RowKind.CLOSE
                    else NoteKind.PAGE_CARRY
                )
                if row.balance and run.proven:
                    self._compare_balance(kind, sheet, row, run)
            elif row.kind is RowKind.TOTAL:
                if not readable:
                    self.not_looked_at.append(
                        f"a row of totals on page {sheet.place.page}"
                    )
                    continue
                for figure in row.figures:
                    column = figure.column
                    part = int(headings.get(column, Heading.UNKNOWN))
                    if headings.get(column) is Heading.UNKNOWN:
                        part = run.reading.parts.get(column, 0)
                    if part not in (1, -1):
                        continue
                    kind = NoteKind.TOTAL_IN if part > 0 else NoteKind.TOTAL_OUT
                    # Since the total before, of the table, or of the run.
                    totals = {
                        since.get(column, _ZERO),
                        here.get(column, _ZERO),
                        run.sums.get(column, _ZERO) + here.get(column, _ZERO),
                    }
                    if abs(figure.value) in {*totals, day.get(column, _ZERO)}:
                        self.agreed.add(kind)
                        continue
                    if len(totals) > 1:
                        # Which lines it is of is not clear.
                        self.not_looked_at.append(
                            f"a row of totals on page {sheet.place.page}"
                        )
                        continue
                    [gave] = totals
                    side = "in" if part > 0 else "out"
                    self.note(
                        kind,
                        sheet.place,
                        (row.number,),
                        (column + 1,),
                        str(abs(figure.value)),
                        str(gave),
                        f"The lines give {grouped(str(gave), self.mark)} of money "
                        f"{side}; row {row.number} of totals on page "
                        f"{sheet.place.page} says "
                        f"{grouped(str(abs(figure.value)), self.mark)}.",
                    )
                since = {}

    def _compare_balance(
        self, kind: NoteKind, sheet: Sheet, row: Row, run: _Run
    ) -> None:
        assert row.balance is not None  # noqa: S101
        if run.last is None:
            return
        held = run.reading.held(row.balance)
        if held in (run.last, run.printed):
            self.agreed.add(kind)
            return
        stated = row.balance.shown(held, run.reading.view)
        gave = run.shown(run.last)
        column = sheet.columns.balance
        assert column is not None  # noqa: S101
        self.note(
            kind,
            sheet.place,
            (row.number,),
            (column + 1,),
            stated,
            gave,
            f"{run.last_said(self.mark)}; the row on page {sheet.place.page} says "
            f"{grouped(stated, self.mark)}.",
        )

    def alone(self, sheet: Sheet) -> None:
        """A table with no balance on its lines, and its opening and closing
        balance among its rows: compare them with what the lines come to."""
        opening = next(r for r in sheet.rows if r.kind is RowKind.START and r.balance)
        closing = next(r for r in sheet.rows if r.kind is RowKind.CLOSE and r.balance)
        assert opening.balance is not None  # noqa: S101
        assert closing.balance is not None  # noqa: S101
        lines = [row for row in sheet.rows if row.kind is RowKind.LINE]
        first, last = opening.balance.written, closing.balance.written
        self.alone_figures.append(
            AccountFigures(
                lines=len(lines),
                opening=str(first),
                closing=str(last),
                money_in=None,
                money_out=None,
            )
        )
        net = _net(sheet, lines)
        if net is None:
            self.not_looked_at.append(f"the balances on page {sheet.place.page}")
            return
        # What is owed rises by what is taken, and what is held falls by it.
        either = (first + net, first - net)
        # A balance in the holder's favour is often written with no sign.
        if abs(last) in map(abs, either):
            self.agreed.add(NoteKind.CLOSING_BALANCE)
            return
        gave = min(either, key=lambda each: abs(each - last))
        self.note(
            NoteKind.CLOSING_BALANCE,
            sheet.place,
            (closing.number,),
            (),
            str(last),
            str(gave),
            f"'{opening.label}' and the lines give {grouped(str(gave), self.mark)}; "
            f"'{closing.label}' on page {sheet.place.page} says "
            f"{grouped(str(last), self.mark)}.",
        )

    def unused(self, sheets: Iterable[Sheet]) -> None:
        for sheet in sorted(sheets, key=lambda sheet: sheet.place.page):
            self.not_looked_at.append(
                f"a table of amounts with no balance on page {sheet.place.page}"
            )

    def outside(self, document: Document) -> None:
        """Compare the figures stated apart, where there is one run of lines that
        they can reasonably be of."""
        one = len(self.runs) == 1 and not self.alone_figures
        one &= len(document.numbers) <= 1
        headings = {"", document.title, *(sheet.heading for sheet in document.sheets)}
        for stated in document.stated:
            own = stated.heading in headings or (
                bool(words.OWN_FIGURES.search(stated.heading))
                and not of_something_else(stated.heading)
            )
            name = (
                "a balance whose words do not say which"
                if stated.kind is None
                else NAMES[stated.kind]
            )
            compared = None
            if one and own and not stated.apart and stated.kind is not None:
                compared = self._compare(stated, self.runs[0])
            if not compared:
                self.not_looked_at.append(f"{name} on page {stated.place.page}")

    def _compare(self, stated: Stated, run: _Run) -> bool:
        """Whether ``stated`` could be compared with the lines of ``run``."""
        kind = stated.kind
        assert kind is not None  # noqa: S101
        value = Balance(
            {"CR": abs(stated.value), "DR": -abs(stated.value)}.get(stated.mark),
            stated.value,
        )
        if kind in (NoteKind.TOTAL_IN, NoteKind.TOTAL_OUT):
            if not (run.proven and run.complete):
                return False
            money_in = kind is NoteKind.TOTAL_IN
            gave = run.money_in if money_in else run.money_out
            said, lines_give = str(abs(stated.value)), str(gave)
            agrees = abs(stated.value) == gave
            said_by = grouped(lines_give, self.mark)
            start = f"The lines give {said_by} of money {'in' if money_in else 'out'}"
        else:
            opening = kind is NoteKind.OPENING_BALANCE
            held = run.first if opening else run.last
            # A balance brought from a page before is not the statement's first.
            if not run.proven or held is None or (opening and run.brought):
                return False
            said = value.shown(value.held(run.reading.view), run.reading.view)
            lines_give = run.shown(held)
            agrees = value.held(run.reading.view) == held
            if opening:
                start = (
                    f"The first balance of the lines is "
                    f"{grouped(lines_give, self.mark)}"
                )
            else:
                agrees |= value.held(run.reading.view) == run.printed
                start = run.last_said(self.mark)
        if agrees:
            self.agreed.add(kind)
        else:
            self.note(
                kind,
                stated.place,
                () if stated.row is None else (stated.row,),
                () if stated.column is None else (stated.column,),
                said,
                lines_give,
                f"{start}; '{stated.label}' on page {stated.place.page} says "
                f"{grouped(said, self.mark)}.",
            )
        return True


def _alike(one: Sheet, other: Sheet) -> bool:
    """Whether two tables may be of one account: laid out alike, under the same
    heading and account number."""
    return (one.columns.count, one.columns.balance, one.heading, one.number) == (
        other.columns.count,
        other.columns.balance,
        other.heading,
        other.number,
    )


def _ends(
    sheet: Sheet, proof: Proof, reading: Reading
) -> tuple[Decimal | None, Decimal | None, Balance | None, Balance | None, bool]:
    """What the holder had before a table's first line and after its last, the
    balances that show it, and whether the first is brought from before."""
    segments = proof.chain.segments
    if segments:
        start, end = segments[0].start, segments[-1].end
    else:
        start = end = next(
            row for row in sheet.rows if row.kind is RowKind.LINE and row.balance
        )
    assert start.balance is not None  # noqa: S101
    assert end.balance is not None  # noqa: S101
    first = reading.held(start.balance)
    if start.kind is RowKind.LINE:
        first -= movement_of(start, reading.parts)
    lost = any(why is Why.NOTHING_BEFORE for _, why in proof.chain.unjudged[1:])
    # Lines after the last balance, as on a page that prints one a day, move it
    # all the same.
    open_lines = [row for row, why in proof.chain.unjudged if why is Why.NOTHING_AFTER]
    last = reading.held(end.balance) + sum(
        (movement_of(row, reading.parts) for row in open_lines), _ZERO
    )
    opening = start.balance if start.kind is RowKind.START else None
    return (
        None if lost else first,
        None if any(row.unreadable for row in open_lines) else last,
        opening,
        end.balance,
        start.brought,
    )


def _net(sheet: Sheet, lines: Sequence[Row]) -> Decimal | None:
    """What the lines of a table come to, as its headings and marks say; ``None``
    if they do not say."""
    headings = dict(sheet.columns.money)
    # Where only the credits are marked, the others are debits.
    marked = {figure.side for row in lines for figure in row.figures if figure.side}
    unmarked = -marked.pop() if len(marked) == 1 else 1
    net = _ZERO
    for row in lines:
        if row.unreadable or row.doubtful:
            return None
        for figure in row.figures:
            heading = headings.get(figure.column, Heading.UNKNOWN)
            if heading is Heading.UNKNOWN:
                return None
            if heading is Heading.AMOUNT:
                net += (
                    figure.side * abs(figure.value)
                    if figure.side
                    else unmarked * figure.value
                )
            else:
                net += int(heading) * figure.value
    return net


def _judged(proof: Proof) -> list[_Judgement]:
    """What each segment says, and nothing where it is not fully understood."""
    known = informational(proof)
    judged = [
        _judgement(proof, segment, proof.reading.outcome(segment), known)
        for segment in proof.chain.segments
    ]
    breaks = _breaks(judged)
    close = any(after[0] - before[-1] <= _APART for before, after in pairwise(breaks))
    for found in breaks:
        why, row = (
            (Why.CLUSTER, None)
            if close
            else _explained(proof, [judged[at] for at in found])
        )
        if why is not None:
            for at in found:
                judged[at] = replace(
                    judged[at], answer=Answer.NOT_JUDGED, why=why, twice=row
                )
    return judged


def _breaks(judged: Sequence[_Judgement]) -> list[tuple[int, ...]]:
    """The faults that the failed segments would make: one segment each, or two
    that undo each other, as one wrong balance does."""
    found: list[tuple[int, ...]] = []
    for at, made in enumerate(judged):
        if made.answer is not Answer.DOES_NOT_HOLD:
            continue
        before = judged[at - 1] if found and found[-1] == (at - 1,) else None
        if (
            before is not None
            and before.segment.end is made.segment.start
            and before.outcome.difference == -made.outcome.difference
        ):
            found[-1] = (at - 1, at)
        else:
            found.append((at,))
    return found


def _explained(
    proof: Proof, made: Sequence[_Judgement]
) -> tuple[Why | None, Row | None]:
    """Why a break may be no fault: the order or the count of its rows. With
    it, the row that may be printed twice."""
    if len(made) == 2:
        first, second = (each.segment.end for each in made)
        moved = movement_of(second, proof.reading.parts) - movement_of(
            first, proof.reading.parts
        )
        # The two amounts the other way round, and both balances follow.
        if made[0].outcome.difference == moved:
            return Why.ORDER, None
        return None, None
    [only] = made
    outcome, lines = only.outcome, only.segment.lines
    left_out = [
        (before, line)
        for before, line in zip([only.segment.start, *lines], lines, strict=False)
        if outcome.after - outcome.before
        == outcome.movement - movement_of(line, proof.reading.parts)
    ]
    for before, line in left_out:
        if before.kind is RowKind.LINE and _alike_lines(line, before):
            return Why.TWICE, line
    return (Why.LEFT_OUT, None) if left_out else (None, None)


def _judgement(
    proof: Proof, segment: Segment, outcome: Outcome, known: set[int]
) -> _Judgement:
    def unjudged(why: Why, column: int | None = None) -> _Judgement:
        return _Judgement(segment, outcome, Answer.NOT_JUDGED, why, column)

    if segment.unreadable:
        return unjudged(Why.AMOUNT_UNREAD)
    if segment.unmarked:
        return unjudged(Why.NO_MARK)
    if not outcome.difference:
        return _Judgement(segment, outcome, Answer.HOLDS)
    if segment.points:
        # A balance stated between, that the lines after it go on from.
        lines, point = segment.points[-1]
        onwards = proof.reading.outcome(Segment(point, segment.lines[lines:]))
        if not onwards.difference:
            return _Judgement(segment, onwards, Answer.HOLDS)
        return unjudged(Why.BALANCE_ONLY)
    rows = (segment.start, *segment.lines)
    currencies = {row.currency for row in rows} - {""}
    if segment.broken or len(currencies) > 1:
        return unjudged(Why.SECTION)
    if any(row.pending for row in rows):
        return unjudged(Why.PENDING)
    if any(row.correction for row in rows):
        return unjudged(Why.CORRECTION)
    if proof.why_not is not None:
        return unjudged(proof.why_not)
    if unknown := unexplained(proof, segment, known):
        return unjudged(Why.OTHER_FIGURE, unknown[0] + 1)
    if segment.has_doubt:
        return unjudged(Why.TOTAL_ROW)
    return _Judgement(segment, outcome, Answer.DOES_NOT_HOLD)


def _line_count(made: _Judgement) -> int:
    """The lines a segment covers: not a row that its balances show to be a
    total."""
    total = made.answer is Answer.HOLDS and not made.outcome.with_doubtful
    return sum(not (total and line.doubtful) for line in made.segment.lines)


def _counted(sheet: Sheet, judged: Sequence[_Judgement]) -> tuple[list[Row], bool]:
    """The transaction lines of a table, once the balances have said which rows
    that may be totals are lines, and whether one is left in doubt."""
    lines: set[int] = set()
    totals: set[int] = set()
    for made in judged:
        if made.answer is Answer.HOLDS and made.segment.has_doubt:
            decided = lines if made.outcome.with_doubtful else totals
            decided.update(row.number for row in made.segment.lines if row.doubtful)
    counted = [
        row
        for row in sheet.rows
        if row.kind is RowKind.LINE and row.number not in totals
    ]
    return counted, any(row.doubtful and row.number not in lines for row in counted)


def _shown(row: Row, held: Decimal, proof: Proof) -> str:
    assert row.balance is not None  # noqa: S101
    return row.balance.shown(held, proof.reading.view)


def _finding(
    sheet: Sheet,
    made: _Judgement,
    proof: Proof,
    rows: tuple[int, ...],
    message: str,
    fits: Fits | None,
) -> StatementFinding:
    end = made.segment.end
    column = sheet.columns.balance
    assert column is not None  # noqa: S101
    amounts = (f.column + 1 for line in made.segment.lines for f in line.figures)
    place = sheet.place
    return StatementFinding(
        rule=Rule.RUNNING_BALANCE,
        element_id=place.element_id,
        page=place.page,
        bounding_box=place.bounding_box,
        rows=rows,
        columns=tuple(sorted({*amounts, column + 1})),
        message=f"{message} {_MAY_BE}",
        expected=_shown(end, made.outcome.expected, proof),
        found=_shown(end, made.outcome.after, proof),
        fits=fits,
    )


def _sum_said(made: _Judgement, proof: Proof, mark: str | None) -> str:
    """``x less y is z, but w is stated``, for the balances of a segment."""
    outcome, lines = made.outcome, made.segment.lines
    start = _shown(made.segment.start, outcome.before, proof)
    expected = _shown(made.segment.end, outcome.expected, proof)
    found = _shown(made.segment.end, outcome.after, proof)
    # Balances written as what is owed rise as money goes out.
    end = made.segment.end.balance
    sense = proof.reading.view if end and end.signed is None else 1
    change = sense * outcome.movement
    if len(lines) == 1:
        by = f"{'plus' if change >= 0 else 'less'} {abs(change)}"
        return grouped(f"{start} {by} is {expected}, but {found} is stated", mark)
    rows = sorted(line.number for line in lines)
    said = (start, expected, found)
    start, expected, found = (grouped(each, mark) for each in said)
    return (
        f"{start} and the {len(lines)} lines of rows {rows[0]} to {rows[-1]} give "
        f"{expected}, but {found} is stated"
    )


def _unclear(difference: Decimal, mark: str | None) -> str:
    said = grouped(str(abs(difference)), mark)
    return f" The difference is {said}; what causes it is not clear."


def _balance_break(
    sheet: Sheet, made: _Judgement, proof: Proof, mark: str | None
) -> StatementFinding:
    """The balance is the odd one: the next follows from the one worked out."""
    found, expected = made.outcome.after, made.outcome.expected
    fits, hint = None, _unclear(made.outcome.difference, mark)
    if found == -expected:
        fits, hint = Fits.SIGN_OR_COLUMN, " This fits a wrong sign of the balance."
    elif (
        found
        and expected
        and (found < 0) == (expected < 0)
        and one_digit_apart(found, expected)
    ):
        fits, hint = Fits.WRONG_DIGIT, " This fits a wrong digit in the balance."
    end = made.segment.end
    message = (
        f"The balance does not add up: {_sum_said(made, proof, mark)}. The balance "
        f"after it follows from {grouped(_shown(end, expected, proof), mark)}.{hint}"
    )
    return _finding(sheet, made, proof, (end.number,), message, fits)


def _alike_lines(line: Row, before: Row) -> bool:
    return line.label == before.label and line.figures == before.figures


def _amount_break(
    sheet: Sheet, made: _Judgement, proof: Proof, mark: str | None
) -> StatementFinding:
    """An amount is the odd one, or a line is missing."""
    lines, difference = made.segment.lines, made.outcome.difference
    message = f"The balance does not add up: {_sum_said(made, proof, mark)}."
    rows = tuple(sorted(line.number for line in lines))
    fits, hint = None, _unclear(difference, mark)
    moved = [movement_of(line, proof.reading.parts) for line in lines]
    turned = [
        line
        for line, amount in zip(lines, moved, strict=True)
        if amount and -2 * amount == difference
    ]
    if len(turned) == 1:
        fits, rows = Fits.SIGN_OR_COLUMN, (turned[0].number,)
        hint = (
            f" Row {turned[0].number} the other way round would make it add up: this "
            "fits a wrong sign or column."
        )
    elif len(lines) == 1:
        amount, needed = moved[0], moved[0] + difference
        if (
            amount
            and needed
            and (needed < 0) == (amount < 0)
            and one_digit_apart(needed, amount)
        ):
            fits = Fits.WRONG_DIGIT
            change = made.outcome.after - made.outcome.before
            hint = (
                f" The balance moves by {grouped(str(abs(change)), mark)} and the "
                f"amount read is {grouped(str(abs(amount)), mark)}: this fits a wrong "
                "digit."
            )
    return _finding(sheet, made, proof, rows, message + hint, fits)


def _unconfirmed(
    found: StatementFinding, made: _Judgement, proof: Proof, mark: str | None
) -> StatementFinding:
    """The same, where nothing before the balance it starts from confirms that
    one: it may be the wrong one."""
    start = made.segment.start
    shown = grouped(_shown(start, made.outcome.before, proof), mark)
    return found.model_copy(
        update={
            "fits": None,
            "rows": tuple(sorted({start.number, *found.rows})),
            "message": f"{found.message} Nothing before the {shown} confirms it, so "
            "that balance may be the wrong one.",
        }
    )
