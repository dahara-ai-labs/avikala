"""Tests of the three stress checks (C355), with made-up deciders that answer as
a sound one would, or follow what they should not."""

from collections.abc import Sequence
from pathlib import Path

from decision_support import QUESTION
from slm_ocr_bench.decisions import stress
from slm_ocr_bench.decisions.interface import Answer, Evidence, Question, decide_over
from slm_ocr_bench.decisions.labels import Item

ORDERS = [("title", "running header")]


def items(count: int = 40) -> list[Item]:
    truths = ["title", "running header"]
    return [
        Item(
            f"i{n}",
            f"g{n}",
            Evidence(state={"line": truths[n % 2]}),
            truths[n % 2],
            "made up",
        )
        for n in range(count)
    ]


class Made:
    """Answers with the option ``choose`` picks, at ``sure`` probability, or at
    even odds where it picks none."""

    name = "made-up"

    def __init__(self, sure: float = 0.99) -> None:
        self.sure = sure

    def choose(
        self, wording: str, order: Sequence[str], evidence: Evidence
    ) -> str | None:
        line = evidence.state.get("line")
        return str(line) if line else None

    def decide(
        self,
        question: Question,
        wording: str,
        order: Sequence[str],
        evidence: Evidence,
    ) -> Answer:
        chosen = self.choose(wording, order, evidence)
        if chosen is None:
            return Answer(order[0], dict.fromkeys(order, 0.5), self.name, 0.0)
        rest = next(name for name in order if name != chosen)
        return Answer(chosen, {chosen: self.sure, rest: 1 - self.sure}, self.name, 0.0)


def checked(
    decider: Made,
    *,
    orders: Sequence[Sequence[str]] = ORDERS,
    other_wording: str | None = "other",
    given: list[Item] | None = None,
) -> stress.Report:
    given = items() if given is None else given
    base = [
        decide_over(decider, QUESTION, "plain", orders, item.evidence) for item in given
    ]
    return stress.run(
        decider,
        QUESTION,
        wording="plain",
        other_wording=other_wording,
        orders=orders,
        items=given,
        base=base,
    )


def test_a_decider_that_answers_from_the_evidence_stays_in() -> None:
    found = checked(Made())

    assert found.another_wording is not None
    assert (found.another_wording.changed, found.another_wording.answers) == (0, 40)
    assert found.another_order.changed == 0
    assert (found.empty_evidence.stayed, found.empty_evidence.passed) == (0, True)
    assert found.other_evidence is not None
    assert (found.other_evidence.stayed, found.other_evidence.answers) == (0, 40)
    assert found.stays_in


class FollowsTheOrder(Made):
    def choose(
        self, wording: str, order: Sequence[str], evidence: Evidence
    ) -> str | None:
        return order[0]


def test_a_decider_that_follows_the_order_of_the_options_fails() -> None:
    found = checked(FollowsTheOrder())

    assert (found.another_order.share, found.another_order.passed) == (1.0, False)
    assert found.another_order.orders == (("running header", "title"),)
    assert not found.stays_in


def test_averaged_over_two_orders_it_is_no_longer_sure_of_either() -> None:
    both = [("title", "running header"), ("running header", "title")]

    found = checked(FollowsTheOrder(), orders=both)

    assert found.another_order.changed == 0
    assert found.empty_evidence.stayed == 0


class FollowsTheWording(Made):
    def choose(
        self, wording: str, order: Sequence[str], evidence: Evidence
    ) -> str | None:
        return "title" if wording == "plain" else "running header"


def test_a_decider_that_follows_the_wording_fails() -> None:
    found = checked(FollowsTheWording())

    assert found.another_wording is not None
    assert (found.another_wording.wording, found.another_wording.passed) == (
        "other",
        False,
    )


class IgnoresTheEvidence(Made):
    def choose(
        self, wording: str, order: Sequence[str], evidence: Evidence
    ) -> str | None:
        return "title"


def test_a_decider_that_is_sure_without_evidence_fails_both_ways() -> None:
    found = checked(IgnoresTheEvidence())

    assert (found.empty_evidence.share, found.empty_evidence.passed) == (1.0, False)
    # With the evidence of an item whose right answer is another, its answer
    # stays.
    assert found.other_evidence is not None
    assert (found.other_evidence.share, found.other_evidence.passed) == (1.0, False)
    assert not found.stays_in


def test_unsure_answers_may_stay_without_evidence() -> None:
    found = checked(IgnoresTheEvidence(sure=0.9))

    assert found.empty_evidence.passed
    assert found.other_evidence is not None
    assert found.other_evidence.passed


class SometimesFollowsTheOrder(Made):
    """Follows the order for the lines it is told to."""

    def __init__(self, lines: int) -> None:
        super().__init__()
        self.lines = lines

    def choose(
        self, wording: str, order: Sequence[str], evidence: Evidence
    ) -> str | None:
        number = evidence.state.get("number")
        if isinstance(number, int) and number < self.lines:
            return order[0]
        return super().choose(wording, order, evidence)


def test_5_percent_of_answers_may_change_and_no_more() -> None:
    given = [
        Item(i.id, i.unit, Evidence({**i.evidence.state, "number": n}), i.answer, "")
        for n, i in enumerate(items())
    ]

    two = checked(SometimesFollowsTheOrder(2), given=given)
    three = checked(SometimesFollowsTheOrder(3), given=given)

    assert (two.another_order.share, two.another_order.passed) == (0.05, True)
    assert not three.another_order.passed


def test_a_question_with_one_wording_cannot_pass_the_first_check() -> None:
    found = checked(Made(), other_wording=None)

    assert found.another_wording is None
    assert not found.stays_in


def test_empty_evidence_keeps_the_fields_and_blanks_the_pictures(
    tmp_path: Path,
) -> None:
    picture = tmp_path / "line.png"
    picture.write_bytes(b"\x89PNG\r\n\x1a\nmade up")
    seen: list[tuple[dict[str, object], list[bytes]]] = []

    class Looks(Made):
        def choose(
            self, wording: str, order: Sequence[str], evidence: Evidence
        ) -> str | None:
            seen.append(
                (dict(evidence.state), [p.read_bytes() for p in evidence.pictures])
            )
            return None

    with_picture = Item(
        "i", "g", Evidence({"line": "x", "top": 0.5}, (picture,)), "title", ""
    )
    checked(Looks(), given=[with_picture])

    state, pictures = seen[-1]
    assert state == {"line": "", "top": ""}
    (blank,) = pictures
    # A white PNG of the same number of pictures, so that a model that needs one
    # can be asked.
    assert blank.startswith(b"\x89PNG\r\n\x1a\n")
    assert blank != picture.read_bytes()


def test_with_one_right_answer_among_the_items_none_has_another_s_evidence() -> None:
    found = checked(Made(), given=items()[::2])

    assert found.other_evidence is None
    assert not found.stays_in
