"""Tests of the cut-offs chosen by Learn then Test (C354), and of the promise
they keep over many made-up samples."""

import random

import pytest

from slm_ocr_bench.decisions import cutoffs


def test_the_binomial_tail_is_exact() -> None:
    # Of 4 tosses of a fair coin, at most 1 head: (1 + 4) / 16.
    assert cutoffs.binomial_at_most(1, 4, 0.5) == pytest.approx(5 / 16)
    assert cutoffs.binomial_at_most(4, 4, 0.5) == pytest.approx(1.0)
    assert cutoffs.binomial_at_most(0, 10, 0.0) == 1.0
    assert cutoffs.binomial_at_most(9, 10, 1.0) == 0.0


def test_the_tail_of_a_large_sample_does_not_overflow() -> None:
    assert cutoffs.binomial_at_most(2500, 5000, 0.5) == pytest.approx(0.5, abs=0.01)


@pytest.mark.parametrize(("target", "needed"), [(0.02, 194), (0.05, 77)])
def test_the_fewest_answers_that_can_show_a_target_are_as_the_plan_says(
    target: float, needed: int
) -> None:
    enough = [(0.99, True)] * needed

    assert cutoffs.choose(enough, target=target) == 0.6
    assert cutoffs.choose(enough[:-1], target=target) is None


def test_the_lowest_cut_off_that_is_shown_is_chosen() -> None:
    # 100 wrong answers at 0.65 and 100 right ones at 0.85: above 0.60 half are
    # wrong, above 0.70 none is.
    answers = [(0.65, False)] * 100 + [(0.85, True)] * 100

    assert cutoffs.choose(answers, target=0.05) == 0.7


def test_an_answer_at_a_cut_off_is_not_above_it() -> None:
    answers = [(0.95, True)] * 100

    assert cutoffs.choose(answers, target=0.05) == 0.6
    assert cutoffs.choose(answers, target=0.05, cut_offs=(0.95,)) is None


def test_why_there_is_no_cut_off_is_said() -> None:
    # 76 right answers are one too few to show 5 %; 77 with 30 wrong are not.
    assert cutoffs.why_none([(0.99, True)] * 76, target=0.05) == "too few labels"
    mixed = [(0.99, True)] * 47 + [(0.99, False)] * 30
    assert cutoffs.why_none(mixed, target=0.05) == "too many errors"
    # Enough labels, but too few of them above the lowest cut-off.
    unsure = [(0.99, True)] * 40 + [(0.55, True)] * 100
    assert cutoffs.why_none(unsure, target=0.05) == "too few labels"


def test_one_answer_is_drawn_from_each_unit_whatever_its_order() -> None:
    items = [(f"g{number % 5}", f"item-{number}") for number in range(30)]

    drawn = cutoffs.one_a_unit(items)

    assert sorted(items[index][0] for index in drawn) == [f"g{n}" for n in range(5)]
    reordered = list(reversed(items))
    assert {reordered[index] for index in cutoffs.one_a_unit(reordered)} == {
        items[index] for index in drawn
    }


def chosen_share(error: float, *, samples: int = 1000) -> float:
    """The share of ``samples`` made-up samples in which a cut-off is chosen,
    for a decider that is wrong in ``error`` of its answers, however sure it
    says it is. A page's five answers are right or wrong together, and one a
    page is tested."""
    generator = random.Random(20261227)  # noqa: S311 - made-up samples
    items = [(f"p{page}", f"p{page}-{n}") for page in range(400) for n in range(5)]
    drawn = cutoffs.one_a_unit(items)
    chosen = 0
    for _ in range(samples):
        answers: list[tuple[float, bool]] = []
        for _ in range(400):
            right = generator.random() >= error
            answers += [(generator.uniform(0.5, 1.0), right) for _ in range(5)]
        tested = [answers[index] for index in drawn]
        chosen += cutoffs.choose(tested, target=0.05, failure=0.10) is not None
    return chosen / samples


def test_an_error_just_over_the_target_passes_in_at_most_the_stated_share() -> None:
    # Every cut-off's true error is just over 0.05, so every chosen cut-off
    # breaks the promise; the promise is that at most 10 % of samples do. Without
    # the correction for the five, or with all of a page's answers counted, more
    # than 10 % of these samples would.
    assert chosen_share(0.0501) <= 0.10


def test_an_error_well_under_the_target_gets_a_cut_off() -> None:
    assert chosen_share(0.01, samples=100) >= 0.95


def granted_after_choosing(*, on_the_same: bool, samples: int = 1000) -> float:
    """The share of made-up samples in which a cut-off is granted to the best of
    ten deciders that are equally poor: each is wrong in 5.01 % of its answers.
    The best is picked on the choosing part and calibrated on the calibration
    part, or, wrongly, picked on the part it is calibrated on."""
    generator = random.Random(20261227)  # noqa: S311 - made-up samples

    def answered(count: int) -> list[tuple[float, bool]]:
        return [
            (generator.uniform(0.5, 1.0), generator.random() >= 0.0501)
            for _ in range(count)
        ]

    def right_of(answers: list[tuple[float, bool]]) -> int:
        return sum(right for _, right in answers)

    granted = 0
    for _ in range(samples):
        deciders = [(answered(200), answered(300)) for _ in range(10)]
        picked_on = 1 if on_the_same else 0
        best = max(deciders, key=lambda parts: right_of(parts[picked_on]))
        granted += cutoffs.choose(best[1], target=0.05) is not None
    return granted / samples


def test_the_promise_holds_for_the_best_of_ten_chosen_on_another_part() -> None:
    assert granted_after_choosing(on_the_same=False) <= 0.10


def test_the_promise_would_not_hold_were_the_choosing_part_calibrated_on() -> None:
    # What the three parts are for: the same check, done wrongly, fails.
    assert granted_after_choosing(on_the_same=True) > 0.10
