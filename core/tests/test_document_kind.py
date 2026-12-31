"""What kind of document a result is of: the question put to the decision model,
what is made of its answers, and the engine's life, with a stand-in
``llama-server``."""

import json
import os
import signal
import subprocess
import sys
import textwrap
import threading
import time
from collections.abc import Generator
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from avikala import document_kind
from avikala.document_kind import DocumentKind, document_kinds, kind_version
from avikala.local import engine
from avikala.local.engine import Local, LocalEngineError
from avikala.local.pins import PINS
from local_engine_support import (
    FileServer,
    decider_installed,
    dumped,
    file_server,
    result_of,
)

TESTS = Path(__file__).resolve().parent

pytestmark = pytest.mark.skipif(
    sys.platform == "win32", reason="there is no local engine for Windows"
)

# The question as it was tested. A change of any word, of the order or of the
# limit needs a new test of the model, and a new stamp below.
QUESTION = "What kind of document is the page in `text` from?"
OPTIONS = {
    "invoice": "an invoice, a bill, a cash memo or a payment receipt",
    "statement": "a statement of a bank or card account, with movements and balances",
    "legal": "a contract, agreement, deed, insurance policy, affidavit, law, "
    "regulation or court order",
    "letter": "a letter or a notice, such as a circular, a memo or a public notice",
    "form": "a form, blank or filled in, made of named fields to fill in",
    "certificate": "a certificate or an identity paper",
    "report": "a report of findings or of a period's work, such as an annual, "
    "research, inspection or lab report",
    "paper": "a scientific article",
    "slides": "a presentation slide",
    "manual": "instructions for use, a user guide or a handbook of procedures",
    "other": "anything else, such as a quotation, a purchase order, a payslip, an "
    "exam paper, a textbook, a newspaper, a brochure, a timetable, minutes, or a "
    "page with almost nothing on it",
}


@pytest.fixture
def served() -> Generator[FileServer]:
    with file_server() as server:
        yield server


@pytest.fixture
def local(served: FileServer, tmp_path: Path) -> Local:
    cache = tmp_path / "cache"
    return Local(pins=decider_installed(served, cache), cache=cache)


