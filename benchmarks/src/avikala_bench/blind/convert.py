"""Run the project's own ``avikala parse`` once for each page of a list."""

import json
import os
import subprocess
import time
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import TypedDict


class Outcome(TypedDict):
    page: str
    # The command's exit code, or "timeout".
    exit: int | str
    seconds: float


def output_base(folder: Path, page: str) -> Path:
    """Where a converter's output for ``page`` goes, without its suffix."""
    return folder / page.removesuffix(".pdf")


def suffixed(base: Path, suffix: str) -> Path:
    # Not `with_suffix`: a page's name may hold dots.
    return base.parent / f"{base.name}{suffix}"


def parse_command(
    page: Path,
    base: Path,
    *,
    avikala: str,
    engine_url: str,
    model: str,
    profile: str,
) -> list[str]:
    return [
        *(avikala, "parse", str(page)),
        *("--engine-url", engine_url, "--model", model, "--profile", profile),
        *("--concurrency", "4", "--wait-ready", "600"),
        *("--read-timeout", "600", "--overall-timeout", "600"),
        *("--output", str(suffixed(base, ".result.json"))),
        *("--markdown", str(suffixed(base, ".md")), "--report"),
    ]


def environment(source: Mapping[str, str] | None = None) -> dict[str, str]:
    """The environment of a parse: none of the project's settings, so that only
    the command says what runs, and ONNX Runtime's telemetry off."""
    held = os.environ if source is None else source
    kept = {k: v for k, v in held.items() if not k.startswith("AVIKALA_")}
    return kept | {"ORT_DISABLE_TELEMETRY": "1"}


def convert(
    pages: Sequence[str],
    pdfs: Path,
    folder: Path,
    *,
    command: Callable[[Path, Path], Sequence[str]],
    seconds: float = 600,
) -> list[Outcome]:
    """Parse each page not yet done, and record how each ended."""
    outcomes: list[Outcome] = []
    for page in pages:
        base = output_base(folder, page)
        record = suffixed(base, ".meta.json")
        if record.exists():
            outcomes.append(json.loads(record.read_text("utf-8")))
            continue
        base.parent.mkdir(parents=True, exist_ok=True)
        started = time.perf_counter()
        with suffixed(base, ".stderr").open("wb") as stderr:
            try:
                ended: int | str = subprocess.run(  # noqa: S603
                    command(pdfs / page, base),
                    env=environment(),
                    stdout=subprocess.DEVNULL,
                    stderr=stderr,
                    timeout=seconds,
                    check=False,
                ).returncode
            except subprocess.TimeoutExpired:
                ended = "timeout"
        outcome = Outcome(
            page=page, exit=ended, seconds=round(time.perf_counter() - started, 2)
        )
        record.write_text(json.dumps(outcome), "utf-8")
        outcomes.append(outcome)
    return outcomes
