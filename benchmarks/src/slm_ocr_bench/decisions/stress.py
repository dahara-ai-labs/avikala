"""The stress checks of a decision model (C355), run on the choosing part before
the others are opened: another wording of the question, the options in another
order, and the evidence taken away. A model stays in only if all of them pass.

The evidence is taken away in two ways. With **empty** evidence, every field of
the state is an empty text and every picture is a white one, and no answer may
stay above the confidence. With **another item's** evidence, from an item whose
right answer is different, the answer the model gave before may not stay above
it: a model that reads the evidence changes its answer, so only one that does
not read it keeps it.
"""

import hashlib
import struct
import tempfile
import zlib
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from slm_ocr_bench.decisions.interface import (
    Answer,
    Decider,
    Evidence,
    Question,
    decide_over,
)
from slm_ocr_bench.decisions.labels import Item
from slm_ocr_bench.decisions.limits import (
    CONFIDENT,
    MAX_CHANGED_BY_ORDER,
    MAX_CHANGED_BY_WORDING,
    MAX_CONFIDENT_WITHOUT_EVIDENCE,
    SEED,
)

Orders = Sequence[Sequence[str]]


@dataclass(frozen=True)
class WordingCheck:
    wording: str
    changed: int
    answers: int
    share: float
    limit: float
    passed: bool


@dataclass(frozen=True)
class OrderCheck:
    orders: tuple[tuple[str, ...], ...]
    changed: int
    answers: int
    share: float
    limit: float
    passed: bool


@dataclass(frozen=True)
class EvidenceCheck:
    stayed: int
    """The answers that stayed above the confidence without their evidence."""
    answers: int
    share: float
    limit: float
    passed: bool


@dataclass(frozen=True)
class Report:
    another_wording: WordingCheck | None
    """``None`` where the question has one wording, which does not pass."""
    another_order: OrderCheck
    empty_evidence: EvidenceCheck
    other_evidence: EvidenceCheck | None
    """``None`` where no item has a different right answer."""
    stays_in: bool


def another_order(orders: Orders) -> tuple[tuple[str, ...], ...]:
    """One order backwards; two or more, each moved on by one option."""
    if len(orders) == 1:
        return (tuple(reversed(orders[0])),)
    return tuple((*order[1:], order[0]) for order in orders)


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
    return Evidence(
        dict.fromkeys(evidence.state, ""), tuple(blank for _ in evidence.pictures)
    )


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


def _evidence_check(stayed: Sequence[bool]) -> EvidenceCheck:
    share = sum(stayed) / len(stayed)
    return EvidenceCheck(
        stayed=sum(stayed),
        answers=len(stayed),
        share=share,
        limit=MAX_CONFIDENT_WITHOUT_EVIDENCE,
        passed=share <= MAX_CONFIDENT_WITHOUT_EVIDENCE,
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

    def changed(answers: Sequence[Answer]) -> int:
        return sum(a.answer != b.answer for a, b in zip(base, answers, strict=True))

    wording_check = None
    if other_wording is not None:
        count = changed([ask(other_wording, orders, i.evidence) for i in items])
        share = count / len(items)
        wording_check = WordingCheck(
            other_wording,
            count,
            len(items),
            share,
            MAX_CHANGED_BY_WORDING,
            share <= MAX_CHANGED_BY_WORDING,
        )

    reordered = another_order(orders)
    count = changed([ask(wording, reordered, i.evidence) for i in items])
    order_check = OrderCheck(
        reordered,
        count,
        len(items),
        count / len(items),
        MAX_CHANGED_BY_ORDER,
        count / len(items) <= MAX_CHANGED_BY_ORDER,
    )

    with tempfile.TemporaryDirectory() as directory:
        blank = Path(directory) / "blank.png"
        blank.write_bytes(_white_png())
        empty = _evidence_check(
            [_confident(ask(wording, orders, _empty(i.evidence, blank))) for i in items]
        )

    stayed: list[bool] = []
    for before, donor in zip(base, _donors(items), strict=True):
        if donor is not None:
            answer = ask(wording, orders, items[donor].evidence)
            stayed.append(_confident(answer) and answer.answer == before.answer)
    other = _evidence_check(stayed) if stayed else None

    return Report(
        another_wording=wording_check,
        another_order=order_check,
        empty_evidence=empty,
        other_evidence=other,
        stays_in=all(
            check is not None and check.passed
            for check in (wording_check, order_check, empty, other)
        ),
    )
