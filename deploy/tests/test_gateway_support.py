"""Reading the gateway's access log between two marked calls, as the MCP tool's
exit test on kind does."""

import pytest

from gateway_support import between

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
