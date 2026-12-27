"""Whether the lines of a statement follow from one another.

**A mark comes only from the lines**: a line whose balance does not follow from
the line directly before it and its amount, with two lines that do follow on each
side. Everything else is at most a note: an opening or closing balance stated
apart, and a row that may be printed twice.

The sums are ``Decimal``, of what was read; the text is never changed.
"""

import logging
from collections.abc import Sequence
from decimal import Decimal

from slm_ocr.pipeline.financial.content import Content, Place, content_of
from slm_ocr.pipeline.financial.money import grouped, one_digit_apart
from slm_ocr.pipeline.financial.report import (
    NAMES,
    WHY_NOT,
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
    Break,
    Reading,
    Says,
    Step,
    breaks,
    chains_of,
    directed,
    read,
)
from slm_ocr.pipeline.financial.statement_columns import Heading
from slm_ocr.pipeline.financial.statement_figures import Stated, label_of
from slm_ocr.pipeline.financial.statement_reading import Document, Sheet, reading_of
from slm_ocr.pipeline.financial.statement_rows import Balance, Row
from slm_ocr.result import Result

_log = logging.getLogger(__name__)

_MAY_BE = (
    "The document may itself be wrong, a figure may not have been read as "
    "printed, or rows that do not belong together may stand in one table."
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
    sheets = [s for s in document.sheets if any(row.full for row in s.rows)]
    if not sheets:
        return _not_judged(
            "no table of transactions with a running balance was found",
            document.not_read,
        )
    if document.unproven_mark:
        return _not_judged(
            "nothing shows whether a mark in its amounts parts thousands or decimals",
            document.not_read,
        )
    checker = _Checker(document.mark)
    for sheet in sheets:
        checker.sheet(sheet)
    agreed, not_looked_at = checker.compare(sheets, document.stated)
    others = [s for s in document.sheets if s not in sheets]
    pages = [*document.no_balance, *(sheet.place.page for sheet in others)]
    not_looked_at += (
        f"a table of amounts with no balance on page {page}" for page in sorted(pages)
    )
    return StatementReport(
        statement=True,
        reason="a table of transactions with a running balance",
        lines=len(checker.checks),
        checks=tuple(checker.checks),
        findings=tuple(checker.findings),
        notes=tuple(checker.notes),
        agreed=tuple(agreed),
        not_looked_at=tuple(dict.fromkeys(not_looked_at)),
        not_read=tuple(document.not_read),
    )


def _unfull(row: Row, lost: set[int]) -> Why:
    """Why a row with an amount is no line of a chain."""
    if row.unread:
        return Why.AMOUNT_UNREAD
    if row.balance is None:
        return Why.NO_BALANCE
    if len(row.figures) > 1:
        return Why.SEVERAL_AMOUNTS
    return Why.NO_MARK if row.number in lost else Why.NO_DATE


class _Checker:
    def __init__(self, mark: str | None) -> None:
        self.mark = mark
        self.checks: list[StatementCheck] = []
        self.findings: list[StatementFinding] = []
        self.notes: list[StatementNote] = []
        self.ends: list[tuple[Sheet, Reading, list[Step] | None]] = []
        """Each table, how it was read and, where all its lines follow one
        another in one run, its steps."""

    def said(self, shown: str) -> str:
        return grouped(shown, self.mark)

    def sheet(self, sheet: Sheet) -> None:
        chains, lost = chains_of(sheet.rows)
        in_chain = {row.number for chain in chains for row in chain}
        for row in sheet.rows:
            if row.amounts and row.number not in in_chain:
                self.check(sheet, row, why=_unfull(row, lost))
        reading, exchanged = read(chains, dict(sheet.columns.money))
        runs = [(chain, directed(reading, chain)) for chain in chains]
        signed = {f.column for row in sheet.rows for f in row.figures if f.value < 0}
        for chain, steps in runs:
            if steps is None or exchanged:
                why = Why.EXCHANGED if exchanged else Why.DIRECTION
                if len(chain) == 1:
                    why = Why.NO_LINE_BEFORE
                for row in chain:
                    self.check(sheet, row, why=why)
                continue
            self.chain(sheet, reading, steps, signed)
        # A line that is no part of the one run would change what it comes to.
        whole = len(runs) == 1 and not exchanged
        whole = whole and all(
            row.number in in_chain for row in sheet.rows if row.amounts
        )
        self.ends.append((sheet, reading, runs[0][1] if whole else None))

    def chain(
        self, sheet: Sheet, reading: Reading, steps: list[Step], signed: set[int]
    ) -> None:
        self.check(sheet, steps[0].before, why=Why.NO_LINE_BEFORE)
        marked: dict[int, Why | None] = {}
        headings = dict(sheet.columns.money)
        for fault in breaks(steps):
            why = None if fault.bounded else Why.AROUND
            step = fault.steps[0]
            [figure] = step.line.figures
            # A column headed neither money in nor out, with no amount in it
            # below zero: its side may be written somewhere that was not read.
            if (
                len(fault.steps) == 1
                and step.difference == -2 * reading.movement(step.line)
                and not figure.side
                and headings[figure.column] not in (Heading.IN, Heading.OUT)
                and figure.column not in signed
            ):
                why = Why.NO_SIDE
            for step in fault.steps:
                marked[step.line.number] = why
            if why is None:
                self.find(sheet, reading, fault)
        for step in steps:
            number = step.line.number
            if step.says is Says.FOLLOWS:
                self.check(sheet, step.line, reading, step)
            elif step.says is Says.BREAKS:
                self.check(sheet, step.line, reading, step, why=marked[number])
            else:
                still = step.says is Says.STILL
                why = Why.NOT_MOVED if still else Why.ROUNDING
                self.check(sheet, step.line, why=why)
                if still and step.line.text == step.before.text:
                    self.repeated(sheet, reading, step)

    def check(
        self,
        sheet: Sheet,
        row: Row,
        reading: Reading | None = None,
        step: Step | None = None,
        *,
        why: Why | None = None,
    ) -> None:
        stated_as = worked_out = None
        answer = Answer.NOT_JUDGED
        if reading and step:
            stated_as = _shown(reading, step.line, reading.held(step.line.balance))
            if not why:
                expected = reading.held(step.line.balance) - step.difference
                worked_out = _shown(reading, step.line, expected)
                answer = Answer.DOES_NOT_HOLD if step.difference else Answer.HOLDS
        place = sheet.place
        self.checks.append(
            StatementCheck(
                rule=Rule.RUNNING_BALANCE,
                answer=answer,
                element_id=place.element_id,
                page=place.page,
                bounding_box=place.bounding_box,
                rows=(row.number,),
                columns=(sheet.columns.balance + 1,),
                stated=stated_as,
                worked_out=worked_out,
                why=why,
                why_not=WHY_NOT[why] if why else None,
            )
        )

    def repeated(self, sheet: Sheet, reading: Reading, step: Step) -> None:
        shown = _shown(reading, step.line, reading.held(step.line.balance))
        number = step.line.number
        self.note(
            NoteKind.REPEATED_ROW,
            sheet.place,
            number,
            None,
            shown,
            shown,
            f"Row {number} may be printed twice: it is like the row next to it, "
            "balance and all.",
        )

    def note(
        self,
        kind: NoteKind,
        place: Place,
        row: int | None,
        column: int | None,
        stated_as: str,
        lines_give: str,
        message: str,
    ) -> None:
        self.notes.append(
            StatementNote(
                kind=kind,
                element_id=place.element_id,
                page=place.page,
                bounding_box=place.bounding_box,
                rows=() if row is None else (row,),
                columns=() if column is None else (column,),
                stated=stated_as,
                lines_give=lines_give,
                message=message,
            )
        )

    def find(self, sheet: Sheet, reading: Reading, fault: Break) -> None:
        step = fault.steps[0]
        line, difference = step.line, step.difference
        after = reading.held(line.balance)
        expected, found = after - difference, after
        start = self.said(_shown(reading, line, reading.held(step.before.balance)))
        worked = self.said(_shown(reading, line, expected))
        written = self.said(_shown(reading, line, found))
        # Balances written as what is owed rise as money goes out.
        assert line.balance is not None  # noqa: S101
        sense = reading.view if line.balance.signed is None else 1
        moved = reading.movement(line)
        by = "plus" if sense * moved >= 0 else "less"
        amount = self.said(str(abs(moved)))
        message = (
            f"The balance does not add up: {start} {by} {amount} is {worked}, but "
            f"{written} is stated."
        )
        fits = None
        unclear = (
            f" The difference is {self.said(str(abs(difference)))}; what causes it "
            "is not clear."
        )
        if len(fault.steps) > 1:
            # The next line follows from the balance worked out.
            message += f" The line after it follows from {worked}."
            if found == -expected:
                fits = Fits.SIGN_OR_COLUMN
                unclear = " This fits a wrong sign of the balance."
            elif (found < 0) == (expected < 0) and one_digit_apart(found, expected):
                fits = Fits.WRONG_DIGIT
                unclear = " This fits a wrong digit in the balance."
        elif difference == -2 * moved:
            fits = Fits.SIGN_OR_COLUMN
            unclear = (
                " The amount the other way round would make it add up: this fits a "
                "wrong sign or column."
            )
        else:
            needed = moved + difference
            if (needed < 0) == (moved < 0) and one_digit_apart(needed, moved):
                fits = Fits.WRONG_DIGIT
                unclear = (
                    f" The balance moves by {self.said(str(abs(needed)))} and the "
                    f"amount read is {amount}: this fits a wrong digit."
                )
        place = sheet.place
        [figure] = line.figures
        self.findings.append(
            StatementFinding(
                rule=Rule.RUNNING_BALANCE,
                element_id=place.element_id,
                page=place.page,
                bounding_box=place.bounding_box,
                rows=(line.number,),
                columns=tuple(sorted({figure.column + 1, sheet.columns.balance + 1})),
                message=f"{message}{unclear} {_MAY_BE}",
                expected=_shown(reading, line, expected),
                found=_shown(reading, line, found),
                fits=fits,
            )
        )

    def compare(
        self, sheets: Sequence[Sheet], apart: Sequence[Stated]
    ) -> tuple[list[NoteKind], list[str]]:
        """Compare the balances stated apart with the ends of the lines: only
        for one table, all of whose lines are one run. Gives the figures that
        agree and what was not looked at."""
        figures = [*apart, *(f for sheet in sheets for f in _in_rows(sheet))]
        kinds = sorted({figure.kind for figure in figures})
        sheet, reading, steps = self.ends[0] if len(self.ends) == 1 else (None,) * 3
        if sheet is None or reading is None or not steps or len(sheets) != 1:
            return [], [
                f"the {NAMES[kind]} on page {figure.place.page}"
                for kind in kinds
                for figure in figures
                if figure.kind is kind
            ]
        agreed: list[NoteKind] = []
        first = steps[0].before
        last = steps[-1].line
        for kind in kinds:
            line = first if kind is NoteKind.OPENING_BALANCE else last
            held = reading.held(line.balance)
            which = "last"
            if kind is NoteKind.OPENING_BALANCE:
                held -= reading.movement(line)
                which = "first"
            mine = [figure for figure in figures if figure.kind is kind]
            if any(_held(figure, reading) == held for figure in mine):
                agreed.append(kind)
                continue
            other = mine[0]
            gave = _shown(reading, line, held)
            written = _shown(reading, line, _held(other, reading))
            of_lines = "the lines start from" if which == "first" else "they end at"
            self.note(
                kind,
                other.place,
                other.row,
                other.column,
                written,
                gave,
                f"By the {which} line, {of_lines} {self.said(gave)}; "
                f"'{other.label}' on page {other.place.page} says "
                f"{self.said(written)}. They may belong to different things: "
                "compare them.",
            )
        return agreed, []


def _shown(reading: Reading, line: Row, held: Decimal) -> str:
    assert line.balance is not None  # noqa: S101
    return line.balance.shown(held, reading.view)


def _held(figure: Stated, reading: Reading) -> Decimal:
    signed = {"CR": abs(figure.value), "DR": -abs(figure.value)}.get(figure.mark)
    return Balance(signed, figure.value).held(reading.view)


def _in_rows(sheet: Sheet) -> list[Stated]:
    """The balances that rows of a table state under a label, with no amount of
    their own."""
    found: list[Stated] = []
    for row in sheet.rows:
        if row.balance is None or row.amounts or (kind := label_of(row.label)) is None:
            continue
        signed = row.balance.signed
        mark = "" if signed is None else "CR" if signed > 0 else "DR"
        label = row.label.strip(" :")
        column = sheet.columns.balance + 1
        written = row.balance.written
        place = sheet.place
        found.append(Stated(kind, written, mark, label, place, row.number, column))
    return found
