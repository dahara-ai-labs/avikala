"""The app's tests can be collected where the POSIX parts that some of them use
are not there, as on Windows: those modules are skipped, and say why."""

import subprocess
import sys
from pathlib import Path

_COLLECT = """
import signal
import sys

import pytest

for name in ("SIGHUP", "SIGKILL", "SIGXCPU"):
    delattr(signal, name)
# What `tty` and `pty` are built on, and Windows has none of.
sys.modules["termios"] = None
options = ["--collect-only", "-q", "-rs", "--no-cov", "-p", "no:cacheprovider"]
raise SystemExit(pytest.main([*options, sys.argv[1]]))
"""


def test_the_tests_are_collected_without_posix() -> None:
    tests = Path(__file__).parent

    collected = subprocess.run(  # noqa: S603 - this Python, on fixed code
        [sys.executable, "-c", _COLLECT, str(tests)],
        capture_output=True,
        encoding="utf-8",
        cwd=tests.parents[2],
        timeout=120,
        check=False,
    )

    assert collected.returncode == 0, collected.stdout[-3000:]
    for module in ("test_app_cli.py", "test_app_processes.py"):
        [reason] = [line for line in collected.stdout.splitlines() if module in line]
        assert reason.startswith("SKIPPED")
        assert "POSIX" in reason
