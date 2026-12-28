"""The launcher, with a stand-in app (C52)."""

import io
import signal
import subprocess
import sys
import time
import traceback
from collections.abc import Callable, Generator, Sequence
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import cast

import modal
import pytest

from avikala_modal import session as session_module
from avikala_modal.budget import (
    Budget,
    FunctionResources,
    Guard,
    LedgerData,
    RefusedError,
    create_ledger,
    read_ledger,
)
from avikala_modal.session import (
    Admitted,
    AppRow,
    ModalApp,
    NotStoppedError,
    launch,
)

LAUNCHER = Path(__file__).with_name("launcher_process.py")
STUB_CLI = Path(__file__).with_name("app_list_cli.py")
NOW = datetime(2026, 12, 24, 12, 0, tzinfo=UTC)
ENGINE = FunctionResources(
    name="serve", gpu="L4", cpu_limit=4, memory_limit_mib=24_576, max_containers=1
)


class NothingSpent:
    def month_spend(self, ledger: LedgerData, now: datetime) -> Decimal:
        return Decimal(0)


class Time:
    """A wall clock and a monotonic one that only sleeping moves."""

    def __init__(self) -> None:
        self.now = NOW
        self.slept = timedelta()

    def clock(self) -> datetime:
        return self.now

    def monotonic(self) -> float:
        return self.slept.total_seconds()

    def sleep(self, seconds: float) -> None:
        self.now += timedelta(seconds=seconds)
        self.slept += timedelta(seconds=seconds)


class StandInApp:
    name = "engine"

    def __init__(
        self,
        ledger: Path,
        functions: Sequence[FunctionResources] = (ENGINE,),
        *,
        start_failure: Exception | None = None,
        starting_takes: Callable[[], None] | None = None,
    ) -> None:
        self.functions = functions
        self.ledger = ledger
        self.start_failure = start_failure
        self.starting_takes = starting_takes
        self.stopping_takes: Callable[[], None] | None = None
        self.stop_failure: Exception | None = None
        self.admitted: Admitted | None = None
        self.events: list[str] = []
        self.ledger_at_start: LedgerData | None = None

    @contextmanager
    def run(self, session: Admitted) -> Generator[list[str]]:
        self.admitted = session
        self.ledger_at_start = read_ledger(self.ledger)
        if self.start_failure is not None:
            raise self.start_failure
        if self.starting_takes is not None:
            self.starting_takes()
        self.events.append("started")
        try:
            yield ["https://stand-in.modal.run"]
        finally:
            if self.stopping_takes is not None:
                self.stopping_takes()
            self.events.append("stopped")
            if self.stop_failure is not None:
                raise self.stop_failure


@pytest.fixture
def ledger(tmp_path: Path) -> Path:
    path = tmp_path / "ledger.json"
    create_ledger(path)
    return path


def guard(ledger: Path, at: Time) -> Guard:
    return Guard(ledger, NothingSpent(), budget=Budget(Decimal(50)), clock=at.clock)


def test_the_app_runs_until_the_limit_and_is_stopped(ledger: Path) -> None:
    at, app, out = Time(), StandInApp(ledger), io.StringIO()

    ending = launch(
        app, guard(ledger, at), timedelta(minutes=10), sleep=at.sleep, out=out
    )

    assert ending == "limit"
    assert at.slept == timedelta(minutes=10)
    assert app.events == ["started", "stopped"]
    printed = out.getvalue()
    assert "engine" in printed
    assert "https://stand-in.modal.run" in printed
    # 600 x 0.000311912 = 0.1871472, rounded up.
    assert "$0.19" in printed


@pytest.mark.parametrize("done_after", [1, 3])
def test_an_app_whose_work_is_done_is_stopped_at_once(
    ledger: Path, done_after: int
) -> None:
    time_ = Time()
    app = StandInApp(ledger)
    waits: list[float] = []

    def until(seconds: float) -> bool:
        waits.append(seconds)
        time_.sleep(seconds)
        return len(waits) == done_after

    ending = launch(
        app,
        guard(ledger, time_),
        sleep=time_.sleep,
        monotonic=time_.monotonic,
        until=until,
    )

    assert ending == "done"
    assert len(waits) == done_after
    assert app.events == ["started", "stopped"]
    assert read_ledger(ledger).sessions[0].ended == time_.now


def test_the_line_that_starts_a_session_does_not_name_the_home_folder(
    home: Path,
) -> None:
    """The folder holds the user's name, and the line is pasted elsewhere."""
    ledger = home / ".config" / "avikala" / "modal-ledger.json"
    create_ledger(ledger)
    time_, out = Time(), io.StringIO()

    launch(
        StandInApp(ledger),
        guard(ledger, time_),
        sleep=time_.sleep,
        monotonic=time_.monotonic,
        out=out,
    )

    assert "recorded in ~/.config/avikala/modal-ledger.json" in out.getvalue()
    assert str(home) not in out.getvalue()


def test_a_clock_stepped_back_does_not_lengthen_the_session(ledger: Path) -> None:
    at, app = Time(), StandInApp(ledger)

    def sleep(seconds: float) -> None:
        if not at.slept:
            at.now -= timedelta(hours=1)
        at.sleep(seconds)

    ending = launch(
        app,
        guard(ledger, at),
        timedelta(minutes=10),
        sleep=sleep,
        monotonic=at.monotonic,
        out=io.StringIO(),
    )

    assert ending == "limit"
    assert at.slept == timedelta(minutes=10)


