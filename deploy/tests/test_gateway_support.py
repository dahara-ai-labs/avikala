"""What the MCP tool's exit test on kind rests on: reading the gateway's access
log between two marked calls, and leaving a client over its rate limit at a known
point of its bucket."""

import math

import httpx
import pytest

from gateway_support import between, use_up_the_limit

_PATH = "x-envoy-origin-path"


def _lines(*paths: str) -> list[dict[str, object]]:
    return [{_PATH: path} for path in paths]


def test_the_calls_between_two_marks_are_theirs_alone() -> None:
    lines = _lines("/before", "/mark-1", "/v1/jobs", "/v1/jobs/a", "/mark-2", "/after")

    found = between(lines, "/mark-1", "/mark-2")

    assert [line[_PATH] for line in found] == ["/v1/jobs", "/v1/jobs/a"]


@pytest.mark.parametrize("paths", [("/mark-1",), ("/mark-2",)])
def test_a_mark_that_is_not_in_the_log_fails(paths: tuple[str, ...]) -> None:
    with pytest.raises(AssertionError, match="not in the access log"):
        between(_lines(*paths), "/mark-1", "/mark-2")


# limit-test's bucket on kind: 5 calls a minute, a token every 12 s.
_SIZE, _PERIOD = 5, 12.0
# What is left to rounding in the sums of seconds.
_ROUNDING = 1e-6


class _Bucket:
    """The gateway's limit on one client as Envoy v1.40.2 keeps it, on a clock of
    the test's own: a bucket that gains a token every ``_PERIOD`` s, up to
    ``_SIZE``. A refusal asks, in ``Retry-After``, for the time to the next
    token, rounded up and at least 1 s. Each call takes ``latency`` s, and a
    sleep wakes ``latency`` s late."""

    def __init__(self, tokens: float, latency: float = 0.0) -> None:
        self.tokens = tokens
        self.latency = latency

    def _pass(self, seconds: float) -> None:
        self.tokens = min(_SIZE, self.tokens + seconds / _PERIOD)

    def call(self) -> httpx.Response:
        self._pass(self.latency)
        if self.tokens >= 1 - _ROUNDING:
            self.tokens -= 1
            return httpx.Response(404)
        wait = max(1, math.ceil(self.next_token_in() - _ROUNDING))
        return httpx.Response(429, headers={"retry-after": str(wait)})

    def sleep(self, seconds: float) -> None:
        self._pass(seconds + self.latency)

    def next_token_in(self) -> float:
        return (1 - self.tokens) * _PERIOD


@pytest.mark.parametrize("latency", [0.0, 0.05, 0.3])
def test_over_its_limit_the_next_token_is_a_period_away_whatever_the_bucket_held(
    latency: float,
) -> None:
    """Less under a second, which ``Retry-After`` is rounded up by, and three
    delays: the sleep's, and those of the call that takes the token and of the
    one refused."""
    least = _PERIOD - 1 - 3 * latency - _ROUNDING
    # Every thousandth of a token, from an empty bucket to a full one.
    for step in range(_SIZE * 1000 + 1):
        bucket = _Bucket(step / 1000, latency)
        use_up_the_limit(bucket.call, bucket.sleep)
        assert least <= bucket.next_token_in() <= _PERIOD, step / 1000


def test_a_client_that_is_never_refused_is_not_over_its_limit() -> None:
    with pytest.raises(AssertionError, match="not over its limit"):
        use_up_the_limit(lambda: httpx.Response(404), lambda seconds: None)


def test_a_token_that_does_not_come_back_when_asked_fails() -> None:
    """The bucket's phase would not be known then."""
    refused = httpx.Response(429, headers={"retry-after": "3"})

    with pytest.raises(AssertionError, match="no token had come back"):
        use_up_the_limit(lambda: refused, lambda seconds: None)
