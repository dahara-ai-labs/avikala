"""Run the local **engine** for a recogniser profile on a Mac, by itself, in the
foreground: the pinned build of llama.cpp's ``llama-server`` and pinned GGUF
weights, on the port ``avikala parse --engine-url`` is shown with.

    just mac-engine paddleocr-vl-1.8
    just mac-engine glm-ocr
    just mac-engine qwen3.5-4b

A smoke test of the pipeline, never a measurement (C63 to C66 in
``plans/milestone-04-inference-on-modal.md``). ``avikala setup`` and ``avikala
parse`` use the same files and settings (``avikala.local``), and ``parse`` starts
and ends an engine of its own.

It downloads what is missing into ``~/.cache/avikala/mac-engine/`` without asking,
and uses a file only with the size and SHA-256 kept in the code. The engine's
archive is unpacked afresh on each run.
"""

import argparse
import os
import platform
import re
import sys
import tarfile
from collections.abc import Callable, Sequence
from pathlib import Path

import httpx

from avikala.local import engine, files
from avikala.local.pins import PINS, PinnedFile, Pins
from avikala.pipeline import models
from avikala.pipeline.profiles import load_profile

# A weight URL fixes the revision it is downloaded from.
_AT_A_COMMIT = re.compile(r"/resolve/[0-9a-f]{40}/")


class MacEngineError(Exception):
    """Why the engine could not be started, for the person who asked."""


def _check_names_commit(pinned: PinnedFile) -> None:
    if not _AT_A_COMMIT.search(pinned.url):
        raise MacEngineError(
            f"the URL of {pinned.name} names no commit, so it is not downloaded: "
            f"{pinned.url}"
        )


def _check_platform(pins: Pins) -> None:
    system, machine = platform.system(), platform.machine()
    if (system, machine) != pins.platform:
        raise MacEngineError(
            "the pinned engine is built for macOS on arm64 (an Apple-silicon Mac); "
            f"this is {system} on {machine}"
        )


def _fetch(
    client: httpx.Client, pinned: PinnedFile, directory: Path, root: Path
) -> Path:
    """``pinned`` in ``directory``, downloaded unless the right file is there."""
    path = directory / pinned.name
    if files.matches(path, pinned):
        print(f"kept {pinned.name}")
        return path
    print(f"downloading {pinned.name}", flush=True)
    return files.fetch(client, pinned, directory, root=root)


def _replace_process(command: list[str], environment: dict[str, str]) -> None:
    """Run ``command`` in place of this process, in the foreground."""
    sys.stdout.flush()
    # The engine runs in its own folder, whatever folder it is asked from.
    os.chdir(Path(command[0]).parent)
    os.execve(command[0], command, environment)  # noqa: S606 - a checked file


def main(
    argv: Sequence[str] | None = None,
    *,
    cache: Path | None = None,
    pins: Pins = PINS,
    start: Callable[[list[str], dict[str, str]], None] = _replace_process,
) -> int:
    parser = argparse.ArgumentParser(prog="mac_engine.py")
    parser.add_argument("profile", choices=sorted(pins.recognisers))
    name: str = parser.parse_args(argv).profile
    recogniser = pins.recognisers[name]
    cache = (cache or engine.cache_dir()).absolute()
    try:
        _check_platform(pins)
        for weight_file in (recogniser.weights, recogniser.projector):
            _check_names_commit(weight_file)
        with httpx.Client(follow_redirects=True, timeout=60) as client:
            archive = _fetch(client, pins.engine, cache, cache)
            weights_dir = cache / recogniser.directory / recogniser.revision
            _fetch(client, recogniser.weights, weights_dir, cache)
            _fetch(client, recogniser.projector, weights_dir, cache)
        unpacked = cache / "engine"
        files.unpack(archive, unpacked)
        if not (unpacked / pins.server).is_file():
            raise MacEngineError(f"{pins.server} is not in {pins.engine.name}")
        command = engine.engine_command(
            name,
            load_profile(name),
            server=unpacked / pins.server,
            directory=weights_dir,
            pins=pins,
        )
        address = f"http://{engine.HOST}:{engine.PORT}"
        print(f"starting {command[0]} on {address}", flush=True)
        start(command, engine.environment(cache))
    except (MacEngineError, models.ModelError, OSError, tarfile.TarError) as error:
        print(f"mac-engine: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
