"""``avikala kind`` and ``avikala setup --kind``, with a stand-in engine and
stand-in files served by a server on this machine."""

import json
import os
import signal
import subprocess
import sys
import textwrap
import time
from collections.abc import Generator
from dataclasses import replace
from pathlib import Path

import pytest

from avikala.document_kind import kind_version
from avikala.local.engine import Local
from avikala.pipeline import cli
from local_engine_support import (
    DECIDER_PATH,
    ENGINE_PATH,
    FileServer,
    decider_installed,
    dumped,
    file_server,
    result_of,
    standin_pins,
)

TESTS = Path(__file__).resolve().parent

pytestmark = pytest.mark.skipif(
    sys.platform == "win32", reason="there is no local engine for Windows"
)


@pytest.fixture
def served() -> Generator[FileServer]:
    with file_server() as server:
        yield server


@pytest.fixture
def local(served: FileServer, tmp_path: Path) -> Local:
    cache = tmp_path / "cache"
    return Local(pins=decider_installed(served, cache), cache=cache)


@pytest.fixture
def empty(served: FileServer, tmp_path: Path) -> Local:
    """With nothing set up."""
    return Local(pins=standin_pins(served), cache=tmp_path / "engine")


@pytest.fixture
def pid_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path / "engine.pid"
    monkeypatch.setenv("STANDIN_PID", str(path))
    return path


def alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


def saved(folder: Path, name: str, markdown: str) -> Path:
    path = folder / name
    path.write_text(result_of(markdown).model_dump_json(), encoding="utf-8")
    return path


def run(
    local: Local, capsys: pytest.CaptureFixture[str], *arguments: str
) -> tuple[int, str, str]:
    try:
        code = cli.main(list(arguments), local=local)
    except SystemExit as stopped:
        code = stopped.code
    assert isinstance(code, int)
    captured = capsys.readouterr()
    return code, captured.out, captured.err