@pytest.fixture
def asked(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path / "asked.jsonl"
    path.touch()
    monkeypatch.setenv("STANDIN_ASKED", str(path))
    return path


@pytest.fixture
def pid_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path / "engine.pid"
    monkeypatch.setenv("STANDIN_PID", str(path))
    return path


def questions(asked: Path) -> list[tuple[int, dict[str, Any]]]:
    lines = asked.read_text().split("\n")[:-1]
    return [(pid, body) for pid, body in map(json.loads, lines)]


def assert_ended(pid_file: Path) -> None:
    pid = int(pid_file.read_text())
    deadline = time.monotonic() + 15
    while True:
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return
        assert time.monotonic() < deadline, "the engine is still running"
        time.sleep(0.05)


def one(local: Local, markdown: str) -> DocumentKind:
    (answer,) = document_kinds([result_of(markdown)], local=local)
    return answer


def test_the_question_is_put_as_it_was_tested(local: Local, asked: Path) -> None:
    text = "# Total due [invoice 0.9]\n" + "x" * 4000

    one(local, text)

    bodies = [body for _, body in questions(asked)]
    orders = [list(OPTIONS), list(reversed(OPTIONS))]
    assert bodies == [
        {
            "state": {"text": text[:3000]},
            "questions": {
                "q": {
                    "type": "choice",
                    "instructions": QUESTION,
                    "criteria": {name: OPTIONS[name] for name in order},
                }
            },
        }
        for order in orders
    ]
    assert [list(body["questions"]["q"]["criteria"]) for body in bodies] == orders


def test_the_engine_is_started_as_it_was_tested(
    local: Local, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    told = tmp_path / "arguments"
    monkeypatch.setenv("STANDIN_ARGS", str(told))

    one(local, "a page")

    arguments = json.loads(told.read_text())
    for flag, value in {
        "--threads": "4",
        "--parallel": "1",
        "--ctx-size": "8192",
        "--batch-size": "8192",
        "--ubatch-size": "8192",
        "--n-gpu-layers": "999",
        "--cache-ram": "0",
        "--fit": "off",
        "--host": "127.0.0.1",
        "--cors-origins": "localhost",
    }.items():
        assert arguments[arguments.index(flag) + 1] == value, flag
    assert {"--offline", "--no-webui", "--no-slots"} <= set(arguments)
    assert arguments[arguments.index("--model") + 1].endswith("/decider.gguf")


@pytest.mark.parametrize(
    ("said", "kind", "probability"),
    [
        ("[invoice 0.9]", "invoice", 0.9),
        # The average of the two orders, which neither gave.
        ("[statement 0.9/0.5]", "statement", 0.7),
        ("[letter 0.6]", "letter", 0.6),
        ("[letter 0.599]", "not_known", 0.599),
        ("[form 0.9/0.2]", "not_known", 0.55),
        ("nothing said here", "other", 1.0),
    ],
)
def test_a_kind_is_given_from_the_limit_on(
    local: Local, said: str, kind: str, probability: float
) -> None:
    answer = one(local, said)

    assert answer.document_kind == kind
    assert answer.probability == pytest.approx(probability)
    assert answer.by == "model"
    assert answer.version == kind_version(local.pins)


def test_the_answer_can_be_kept_as_json_and_read_back(local: Local) -> None:
    answer = one(local, "[paper 0.9]")

    kept = answer.model_dump_json()

    assert set(json.loads(kept)) == {"document_kind", "probability", "by", "version"}
    assert DocumentKind.model_validate_json(kept) == answer


def test_the_stamp_is_the_one_that_was_tested() -> None:
    assert kind_version() == "kind-7f40df96997b"


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("LIMIT", 0.5),
        ("QUESTION", "Which kind?"),
        ("OPTIONS", {**OPTIONS, "other": "anything else"}),
        ("OPTIONS", dict(reversed(OPTIONS.items()))),
        ("CHARACTERS", 2000),
        ("ENOUGH_LETTERS", 1),
    ],
)
def test_the_stamp_changes_with_what_it_stands_for(
    name: str, value: object, monkeypatch: pytest.MonkeyPatch
) -> None:
    before = kind_version()

    monkeypatch.setattr(document_kind, name, value)

    assert kind_version() != before


