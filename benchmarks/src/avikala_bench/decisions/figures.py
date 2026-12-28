"""The figures of a **decider**'s answers, as pure functions.

A **unit** is the page or document that items come from. Every interval but the
binomial one is a percentile interval of a bootstrap over units, with a fixed
seed, so that the same answers give the same figures again and two deciders on
the same items are resampled alike. A percentile of time is the nearest rank.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Literal

import numpy as np

from avikala_bench.decisions.cutoffs import one_a_unit, upper_limit
from avikala_bench.decisions.limits import (
    BOOTSTRAP_RESAMPLES,
    CALIBRATION_BINS,
    CONFIDENT,
    INTERVAL_LEVEL,
    MAX_CONFIDENTLY_WRONG,
    MIN_CONFIDENT_ANSWERS,
    MIN_CONFIDENT_UNITS,
    SEED,
)


@dataclass(frozen=True)
class Interval:
    value: float
    low: float
    high: float


@dataclass(frozen=True)
class Above:
    """The answers given with more than some probability, and their errors."""

    answers: int
    wrong: int
    share: float | None
    units: int
    wrong_one_a_unit: int
    upper_95: float | None
    """The exact one-sided upper 95 % limit of the error, on one answer a unit,
    as answers of one unit are not independent."""


@dataclass(frozen=True)
class ConfidentlyWrong(Above):
    """The claim of C352 over the answers above ``CONFIDENT``."""

    status: Literal["held", "not held", "not shown"]


@dataclass(frozen=True)
class Count:
    right: int
    answers: int


@dataclass(frozen=True)
class Seconds:
    median: Interval
    p95: Interval


class _Resamples:
    """The resamples of the units of some items: for each resample, how often
    each unit is in it."""

    def __init__(self, units: Sequence[str]) -> None:
        names = {name: index for index, name in enumerate(sorted(set(units)))}
        self.unit = np.array([names[name] for name in units], dtype=np.int64)
        """The unit of each item."""
        self.units = len(names)
        generator = np.random.default_rng(SEED)
        size = (BOOTSTRAP_RESAMPLES, self.units)
        drawn = generator.integers(0, self.units, size=size)
        drawn += self.units * np.arange(BOOTSTRAP_RESAMPLES)[:, None]
        self.weights = np.bincount(drawn.ravel(), minlength=drawn.size).reshape(size)

    def sums(self, values: np.ndarray) -> np.ndarray:
        """The sum of ``values``, one an item, over each unit."""
        return np.bincount(self.unit, weights=values, minlength=self.units)

    def sizes(self) -> np.ndarray:
        """The number of items of each resample."""
        return self.weights @ np.bincount(self.unit, minlength=self.units)


def _interval(value: float, resampled: np.ndarray) -> Interval:
    tail = (1 - INTERVAL_LEVEL) / 2
    low, high = np.quantile(resampled, [tail, 1 - tail])
    return Interval(value, float(low), float(high))


def _mean(values: Sequence[float], units: Sequence[str]) -> Interval:
    given = np.array(values, dtype=np.float64)
    resamples = _Resamples(units)
    means = resamples.weights @ resamples.sums(given) / resamples.sizes()
    return _interval(float(given.mean()), means)


def share_right(right: Sequence[bool], units: Sequence[str]) -> Interval:
    return _mean([float(one) for one in right], units)


def difference(
    first: Sequence[bool], second: Sequence[bool], units: Sequence[str]
) -> Interval:
    """The share right of ``first`` less that of ``second``, both on the same
    items in the same order, over the same resamples."""
    paired = [float(a) - float(b) for a, b in zip(first, second, strict=True)]
    return _mean(paired, units)


def brier(
    truths: Sequence[str],
    probabilities: Sequence[Mapping[str, float]],
    units: Sequence[str],
) -> Interval:
    """The mean over the answers of the squared differences, summed over the
    options, between each option's probability and 1 for the right one or 0."""
    squares = [
        sum((p - (option == truth)) ** 2 for option, p in given.items())
        for truth, given in zip(truths, probabilities, strict=True)
    ]
    return _mean(squares, units)


