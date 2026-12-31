"""What is kept of the probabilities an engine gives of the tokens it wrote.

A chat completion asked for them holds an entry for each token
(``choices[0].logprobs.content``, as OpenAI's API has it). Of the entries of an
answer a few numbers are made, and nothing else is kept: no token, and so nothing
of the document.

Every entry counts, as the rule they are for was made (``pipeline.unsure_check``):
the text's tokens, spaces, line breaks, the markup of a table and the token that
ends the answer. llama.cpp puts the tokens that hold pieces of one letter into one
entry, so there can be fewer entries than the answer had tokens.
"""

import math
from dataclasses import dataclass
from typing import cast

WEAK_PROBABILITY = 0.5
"""A token less probable than this is counted as weak."""

# What vLLM writes of a token it has none for, and under it anything no model
# gives: llama.cpp writes the lowest float for a probability of 0.
_NO_LOGPROB = -9999.0
# Rounding can put the logarithm of a probability near 1 a little over 0.
_OVER_ZERO = 1e-3


@dataclass(frozen=True, kw_only=True)
class Certainty:
    """How probable the recogniser held the tokens of one answer to be."""

    tokens: int
    """The entries, at least 1."""

    mean_probability: float
    """The mean of their probabilities, each between 0 and 1."""

    mean_logprob: float
    """The mean of the natural logarithms of their probabilities."""

    lowest_logprob: float

    weak_tokens: int
    """How many are less probable than ``WEAK_PROBABILITY``."""


def _logprob(entry: object) -> float | None:
    """The logarithm of one token's entry, or ``None`` if it holds none."""
    if not isinstance(entry, dict):
        return None
    logprob = cast("dict[str, object]", entry).get("logprob")
    if type(logprob) not in (int, float):
        return None
    logprob = cast("float", logprob)
    # Also false of NaN.
    return float(logprob) if _NO_LOGPROB < logprob <= _OVER_ZERO else None


def certainty_of(logprobs: object) -> Certainty | None:
    """The numbers of ``logprobs``, the field of a chat completion's choice.

    ``None`` if it gives none, or not as they are expected: then nothing is
    claimed of the answer. It never raises for what an engine sends.
    """
    if not isinstance(logprobs, dict):
        return None
    content = cast("dict[str, object]", logprobs).get("content")
    if not isinstance(content, list) or not content:
        return None
    read = [_logprob(entry) for entry in cast("list[object]", content)]
    found = [logprob for logprob in read if logprob is not None]
    if len(found) != len(read):
        return None
    probabilities = [math.exp(logprob) for logprob in found]
    return Certainty(
        tokens=len(found),
        mean_probability=sum(probabilities) / len(found),
        mean_logprob=sum(found) / len(found),
        lowest_logprob=min(found),
        weak_tokens=sum(value < WEAK_PROBABILITY for value in probabilities),
    )
