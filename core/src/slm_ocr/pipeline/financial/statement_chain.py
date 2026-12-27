"""The lines of one table and how their balances follow one another.

**A line is judged only against the row directly above or below it**, and only if
both are read in full. Any other row between them, whatever it is, ends the
chain, and nothing is joined across it. So nothing depends on knowing what a row
of words means.

A reading says what each column of figures does to the balance, and which side an
unmarked balance is on. The balances themselves prove it, and, for each chain,
whether the oldest line or the newest is first.
"""

from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from enum import Enum, auto
from itertools import pairwise, product

from slm_ocr.pipeline.financial.statement_columns import Heading
from slm_ocr.pipeline.financial.statement_rows import Balance, Row

_ZERO = Decimal(0)
# Columns whose part is looked for; of a table with more, those with most figures.
_MAX_SEARCHED = 4


@dataclass(frozen=True)
class Reading:
    view: int
    """1 if an unmarked balance above zero is the holder's money, -1 if it is
    what they owe."""

    parts: Mapping[int, int]
    """For each column, 1 if its figures add to the balance and -1 if they take
    from it."""

    def held(self, balance: Balance | None) -> Decimal:
        assert balance is not None  # noqa: S101
        return balance.held(self.view)

    def movement(self, line: Row) -> Decimal:
        """What a line adds to the holder's money."""
        [figure] = line.figures
        if figure.side:
            return figure.side * abs(figure.value)
        return self.parts[figure.column] * figure.value


class Says(Enum):
    """What a line says against the one before it."""

    FOLLOWS = auto()
    BREAKS = auto()
    STILL = auto()
    """The balance does not move: a total, a memo or a row printed twice."""

    ROUNDING = auto()
    """It differs by one unit in the last place."""


@dataclass(frozen=True)
class Step:
    """A line against the line before it in time."""

    before: Row
    line: Row
    says: Says
    difference: Decimal
    """What the balance moved by, less the amount."""


def _step(reading: Reading, before: Row, line: Row) -> Step:
    after = reading.held(line.balance)
    moved = after - reading.held(before.balance)
    difference = moved - reading.movement(line)
    assert line.balance is not None  # noqa: S101
    unit = Decimal(1).scaleb(int(line.balance.written.as_tuple().exponent))
    if not moved:
        says = Says.STILL
    elif not difference:
        says = Says.FOLLOWS
    else:
        says = Says.ROUNDING if abs(difference) == unit else Says.BREAKS
    return Step(before, line, says, difference)


def _follows(steps: Sequence[Step]) -> int:
    return sum(step.says is Says.FOLLOWS for step in steps)


def _both_ways(reading: Reading, chain: Sequence[Row]) -> tuple[list[Step], ...]:
    """The steps of a chain with its first row the oldest, and with its last."""
    return tuple(
        [_step(reading, before, line) for before, line in pairwise(rows)]
        for rows in (chain, chain[::-1])
    )


def directed(reading: Reading, chain: Sequence[Row]) -> list[Step] | None:
    """The steps of a chain, oldest first; ``None`` if its balances do not tell
    which way it runs."""
    down, up = _both_ways(reading, chain)
    if _follows(down) == _follows(up):
        return None
    return max(down, up, key=_follows)


def chains_of(rows: Sequence[Row]) -> tuple[list[list[Row]], set[int]]:
    """The runs of lines with no other row between them, and the rows that would
    be lines if the mark of their side were not missing."""
    full = [row for row in rows if row.full]
    # A date where the table's lines have dates, so that no undated row of a
    # total or a remark is taken for one.
    dated = 4 * sum(row.dated for row in full) > 3 * len(full)
    lost = _lost_marks(full)
    chains: list[list[Row]] = []
    last = None
    for row in full:
        if row.number in lost or (dated and not row.dated):
            continue
        if last != row.number - 1:
            chains.append([])
        chains[-1].append(row)
        last = row.number
    return chains, lost


def _lost_marks(rows: Sequence[Row]) -> set[int]:
    """The rows with a balance or an amount with no mark, where marks are the
    rule, or go both ways: its side is not known."""
    balances = [row.balance for row in rows if row.balance and row.balance.written]
    marked = [each.signed > 0 for each in balances if each.signed is not None]
    unsure = bool(marked) and (len(set(marked)) == 2 or 2 * len(marked) > len(balances))
    sides: dict[int, list[int]] = {}
    for row in rows:
        [figure] = row.figures
        sides.setdefault(figure.column, []).append(figure.side)
    columns = {
        c for c, found in sides.items() if 2 * sum(map(bool, found)) > len(found)
    }
    return {
        row.number
        for row in rows
        if (
            unsure
            and row.balance is not None
            and row.balance.signed is None
            and row.balance.written
        )
        or (row.figures[0].column in columns and not row.figures[0].side)
    }


def _views(rows: Sequence[Row]) -> tuple[int, ...]:
    """The sides that an unmarked balance can be on. Where the balances of one
    side are marked, those with no mark are on the other."""
    balances = [row.balance for row in rows if row.balance]
    unmarked = [each.written for each in balances if each.signed is None]
    marked = {each.signed > 0 for each in balances if each.signed}
    if len(marked) == 1 and unmarked and min(unmarked) >= 0:
        return (-1 if marked.pop() else 1,)
    return (1, -1)


def _readings(
    rows: Sequence[Row], headings: Mapping[int, Heading]
) -> Iterator[tuple[int, Reading]]:
    """Every reading, with the number of columns it reads against their heading."""
    figures = [row.figures[0].column for row in rows]
    columns = sorted(set(figures), key=figures.count, reverse=True)
    said = {
        column: int(heading)
        for column, heading in headings.items()
        if heading in (Heading.IN, Heading.OUT)
    }
    choices = [
        (said.get(column, 1), -said.get(column, 1))
        for column in columns[:_MAX_SEARCHED]
    ]
    rest = {column: said.get(column, 1) for column in columns[_MAX_SEARCHED:]}
    for view, *parts in product(_views(rows), *choices):
        searched = dict(zip(columns, parts, strict=False))
        against = sum(searched[c] != said[c] for c in searched if c in said)
        yield against, Reading(view, {**rest, **searched})


def read(
    chains: Sequence[Sequence[Row]], headings: Mapping[int, Heading]
) -> tuple[Reading, bool]:
    """The reading under which most lines follow, and whether it has money in and
    money out exchanged. There is at least one line."""
    rows = [row for chain in chains for row in chain]
    scored = [
        (
            sum(max(map(_follows, _both_ways(reading, chain))) for chain in chains),
            -against,
            number,
            reading,
        )
        for number, (against, reading) in enumerate(_readings(rows, headings))
    ]
    _, against, _, reading = max(scored, key=lambda each: (each[0], each[1], -each[2]))
    return reading, against < 0


@dataclass(frozen=True)
class Break:
    """One fault that the steps would make: one step, or two that undo each other,
    as one wrong balance does."""

    steps: tuple[Step, ...]
    bounded: bool
    """Two lines follow on each side of it."""


def breaks(steps: Sequence[Step]) -> Iterator[Break]:
    at = 0
    while at < len(steps):
        if steps[at].says is not Says.BREAKS:
            at += 1
            continue
        end = at + 1
        if (
            end < len(steps)
            and steps[end].says is Says.BREAKS
            and steps[end].difference == -steps[at].difference
        ):
            end += 1
        around = [*steps[max(at - 2, 0) : at], *steps[end : end + 2]]
        yield Break(tuple(steps[at:end]), _follows(around) == 4)
        at = end
