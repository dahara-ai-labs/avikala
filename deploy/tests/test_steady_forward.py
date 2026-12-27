"""The port forward that the MCP tool's exit test on kind hands to the tool,
which cannot be told of a new address: ``kubectl port-forward`` ends when one
connection through it fails, so it is started again on the same local port."""

import os
import sys
from collections.abc import Callable
from pathlib import Path

import pytest

from kind_support import steady_port_forward, wait_until

# Stands in for ``kubectl port-forward``: it notes its pid and what it was to
# forward, says where it listens, and ends, saying why, until its third start.
_STAND_IN = """
import os, sys, time
from pathlib import Path

starts = Path(sys.argv[1])
with starts.open("a") as noted:
    noted.write(f"{os.getpid()} {sys.argv[-1]}\\n")
local = sys.argv[-1].partition(":")[0] or "45678"
print(f"Forwarding from 127.0.0.1:{local} -> 443", flush=True)
if len(starts.read_text().splitlines()) < 3:
    print(f"error: lost connection to pod", flush=True)
    sys.exit(1)
time.sleep(60)
"""


def _stand_in(script: str, *given: str) -> Callable[..., list[str]]:
    return lambda *arguments: [sys.executable, "-c", script, *given, *arguments]


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


@pytest.mark.skipif(sys.platform == "win32", reason="kind runs on macOS and Linux")
def test_a_forward_that_ends_is_started_again_on_the_same_port(tmp_path: Path) -> None:
    starts = tmp_path / "starts"
    command = _stand_in(_STAND_IN, str(starts))
    with steady_port_forward(
        "service/gateway", 443, scheme="https", command=command
    ) as forward:
        wait_until(
            "a third start",
            lambda: len(starts.read_text().splitlines()) == 3 or None,
            30,
            every=0.05,
        )
        assert forward.url == "https://127.0.0.1:45678"

    noted = [line.split() for line in starts.read_text().splitlines()]
    assert [wanted for _, wanted in noted] == [":443", "45678:443", "45678:443"]
    assert [said.splitlines()[-1] for said in forward.ended] == [
        "error: lost connection to pod"
    ] * 2
    assert not _alive(int(noted[-1][0]))


@pytest.mark.skipif(sys.platform == "win32", reason="kind runs on macOS and Linux")
def test_a_forward_that_never_listens_says_what_it_was_told() -> None:
    command = _stand_in("print('error: no such service'); raise SystemExit(1)")
    with (
        pytest.raises(AssertionError, match="no such service"),
        steady_port_forward("service/gone", 443, command=command),
    ):
        pass