def test_a_machine_that_slept_through_the_limit_stops_the_app(ledger: Path) -> None:
    """The monotonic clock may stand still while the machine sleeps."""
    at, app = Time(), StandInApp(ledger)

    def sleep_the_machine(seconds: float) -> None:
        at.sleep(3600)

    ending = launch(
        app,
        guard(ledger, at),
        timedelta(minutes=10),
        sleep=sleep_the_machine,
        monotonic=lambda: 0.0,
        out=io.StringIO(),
    )

    assert ending == "limit"
    assert at.slept == timedelta(hours=1)


def test_the_session_is_in_the_ledger_before_the_app_starts(ledger: Path) -> None:
    at, app = Time(), StandInApp(ledger)

    launch(app, guard(ledger, at), sleep=at.sleep, out=io.StringIO())

    assert app.ledger_at_start is not None
    [at_start] = app.ledger_at_start.sessions
    # The default limit is 30 minutes: 1,800 x 0.000311912.
    assert at_start.limit_seconds == 1800
    assert at_start.ceiling == Decimal("0.5614416")
    assert at_start.ended is None
    [after] = read_ledger(ledger).sessions
    assert after.ended == NOW + timedelta(minutes=30)


def test_an_interrupt_stops_the_app(ledger: Path) -> None:
    at, app, out = Time(), StandInApp(ledger), io.StringIO()

    def interrupted(seconds: float) -> None:
        at.sleep(2)
        raise KeyboardInterrupt

    ending = launch(app, guard(ledger, at), sleep=interrupted, out=out)

    assert ending == "interrupt"
    assert app.events == ["started", "stopped"]
    assert "interrupted" in out.getvalue()
    [session] = read_ledger(ledger).sessions
    assert session.ended == NOW + timedelta(seconds=2)


def test_an_interrupt_while_the_app_starts_ends_the_session(ledger: Path) -> None:
    at = Time()
    app = StandInApp(ledger, start_failure=None)

    def interrupt() -> None:
        raise KeyboardInterrupt

    app.starting_takes = interrupt

    ending = launch(app, guard(ledger, at), sleep=at.sleep, out=io.StringIO())

    assert ending == "interrupt"
    [session] = read_ledger(ledger).sessions
    assert session.ended is not None


STOP_SIGNALS = [
    each for each in signal.Signals if each.name in ("SIGINT", "SIGTERM", "SIGHUP")
]


@pytest.fixture
def handled() -> Generator[list[int]]:
    """Handlers of the test's own for the signals that stop a launch, so that
    one sent by a test never ends the test run. Gives the signals they got."""
    got: list[int] = []

    def handler(number: int, frame: object) -> None:
        got.append(number)

    previous = {each: signal.signal(each, handler) for each in STOP_SIGNALS}
    yield got
    for each, before in previous.items():
        signal.signal(each, before)


def handlers() -> list[object]:
    return [signal.getsignal(each) for each in STOP_SIGNALS]


@pytest.mark.parametrize("sent", STOP_SIGNALS)
def test_a_signal_that_ends_a_process_stops_the_app(
    ledger: Path, handled: list[int], sent: signal.Signals
) -> None:
    at, app, out = Time(), StandInApp(ledger), io.StringIO()
    before = handlers()

    def send(seconds: float) -> None:
        at.sleep(2)
        signal.raise_signal(sent)

    ending = launch(app, guard(ledger, at), sleep=send, out=out)

    assert ending == "interrupt"
    assert app.events == ["started", "stopped"]
    assert handled == []
    assert handlers() == before
    [session] = read_ledger(ledger).sessions
    assert session.ended == NOW + timedelta(seconds=2)


def test_the_handlers_are_restored_after_a_launch_that_fails(
    ledger: Path, handled: list[int]
) -> None:
    at = Time()
    app = StandInApp(ledger, start_failure=RuntimeError("image build failed"))
    before = handlers()

    with pytest.raises(RuntimeError):
        launch(app, guard(ledger, at), sleep=at.sleep, out=io.StringIO())

    assert handlers() == before


def test_a_second_signal_does_not_cut_the_stop_short(
    ledger: Path, handled: list[int]
) -> None:
    """A closed terminal can send SIGHUP twice."""
    at, app = Time(), StandInApp(ledger)
    app.stopping_takes = lambda: signal.raise_signal(signal.SIGTERM)

    def send(seconds: float) -> None:
        at.sleep(seconds)
        signal.raise_signal(signal.SIGTERM)

    ending = launch(app, guard(ledger, at), sleep=send, out=io.StringIO())

    assert ending == "interrupt"
    assert app.events == ["started", "stopped"]


def test_an_ignored_signal_stays_ignored(ledger: Path, handled: list[int]) -> None:
    """As under ``nohup``, which keeps the launcher running to its limit."""
    at, app = Time(), StandInApp(ledger)
    for each in STOP_SIGNALS:
        signal.signal(each, signal.SIG_IGN)

    def send(seconds: float) -> None:
        for each in STOP_SIGNALS:
            signal.raise_signal(each)
        at.sleep(seconds)

    assert launch(app, guard(ledger, at), sleep=send, out=io.StringIO()) == "limit"
    assert handlers() == [signal.SIG_IGN for _ in STOP_SIGNALS]


