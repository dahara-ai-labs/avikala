"""The worker names a setting under the project's old name as it starts."""

import json
import logging
import os
from collections.abc import Iterator

import pytest

from avikala_worker import cli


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


def test_it_is_the_first_line_of_the_log(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    for name in list(os.environ):
        if name.startswith(("WORKER_", "AVIKALA_", "SLM_OCR_")):
            monkeypatch.delenv(name)
    monkeypatch.setenv("SLM_OCR_ENGINE_URL", "http://user:secret@host/")

    # With no engine named under the new name, the worker cannot run.
    assert cli.main() == 2

    said = capsys.readouterr().out
    first = json.loads(said.splitlines()[0])
    assert first["level"] == "WARN"
    assert "SLM_OCR_ENGINE_URL (now AVIKALA_ENGINE_URL)" in first["message"]
    assert "secret" not in said
