"""Counting a blind comparison's readings, on made-up readings."""

from typing import Literal

import pytest

from slm_ocr_bench.blind import count
from slm_ocr_bench.blind.materials import Side


def _fault(
    cause: str,
    kind: count.Kind = "missing",
    units: tuple[str, ...] = (),
    severity: Literal["serious", "minor"] = "serious",
) -> count.Fault:
    return count.Fault(kind=kind, cause=cause, units=list(units), severity=severity)


def test_the_faults_of_one_cause_on_a_page_count_once() -> None:
    faults = [
        _fault("poor scan", units=("u1",)),
        _fault("poor scan", "changed", units=("u2", "new")),
        _fault("broken table", "table-structure", units=("u2",), severity="minor"),
    ]

    assert count.page_counts(faults) == (2, 2)
    assert count.page_counts(faults, serious_only=True) == (1, 2)


def test_what_is_announced_or_cannot_be_told_is_not_a_loss() -> None:
    faults = [_fault("formula", "announced"), _fault("smudge", "cannot-tell")]

    assert count.page_counts(faults) == (0, 0)
    assert count.page_counts(faults, announced=True) == (1, 0)


def test_the_wilson_interval_of_a_known_share() -> None:
    low, high = count.wilson(5, 10)

    assert (round(low, 2), round(high, 2)) == (23.66, 76.34)
    assert count.wilson(0, 0) == (0.0, 0.0)


def test_the_bootstrap_repeats_and_widens_with_its_level() -> None:
    rows = list(range(20))

    def mean(sample: list[int]) -> float:
        return sum(sample) / len(sample)

    narrow = count.bootstrap(rows, mean, draws=500)
    wide = count.bootstrap(rows, mean, draws=500, level=0.999)

    assert narrow == count.bootstrap(rows, mean, draws=500)
    assert wide[0] < narrow[0] < 9.5 < narrow[1] < wide[1]


def _readings() -> dict[str, dict[str, list[count.Fault]]]:
    lost = [_fault("one", units=("u1",))]
    return {f"{n:02}": {"first": lost if n < 4 else [], "second": []} for n in range(5)}


def test_two_converters_are_compared_page_by_page() -> None:
    readings = _readings()
    units = dict.fromkeys(readings, 2)

    figures = count.compare(readings, units, against=["second"], draws=500)

    first = figures["losses"]["converters"]["first"]
    assert (first["losses"], first["per_100_pages"]) == (4, 80.0)
    assert (first["pages_with_a_loss"], first["faulty_units"]) == (4, 4)
    assert first["faulty_units_percent"] == 40.0
    (difference,) = figures["losses"]["differences"]
    assert (difference["of"], difference["minus"]) == ("first", "second")
    assert difference["per_100_pages"] == 80.0
    assert difference["pages"] == {"fewer": 0, "more": 4, "same": 1}
    assert difference["verdict"] == "worse"
    assert figures["comparisons"] == 1
    assert figures["kinds"] == {"first": {"missing": 4}, "second": {}}


def test_several_comparisons_have_wider_intervals() -> None:
    readings = {
        page: {**outputs, "third": outputs["first"]}
        for page, outputs in _readings().items()
    }

    figures = count.compare(
        readings, dict.fromkeys(readings, 2), against=["second"], draws=500
    )

    assert figures["comparisons"] == 2
    assert figures["interval_level"] == 0.975
    assert [d["of"] for d in figures["losses"]["differences"]] == ["first", "third"]


def test_a_page_a_converter_was_not_read_on_is_refused() -> None:
    readings = _readings()
    del readings["00"]["second"]

    with pytest.raises(ValueError, match="00"):
        count.compare(readings, dict.fromkeys(readings, 2), against=["second"])


def test_readings_are_matched_to_converters_by_the_key() -> None:
    outputs = {"X": "second", "Y": "first"}
    key = {"01": Side(page="a/x.pdf", outputs=outputs)}
    reading = count.Reading(page="01", output="Y", faults=[_fault("one")])
    other = count.Reading(page="01", output="X", faults=[])

    named = count.by_converter(key, [reading, other])

    assert [f.cause for f in named["01"]["first"]] == ["one"]
    assert named["01"]["second"] == []
    with pytest.raises(ValueError, match="twice"):
        count.by_converter(key, [reading, other, other])
    with pytest.raises(ValueError, match="no reading"):
        count.by_converter(key, [reading])


def test_the_bootstrap_of_an_even_share_is_the_known_interval() -> None:
    rows = [1] * 50 + [0] * 50

    low, high = count.bootstrap(rows, lambda s: 100 * sum(s) / len(s), draws=4000)

    # The normal approximation of 50 of 100 gives 40.2 to 59.8.
    assert 39 <= low <= 41
    assert 59 <= high <= 61


def test_auroc_is_one_when_every_wrong_region_scores_lower() -> None:
    assert count.auroc([0.1, 0.2], [0.8, 0.9]) == 1.0
    assert count.auroc([0.9], [0.1]) == 0.0
    assert count.auroc([0.5, 0.5], [0.5]) == 0.5
    assert count.auroc([], [0.5]) is None


def test_region_figures_count_what_is_left_out_and_what_is_flagged() -> None:
    def region(key: str, page: str, kind: str = "paragraph") -> count.Region:
        return count.Region(key=key, page=page, type=kind, furniture=False)

    regions = [
        region("a#1", "a"),
        region("a#2", "a"),
        region("b#1", "b"),
        region("b#2", "b"),
        count.Region(key="b#3", page="b", type="page_footer", furniture=True),
        region("b#4", "b"),
    ]
    labels = {"a#1": "wrong", "a#2": "right", "b#1": "right", "b#2": "cannot-tell"}
    scores: dict[str, float | None] = {"a#1": 0.01, "a#2": 0.9, "b#1": 0.8}

    figures = count.region_figures(
        ["a", "b"], regions, scores, labels, budgets=(0.34,), draws=200
    )

    assert (figures["regions"], figures["wrong"], figures["clean_pages"]) == (3, 1, 1)
    assert figures["left_out"] == {
        "header, footer or page number": 1,
        "cannot tell": 1,
        "not labelled": 1,
    }
    assert figures["wrong_not_scored"] == 0
    assert figures["auroc"] == 1.0
    (flag,) = figures["flags"]
    assert (flag["flagged"], flag["wrong_found"], flag["recall_percent"]) == (1, 1, 100)
    assert flag["flags_per_clean_page"] == 0.0