def test_a_launch_outside_the_main_thread_leaves_the_handlers(
    ledger: Path, handled: list[int]
) -> None:
    """Python sets signal handlers from the main thread only."""
    at, app = Time(), StandInApp(ledger)

    with ThreadPoolExecutor(max_workers=1) as thread:
        ending = thread.submit(
            launch, app, guard(ledger, at), sleep=at.sleep, out=io.StringIO()
        ).result()

    assert ending == "limit"


class GoneTerminal(io.StringIO):
    def write(self, text: str) -> int:
        raise OSError("the terminal is gone")


def test_output_that_cannot_be_written_does_not_stop_the_stop_path(
    ledger: Path, handled: list[int]
) -> None:
    at, app = Time(), StandInApp(ledger)

    def send(seconds: float) -> None:
        at.sleep(seconds)
        signal.raise_signal(signal.SIGTERM)

    ending = launch(app, guard(ledger, at), sleep=send, out=GoneTerminal())

    assert ending == "interrupt"
    assert app.events == ["started", "stopped"]
    [session] = read_ledger(ledger).sessions
    assert session.ended is not None


def test_a_start_longer_than_the_limit_leaves_no_time_to_serve(ledger: Path) -> None:
    at = Time()
    app = StandInApp(ledger, starting_takes=lambda: at.sleep(3600))

    ending = launch(app, guard(ledger, at), sleep=at.sleep, out=io.StringIO())

    assert ending == "limit"
    assert at.slept == timedelta(hours=1)
    assert app.events == ["started", "stopped"]


def test_an_app_that_fails_to_start_is_in_the_ledger(ledger: Path) -> None:
    at = Time()
    app = StandInApp(ledger, start_failure=RuntimeError("image build failed"))

    with pytest.raises(RuntimeError, match="image build failed"):
        launch(app, guard(ledger, at), sleep=at.sleep, out=io.StringIO())

    [session] = read_ledger(ledger).sessions
    assert session.ceiling == Decimal("0.5614416")
    assert session.ended == NOW


def test_an_end_that_cannot_be_recorded_is_said_without_hiding_the_ending(
    ledger: Path,
) -> None:
    at, app, out = Time(), StandInApp(ledger), io.StringIO()

    def spoil(seconds: float) -> None:
        ledger.write_text("spoilt")
        at.sleep(seconds)

    ending = launch(app, guard(ledger, at), sleep=spoil, out=out)

    assert ending == "limit"
    assert app.events == ["started", "stopped"]
    assert "was not recorded: the ledger" in out.getvalue()
    assert "stays open" not in out.getvalue()


def test_a_session_ended_while_its_launcher_ran_is_not_an_error(
    ledger: Path,
) -> None:
    """As ``just modal-spend --end-session`` on a live session would."""
    at, app, out = Time(), StandInApp(ledger), io.StringIO()
    ended_by_hand = guard(ledger, at)

    def end_it(seconds: float) -> None:
        [session] = read_ledger(ledger).sessions
        if session.ended is None:
            ended_by_hand.end(session.id)
        at.sleep(seconds)

    launch(app, guard(ledger, at), sleep=end_it, out=out)

    assert app.events == ["started", "stopped"]
    printed = out.getvalue()
    assert "was already ended in the ledger" in printed
    assert "not recorded" not in printed
    [session] = read_ledger(ledger).sessions
    assert session.ended == NOW


@pytest.mark.parametrize(
    ("functions", "limit", "message"),
    [
        ((ENGINE,), timedelta(minutes=90, seconds=1), "90 minutes"),
        ((ENGINE,), timedelta(0), "session limit"),
        ((replace(ENGINE, scaledown_window=301),), timedelta(minutes=5), "300 s"),
        ((replace(ENGINE, scaledown_window=-1),), timedelta(minutes=5), "300 s"),
        ((replace(ENGINE, cpu_limit=None),), timedelta(minutes=5), "CPU limit"),
    ],
    ids=["limit", "no-limit", "scaledown", "negative-scaledown", "no-cpu-limit"],
)
def test_a_session_that_breaks_a_rule_is_refused_before_anything_starts(
    ledger: Path,
    functions: tuple[FunctionResources, ...],
    limit: timedelta,
    message: str,
) -> None:
    at, app = Time(), StandInApp(ledger, functions)

    with pytest.raises(RefusedError, match=message):
        launch(app, guard(ledger, at), limit, sleep=at.sleep, out=io.StringIO())

    assert app.events == []
    assert app.ledger_at_start is None
    assert read_ledger(ledger).sessions == []


def test_a_function_with_no_ceiling_names_the_figure_that_is_missing(
    ledger: Path,
) -> None:
    at = Time()
    app = StandInApp(ledger, (replace(ENGINE, memory_limit_mib=None),))

    with pytest.raises(RefusedError) as refused:
        launch(app, guard(ledger, at), sleep=at.sleep, out=io.StringIO())

    message = str(refused.value)
    assert "this session's ceiling is missing" in message
    assert "memory limit" in message
    assert "month's spend was not read" in message
    assert "budget $50.00" in message
    assert "reserve $5.00" in message


