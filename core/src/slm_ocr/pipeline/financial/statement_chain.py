"""An account as a chain of balances, and the readings of its columns.

A segment is two balances and the lines between them. A reading says which side
an unmarked balance is on and what each column of figures does to the balance:
adds, takes away or nothing. The headings suggest one; the running balances prove
it. It is proven if nearly all balances hold under it, and under no other
reading does one hold that does not hold under it.
"""

from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from itertools import product

from slm_ocr.pipeline.financial.content import Place
from slm_ocr.pipeline.financial.report import Why
from slm_ocr.pipeline.financial.statement_columns import Heading
from slm_ocr.pipeline.financial.statement_reading import (
    Account,
    Balance,
    Entry,
    Kind,
    Stated,
    StatedBalance,
)

_ZERO = Decimal(0)

# Columns whose part is looked for; of a table with more, those with most figures.
_MAX_SEARCHED = 4
# The balances on which the readings are compared, so that a long statement takes
# no longer to understand than a short one.
_SAMPLE = 500


@dataclass(frozen=True)
class Seen:
    """A balance at its place in the order the account ran."""

    balance: Balance
    place: Place
    table: int | None = None
    row: int | None = None
    column: int | None = None
    entry: Entry | None = None
    which: Stated | None = None
    tied: bool = True
    """It can be a balance of this account only."""

    vague: bool = False

    @property
    def closing(self) -> bool:
        return self.which is Stated.CLOSING or (
            self.entry is not None and self.entry.closing
        )


def _seen_entry(entry: Entry, balance: Balance) -> Seen:
    assert entry.place is not None  # noqa: S101
    return Seen(
        balance, entry.place, entry.table, entry.row, entry.balance_column, entry
    )


def _seen_stated(stated: StatedBalance) -> Seen:
    return Seen(
        stated.balance,
        stated.place,
        row=stated.row,
        column=stated.column,
        which=stated.which,
        tied=stated.tied,
        vague=stated.vague,
    )


@dataclass
class _Sums:
    """What the lines of a segment add up to, column by column."""

    unmarked: dict[int, Decimal] = field(default_factory=dict[int, Decimal])
    marked: dict[int, Decimal] = field(default_factory=dict[int, Decimal])

    def add(self, line: Entry) -> None:
        for figure in line.figures:
            into = self.marked if figure.side else self.unmarked
            value = figure.side * abs(figure.value) if figure.side else figure.value
            into[figure.column] = into.get(figure.column, _ZERO) + value

    def under(self, parts: Mapping[int, int]) -> Decimal:
        return sum(
            (parts.get(c, 0) * value for c, value in self.unmarked.items()), _ZERO
        ) + sum((v for c, v in self.marked.items() if parts.get(c, 0)), _ZERO)


def movement_of(line: Entry, parts: Mapping[int, int]) -> Decimal:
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


@dataclass(eq=False)
class Segment:
    """Two balances and the lines between them."""

    starts: list[Seen]
    """The balance it starts from; several where several openings are stated."""

    ends: list[Seen]
    lines: list[Entry]
    boundary: bool = False
    """A heading stands between its balances."""

    unmarked: bool = False
    """A figure of it lacks the mark of its side, where the others have one."""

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


@dataclass(frozen=True)
class Outcome:
    """A segment under a reading."""

    start: Seen
    end: Seen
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
        movement = segment.sure.under(self.parts)
        with_doubtful = False
        start, end = segment.starts[0], segment.ends[0]
        for start in segment.starts:
            for end in segment.ends:
                gap = self.held(end.balance) - self.held(start.balance)
                if gap == movement:
                    break
                if segment.has_doubt and gap == movement + segment.doubtful.under(
                    self.parts
                ):
                    movement += segment.doubtful.under(self.parts)
                    with_doubtful = True
                    break
            else:
                continue
            break
        else:
            start, end = segment.starts[0], segment.ends[0]
        return Outcome(
            start,
            end,
            self.held(start.balance),
            self.held(end.balance),
            movement,
            with_doubtful,
        )


@dataclass
class Chain:
    """An account's balances in the order it ran."""

    segments: list[Segment] = field(default_factory=list[Segment])
    unjudged: list[tuple[Entry, Why]] = field(default_factory=list[tuple[Entry, Why]])


