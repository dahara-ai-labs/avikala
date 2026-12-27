"""Tests of the answers a run keeps: what makes two requests one."""

from collections.abc import Sequence
from pathlib import Path

from decision_support import QUESTION
from slm_ocr_bench.decisions.answers import AnswerStore, Kept
from slm_ocr_bench.decisions.interface import Answer, Evidence, Question

ORDER = ("title", "running header")


class Counts:
    """A decider that counts how often it is asked."""

    name = "counts"

    def __init__(self) -> None:
        self.asked = 0

    def decide(
        self,
        question: Question,
        wording: str,
        order: Sequence[str],
        evidence: Evidence,
    ) -> Answer:
        self.asked += 1
        return Answer(None, None, self.name, 1.0, refusal="status 400: too long")


def test_a_changed_picture_or_another_order_of_them_is_asked_again(
    tmp_path: Path,
) -> None:
    first, second = tmp_path / "a.png", tmp_path / "b.png"
    first.write_bytes(b"one")
    second.write_bytes(b"two")
    decider = Counts()
    kept = Kept(decider, {"model": "made-up"}, AnswerStore(tmp_path / "kept.jsonl"))

    def ask(*pictures: Path) -> None:
        kept.decide(QUESTION, "plain", ORDER, Evidence("a line", pictures))

    ask(first, second)
    ask(first, second)
    assert decider.asked == 1
    ask(second, first)
    assert decider.asked == 2
    first.write_bytes(b"changed")
    ask(first, second)
    assert decider.asked == 3


def test_a_refusal_is_kept_with_what_the_engine_said(tmp_path: Path) -> None:
    decider = Counts()
    path = tmp_path / "kept.jsonl"
    evidence = Evidence("a line")
    Kept(decider, {}, AnswerStore(path)).decide(QUESTION, "plain", ORDER, evidence)

    again = Kept(decider, {}, AnswerStore(path))
    found = again.decide(QUESTION, "plain", ORDER, evidence)

    assert decider.asked == 1
    assert (found.answer, found.refusal) == (None, "status 400: too long")