def test_without_a_budget_that_is_said_before_a_ceiling_that_is_missing(
    ledger: Path,
) -> None:
    at = Time()
    app = StandInApp(ledger, (replace(ENGINE, memory_limit_mib=None),))
    unset = replace(guard(ledger, at), budget=None)

    with pytest.raises(RefusedError, match="AVIKALA_MODAL_BUDGET is not set"):
        launch(app, unset, sleep=at.sleep, out=io.StringIO())

    assert app.events == []


def test_the_longest_limit_and_scaledown_window_are_allowed(ledger: Path) -> None:
    at = Time()
    app = StandInApp(ledger, (replace(ENGINE, scaledown_window=300),))

    launch(
        app, guard(ledger, at), timedelta(minutes=90), sleep=at.sleep, out=io.StringIO()
    )

    assert app.events == ["started", "stopped"]


def test_no_launch_creates_a_ledger(tmp_path: Path) -> None:
    at, path = Time(), tmp_path / "config" / "ledger.json"
    app = StandInApp(path)

    with pytest.raises(RefusedError, match="--create-ledger"):
        launch(app, guard(path, at), sleep=at.sleep, out=io.StringIO())

    assert app.events == []
    assert not path.parent.exists()


def test_a_real_limit_stops_the_app(ledger: Path) -> None:
    app = StandInApp(ledger)
    began = time.monotonic()

    launch(
        app,
        Guard(ledger, NothingSpent(), budget=Budget(Decimal(50))),
        timedelta(seconds=0.5),
        out=io.StringIO(),
    )

    assert 0.4 < time.monotonic() - began < 30
    assert app.events == ["started", "stopped"]


class Launchers:
    """Launchers in processes of their own, on one ledger."""

    def __init__(self, ledger: Path, markers: Path) -> None:
        self.ledger = ledger
        self.markers = markers
        markers.mkdir()
        self.processes: list[subprocess.Popen[str]] = []

    def start(
        self, name: str, *, limit: float, budget: str, hold: bool = False
    ) -> subprocess.Popen[str]:
        arguments = [str(self.ledger), str(self.markers), name, str(limit), budget]
        process = subprocess.Popen(  # noqa: S603 - this interpreter, on our script
            [sys.executable, str(LAUNCHER), *arguments, *(["hold"] if hold else [])],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            encoding="utf-8",
        )
        self.processes.append(process)
        return process

    def wait_for(self, marker: str) -> None:
        deadline = time.monotonic() + 60
        while not (self.markers / marker).exists():
            exited = [p for p in self.processes if p.poll() not in (None, 0)]
            assert not exited, exited[0].communicate()[0]
            assert time.monotonic() < deadline, f"no {marker}"
            time.sleep(0.01)


@pytest.fixture
def launchers(ledger: Path, tmp_path: Path) -> Generator[Launchers]:
    launchers = Launchers(ledger, tmp_path / "markers")
    yield launchers
    for process in launchers.processes:
        process.kill()
        process.communicate()


def test_a_killed_launcher_is_in_the_ledger(launchers: Launchers) -> None:
    process = launchers.start("a", limit=1800, budget="50")
    launchers.wait_for("started-a")

    process.kill()
    process.communicate(timeout=60)

    assert not (launchers.markers / "stopped-a").exists()
    [session] = read_ledger(launchers.ledger).sessions
    assert session.ceiling == Decimal("0.5614416")
    assert session.ended is None


@pytest.mark.skipif(sys.platform == "win32", reason="no signals to a process")
@pytest.mark.parametrize("name", ["SIGINT", "SIGTERM", "SIGHUP"])
def test_ctrl_c_stops_a_running_launcher(launchers: Launchers, name: str) -> None:
    """And so do ``kill`` and a closed terminal."""
    process = launchers.start("a", limit=1800, budget="50")
    launchers.wait_for("started-a")
    # The URL is printed once the app is up, which is after the marker.
    assert process.stdout is not None
    while "stand-in.modal.run" not in (line := process.stdout.readline()):
        assert line, "the launcher ended before it printed its URL"

    process.send_signal(signal.Signals[name])
    output, _ = process.communicate(timeout=60)

    assert process.returncode == 0, output
    assert "interrupted" in output
    assert (launchers.markers / "stopped-a").exists()
    [session] = read_ledger(launchers.ledger).sessions
    assert session.ended is not None


def test_of_two_launches_that_pass_the_budget_together_one_starts(
    launchers: Launchers,
) -> None:
    # Each session's ceiling is $0.000624, so $0.001 holds one and not two.
    first = launchers.start("a", limit=2, budget="0.001", hold=True)
    launchers.wait_for("reading-a")
    second = launchers.start("b", limit=2, budget="0.001", hold=True)
    launchers.wait_for("asking-b")
    # Time for the second to reach the lock, which the first holds. Without the
    # lock it would read the spend too, and both would start.
    time.sleep(1)
    assert not (launchers.markers / "reading-b").exists()

    (launchers.markers / "go").touch()
    first_output, _ = first.communicate(timeout=60)
    second_output, _ = second.communicate(timeout=60)

    assert first.returncode == 0, first_output
    assert second.returncode == 1, second_output
    assert "would pass the budget" in second_output
    assert (launchers.markers / "started-a").exists()
    assert not (launchers.markers / "started-b").exists()
    assert len(read_ledger(launchers.ledger).sessions) == 1


def serve() -> None:
    """A function for the apps below. It is never run."""