def test_the_stamp_changes_with_the_engines_build_and_settings(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    before = kind_version()
    build = replace(PINS, engine=replace(PINS.engine, sha256="0" * 64))

    assert kind_version(build) != before
    monkeypatch.setattr(engine, "DECIDER_SETTINGS", ("--parallel", "2"))
    assert kind_version() != before


def test_the_stamp_changes_with_the_model() -> None:
    decider = PINS.decider
    assert decider is not None
    other = replace(decider, weights=replace(decider.weights, sha256="0" * 64))

    assert kind_version(replace(PINS, decider=other)) != kind_version(PINS)


def test_many_documents_are_asked_of_one_engine_which_is_then_ended(
    local: Local, asked: Path, pid_file: Path
) -> None:
    results = [result_of(f"[{name} 0.9]") for name in ("invoice", "form", "manual")]

    answers = document_kinds(results, local=local)

    assert [answer.document_kind for answer in answers] == ["invoice", "form", "manual"]
    assert len(questions(asked)) == 6
    assert {pid for pid, _ in questions(asked)} == {int(pid_file.read_text())}
    assert_ended(pid_file)
    assert not list(local.directory.glob("run-*"))
    assert not list(local.directory.glob("engine-*.log"))


def test_no_documents_start_no_engine(
    served: FileServer, tmp_path: Path, pid_file: Path
) -> None:
    nothing_set_up = Local(cache=tmp_path / "none")

    assert document_kinds([], local=nothing_set_up) == []
    assert not pid_file.exists()


# What the Markdown holds where nothing, or next to nothing, was read.
_UNREAD = [
    result_of(""),
    result_of(" \n\n"),
    result_of("<!-- element p1-1 failed -->\n", failed=True),
    result_of("[Figure p1-2 on page 1: content not read]\n", read=()),
    result_of(
        "<!-- a part of this page was not read -->\n[Print p1-2 on page 1: not read]\n",
        failed=True,
    ),
    result_of("12\n", read=("12",)),
    result_of("Page 3\n", read=("Page 3",)),
    # The words of a table's tags are not words of the document.
    result_of(
        "<table><tr><td>1</td></tr></table>\n",
        read=("<table><tr><td>1</td></tr></table>",),
        html=True,
    ),
]


def test_a_document_with_no_text_read_is_not_asked_about(
    local: Local, pid_file: Path
) -> None:
    answers = document_kinds(_UNREAD, local=local)

    assert [(a.document_kind, a.probability) for a in answers] == [
        ("not_known", None)
    ] * len(_UNREAD)
    assert not pid_file.exists()


@pytest.mark.parametrize(
    "words", ["The rent is due.", "किराया देय है अभी", "本合同自签署之日起生效执行"]
)
def test_a_few_words_read_are_asked_about(
    local: Local, asked: Path, words: str
) -> None:
    markdown = f"{words}\n\n[Figure p1-2 on page 1: content not read]\n"

    (answer,) = document_kinds([result_of(markdown, read=(words,))], local=local)

    assert answer.probability == 1.0
    assert questions(asked)[0][1]["state"] == {"text": markdown}


def test_a_document_the_engine_refuses_is_not_known_and_the_others_are_asked(
    local: Local,
) -> None:
    results = [result_of("[refuse]"), result_of(""), result_of("[legal 0.9]")]

    refused, unread, answered = document_kinds(results, local=local)

    assert (refused.document_kind, refused.probability) == ("not_known", None)
    assert (unread.document_kind, unread.probability) == ("not_known", None)
    assert answered.document_kind == "legal"


def test_an_engine_that_refuses_every_question_is_an_error(
    local: Local, pid_file: Path
) -> None:
    told: list[DocumentKind] = []
    results = [result_of("[refuse]"), result_of(""), result_of("[refuse] again")]

    with pytest.raises(LocalEngineError, match="refused every question"):
        document_kinds(results, local=local, told=told.append)

    # Nothing was passed off as not known.
    assert told == []
    assert_ended(pid_file)


@pytest.mark.parametrize("mode", ["garbled", "beyond", "die"])
def test_an_engine_that_cannot_answer_is_an_error_and_is_ended(
    local: Local, pid_file: Path, monkeypatch: pytest.MonkeyPatch, mode: str
) -> None:
    monkeypatch.setenv("STANDIN_MODE", mode)

    with pytest.raises(LocalEngineError) as error:
        one(local, "the secret words of a document")

    assert "secret" not in str(error.value)
    assert_ended(pid_file)


def test_a_failure_of_the_engine_quotes_nothing_of_the_document(
    local: Local, pid_file: Path
) -> None:
    with pytest.raises(LocalEngineError, match="HTTP 500") as error:
        one(local, "[fail] the secret words of a document")

    assert "secret" not in str(error.value)
    assert_ended(pid_file)


def test_the_engine_is_ended_when_the_caller_stops(
    local: Local, pid_file: Path
) -> None:
    def stop(_: DocumentKind) -> None:
        raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        document_kinds([result_of("a"), result_of("b")], local=local, told=stop)

    assert_ended(pid_file)


_RUNNING = "another engine of avikala is running"


@pytest.mark.parametrize("beside", ["a reader", "another of its kind"])
def test_never_two_engines_at_a_time(local: Local, pid_file: Path, beside: str) -> None:
    first = (
        engine.running(local, "glm-ocr", timeout=30)
        if beside == "a reader"
        else engine.running_decider(local, timeout=30)
    )
    with first:
        started = pid_file.read_text()
        with pytest.raises(LocalEngineError, match=_RUNNING):
            one(local, "a page")
        assert pid_file.read_text() == started

    # Once it has ended, the engine starts.
    assert one(local, "[form 0.9]").document_kind == "form"


def test_no_reader_is_started_beside_it(local: Local) -> None:
    with (
        engine.running_decider(local, timeout=30),
        pytest.raises(LocalEngineError, match=_RUNNING),
        engine.running(local, "glm-ocr", timeout=30),
    ):
        pytest.fail("two engines")


def test_a_file_system_with_no_locks_stops_no_reader(
    local: Local, monkeypatch: pytest.MonkeyPatch
) -> None:
    def none(*_: object) -> None:
        raise OSError("no locks here")

    monkeypatch.setattr("fcntl.flock", none)

    with engine.running(local, "glm-ocr", timeout=30) as running:
        assert not running.stopped()
    # Without one, two engines of this kind could not be told apart.
    with pytest.raises(LocalEngineError, match="no locks"):
        one(local, "a page")


@pytest.mark.parametrize("lock", ["read-only", "not a file"])
def test_a_lock_that_cannot_be_made_stops_no_reader(local: Local, lock: str) -> None:
    path = local.directory / "engine.lock"
    if lock == "read-only":
        path.touch(mode=0o400)
    else:
        path.mkdir()

    with engine.running(local, "glm-ocr", timeout=30) as running:
        assert not running.stopped()
    with pytest.raises(LocalEngineError, match="cannot be locked"):
        one(local, "a page")


def test_two_readers_run_side_by_side_as_before(local: Local) -> None:
    with (
        engine.running(local, "glm-ocr", timeout=30) as first,
        engine.running(local, "glm-ocr", timeout=30) as second,
    ):
        assert first.url != second.url


def test_the_lock_lasts_as_long_as_the_engine_of_a_killed_process(
    local: Local, tmp_path: Path
) -> None:
    program = textwrap.dedent("""
        import sys, time
        sys.path.insert(0, sys.argv[1])
        from avikala.local import engine
        from local_engine_support import load
        with engine.running_decider(load(sys.argv[2]), timeout=60):
            print("running", flush=True)
            time.sleep(60)
    """)
    with subprocess.Popen(  # noqa: S603 - this interpreter
        [sys.executable, "-c", program, str(TESTS), dumped(local)],
        stdout=subprocess.PIPE,
        text=True,
    ) as process:
        assert process.stdout is not None
        assert process.stdout.readline() == "running\n"
        with pytest.raises(LocalEngineError, match=_RUNNING):
            one(local, "a page")
        process.kill()

    # Held until its engine is gone too, which takes a moment.
    deadline = time.monotonic() + 30
    while True:
        try:
            assert one(local, "a page").document_kind == "other"
            return
        except LocalEngineError:
            assert time.monotonic() < deadline, "the lock was not let go"
            time.sleep(0.1)


@pytest.mark.parametrize("moment", ["unpacked", "starting"])
def test_sigterm_while_it_is_made_ready_leaves_nothing_behind(
    local: Local, tmp_path: Path, moment: str
) -> None:
    program = textwrap.dedent("""
        import sys, time
        sys.path.insert(0, sys.argv[1])
        from avikala.local import engine, files
        from local_engine_support import load

        def waiting(*arguments):
            print("there", flush=True)
            time.sleep(60)

        if sys.argv[3] == "unpacked":
            unpack = files.unpack
            files.unpack = lambda *a: (unpack(*a), waiting())
        else:
            engine.free_port = waiting
        with engine.running_decider(load(sys.argv[2]), timeout=60):
            pass
    """)
    with subprocess.Popen(  # noqa: S603 - this interpreter
        [sys.executable, "-c", program, str(TESTS), dumped(local), moment],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    ) as process:
        assert process.stdout is not None
        assert process.stdout.readline() == "there\n"
        process.terminate()
        _, err = process.communicate(timeout=60)

    assert process.returncode == -signal.SIGTERM, err
    assert not list(local.directory.glob("run-*"))
    assert not list(local.directory.glob("engine-*.log"))


def test_a_programs_own_handling_of_sigterm_is_left_alone(local: Local) -> None:
    def own(number: int, frame: object) -> None:
        pass  # pragma: no cover - never sent

    before = signal.signal(signal.SIGTERM, own)
    try:
        assert one(local, "a page").document_kind == "other"
        assert signal.getsignal(signal.SIGTERM) is own
    finally:
        signal.signal(signal.SIGTERM, before)


def test_the_signal_is_as_before_after_a_start(local: Local) -> None:
    one(local, "a page")

    assert signal.getsignal(signal.SIGTERM) == signal.SIG_DFL


def test_a_thread_starts_it_too(local: Local) -> None:
    answers: list[DocumentKind] = []
    thread = threading.Thread(target=lambda: answers.append(one(local, "a page")))
    thread.start()
    thread.join(60)

    assert [answer.document_kind for answer in answers] == ["other"]


def test_a_missing_model_names_the_command_that_fetches_it(
    local: Local, served: FileServer, pid_file: Path
) -> None:
    decider = local.pins.decider
    assert decider is not None
    (local.weights_directory(decider) / decider.weights.name).unlink()

    with pytest.raises(LocalEngineError, match="avikala setup --kind"):
        one(local, "a page")

    assert served.asked == []
    assert not pid_file.exists()


def test_a_changed_model_is_not_used(local: Local, pid_file: Path) -> None:
    decider = local.pins.decider
    assert decider is not None
    path = local.weights_directory(decider) / decider.weights.name
    path.write_bytes(b"x" * decider.weights.size)

    with pytest.raises(LocalEngineError, match="SHA-256"):
        one(local, "a page")

    assert not pid_file.exists()


def test_an_engine_with_no_model_for_it_has_no_kind(local: Local) -> None:
    without = replace(local, pins=replace(local.pins, decider=None))

    with pytest.raises(LocalEngineError, match="no model"):
        one(without, "a page")
    with pytest.raises(LocalEngineError, match="no model"):
        kind_version(without.pins)


def test_a_computer_the_engine_does_not_run_on_is_told_so(local: Local) -> None:
    elsewhere = replace(local, pins=replace(local.pins, platform=("Plan9", "vax")))

    with pytest.raises(LocalEngineError, match="Plan9"):
        one(elsewhere, "a page")


def test_a_computer_with_too_little_memory_is_told_so(
    local: Local, monkeypatch: pytest.MonkeyPatch
) -> None:
    decider = local.pins.decider
    assert decider is not None
    pins = replace(local.pins, decider=replace(decider, memory_gib=8))
    monkeypatch.setattr(engine, "physical_memory", lambda: 4 * 2**30)

    with pytest.raises(LocalEngineError, match="8 GiB"):
        one(replace(local, pins=pins), "a page")


def test_the_pinned_model_is_recorded_in_the_notice() -> None:
    decider = PINS.decider
    assert decider is not None
    notice = (Path(__file__).resolve().parents[2] / "NOTICE").read_text("utf-8")

    assert decider.weights.name in notice
    assert decider.revision in notice
    assert decider.weights.sha256 in notice
    assert decider.weights.url == (
        "https://huggingface.co/ggml-org/Kev-4B-GGUF/resolve/"
        f"{decider.revision}/Kev-4B-Q4_K_M.gguf"
    )
    assert decider.weights.size == 3_033_489_824
    assert decider.memory_gib == 8
