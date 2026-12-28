"""The paid path of an engine's session and of the commands beside it: what is
refused before anything starts, how a step's failure, a signal or a time limit is
taken, and what is left running. The engine and Modal are the dry run's
stand-ins, given to the paid path; nothing contacts Modal."""

# The stand-ins put in place of the client's methods take whatever they are given.
# pyright: reportUnknownLambdaType=false, reportUnknownArgumentType=false
# pyright: reportUnknownVariableType=false

import io
import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import time
from collections.abc import Callable, Generator, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from shutil import which
from typing import Any, NamedTuple, cast

import httpx
import pytest

from avikala_modal import (
    engine_cold_start,
    engine_dry_run,
    engine_session,
    engine_steps,
)
from avikala_modal.budget import create_ledger, read_ledger
from avikala_modal.engine_cloud import Cloud, CloudError, RunningContainer
from avikala_modal.engine_probe import Answer, Engine, ProbeError
from avikala_modal.engine_steps import Context, Report, Step
from avikala_modal.engines import ENGINES
from avikala_modal.published import Machine, Secrets
from avikala_modal.session import AppRow
from rates_support import rates

REPOSITORY = Path(__file__).resolve().parents[3]
GLM = "vllm-glm-ocr"
COMMIT = "0123456789abcdef0123456789abcdef01234567"
HEADERS = "".join(
    f"{name}: {value}\n" for name, value in engine_dry_run.HEADERS.items()
)
DOCUMENTS = (
    "core/tests/documents/text-page.pdf",
    "core/tests/documents/scanned-page.pdf",
    "core/tests/documents/text-page.png",
    "contracts/examples/documents/two-page-text.pdf",
)


class Summary(NamedTuple):
    metered_cost: Decimal = Decimal(0)
    billed_cost: Decimal = Decimal(0)


@dataclass
class Clock:
    """A wall clock that runs, and that sleeping can move on."""

    ahead: timedelta = field(default_factory=timedelta)

    def __call__(self) -> datetime:
        return datetime.now(UTC) + self.ahead


@dataclass
class Paid:
    """The paid path of one engine over stand-ins."""

    tmp: Path
    parts: engine_dry_run.DryRun
    repository: Path
    built: list[str] = field(default_factory=list[str])
    out: io.StringIO = field(default_factory=io.StringIO)

    @property
    def printed(self) -> str:
        return self.out.getvalue()

    @property
    def ledger(self) -> Path:
        return self.tmp / "ledger.json"

    def run(self, *arguments: str, **given: Any) -> int:
        def build(spec: Any, listing: Any) -> Any:
            self.built.append(spec.name)
            return self.parts.build(spec, listing)

        keywords: dict[str, Any] = {
            "repository": self.repository,
            "uploads": lambda: COMMIT,
            "cloud": lambda: self.parts.cloud,
            "build": build,
            "paper_source": lambda cache: self.repository / DOCUMENTS[-1],
            "ledger": self.ledger,
            "summary": lambda cycle: Summary(),
            "rates": rates,
            "sleep": self.parts.sleep,
            "check_layout": lambda: None,
        } | given
        environment = keywords.pop(
            "environment",
            {"AVIKALA_ENGINE_HEADERS": HEADERS, "AVIKALA_MODAL_BUDGET": "30"},
        )
        command, *rest = arguments
        if command == "session":
            rest = [*rest, "--run-dir", str(self.tmp / "run")]
        return engine_session.main([command, *rest], environment, self.out, **keywords)

    def record(self, step: str) -> dict[str, Any]:
        [path] = (self.tmp / "run").glob(f"*-{step}.json")
        return json.loads(path.read_text("utf-8"))

    def statuses(self) -> dict[str, str]:
        text = (self.tmp / "run/summary.json").read_text("utf-8")
        return json.loads(text)["steps"]