def calibration_error(
    right: Sequence[bool], confidences: Sequence[float], units: Sequence[str]
) -> Interval:
    """The expected calibration error: over ten bins of equal width of the
    answer's probability, the difference between the share right and the mean
    probability, weighted by the share of the answers in the bin."""
    sure = np.array(confidences, dtype=np.float64)
    gap = np.array(right, dtype=np.float64) - sure
    bins = np.minimum((sure * CALIBRATION_BINS).astype(np.int64), CALIBRATION_BINS - 1)
    resamples = _Resamples(units)
    by_bin = np.stack(
        [resamples.sums(gap * (bins == b)) for b in range(CALIBRATION_BINS)], axis=1
    )
    value = np.abs(by_bin.sum(axis=0)).sum() / len(right)
    resampled = np.abs(resamples.weights @ by_bin).sum(axis=1) / resamples.sizes()
    return _interval(float(value), resampled)


def above(
    right: Sequence[bool],
    confidences: Sequence[float],
    items: Sequence[tuple[str, str]],
    cut_off: float,
) -> Above:
    """Of the answers more probable than ``cut_off``, how many are wrong.
    ``items`` are each answer's (unit, id)."""
    chosen = [i for i, confidence in enumerate(confidences) if confidence > cut_off]
    drawn = one_a_unit([items[i] for i in chosen])
    wrong = sum(not right[i] for i in chosen)
    wrong_drawn = sum(not right[chosen[i]] for i in drawn)
    return Above(
        answers=len(chosen),
        wrong=wrong,
        share=wrong / len(chosen) if chosen else None,
        units=len(drawn),
        wrong_one_a_unit=wrong_drawn,
        upper_95=upper_limit(wrong_drawn, len(drawn)) if drawn else None,
    )


def confidently_wrong(
    right: Sequence[bool],
    confidences: Sequence[float],
    items: Sequence[tuple[str, str]],
) -> ConfidentlyWrong:
    found = above(right, confidences, items, CONFIDENT)
    if (
        found.share is None
        or found.answers < MIN_CONFIDENT_ANSWERS
        or found.units < MIN_CONFIDENT_UNITS
    ):
        status = "not shown"
    else:
        status = "held" if found.share <= MAX_CONFIDENTLY_WRONG else "not held"
    return ConfidentlyWrong(**vars(found), status=status)


def by_option(
    options: Sequence[str], truths: Sequence[str], right: Sequence[bool]
) -> dict[str, Count]:
    """Of the items each option is the right answer of, how many were right."""
    return {
        option: Count(
            right=sum(
                correct
                for truth, correct in zip(truths, right, strict=True)
                if truth == option
            ),
            answers=sum(truth == option for truth in truths),
        )
        for option in options
    }


# Resamples taken at a time where a row holds every item, to bound the memory.
_BLOCK = 500


def seconds(values: Sequence[float], units: Sequence[str]) -> Seconds:
    """The median and the 95th percentile of the time an item takes."""
    resamples = _Resamples(units)
    order = np.argsort(values, kind="stable")
    ordered = np.array(values, dtype=np.float64)[order]
    percents = (50, 95)
    resampled: dict[int, list[np.ndarray]] = {percent: [] for percent in percents}
    for start in range(0, BOOTSTRAP_RESAMPLES, _BLOCK):
        weights = resamples.weights[start : start + _BLOCK, resamples.unit[order]]
        reached = np.cumsum(weights, axis=1)
        for percent in percents:
            # ceil(percent x n / 100), in whole numbers.
            ranks = -(-percent * reached[:, -1] // 100)
            resampled[percent].append(ordered[(reached >= ranks[:, None]).argmax(1)])
    median, p95 = (
        _interval(
            float(ordered[-(-percent * len(ordered) // 100) - 1]),
            np.concatenate(resampled[percent]),
        )
        for percent in percents
    )
    return Seconds(median=median, p95=p95)
