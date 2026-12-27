"""One table's balances in the order they run, and the reading of its columns.

A segment is two balances and the lines between them. A reading says which side
an unmarked balance is on and what each column of figures does to the balance:
adds, takes away or nothing. The running balances prove it. It is proven if
nearly all balances of the table follow under it, and under no other reading
does one follow that does not follow under it.
"""

from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from itertools import product

from slm_ocr.pipeline.financial.report import Why
from slm_ocr.pipeline.financial.statement_columns import Heading
from slm_ocr.pipeline.financial.statement_rows import Balance, Row, RowKind

_ZERO = Decimal(0)
# Columns whose part is looked for; of a table with more, those with most figures.
_MAX_SEARCHED = 4
# The balances on which the readings are compared, so that a long table takes no
# longer to understand than a short one.
_SAMPLE = 500


def movement_of(line: Row, parts: Mapping[int, int]) -> Decimal:
    """What a line adds to the holder's money under ``parts``."""
    return sum(
        (
            figure.side * abs(figure.value)
            if figure.side
            else parts[figure.column] * figure.value
            for figure in line.figures
            if parts.get(figure.column)
        ),
        _ZERO,
    )


@dataclass
class _Sums:
    """What some lines add up to, column by column."""

    unmarked: dict[int, Decimal] = field(default_factory=dict[int, Decimal])
    marked: dict[int, Decimal] = field(default_factory=dict[int, Decimal])

    def add(self, line: Row) -> None:
        for figure in line.figures:
            into = self.marked if figure.side else self.unmarked
            value = figure.side * abs(figure.value) if figure.side else figure.value
            into[figure.column] = into.get(figure.column, _ZERO) + value

    def under(self, parts: Mapping[int, int]) -> Decimal:
        return sum(
            (parts.get(c, 0) * value for c, value in self.unmarked.items()), _ZERO
        ) + sum((v for c, v in self.marked.items() if parts.get(c, 0)), _ZERO)


@dataclass(eq=False)
class Segment:
    """Two balances and the lines between them."""

    start: Row
    lines: list[Row]
    """The last of them has the balance the segment ends with."""

    unmarked: bool = False
    """A figure of it lacks the mark of its side, where the others have one."""

    points: list[tuple[int, Row]] = field(default_factory=list[tuple[int, Row]])
    """Balances stated with no amount between, each with the lines before it."""

    broken: bool = False
    """Words between say that the lines may be of something else."""

    def __post_init__(self) -> None:
        self.sure = _Sums()
        self.doubtful = _Sums()
        self.columns: set[int] = set()
        for line in self.lines:
            (self.doubtful if line.doubtful else self.sure).add(line)
            if not line.doubtful:
                self.columns.update(f.column for f in line.figures)
        self.unreadable = any(line.unreadable for line in self.lines)
        self.has_doubt = any(line.doubtful for line in self.lines)

    @property
    def end(self) -> Row:
        return self.lines[-1]


@dataclass(frozen=True)
class Outcome:
    """A segment under a reading."""

    before: Decimal
    """What the holder had at the start, and at the end."""

    after: Decimal
    movement: Decimal
    with_doubtful: bool
    """Rows that looked like totals are lines after all."""

    @property
    def expected(self) -> Decimal:
        return self.before + self.movement

    @property
    def difference(self) -> Decimal:
        return self.after - self.expected


def _balance(row: Row) -> Balance:
    assert row.balance is not None  # noqa: S101
    return row.balance


@dataclass(frozen=True)
class Reading:
    view: int
    """1 if an unmarked balance above zero is the holder's money, -1 if it is
    what they owe."""

    parts: Mapping[int, int]
    """For each column, 1 if its figures add to the balance, -1 if they take from
    it and 0 if they do neither."""

    def held(self, balance: Balance) -> Decimal:
        return balance.held(self.view)

    def outcome(self, segment: Segment) -> Outcome:
        before = self.held(_balance(segment.start))
        after = self.held(_balance(segment.end))
        movement = segment.sure.under(self.parts)
        with_doubtful = False
        if segment.has_doubt and after - before != movement:
            every = movement + segment.doubtful.under(self.parts)
            if after - before == every:
                movement, with_doubtful = every, True
        return Outcome(before, after, movement, with_doubtful)