def modal_app(name: str = "avikala-test") -> tuple[modal.App, object]:
    """An app built locally: nothing is sent to Modal until it runs."""
    app = modal.App(name)
    function = cast("object", app.function(serialized=True, name="serve")(serve))
    return app, function


def test_a_modal_app_names_every_function_it_has() -> None:
    app, _ = modal_app()

    ModalApp(app, [ENGINE])

    for functions in ([], [replace(ENGINE, name="other")], [ENGINE, ENGINE]):
        with pytest.raises(RefusedError, match="serve"):
            ModalApp(app, functions)


def test_a_modal_app_with_a_class_is_refused() -> None:
    app = modal.App("avikala-test")

    @app.cls(serialized=True)
    class Served:
        @modal.method()
        def run(self) -> None: ...

    with pytest.raises(RefusedError, match="class"):
        ModalApp(app, [ENGINE])


APP_ID = "ap-StandInAppStandInApp01"
STOP = f"uv run modal app stop {APP_ID}"


class EngineRun:
    """An engine's app as ``ModalApp`` runs it: a real ``modal.App`` whose run,
    app list and stop by ID stand in for Modal's."""

    def __init__(
        self,
        monkeypatch: pytest.MonkeyPatch,
        name: str = "avikala-test",
        app_id: str = APP_ID,
    ) -> None:
        self.app, function = modal_app(name)
        self.waiting: Callable[[], None] = lambda: None
        self.running = False
        self.events: list[str] = []
        self.entering: Callable[[], None] = lambda: None
        self.leaving: Callable[[], None] = lambda: None
        self.stop_failure: Exception | None = None
        self.list_failure: Exception | None = None
        self.listed: list[AppRow] | None = None

        def its_id(app: modal.App) -> str:
            return app_id

        @contextmanager
        def run() -> Generator[modal.App]:
            self.events.append("entering")
            self.running = True
            try:
                self.entering()
            except BaseException:
                # As the client does: it disconnects an app whose start failed or
                # was cancelled, which stops an ephemeral one.
                self.running = False
                raise
            yield self.app
            self.leaving()
            self.running = False
            self.events.append("left")

        # The client's ID is a property that only a run sets.
        monkeypatch.setattr(modal.App, "app_id", property(its_id))
        monkeypatch.setattr(self.app, "run", run)
        monkeypatch.setattr(function, "get_web_url", lambda: "https://served.modal.run")

    def stop(self, app_id: str) -> None:
        assert app_id == APP_ID
        self.events.append("stop by ID")
        if self.stop_failure is not None:
            raise self.stop_failure
        self.running = False

    def rows(self) -> list[AppRow]:
        self.events.append("list")
        if self.list_failure is not None:
            raise self.list_failure
        if self.listed is not None:
            return self.listed
        state = "ephemeral" if self.running else "stopped"
        return [AppRow(APP_ID, "avikala-test", state, "0")]

    def launch(
        self, ledger: Path, at: Time, out: io.StringIO, *, default_list: bool = False
    ) -> str:
        def sleep(seconds: float) -> None:
            self.waiting()
            at.sleep(seconds)

        app = (
            ModalApp(self.app, [ENGINE], stop=self.stop, sleep=sleep)
            if default_list
            else ModalApp(
                self.app, [ENGINE], listing=self.rows, stop=self.stop, sleep=sleep
            )
        )
        try:
            return launch(
                app, guard(ledger, at), timedelta(minutes=10), sleep=at.sleep, out=out
            )
        # Which would otherwise end the whole test run.
        except KeyboardInterrupt:
            pytest.fail("a Ctrl-C was let through the launcher")


def raising(error: BaseException) -> Callable[[], None]:
    def fail() -> None:
        raise error

    return fail


def ctrl_c() -> None:
    signal.raise_signal(signal.SIGINT)


def assert_left_open(ledger: Path, out: io.StringIO, stop: str = STOP) -> None:
    [session] = read_ledger(ledger).sessions
    assert session.ended is None
    printed = out.getvalue()
    assert stop in printed
    assert "uv run modal app list" in printed
    assert f"just modal-spend --end-session {session.id}" in printed


