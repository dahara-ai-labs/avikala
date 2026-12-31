"""What kind of document a result is of: the question put to the decision model,
what is made of its answers, and the engine's life, with a stand-in
``llama-server``."""

import json
import os
import sys
import threading
import time
from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from avikala import document_kind
from avikala.document_kind import DocumentKind, document_kinds, kind_version
from avikala.local import engine
from avikala.local.engine import Local, LocalEngineError
from avikala.local.pins import PINS
from avikala.result import Page, PageUnit, Result
from local_engine_support import (
    FileServer,
    decider_installed,
    file_server,
)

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


def result_of(markdown: str) -> Result:
    page = Page(number=1, width=612, height=792, unit=PageUnit.POINT)
    return Result(schema_version="1.1.0", pages=(page,), markdown=markdown, elements=())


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
        ("nothing said", "other", 1.0),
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
    assert kind_version() == "kind-c2f89d493758"


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("LIMIT", 0.5),
        ("QUESTION", "Which kind?"),
        ("OPTIONS", {**OPTIONS, "other": "anything else"}),
        ("OPTIONS", dict(reversed(OPTIONS.items()))),
        ("CHARACTERS", 2000),
    ],
)
def test_the_stamp_changes_with_what_it_stands_for(
    name: str, value: object, monkeypatch: pytest.MonkeyPatch
) -> None:
    before = kind_version()

    monkeypatch.setattr(document_kind, name, value)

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


def test_a_document_with_no_text_is_not_asked_about(
    local: Local, pid_file: Path
) -> None:
    answers = document_kinds([result_of(""), result_of(" \n\n")], local=local)

    assert [(a.document_kind, a.probability) for a in answers] == [
        ("not_known", None)
    ] * 2
    assert not pid_file.exists()


def test_a_document_the_engine_refuses_is_not_known_and_the_others_are_asked(
    local: Local,
) -> None:
    results = [result_of("[refuse]"), result_of("[legal 0.9]")]

    refused, answered = document_kinds(results, local=local)

    assert (refused.document_kind, refused.probability) == ("not_known", None)
    assert answered.document_kind == "legal"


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
        document_kind.kinds_of_texts(["a", "b"], local=local, told=stop)

    assert_ended(pid_file)


def test_never_two_engines_at_a_time(
    local: Local, monkeypatch: pytest.MonkeyPatch
) -> None:
    started = engine.running_decider
    open_now: list[int] = [0]
    most: list[int] = [0]

    @contextmanager
    def counted(*arguments: Any, **options: Any) -> Generator[engine.RunningEngine]:
        with started(*arguments, **options) as running:
            open_now[0] += 1
            most[0] = max(most[0], open_now[0])
            try:
                time.sleep(0.2)
                yield running
            finally:
                open_now[0] -= 1

    monkeypatch.setattr(engine, "running_decider", counted)
    answers: list[DocumentKind] = []
    threads = [
        threading.Thread(target=lambda: answers.append(one(local, "a page")))
        for _ in range(3)
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(60)

    assert len(answers) == 3
    assert most[0] == 1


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