@dataclass
class Chain:
    """A table's balances in the order they run."""

    segments: list[Segment] = field(default_factory=list[Segment])
    unjudged: list[tuple[Row, Why]] = field(default_factory=list[tuple[Row, Why]])
    trailing: list[Row] = field(default_factory=list[Row])
    """Balances carried out of the table, with no line after them."""


def _unsure(rows: Sequence[Row]) -> tuple[bool, set[int]]:
    """Whether a balance with no mark has no known side, and the columns whose
    amounts with no mark have none: where marks are the rule, or go both ways."""
    balances = [row.balance for row in rows if row.balance and row.balance.written]
    marked = [each.signed > 0 for each in balances if each.signed is not None]
    unsure = len(set(marked)) == 2 or 2 * len(marked) > len(balances)
    sides: dict[int, list[int]] = {}
    for row in rows:
        for figure in row.figures:
            sides.setdefault(figure.column, []).append(figure.side)
    columns = {
        column
        for column, found in sides.items()
        if 2 * sum(map(bool, found)) > len(found)
    }
    return bool(marked) and unsure, columns


def chain_of(rows: Sequence[Row], *, reverse: bool) -> Chain:
    chain = Chain()
    unsure_balance, unsure_columns = _unsure(rows)

    def lost(row: Row) -> bool:
        balance = _balance(row)
        return unsure_balance and balance.signed is None and bool(balance.written)

    before: Row | None = None
    pending: list[Row] = []
    carried: list[Row] = []
    points: list[tuple[int, Row]] = []
    broken = False
    for row in rows[::-1] if reverse else rows:
        if row.kind is RowKind.START:
            if row.balance:
                chain.unjudged += ((line, Why.NOTHING_AFTER) for line in pending)
                # A carried balance that is not the one the lines ended with.
                broken = False
                if before is not None and not pending:
                    broken = _balance(before).written != row.balance.written
                before, pending, points = row, [], []
                carried.append(row)
            continue
        broken |= row.kind is RowKind.BREAK
        if row.kind in (RowKind.BALANCE, RowKind.CLOSE) and row.balance:
            points.append((len(pending), row))
        if row.kind is not RowKind.LINE:
            continue
        carried = []
        pending.append(row)
        if row.balance is None:
            if row.balance_unreadable:
                chain.unjudged.append((row, Why.BALANCE_UNREAD))
            continue
        if before is None:
            chain.unjudged += ((line, Why.NOTHING_BEFORE) for line in pending)
        else:
            unmarked = lost(before) or lost(row)
            unmarked |= any(
                figure.column in unsure_columns and not figure.side
                for line in pending
                for figure in line.figures
            )
            chain.segments.append(Segment(before, pending, unmarked, points, broken))
        before, pending, points, broken = row, [], [], False
    chain.unjudged += ((line, Why.NOTHING_AFTER) for line in pending)
    chain.trailing = carried if chain.segments else []
    return chain


def _views(rows: Sequence[Row]) -> tuple[int, ...]:
    """The sides that an unmarked balance can be on. Where the balances of one
    side are marked, those with no mark are on the other."""
    balances = [row.balance for row in rows if row.balance]
    unmarked = [each.written for each in balances if each.signed is None]
    marked = {each.signed > 0 for each in balances if each.signed}
    if len(marked) == 1 and unmarked and min(unmarked) >= 0:
        return (-1 if marked.pop() else 1,)
    return (1, -1)


def _columns(rows: Sequence[Row]) -> list[int]:
    """The columns with figures on the lines, those with most first."""
    counted = Counter(
        f.column for row in rows if row.kind is RowKind.LINE for f in row.figures
    )
    return [column for column, _ in counted.most_common()]


def suggested(rows: Sequence[Row], headings: Mapping[int, Heading]) -> Reading:
    """The reading that the headings suggest. A column of amounts is as written."""
    parts = {
        column: 1
        if headings.get(column) is Heading.AMOUNT
        else int(headings.get(column, Heading.UNKNOWN))
        for column in _columns(rows)
    }
    return Reading(_views(rows)[0], parts)


