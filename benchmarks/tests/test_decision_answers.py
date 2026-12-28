"""Tests of the answers a run keeps: what makes two requests one."""

from collections.abc import Sequence
from pathlib import Path

from avikala_bench.decisions.answers import AnswerStore, Kept
from avikala_bench.decisions.interface import Answer, Evidence, Question
from decision_support import QUESTION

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


class Answers(Counts):
    """Refuses until told otherwise."""

    refuses = True

    def decide(
        self,
        question: Question,
        wording: str,
        order: Sequence[str],
        evidence: Evidence,
    ) -> Answer:
        refused = super().decide(question, wording, order, evidence)
        if self.refuses:
            return refused
        return Answer("title", {"title": 1.0, "running header": 0.0}, self.name, 1.0)


def test_a_refusal_is_recorded_and_asked_again_by_the_next_run(
    tmp_path: Path,
) -> None:
    decider = Answers()
    path = tmp_path / "kept.jsonl"
    evidence = Evidence("a line")

    def run() -> list[str | None]:
        kept = Kept(decider, {}, AnswerStore(path))
        return [
            kept.decide(QUESTION, "plain", ORDER, evidence).answer for _ in range(2)
        ]

    # Within a run the same request is one request.
    assert (run(), decider.asked) == ([None, None], 1)
    assert "status 400: too long" in path.read_text()
    assert (run(), decider.asked) == ([None, None], 2)
    decider.refuses = False
    assert (run(), decider.asked) == (["title", "title"], 3)
    # An answer is kept; only the latest line counts.
    assert (run(), decider.asked) == (["title", "title"], 3)
