"""Check an installed ``avikala``, as somebody without a checkout has it: it
reads a page with a stand-in engine, one it starts itself and one at an address.

    uv tool install --python 3.12 "git+file://<checkout>@<commit>#subdirectory=core"
    cd <an empty folder>
    <tool environment>/bin/python <checkout>/scripts/install_smoke.py

It has to be run by the tool environment's Python, with ``avikala`` on ``PATH``,
on Linux or macOS. No recogniser is loaded and no engine is downloaded. The
layout model is the real one, taken from ``AVIKALA_MODELS_DIR`` or
``~/.cache/avikala/models``, and downloaded, about 130 MB, if it is not there.
"""

import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

CHECKOUT = Path(__file__).resolve().parents[1]

# The stand-in engine's files are the tests' own, and import nothing of them.
sys.path.insert(0, str(CHECKOUT / "core" / "tests"))

from avikala.local import engine, files  # noqa: E402
from avikala.local.engine import Local  # noqa: E402
from avikala.pipeline import cli, models  # noqa: E402
from local_engine_support import (  # noqa: E402
    READ,
    engine_archive,
    file_server,
    standin_pins,
)

DOCUMENT = CHECKOUT / "contracts" / "examples" / "documents" / "two-page-text.pdf"


def check(passed: bool, what: str) -> None:
    if not passed:
        raise SystemExit(f"install_smoke: failed: {what}")
    print(f"install_smoke: {what}", flush=True)


def read_by_the_engine(result: str) -> bool:
    """Whether ``result``, the JSON of a parse, has text the engine sent."""
    elements = json.loads(result)["elements"]
    return any(element["text"] == READ for element in elements) and all(
        element["status"] == "succeeded" for element in elements
    )


def parsed_by(local: Local, document: Path) -> tuple[int, str]:
    """``avikala parse`` in this process, and what it wrote to standard output."""
    written = document.with_suffix(".json")
    code = cli.main(["parse", str(document), "--output", str(written)], local=local)
    return code, written.read_text(encoding="utf-8") if written.exists() else ""


def command(*arguments: str, **variables: str) -> "subprocess.CompletedProcess[str]":
    """The installed ``avikala``."""
    executable = shutil.which("avikala")
    if executable is None:
        raise SystemExit("install_smoke: failed: avikala is not on PATH")
    return subprocess.run(  # noqa: S603 - the installed command
        [executable, *arguments],
        capture_output=True,
        text=True,
        env=os.environ | variables,
        check=False,
    )


def main() -> None:
    installed = Path(cli.__file__).resolve()
    check(
        installed.is_relative_to(Path(sys.prefix).resolve())
        and not installed.is_relative_to(CHECKOUT),
        f"the installed package is run, from {installed.parent}",
    )
    with tempfile.TemporaryDirectory() as temporary, file_server() as served:
        home = Path(temporary)
        document = home / DOCUMENT.name
        shutil.copy(DOCUMENT, document)
        local = Local(pins=standin_pins(served), cache=home / "engine")

        # Before setup, with the real pins and a home that holds nothing.
        before = command("parse", str(document), HOME=str(home))
        check(
            before.returncode == 1
            and "--engine-url" in before.stderr
            and "Traceback" not in before.stderr,
            "with nothing set up, parse says what to do",
        )

        said = io.StringIO()
        with contextlib.redirect_stdout(said):
            code = cli.main(["setup", "--yes"], local=local)
        check(
            code == 0 and "avikala parse FILE" in said.getvalue(),
            "setup fetches what parse needs",
        )

        pid = home / "engine.pid"
        os.environ["STANDIN_PID"] = str(pid)
        code, result = parsed_by(local, document)
        check(
            code == 0 and read_by_the_engine(result),
            "parse reads the document with the engine it starts",
        )
        time.sleep(0.5)
        try:
            os.kill(int(pid.read_text()), 0)
        except ProcessLookupError:
            check(True, "and ends that engine")
        else:
            check(False, "and ends that engine")

        # An engine at an address, read from by the installed command itself.
        server = home / "server"
        files.unpack(_written(home / "engine.tar.gz", engine_archive()), server)
        port = engine.free_port()
        given = subprocess.Popen(  # noqa: S603 - the stand-in just written
            [str(server / local.pins.server), "--port", str(port)],
            env=os.environ | {"LLAMA_API_KEY": "key", "STANDIN_PID": str(pid)},
            stdout=subprocess.DEVNULL,
        )
        try:
            read = command(
                "parse", str(document),
                "--engine-url", f"http://{engine.HOST}:{port}",
                "--model", "test/recogniser",
                "--profile", "glm-ocr",
                "--wait-ready", "120",
                AVIKALA_ENGINE_HEADERS="Authorization: Bearer key",
            )  # fmt: skip
        finally:
            given.terminate()
            given.wait()
        check(
            read.returncode == 0 and read_by_the_engine(read.stdout),
            f"avikala reads from an engine at an address {read.stderr}",
        )
    print(f"install_smoke: passed, with the layout model in {models.models_dir()}")


def _written(path: Path, content: bytes) -> Path:
    path.write_bytes(content)
    return path


if __name__ == "__main__":
    main()
