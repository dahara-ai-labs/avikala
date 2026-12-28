"""Tests of the figures of the decisions bench, from made-up answers whose
figures are worked out by hand."""

import pytest

from avikala_bench.decisions import figures

# Four answers of two options, one a group: three right, one confidently wrong.
RIGHT = [True, True, True, False]
CONFIDENCES = [0.95, 0.75, 0.55, 0.95]
GROUPS = ["a", "b", "c", "d"]


def probabilities(chosen: str, confidence: float) -> dict[str, float]:
    other = "no" if chosen == "yes" else "yes"
    return {chosen: confidence, other: 1 - confidence}


def units(count: int) -> list[str]:
    return [f"u{number}" for number in range(count)]


def items(names: list[str]) -> list[tuple[str, str]]:
    return [(unit, f"item-{number}") for number, unit in enumerate(names)]


def test_the_brier_score_sums_the_squares_over_the_options() -> None:
    # The right answer is "yes" everywhere; the fourth answer is "no".
    given = [
        probabilities("yes", 0.95),
        probabilities("yes", 0.75),
        probabilities("yes", 0.55),
        probabilities("no", 0.95),
    ]

    found = figures.brier(["yes"] * 4, given, GROUPS)

    # 2 x (0.05^2, 0.25^2, 0.45^2, 0.95^2) = 0.005, 0.125, 0.405, 1.805.
    assert found.value == pytest.approx(0.585)
    assert found.low < found.value < found.high


def test_the_brier_score_has_an_interval_over_units() -> None:
    # One unit certainly right (0) and one certainly wrong (2).
    given = [probabilities("yes", 1.0), probabilities("no", 1.0)]

    found = figures.brier(["yes", "yes"], given, ["a", "b"])

    assert (found.value, found.low, found.high) == (1.0, 0.0, 2.0)


def test_the_calibration_error_is_taken_in_ten_fixed_bins() -> None:
    found = figures.calibration_error(RIGHT, CONFIDENCES, GROUPS)

    # Bin 0.9: two answers, half right, 0.95 sure: 2/4 x 0.45. Bin 0.7:
    # 1/4 x 0.25. Bin 0.5: 1/4 x 0.45.
    assert found.value == pytest.approx(0.4)


def test_a_certain_answer_falls_in_the_last_bin() -> None:
    found = figures.calibration_error([True, False], [1.0, 0.9], ["a", "a"])

    assert found.value == pytest.approx(abs(0.5 - 0.95))


def test_the_calibration_error_has_an_interval_over_units() -> None:
    found = figures.calibration_error([True, False], [1.0, 1.0], ["a", "b"])

    assert (found.value, found.low, found.high) == (0.5, 0.0, 1.0)


def test_one_wrong_of_two_confident_answers_is_not_shown() -> None:
    found = figures.confidently_wrong(RIGHT, CONFIDENCES, items(GROUPS))

    assert (found.answers, found.wrong, found.share, found.units) == (2, 1, 0.5, 2)
    # One-sided: 1 - p^2 = 0.05 at p = sqrt(0.95).
    assert found.upper_95 == pytest.approx(0.95**0.5)
    assert found.status == "not shown"


@pytest.mark.parametrize(
    ("answers", "of_units", "wrong", "status"),
    [
        (150, 150, 3, "held"),
        (150, 150, 4, "not held"),
        (149, 149, 0, "not shown"),
        (200, 100, 0, "held"),
        (200, 99, 0, "not shown"),
    ],
)
def test_at_most_2_percent_of_150_confident_answers_from_100_units_may_be_wrong(
    answers: int, of_units: int, wrong: int, status: str
) -> None:
    right = [False] * wrong + [True] * (answers - wrong)
    named = [f"u{number % of_units}" for number in range(answers)]

    found = figures.confidently_wrong(right, [0.99] * answers, items(named))

    assert (found.answers, found.wrong, found.units) == (answers, wrong, of_units)
    assert found.status == status


def test_the_upper_limit_is_on_one_answer_a_unit() -> None:
    named = units(150) * 2

    found = figures.confidently_wrong([True] * 300, [0.99] * 300, items(named))

    # No error in 150 units: about 2 %, not the 1 % of 300 answers.
    assert found.upper_95 == pytest.approx(1 - 0.05 ** (1 / 150))
    assert found.upper_95 == pytest.approx(0.019773, abs=1e-6)
    assert found.wrong_one_a_unit == 0


def test_an_answer_at_0_90_is_not_above_it() -> None:
    found = figures.confidently_wrong([False, False], [0.90, 0.91], items(["a", "b"]))

    assert (found.answers, found.wrong) == (1, 1)


def test_with_no_confident_answer_there_is_no_share() -> None:
    found = figures.confidently_wrong([False], [0.6], items(["a"]))

    assert (found.answers, found.share, found.upper_95) == (0, None, None)


def test_the_answers_above_a_cut_off_and_their_errors() -> None:
    found = figures.above(RIGHT, CONFIDENCES, items(GROUPS), 0.7)

    assert (found.answers, found.wrong, found.units) == (3, 1, 3)
    assert found.share == pytest.approx(1 / 3)
    assert found.upper_95 is not None


def test_the_share_right_has_an_interval_from_resampling_the_units() -> None:
    # Two units of two answers, one all right and one all wrong: a resample
    # holds neither, one or both of the right unit, with 1/4, 1/2 and 1/4.
    found = figures.share_right([True, True, False, False], ["a", "a", "b", "b"])

    assert (found.value, found.low, found.high) == (0.5, 0.0, 1.0)


def test_answers_of_one_unit_are_resampled_together() -> None:
    # One unit: every resample is the unit itself.
    found = figures.share_right(RIGHT, ["a"] * 4)

    assert (found.value, found.low, found.high) == (0.75, 0.75, 0.75)


def test_the_paired_difference_uses_the_same_resamples_for_both() -> None:
    right = [True, False, True, False]

    same = figures.difference(right, right, GROUPS)
    assert (same.value, same.low, same.high) == (0.0, 0.0, 0.0)

    # The first is right once more than the second in every unit, so in every
    # resample.
    ahead = figures.difference(
        [True, True, True, True],
        [False, True, False, True],
        ["a", "a", "b", "b"],
    )
    assert (ahead.value, ahead.low, ahead.high) == (0.5, 0.5, 0.5)


def test_the_same_answers_give_the_same_interval_again() -> None:
    right = [number % 3 != 0 for number in range(60)]
    named = [f"g{number // 2}" for number in range(60)]

    first = figures.share_right(right, named)
    again = figures.share_right(right, named)

    assert first == again
    assert first.low < first.value < first.high


def test_right_answers_are_counted_by_the_option_that_is_right() -> None:
    found = figures.by_option(
        ["yes", "no", "maybe"],
        ["yes", "yes", "no", "yes"],
        [True, False, True, True],
    )

    assert {name: (count.right, count.answers) for name, count in found.items()} == {
        "yes": (2, 3),
        "no": (1, 1),
        "maybe": (0, 0),
    }


def test_the_median_and_the_95th_percentile_are_the_nearest_rank() -> None:
    values = [float(value) for value in range(20, 0, -1)]

    found = figures.seconds(values, units(20))

    assert (found.median.value, found.p95.value) == (10.0, 19.0)
    assert found.median.low < 10.0 < found.median.high


def test_the_median_time_has_an_interval_over_units() -> None:
    found = figures.seconds([1.0, 1.0, 3.0, 3.0], ["a", "a", "b", "b"])

    assert (found.median.value, found.median.low, found.median.high) == (1.0, 1.0, 3.0)
