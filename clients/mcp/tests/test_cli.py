"""The command, run in this process, and the log's formatter."""

import io
import logging
import runpy
import signal
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

from mcp_targets import environment
from slm_ocr_mcp.cli import main
from slm_ocr_mcp.redaction import RedactingFormatter


@pytest.fixture(autouse=True)
def logging_is_restored() -> Iterator[None]:
    """The command sets up the process's logging; put it back after."""
    root = logging.getLogger()
    handlers, level = root.handlers[:], root.level
    try:
        yield
    finally:
        root.handlers[:] = handlers
        root.setLevel(level)
        logging.getLogger("slm_ocr_mcp").setLevel(logging.NOTSET)


def set_environment(monkeypatch: pytest.MonkeyPatch, workspace: str, url: str) -> None:
    for name, value in environment(workspace, url).items():
        monkeypatch.setenv(name, value)


@pytest.fixture(autouse=True)
def signals_are_restored() -> Iterator[None]:
    """In the local mode the command sets what signals do; put it back after."""
    numbers = (signal.SIGINT, signal.SIGTERM)
    handlers = [signal.getsignal(number) for number in numbers]
    try:
        yield
    finally:
        for number, handler in zip(numbers, handlers, strict=True):
            signal.signal(number, handler)


@pytest.mark.parametrize("url", ["http://127.0.0.1:9", "local"])
@pytest.mark.parametrize(
    "start",
    [main, lambda: runpy.run_module("slm_ocr_mcp", run_name="__main__")],
    ids=["command", "module"],
)
def test_the_server_ends_when_its_input_does(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, start: object, url: str
) -> None:
    set_environment(monkeypatch, workspace=str(tmp_path), url=url)
    if url == "local":
        monkeypatch.delenv("SLM_OCR_MCP_AUTH")
    before = signal.getsignal(signal.SIGINT)
    written = io.BytesIO()
    monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(b"")))
    monkeypatch.setattr(sys, "stdout", io.TextIOWrapper(written))

    assert callable(start)
    start()

    assert written.getvalue() == b""
    # A signal ends the local mode where it stands, and a target's as before.
    ends_at_once = signal.getsignal(signal.SIGINT) == signal.SIG_DFL
    assert ends_at_once is (url == "local")
    assert ends_at_once or signal.getsignal(signal.SIGINT) == before


def test_a_wrong_setting_ends_the_command(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    set_environment(monkeypatch, workspace="relative", url="http://127.0.0.1:9")

    with pytest.raises(SystemExit) as ended:
        main()

    assert ended.value.code == 2
    assert capsys.readouterr().err == (
        "slm-ocr-mcp: SLM_OCR_MCP_WORKSPACE is not an absolute path\n"
    )


def test_the_log_formatter_redacts_the_message_and_the_traceback() -> None:
    try:
        raise ValueError("header: canary-key")
    except ValueError:
        record = logging.LogRecord(
            "x", logging.ERROR, __file__, 1, "sent %s", ("canary-key",), sys.exc_info()
        )

    line = RedactingFormatter(["canary-key"]).format(record)

    assert "canary" not in line
    assert line.startswith("ERROR x: sent [redacted]\nTraceback")
    assert "header: [redacted]" in line
