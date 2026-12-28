"""``slm-ocr app``: start the app's local server and open it in a browser.

Each start has a key of its own, a random 256 bits, which the browser gets in the
fragment of the address: a browser sends that part to no server, and the page
takes it out of the address bar (C313). The browser is opened through a file only
the user can read, so that the key is in no process list. Where the command
writes to a terminal it prints the address with the key, for whoever wants to
open it by hand; where it writes anywhere else, which may be a log, it names the
file instead.

``slm-ocr app DOCUMENT`` takes a document in and reads it, as dropping it on the
page does; ``slm-ocr app DOCUMENT --result RESULT.json`` opens one beside its
result (C302). Why one is not opened is said in the terminal and in the browser.
What a document is read with are the settings of ``slm-ocr parse``, by flag or by
variable, but for the engine's headers, which no flag takes, as others on the
computer can read a command line.

The documents taken in are kept under ``SLM_OCR_APP_DIR`` (C315), or with
``--forget`` in a temporary folder that is removed when the app stops.

Exit status: 0 once stopped by Ctrl-C, 1 if it could not start, such as when a
file it was given is not there, 2 for a wrong command line or variable.
"""

import argparse
import html
import os
import secrets
import signal
import sys
import tempfile
import threading
import webbrowser
from collections.abc import Generator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from types import FrameType
from typing import NoReturn, cast

import uvicorn

from slm_ocr.local import engine as local_engine
from slm_ocr.pipeline.settings import (
    HEADERS_VARIABLE,
    SETTINGS,
    Setting,
    SettingsError,
)
from slm_ocr_app import keep, server
from slm_ocr_app.commands import as_run
from slm_ocr_app.engine import (
    DEFAULT_URL,
    ENGINE_URL,
    EngineAddress,
    ReadSettings,
    choose_address,
    read_settings,
)
from slm_ocr_app.sources.library import expected_id
from slm_ocr_app.sources.opened import Files

# The settings of `parse` that the app takes as flags, besides the engine's
# address, and what the help says where the app's own default differs.
_READ_WITH = tuple(one for one in SETTINGS if one is not ENGINE_URL)
_HELP = {
    "--model": "the name the engine serves the recogniser under (default: the one "
    "the local engine serves the profile's under)",
    "--profile": f"the recogniser profile (default: {local_engine.DEFAULT_PROFILE})",
    "--concurrency": "the most recognition requests in flight (default: 2 for an "
    "engine on this computer, else that of `slm-ocr parse`)",
}

# What ends the app: Ctrl-C, a stop, and the closing of its terminal.
_ENDINGS = ("SIGINT", "SIGTERM", "SIGHUP")


class _Parser(argparse.ArgumentParser):
    """A parser whose errors quote no value that was typed, as any of it can be a
    secret."""

    def error(self, message: str) -> NoReturn:
        before, found, _ = message.partition("ignored explicit argument")
        super().error(before + found)


def _port(value: str) -> int:
    if value.isascii() and value.isdigit() and int(value) <= 65535:
        return int(value)
    raise argparse.ArgumentTypeError("not a port, 0 to 65535")


