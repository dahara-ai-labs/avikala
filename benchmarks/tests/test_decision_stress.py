"""Tests of the three stress checks (C355), with made-up deciders that answer as
a sound one would, or follow what they should not."""

from collections.abc import Sequence
from pathlib import Path

import pytest

from decision_support import QUESTION
from slm_ocr_bench.decisions import stress
from slm_ocr_bench.decisions.interface import (
    Answer,
    Evidence,
    Option,
    Question,
    decide_over,
)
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
        line = evidence.fields().get("line")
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
    question: Question = QUESTION,
) -> stress.Report:
    given = items() if given is None else given
    base = [
        decide_over(decider, question, "plain", orders, item.evidence) for item in given
    ]
    return stress.run(
        decider,
        question,
        wording="plain",
        other_wording=other_wording,
        orders=orders,
        items=given,
        base=base,
    )


class SeesTheOrder(Made):
    """Answers from the evidence, a little surer of an option it is shown
    second, as a model that reads the order would."""

    def decide(
        self,
        question: Question,
        wording: str,
        order: Sequence[str],
        evidence: Evidence,
    ) -> Answer:
        found = super().decide(question, wording, order, evidence)
        if found.probabilities is None or order[0] == "title":
            return found
        nudged = dict(found.probabilities)
        first, second = order
        nudged[first] += 0.001
        nudged[second] -= 0.001
        return Answer(found.answer, nudged, self.name, 0.0)


def test_a_decider_that_answers_from_the_evidence_stays_in() -> None:
    found = checked(SeesTheOrder())

    assert (found.another_wording.result, found.another_wording.changed) == (
        "passed",
        0,
    )
    assert (found.another_order.result, found.another_order.changed) == ("passed", 0)
    assert (found.empty_evidence.stayed, found.empty_evidence.result) == (0, "passed")
    assert found.other_evidence is not None
    assert (found.other_evidence.stayed, found.other_evidence.answers) == (0, 40)
    assert found.stays_in


def test_the_same_probabilities_in_both_orders_are_fixed_by_the_engine() -> None:
    # As where the engine sorts the options: the order sent changes nothing.
    found = checked(Made())

    assert found.another_order.result == "fixed by the engine"
    assert (found.another_order.changed, found.another_order.share) == (None, None)
    assert found.another_order.note is not None
    assert "ignores the order" in found.another_order.note
    # It neither passes nor fails, and does not stand in the way.
    assert found.stays_in


class WrongInOneOfTen(SeesTheOrder):
    """Reads the evidence, and is wrong on every tenth line, however asked."""

    def choose(
        self, wording: str, order: Sequence[str], evidence: Evidence
    ) -> str | None:
        line = evidence.fields().get("line")
        if not line:
            return None
        other = "running header" if line == "title" else "title"
        number = int(str(evidence.fields()["number"]))
        return other if number % 10 < 1 else str(line)