def test_each_result_gets_a_line(
    local: Local, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    first = saved(tmp_path, "first.json", "[invoice 0.97]")
    second = saved(tmp_path, "second.json", "[letter 0.415]")
    third = saved(tmp_path, "third.json", "")

    code, out, err = run(local, capsys, "kind", str(first), str(second), str(third))

    assert code == 0, err
    assert out.splitlines() == [
        f"{first}: invoice (0.97)",
        f"{second}: not known (0.41)",
        f"{third}: not known",
    ]
    assert "starting the local engine with Kev-4B" in err
    assert "GB of memory" in err


def test_a_probability_under_the_limit_is_not_shown_as_the_limit(
    local: Local, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = saved(tmp_path, "close.json", "[letter 0.599]")

    _, out, _ = run(local, capsys, "kind", str(path))

    assert out == f"{path}: not known (0.59)\n"


def test_json_gives_the_answers_to_keep(
    local: Local, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = saved(tmp_path, "one.json", "[certificate 0.75]")

    code, out, err = run(local, capsys, "kind", "--json", str(path))

    assert code == 0, err
    (answer,) = json.loads(out)
    assert answer.pop("probability") == pytest.approx(0.75)
    assert answer == {
        "file": str(path),
        "document_kind": "certificate",
        "by": "model",
        "version": kind_version(local.pins),
    }


def test_each_file_is_named_as_it_was_given(
    local: Local,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    saved(tmp_path, "report.pdf.json", "a page")
    saved(tmp_path, "empty.json", "")
    monkeypatch.chdir(tmp_path)
    given = ["./report.pdf.json", "empty.json"]

    _, out, _ = run(local, capsys, "kind", "--json", *given)
    _, lines, _ = run(local, capsys, "kind", *given)

    answers = json.loads(out)
    assert [answer["file"] for answer in answers] == given
    # Not known is a value, never an absent key.
    assert answers[1]["document_kind"] == "not_known"
    assert answers[1]["probability"] is None
    assert [line.split(":")[0] for line in lines.splitlines()] == given


def test_a_file_that_is_no_result_is_named_before_any_engine_starts(
    local: Local, tmp_path: Path, pid_file: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    good = saved(tmp_path, "good.json", "a page")
    bad = tmp_path / "bad.json"
    bad.write_text('{"markdown": "secret words"}')

    code, out, err = run(local, capsys, "kind", str(good), str(bad))

    assert (code, out) == (1, "")
    assert str(bad) in err
    assert "secret" not in err
    assert not pid_file.exists()


def test_a_missing_model_is_said_and_nothing_is_fetched(
    empty: Local,
    served: FileServer,
    tmp_path: Path,
    pid_file: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    path = saved(tmp_path, "one.json", "a page")

    code, out, err = run(empty, capsys, "kind", str(path))

    assert (code, out) == (1, "")
    assert "avikala setup --kind" in err
    assert "starting" not in err
    assert served.asked == []
    assert not pid_file.exists()


def test_what_was_answered_is_given_when_the_engine_fails_late(
    local: Local, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    first = saved(tmp_path, "first.json", "[invoice 0.9]")
    second = saved(tmp_path, "second.json", "[fail]")

    code, out, err = run(local, capsys, "kind", "--json", str(first), str(second))
    plain = run(local, capsys, "kind", str(first), str(second))

    assert code == plain[0] == 1
    assert [answer["file"] for answer in json.loads(out)] == [str(first)]
    assert plain[1] == f"{first}: invoice (0.90)\n"
    for said in (err, plain[2]):
        assert "HTTP 500" in said
        assert "1 of 2 results got an answer" in said


def test_a_refusal_of_every_question_is_not_a_success(
    local: Local, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = saved(tmp_path, "one.json", "[refuse]")

    code, out, err = run(local, capsys, "kind", "--json", str(path))

    assert (code, out) == (1, "")
    assert "refused every question" in err


def test_stopping_while_the_results_are_read_says_so(
    local: Local,
    tmp_path: Path,
    pid_file: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    path = saved(tmp_path, "one.json", "a page")

    def stop(_: Path) -> bytes:
        raise KeyboardInterrupt

    monkeypatch.setattr(Path, "read_bytes", stop)

    code, out, err = run(local, capsys, "kind", str(path))

    assert (code, out, err) == (130, "", "avikala: stopped\n")
    assert not pid_file.exists()


def test_setup_says_what_the_model_is_before_it_asks(
    empty: Local,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    before: list[str] = []

    def answer(_: str = "") -> str:
        before.append(capsys.readouterr().out)
        return "n"

    monkeypatch.setattr("builtins.input", answer)

    run(empty, capsys, "setup", "--kind")

    assert before[0].splitlines()[:2] == [
        "Kev-4B: Apache-2.0, trained by its author on public sets, some with terms "
        "of their own: https://huggingface.co/jaredpalmer/kev-4b",
        "It was made for English. What it says is a help for sorting and no proof.",
    ]


def test_no_file_is_a_wrong_command_line(
    local: Local, capsys: pytest.CaptureFixture[str]
) -> None:
    code, _, _ = run(local, capsys, "kind")

    assert code == 2


def test_stopping_ends_the_engine(local: Local, tmp_path: Path) -> None:
    path = saved(tmp_path, "one.json", "a page")
    program = textwrap.dedent("""
        import sys
        sys.path.insert(0, sys.argv[1])
        from avikala.pipeline import cli
        from local_engine_support import load
        sys.exit(cli.main(["kind", sys.argv[3]], local=load(sys.argv[2])))
    """)
    pid_file = tmp_path / "pid"
    asked = tmp_path / "asked"
    process = subprocess.Popen(  # noqa: S603 - this interpreter
        [sys.executable, "-c", program, str(TESTS), dumped(local), str(path)],
        stderr=subprocess.PIPE,
        text=True,
        env={
            "PATH": "/usr/bin:/bin",
            "STANDIN_MODE": "slow",
            "STANDIN_PID": str(pid_file),
            "STANDIN_ASKED": str(asked),
        },
    )
    deadline = time.monotonic() + 60
    while not asked.exists():
        assert process.poll() is None, "the command ended by itself"
        assert time.monotonic() < deadline, "no question was put"
        time.sleep(0.05)

    process.send_signal(signal.SIGINT)
    _, err = process.communicate(timeout=60)

    assert process.returncode == 130, err
    assert "stopped" in err
    pid = int(pid_file.read_text())
    deadline = time.monotonic() + 15
    while alive(pid):
        assert time.monotonic() < deadline, "the engine is still running"
        time.sleep(0.05)


def test_setup_fetches_the_engine_and_the_model_after_saying_their_size(
    empty: Local,
    served: FileServer,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    asked: list[str] = []

    def answer(prompt: str = "") -> str:
        # What is said before the question is asked.
        asked.append(capsys.readouterr().out + prompt)
        assert served.asked == []
        return "y"

    monkeypatch.setattr("builtins.input", answer)

    code, out, err = run(empty, capsys, "setup", "--kind")

    assert code == 0, err
    (before,) = asked
    assert "decider.gguf  11 B  Apache-2.0" in before
    assert "Download" in before
    assert served.asked == [ENGINE_PATH, DECIDER_PATH]
    decider = empty.pins.decider
    assert decider is not None
    folder = empty.weights_directory(decider)
    assert (folder / "decider.gguf").read_bytes() == b"the decider"
    assert f"rm -rf {folder.parent}" in out
    assert "avikala kind RESULT.json" in out


def test_setup_again_fetches_nothing(
    local: Local, served: FileServer, capsys: pytest.CaptureFixture[str]
) -> None:
    code, out, err = run(local, capsys, "setup", "--kind")

    assert code == 0, err
    assert "There is nothing to download." in out
    assert served.asked == []


def test_setup_declined_fetches_nothing(
    empty: Local,
    served: FileServer,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr("builtins.input", lambda _="": "n")

    code, _, err = run(empty, capsys, "setup", "--kind")

    assert code == 1
    assert "nothing was downloaded" in err
    assert served.asked == []


def test_setup_refuses_a_file_that_is_not_the_pinned_one(
    empty: Local, served: FileServer, capsys: pytest.CaptureFixture[str]
) -> None:
    served.files[DECIDER_PATH] = b"another one"

    code, _, err = run(empty, capsys, "setup", "--kind", "--yes")

    assert code == 1
    assert "SHA-256" in err
    decider = empty.pins.decider
    assert decider is not None
    assert not (empty.weights_directory(decider) / "decider.gguf").exists()


def test_setup_stopped_says_how_to_go_on(
    empty: Local,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    def stop(_: str = "") -> str:
        raise KeyboardInterrupt

    monkeypatch.setattr("builtins.input", stop)

    code, _, err = run(empty, capsys, "setup", "--kind")

    assert code == 130
    assert "avikala setup --kind" in err


def test_setup_fetches_nothing_where_the_engine_cannot_run(
    empty: Local, served: FileServer, capsys: pytest.CaptureFixture[str]
) -> None:
    elsewhere = replace(empty, pins=replace(empty.pins, platform=("Plan9", "vax")))

    code, _, err = run(elsewhere, capsys, "setup", "--kind", "--yes")

    assert code == 1
    assert "Plan9" in err
    assert served.asked == []


@pytest.mark.parametrize(
    "more", [("--profile", "glm-ocr"), ("--models-dir", "somewhere")]
)
def test_setup_kind_takes_no_option_of_a_recogniser(
    empty: Local, capsys: pytest.CaptureFixture[str], more: tuple[str, str]
) -> None:
    code, _, _ = run(empty, capsys, "setup", "--kind", "--yes", *more)

    assert code == 2
