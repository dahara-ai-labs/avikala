"""``avikala parse`` given no engine's address: the local engine, here a stand-in
``llama-server``, is started, asked and ended."""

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

from avikala.local import engine
from avikala.local.engine import Local
from avikala.pipeline import cli
from avikala.result import Result
from engine_server_support import Answer, Asked, engine_server, reads
from local_engine_support import (
    READ,
    FileServer,
    alive,
    dumped,
    file_server,
    stand_in_installed,
    stranger,
)
from pipeline_support import small_pdf
from xlsx_reader import read_xlsx

TESTS = Path(__file__).resolve().parent


@pytest.fixture(autouse=True)
def no_variables(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in cli.VARIABLES:
        if name != "AVIKALA_MODELS_DIR":
            monkeypatch.delenv(name, raising=False)


@pytest.fixture
def served() -> Generator[FileServer]:
    with file_server() as server:
        yield server


@pytest.fixture
def local(served: FileServer, tmp_path: Path) -> Local:
    cache = tmp_path / "cache"
    return Local(pins=stand_in_installed(served, cache), cache=cache)


@pytest.fixture
def document(tmp_path: Path) -> Path:
    path = tmp_path / "document.pdf"
    path.write_bytes(small_pdf(["page one"]))
    return path


@pytest.fixture
def pid_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path / "engine.pid"
    monkeypatch.setenv("STANDIN_PID", str(path))
    return path


def assert_ended(pid_file: Path) -> None:
    deadline = time.monotonic() + 15
    while alive(int(pid_file.read_text())):
        assert time.monotonic() < deadline, "the engine is still running"
        time.sleep(0.05)


# A single-stage parse loads no layout model.
# A single-stage parse names its recogniser: the default reads no whole page.
SINGLE = ("--shape", "single-stage", "--profile", "glm-ocr")


def run(
    local: Local, capsys: pytest.CaptureFixture[str], *arguments: str
) -> tuple[int, str, str]:
    try:
        code = cli.main(["parse", *arguments], local=local)
    except SystemExit as stopped:
        code = stopped.code
    assert isinstance(code, int)
    captured = capsys.readouterr()
    return code, captured.out, captured.err


def test_a_document_is_read_with_no_setting_and_the_engine_is_ended(
    local: Local,
    document: Path,
    pid_file: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    code, out, err = run(local, capsys, *SINGLE, str(document))

    assert code == 0, err
    result = Result.model_validate_json(out)
    assert [element.text for element in result.elements] == [READ]
    assert "starting the local engine with glm-ocr" in err
    assert_ended(pid_file)
    assert not list(local.directory.glob("engine-*.log"))


def test_the_engines_name_and_limits_are_set_and_a_flag_still_wins(
    local: Local, document: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code, _, err = run(local, capsys, *SINGLE, "--report", str(document))

    assert code == 0, err
    report = json.loads(next(line for line in err.splitlines() if line[0] == "{"))
    config = report["configuration"]
    assert config["engine"]["model"] == "zai-org/GLM-OCR"
    assert config["concurrency"] == 2
    assert config["engine"]["read_timeout"] == 1800
    assert config["engine"]["overall_timeout"] == 1800
    # The engine's key is masked.
    assert list(config["engine"]["headers"].values()) == ["**********"]

    _, _, err = run(
        local, capsys, *SINGLE, "--concurrency", "1", "--report", str(document)
    )
    report = json.loads(next(line for line in err.splitlines() if line[0] == "{"))
    assert report["configuration"]["concurrency"] == 1


def test_a_header_of_the_environment_does_not_reach_the_local_engine(
    local: Local,
    document: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("AVIKALA_ENGINE_HEADERS", "Authorization: Bearer another")

    code, _, err = run(local, capsys, *SINGLE, str(document))

    assert code == 0, err


def test_with_no_profile_a_pages_regions_are_read_by_the_default_recogniser(
    local: Local,
    document: Path,
    capsys: pytest.CaptureFixture[str],
    layout_weights: Path,
) -> None:
    code, out, err = run(local, capsys, "--report", str(document))

    assert code == 0, err
    result = Result.model_validate_json(out)
    assert result.elements
    assert {element.text for element in result.elements} <= {READ, ""}
    assert "starting the local engine with paddleocr-vl-1.8" in err
    report = json.loads(next(line for line in err.splitlines() if line[0] == "{"))
    assert report["profile"] == "paddleocr-vl-1.8"
    assert report["configuration"]["engine"]["model"] == (
        "PaddlePaddle/PaddleOCR-VL-1.8"
    )


@pytest.mark.parametrize("by", ["flag", "variable"])
def test_a_single_stage_parse_with_no_profile_is_refused_and_says_why(
    tmp_path: Path,
    document: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    by: str,
) -> None:
    given = ("--shape", "single-stage")
    if by == "variable":
        monkeypatch.setenv("AVIKALA_SHAPE", "single-stage")
        given = ()

    code, out, err = run(Local(cache=tmp_path), capsys, *given, str(document))

    assert (code, out) == (2, "")
    said = err.splitlines()[-1]
    assert "paddleocr-vl-1.8, has no prompt for a whole page" in said
    assert "--profile glm-ocr or --profile qwen3.5-4b" in said
    assert "starting the local engine" not in err


@pytest.mark.parametrize("by", ["flag", "variable"])
def test_a_profile_that_is_named_is_read_with_whatever_its_shape(
    tmp_path: Path,
    document: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    by: str,
) -> None:
    given = ("--profile", "paddleocr-vl-1.8")
    if by == "variable":
        monkeypatch.setenv("AVIKALA_PROFILE", "paddleocr-vl-1.8")
        given = ()

    code, _, err = run(
        Local(cache=tmp_path), capsys, "--shape", "single-stage", *given, str(document)
    )

    # Taken as it is: what stops it here is that nothing is set up.
    assert code == 1, err
    assert "no prompt for a whole page" not in err


@pytest.mark.parametrize("engine_url", ["--engine-url", "AVIKALA_ENGINE_URL"])
def test_an_address_that_is_given_is_read_from_and_no_engine_is_started(
    local: Local,
    document: Path,
    pid_file: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    engine_url: str,
) -> None:
    def read(number: int, asked: Asked) -> Answer:
        return reads("from the engine given")

    with engine_server(read) as given:
        given_as: list[str] = []
        if engine_url.startswith("--"):
            given_as = [engine_url, given.base_url]
        else:
            monkeypatch.setenv(engine_url, given.base_url)
        code, out, _ = run(
            local, capsys, *given_as, *SINGLE, "--model", "test/recogniser",
            "--profile", "glm-ocr", str(document),
        )  # fmt: skip

    assert code == 0
    assert "from the engine given" in out
    assert not pid_file.exists()


@pytest.mark.parametrize(
    "given",
    [("--model", "x"), ("--engine-header", "A: b")],
    ids=["model", "header"],
)
def test_what_belongs_to_a_given_engine_needs_its_address(
    local: Local,
    document: Path,
    capsys: pytest.CaptureFixture[str],
    given: tuple[str, str],
) -> None:
    code, out, err = run(local, capsys, *given, *SINGLE, str(document))

    assert (code, out) == (2, "")
    assert f"starts the local engine, which takes no {given[0]}" in err
    assert err.splitlines()[-1].endswith(
        "--engine-url (or AVIKALA_ENGINE_URL) is required"
    )


def test_a_profile_the_local_engine_has_no_recogniser_for_is_a_usage_error(
    local: Local, document: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code, _, err = run(local, capsys, "--profile", "qwen3.5-4b", str(document))

    assert code == 2
    assert "glm-ocr, paddleocr-vl-1.8" in err
    assert "--engine-url" in err

    code, _, err = run(local, capsys, "--profile", "none", str(document))
    assert code == 2


def assert_no_engine(err: str, *said: str) -> None:
    for each in (*said, "--engine-url", "--model", "--profile"):
        assert each in err
    assert "Traceback" not in err


def test_with_no_engine_set_up_the_next_step_is_said(
    local: Local, document: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    next(local.directory.rglob("model.gguf")).unlink()

    code, out, err = run(local, capsys, str(document))

    assert (code, out) == (1, "")
    assert_no_engine(err, "model.gguf is missing", "avikala setup")
    assert "what is set up here" not in err


# As after an update from a version with another default.
def test_a_recogniser_that_is_set_up_is_named_when_the_defaults_is_not(
    local: Local, document: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    default = engine.DEFAULT_PROFILE
    pins = local.pins
    absent = replace(pins.recognisers[default], directory="Absent-GGUF")
    updated = replace(
        local,
        pins=replace(pins, recognisers={**pins.recognisers, default: absent}),
    )

    code, out, err = run(updated, capsys, str(document))

    assert (code, out) == (1, "")
    assert_no_engine(err, "Run `avikala setup`")
    assert "To read with what is set up here, add --profile glm-ocr." in err

    # A profile that was asked for is not argued with.
    code, _, err = run(updated, capsys, "--profile", default, str(document))

    assert code == 1
    assert "what is set up here" not in err


@pytest.mark.skipif(
    sys.platform == "win32" or os.geteuid() == 0,
    reason="needs a folder that its own user cannot read",
)
def test_a_folder_that_cannot_be_read_names_nothing_and_ends_nothing(
    local: Local, document: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    default = engine.DEFAULT_PROFILE
    pins = local.pins
    absent = replace(pins.recognisers[default], directory="Absent-GGUF")
    updated = replace(
        local,
        pins=replace(pins, recognisers={**pins.recognisers, default: absent}),
    )
    closed = local.directory / pins.recognisers["glm-ocr"].directory
    closed.chmod(0)

    try:
        code, out, err = run(updated, capsys, str(document))
    finally:
        closed.chmod(0o700)

    assert (code, out) == (1, "")
    assert_no_engine(err, "Run `avikala setup`")
    assert "what is set up here" not in err


def test_on_a_machine_with_no_local_engine_an_address_is_asked_for(
    local: Local, document: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    elsewhere = replace(local, pins=replace(local.pins, platform=("Plan9", "vax")))

    code, out, err = run(elsewhere, capsys, str(document))

    assert (code, out) == (1, "")
    assert_no_engine(err, "Plan9 on vax")
    assert "avikala setup" not in err


def test_too_little_memory_is_said_with_what_to_do(
    local: Local,
    document: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    default = engine.DEFAULT_PROFILE
    recogniser = replace(local.pins.recognisers[default], memory_gib=8)
    needs = replace(
        local,
        pins=replace(local.pins, recognisers={default: recogniser}),
    )
    monkeypatch.setattr(engine, "physical_memory", lambda: 4 * 2**30)

    code, _, err = run(needs, capsys, str(document))

    assert code == 1
    assert_no_engine(err, "at least 8 GiB", "4 GiB")


def test_a_missing_layout_model_is_said_before_the_engine_is_loaded(
    local: Local,
    document: Path,
    tmp_path: Path,
    pid_file: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    code, _, err = run(
        local, capsys, "--models-dir", str(tmp_path / "none"), str(document)
    )

    assert code == 1
    assert "avikala models fetch" in err
    assert not pid_file.exists()


def test_a_document_that_cannot_be_read_starts_no_engine(
    local: Local,
    tmp_path: Path,
    pid_file: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    code, _, err = run(local, capsys, *SINGLE, str(tmp_path / "none.pdf"))

    assert code == 1
    assert "cannot be read" in err
    assert not pid_file.exists()


def test_a_document_over_the_limit_is_refused_without_an_engine(
    local: Local,
    document: Path,
    pid_file: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(cli, "MAX_DOCUMENT_BYTES", 10)

    code, _, err = run(local, capsys, *SINGLE, str(document))

    assert code == 1
    assert "document_too_large" in err
    assert not pid_file.exists()


def test_an_engine_that_does_not_start_is_said_with_its_log(
    local: Local,
    document: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("STANDIN_MODE", "exit")

    code, out, err = run(local, capsys, *SINGLE, str(document))

    assert (code, out) == (1, "")
    assert "stopped while it started" in err
    assert str(next(local.directory.glob("engine-*.log"))) in err


def test_an_engine_that_dies_during_a_parse_is_said_and_not_a_result(
    local: Local,
    document: Path,
    pid_file: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("STANDIN_MODE", "die")

    code, out, err = run(local, capsys, *SINGLE, str(document))

    assert (code, out) == (1, "")
    assert "stopped during the parse" in err
    assert str(next(local.directory.glob("engine-*.log"))) in err


def test_a_region_that_failed_keeps_the_log_and_says_where(
    local: Local,
    document: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # The overall time is too short for any request, so the one region fails.
    code, _, err = run(
        local, capsys, *SINGLE, "--overall-timeout", "0.000001", str(document)
    )

    assert code == 1
    assert "what the local engine wrote is in" in err
    assert str(next(local.directory.glob("engine-*.log"))) in err


def _running_parse(local: Local, document: Path) -> "subprocess.Popen[str]":
    """``avikala parse`` in a process of its own, in a group of its own, while
    the engine is answering."""
    program = textwrap.dedent(
        """
        import sys
        sys.path.insert(0, sys.argv[1])
        from local_engine_support import load
        from avikala.pipeline import cli

        arguments = [
            "parse", "--shape", "single-stage", "--profile", "glm-ocr", sys.argv[3],
        ]
        sys.exit(cli.main(arguments, local=load(sys.argv[2])))
        """
    )
    return subprocess.Popen(  # noqa: S603 - this interpreter
        [sys.executable, "-c", program, str(TESTS), dumped(local), str(document)],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        start_new_session=True,
        env=os.environ | {"STANDIN_MODE": "slow"},
    )


@pytest.mark.skipif(sys.platform == "win32", reason="Windows has no such signals")
@pytest.mark.parametrize("sent", ["SIGINT", "SIGTERM", "SIGHUP", "SIGKILL"])
def test_no_engine_is_left_when_the_command_is_stopped(
    local: Local,
    document: Path,
    pid_file: Path,
    sent: str,
) -> None:
    command = _running_parse(local, document)
    deadline = time.monotonic() + 60
    while not (pid_file.exists() and pid_file.read_text()):
        assert command.poll() is None, command.communicate()
        assert time.monotonic() < deadline
        time.sleep(0.05)
    time.sleep(1.5)  # Until the request is with the engine.

    # As a terminal does with Ctrl-C: to the whole group of the command.
    os.killpg(command.pid, getattr(signal, sent))
    out, err = command.communicate(timeout=60)

    assert_ended(pid_file)
    assert out == ""
    if sent == "SIGINT":
        assert command.returncode == 130
        assert "stopped" in err
        assert "Traceback" not in err


@pytest.mark.skipif(
    sys.platform != "win32", reason="the signals' test holds this elsewhere"
)
def test_on_windows_no_engine_is_left_when_the_command_is_killed(
    local: Local, document: Path, pid_file: Path
) -> None:
    command = _running_parse(local, document)
    deadline = time.monotonic() + 60
    while not (pid_file.exists() and pid_file.read_text()):
        assert command.poll() is None, command.communicate()
        assert time.monotonic() < deadline
        time.sleep(0.05)
    time.sleep(1.5)  # Until the request is with the engine.

    command.kill()
    command.communicate(timeout=60)

    assert_ended(pid_file)


def test_ctrl_c_before_the_engine_answers_ends_it_with_130(
    local: Local,
    document: Path,
    pid_file: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    sleep, presses = time.sleep, 1

    def interrupted(seconds: float) -> None:
        nonlocal presses
        if presses:
            presses -= 1
            raise KeyboardInterrupt
        sleep(seconds)

    # The wait for the engine sleeps between its questions.
    monkeypatch.setenv("STANDIN_MODE", "never-ready")
    monkeypatch.setattr("time.sleep", interrupted)

    code, out, err = run(local, capsys, *SINGLE, str(document))

    assert (code, out) == (130, "")
    assert "avikala: stopped" in err
    assert not list(local.directory.glob("run-*"))


def test_a_result_that_cannot_be_written_leaves_no_engine_and_no_log(
    local: Local,
    document: Path,
    tmp_path: Path,
    pid_file: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    code, _, err = run(local, capsys, *SINGLE, "--output", str(tmp_path), str(document))

    assert code == 1
    assert "Traceback" not in err
    assert_ended(pid_file)
    assert not list(local.directory.glob("engine-*.log"))


def test_a_local_parse_writes_the_tables_beside_its_result(
    local: Local,
    document: Path,
    tmp_path: Path,
    pid_file: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("STANDIN_MODE", "table")
    workbook, folder = tmp_path / "out.xlsx", tmp_path / "csv"

    code, out, err = run(
        local, capsys, *SINGLE, "--tables", str(workbook),
        "--tables-csv", str(folder), str(document),
    )  # fmt: skip

    assert code == 0, err
    assert Result.model_validate_json(out).markdown.startswith("| a | b |")
    listed = {
        value for row in read_xlsx(workbook.read_bytes())["Tables"].rows()
        for value in row
    }  # fmt: skip
    assert "not read: a table inside the text of a whole page" in listed
    assert (folder / "tables.csv").exists()
    assert_ended(pid_file)


def test_tables_that_a_local_parse_cannot_write_are_said_and_the_result_stays(
    local: Local,
    document: Path,
    tmp_path: Path,
    pid_file: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    code, out, err = run(
        local, capsys, *SINGLE, "--tables", str(tmp_path / "no" / "out.xlsx"),
        str(document),
    )  # fmt: skip

    assert code == 1
    assert Result.model_validate_json(out).elements
    assert "avikala: " in err
    assert "Traceback" not in err
    assert_ended(pid_file)


@pytest.mark.parametrize(
    ("flag", "name", "code"),
    [("--tables", "out.txt", 2), ("--tables-csv", ".", 1)],
    ids=["not-xlsx", "folder-not-empty"],
)
def test_tables_that_cannot_be_written_start_no_local_engine(
    local: Local,
    document: Path,
    tmp_path: Path,
    pid_file: Path,
    capsys: pytest.CaptureFixture[str],
    flag: str,
    name: str,
    code: int,
) -> None:
    found, out, _ = run(
        local, capsys, *SINGLE, flag, str(tmp_path / name), str(document)
    )

    assert (found, out) == (code, "")
    assert not pid_file.exists()


def test_the_setup_command_named_keeps_the_folder_of_the_layout_model(
    local: Local,
    document: Path,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    next(local.directory.rglob("model.gguf")).unlink()
    folder = tmp_path / "models"

    code, _, err = run(local, capsys, "--models-dir", str(folder), str(document))

    assert code == 1
    assert f"`avikala setup --models-dir {folder}`" in err


def test_no_page_is_sent_to_another_server_on_the_port(
    local: Local,
    document: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    with stranger() as other:
        monkeypatch.setattr(engine, "free_port", lambda: other.port)

        code, out, err = run(local, capsys, *SINGLE, str(document))

    assert (code, out) == (1, "")
    assert "another program answers" in err
    assert other.documents == []