def _marks(account: Account) -> tuple[bool, set[int]]:
    """Whether a balance with no mark has no known side, and the columns whose
    amounts with no mark have none: where marks are the rule, or go both ways."""
    balances = [e.balance for e in account.entries if e.balance]
    written = [each for each in balances if each.written]
    marked = [each.signed > 0 for each in written if each.signed is not None]
    unsure = len(set(marked)) == 2 or 2 * len(marked) > len(written)
    sides: dict[int, list[int]] = {}
    for line in account.lines:
        for figure in line.figures:
            sides.setdefault(figure.column, []).append(figure.side)
    columns = {
        column
        for column, found in sides.items()
        if 2 * sum(map(bool, found)) > len(found)
    }
    return bool(marked) and unsure, columns


def chain_of(account: Account, *, reverse: bool) -> Chain:
    chain = Chain()
    # Those that can be of this account only come first: they are what a
    # balance is compared with where none holds.
    openings, closings = (
        sorted(map(_seen_stated, account.balances(which)), key=lambda s: not s.tied)
        for which in (Stated.OPENING, Stated.CLOSING)
    )
    unsure_balance, unsure_columns = _marks(account)

    def unmarked(seen: Seen) -> bool:
        balance = seen.balance
        in_table = seen.entry is not None
        return (
            in_table
            and unsure_balance
            and balance.signed is None
            and bool(balance.written)
        )

    def segment(
        starts: list[Seen], ends: list[Seen], lines: list[Entry], boundary: bool
    ) -> Segment:
        # A heading parts accounts only between balances of the tables.
        between = starts[0].entry is not None and ends[0].entry is not None
        lost = unmarked(starts[0]) or unmarked(ends[0])
        lost |= any(
            figure.column in unsure_columns and not figure.side
            for line in lines
            for figure in line.figures
        )
        return Segment(starts, ends, lines, boundary and between, lost)

    entries = account.entries[::-1] if reverse else account.entries
    before: list[Seen] = []
    pending: list[Entry] = []
    gap = boundary = False

    def unjudged(why: Why) -> None:
        chain.unjudged += ((line, why) for line in pending)

    for entry in entries:
        if entry.kind is Kind.GAP:
            unjudged(Why.NOT_ALL_READ)
            before, pending, openings, gap = [], [], [], True
            continue
        if entry.kind is Kind.BOUNDARY:
            boundary = True
            continue
        if entry.kind is Kind.LINE:
            pending.append(entry)
        if entry.balance is None:
            if entry.balance_unreadable:
                chain.unjudged.append((entry, Why.BALANCE_UNREAD))
            continue
        end = _seen_entry(entry, entry.balance)
        starts = before or openings
        if starts:
            chain.segments.append(segment(starts, [end], pending, boundary))
        else:
            unjudged(Why.NOT_ALL_READ if gap else Why.NOTHING_BEFORE)
        before, pending, boundary = [end], [], False

    starts = before or openings
    if starts and closings:
        chain.segments.append(segment(starts, closings, pending, boundary))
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


def _suggested(heading: Heading, usual: int) -> int:
    return usual if heading is Heading.AMOUNT else int(heading)


def _columns(account: Account) -> list[int]:
    """The columns with figures, those with most first."""
    counted = Counter(f.column for line in account.lines for f in line.figures)
    return [column for column, _ in counted.most_common()]


def suggested(account: Account, *, card: bool) -> Reading:
    """The reading that the headings and the statement's words suggest."""
    usual = -1 if card else 1
    # Where only the credits of a column of amounts are marked, the others are
    # debits and the balance is owed, as on a card; and the other way round.
    figures = [f for line in account.lines for f in line.figures]
    marked = {f.side for f in figures if f.side}
    if len(marked) == 1 and any(not f.side and f.value > 0 for f in figures):
        usual = -marked.pop()
    views = _views(account)
    parts: dict[int, int] = {}
    amounts = 0
    for column in _columns(account):
        heading = account.headings.get(column, Heading.UNKNOWN)
        # Of two columns of amounts the one filled on more lines is the
        # account's own.
        amounts += heading is Heading.AMOUNT
        second = heading is Heading.AMOUNT and amounts > 1
        parts[column] = 0 if second else _suggested(heading, usual)
    return Reading(usual if usual in views else views[0], parts)