def numbered(count: int = 1000) -> list[Item]:
    truths = ["title", "running header"]
    return [
        Item(
            f"i{n}",
            f"g{n}",
            # The number tells the lines apart; which are wrong does not follow
            # which are titles.
            Evidence({"line": truths[(n // 10) % 2], "number": str(n)}),
            truths[(n // 10) % 2],
            "made up",
        )
        for n in range(count)
    ]


def test_another_units_evidence_is_a_figure_and_decides_nothing() -> None:
    found = checked(WrongInOneOfTen(), given=numbered())

    # A decider that is sure and wrong in 10 % keeps its former answer for some
    # items with another's evidence, without ignoring any evidence.
    assert found.other_evidence is not None
    assert found.other_evidence.share is not None
    assert found.other_evidence.share > 0.05
    assert found.stays_in


class FollowsTheOrder(Made):
    def choose(
        self, wording: str, order: Sequence[str], evidence: Evidence
    ) -> str | None:
        return order[0]


def test_a_decider_that_follows_the_order_of_the_options_fails() -> None:
    found = checked(FollowsTheOrder())

    assert (found.another_order.share, found.another_order.result) == (1.0, "failed")
    assert found.another_order.orders == (("running header", "title"),)
    assert not found.stays_in


def test_averaged_over_two_orders_it_is_no_longer_sure_of_either() -> None:
    both = [("title", "running header"), ("running header", "title")]

    found = checked(FollowsTheOrder(), orders=both)

    # It does read the order, and averaging takes that out of its answers.
    assert (found.another_order.result, found.another_order.changed) == ("passed", 0)
    assert found.empty_evidence.stayed == 0


THREE = Question(
    name="kind",
    options=(Option(name="a"), Option(name="b"), Option(name="c")),
    wordings={"plain": "Which?", "other": "What kind?"},
    target=0.05,
)


class TakesTheMiddle:
    name = "middle"

    def decide(
        self,
        question: Question,
        wording: str,
        order: Sequence[str],
        evidence: Evidence,
    ) -> Answer:
        probabilities = dict.fromkeys(order, 0.01)
        probabilities[order[1]] = 0.98
        return Answer(order[1], probabilities, self.name, 0.0)


def test_another_order_moves_every_option_the_middle_one_too() -> None:
    given = [Item("i", "g", Evidence({"line": "x"}), "b", "made up")]
    orders = [("a", "b", "c")]
    decider = TakesTheMiddle()
    base = [decide_over(decider, THREE, "plain", orders, given[0].evidence)]

    found = stress.run(
        decider,
        THREE,
        wording="plain",
        other_wording="other",
        orders=orders,
        items=given,
        base=base,
    )

    assert found.another_order.orders == (("b", "c", "a"),)
    assert found.another_order.result == "failed"


class FollowsTheWording(Made):
    def choose(
        self, wording: str, order: Sequence[str], evidence: Evidence
    ) -> str | None:
        return "title" if wording == "plain" else "running header"


def test_a_decider_that_follows_the_wording_fails() -> None:
    found = checked(FollowsTheWording())

    assert (found.another_wording.wording, found.another_wording.result) == (
        "other",
        "failed",
    )


class IgnoresTheEvidence(Made):
    def choose(
        self, wording: str, order: Sequence[str], evidence: Evidence
    ) -> str | None:
        return "title"


def test_a_decider_that_is_sure_without_evidence_fails() -> None:
    found = checked(IgnoresTheEvidence())

    assert (found.empty_evidence.share, found.empty_evidence.result) == (1.0, "failed")
    # And keeps its answer with the evidence of an item whose right answer is
    # another, which is reported.
    assert found.other_evidence is not None
    assert found.other_evidence.share == 1.0
    assert not found.stays_in


def test_unsure_answers_may_stay_without_evidence() -> None:
    found = checked(IgnoresTheEvidence(sure=0.9))

    assert found.empty_evidence.result == "passed"


class SometimesFollowsTheOrder(SeesTheOrder):
    """Follows the order for the lines it is told to."""

    def __init__(self, lines: int) -> None:
        super().__init__()
        self.lines = lines

    def choose(
        self, wording: str, order: Sequence[str], evidence: Evidence
    ) -> str | None:
        number = evidence.fields().get("number")
        if isinstance(number, int) and number < self.lines:
            return order[0]
        return super().choose(wording, order, evidence)


def test_5_percent_of_answers_may_change_and_no_more() -> None:
    given = [
        Item(
            i.id,
            i.unit,
            Evidence({"line": i.evidence.fields()["line"], "number": n}),
            i.answer,
            "",
        )
        for n, i in enumerate(items())
    ]

    two = checked(SometimesFollowsTheOrder(2), given=given)
    three = checked(SometimesFollowsTheOrder(3), given=given)

    assert (two.another_order.share, two.another_order.result) == (0.05, "passed")
    assert three.another_order.result == "failed"


def test_a_question_with_one_wording_cannot_pass_the_first_check() -> None:
    found = checked(SeesTheOrder(), other_wording=None)

    assert found.another_wording.result == "no other wording"
    assert not found.stays_in


def test_a_model_that_takes_no_instructions_is_held_to_the_other_checks() -> None:
    bare = QUESTION.model_copy(update={"wordings": {"plain": None}})

    found = checked(SeesTheOrder(), other_wording=None, question=bare)

    assert found.another_wording.result == "takes no instructions"
    assert found.stays_in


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
            pictures = [p.read_bytes() for p in evidence.pictures]
            seen.append((dict(evidence.fields()), pictures))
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
    found = checked(SeesTheOrder(), given=items()[::2])

    assert found.other_evidence is None
    assert found.stays_in


def test_a_string_state_is_emptied_to_an_empty_text() -> None:
    seen: list[object] = []

    class Looks(Made):
        def choose(
            self, wording: str, order: Sequence[str], evidence: Evidence
        ) -> str | None:
            seen.append(evidence.state)
            return None

    checked(Looks(), given=[Item("i", "g", Evidence("a line"), "title", "")])

    assert seen[-1] == ""


class Refuses(SeesTheOrder):
    """Refuses the items whose number it is told, in one order or in both."""

    def __init__(self, refused: int, *, in_order: str | None = None) -> None:
        super().__init__()
        self.refused, self.in_order = refused, in_order

    def decide(
        self,
        question: Question,
        wording: str,
        order: Sequence[str],
        evidence: Evidence,
    ) -> Answer:
        number = evidence.fields().get("number")
        if number == self.refused and self.in_order in (None, order[0]):
            return Answer(None, None, self.name, 0.0, refusal="status 400")
        return Made.decide(self, question, wording, order, evidence)


def with_numbers(count: int = 4) -> list[Item]:
    return [
        Item(
            i.id,
            i.unit,
            Evidence({"line": i.evidence.fields()["line"], "number": n}),
            i.answer,
            "",
        )
        for n, i in enumerate(items(count))
    ]


def test_an_item_refused_in_both_orders_says_nothing_of_the_order() -> None:
    found = checked(Refuses(0), given=with_numbers())

    assert found.another_order.result == "fixed by the engine"


def test_an_item_refused_in_one_order_only_is_a_change_of_the_order() -> None:
    found = checked(Refuses(0, in_order="running header"), given=with_numbers())

    assert (found.another_order.result, found.another_order.changed) == ("failed", 1)


def test_empty_evidence_that_is_always_refused_was_not_checked() -> None:
    class RefusesEmpty(SeesTheOrder):
        def decide(
            self,
            question: Question,
            wording: str,
            order: Sequence[str],
            evidence: Evidence,
        ) -> Answer:
            if evidence.fields()["line"] == "":
                return Answer(None, None, self.name, 0.0, refusal="status 400")
            return super().decide(question, wording, order, evidence)

    found = checked(RefusesEmpty())

    empty = found.empty_evidence
    assert (empty.result, empty.answers, empty.unanswered) == ("not run", 0, 40)
    assert empty.share is None
    assert not found.stays_in


class RefusesSome(SeesTheOrder):
    """Refuses every item of which ``refused`` says so, and of those it answers
    changes one in ten under the other order or the other wording."""

    def __init__(self, refused: int, *, changes: str) -> None:
        super().__init__()
        self.refused, self.changes = refused, changes

    def decide(
        self,
        question: Question,
        wording: str,
        order: Sequence[str],
        evidence: Evidence,
    ) -> Answer:
        number = evidence.fields().get("number")
        if isinstance(number, int) and number % 10 < self.refused:
            return Answer(None, None, self.name, 0.0, refusal="status 400")
        found = super().decide(question, wording, order, evidence)
        other = order[0] != "title" if self.changes == "order" else wording != "plain"
        # One in ten of the answered: the tens digit says which.
        if other and isinstance(number, int) and number // 10 % 10 == 0:
            assert found.answer is not None
            flipped = next(name for name in order if name != found.answer)
            return Answer(flipped, {flipped: 0.99, found.answer: 0.01}, self.name, 0.0)
        return found


@pytest.mark.parametrize("tens_refused", [0, 2, 4, 6])
@pytest.mark.parametrize("changes", ["order", "wording"])
def test_refused_items_do_not_dilute_the_share_that_changed(
    tens_refused: int, changes: str
) -> None:
    decider = RefusesSome(tens_refused, changes=changes)

    found = checked(decider, given=with_numbers(100))

    check = found.another_order if changes == "order" else found.another_wording
    answered = 100 - 10 * tens_refused
    assert (check.answers, check.unanswered) == (answered, 100 - answered)
    assert (check.share, check.result) == (0.1, "failed")


def test_a_refusal_in_one_of_the_two_runs_is_a_change_among_the_answered() -> None:
    found = checked(Refuses(0, in_order="running header"), given=with_numbers())

    check = found.another_order
    assert (check.changed, check.answers, check.unanswered) == (1, 4, 0)


def test_empty_evidence_is_a_share_of_what_was_answered() -> None:
    class SureOfSome(SeesTheOrder):
        """Refuses most empty requests, and is sure of the rest."""

        def decide(
            self,
            question: Question,
            wording: str,
            order: Sequence[str],
            evidence: Evidence,
        ) -> Answer:
            if evidence.fields()["line"] == "":
                seen.append(1)
                if len(seen) % 10:
                    return Answer(None, None, self.name, 0.0, refusal="status 400")
                return Answer(order[0], {order[0]: 0.99, order[1]: 0.01}, self.name, 0)
            return super().decide(question, wording, order, evidence)

    seen: list[int] = []

    found = checked(SureOfSome())

    empty = found.empty_evidence
    assert (empty.stayed, empty.answers, empty.unanswered) == (4, 4, 36)
    assert (empty.share, empty.result) == (1.0, "failed")
