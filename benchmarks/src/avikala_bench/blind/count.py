"""Count a comparison's readings, with intervals.

A loss is one cause of faults on one page. Figures per 100 pages have bootstrap
intervals over pages, shares of pages Wilson intervals, and the difference of two
converters is taken page by page. With several differences, each also has an
interval at the level that keeps them all, together, at 95 % (Bonferroni).
"""

import math
import random
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from typing import Literal, TypedDict

from pydantic import BaseModel, ConfigDict

from avikala_bench.blind.materials import Side

Kind = Literal[
    "missing",
    "changed",
    "garbled",
    "invented",
    "table-structure",
    "order",
    "announced",
    "cannot-tell",
]
# Neither is a loss: a user sees what is announced, and "cannot tell" is no finding.
_NOT_LOSSES = ("announced", "cannot-tell")
_Variant = Literal["losses", "with_announced", "serious_only"]


class Fault(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    units: list[str] = []
    kind: Kind
    cause: str
    severity: Literal["serious", "minor"]
    what: str = ""


class Reading(BaseModel):
    """What the reader found in one output of one page."""

    model_config = ConfigDict(extra="forbid", strict=True)

    page: str
    output: str
    faults: list[Fault]


class Region(BaseModel):
    model_config = ConfigDict(extra="ignore", strict=True)

    key: str
    page: str
    type: str
    furniture: bool
    # Why it has no crop to score: the pipeline failed it, or it holds nothing.
    unscorable: str | None = None


class Label(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    i: int
    v: Literal["right", "wrong", "cannot-tell"]
    note: str = ""


class PageLabels(BaseModel):
    """The verdicts on a page's regions, and the content that lies in none."""

    model_config = ConfigDict(extra="forbid", strict=True)

    page: str
    regions: list[Label]
    outside: list[str] = []


def page_counts(
    faults: Sequence[Fault], *, announced: bool = False, serious_only: bool = False
) -> tuple[int, int]:
    """The losses on a page, one for each cause, and its faulty content units."""
    skipped = ("cannot-tell",) if announced else _NOT_LOSSES
    kept = [
        f
        for f in faults
        if f.kind not in skipped and (not serious_only or f.severity == "serious")
    ]
    units = {unit for f in kept for unit in f.units if unit != "new"}
    return len({f.cause for f in kept}), len(units)


def wilson(hits: int, total: int, z: float = 1.96) -> tuple[float, float]:
    """The Wilson interval of a share, in per cent."""
    if not total:
        return (0.0, 0.0)
    share = hits / total
    denominator = 1 + z * z / total
    centre = (share + z * z / (2 * total)) / denominator
    spread = share * (1 - share) / total + z * z / (4 * total * total)
    half = z * math.sqrt(spread) / denominator
    return (100 * (centre - half), 100 * (centre + half))


def bootstrap[T](
    rows: Sequence[T],
    statistic: Callable[[list[T]], float],
    *,
    draws: int = 20000,
    seed: int = 1,
    level: float = 0.95,
) -> tuple[float, float]:
    """The percentile interval of ``statistic`` over resamples of ``rows``."""
    rng = random.Random(seed)  # noqa: S311 - a repeatable resample
    values = sorted(statistic(rng.choices(rows, k=len(rows))) for _ in range(draws))
    tail = (1 - level) / 2
    return values[int(tail * (draws - 1))], values[int((1 - tail) * (draws - 1))]


def by_converter(
    key: Mapping[str, Side], readings: Sequence[Reading]
) -> dict[str, dict[str, list[Fault]]]:
    """Each page's faults under the converters' names. Every output of the key
    must have been read once."""
    read: dict[tuple[str, str], list[Fault]] = {}
    for reading in readings:
        if (reading.page, reading.output) in read:
            raise ValueError(f"page {reading.page} {reading.output} is read twice")
        read[reading.page, reading.output] = reading.faults
    named: dict[str, dict[str, list[Fault]]] = {}
    for page, side in key.items():
        for letter, converter in side["outputs"].items():
            if (page, letter) not in read:
                raise ValueError(f"no reading of page {page} output {letter}")
            named.setdefault(page, {})[converter] = read[page, letter]
    return named


class ConverterFigures(TypedDict):
    losses: int
    per_100_pages: float
    per_100_pages_95: tuple[float, float]
    pages_with_a_loss: int
    pages_with_a_loss_percent_95: tuple[float, float]
    faulty_units: int
    content_units: int
    faulty_units_percent: float
    faulty_units_percent_95: tuple[float, float]


class Difference(TypedDict):
    of: str
    minus: str
    per_100_pages: float
    interval_95: tuple[float, float]
    interval_adjusted: tuple[float, float]
    units_points: float
    units_points_95: tuple[float, float]
    pages: dict[str, int]
    # By the adjusted interval: "better" is fewer losses, excluding zero.
    verdict: Literal["better", "worse", "not shown"]


class Variant(TypedDict):
    converters: dict[str, ConverterFigures]
    differences: list[Difference]


class Comparison(TypedDict):
    pages: int
    comparisons: int
    interval_level: float
    losses: Variant
    with_announced: Variant
    serious_only: Variant
    kinds: dict[str, dict[str, int]]


# A page's losses and faulty units, and its content units.
_Row = tuple[tuple[int, int], int]


def _converter(rows: list[_Row], draws: int) -> ConverterFigures:
    def per_100(sample: list[_Row]) -> float:
        return 100 * sum(r[0][0] for r in sample) / len(sample)

    def share(sample: list[_Row]) -> float:
        return 100 * sum(r[0][1] for r in sample) / max(sum(r[1] for r in sample), 1)

    hit = sum(r[0][0] > 0 for r in rows)
    return ConverterFigures(
        losses=sum(r[0][0] for r in rows),
        per_100_pages=per_100(rows),
        per_100_pages_95=bootstrap(rows, per_100, draws=draws),
        pages_with_a_loss=hit,
        pages_with_a_loss_percent_95=wilson(hit, len(rows)),
        faulty_units=sum(r[0][1] for r in rows),
        content_units=sum(r[1] for r in rows),
        faulty_units_percent=share(rows),
        faulty_units_percent_95=bootstrap(rows, share, draws=draws),
    )


def _difference(
    of: str, minus: str, pairs: list[tuple[_Row, _Row]], level: float, draws: int
) -> Difference:
    def per_100(sample: list[tuple[_Row, _Row]]) -> float:
        return 100 * sum(a[0][0] - b[0][0] for a, b in sample) / len(sample)

    def points(sample: list[tuple[_Row, _Row]]) -> float:
        total = max(sum(a[1] for a, _ in sample), 1)
        return 100 * sum(a[0][1] - b[0][1] for a, b in sample) / total

    low, high = bootstrap(pairs, per_100, draws=draws, level=level)
    fewer = sum(a[0][0] < b[0][0] for a, b in pairs)
    more = sum(a[0][0] > b[0][0] for a, b in pairs)
    return Difference(
        of=of,
        minus=minus,
        per_100_pages=per_100(pairs),
        interval_95=bootstrap(pairs, per_100, draws=draws),
        interval_adjusted=(low, high),
        units_points=points(pairs),
        units_points_95=bootstrap(pairs, points, draws=draws),
        pages={"fewer": fewer, "more": more, "same": len(pairs) - fewer - more},
        verdict="better" if high < 0 else "worse" if low > 0 else "not shown",
    )


def compare(
    readings: Mapping[str, Mapping[str, Sequence[Fault]]],
    units: Mapping[str, int],
    *,
    against: Sequence[str] = (),
    draws: int = 20000,
) -> Comparison:
    """The figures of each converter, and the difference of every converter from
    each of those named ``against``."""
    pages = sorted(readings)
    converters = sorted({name for page in pages for name in readings[page]})
    for page in pages:
        if set(readings[page]) != set(converters):
            raise ValueError(f"page {page} was not read for every converter")
    pairs: list[tuple[str, str]] = []
    for reference in against:
        if reference not in converters:
            raise ValueError(f"{reference} is not one of {converters}")
        pairs += [
            (name, reference)
            for name in converters
            if name != reference and (reference, name) not in pairs
        ]
    level = 1 - 0.05 / max(len(pairs), 1)

    def variant(announced: bool = False, serious_only: bool = False) -> Variant:
        rows: dict[str, list[_Row]] = {
            name: [
                (
                    page_counts(
                        readings[page][name],
                        announced=announced,
                        serious_only=serious_only,
                    ),
                    units[page],
                )
                for page in pages
            ]
            for name in converters
        }
        return Variant(
            converters={n: _converter(rows[n], draws) for n in converters},
            differences=[
                _difference(
                    of,
                    minus,
                    list(zip(rows[of], rows[minus], strict=True)),
                    level,
                    draws,
                )
                for of, minus in pairs
            ],
        )

    kinds: dict[str, dict[str, int]] = {}
    for name in converters:
        # A cause counts once, under the kind it was first given.
        first = {
            (p, f.cause): f.kind for p in pages for f in reversed(readings[p][name])
        }
        kinds[name] = dict(Counter(first.values()).most_common())
    return Comparison(
        pages=len(pages),
        comparisons=len(pairs),
        interval_level=level,
        losses=variant(),
        with_announced=variant(announced=True),
        serious_only=variant(serious_only=True),
        kinds=kinds,
    )


class Agreement(TypedDict):
    judged: int
    agreement_percent: float
    # Cohen's kappa; None where either reader gave every item the same verdict.
    kappa: float | None


class Agreements(TypedDict):
    # Over each page's outputs: did the reader find a loss in it.
    has_a_loss: Agreement
    # Over each output's content units: did the reader find it faulty.
    faulty_unit: Agreement
    # Each converter's losses per 100 pages, by the first and the second reading.
    per_100_pages: dict[str, tuple[float, float]]


def _agreement(pairs: Sequence[tuple[bool, bool]]) -> Agreement:
    total = len(pairs)
    same = sum(a == b for a, b in pairs) / total
    first = sum(a for a, _ in pairs) / total
    second = sum(b for _, b in pairs) / total
    by_chance = first * second + (1 - first) * (1 - second)
    kappa = None if by_chance == 1 else (same - by_chance) / (1 - by_chance)
    return Agreement(judged=total, agreement_percent=100 * same, kappa=kappa)


def _faulty_units(faults: Sequence[Fault]) -> set[str]:
    return {u for f in faults if f.kind not in _NOT_LOSSES for u in f.units}


def agreement(
    first: Mapping[str, Mapping[str, Sequence[Fault]]],
    second: Mapping[str, Mapping[str, Sequence[Fault]]],
    units: Mapping[str, Sequence[str]],
) -> Agreements:
    """How far two independent readings of the same outputs agree."""
    read = [(page, name) for page in sorted(first) for name in sorted(first[page])]
    losses = [
        (page_counts(first[p][n])[0] > 0, page_counts(second[p][n])[0] > 0)
        for p, n in read
    ]
    judged: list[tuple[bool, bool]] = []
    for page, name in read:
        a = _faulty_units(first[page][name])
        b = _faulty_units(second[page][name])
        judged += [(unit in a, unit in b) for unit in units[page]]
    names = sorted({name for _, name in read})

    def per_100(
        reading: Mapping[str, Mapping[str, Sequence[Fault]]], name: str
    ) -> float:
        return 100 * sum(page_counts(reading[p][name])[0] for p in first) / len(first)

    return Agreements(
        has_a_loss=_agreement(losses),
        faulty_unit=_agreement(judged),
        per_100_pages={n: (per_100(first, n), per_100(second, n)) for n in names},
    )


def auroc(wrong: Sequence[float], right: Sequence[float]) -> float | None:
    """The chance that a wrong region scores below a right one; a tie is half."""
    if not wrong or not right:
        return None
    wins = sum((w < r) + (w == r) / 2 for w in wrong for r in right)
    return wins / (len(wrong) * len(right))


class Flag(TypedDict):
    budget: float
    flagged: int
    wrong_found: int
    recall_percent: float
    recall_95: tuple[float, float]
    # Of all the wrong regions, those with no score among them.
    recall_of_all_wrong_percent: float
    precision_percent: float
    flags_per_clean_page: float


class RegionFigures(TypedDict):
    pages: int
    clean_pages: int
    regions: int
    wrong: int
    # Labelled wrong and with no score: not caught by any budget.
    wrong_not_scored: int
    left_out: dict[str, int]
    flags: list[Flag]
    auroc: float | None
    auroc_by_type: dict[str, float | None]


# A region's score, whether it is wrong, its page and its type.
_Scored = tuple[float, bool, str, str]


def region_figures(
    pages: Sequence[str],
    regions: Sequence[Region],
    scores: Mapping[str, float | None],
    labels: Mapping[str, str],
    *,
    budgets: Sequence[float] = (0.05, 0.10, 0.20),
    draws: int = 4000,
) -> RegionFigures:
    """How many of the regions labelled wrong are among the lowest scored. A key
    with no score, or a score of None, was not scored and is counted as left out."""
    by_page: dict[str, list[_Scored]] = {page: [] for page in pages}
    left_out: Counter[str] = Counter()
    for region in regions:
        label = labels.get(region.key)
        score = scores.get(region.key)
        if region.furniture:
            left_out["header, footer or page number"] += 1
        elif label is None:
            left_out["not labelled"] += 1
        elif label == "cannot-tell":
            left_out["cannot tell"] += 1
        elif score is None:
            left_out[f"not scored, labelled {label}"] += 1
        else:
            scored = (score, label == "wrong", region.page, region.type)
            by_page[region.page].append(scored)
    unmatched = len(set(labels) - {region.key for region in regions})
    if unmatched:
        left_out["label with no region"] = unmatched
    unscored = left_out["not scored, labelled wrong"]
    rows = list(by_page.values())
    flat = [region for row in rows for region in row]
    wrong = sum(r[1] for r in flat)
    clean = {page for page, row in by_page.items() if not any(r[1] for r in row)}

    def lowest(sample: list[list[_Scored]], budget: float) -> list[_Scored]:
        ranked = sorted((r for row in sample for r in row), key=lambda r: r[0])
        return ranked[: max(1, round(budget * len(ranked)))]

    def recall(sample: list[list[_Scored]], budget: float) -> float:
        total = sum(r[1] for row in sample for r in row)
        found = sum(r[1] for r in lowest(sample, budget))
        return 100 * found / total if total else 0.0

    def flag(budget: float) -> Flag:
        flagged = lowest(rows, budget)
        hit = sum(r[1] for r in flagged)
        on_clean = sum(r[2] in clean for r in flagged)
        return Flag(
            budget=budget,
            flagged=len(flagged),
            wrong_found=hit,
            recall_percent=recall(rows, budget),
            recall_95=bootstrap(rows, lambda s: recall(s, budget), draws=draws),
            recall_of_all_wrong_percent=(
                100 * hit / (wrong + unscored) if wrong + unscored else 0.0
            ),
            precision_percent=100 * hit / len(flagged),
            flags_per_clean_page=on_clean / max(len(clean), 1),
        )

    def of(sample: Sequence[_Scored]) -> float | None:
        return auroc([r[0] for r in sample if r[1]], [r[0] for r in sample if not r[1]])

    return RegionFigures(
        pages=len(rows),
        clean_pages=len(clean),
        regions=len(flat),
        wrong=wrong,
        wrong_not_scored=unscored,
        left_out=dict(+left_out),
        flags=[flag(budget) for budget in budgets] if flat else [],
        auroc=of(flat),
        auroc_by_type={
            kind: of([r for r in flat if r[3] == kind])
            for kind in sorted({r[3] for r in flat})
        },
    )
