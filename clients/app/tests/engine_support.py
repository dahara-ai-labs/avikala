"""The stand-in engine as a test starts and steers it."""

import subprocess
import sys
import time
from collections.abc import Callable, Generator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx

_PROGRAM = str(Path(__file__).with_name("standin_engine.py"))


@dataclass
class StandInEngine:
    url: str
    process: "subprocess.Popen[bytes]"

    def asked(self) -> dict[str, Any]:
        return httpx.get(f"{self.url}/test/asked", trust_env=False).json()

    def completions(self) -> list[dict[str, Any]]:
        return self.asked()["completions"]

    def release(self, count: int | None = None) -> None:
        """Let ``count`` held requests be answered, or all from now on."""
        httpx.post(
            f"{self.url}/test/release", json={"count": count}, trust_env=False
        ).raise_for_status()

    def stop(self) -> None:
        httpx.post(f"{self.url}/test/stop", trust_env=False)
        self.process.wait(10)

    def wait_until(
        self, holds: Callable[[dict[str, Any]], bool], seconds: float = 90
    ) -> dict[str, Any]:
        """What it was asked, once that satisfies ``holds``."""
        until = time.monotonic() + seconds
        while not holds(found := self.asked()):
            assert time.monotonic() < until, found
            time.sleep(0.02)
        return found


@contextmanager
def standin_engine(*arguments: str) -> Generator[StandInEngine]:
    process = subprocess.Popen(  # noqa: S603 - the tests' own program
        [sys.executable, _PROGRAM, *arguments],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
    )
    try:
        assert process.stdout is not None
        said = process.stdout.readline().decode()
        assert said.startswith("listening on "), said
        yield StandInEngine(f"http://127.0.0.1:{int(said.split()[-1])}", process)
    finally:
        process.kill()
        process.wait()
        for stream in (process.stdin, process.stdout):
            if stream is not None:
                stream.close()
