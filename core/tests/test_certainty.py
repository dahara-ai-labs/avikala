"""What is kept of the probabilities an engine gives of its tokens (#311): a few
numbers, of every entry of an answer."""

import math
from typing import Any

import pytest

from avikala.certainty import WEAK_PROBABILITY, Certainty, certainty_of


def token(text: str, logprob: float) -> object:
    given = list(text.encode())
    return {"token": text, "logprob": logprob, "bytes": given, "top_logprobs": []}


def answer(*tokens: object) -> dict[str, Any]:
    return {"content": list(tokens)}


def test_the_numbers_are_those_of_the_tokens() -> None:
    weak, sure = math.log(0.25), math.log(0.75)

    found = certainty_of(answer(token("Total", sure), token(" due", weak)))

    assert found == Certainty(
        tokens=2,
        mean_probability=0.5,
        mean_logprob=(weak + sure) / 2,
        lowest_logprob=weak,
        weak_tokens=1,
    )
    assert 0.25 < WEAK_PROBABILITY <= 0.75


def test_the_mean_is_of_probabilities_and_not_of_their_logarithms() -> None:
    found = certainty_of(answer(token("a", math.log(0.01)), token("b", 0.0)))

    assert found is not None
    assert found.mean_probability == pytest.approx(0.505)
    assert math.exp(found.mean_logprob) == pytest.approx(0.1)


@pytest.mark.parametrize(
    "other", ["<fcel>", "<nl>", "<td>", "<|im_end|>", "", " ", "\n\n", "."]
)
def test_markup_space_and_the_end_of_the_answer_count_like_any_token(
    other: str,
) -> None:
    found = certainty_of(answer(token("42", math.log(0.5)), token(other, 0.0)))

    assert found is not None
    assert (found.tokens, found.mean_probability) == (2, 0.75)


def test_no_token_or_bytes_are_needed() -> None:
    found = certainty_of({"content": [{"logprob": 0.0}]})

    assert found is not None
    assert found.tokens == 1


@pytest.mark.parametrize(
    "given",
    [
        None,
        "yes",
        3,
        [],
        {},
        {"content": None},
        {"content": []},
        {"content": "due"},
        {"content": ["due"]},
        {"content": [{"token": "due"}]},
        {"content": [{"logprob": None}]},
        {"content": [{"logprob": "-0.1"}]},
        {"content": [{"logprob": True}]},
        {"content": [{"logprob": float("nan")}]},
        {"content": [{"logprob": float("-inf")}]},
        {"content": [{"logprob": 0.5}]},
        # What vLLM writes where it has none, and llama.cpp for a probability of 0.
        {"content": [{"logprob": -9999.0}]},
        {"content": [{"logprob": -3.4028234663852886e38}]},
        {"content": [{"logprob": -(10**400)}]},
        {"content": [{"logprob": -0.1}, {"token": "b"}]},
        # The shape of a text completion, not of a chat completion.
        {"tokens": ["due"], "token_logprobs": [-0.1]},
    ],
)
def test_what_is_not_given_as_expected_gives_nothing(given: object) -> None:
    assert certainty_of(given) is None