def test_a_modal_app_runs_ephemerally_gives_its_urls_and_is_recorded_ended(
    ledger: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    engine, at, out = EngineRun(monkeypatch), Time(), io.StringIO()

    assert engine.launch(ledger, at, out) == "limit"

    assert engine.events == ["entering", "left", "list"]
    assert "avikala-test" in out.getvalue()
    assert "https://served.modal.run" in out.getvalue()
    [session] = read_ledger(ledger).sessions
    assert session.ended is not None


def test_an_engine_app_that_cannot_be_stopped_stays_open(
    ledger: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    engine, at, out = EngineRun(monkeypatch), Time(), io.StringIO()
    engine.leaving = raising(ConnectionError("lost"))
    engine.stop_failure = ConnectionError("lost")

    with pytest.raises(NotStoppedError, match=APP_ID):
        engine.launch(ledger, at, out)

    assert engine.events.count("stop by ID") == 4
    assert_left_open(ledger, out)


def test_an_engine_app_whose_exit_fails_and_is_then_stopped_is_ended(
    ledger: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    engine, at, out = EngineRun(monkeypatch), Time(), io.StringIO()
    engine.leaving = raising(ConnectionError("lost"))

    assert engine.launch(ledger, at, out) == "limit"

    assert "stop by ID" in engine.events
    [session] = read_ledger(ledger).sessions
    assert session.ended is not None


def test_an_engine_app_is_stopped_by_its_id_with_modal_s_own_stop(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An app built as a command would build it, with no stop given."""
    stopped: list[str] = []

    class Found:
        def __init__(self, app_id: str) -> None:
            self.app_id = app_id

        def stop(self) -> None:
            stopped.append(self.app_id)

    monkeypatch.setattr(modal.App, "lookup", Found)
    engine, at = EngineRun(monkeypatch), Time()
    engine.leaving = raising(ConnectionError("lost"))
    app = ModalApp(engine.app, [ENGINE], listing=lambda: [], sleep=at.sleep)
    session = Admitted(
        "one", at.clock(), say=lambda line: None, hold_interrupts=lambda: None
    )

    with app.run(session):
        pass

    assert stopped == [APP_ID]


def answers(engine: EngineRun, *rows: AppRow) -> None:
    """Each read of the app list gives the next of ``rows``, the last from then
    on."""
    remaining = list(rows)

    def listing() -> list[AppRow]:
        return [remaining.pop(0) if len(remaining) > 1 else remaining[0]]

    engine.rows = listing


def listed(state: str, tasks: str) -> AppRow:
    return AppRow(APP_ID, "avikala-test", state, tasks)


def test_an_app_not_yet_listed_as_stopped_is_not_said_to_be_a_failure(
    ledger: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    engine, at, out = EngineRun(monkeypatch), Time(), io.StringIO()
    answers(engine, listed("stopping...", "1"), listed("stopped", "0"))

    engine.launch(ledger, at, out)

    printed = out.getvalue()
    assert "the app list still shows it running: look 1 of 4" in printed
    assert "failed" not in printed
    assert "Error" not in printed
    assert read_ledger(ledger).sessions[0].ended is not None


def test_a_stopped_app_with_a_task_is_looked_at_until_it_has_none(
    ledger: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    engine, at, out = EngineRun(monkeypatch), Time(), io.StringIO()
    answers(engine, listed("stopped", "1"), listed("stopped", "0"))

    engine.launch(ledger, at, out)

    printed = out.getvalue()
    assert "a container of a stopped app is still ending: look 1 of 4" in printed
    assert "avikala-test stopped, tasks 0" in printed
    assert "stopped, tasks 1" not in printed
    assert "failed" not in printed
    assert read_ledger(ledger).sessions[0].ended is not None


def test_a_container_that_goes_on_ending_is_said_and_the_session_ended(
    ledger: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A stopped app starts nothing more, and its session's ceiling counts for a
    day after it ended."""
    engine, at, out = EngineRun(monkeypatch), Time(), io.StringIO()
    answers(engine, listed("stopped", "1"))

    engine.launch(ledger, at, out)

    printed = out.getvalue()
    assert "look 4 of 4" in printed
    assert "a container was still ending at the last look" in printed
    assert "avikala-test stopped, tasks 1" in printed
    assert read_ledger(ledger).sessions[0].ended is not None


def test_a_list_that_cannot_be_read_again_leaves_a_stopped_app_ended(
    ledger: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The list that was read showed the app stopped."""
    engine, at, out = EngineRun(monkeypatch), Time(), io.StringIO()
    reads: list[AppRow] = []

    def listing() -> list[AppRow]:
        if reads:
            raise ConnectionError("lost")
        reads.append(listed("stopped", "1"))
        return reads

    engine.rows = listing

    engine.launch(ledger, at, out)

    assert "(ConnectionError), attempt 2 of 4" in out.getvalue()
    assert read_ledger(ledger).sessions[0].ended is not None


@pytest.mark.parametrize("state", ["ephemeral", "stopping...", "disabled"])
def test_an_engine_app_the_list_does_not_show_stopped_stays_open(
    ledger: Path, monkeypatch: pytest.MonkeyPatch, state: str
) -> None:
    engine, at, out = EngineRun(monkeypatch), Time(), io.StringIO()
    engine.listed = [AppRow(APP_ID, "avikala-test", state, "1")]

    with pytest.raises(NotStoppedError):
        engine.launch(ledger, at, out)

    assert_left_open(ledger, out)


@pytest.mark.parametrize(
    "row",
    [
        AppRow("ap-another", "avikala-test", "ephemeral", "1"),
        AppRow("ap-another", "avikala-other", "ephemeral", "1"),
    ],
    ids=["another session's", "another app's"],
)
def test_an_app_that_is_not_this_session_s_does_not_keep_it_open(
    ledger: Path, monkeypatch: pytest.MonkeyPatch, row: AppRow
) -> None:
    engine, at = EngineRun(monkeypatch), Time()
    engine.listed = [row]

    assert engine.launch(ledger, at, io.StringIO()) == "limit"


def test_an_engine_session_whose_app_list_cannot_be_read_stays_open(
    ledger: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    engine, at, out = EngineRun(monkeypatch), Time(), io.StringIO()
    engine.list_failure = ConnectionError("lost")

    with pytest.raises(NotStoppedError):
        engine.launch(ledger, at, out)

    assert_left_open(ledger, out)


def test_an_error_while_an_engine_starts_is_recorded_as_ended(
    ledger: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    engine, at, out = EngineRun(monkeypatch), Time(), io.StringIO()
    engine.entering = raising(RuntimeError("image build failed"))

    with pytest.raises(RuntimeError, match="image build failed"):
        engine.launch(ledger, at, out)

    [session] = read_ledger(ledger).sessions
    assert session.ended == NOW
    assert "did not start" in out.getvalue()


@pytest.mark.parametrize("state", ["ephemeral", "initializing...", "stopping..."])
@pytest.mark.parametrize(
    "starting", [raising(RuntimeError("lost")), ctrl_c], ids=["error", "interrupt"]
)
def test_a_start_that_leaves_an_app_listed_stays_open(
    ledger: Path,
    monkeypatch: pytest.MonkeyPatch,
    starting: Callable[[], None],
    state: str,
) -> None:
    engine, at, out = EngineRun(monkeypatch), Time(), io.StringIO()
    engine.entering = starting
    # Its ID is not known, so any such app of the name may be it.
    engine.listed = [AppRow("ap-unknown", "avikala-test", state, "1")]

    with pytest.raises(NotStoppedError):
        engine.launch(ledger, at, out)

    assert_left_open(ledger, out, "uv run modal app stop <the ID in the app list>")


def test_another_app_s_row_does_not_keep_a_failed_start_open(
    ledger: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """With the ID not known, the app's name is what is left to go by."""
    engine, at = EngineRun(monkeypatch), Time()
    engine.entering = raising(RuntimeError("image build failed"))
    engine.listed = [AppRow("ap-unknown", "avikala-other", "ephemeral", "1")]

    with pytest.raises(RuntimeError, match="image build failed"):
        engine.launch(ledger, at, io.StringIO())

    [session] = read_ledger(ledger).sessions
    assert session.ended == NOW


def once(action: Callable[[], None]) -> Callable[[], None]:
    """``action``, the first time it is asked for alone."""
    done: list[bool] = []

    def act() -> None:
        if not done:
            done.append(True)
            action()

    return act


def test_a_ctrl_c_after_a_failed_start_does_not_record_a_listed_app_as_ended(
    ledger: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An error is no signal, so nothing before the reading of the list has held
    the signals."""
    engine, at, out = EngineRun(monkeypatch), Time(), io.StringIO()
    engine.entering = raising(RuntimeError("image build failed"))
    engine.listed = [AppRow("ap-unknown", "avikala-test", "ephemeral", "1")]
    engine.waiting = once(ctrl_c)

    with pytest.raises(NotStoppedError):
        engine.launch(ledger, at, out)

    assert_left_open(ledger, out, "uv run modal app stop <the ID in the app list>")


def test_a_ctrl_c_after_a_failed_start_does_not_cut_the_confirmation_short(
    ledger: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    engine, at = EngineRun(monkeypatch), Time()
    engine.entering = raising(RuntimeError("image build failed"))
    engine.listed = [AppRow("ap-unknown", "avikala-test", "stopping...", "1")]

    def interrupted() -> None:
        # The app has stopped by the next read of the list.
        engine.listed = None
        ctrl_c()

    engine.waiting = once(interrupted)

    with pytest.raises(RuntimeError, match="image build failed"):
        engine.launch(ledger, at, io.StringIO())

    [session] = read_ledger(ledger).sessions
    assert session.ended is not None


class Cut(BaseException):
    """What is no ``Exception``, and so is not tried again."""


def test_a_confirmation_that_is_cut_short_stays_open(
    ledger: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    engine, at, out = EngineRun(monkeypatch), Time(), io.StringIO()

    def cut() -> list[AppRow]:
        raise Cut

    engine.rows = cut

    with pytest.raises(NotStoppedError):
        engine.launch(ledger, at, out)

    assert_left_open(ledger, out)


def test_an_engine_app_is_confirmed_from_modal_s_own_app_list(
    ledger: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An app built as a command would build it, with no list given: Modal's
    command line is read, here the pinned client's with its connection
    replaced."""
    monkeypatch.setattr(session_module, "MODAL_CLI", (sys.executable, str(STUB_CLI)))
    engine = EngineRun(monkeypatch, "avikala-sglang-glm-ocr", "ap-running")
    at, out = Time(), io.StringIO()

    with pytest.raises(NotStoppedError):
        engine.launch(ledger, at, out, default_list=True)

    assert "ap-running avikala-sglang-glm-ocr ephemeral" in out.getvalue()


@pytest.mark.parametrize("name", ["weights-download", None], ids=["other", "none"])
def test_an_app_whose_end_could_not_be_confirmed_is_refused(name: str | None) -> None:
    """The app list is read for this project's names alone, so another app would
    always be taken for stopped."""
    app = modal.App(name)
    app.function(serialized=True, name="serve")(serve)

    with pytest.raises(RefusedError, match="avikala-"):
        ModalApp(app, [ENGINE])


def test_what_modal_said_is_not_chained_to_the_error(
    ledger: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A command that lets the error through must not print it."""
    engine, at = EngineRun(monkeypatch), Time()
    engine.entering = raising(RuntimeError("someone's workspace"))
    engine.listed = [AppRow("ap-unknown", "avikala-test", "ephemeral", "1")]

    with pytest.raises(NotStoppedError) as stopped:
        engine.launch(ledger, at, io.StringIO())

    printed = "".join(traceback.format_exception(stopped.value))
    assert "someone" not in printed


def test_an_interrupt_while_an_engine_starts_is_recorded_as_ended(
    ledger: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    engine, at = EngineRun(monkeypatch), Time()
    engine.entering = ctrl_c

    assert engine.launch(ledger, at, io.StringIO()) == "interrupt"

    [session] = read_ledger(ledger).sessions
    assert session.ended == NOW


@pytest.mark.parametrize("stuck", [False, True], ids=["stops", "cannot be stopped"])
def test_an_interrupt_while_an_engine_stops_does_not_cut_the_stop_short(
    ledger: Path, monkeypatch: pytest.MonkeyPatch, stuck: bool
) -> None:
    engine, at, out = EngineRun(monkeypatch), Time(), io.StringIO()

    def interrupted() -> None:
        ctrl_c()
        if stuck:
            raise ConnectionError("lost")

    engine.leaving = interrupted
    if stuck:
        engine.stop_failure = ConnectionError("lost")
        with pytest.raises(NotStoppedError):
            engine.launch(ledger, at, out)
        assert_left_open(ledger, out)
    else:
        assert engine.launch(ledger, at, out) == "limit"
        assert "left" in engine.events
        [session] = read_ledger(ledger).sessions
        assert session.ended is not None


def test_a_launcher_whose_engine_cannot_be_stopped_exits_non_zero(
    ledger: Path, tmp_path: Path
) -> None:
    """In a process of its own, as a command is."""
    done = subprocess.run(  # noqa: S603 - this interpreter, on our script
        [
            sys.executable,
            str(LAUNCHER),
            str(ledger),
            str(tmp_path),
            "stuck",
            "0.5",
            "50",
        ],
        capture_output=True,
        encoding="utf-8",
        timeout=60,
    )

    assert done.returncode != 0
    [session] = read_ledger(ledger).sessions
    assert session.ended is None
    assert STOP in done.stdout
    assert f"just modal-spend --end-session {session.id}" in done.stdout


@pytest.mark.parametrize("added", ["function", "class"])
def test_what_is_added_after_a_modal_app_is_checked_is_not_started(
    ledger: Path, monkeypatch: pytest.MonkeyPatch, added: str
) -> None:
    app, _ = modal_app()
    started: list[str] = []

    @contextmanager
    def run() -> Generator[modal.App]:
        started.append("started")
        yield app

    monkeypatch.setattr(app, "run", run)
    checked = ModalApp(app, [ENGINE])
    if added == "function":
        app.function(serialized=True, name="extra", gpu="A100")(serve)
    else:

        @app.cls(serialized=True)
        class Extra:
            @modal.method()
            def run(self) -> None: ...

    at = Time()

    with pytest.raises(RefusedError, match="xtra"):
        launch(checked, guard(ledger, at), sleep=at.sleep, out=io.StringIO())

    assert started == []
    [session] = read_ledger(ledger).sessions
    assert session.ended == NOW


def test_the_app_is_told_its_session_and_when_it_ends(ledger: Path) -> None:
    at, app = Time(), StandInApp(ledger)

    launch(
        app,
        guard(ledger, at),
        timedelta(minutes=10),
        sleep=at.sleep,
        out=io.StringIO(),
    )

    [session] = read_ledger(ledger).sessions
    assert app.admitted is not None
    assert app.admitted.id == session.id
    assert app.admitted.deadline == NOW + timedelta(minutes=10)


@pytest.mark.parametrize("stop", [signal.SIGINT, *STOP_SIGNALS[1:]])
def test_a_signal_while_the_limit_stops_the_app_is_dropped(
    ledger: Path, handled: list[int], stop: signal.Signals
) -> None:
    """The stop that the limit began is not cut short."""
    at, app = Time(), StandInApp(ledger)
    app.stopping_takes = lambda: signal.raise_signal(stop)

    assert launch(app, guard(ledger, at), sleep=at.sleep, out=io.StringIO()) == "limit"

    assert app.events == ["started", "stopped"]
    assert handled == []


def test_an_app_that_could_not_be_stopped_stays_open_in_the_ledger(
    ledger: Path,
) -> None:
    at, app, out = Time(), StandInApp(ledger), io.StringIO()
    app.stop_failure = NotStoppedError("the app may still be running")

    with pytest.raises(NotStoppedError, match="may still be running"):
        launch(app, guard(ledger, at), sleep=at.sleep, out=out)

    [session] = read_ledger(ledger).sessions
    assert session.ended is None
    assert f"--end-session {session.id}" in out.getvalue()


def test_a_first_ctrl_c_as_the_end_is_recorded_is_dropped(ledger: Path) -> None:
    """As after an app that failed to start, where no signal came before."""
    at = Time()
    app = StandInApp(ledger, start_failure=RuntimeError("image build failed"))
    interrupting: list[bool] = []

    def clock() -> datetime:
        if app.ledger_at_start is not None:
            interrupting.append(True)
            signal.raise_signal(signal.SIGINT)
        return at.clock()

    try:
        with pytest.raises(RuntimeError):
            launch(
                app,
                Guard(ledger, NothingSpent(), budget=Budget(Decimal(50)), clock=clock),
                sleep=at.sleep,
                out=io.StringIO(),
            )
    # Which would otherwise end the whole test run.
    except KeyboardInterrupt:
        pytest.fail("a Ctrl-C cut the ledger's write short")

    assert interrupting
    [session] = read_ledger(ledger).sessions
    assert session.ended == NOW