@pytest.fixture
def paid(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Generator[Paid]:
    repository = tmp_path / "repository"
    for name in DOCUMENTS:
        (repository / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(REPOSITORY / name, repository / name)
    for module in (engine_session, engine_cold_start):
        monkeypatch.setattr(module, "clean_commit", lambda repository: COMMIT)
    create_ledger(tmp_path / "ledger.json")
    stood = tmp_path / "stand-ins"
    stood.mkdir()
    with engine_dry_run.stand_ins(ENGINES[GLM], stood, None) as parts:
        yield Paid(tmp_path, parts, repository)


def test_a_paid_session_is_checked_run_and_left_stopped(paid: Paid) -> None:
    code = paid.run("session", GLM, "--only", "unauthorised,cold-starts")

    assert code == 0, paid.printed
    assert "checked: commit, headers, budget, weights" in paid.printed
    assert "still running: nothing" in paid.printed
    assert paid.parts.url not in paid.printed
    assert len(list(paid.repository.glob("results/cold-start/*/*.json"))) == 3
    [session] = read_ledger(paid.ledger).sessions
    assert session.ended is not None


def _no_marker(paid: Paid, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    monkeypatch.setattr(paid.parts.cloud, "weights_marker", lambda manifest: None)
    return {}


def _already_running(paid: Paid, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    row = AppRow("ap-other", f"avikala-{GLM}", "ephemeral", "1")
    monkeypatch.setattr(paid.parts.cloud, "apps", lambda: [row])
    return {}


def _moved(paid: Paid, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    monkeypatch.setattr(engine_session, "clean_commit", lambda repository: "f" * 40)
    return {}


def _no_budget(paid: Paid, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    return {"environment": {"AVIKALA_ENGINE_HEADERS": HEADERS}}


def _token_nowhere(paid: Paid, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    monkeypatch.setattr(paid.parts.cloud, "token_allowed", lambda token_id: False)
    return {}


def _no_headers(paid: Paid, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    return {"environment": {"AVIKALA_MODAL_BUDGET": "30"}}


@pytest.mark.parametrize(
    ("broken", "code", "said"),
    [
        (_no_marker, 1, "weights"),
        (_already_running, 1, "already runs"),
        (_moved, 1, "moved"),
        (_no_budget, 1, "AVIKALA_MODAL_BUDGET"),
        (_no_headers, 2, "Modal-Key"),
        (_token_nowhere, 1, "proxy-tokens allow"),
    ],
    ids=["weights", "running", "moved", "budget", "headers", "token"],
)
def test_a_session_is_refused_before_anything_starts(
    paid: Paid,
    monkeypatch: pytest.MonkeyPatch,
    broken: Callable[[Paid, pytest.MonkeyPatch], dict[str, Any]],
    code: int,
    said: str,
) -> None:
    given = broken(paid, monkeypatch)

    assert paid.run("session", GLM, **given) == code, paid.printed
    assert said in paid.printed
    assert engine_dry_run.HEADERS["Modal-Key"] not in paid.printed
    assert paid.built == []
    assert read_ledger(paid.ledger).sessions == []


class _Open(Engine):
    def unauthenticated(self, content: Mapping[str, object]) -> Answer:
        return Answer(200)


def test_an_engine_open_to_anyone_ends_the_session(paid: Paid) -> None:
    code = paid.run("session", GLM, connect=_Open)

    assert code == 1, paid.printed
    statuses = paid.statuses()
    assert statuses.pop("unauthorised") == "failed"
    assert set(statuses.values()) == {"not run"}
    assert "still running: nothing" in paid.printed


def _steps(monkeypatch: pytest.MonkeyPatch, *steps: Step) -> None:
    monkeypatch.setattr(engine_steps, "STEPS", steps)
    monkeypatch.setattr(engine_session, "SHORTEST_STEP", 0.0)


def _passes(context: Context, report: Report) -> None:
    report.check(True, "it ran")


def _breaks(context: Context, report: Report) -> None:
    raise RuntimeError("an observation broke")


@pytest.mark.parametrize("name", ["SIGTERM", "SIGHUP"])
def test_a_signal_during_a_step_stops_the_app(
    paid: Paid, monkeypatch: pytest.MonkeyPatch, name: str
) -> None:
    number = getattr(signal, name, None)
    if number is None:
        pytest.skip(f"there is no {name} here")

    def asked_to_end(context: Context, report: Report) -> None:
        os.kill(os.getpid(), number)
        time.sleep(30)

    _steps(monkeypatch, Step("first", 1, asked_to_end), Step("second", 1, _passes))

    assert paid.run("session", GLM) == 130, paid.printed
    assert paid.record("first")["status"] == "interrupted"
    assert "still running: nothing" in paid.printed


def test_an_observation_that_fails_does_not_end_the_session(
    paid: Paid, monkeypatch: pytest.MonkeyPatch
) -> None:
    _steps(monkeypatch, Step("first", 1, _breaks), Step("second", 1, _passes))

    assert paid.run("session", GLM) == 1, paid.printed
    assert paid.statuses() == {"first": "error", "second": "passed"}


def test_an_engine_that_no_longer_answers_ends_the_session(
    paid: Paid, monkeypatch: pytest.MonkeyPatch
) -> None:
    def gone(context: Context, report: Report) -> None:
        context.engine.url = "http://127.0.0.1:9"
        raise RuntimeError("broke")

    _steps(monkeypatch, Step("first", 1, gone), Step("second", 1, _passes))
    monkeypatch.setattr(engine_session, "ANSWERS_SECONDS", 1.0)

    assert paid.run("session", GLM) == 1, paid.printed
    assert paid.statuses() == {"first": "error", "second": "not run"}


def test_a_stop_that_fails_loses_no_answer(
    paid: Paid, monkeypatch: pytest.MonkeyPatch
) -> None:
    execute = paid.parts.cloud.execute

    def torn_down(container_id: str, command: Sequence[str]) -> str:
        execute(container_id, command)  # The signal is delivered,
        raise CloudError("`modal container exec`: 1")  # and the exec ends with it.

    monkeypatch.setattr(paid.parts.cloud, "execute", torn_down)

    code = paid.run("session", GLM, "--only", "drain,container-stop")

    record = paid.record("drain")
    assert record["status"] == "failed", paid.printed
    assert [each["answered"] for each in record["detail"]["running"]] == [True] * 3
    assert record["detail"]["new"]["answered"]
    assert paid.statuses()["container-stop"] == "passed"
    assert code == 3


def test_answers_are_kept_when_one_request_hangs_the_step(
    paid: Paid, monkeypatch: pytest.MonkeyPatch
) -> None:
    hung: list[int] = []

    class Hangs(Engine):
        def complete(
            self,
            content: Mapping[str, object],
            *,
            client: httpx.Client | None = None,
        ) -> Answer:
            if content.get("ignore_eos") and not hung:
                hung.append(1)
                time.sleep(60)
            return super().complete(content, client=client)

    _steps(monkeypatch, Step("drain", 0.05, engine_steps.drain))

    paid.run("session", GLM, connect=Hangs)

    record = paid.record("drain")
    assert record["status"] == "timed out", paid.printed
    answered = sorted(each["answered"] for each in record["detail"]["running"])
    assert answered == [False, True, True]


def test_a_step_is_timed_by_the_wall_clock_too() -> None:
    """A machine that slept: its timers did not run, and its wall clock did."""
    wall = [1000.0]

    def slept_through(alarm: engine_session.Alarm) -> None:
        alarm.set(600)
        wall[0] += 3600
        time.sleep(5)

    with engine_session.Alarm(wall=lambda: wall[0], tick=0.05) as alarm:
        with pytest.raises(engine_session.StepTimeoutError):
            slept_through(alarm)
        alarm.clear()


def test_an_alarm_that_is_not_due_interrupts_nothing() -> None:
    with engine_session.Alarm(tick=0.02) as alarm:
        alarm.set(30)
        time.sleep(0.2)
        alarm.clear()


def _redirects(asked: list[str]) -> httpx.MockTransport:
    def answer(request: httpx.Request) -> httpx.Response:
        asked.append(request.method)
        return httpx.Response(303, headers={"Location": "/v1/chat/completions?id=1"})

    return httpx.MockTransport(answer)


def test_redirects_are_followed_no_longer_than_the_time_given() -> None:
    now = [0.0]
    asked: list[str] = []

    def monotonic() -> float:
        now[0] += 150
        return now[0]

    engine = Engine(
        "http://engine.test",
        {},
        transport=_redirects(asked),
        monotonic=monotonic,
    )

    with pytest.raises(ProbeError, match="within 300 s"):
        engine.stream({}, timeout=300)

    assert len(asked) < 5
    del asked[:]
    with pytest.raises(ProbeError, match="within"):
        engine.get("/health", timeout=300)
    assert len(asked) < 5


def test_a_parse_ends_with_the_session_that_started_it(tmp_path: Path) -> None:
    """One whose launcher is killed would go on sending to the engine."""
    listening = socket.create_server(("127.0.0.1", 0))  # Takes, and never answers.
    url = f"http://127.0.0.1:{listening.getsockname()[1]}"
    mark = tmp_path / "parse.pid"
    parent = subprocess.Popen(  # noqa: S603 - fixed commands, no shell
        [
            sys.executable,
            "-c",
            "import os, subprocess, sys, time\n"
            "from avikala_modal.engine_steps import PARSE_PROGRAM\n"
            "child = subprocess.Popen([sys.executable, '-c', PARSE_PROGRAM,\n"
            "    str(os.getpid()), 'parse', sys.argv[1], '--engine-url', sys.argv[2],\n"
            "    '--model', 'm', '--profile', 'glm-ocr', '--shape', 'single-stage',\n"
            "    '--wait-ready', '600'])\n"
            "open(sys.argv[3], 'w').write(str(child.pid))\n"
            "time.sleep(600)\n",
            str(REPOSITORY / DOCUMENTS[2]),
            url,
            str(mark),
        ]
    )
    try:
        deadline = time.monotonic() + 60
        while not (mark.is_file() and mark.read_text()):
            assert time.monotonic() < deadline
            time.sleep(0.1)
        child = int(mark.read_text())
        time.sleep(3)  # Until it has started to wait for the engine.
        os.kill(child, 0)
    finally:
        parent.kill()
        parent.wait()
    deadline = time.monotonic() + 30
    while True:
        try:
            os.kill(child, 0)
        except ProcessLookupError:
            break
        assert time.monotonic() < deadline, "the parse is still running"
        time.sleep(0.2)
    listening.close()


def test_an_engine_is_served_until_its_limit(paid: Paid) -> None:
    clock = Clock()
    file = engine_cold_start.address_file(GLM)
    seen: list[tuple[str, int]] = []

    def sleep(seconds: float) -> None:
        seen.append((file.read_text().strip(), file.stat().st_mode & 0o777))
        clock.ahead += timedelta(minutes=1)

    code = paid.run("serve", GLM, "--limit", "3", clock=clock, sleep=sleep)

    assert code == 0, paid.printed
    assert seen[0][0] == paid.parts.url
    if sys.platform != "win32":
        assert seen[0][1] == 0o600
    assert not file.exists()
    assert paid.parts.url not in paid.printed
    assert str(Path.home()) not in paid.printed.split("recorded in")[-1]
    assert '"$HOME/.cache/avikala/modal-engines/vllm-glm-ocr.url"' in paid.printed


def test_an_engine_that_already_runs_is_not_served_again(
    paid: Paid, monkeypatch: pytest.MonkeyPatch
) -> None:
    _already_running(paid, monkeypatch)
    clock = Clock()

    def sleep(seconds: float) -> None:
        clock.ahead += timedelta(minutes=1)

    # Short, so that serving it after all fails here and does not hang.
    code = paid.run("serve", GLM, "--limit", "1", clock=clock, sleep=sleep)

    assert code == 1, paid.printed
    assert "already runs" in paid.printed
    assert paid.built == []


def _cold_start(paid: Paid, *options: str, **environment: str) -> int:
    return engine_cold_start.main(
        [GLM, *options],
        {"AVIKALA_ENGINE_URL": paid.parts.url} | environment,
        paid.out,
        repository=paid.repository,
        cloud=lambda: paid.parts.cloud,
        sleep=paid.parts.sleep,
    )


def test_one_cold_start_is_recorded_with_the_headers_of_a_file(paid: Paid) -> None:
    headers = paid.tmp / "headers"
    headers.write_text(HEADERS)
    headers.chmod(0o600)

    assert _cold_start(paid, "--headers-file", str(headers)) == 0, paid.printed

    [written] = paid.repository.glob("results/cold-start/*/*.json")
    text = written.read_text("utf-8")
    assert "just modal-cold-start vllm-glm-ocr" in text
    assert "header" not in text
    assert "dry-run-secret" not in text + paid.printed


@pytest.mark.skipif(sys.platform == "win32", reason="there are no such bits")
@pytest.mark.parametrize("mode", [0o640, 0o604, 0o620, 0o666])
def test_a_headers_file_that_others_can_reach_is_refused(paid: Paid, mode: int) -> None:
    headers = paid.tmp / "headers"
    headers.write_text(HEADERS)
    headers.chmod(mode)

    assert _cold_start(paid, "--headers-file", str(headers)) == 2
    assert "chmod 600" in paid.printed
    assert str(paid.tmp) not in paid.printed
    paid.out.truncate(0)
    assert paid.run("session", GLM, "--headers-file", str(headers)) == 2
    assert paid.built == []


def test_a_headers_file_that_is_not_there_is_said(paid: Paid) -> None:
    assert _cold_start(paid, "--headers-file", str(paid.tmp / "none")) == 2
    assert "cannot be read" in paid.printed
    assert str(paid.tmp) not in paid.printed


@pytest.mark.parametrize(
    "command",
    [
        "modal-cold-start vllm-glm-ocr --headers-file headers",
        "modal-engine vllm-glm-ocr --limit 10",
        "modal-session vllm-glm-ocr --headers-file headers --limit 60",
    ],
)
def test_each_recipe_takes_the_options_the_guide_gives(command: str) -> None:
    just = which("just")
    if just is None:
        pytest.skip("just is not on PATH")

    done = subprocess.run(  # noqa: S603 - fixed commands, no shell
        [just, "--dry-run", *command.split()],
        cwd=REPOSITORY,
        capture_output=True,
        text=True,
    )

    assert done.returncode == 0, done.stderr
    for word in command.split()[1:]:
        assert word in done.stderr


def test_the_recipe_s_script_runs_the_session_from_an_export() -> None:
    """With no headers it is refused before anything is asked of Modal."""
    environment = {
        name: value
        for name, value in os.environ.items()
        if not name.startswith("AVIKALA_")
    }

    done = subprocess.run(  # noqa: S603 - fixed commands, no shell
        [sys.executable, "scripts/modal_engine.py", "session", GLM],
        cwd=REPOSITORY,
        capture_output=True,
        text=True,
        env=environment,
        timeout=120,
    )

    assert done.returncode == 2, done.stdout + done.stderr
    assert "no Modal-Key and Modal-Secret" in done.stdout


def test_a_session_given_a_headers_file_records_its_cold_starts(paid: Paid) -> None:
    """The first live session's three were refused: the command named the option,
    which the file's guard takes for a header."""
    headers = paid.tmp / "engine-headers"
    headers.write_text(HEADERS)
    headers.chmod(0o600)

    code = paid.run(
        "session",
        GLM,
        "--headers-file",
        str(headers),
        "--only",
        "cold-starts",
        "--limit",
        "60",
        environment={"AVIKALA_MODAL_BUDGET": "30"},
    )

    assert code == 0, paid.printed
    files = list(paid.repository.glob("results/cold-start/*/*.json"))
    assert len(files) == 3
    command = json.loads(files[0].read_text("utf-8"))["command"]
    assert command.startswith("just modal-session vllm-glm-ocr --only cold-starts")
    assert "header" not in command
    assert "--limit 60" in command


def test_a_refused_file_names_the_field_and_the_facts_are_kept(
    paid: Paid, monkeypatch: pytest.MonkeyPatch
) -> None:
    secret = "see https://someone--avikala.modal.run"  # noqa: S105 - made up
    execute = paid.parts.cloud.execute
    monkeypatch.setattr(
        paid.parts.cloud,
        "execute",
        lambda container, command: (
            secret if command[0] == "nvidia-smi" else execute(container, command)
        ),
    )

    paid.run("session", GLM, "--only", "cold-starts")

    run = paid.record("cold-starts")["detail"]["runs"][0]
    assert "gpu: holds a URL" in run["error"], run
    assert "modal.run" not in run["error"]
    facts = run["facts"]
    assert facts["compile_cache"] == "empty"
    assert facts["engine_version"] == "0.36.0"
    assert facts["commit"] == COMMIT
    assert facts["client"]["architecture"]
    assert len(run["points"]) == 7


def test_a_list_of_tokens_that_cannot_be_read_is_a_warning(
    paid: Paid, monkeypatch: pytest.MonkeyPatch
) -> None:
    def unreadable(token_id: str) -> bool:
        raise ConnectionError("someone's workspace")

    monkeypatch.setattr(paid.parts.cloud, "token_allowed", unreadable)

    assert paid.run("session", GLM, "--only", "unauthorised") == 0, paid.printed
    assert "warning: whether the proxy token is allowed" in paid.printed
    assert "workspace" not in paid.printed.split("warning:")[1].split("\n")[0]


def _refusing(status: int) -> httpx.MockTransport:
    answer = {"error": "invalid credentials for proxy authorization"}
    return httpx.MockTransport(lambda request: httpx.Response(status, json=answer))


def test_a_401_to_the_first_request_says_what_to_allow() -> None:
    engine = Engine(
        "http://engine.test", {"Modal-Key": "wk-secret"}, transport=_refusing(401)
    )

    with pytest.raises(ProbeError) as refused:
        engine.stream({}, timeout=5)

    assert "modal workspace proxy-tokens allow <token ID>" in str(refused.value)
    assert "wk-secret" not in str(refused.value)


def test_an_engine_that_refuses_the_token_ends_the_session(
    paid: Paid, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refused(url: str, headers: Mapping[str, str]) -> Engine:
        return Engine(url, {})

    def asks(context: Context, report: Report) -> None:
        context.ready()

    _steps(monkeypatch, Step("first", 1, asks), Step("second", 1, _passes))

    assert paid.run("session", GLM, connect=refused) == 1, paid.printed
    assert paid.statuses() == {"first": "failed", "second": "not run"}
    assert "proxy-tokens allow" in paid.record("first")["error"]


def test_another_app_of_the_name_is_shown_and_left(
    paid: Paid, monkeypatch: pytest.MonkeyPatch
) -> None:
    apps = paid.parts.cloud.apps
    theirs = AppRow("ap-theirs", "avikala-someone-elses", "deployed", "1")
    monkeypatch.setattr(paid.parts.cloud, "apps", lambda: [*apps(), theirs])

    assert paid.run("session", GLM, "--only", "unauthorised") == 0, paid.printed

    assert f"still running: nothing of this session (avikala-{GLM})" in paid.printed
    assert "not this session's" in paid.printed
    assert "avikala-someone-elses (deployed, tasks 1)" in paid.printed
    assert "ap-theirs" not in paid.printed
    summary = json.loads((paid.tmp / "run/summary.json").read_text("utf-8"))
    assert summary["still_running"] == []
    assert len(summary["also_running"]) == 1


def test_the_wait_for_health_gives_each_question_the_time_left(
    paid: Paid, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Without it, the redirects of one question are followed past the deadline."""
    given: list[float | None] = []

    class Recording(Engine):
        def get(self, path: str, *, timeout: float | None = None) -> tuple[int, object]:
            given.append(timeout)
            return 200, {}

    def asks(context: Context, report: Report) -> None:
        context.ready()

    _steps(monkeypatch, Step("first", 1, asks))

    assert paid.run("session", GLM, connect=Recording) == 0, paid.printed
    startup = ENGINES[GLM].container.startup_timeout
    assert startup is not None
    assert len(given) == 1
    assert given[0] is not None
    assert 1 <= given[0] <= startup


def test_the_session_reports_its_app_s_cost(
    paid: Paid, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked: list[str] = []

    def app_cost(app: str, since: datetime, now: datetime) -> Decimal:
        asked.append(app)
        return Decimal("0.3812")

    monkeypatch.setattr(paid.parts.cloud, "app_cost", app_cost)

    assert paid.run("session", GLM, "--only", "unauthorised") == 0, paid.printed

    assert asked == [f"avikala-{GLM}"]
    cost = json.loads((paid.tmp / "run/cost.json").read_text("utf-8"))
    assert cost["app_cost_usd"] == "0.3812"
    assert "modal billing report -r h" in cost["note"]
    assert "the app's in the billing report so far $0.39" in paid.printed
    assert "modal billing report -r h" in paid.printed


@pytest.mark.parametrize("answer", ["no row", "unreadable"])
def test_an_app_s_cost_that_is_not_there_is_not_known(
    paid: Paid, monkeypatch: pytest.MonkeyPatch, answer: str
) -> None:
    def app_cost(app: str, since: datetime, now: datetime) -> Decimal | None:
        if answer == "unreadable":
            raise ConnectionError("someone's workspace")
        return None

    monkeypatch.setattr(paid.parts.cloud, "app_cost", app_cost)

    assert paid.run("session", GLM, "--only", "unauthorised") == 0, paid.printed

    cost = json.loads((paid.tmp / "run/cost.json").read_text("utf-8"))
    assert cost["app_cost_usd"] is None
    assert "the app's in the billing report so far not known" in paid.printed
    assert "workspace" not in paid.printed.split("cost: ")[1].split("\n")[0]


def _nvidia_smi_fails(
    paid: Paid, monkeypatch: pytest.MonkeyPatch, times: int
) -> list[str]:
    execute = paid.parts.cloud.execute
    failed: list[str] = []

    def failing(container_id: str, command: Sequence[str]) -> str:
        if command[0] == "nvidia-smi" and len(failed) < times:
            failed.append(container_id)
            raise CloudError("`modal container exec`: 1")
        return execute(container_id, command)

    monkeypatch.setattr(paid.parts.cloud, "execute", failing)
    return failed


def test_a_gpu_that_is_not_read_at_first_is_asked_again(
    paid: Paid, monkeypatch: pytest.MonkeyPatch
) -> None:
    failed = _nvidia_smi_fails(paid, monkeypatch, times=1)

    assert paid.run("session", GLM, "--only", "cold-starts") == 0, paid.printed

    assert len(failed) == 1
    runs = paid.record("cold-starts")["detail"]["runs"]
    assert [run["gpu_read_in_the_container"] for run in runs] == [True] * 3
    assert all("gpu_not_read_because" not in run for run in runs)


def test_why_a_gpu_was_not_read_is_recorded(
    paid: Paid, monkeypatch: pytest.MonkeyPatch
) -> None:
    failed = _nvidia_smi_fails(paid, monkeypatch, times=99)

    paid.run("session", GLM, "--only", "cold-starts")

    assert len(failed) == 6  # Twice for each of the three.
    runs = paid.record("cold-starts")["detail"]["runs"]
    assert [run["gpu_not_read_because"] for run in runs] == [
        "`modal container exec`: 1"
    ] * 3


def test_the_second_ask_for_the_gpu_keeps_why_the_first_failed(tmp_path: Path) -> None:
    listed = [[RunningContainer("ta-1", "ap-1", f"avikala-{GLM}")], []]

    class Failing:
        def containers(self) -> list[RunningContainer]:
            return listed.pop(0)

        def execute(self, container_id: str, command: Sequence[str]) -> str:
            raise CloudError("`modal container exec`: TimeoutExpired")

    recorder = engine_cold_start.Recorder(
        spec=ENGINES[GLM],
        engine=cast("Engine", None),
        cloud=cast("Cloud", Failing()),
        repository=tmp_path,
        results=tmp_path,
        commit=COMMIT,
        command="just modal-cold-start",
        secrets=Secrets(),
        machine=Machine(tmp_path, "a-machine"),
        sleep=lambda seconds: None,
    )

    _, _, why = recorder._gpu()  # pyright: ignore[reportPrivateUsage]

    assert why == (
        "`modal container exec`: TimeoutExpired; "
        "then no running container of the app was listed"
    )