def _parser() -> argparse.ArgumentParser:
    parser = _Parser(
        prog="slm-ocr app",
        description="Open the app in a browser, to read documents on this "
        "computer. A DOCUMENT is taken in and read; with --result it is shown "
        "beside that result instead. The app is served to this computer alone, and "
        "nothing of a document goes anywhere but to the engine.",
        epilog=f"The engine's headers are read from {HEADERS_VARIABLE}, as "
        "`slm-ocr parse` reads them. Documents, what was read of them and "
        f"corrections are kept under {keep.FOLDER_VARIABLE}, or else "
        "~/.local/share/slm-ocr/app.",
        allow_abbrev=False,
    )
    parser.add_argument(
        "document",
        nargs="?",
        type=Path,
        metavar="DOCUMENT",
        help="a PDF, PNG or JPEG to read, or to show beside its --result",
    )
    parser.add_argument(
        "--result",
        type=Path,
        metavar="RESULT.json",
        help="its result, as `slm-ocr parse` or a target made it",
    )
    parser.add_argument(
        "--port", type=_port, default=0, metavar="N", help="any free one if not given"
    )
    parser.add_argument(
        "--no-open", action="store_true", help="open no browser; only say where it is"
    )
    parser.add_argument(
        ENGINE_URL.flag,
        metavar=ENGINE_URL.metavar,
        help=f"where the engine is, without /v1 (default: an engine that listens at "
        f"{DEFAULT_URL} and serves the model, or else the one "
        f"`{as_run('slm-ocr setup')}` installed, which the app starts) "
        f"[{ENGINE_URL.variable}]",
    )
    parser.add_argument(
        "--remote-engine",
        action="store_true",
        help="allow an engine on another computer, to which pictures of the "
        "regions of a document are then sent",
    )
    parser.add_argument(
        "--forget",
        action="store_true",
        help="keep the documents in a temporary folder that is removed when the "
        f"app stops, not under {keep.FOLDER_VARIABLE}",
    )
    reading = parser.add_argument_group("what a document is read with, as for parse")
    for setting in _READ_WITH:
        reading.add_argument(
            setting.flag,
            metavar=setting.metavar,
            help=f"{_said(setting)} [{setting.variable}]",
        )
    return parser


def _said(setting: Setting) -> str:
    """What the help says of a setting of `parse`."""
    return _HELP.get(setting.flag, setting.help)


@contextmanager
def _private_file(address: str) -> Generator[Path]:
    """A page that leads to ``address``, in a folder and a file that only the
    user can read, removed afterwards."""
    with tempfile.TemporaryDirectory(prefix="slm-ocr-app-") as folder:
        path = Path(folder) / "open.html"
        written = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        target = html.escape(address)
        with os.fdopen(written, "w", encoding="utf-8") as file:
            file.write(
                '<!doctype html>\n<meta charset="utf-8">\n'
                '<meta name="referrer" content="no-referrer">\n'
                f'<meta http-equiv="refresh" content="0; url={target}">\n'
                f'<title>slm-ocr</title>\n<a href="{target}">Open the app</a>\n'
            )
        yield path


def _stop(number: int, frame: FrameType | None) -> NoReturn:
    raise KeyboardInterrupt


def _hang_up(number: int, frame: FrameType | None) -> None:
    """End as for a stop, which the running server takes and closes for: it
    knows nothing of a hang-up, whose exception would cut its requests off."""
    signal.raise_signal(signal.SIGTERM)


@contextmanager
def _ending_cleanly() -> Generator[None]:
    """Turn every signal that ends the app into ``KeyboardInterrupt``, so that
    what it made is removed. The server takes Ctrl-C and a stop itself while it
    runs, closes, and raises the signal again. A signal that is ignored stays
    ignored, as ``nohup`` leaves the hang-up."""
    before = {
        number: signal.signal(number, _hang_up if name == "SIGHUP" else _stop)
        for name in _ENDINGS
        if (number := getattr(signal, name, None)) is not None
        and signal.getsignal(number) is not signal.SIG_IGN
    }
    try:
        yield
    finally:
        for number, handler in before.items():
            signal.signal(number, handler)


def _say(line: str) -> None:
    print(line, file=sys.stderr, flush=True)


def _there(named: str, path: Path) -> Path:
    """``path``, there to be read; ``OSError`` with what it was given as."""
    try:
        if not path.is_file():
            raise OSError("there is no such file")
        with path.open("rb"):
            pass
    except OSError as error:
        why = error.strerror or error
        raise OSError(f"the {named} cannot be opened: {why}") from None
    return path.resolve()


@contextmanager
def _folder(forget: bool) -> Generator[Path]:
    """Where the documents are kept: the user's folder, or with ``forget`` one
    that is removed afterwards."""
    if not forget:
        yield keep.folder_of(os.environ)
        return
    with tempfile.TemporaryDirectory(prefix="slm-ocr-app-forget-") as folder:
        yield Path(folder)