def _readings(
    rows: Sequence[Row], headings: Mapping[int, Heading]
) -> Iterable[Reading]:
    """Every reading, the suggested one first and those near it before those far
    from it."""
    base = suggested(rows, headings)
    searched = list(base.parts)[:_MAX_SEARCHED]
    fixed = dict.fromkeys(list(base.parts)[_MAX_SEARCHED:], 0)
    choices = [
        sorted((1, -1, 0), key=lambda part: part != base.parts[column])
        for column in searched
    ]
    combined = sorted(
        product(_views(rows), *choices),
        key=lambda found: (
            sum(
                part != base.parts[column]
                for column, part in zip(searched, found[1:], strict=True)
            ),
            found[0] != base.view,
        ),
    )
    for view, *parts in combined:
        yield Reading(view, {**fixed, **dict(zip(searched, parts, strict=True))})


@dataclass(frozen=True)
class _Scored:
    held: int
    failed: int
    breaks: int
    """Faults that would make the failed balances: two that undo each other are
    one."""

    pairs: frozenset[tuple[int, int]]
    """The balances that follow, each with the one before."""

    @property
    def proves(self) -> bool:
        """Nearly all follow: about nine in ten, or all but one of a few."""
        return self.held >= max(2, 2 * self.breaks) and self.breaks <= max(
            1, (self.held + self.failed) // 10
        )


def _score(segments: Sequence[Segment], reading: Reading) -> _Scored:
    held = failed = breaks = 0
    pairs: list[tuple[int, int]] = []
    undone = None
    for segment in segments:
        if segment.unreadable or segment.unmarked:
            continue
        outcome = reading.outcome(segment)
        if not outcome.difference:
            held += 1
            first, second = sorted((segment.start.number, segment.end.number))
            pairs.append((first, second))
            undone = None
        # One that something explains says nothing of the reading.
        elif not segment.points and not segment.broken:
            failed += 1
            breaks += outcome.difference != undone
            undone = -outcome.difference
    return _Scored(held, failed, breaks, frozenset(pairs))


def _only_drops(other: Reading, best: Reading) -> bool:
    """Whether ``other`` is ``best`` with columns left out and nothing else: that
    is to pass over figures, not to read them another way."""
    # A reading and its mirror, sides and parts both turned round, are one.
    turned = other.view * best.view
    differ = [
        column
        for column, part in best.parts.items()
        if turned * other.parts.get(column, 0) != part
    ]
    return bool(differ) and not any(other.parts.get(column) for column in differ)


@dataclass
class Proof:
    """A chain read one way, and how far its balances bear it out."""

    chain: Chain
    reading: Reading
    why_not: Why | None
    """Why a balance that does not follow under it says nothing; ``None`` if the
    reading is proven."""


def prove(rows: Sequence[Row], headings: Mapping[int, Heading]) -> Proof:
    """The reading under which most balances follow, oldest or newest line first,
    and whether they are enough to tell."""
    chains = [chain_of(rows, reverse=reverse) for reverse in (False, True)]
    scored = [
        (_score(chain.segments[:_SAMPLE], reading), number, reading)
        for number, chain in enumerate(chains)
        for reading in _readings(rows, headings)
    ]
    # Where as many follow, the order that joins more balances is the likelier.
    best, number, reading = max(
        scored,
        key=lambda each: (each[0].held, len(chains[each[1]].segments), -each[1]),
    )
    chain = chains[number]
    why_not = None
    if not _score(chain.segments, reading).proves:
        why_not = Why.UNPROVEN
    elif any(
        other.proves and other.pairs - best.pairs and not _only_drops(said, reading)
        for other, _, said in scored
    ):
        why_not = Why.AMBIGUOUS
    return Proof(chain, reading, why_not)


def informational(proof: Proof) -> set[int]:
    """The columns that the balances show to play no part: figures of theirs
    stand between balances that follow without them, twice or more."""
    seen = Counter(
        column
        for segment in proof.chain.segments
        if not segment.unreadable and not proof.reading.outcome(segment).difference
        for column in segment.columns
        if not proof.reading.parts.get(column)
    )
    return {column for column, count in seen.items() if count >= 2}


def unexplained(proof: Proof, segment: Segment, known: set[int]) -> Sequence[int]:
    """The columns with a figure between the balances of ``segment`` that the
    reading gives no part to and that are not shown to have none."""
    return sorted(
        column
        for column in segment.columns
        if not proof.reading.parts.get(column) and column not in known
    )
