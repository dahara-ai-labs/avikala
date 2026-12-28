"""The stress checks of a decision model (C355), run on the choosing part before
the others are opened: another wording of the question, the options in another
order, and the evidence taken away. A model stays in if none of them fails.

- **Wording.** A model that takes no instructions has no other wording, and is
  held to the other checks. One that takes them and is given a single wording
  cannot be checked, and does not stay in.
- **Order.** Where the probabilities of every item are the same in both orders,
  the engine or the model ignores the order sent (llama-server sorts the options
  for some models). The order cannot then change an answer in use: the check is
  "fixed by the engine", and neither passes nor fails.
- **Empty evidence.** Every text is empty and every picture white: at most 5 %
  of the answers may stay above the confidence. It alone decides about evidence.

What the model answers with **another unit's** evidence, from an item whose right
answer is different, is reported and decides nothing: a decider that reads that
evidence rightly, and is sometimes wrong, may well give its former answer.

Every share is of the items **answered**, with the unanswered counted beside it:
a refusal says nothing for a model. For wording and order, an item answered in
one of the two runs counts, and a refusal in one alone is a change. A check in
which nothing was answered was not run.
"""

import hashlib
import struct
import tempfile
import zlib
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from avikala_bench.decisions.interface import (
    Answer,
    Decider,
    Evidence,
    Question,
    decide_over,
)
from avikala_bench.decisions.labels import Item
from avikala_bench.decisions.limits import (
    CONFIDENT,
    MAX_CHANGED_BY_ORDER,
    MAX_CHANGED_BY_WORDING,
    MAX_CONFIDENT_WITHOUT_EVIDENCE,
    SAME_PROBABILITY,
    SEED,
)

Orders = Sequence[Sequence[str]]


Result = Literal[
    "passed",
    "failed",
    "fixed by the engine",
    "takes no instructions",
    "no other wording",
    "not run",
]
# The results that keep a model out.
_AGAINST: tuple[Result, ...] = ("failed", "no other wording", "not run")
_IGNORED = (
    "the probabilities are the same in both orders: the engine or the model "
    "ignores the order sent"
)


@dataclass(frozen=True)
class WordingCheck:
    result: Result
    wording: str | None = None
    changed: int | None = None
    answers: int | None = None
    """The items answered in either of the two runs."""
    unanswered: int | None = None
    share: float | None = None
    limit: float = MAX_CHANGED_BY_WORDING


@dataclass(frozen=True)
class OrderCheck:
    result: Result
    orders: tuple[tuple[str, ...], ...]
    changed: int | None = None
    answers: int | None = None
    """The items answered in either of the two runs."""
    unanswered: int | None = None
    share: float | None = None
    limit: float = MAX_CHANGED_BY_ORDER
    note: str | None = None


@dataclass(frozen=True)
class EmptyCheck:
    result: Result
    stayed: int
    """The answers that stayed above the confidence with empty evidence."""
    answers: int
    unanswered: int
    share: float | None
    limit: float = MAX_CONFIDENT_WITHOUT_EVIDENCE


@dataclass(frozen=True)
class OtherEvidence:
    """A figure that decides nothing: the former answers that were still given
    above the confidence with another unit's evidence."""

    stayed: int
    answers: int
    unanswered: int
    share: float | None


@dataclass(frozen=True)
class Report:
    another_wording: WordingCheck
    another_order: OrderCheck
    empty_evidence: EmptyCheck
    other_evidence: OtherEvidence | None
    """``None`` where no item has a different right answer."""
    stays_in: bool


def another_order(orders: Orders) -> tuple[tuple[str, ...], ...]:
    """Each order moved on by one option, which moves every option; of two, that
    is the other way round."""
    return tuple((*order[1:], order[0]) for order in orders)


def _ignores_the_order(first: Sequence[Answer], second: Sequence[Answer]) -> bool:
    """Whether every item that was answered has the same probabilities in both."""
    compared = 0
    for a, b in zip(first, second, strict=True):
        if a.answer is None and b.answer is None:
            continue
        if a.probabilities is None or b.probabilities is None:
            return False
        if any(
            abs(a.probabilities[name] - b.probabilities[name]) > SAME_PROBABILITY
            for name in a.probabilities
        ):
            return False
        compared += 1
    return compared > 0


def _white_png(side: int = 32) -> bytes:
    def chunk(kind: bytes, data: bytes) -> bytes:
        body = kind + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body))

    header = struct.pack(">IIBBBBB", side, side, 8, 0, 0, 0, 0)  # 8-bit grey
    rows = (b"\x00" + b"\xff" * side) * side
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(rows))
        + chunk(b"IEND", b"")
    )


def _empty(evidence: Evidence, blank: Path) -> Evidence:
    state = evidence.state
    emptied = "" if isinstance(state, str) else dict.fromkeys(state, "")
    return Evidence(emptied, tuple(blank for _ in evidence.pictures))