@dataclass(frozen=True)
class _Asked:
    """What the command line asked the app to serve."""

    engine: EngineAddress
    settings: ReadSettings
    port: int
    open_browser: bool
    forget: bool
    document: Path | None
    """One to take in and read."""
    files: Files | None
    """A document and its result."""


def _serve(asked: _Asked, folder: Path) -> int:
    try:
        listening = server.listen(asked.port)
    except OSError as error:
        _say(f"slm-ocr app: port {asked.port} cannot be used: {error.strerror}")
        return 1
    with listening:
        port = listening.getsockname()[1]
        token = secrets.token_urlsafe(32)
        serving: list[uvicorn.Server] = []
        app = server.create_app(
            port=port,
            token=token,
            engine=asked.engine,
            folder=folder,
            settings=asked.settings,
            given=asked.document,
            forget=asked.forget,
            opened=asked.files,
            say=_say,
            stopping=lambda: any(one.should_exit for one in serving),
        )
        address = f"http://{server.HOST}:{port}/#token={token}"
        if asked.files is not None:
            address += "&doc=opened"
        if asked.document is not None:
            limit = asked.settings.config.documents.max_document_bytes
            address += f"&doc={expected_id(asked.document, limit)}"
        with _private_file(address) as path:
            if sys.stdout.isatty():
                print(f"The app is at {address}")
            else:
                print(f"The app is at http://{server.HOST}:{port}/")
                print(f"To open it, open this file in a browser: {path}")
            print("Ctrl-C stops it.", flush=True)
            if asked.open_browser:
                # Beside the server: some browsers return only when closed.
                threading.Thread(
                    target=webbrowser.open, args=(path.as_uri(),), daemon=True
                ).start()
            serving.append(uvicorn.Server(server.config(app)))
            serving[0].run(sockets=[listening])
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    """Run the app until it is stopped, and return the command's exit code."""
    # As everywhere: ONNX Runtime, which reads documents here, phones home
    # unless told not to. The processes the app starts inherit it.
    os.environ["ORT_DISABLE_TELEMETRY"] = "1"
    parser = _parser()
    arguments, unknown = parser.parse_known_args(argv)
    if unknown:
        # Only the names of flags: anything else could be a secret.
        names = [a.partition("=")[0] for a in unknown if a.startswith("--")]
        parser.error(f"unrecognized arguments: {' '.join(names) or '(not shown)'}")
    try:
        engine = choose_address(
            cast("str | None", arguments.engine_url), os.environ, _say
        )
    except SettingsError as error:
        parser.error(str(error))
    if not (engine.on_this_computer or arguments.remote_engine):
        parser.error(
            f"the engine at {engine.host} is on another computer, and pictures of "
            "a document's regions would be sent to it. Give --remote-engine if "
            "that is meant"
        )
    flags = {
        setting.flag: cast("str", value)
        for setting in _READ_WITH
        if (value := getattr(arguments, setting.name)) is not None
    }
    try:
        settings = read_settings(engine, os.environ, flags)
    except SettingsError as error:
        parser.error(str(error))
    document = cast("Path | None", arguments.document)
    result = cast("Path | None", arguments.result)
    if document is None and result is not None:
        parser.error("--result needs the DOCUMENT it was read from")
    try:
        files = None
        if document is not None:
            document = _there("document", document)
            if result is not None:
                files = Files(document, _there("result", result))
                document = None
    except OSError as error:
        _say(f"slm-ocr app: {error}")
        return 1
    asked = _Asked(
        engine=engine,
        settings=settings,
        port=cast("int", arguments.port),
        open_browser=not cast("bool", arguments.no_open),
        forget=cast("bool", arguments.forget),
        document=document,
        files=files,
    )
    try:
        with _ending_cleanly(), _folder(asked.forget) as folder:
            return _serve(asked, folder)
    except KeyboardInterrupt:
        return 0