def _readings(account: Account, *, card: bool) -> Iterable[Reading]:
    """Every reading, the suggested one first and those near it before those far
    from it."""
    base = suggested(account, card=card)
    searched = list(base.parts)[:_MAX_SEARCHED]
    fixed = dict.fromkeys(list(base.parts)[_MAX_SEARCHED:], 0)
    choices = [
        sorted((1, -1, 0), key=lambda part: part != base.parts[column])
        for column in searched
    ]
    combined = sorted(
        product(sorted(_views(account), key=lambda view: view != base.view), *choices),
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


@dataclass
class Proof:
    """A chain read one way, and how far its balances bear it out."""

    chain: Chain
    reading: Reading
    why_not: Why | None
    """Why a balance that does not hold under it says nothing; ``None`` if the
    reading is proven."""


@dataclass(frozen=True)
class _Scored:
    held: int
    failed: int
    breaks: int
    """Faults that would make the failed balances: two that undo each other are
    one."""

    pairs: frozenset[tuple[int, int]]
    """The balances that hold, each with the one before."""

    @property
    def proves(self) -> bool:
        """Nearly all hold: about nine in ten, or all but one of a few."""
        return self.held >= max(2, 2 * self.breaks) and self.breaks <= max(
            1, (self.held + self.failed) // 10
        )


def _score(chain: Chain, reading: Reading) -> _Scored:
    held = failed = breaks = 0
    pairs: list[tuple[int, int]] = []
    undone = None
    for segment in chain.segments:
        if not segment.lines or segment.unreadable or segment.unmarked:
            continue
        outcome = reading.outcome(segment)
        if not outcome.difference:
            held += 1
            ends = sorted((id(outcome.start.entry), id(outcome.end.entry)))
            pairs.append((ends[0], ends[1]))
            undone = None
        elif not segment.boundary:
            failed += 1
            breaks += outcome.difference != undone
            undone = -outcome.difference
    return _Scored(held, failed, breaks, frozenset(pairs))


def prove(account: Account, *, card: bool, backwards: bool) -> Proof:
    """The reading under which most balances hold, if the balances are enough to
    tell, and else the one that the headings suggest."""
    chains = [
        chain_of(account, reverse=reverse) for reverse in (backwards, not backwards)
    ]
    if max(sum(bool(s.lines) for s in chain.segments) for chain in chains) < 2:
        reading = suggested(account, card=card)
        return Proof(chains[0], reading, _unsupported(account))
    samples = [Chain(chain.segments[:_SAMPLE]) for chain in chains]
    scored = [
        (_score(sample, reading), number, reading)
        for number, sample in enumerate(samples)
        for reading in _readings(account, card=card)
    ]
    best, number, reading = max(
        scored, key=lambda each: (each[0].held, -each[0].failed, -each[1])
    )
    chain = chains[number]
    everything = _score(chain, reading)
    why_not = None
    if not everything.proves:
        why_not = Why.UNPROVEN
    elif any(
        other.proves and other.pairs - best.pairs and not _only_drops(said, reading)
        for other, _, said in scored
    ):
        why_not = Why.AMBIGUOUS
    return Proof(chain, reading, why_not)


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


def _unsupported(account: Account) -> Why | None:
    """Where there are no running balances to prove a reading, the headings and
    the figures have to say it all."""
    used = _columns(account)
    headings = [account.headings.get(column, Heading.UNKNOWN) for column in used]
    if Heading.UNKNOWN in headings or headings.count(Heading.AMOUNT) > 1:
        return Why.OTHER_FIGURE
    if any(line.doubtful for line in account.lines):
        return Why.TOTAL_ROW
    signed = {Heading.OUT, Heading.IN} <= set(account.headings.values()) or any(
        figure.side or figure.value < 0
        for line in account.lines
        for figure in line.figures
    )
    return None if signed else Why.DIRECTION


def informational(proof: Proof) -> set[int]:
    """The columns that the balances show to play no part: figures of theirs
    stand between balances that hold without them, twice or more."""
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
