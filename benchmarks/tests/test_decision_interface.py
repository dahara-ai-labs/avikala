"""Tests of the interface of a decision (C356): a question, its options and the
evidence go in; an answer, a probability for each option and the decider's name
come out."""

from collections.abc import Mapping, Sequence

import pytest

from slm_ocr_bench.decisions.interface import (
    Answer,
    DeciderError,
    Evidence,
    Option,
    Question,
    decide_over,
    rule_decider,
)

QUESTION = Question(
    name="title-or-header",
    options=(Option(name="title"), Option(name="running header")),
    wordings={"plain": "What is this line?"},
    target=0.05,
)
ORDER = ("title", "running header")
EVIDENCE = Evidence(state={"text": "Results"})


def test_a_rule_that_answers_with_a_name_gives_no_probabilities() -> None:
    def rule(question: Question, evidence: Evidence) -> str:
        return "title" if evidence.fields()["text"] == "Results" else "running header"

    found = rule_decider("short-lines", rule).decide(QUESTION, "plain", ORDER, EVIDENCE)

    assert (found.answer, found.decider) == ("title", "short-lines")
    assert found.probabilities is None
    # Not 1.0: a rule that gives no probability claims no confidence.
    assert found.confidence is None
    assert found.seconds >= 0


def test_a_rule_that_gives_probabilities_answers_with_the_likeliest() -> None:
    def rule(question: Question, evidence: Evidence) -> Mapping[str, float]:
        return {"title": 0.3, "running header": 0.7}

    found = rule_decider("place", rule).decide(QUESTION, "plain", ORDER, EVIDENCE)

    assert (found.answer, found.confidence) == ("running header", 0.7)
    assert found.probabilities == {"title": 0.3, "running header": 0.7}


def test_a_rule_may_state_a_score_of_its_own_for_its_answer() -> None:
    def rule(question: Question, evidence: Evidence) -> tuple[str, float]:
        return "title", 0.75

    found = rule_decider("scored", rule).decide(QUESTION, "plain", ORDER, EVIDENCE)

    assert (found.answer, found.confidence) == ("title", 0.75)
    assert found.probabilities is None


@pytest.mark.parametrize(
    "given",
    [
        "a heading",
        ("a heading", 0.5),
        ("title", 1.5),
        ("title", float("nan")),
        ("title", "sure"),
        ("title",),
        {"title": 1.0},
        {"title": 0.5, "running header": 0.4},
        {"title": 1.5, "running header": -0.5},
        {"title": float("nan"), "running header": 0.5},
        None,
    ],
)
def test_a_rule_s_answer_that_is_no_answer_is_an_error(given: object) -> None:
    decider = rule_decider("broken", lambda question, evidence: given)  # pyright: ignore[reportArgumentType]

    with pytest.raises(DeciderError, match="broken"):
        decider.decide(QUESTION, "plain", ORDER, EVIDENCE)


def test_a_rule_that_fails_is_an_error_and_never_an_answer() -> None:
    def rule(question: Question, evidence: Evidence) -> str:
        return str(evidence.fields()["missing"])

    with pytest.raises(DeciderError, match=r"short-lines.*KeyError"):
        rule_decider("short-lines", rule).decide(QUESTION, "plain", ORDER, EVIDENCE)


class Follows:
    """Answers with the option it is shown first, and is sure of it."""

    name = "follows"

    def decide(
        self,
        question: Question,
        wording: str,
        order: Sequence[str],
        evidence: Evidence,
    ) -> Answer:
        probabilities = dict.fromkeys(order[1:], 0.02)
        probabilities[order[0]] = 1 - sum(probabilities.values())
        return Answer(order[0], probabilities, self.name, seconds=0.25)


def test_two_orders_are_averaged_and_both_are_timed() -> None:
    found = decide_over(Follows(), QUESTION, "plain", [ORDER[::-1], ORDER], EVIDENCE)

    assert found.probabilities == {"title": 0.5, "running header": 0.5}
    # A tie goes to the option the question names first.
    assert (found.answer, found.seconds) == ("title", 0.5)


def test_one_order_is_the_decider_s_own_answer() -> None:
    found = decide_over(Follows(), QUESTION, "plain", [ORDER[::-1]], EVIDENCE)

    assert (found.answer, found.confidence, found.seconds) == (
        "running header",
        0.98,
        0.25,
    )


@pytest.mark.parametrize(
    "changed",
    [
        {"options": ({"name": "title"},)},
        {"options": ({"name": "title"}, {"name": "title"})},
        {"options": ({"name": "a,b"}, {"name": "title"})},
        {"wordings": {}},
        {"target": 0.0},
        {"target": 1.0},
        {"target": 0.1},
        {"target": 0.6},
    ],
)
def test_a_question_that_cannot_be_asked_is_refused(
    changed: dict[str, object],
) -> None:
    given = {**QUESTION.model_dump(), **changed}

    with pytest.raises(ValueError, match=r"Question"):
        Question.model_validate(given)


@pytest.mark.parametrize("target", [0.05, 0.02])
def test_the_two_targets_of_the_plan_are_accepted(target: float) -> None:
    given = {**QUESTION.model_dump(), "target": target}

    assert Question.model_validate(given).target == target


def test_no_answer_in_one_order_is_no_answer_of_the_two() -> None:
    class RefusesOneOrder(Follows):
        def decide(
            self,
            question: Question,
            wording: str,
            order: Sequence[str],
            evidence: Evidence,
        ) -> Answer:
            if order[0] == "title":
                return super().decide(question, wording, order, evidence)
            return Answer(None, None, self.name, 1.0, refusal="too long")

    found = decide_over(
        RefusesOneOrder(), QUESTION, "plain", [ORDER, ORDER[::-1]], EVIDENCE
    )

    assert (found.answer, found.confidence, found.seconds) == (None, None, 1.25)
    assert found.refusal == "too long"


def test_evidence_that_is_a_text_has_no_fields() -> None:
    with pytest.raises(ValueError, match="without named fields"):
        Evidence("a line").fields()
