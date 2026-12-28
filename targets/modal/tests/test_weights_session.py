"""``just modal-weights``: one session that runs the download and stops, with a
stand-in for the app and its call. Nothing contacts Modal."""

import io
import subprocess
import sys
from collections.abc import Callable, Generator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest

from rates_support import rates
from slm_ocr_modal import weights_session
from slm_ocr_modal.budget import (
    BUDGET_VARIABLE,
    PRICES,
    CostSummary,
    Session,
    create_ledger,
    read_ledger,
    weights_resources,
)
from slm_ocr_modal.session import Admitted, ModalApp, NotStoppedError
from slm_ocr_modal.weights import WeightsError

NOW = datetime(2027, 1, 5, 12, 0, tzinfo=UTC)
REPORT = ["org/model at abc", "org/model config.json: 2 bytes, downloaded"]


@dataclass
class Summary:
    metered_cost: Decimal = Decimal(0)
    billed_cost: Decimal = Decimal(0)


class Time:
    """A wall clock and a monotonic one that only waiting moves."""

    def __init__(self) -> None:
        self.waited = timedelta()

    def clock(self) -> datetime:
        return NOW + self.waited

    def monotonic(self) -> float:
        return self.waited.total_seconds()

    def wait(self, seconds: float) -> None:
        self.waited += timedelta(seconds=seconds)


@dataclass
class Call:
    """A spawned call whose result arrives after ``polls`` waits."""

    time: Time
    polls: int = 2
    failure: BaseException | None = None
    timeouts: list[float] = field(default_factory=list[float])

    def get(self, timeout: float | None = None) -> list[str]:
        assert timeout is not None
        self.timeouts.append(timeout)
        if len(self.timeouts) <= self.polls:
            self.time.wait(timeout)
            raise TimeoutError
        if self.failure is not None:
            raise self.failure
        return REPORT


class StandInApp:
    name = "slm-ocr-weights"

    def __init__(self, *, not_stopped: bool = False) -> None:
        self.functions = (weights_resources(),)
        self.events: list[str] = []
        self._not_stopped = not_stopped

    @contextmanager
    def run(self, session: Admitted) -> Generator[Sequence[str]]:
        self.events.append("started")
        try:
            yield []
        finally:
            self.events.append("stopped")
            if self._not_stopped:
                raise NotStoppedError("it may still be running")


class Command:
    """A run of the command, with everything it asks of Modal stood in for."""

    def __init__(self, ledger: Path) -> None:
        self.ledger = ledger
        self.time = Time()
        self.app = StandInApp()
        self.call = Call(self.time)
        self.spawned = 0
        self.built = 0
        self.environment = {BUDGET_VARIABLE: "30"}
        self.summary: Callable[[datetime], CostSummary] = lambda cycle: Summary()
        self.out = io.StringIO()

    def spawn(self) -> Call:
        assert self.app.events == ["started"]
        self.spawned += 1
        return self.call

    def build(self) -> tuple[StandInApp, Callable[[], Call]]:
        self.built += 1
        return self.app, self.spawn

    def __call__(self, *arguments: str) -> int:
        return weights_session.main(
            arguments,
            self.environment,
            self.out,
            build=self.build,
            ledger=self.ledger,
            summary=self.summary,
            rates=rates,
            clock=self.time.clock,
            sleep=self.time.wait,
            monotonic=self.time.monotonic,
        )

    @property
    def printed(self) -> str:
        return self.out.getvalue()

    def session(self) -> Session:
        [session] = read_ledger(self.ledger).sessions
        return session

    def assert_nothing_started(self) -> None:
        assert self.built == 0
        assert self.app.events == []
        if self.ledger.is_file():
            assert read_ledger(self.ledger).sessions == []


@pytest.fixture
def command(tmp_path: Path) -> Command:
    ledger = tmp_path / "ledger.json"
    create_ledger(ledger)
    return Command(ledger)


def test_it_runs_the_download_once_and_stops_as_soon_as_it_is_done(
    command: Command,
) -> None:
    assert command() == 0, command.printed

    assert command.spawned == 1
    assert command.app.events == ["started", "stopped"]
    for line in REPORT:
        assert line in command.printed
    # Two waits, then the result: nowhere near the limit.
    assert command.time.waited == timedelta(seconds=10)
    session = command.session()
    assert session.app == "slm-ocr-weights"
    assert session.limit_seconds == 900
    assert session.ceiling == 900 * (2 * PRICES.cpu_core + 8 * PRICES.memory_gib)
    assert session.ended == NOW + timedelta(seconds=10)
    assert "ceiling $0.04" in command.printed


def test_at_the_session_limit_it_is_stopped_and_fails(command: Command) -> None:
    command.call.polls = 1000

    assert command() == 1

    assert command.time.waited == timedelta(minutes=15)
    assert command.app.events == ["started", "stopped"]
    assert "did not finish" in command.printed
    assert command.session().ended is not None


