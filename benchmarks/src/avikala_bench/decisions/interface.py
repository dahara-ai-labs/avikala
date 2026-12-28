"""The one interface of a **decision** (C356): a question, its options and the
evidence go in; an answer, a probability for each option and the **decider**'s
name come out.

A decider is a plain rule, wrapped by ``rule_decider``, or an engine's typed
questions (``engine.SystemOneDecider``). A failure is an error, never an answer.
"""

import math
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Annotated, Protocol, Self, cast

from pydantic import Field, JsonValue, model_validator

from avikala_bench.decisions.limits import (
    STRICT_TARGET,
    SUM_TOLERANCE,
    USUAL_TARGET,
)
from avikala_modal.published import Part, optional


class DecisionError(Exception):
    """Something the bench cannot go on from."""


class DeciderError(DecisionError):
    """A decider that gave no usable answer."""


class Option(Part):
    # Options are given in order on the command line, separated by commas.
    name: Annotated[str, Field(pattern=r"^[^,\s]([^,]*[^,\s])?$")]
    description: str | None = optional()


class Question(Part):
    """A decision as written down before its first run: what is asked, the
    options, one or more wordings, and the error that a cut-off must be shown to
    keep under (C354), 0.05 or 0.02. A wording of ``None`` is sent as no
    instructions, as some decision models want."""

    name: Annotated[str, Field(pattern=r"^[a-z0-9][a-z0-9-]{0,63}$")]
    options: Annotated[tuple[Option, ...], Field(min_length=2)]
    wordings: Annotated[dict[str, str | None], Field(min_length=1)]
    target: float

    @model_validator(mode="after")
    def _as_the_plan_allows(self) -> Self:
        if self.target not in (USUAL_TARGET, STRICT_TARGET):
            raise ValueError(f"the target is {USUAL_TARGET} or {STRICT_TARGET}")
        if len(set(self.names)) < len(self.options):
            raise ValueError("an option is named twice")
        return self

    @property
    def names(self) -> tuple[str, ...]:
        return tuple(option.name for option in self.options)

    def description_of(self, name: str) -> str | None:
        return next(o.description for o in self.options if o.name == name)


@dataclass(frozen=True)
class Evidence:
    """What a decider sees: a text or named fields, and pictures if any."""

    state: str | Mapping[str, JsonValue]
    pictures: tuple[Path, ...] = ()

    def fields(self) -> Mapping[str, JsonValue]:
        """The named fields, of evidence that has them."""
        if isinstance(self.state, str):
            raise ValueError("the evidence is a text, without named fields")
        return self.state


@dataclass(frozen=True)
class Answer:
    answer: str | None
    """``None`` where the engine refused the item: no answer, which counts as
    wrong and is never confident."""
    probabilities: Mapping[str, float] | None
    """``None`` for a rule that gives none."""
    decider: str
    seconds: float
    score: float | None = None
    """What a rule that gives no probability for each option states for its
    answer."""

    refusal: str | None = None
    """Why there is no answer, as the engine said it."""

    @property
    def confidence(self) -> float | None:
        """The probability of the answer, or ``None``: an answer without one
        is never unsure, and cannot be given a cut-off."""
        if self.probabilities is None or self.answer is None:
            return self.score
        return self.probabilities[self.answer]


class Decider(Protocol):
    @property
    def name(self) -> str: ...

    def decide(
        self,
        question: Question,
        wording: str,
        order: Sequence[str],
        evidence: Evidence,
    ) -> Answer:
        """``wording`` is a key of the question's wordings, and ``order`` its
        options' names in the order to put them."""
        ...


def picture_type(data: bytes) -> str | None:
    """The media type of a picture a decider can be sent: PNG or JPEG."""
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    return None


def likeliest(probabilities: Mapping[str, float], order: Sequence[str]) -> str:
    """The most probable option; of a tie, the one named first in ``order``."""
    return max(order, key=probabilities.__getitem__)


