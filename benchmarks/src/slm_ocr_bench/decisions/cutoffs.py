"""Cut-offs with a guarantee (C354), by Learn then Test, and the exact binomial
tail they rest on.

A cut-off is chosen from a fixed list. For each, the hypothesis "the error among
the answers above it is the target or more" is tested by the exact binomial
tail, at the failure chance divided by the number of cut-offs (Bonferroni). A
cut-off whose hypothesis is rejected is shown to keep the target; the chance
that any cut-off so shown does not is at most the failure chance. The test
assumes that the answers are independent, so it is given one a group.
"""

import hashlib
import math
from collections.abc import Sequence
from typing import Literal

from slm_ocr_bench.decisions.limits import CUT_OFFS, FAILURE_CHANCE, SEED

WhyNone = Literal["too few labels", "too many errors"]


def binomial_at_most(successes: int, trials: int, probability: float) -> float:
    """P(X <= ``successes``) for X of ``trials`` independent trials, each with
    ``probability`` of success."""
    if successes >= trials or probability <= 0:
        return 1.0
    if probability >= 1:
        return 0.0
    # In logarithms: the binomial coefficients of a large sample overflow a float.
    success, failure = math.log(probability), math.log1p(-probability)
    all_of = math.lgamma(trials + 1)
    return min(
        1.0,
        math.fsum(
            math.exp(
                all_of
                - math.lgamma(count + 1)
                - math.lgamma(trials - count + 1)
                + count * success
                + (trials - count) * failure
            )
            for count in range(successes + 1)
        ),
    )


def upper_limit(wrong: int, answers: int, *, level: float = 0.95) -> float:
    """The exact one-sided upper limit (Clopper-Pearson) of the error, of which
    ``wrong`` of ``answers`` were seen."""
    if wrong >= answers:
        return 1.0
    low, high = 0.0, 1.0
    for _ in range(60):
        middle = (low + high) / 2
        if binomial_at_most(wrong, answers, middle) > 1 - level:
            low = middle
        else:
            high = middle
    return high


def one_a_unit(items: Sequence[tuple[str, str]], *, seed: int = SEED) -> list[int]:
    """The index of one item of each unit, of ``items`` given as (unit, id).
    The draw depends on the seed, the unit and the ids, and on nothing that was
    answered."""

    def rank(index: int) -> bytes:
        unit, item = items[index]
        return hashlib.sha256(f"{seed}\0{unit}\0{item}".encode()).digest()

    drawn: dict[str, int] = {}
    for index, (unit, _) in enumerate(items):
        if unit not in drawn or rank(index) < rank(drawn[unit]):
            drawn[unit] = index
    return [drawn[unit] for unit in sorted(drawn)]


def choose(
    answers: Sequence[tuple[float, bool]],
    *,
    target: float,
    failure: float = FAILURE_CHANCE,
    cut_offs: Sequence[float] = CUT_OFFS,
) -> float | None:
    """The lowest of ``cut_offs`` above which the error is shown to be under
    ``target``, at a chance ``failure`` of being wrong about any of them, or
    none. ``answers`` are independent: each one's confidence and whether it is
    right."""
    for cut_off in sorted(cut_offs):
        above = [right for confidence, right in answers if confidence > cut_off]
        wrong = above.count(False)
        if binomial_at_most(wrong, len(above), target) <= failure / len(cut_offs):
            return cut_off
    return None


def why_none(
    answers: Sequence[tuple[float, bool]],
    *,
    target: float,
    failure: float = FAILURE_CHANCE,
    cut_offs: Sequence[float] = CUT_OFFS,
) -> WhyNone:
    """Why ``choose`` gave no cut-off: too few answers to show the target even
    without an error, or too many errors among them."""
    above_lowest = sum(confidence > min(cut_offs) for confidence, _ in answers)
    if binomial_at_most(0, above_lowest, target) > failure / len(cut_offs):
        return "too few labels"
    return "too many errors"
