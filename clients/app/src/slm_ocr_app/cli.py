"""``slm-ocr app``: start the app's local server and open it in a browser.

Each start has a key of its own, a random 256 bits, which the browser gets in the
fragment of the address: a browser sends that part to no server, and the page
takes it out of the address bar (C313). The browser is opened through a file only
the user can read, so that the key is in no process list. Where the command
writes to a terminal it prints the address with the key, for whoever wants to
open it by hand; where it writes anywhere else, which may be a log, it names the
file instead.

``slm-ocr app DOCUMENT --result RESULT.json`` opens a document beside its result
(C302). Why one is not opened is said in the terminal and in the browser.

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
from pathlib import Path
from types import FrameType
from typing import NoReturn, cast

import uvicorn

from slm_ocr.pipeline.settings import (
    HEADERS_VARIABLE,
    SETTINGS,
    SettingsError,
    read_header_variable,
)
from slm_ocr_app import keep, server
from slm_ocr_app.engine import DEFAULT_URL, EngineAddress
from slm_ocr_app.sources.opened import Files

# The pipeline's own setting, so that it means here what it means to `parse`.
_ENGINE_URL = next(setting for setting in SETTINGS if setting.flag == "--engine-url")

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
        description="Open the app in a browser, with a DOCUMENT and its result if "
        "given. It is served to this computer alone, and no document leaves it.",
        epilog=f"The engine's headers are read from {HEADERS_VARIABLE}, as "
        "`slm-ocr parse` reads them. Corrections are kept under "
        f"{keep.FOLDER_VARIABLE}, or else ~/.local/share/slm-ocr/app.",
        allow_abbrev=False,
    )
    parser.add_argument(
        "document",
        nargs="?",
        type=Path,
        metavar="DOCUMENT",
        help="a PDF, PNG or JPEG to show beside what was read on it",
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
        _ENGINE_URL.flag,
        metavar=_ENGINE_URL.metavar,
        help=f"where the engine is, without /v1 (default: {DEFAULT_URL}, where "
        f"`just mac-engine` listens) [{_ENGINE_URL.variable}]",
    )
    parser.add_argument(
        "--remote-engine",
        action="store_true",
        help="allow an engine on another computer, to which pictures of the "
        "regions of a document are then sent",
    )
    return parser


def _engine(flag: str | None) -> EngineAddress:
    """The engine the flag or the variables name, or the local one. The
    headers, which can hold a secret, are for an engine that was named: at the
    default address is whatever happens to listen there."""
    source = _ENGINE_URL.flag
    url = flag
    if url is None:
        source = _ENGINE_URL.variable
        url = os.environ.get(source) or None
    if url is not None:
        try:
            _ENGINE_URL.convert(url)
        except ValueError as error:
            raise SettingsError(f"{source}: {error}") from None
    headers = read_header_variable(os.environ, HEADERS_VARIABLE)
    if url is None and headers:
        _say(
            f"slm-ocr app: {HEADERS_VARIABLE} is not sent, as no engine is named "
            f"with {_ENGINE_URL.flag} or {_ENGINE_URL.variable}"
        )
        headers = {}
    return EngineAddress(url or DEFAULT_URL, headers=headers, named=url is not None)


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


def _files(document: Path | None, result: Path | None) -> Files | None:
    """The two files to open, both there to be read; ``OSError`` with the name of
    the one that is not."""
    if document is None or result is None:
        return None
    for named, path in (("document", document), ("result", result)):
        try:
            if not path.is_file():
                raise OSError("there is no such file")
            with path.open("rb"):
                pass
        except OSError as error:
            why = error.strerror or error
            raise OSError(f"the {named} cannot be opened: {why}") from None
    return Files(document.resolve(), result.resolve())


def _serve(
    engine: EngineAddress, port: int, open_browser: bool, files: Files | None
) -> int:
    try:
        listening = server.listen(port)
    except OSError as error:
        _say(f"slm-ocr app: port {port} cannot be used: {error.strerror}")
        return 1
    with listening:
        port = listening.getsockname()[1]
        token = secrets.token_urlsafe(32)
        serving: list[uvicorn.Server] = []
        app = server.create_app(
            port=port,
            token=token,
            engine=engine,
            folder=keep.folder_of(os.environ),
            opened=files,
            say=_say,
            stopping=lambda: any(one.should_exit for one in serving),
        )
        address = f"http://{server.HOST}:{port}/#token={token}"
        if files is not None:
            address += "&doc=opened"
        with _private_file(address) as path:
            if sys.stdout.isatty():
                print(f"The app is at {address}")
            else:
                print(f"The app is at http://{server.HOST}:{port}/")
                print(f"To open it, open this file in a browser: {path}")
            print("Ctrl-C stops it.", flush=True)
            if open_browser:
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
        engine = _engine(cast("str | None", arguments.engine_url))
    except SettingsError as error:
        parser.error(str(error))
    if not (engine.on_this_computer or arguments.remote_engine):
        parser.error(
            f"the engine at {engine.host} is on another computer, and pictures of "
            "a document's regions would be sent to it. Give --remote-engine if "
            "that is meant"
        )
    document = cast("Path | None", arguments.document)
    result = cast("Path | None", arguments.result)
    if document is None and result is not None:
        parser.error("--result needs the DOCUMENT it was read from")
    if document is not None and result is None:
        parser.error(
            "give --result with the DOCUMENT: this version of the app does not read "
            "one by itself"
        )
    try:
        files = _files(document, result)
    except OSError as error:
        _say(f"slm-ocr app: {error}")
        return 1
    try:
        with _ending_cleanly():
            return _serve(
                engine,
                cast("int", arguments.port),
                not cast("bool", arguments.no_open),
                files,
            )
    except KeyboardInterrupt:
        return 0