def _share(value: object, what: str) -> float:
    if (
        isinstance(value, bool)
        or not isinstance(value, int | float)
        or not (math.isfinite(value) and 0 <= value <= 1)
    ):
        raise ValueError(f"{what} is not between 0 and 1")
    return float(value)


def checked_probabilities(
    given: object, question: Question, *, order: Sequence[str]
) -> dict[str, float]:
    """``given`` as a probability for each option, in ``order``. Raise
    ``ValueError`` if it is not that."""
    if not isinstance(given, Mapping):
        raise ValueError("no probability for each option")
    found = cast("Mapping[object, object]", given)
    if missing := [name for name in order if name not in found]:
        raise ValueError(f"no probability for the option {missing[0]!r}")
    if unknown := [name for name in found if name not in question.names]:
        raise ValueError(f"a probability for {unknown[0]!r}, which is no option")
    probabilities = {
        name: _share(found[name], f"the probability of {name!r}") for name in order
    }
    total = sum(probabilities.values())
    # Rounded, so that 0.99 is off by 0.01 and not by a float's error more.
    if round(abs(total - 1), 9) > SUM_TOLERANCE:
        raise ValueError(f"the probabilities sum to {total:.4f}, not to 1")
    return probabilities


Rule = Callable[[Question, Evidence], str | tuple[str, float] | Mapping[str, float]]


def _rules_answer(
    given: object, question: Question
) -> tuple[str, dict[str, float] | None, float | None]:
    """The answer, the probabilities and the score that ``given``, what a rule
    returned, holds."""
    if isinstance(given, Mapping):
        found = cast("object", given)
        probabilities = checked_probabilities(found, question, order=question.names)
        return likeliest(probabilities, question.names), probabilities, None
    answer, score = (
        cast("tuple[object, ...]", given) if isinstance(given, tuple) else (given, None)
    )
    if not isinstance(answer, str) or answer not in question.names:
        raise ValueError(f"{answer!r} is no option")
    return answer, None, None if score is None else _share(score, "the score")


@dataclass(frozen=True)
class RuleDecider:
    name: str
    function: Rule

    def decide(
        self,
        question: Question,
        wording: str,
        order: Sequence[str],
        evidence: Evidence,
    ) -> Answer:
        """A rule reads neither the wording nor the order."""
        started = time.perf_counter()
        try:
            given = self.function(question, evidence)
            seconds = time.perf_counter() - started
            answer, probabilities, score = _rules_answer(given, question)
        except Exception as failed:
            raise DeciderError(
                f"the rule {self.name} failed: {type(failed).__name__}: {failed}"
            ) from failed
        return Answer(answer, probabilities, self.name, seconds, score)


def rule_decider(name: str, function: Rule) -> RuleDecider:
    """A plain rule as a decider. It returns the name of an option, and then
    claims no probability; or the name and a score of its own in 0 to 1, as its
    probability; or a probability for each option."""
    return RuleDecider(name, function)


def decide_over(
    decider: Decider,
    question: Question,
    wording: str,
    orders: Sequence[Sequence[str]],
    evidence: Evidence,
) -> Answer:
    """The decider's answer over one order of the options, or the mean of its
    probabilities over more than one (C355), which takes the time of them
    all. A tie of the means goes to the option the question names first, so
    that the orders' own order changes nothing. No answer in one order is no
    answer."""
    answers = [decider.decide(question, wording, order, evidence) for order in orders]
    if refused := [a for a in answers if a.answer is None]:
        return replace(refused[0], seconds=sum(a.seconds for a in answers))
    given = [a.probabilities for a in answers if a.probabilities is not None]
    if len(answers) == 1 or len(given) < len(answers):
        return answers[0]
    mean = {name: sum(p[name] for p in given) / len(given) for name in orders[0]}
    return Answer(
        likeliest(mean, question.names),
        mean,
        decider.name,
        sum(a.seconds for a in answers),
    )