def _donors(items: Sequence[Item]) -> list[int | None]:
    """For each item, another whose right answer is different, of another unit
    where there is one. Which one depends on a fixed seed, the units and the
    ids."""

    def rank(index: int) -> bytes:
        item = items[index]
        named = f"{SEED}\0{item.unit}\0{item.id}"
        return hashlib.sha256(named.encode()).digest()

    ring = sorted(range(len(items)), key=rank)
    donors: list[int | None] = [None] * len(items)
    for place, index in enumerate(ring):
        item = items[index]
        others = [
            other
            for other in ring[place + 1 :] + ring[:place]
            if items[other].answer != item.answer
        ]
        elsewhere = [o for o in others if items[o].unit != item.unit]
        if others:
            donors[index] = (elsewhere or others)[0]
    return donors


@dataclass(frozen=True)
class _Changes:
    """How many answers of a second run differ, of the items answered."""

    changed: int
    answers: int
    unanswered: int

    @property
    def share(self) -> float | None:
        return self.changed / self.answers if self.answers else None

    def result(self, limit: float) -> Result:
        if self.share is None:
            return "not run"
        return "passed" if self.share <= limit else "failed"


def _changes(first: Sequence[Answer], second: Sequence[Answer]) -> _Changes:
    answered = [
        (a.answer, b.answer)
        for a, b in zip(first, second, strict=True)
        if a.answer is not None or b.answer is not None
    ]
    return _Changes(
        changed=sum(a != b for a, b in answered),
        answers=len(answered),
        unanswered=len(first) - len(answered),
    )


def _confident(answer: Answer) -> bool:
    return answer.confidence is not None and answer.confidence > CONFIDENT


def run(
    decider: Decider,
    question: Question,
    *,
    wording: str,
    other_wording: str | None,
    orders: Orders,
    items: Sequence[Item],
    base: Sequence[Answer],
) -> Report:
    """``base`` is what the decider answered to ``items`` with ``wording`` and
    ``orders``."""

    def ask(wording: str, orders: Orders, evidence: Evidence) -> Answer:
        return decide_over(decider, question, wording, orders, evidence)

    def asked_again(wording: str, orders: Orders) -> list[Answer]:
        return [ask(wording, orders, item.evidence) for item in items]

    if question.wordings[wording] is None:
        wording_check = WordingCheck("takes no instructions")
    elif other_wording is None:
        wording_check = WordingCheck("no other wording")
    else:
        found = _changes(base, asked_again(other_wording, orders))
        wording_check = WordingCheck(
            found.result(MAX_CHANGED_BY_WORDING),
            other_wording,
            found.changed,
            found.answers,
            found.unanswered,
            found.share,
        )

    reordered = another_order(orders)
    # One order against another, not the means of two: averaging takes the order
    # out of the answers, which is not the engine ignoring it.
    if _ignores_the_order(
        asked_again(wording, orders[:1]),
        asked_again(wording, another_order(orders[:1])),
    ):
        order_check = OrderCheck("fixed by the engine", reordered, note=_IGNORED)
    else:
        found = _changes(base, asked_again(wording, reordered))
        order_check = OrderCheck(
            found.result(MAX_CHANGED_BY_ORDER),
            reordered,
            found.changed,
            found.answers,
            found.unanswered,
            found.share,
        )

    with tempfile.TemporaryDirectory() as directory:
        blank = Path(directory) / "blank.png"
        blank.write_bytes(_white_png())
        without = [ask(wording, orders, _empty(i.evidence, blank)) for i in items]
    answered = [answer for answer in without if answer.answer is not None]
    stayed = sum(_confident(answer) for answer in answered)
    share = stayed / len(answered) if answered else None
    # Where no request with empty evidence was answered, nothing was checked.
    result: Result = "not run"
    if share is not None:
        result = "passed" if share <= MAX_CONFIDENT_WITHOUT_EVIDENCE else "failed"
    empty = EmptyCheck(result, stayed, len(answered), len(items) - len(answered), share)

    kept: list[bool] = []
    unanswered = 0
    for before, donor in zip(base, _donors(items), strict=True):
        if donor is None:
            continue
        answer = ask(wording, orders, items[donor].evidence)
        if before.answer is None or answer.answer is None:
            unanswered += 1
        else:
            kept.append(_confident(answer) and answer.answer == before.answer)
    other = None
    if kept or unanswered:
        share = sum(kept) / len(kept) if kept else None
        other = OtherEvidence(sum(kept), len(kept), unanswered, share)

    return Report(
        another_wording=wording_check,
        another_order=order_check,
        empty_evidence=empty,
        other_evidence=other,
        stays_in=all(
            check.result not in _AGAINST
            for check in (wording_check, order_check, empty)
        ),
    )