def test_a_file_that_is_refused_is_said(command: Command) -> None:
    command.call.failure = WeightsError("config.json of org/model came as 3 bytes")

    assert command() == 1

    assert "config.json of org/model came as 3 bytes" in command.printed
    assert command.session().ended is not None


def test_what_modal_answered_is_not_repeated(command: Command) -> None:
    command.call.failure = RuntimeError("https://someone--app.modal.run refused")

    assert command() == 1

    assert "someone" not in command.printed
    assert "the session failed: RuntimeError" in command.printed
    assert command.session().ended is not None


def test_an_interrupt_stops_the_app(command: Command) -> None:
    command.call.failure = KeyboardInterrupt()

    assert command() == 1

    assert command.app.events == ["started", "stopped"]
    assert command.session().ended is not None


def test_an_interrupt_before_the_session_starts_is_said(command: Command) -> None:
    def build() -> tuple[StandInApp, Callable[[], Call]]:
        raise KeyboardInterrupt

    command.build = build

    assert command() == 1

    assert "interrupted" in command.printed
    assert read_ledger(command.ledger).sessions == []


def test_the_command_runs_as_the_recipe_runs_it() -> None:
    """Its help, so that nothing is built or asked of Modal."""
    done = subprocess.run(
        [sys.executable, "-m", "slm_ocr_modal.weights_session", "--help"],
        capture_output=True,
        encoding="utf-8",
        check=False,
    )

    assert done.returncode == 0, done.stderr
    assert "just modal-weights" in done.stdout


def test_an_app_that_may_still_run_stays_open(command: Command) -> None:
    command.app = StandInApp(not_stopped=True)

    assert command() == 1

    assert command.session().ended is None


@pytest.mark.parametrize("budget", ["", "5"], ids=["not-set", "too-small"])
def test_the_guard_refuses_before_anything_starts(
    command: Command, budget: str
) -> None:
    command.environment = {BUDGET_VARIABLE: budget}

    assert command() == 1

    assert command.app.events == []
    assert read_ledger(command.ledger).sessions == []
    assert "refused" in command.printed


def test_a_token_over_a_named_profile_is_refused_before_anything_is_built(
    command: Command,
) -> None:
    command.environment |= {"MODAL_PROFILE": "other", "MODAL_TOKEN_SECRET": "s3cret"}

    assert command() == 1

    command.assert_nothing_started()
    assert "MODAL_TOKEN_SECRET is set" in command.printed
    assert "s3cret" not in command.printed


def test_a_missing_ledger_is_refused_before_anything_is_built(tmp_path: Path) -> None:
    command = Command(tmp_path / "none.json")

    assert command() == 1

    command.assert_nothing_started()
    assert "--create-ledger" in command.printed
    assert not command.ledger.exists()


def test_a_wrong_setting_is_a_usage_error(command: Command) -> None:
    command.environment = {BUDGET_VARIABLE: "thirty"}

    assert command() == 2

    command.assert_nothing_started()


def test_it_takes_no_arguments(command: Command) -> None:
    with pytest.raises(SystemExit) as stopped:
        command("--limit", "60")

    assert stopped.value.code == 2
    command.assert_nothing_started()


@pytest.mark.parametrize(
    ("profile", "said"),
    [(None, "the active profile"), ("private-name", "the one MODAL_PROFILE names")],
    ids=["active", "named"],
)
def test_it_says_which_modal_profile_it_uses_without_its_name(
    command: Command, profile: str | None, said: str
) -> None:
    if profile is not None:
        command.environment["MODAL_PROFILE"] = profile

    assert command() == 0

    assert said in command.printed
    assert "private-name" not in command.printed


def test_the_app_it_builds_by_default_is_priced_whole(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Building it sets the image builder's version for the whole process.
    monkeypatch.setenv("MODAL_IMAGE_BUILDER_VERSION", "2024.10")

    app, spawn = weights_session.weights_download()

    assert isinstance(app, ModalApp)
    assert app.name == "slm-ocr-weights"
    assert [function.name for function in app.functions] == ["download"]
    assert callable(spawn)


def test_modal_s_client_raises_the_built_in_timeout_while_a_call_runs() -> None:
    """What the command waits on, read from the pinned client: a version that
    changed it would be taken for a failure, or a failure for a wait."""
    code = """
import asyncio

import modal
from modal._functions import _Invocation
from modal_proto import api_pb2


async def no_output_yet(self, index=0, timeout=None, clear_on_success=False):
    return api_pb2.FunctionGetOutputsResponse(num_unfinished_inputs=1)


_Invocation.pop_function_call_outputs = no_output_yet
try:
    asyncio.run(_Invocation(None, "fc-1", None).poll_function(timeout=0))
except TimeoutError as error:
    assert type(error) is TimeoutError
else:
    raise AssertionError("no error")
# A function that ran past its own timeout is a failure, not a wait.
assert not issubclass(modal.exception.FunctionTimeoutError, TimeoutError)
"""

    done = subprocess.run(  # noqa: S603 - this interpreter, on the code above
        [sys.executable, "-c", code], capture_output=True, text=True, check=False
    )

    assert done.returncode == 0, done.stderr
