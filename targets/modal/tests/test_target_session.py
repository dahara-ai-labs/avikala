"""Sessions for the Modal target (C174, C181), with a stand-in app and a stand-in
for Modal's Dicts, app lookup and app list. Nothing here contacts Modal."""

import io
import signal
import subprocess
from collections import defaultdict
from collections.abc import Callable, Generator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from shutil import which
from types import ModuleType
from typing import NamedTuple

import pytest

import avikala
import avikala_modal
import avikala_worker
from app_support import files
from avikala_modal import target_session
from avikala_modal.apps import target as apps
from avikala_modal.budget import (
    LedgerData,
    RefusedError,
    Session,
    create_ledger,
    read_ledger,
    target_resources,
)
from avikala_modal.session import (
    Admitted,
    AppRow,
    _signals_as_interrupts,  # pyright: ignore[reportPrivateUsage]
    printer,
)
from avikala_modal.target import images
from avikala_modal.target_session import TargetSession
from rates_support import rates

NOW = datetime(2026, 12, 26, 12, 0, tzinfo=UTC)
APP = "avikala-target"
APP_ID = "ap-StandInAppStandInApp01"
COLD_START = "avikala-cold-start"
STOP_APP = "uv run modal app stop avikala-target"
LIST_APPS = "uv run modal app list"
SIGNALS = [
    each for each in signal.Signals if each.name in ("SIGINT", "SIGTERM", "SIGHUP")
]


class Time:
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


class Summary(NamedTuple):
    metered_cost: Decimal = Decimal(0)
    billed_cost: Decimal = Decimal(0)


@dataclass
class StandInModal:
    """What Modal holds, and what was asked of it. ``fail[step]`` holds what the
    next calls of a step raise; ``during[step]`` runs once, after a step has had
    its effect, as a signal that arrives just then would."""

    events: list[str] = field(default_factory=list[str])
    dicts: set[str] = field(default_factory=set[str])
    deployed: bool = False
    running: bool = False
    """An ephemeral app."""

    fail: dict[str, list[BaseException]] = field(
        default_factory=lambda: defaultdict[str, list[BaseException]](list)
    )
    during: dict[str, Callable[[], None]] = field(
        default_factory=dict[str, "Callable[[], None]"]
    )
    before: dict[str, Callable[[], None]] = field(
        default_factory=dict[str, "Callable[[], None]"]
    )
    """Runs once, before a step has had its effect."""

    built: list[apps.Options] = field(default_factory=list[apps.Options])
    ledger: Path | None = None
    ledger_at: dict[str, LedgerData] = field(default_factory=dict[str, LedgerData])
    takes_effect_on_failure: set[str] = field(default_factory=set[str])
    """Steps that do what they are asked and then fail, as a lost answer."""

    listed: list[AppRow] | None = None

    def step(self, name: str, effect: Callable[[], None] = lambda: None) -> None:
        self.events.append(name)
        if self.ledger is not None:
            self.ledger_at.setdefault(name, read_ledger(self.ledger))
        if self.fail[name]:
            if name in self.takes_effect_on_failure:
                effect()
            raise self.fail[name].pop(0)
        if name in self.before:
            self.before.pop(name)()
        effect()
        if name in self.during:
            self.during.pop(name)()

    # The control plane.

    def create_dict(self, name: str, *, allow_existing: bool = False) -> None:
        step = "create_cold_start_dict" if name == COLD_START else "create_dict"
        self.step(step, lambda: self.dicts.add(name))

    def delete_dict(self, name: str) -> None:
        self.step("delete_dict", lambda: self.dicts.discard(name))

    def dict_names(self) -> list[str]:
        self.step("list_dicts")
        return sorted(self.dicts)

    def check_secret(self, name: str, key: str) -> None:
        assert (name, key) == (apps.SECRET_NAME, apps.SECRET_KEY)
        self.step("secret")

    def find_deployed(self, name: str) -> "StandInDeployment | None":
        assert name == APP
        self.step("find")
        return StandInDeployment(self) if self.deployed else None

    def stop_app(self, app_id: str) -> None:
        assert app_id == APP_ID
        self.step("stop_by_id", self.halt)

    def app_list(self) -> list[AppRow]:
        self.step("app_list")
        if self.listed is not None:
            return self.listed
        state = "ephemeral" if self.running else "stopped"
        return [AppRow(APP_ID, APP, "deployed" if self.deployed else state, "0")]

    def halt(self) -> None:
        self.deployed = self.running = False

    # The app.

    def build(self, options: apps.Options, built_from: images.Files) -> "StandInApp":
        self.step("build")
        self.built.append(options)
        return StandInApp(self)


class StandInDeployment:
    def __init__(self, modal: StandInModal) -> None:
        self._modal = modal

    def stop(self) -> None:
        self._modal.step("stop", self._modal.halt)


class StandInApp:
    name = APP
    app_id: str | None = APP_ID
    functions = tuple(target_resources("vllm-glm-ocr"))

    def __init__(self, modal: StandInModal) -> None:
        self._modal = modal

    @contextmanager
    def running(self) -> Generator[list[str]]:
        def start() -> None:
            self._modal.running = True

        try:
            self._modal.step("start", start)
        except BaseException:
            # As the client's ``_run_app`` does: it disconnects an app whose start
            # failed or was cancelled, which stops an ephemeral one.
            self._modal.running = False
            raise
        try:
            yield ["https://stand-in.modal.run"]
        finally:
            self._modal.step("exit", self._modal.halt)

    def deploy(self) -> list[str]:
        def publish() -> None:
            self._modal.deployed = True

        self._modal.step("deploy", publish)
        return ["https://stand-in.modal.run"]

    def stop(self) -> None:
        self._modal.step("stop", self._modal.halt)


def git(directory: Path, *arguments: str) -> str:
    found = which("git")
    assert found
    done = subprocess.run(  # noqa: S603 - fixed arguments, no shell
        [
            found,
            "-C",
            str(directory),
            "-c",
            "user.name=a",
            "-c",
            "user.email=a@example.invalid",
            "-c",
            "commit.gpgsign=false",
            "-c",
            "tag.gpgsign=false",
            *arguments,
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    return done.stdout.strip()


@pytest.fixture
def checkout(tmp_path: Path) -> Path:
    """A clean checkout of a commit that is on ``origin``'s ``main``."""
    origin, work = tmp_path / "origin.git", tmp_path / "checkout"
    origin.mkdir()
    work.mkdir()
    git(origin, "init", "--bare", "--initial-branch=main")
    git(work, "init", "--initial-branch=main")
    (work / "file").write_text("one")
    git(work, "add", "file")
    git(work, "commit", "-m", "one")
    git(work, "remote", "add", "origin", str(origin))
    git(work, "push", "origin", "main")
    return work


def commit_off_main(checkout: Path) -> None:
    git(checkout, "switch", "-c", "feature")
    (checkout / "file").write_text("two")
    git(checkout, "commit", "-am", "two")


@dataclass
class Sessions:
    """``just modal-target`` against the stand-ins."""

    ledger: Path
    checkout: Path
    directory: Path
    modal: StandInModal
    time: Time = field(default_factory=Time)
    environment: dict[str, str] = field(
        default_factory=lambda: {"AVIKALA_MODAL_BUDGET": "50"}
    )
    out: io.StringIO = field(default_factory=io.StringIO)

    def run(
        self,
        *arguments: str,
        engine: str = "vllm-glm-ocr",
        sleep: Callable[[float], None] | None = None,
        files_of: Callable[[Path], images.Files] | None = None,
        commit: str | None = None,
    ) -> int:
        return target_session.main(
            [engine, *arguments],
            self.environment,
            self.out,
            control_plane=self.modal,
            build=self.modal.build,
            files=files_of or files,
            repository=self.checkout,
            uploads=lambda: commit or git(self.checkout, "rev-parse", "HEAD"),
            ledger=self.ledger,
            summary=lambda cycle: Summary(),
            rates=rates,
            clock=self.time.clock,
            sleep=sleep or self.time.sleep,
            monotonic=self.time.monotonic,
        )

    @property
    def printed(self) -> str:
        return self.out.getvalue()

    def session(self) -> Session:
        [session] = read_ledger(self.ledger).sessions
        return session

    def dict_name(self) -> str:
        return f"avikala-target-jobs-{self.session().id}"

    def assert_nothing_started(self) -> None:
        assert read_ledger(self.ledger).sessions == []
        assert not {"build", "create_dict", "start", "deploy"} & set(self.modal.events)


@pytest.fixture
def sessions(tmp_path: Path, checkout: Path) -> Sessions:
    ledger = tmp_path / "ledger.json"
    create_ledger(ledger)
    return Sessions(ledger, checkout, tmp_path, StandInModal(ledger=ledger))


KINDS = [(), ("--deploy",)]
KIND_IDS = ["ephemeral", "deployed"]


def left_nothing(sessions: Sessions) -> None:
    """No app, no Dict of the target, and the session ended."""
    assert not sessions.modal.deployed
    assert not sessions.modal.running
    assert sessions.modal.dicts <= {COLD_START}
    assert sessions.session().ended is not None


@pytest.mark.parametrize("kind", KINDS, ids=KIND_IDS)
def test_a_session_runs_to_its_limit_and_leaves_nothing(
    sessions: Sessions, kind: tuple[str, ...]
) -> None:
    code = sessions.run(*kind)

    assert code == 0, sessions.printed
    assert sessions.time.slept == timedelta(minutes=30)
    left_nothing(sessions)
    assert sessions.session().app == APP
    assert "https://stand-in.modal.run" in sessions.printed
    assert f"{APP} stopped" in sessions.printed


@pytest.mark.parametrize("kind", KINDS, ids=KIND_IDS)
def test_the_session_is_in_the_ledger_and_has_its_dict_before_the_app(
    sessions: Sessions, kind: tuple[str, ...]
) -> None:
    sessions.run(*kind)

    events = sessions.modal.events
    started = "deploy" if kind else "start"
    assert events.index("create_dict") < events.index(started)
    assert events.index("create_cold_start_dict") < events.index(started)
    stopped = "stop" if kind else "exit"
    assert events.index(stopped) < events.index("delete_dict")
    assert events.index("delete_dict") < events.index("app_list")
    for step in ("create_dict", started):
        [at_step] = sessions.modal.ledger_at[step].sessions
        assert at_step.ended is None
    assert sessions.modal.built[0].jobs_dict == sessions.dict_name()


def test_a_deployed_session_deploys_and_an_ephemeral_one_does_not(
    sessions: Sessions,
) -> None:
    sessions.run()
    assert "deploy" not in sessions.modal.events

    sessions.run("--deploy")
    assert "deploy" in sessions.modal.events


@pytest.mark.parametrize(
    ("arguments", "minutes"),
    [((), 27), (("--limit", "90"), 87), (("--limit", "4"), 1)],
)
def test_the_deadline_is_the_limit_less_three_minutes(
    sessions: Sessions, arguments: tuple[str, ...], minutes: int
) -> None:
    assert sessions.run(*arguments) == 0, sessions.printed

    [options] = sessions.modal.built
    assert options.stop_at == NOW + timedelta(minutes=minutes)
    assert options.stop_at.utcoffset() == timedelta()


@pytest.mark.parametrize("limit", ["91", "3", "0", "-5"])
def test_a_limit_out_of_range_is_refused_before_anything_starts(
    sessions: Sessions, limit: str
) -> None:
    assert sessions.run("--limit", limit, "--deploy") == 1, sessions.printed

    assert sessions.modal.events == []
    sessions.assert_nothing_started()


@pytest.mark.parametrize("sent", SIGNALS)
@pytest.mark.parametrize("kind", KINDS, ids=KIND_IDS)
def test_a_signal_stops_the_session(
    sessions: Sessions, kind: tuple[str, ...], sent: signal.Signals
) -> None:
    def send(seconds: float) -> None:
        sessions.time.sleep(2)
        signal.raise_signal(sent)

    assert sessions.run(*kind, sleep=send) == 0, sessions.printed

    left_nothing(sessions)
    assert sessions.session().ended == NOW + timedelta(seconds=2)


@pytest.mark.parametrize(
    ("kind", "step"),
    [
        ((), "create_dict"),
        ((), "build"),
        ((), "start"),
        ((), "exit"),
        ((), "delete_dict"),
        ((), "app_list"),
        (("--deploy",), "create_dict"),
        (("--deploy",), "build"),
        (("--deploy",), "deploy"),
        (("--deploy",), "stop"),
        (("--deploy",), "delete_dict"),
        (("--deploy",), "app_list"),
    ],
)
def test_ctrl_c_at_any_step_still_leaves_nothing(
    sessions: Sessions, kind: tuple[str, ...], step: str
) -> None:
    """And a second one does not cut the clean-up short."""
    handled: list[int] = []

    def outside(number: int, frame: object) -> None:
        handled.append(number)

    previous = signal.signal(signal.SIGINT, outside)

    def again() -> None:
        signal.raise_signal(signal.SIGINT)

    def interrupt() -> None:
        for later in ("delete_dict", "app_list"):
            if later != step:
                sessions.modal.during[later] = again
        signal.raise_signal(signal.SIGINT)

    sessions.modal.during[step] = interrupt
    try:
        code = sessions.run(*kind)
    finally:
        signal.signal(signal.SIGINT, previous)

    assert code == 0, sessions.printed
    assert handled == []
    left_nothing(sessions)


def test_a_deploy_that_published_and_failed_is_stopped(sessions: Sessions) -> None:
    sessions.modal.fail["deploy"] = [RuntimeError("answer lost")]
    sessions.modal.takes_effect_on_failure.add("deploy")

    assert sessions.run("--deploy") == 1

    left_nothing(sessions)
    assert "stop" in sessions.modal.events
    assert sessions.session().ceiling == Decimal("0.8859033")
    assert "failed: RuntimeError" in sessions.printed


@pytest.mark.parametrize(
    "failure", [RuntimeError("image build failed"), KeyboardInterrupt()]
)
def test_a_deploy_that_did_not_return_and_left_nothing_to_see_stays_open(
    sessions: Sessions, failure: BaseException
) -> None:
    """A publish may still be on its way, so nothing is confirmed."""
    sessions.modal.fail["deploy"] = [failure]

    assert sessions.run("--deploy") == 1

    name = type(failure).__name__
    assert f"the deploy did not return ({name})" in sessions.printed
    # What the operator is to do, and why it is left to them.
    session = sessions.session().id
    assert (
        f"The deploy did not return ({name}), and nothing it published was found. "
        "A deploy that fails before it publishes, as on an image build, leaves "
        "nothing running, but that cannot be told apart from a publish still on its "
        "way."
    ) in sessions.printed
    assert (
        f"Run `{LIST_APPS}` after a few minutes. If every {APP} row is stopped, or "
        "there is none, end the session with `just modal-spend --end-session "
        f"{session}`; otherwise first stop it with `{STOP_APP}`, as a deployed app "
        "can still start a billed container until it is stopped. Until the session "
        "is ended its ceiling counts against the budget."
    ) in sessions.printed
    assert "may still be running" not in sessions.printed
    assert "image build failed" not in sessions.printed
    assert sessions.time.slept == timedelta(seconds=60)
    assert sessions.session().ended is None
    assert STOP_APP in sessions.printed
    assert LIST_APPS in sessions.printed
    assert f"--end-session {sessions.session().id}" in sessions.printed
    assert sessions.modal.dicts == {COLD_START}


def test_a_publish_that_lands_after_the_interrupt_is_found_and_stopped(
    sessions: Sessions,
) -> None:
    sessions.modal.fail["deploy"] = [KeyboardInterrupt()]

    def land(seconds: float) -> None:
        sessions.time.sleep(seconds)
        if sessions.time.slept == timedelta(seconds=20):
            sessions.modal.deployed = True

    assert sessions.run("--deploy", sleep=land) == 0, sessions.printed

    left_nothing(sessions)
    assert "stop" in sessions.modal.events


def test_a_failed_deploy_that_cannot_be_checked_may_still_be_running(
    sessions: Sessions,
) -> None:
    sessions.modal.fail["deploy"] = [ConnectionError("lost")]
    # The first is the check before anything starts.
    sessions.modal.during["find"] = lambda: sessions.modal.fail["find"].extend(
        [ConnectionError("lost")] * 10
    )

    assert sessions.run("--deploy") == 1

    assert sessions.session().ended is None
    assert STOP_APP in sessions.printed
    assert f"--end-session {sessions.session().id}" in sessions.printed
    # The stored jobs are still deleted.
    assert sessions.modal.dicts == {COLD_START}


def test_a_start_that_fails_leaves_nothing(sessions: Sessions) -> None:
    sessions.modal.fail["start"] = [RuntimeError("image build failed")]

    assert sessions.run() == 1

    left_nothing(sessions)
    assert LIST_APPS in sessions.printed


def test_a_start_that_fails_with_an_app_still_listed_stays_open(
    sessions: Sessions,
) -> None:
    """The app's ID is not known, so any ephemeral app of the target may be it."""
    sessions.modal.fail["start"] = [RuntimeError("image build failed")]
    sessions.modal.listed = [AppRow("ap-unknown", APP, "ephemeral", "1")]

    assert sessions.run() == 1

    assert sessions.session().ended is None
    assert LIST_APPS in sessions.printed
    assert f"--end-session {sessions.session().id}" in sessions.printed


def test_an_app_still_initializing_after_its_deploy_failed_stays_open(
    sessions: Sessions,
) -> None:
    """Its ID is not known either."""
    sessions.modal.fail["deploy"] = [RuntimeError("answer lost")]
    sessions.modal.takes_effect_on_failure.add("deploy")
    sessions.modal.listed = [AppRow("ap-unknown", APP, "initializing...", "0")]

    assert sessions.run("--deploy") == 1

    assert sessions.session().ended is None


def test_a_dict_that_cannot_be_created_starts_no_app(sessions: Sessions) -> None:
    """One that was created, and whose answer was lost, is deleted."""
    sessions.modal.fail["create_dict"] = [ConnectionError("lost")]
    sessions.modal.takes_effect_on_failure.add("create_dict")

    assert sessions.run("--deploy") == 1

    assert "deploy" not in sessions.modal.events
    left_nothing(sessions)


@pytest.mark.parametrize("kind", [("--deploy",)])
def test_a_stop_is_tried_again(sessions: Sessions, kind: tuple[str, ...]) -> None:
    sessions.modal.fail["stop"] = [ConnectionError("waking up")] * 2

    assert sessions.run(*kind) == 0, sessions.printed

    left_nothing(sessions)


def test_each_attempt_that_fails_is_said_while_the_others_are_made(
    sessions: Sessions,
) -> None:
    """With no network an attempt can take minutes, in the client's own."""
    sessions.modal.fail["stop"] = [ConnectionError("lost")] * 2

    sessions.run("--deploy")

    for attempt in (1, 2):
        assert f"stopping {APP} failed (ConnectionError), attempt {attempt} of 4" in (
            sessions.printed
        )


def test_a_stop_of_an_app_that_is_already_gone_is_not_an_error(
    sessions: Sessions,
) -> None:
    """As when the app's own sweep has stopped it."""
    sessions.modal.fail["stop"] = [RuntimeError("already stopped")]
    sessions.modal.takes_effect_on_failure.add("stop")

    assert sessions.run("--deploy") == 0, sessions.printed

    left_nothing(sessions)


def test_a_deployed_app_that_cannot_be_stopped_is_said_and_exits_non_zero(
    sessions: Sessions,
) -> None:
    sessions.modal.fail["stop"] = [ConnectionError("lost")] * 10

    assert sessions.run("--deploy") == 1

    assert sessions.modal.deployed
    assert STOP_APP in sessions.printed
    assert sessions.session().ended is None
    assert f"--end-session {sessions.session().id}" in sessions.printed
    # The stored jobs are deleted all the same.
    assert sessions.modal.dicts == {COLD_START}
    assert f"{APP} deployed" in sessions.printed


def test_a_network_that_drops_for_good_leaves_every_command_to_run_by_hand(
    sessions: Sessions,
) -> None:
    def drop() -> None:
        for step in ("stop", "find", "delete_dict", "app_list"):
            sessions.modal.fail[step] = [ConnectionError("lost")] * 10

    sessions.modal.during["deploy"] = drop

    assert sessions.run("--deploy") == 1

    # It still ran to its limit, and then as long as the attempts took.
    assert sessions.time.slept >= timedelta(minutes=30)
    assert STOP_APP in sessions.printed
    assert f"uv run modal dict delete {sessions.dict_name()}" in sessions.printed
    assert f"run `{LIST_APPS}`" in sessions.printed
    assert f"--end-session {sessions.session().id}" in sessions.printed
    assert sessions.session().ended is None


def test_a_deployed_app_that_the_list_still_shows_is_not_taken_as_stopped(
    sessions: Sessions,
) -> None:
    sessions.modal.listed = [AppRow(APP_ID, APP, "deployed", "1")]

    assert sessions.run("--deploy") == 1

    assert STOP_APP in sessions.printed
    assert sessions.session().ended is None


@pytest.mark.parametrize("kind", KINDS, ids=KIND_IDS)
def test_a_list_that_cannot_be_read_leaves_the_session_open(
    sessions: Sessions, kind: tuple[str, ...]
) -> None:
    """Whether something still runs is then unknown."""
    sessions.modal.fail["app_list"] = [ConnectionError("lost")] * 10

    assert sessions.run(*kind) == 1, sessions.printed

    stop = STOP_APP if kind else f"uv run modal app stop {APP_ID}"
    assert stop in sessions.printed
    assert LIST_APPS in sessions.printed
    assert f"--end-session {sessions.session().id}" in sessions.printed
    assert sessions.session().ended is None


@pytest.mark.parametrize("kind", KINDS, ids=KIND_IDS)
def test_a_list_is_read_again_until_it_shows_the_app_stopped(
    sessions: Sessions, kind: tuple[str, ...]
) -> None:
    def stopping() -> None:
        sessions.modal.listed = [AppRow(APP_ID, APP, "stopping...", "1")]
        # Before the next read of the list.
        sessions.modal.before["app_list"] = settle

    def settle() -> None:
        sessions.modal.listed = None

    sessions.modal.before["app_list"] = stopping

    assert sessions.run(*kind) == 0, sessions.printed

    assert sessions.modal.events.count("app_list") == 2
    left_nothing(sessions)


def test_an_ephemeral_app_still_listed_as_running_is_not_taken_as_stopped(
    sessions: Sessions,
) -> None:
    sessions.modal.listed = [AppRow(APP_ID, APP, "ephemeral", "1")]

    assert sessions.run() == 1

    assert f"uv run modal app stop {APP_ID}" in sessions.printed
    assert sessions.session().ended is None


def test_another_session_s_app_in_the_list_is_not_this_one_s(
    sessions: Sessions,
) -> None:
    sessions.modal.listed = [
        AppRow(APP_ID, APP, "stopped", "0"),
        AppRow("ap-another", APP, "ephemeral", "1"),
    ]

    assert sessions.run() == 0, sessions.printed


def test_an_ephemeral_app_whose_exit_fails_is_stopped_by_its_id(
    sessions: Sessions,
) -> None:
    sessions.modal.fail["exit"] = [ConnectionError("lost")]

    assert sessions.run() == 0, sessions.printed

    assert "stop_by_id" in sessions.modal.events
    left_nothing(sessions)


def test_an_ephemeral_app_that_cannot_be_stopped_is_said(sessions: Sessions) -> None:
    sessions.modal.fail["exit"] = [ConnectionError("lost")]
    sessions.modal.fail["stop_by_id"] = [ConnectionError("lost")] * 10

    assert sessions.run() == 1

    assert f"uv run modal app stop {APP_ID}" in sessions.printed
    assert sessions.session().ended is None


def test_a_dict_that_cannot_be_deleted_is_said_and_exits_non_zero(
    sessions: Sessions,
) -> None:
    sessions.modal.fail["delete_dict"] = [ConnectionError("lost")] * 10

    assert sessions.run("--deploy") == 1

    name = sessions.dict_name()
    assert f"uv run modal dict delete {name}" in sessions.printed
    # The app is stopped, so the session has ended.
    assert not sessions.modal.deployed
    assert sessions.session().ended is not None


@pytest.mark.parametrize("kind", KINDS, ids=KIND_IDS)
def test_what_to_do_if_the_launcher_dies_is_said_before_the_app_starts(
    sessions: Sessions, kind: tuple[str, ...]
) -> None:
    seen: list[str] = []
    sessions.modal.during["deploy" if kind else "start"] = lambda: seen.append(
        sessions.printed
    )

    sessions.run(*kind)

    [before] = seen
    assert "if this launcher is killed" in before
    assert LIST_APPS in before
    assert f"uv run modal dict delete {sessions.dict_name()}" in before
    assert f"--end-session {sessions.session().id}" in before
    assert "2026-12-26 12:27Z" in before
    if kind:
        assert STOP_APP in before


def held(ledger: Path, *sessions_of: tuple[str, datetime | None, int]) -> None:
    """Sessions of the target in the ledger: ID, end, and minutes since it
    started."""
    data = read_ledger(ledger)
    added = [
        Session(
            id=each,
            app=APP,
            started=NOW - timedelta(minutes=ago),
            limit_seconds=1800,
            ceiling=Decimal("0.01"),
            ended=ended,
        )
        for each, ended, ago in sessions_of
    ]
    ledger.write_text(
        data.model_copy(update={"sessions": added}).model_dump_json(), "utf-8"
    )


def test_only_the_dicts_of_sessions_that_are_over_are_deleted_at_the_start(
    sessions: Sessions,
) -> None:
    held(
        sessions.ledger,
        ("ended", NOW, 5),
        ("pastlimit", None, 31),
        ("running", None, 5),
    )
    others = {
        "avikala-target-jobs-running",
        "avikala-target-jobs-unknown",
        "another-dict",
        COLD_START,
    }
    sessions.modal.dicts |= others | {
        "avikala-target-jobs-ended",
        "avikala-target-jobs-pastlimit",
    }

    assert sessions.run() == 0, sessions.printed

    assert sessions.modal.dicts == others
    assert "avikala-target-jobs-unknown" in sessions.printed
    # What may still be running is said.
    assert "--end-session pastlimit" in sessions.printed
    assert "--end-session running" in sessions.printed
    assert "--end-session ended" not in sessions.printed


def test_an_old_dict_that_cannot_be_deleted_does_not_stop_the_session(
    sessions: Sessions,
) -> None:
    held(sessions.ledger, ("ended", NOW, 5))
    sessions.modal.dicts.add("avikala-target-jobs-ended")
    sessions.modal.fail["delete_dict"] = [ConnectionError("lost")] * 4

    assert sessions.run() == 1, sessions.printed

    assert "uv run modal dict delete avikala-target-jobs-ended" in sessions.printed
    assert "start" in sessions.modal.events
    # The session itself ended well.
    assert all(each.ended for each in read_ledger(sessions.ledger).sessions)


def test_dicts_that_cannot_be_listed_do_not_stop_the_session(
    sessions: Sessions,
) -> None:
    sessions.modal.fail["list_dicts"] = [ConnectionError("lost")]

    # What earlier sessions left is then unknown.
    assert sessions.run() == 1, sessions.printed

    assert "could not be listed" in sessions.printed
    assert "start" in sessions.modal.events


def assert_refused(sessions: Sessions, *arguments: str) -> None:
    assert sessions.run(*arguments) == 1, sessions.printed
    sessions.assert_nothing_started()
    assert "refused" in sessions.printed


def test_a_deployed_session_refuses_uncommitted_changes(sessions: Sessions) -> None:
    (sessions.checkout / "file").write_text("changed")

    assert_refused(sessions, "--deploy")
    assert "uncommitted" in sessions.printed
    assert sessions.modal.events == []


def test_a_deployed_session_refuses_an_untracked_file(sessions: Sessions) -> None:
    (sessions.checkout / "new.py").write_text("x = 1")

    assert_refused(sessions, "--deploy")


def test_a_deployed_session_refuses_a_commit_off_main(sessions: Sessions) -> None:
    commit_off_main(sessions.checkout)

    assert_refused(sessions, "--deploy")
    assert "neither on origin/main nor a release tag" in sessions.printed
    assert sessions.modal.events == []


def test_a_commit_of_a_local_main_that_was_not_pushed_is_not_on_main(
    sessions: Sessions,
) -> None:
    (sessions.checkout / "file").write_text("two")
    git(sessions.checkout, "commit", "-am", "two")

    assert_refused(sessions, "--deploy")


def test_an_older_commit_of_main_may_be_deployed(sessions: Sessions) -> None:
    (sessions.checkout / "file").write_text("two")
    git(sessions.checkout, "commit", "-am", "two")
    git(sessions.checkout, "push", "origin", "main")
    git(sessions.checkout, "switch", "--detach", "HEAD^")

    assert sessions.run("--deploy") == 0, sessions.printed


def test_a_release_tag_that_origin_has_may_be_deployed(sessions: Sessions) -> None:
    commit_off_main(sessions.checkout)
    git(sessions.checkout, "tag", "-a", "v0.6.1", "-m", "v0.6.1: a fix")
    git(sessions.checkout, "push", "origin", "v0.6.1")

    assert sessions.run("--deploy") == 0, sessions.printed


@pytest.mark.parametrize(
    ("tag", "annotated", "pushed"),
    [
        ("v0.6.1", True, False),
        ("v0.6.1", False, True),
        ("trial", True, True),
    ],
    ids=["local-only", "lightweight", "not-a-release"],
)
def test_another_tag_is_not_a_release_tag(
    sessions: Sessions, tag: str, annotated: bool, pushed: bool
) -> None:
    commit_off_main(sessions.checkout)
    git(sessions.checkout, "tag", *(["-a", "-m", tag] if annotated else []), tag)
    if pushed:
        git(sessions.checkout, "push", "origin", tag)

    assert_refused(sessions, "--deploy")


def test_an_ephemeral_session_runs_from_any_checkout(sessions: Sessions) -> None:
    commit_off_main(sessions.checkout)
    (sessions.checkout / "file").write_text("changed")
    (sessions.checkout / "new.py").write_text("x = 1")

    assert sessions.run() == 0, sessions.printed

    # And says what it does not upload.
    head = git(sessions.checkout, "rev-parse", "HEAD")
    assert f"uploads commit {head[:12]}" in sessions.printed
    assert "file" in sessions.printed
    assert "new.py" in sessions.printed


def test_a_checkout_that_moved_since_the_export_is_not_deployed(
    sessions: Sessions,
) -> None:
    """What is checked is what is uploaded."""
    first = git(sessions.checkout, "rev-parse", "HEAD")
    (sessions.checkout / "file").write_text("two")
    git(sessions.checkout, "commit", "-am", "two")
    git(sessions.checkout, "push", "origin", "main")

    assert sessions.run("--deploy", commit=first) == 1

    sessions.assert_nothing_started()
    assert "moved" in sessions.printed


@pytest.mark.parametrize("kind", KINDS, ids=KIND_IDS)
def test_a_session_outside_an_export_is_refused(
    sessions: Sessions, kind: tuple[str, ...]
) -> None:
    """These tests run from the checkout, which is no export."""
    code = target_session.main(
        ["vllm-glm-ocr", *kind],
        sessions.environment,
        sessions.out,
        control_plane=sessions.modal,
        build=sessions.modal.build,
        files=files,
        repository=sessions.checkout,
        ledger=sessions.ledger,
        summary=lambda cycle: Summary(),
        rates=rates,
    )

    assert code == 1
    sessions.assert_nothing_started()
    assert sessions.modal.events == []
    assert "not an export" in sessions.printed


PACKAGES = (avikala, avikala_worker, avikala_modal)
COMMIT = "0123456789abcdef0123456789abcdef01234567"


def as_an_export(
    monkeypatch: pytest.MonkeyPatch,
    export: Path,
    *,
    marked: bool = True,
    outside: ModuleType | None = None,
) -> None:
    """The packages as loaded from ``export``, but for ``outside``."""
    export.mkdir()
    if marked:
        (export / target_session.EXPORT_MARKER).write_text(f"{COMMIT}\n")
    monkeypatch.setattr(images, "CHECKOUT", export)
    for package in PACKAGES:
        root = export.parent / "checkout" if package is outside else export
        monkeypatch.setattr(
            package, "__file__", str(root / "src" / package.__name__ / "__init__.py")
        )


def test_packages_of_a_marked_export_are_taken_for_one(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    as_an_export(monkeypatch, tmp_path / "export")

    assert target_session.exported_commit() == COMMIT


@pytest.mark.parametrize("package", PACKAGES, ids=lambda each: each.__name__)
def test_a_package_loaded_from_elsewhere_is_no_export(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, package: ModuleType
) -> None:
    """The marker alone does not say what was loaded."""
    as_an_export(monkeypatch, tmp_path / "export", outside=package)

    with pytest.raises(RefusedError, match="not an export"):
        target_session.exported_commit()


def test_an_export_without_its_marker_is_no_export(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    as_an_export(monkeypatch, tmp_path / "export", marked=False)

    with pytest.raises(RefusedError, match="not an export"):
        target_session.exported_commit()


def test_a_deployed_session_refuses_a_target_that_is_deployed(
    sessions: Sessions,
) -> None:
    sessions.modal.deployed = True

    assert_refused(sessions, "--deploy")
    assert STOP_APP in sessions.printed
    # It is another session's, and is left.
    assert "stop" not in sessions.modal.events


def test_a_deployed_session_refuses_when_it_cannot_tell(sessions: Sessions) -> None:
    sessions.modal.fail["find"] = [ConnectionError("lost")]

    assert_refused(sessions, "--deploy")


def test_an_ephemeral_session_says_that_a_target_is_deployed(
    sessions: Sessions,
) -> None:
    sessions.modal.deployed = True

    sessions.run()

    assert STOP_APP in sessions.printed
    assert "start" in sessions.modal.events


@pytest.mark.parametrize("kind", KINDS, ids=KIND_IDS)
@pytest.mark.parametrize("step", ["secret", "create_cold_start_dict"])
def test_what_the_app_needs_is_checked_before_anything_is_spent(
    sessions: Sessions, kind: tuple[str, ...], step: str
) -> None:
    sessions.modal.fail[step] = [RuntimeError("in workspace someone")]

    assert_refused(sessions, *kind)
    # What Modal answers can name the workspace, and is not repeated.
    assert "someone" not in sessions.printed


def test_a_layout_model_that_is_not_fetched_refuses(sessions: Sessions) -> None:
    def missing(directory: Path) -> images.Files:
        raise OSError("/home/someone/models is not there")

    assert sessions.run("--deploy", files_of=missing) == 1

    sessions.assert_nothing_started()
    assert "just fetch-models" in sessions.printed
    assert "someone" not in sessions.printed


def test_a_refusal_of_the_guard_starts_nothing(sessions: Sessions) -> None:
    sessions.environment["AVIKALA_MODAL_BUDGET"] = "5.50"

    assert sessions.run("--deploy") == 1

    assert "would pass the budget" in sessions.printed
    sessions.assert_nothing_started()


def test_a_missing_ledger_refuses_before_anything(sessions: Sessions) -> None:
    sessions.ledger.unlink()

    assert sessions.run("--deploy") == 1

    assert "--create-ledger" in sessions.printed
    assert sessions.modal.events == []
    assert not sessions.ledger.exists()


@pytest.mark.parametrize("kind", KINDS, ids=KIND_IDS)
def test_without_a_budget_nothing_is_started(
    sessions: Sessions, kind: tuple[str, ...]
) -> None:
    del sessions.environment["AVIKALA_MODAL_BUDGET"]

    assert sessions.run(*kind) == 1

    assert sessions.modal.events == []
    sessions.assert_nothing_started()
    assert "AVIKALA_MODAL_BUDGET is not set" in sessions.printed
    assert "export AVIKALA_MODAL_BUDGET=<dollars>" in sessions.printed


def test_a_wrong_setting_is_refused(sessions: Sessions) -> None:
    sessions.environment["AVIKALA_MODAL_BUDGET"] = "plenty"

    assert sessions.run() == 2

    assert sessions.modal.events == []


def test_of_two_deployed_sessions_at_once_one_starts(sessions: Sessions) -> None:
    """The second would deploy over the first, and either would stop both."""
    second = io.StringIO()
    codes: list[int] = []

    def meanwhile(seconds: float) -> None:
        if not codes:
            first_out, sessions.out = sessions.out, second
            codes.append(sessions.run("--deploy"))
            sessions.out = first_out
        sessions.time.sleep(seconds)

    assert sessions.run("--deploy", sleep=meanwhile) == 0, sessions.printed

    assert codes == [1]
    assert "another deployed session" in second.getvalue()
    assert sessions.modal.events.count("deploy") == 1
    left_nothing(sessions)


def test_the_next_deployed_session_starts_once_the_first_has_ended(
    sessions: Sessions,
) -> None:
    assert sessions.run("--deploy") == 0
    assert sessions.run("--deploy") == 0, sessions.printed


def test_of_two_sessions_that_together_pass_the_budget_one_starts(
    sessions: Sessions,
) -> None:
    # A session's ceiling is $0.8859033, so $1 holds one and not two.
    sessions.environment["AVIKALA_MODAL_BUDGET"] = "6"
    second = io.StringIO()
    codes: list[int] = []

    def meanwhile(seconds: float) -> None:
        if not codes:
            first_out, sessions.out = sessions.out, second
            codes.append(sessions.run())
            sessions.out = first_out
        sessions.time.sleep(seconds)

    assert sessions.run("--deploy", sleep=meanwhile) == 0, sessions.printed

    assert codes == [1]
    assert "would pass the budget" in second.getvalue()
    assert "start" not in sessions.modal.events
    assert len(read_ledger(sessions.ledger).sessions) == 1


@pytest.mark.parametrize(
    "header",
    [
        ("X-Return-Error: 500",),
        # As `just` splits it.
        ("X-Return-Error:", "500"),
    ],
)
def test_an_engine_header_is_given_to_the_simulator_s_parse(
    sessions: Sessions, header: tuple[str, ...]
) -> None:
    code = sessions.run(
        "--engine-header", *header, "--max-tokens", "2500", engine="simulator"
    )

    assert code == 0, sessions.printed
    [options] = sessions.modal.built
    assert options.engine == "simulator"
    assert options.extra_engine_headers == "X-Return-Error: 500"
    assert options.max_tokens == 2500


@pytest.mark.parametrize(
    "arguments",
    [
        ("--engine-header", "X-Return-Error: 500"),
        ("--max-tokens", "2500"),
    ],
)
def test_a_test_setting_is_refused_for_the_real_engine(
    sessions: Sessions, arguments: tuple[str, ...]
) -> None:
    assert_refused(sessions, *arguments)
    assert sessions.modal.events == []


@pytest.mark.parametrize(
    "header",
    ["Authorization: Bearer s3cret", "Modal-Key: s3cret", "modal-secret: s3cret", "no"],
)
def test_an_engine_header_that_is_not_a_test_s_is_refused_without_its_value(
    sessions: Sessions, header: str
) -> None:
    assert sessions.run("--engine-header", header, engine="simulator") == 1

    sessions.assert_nothing_started()
    assert "s3cret" not in sessions.printed


def test_the_simulator_s_session_is_priced_as_the_simulator(
    sessions: Sessions,
) -> None:
    """1,800 x $0.0001956195, not the real engine's price."""
    assert sessions.run(engine="simulator") == 0, sessions.printed

    assert sessions.session().ceiling == Decimal("0.3521151")


@pytest.mark.parametrize("kind", KINDS, ids=KIND_IDS)
def test_no_output_holds_what_modal_answered(
    sessions: Sessions, kind: tuple[str, ...]
) -> None:
    secret = RuntimeError("https://someone--avikala-target.modal.run refused")
    for step in ("deploy", "start", "delete_dict", "stop", "app_list"):
        sessions.modal.fail[step] = [secret] * 10

    sessions.run(*kind)

    assert "someone" not in sessions.printed
    assert "Traceback" not in sessions.printed


def test_an_ephemeral_session_goes_on_when_it_cannot_tell_what_is_deployed(
    sessions: Sessions,
) -> None:
    sessions.modal.fail["find"] = [ConnectionError("lost")]

    assert sessions.run() == 0, sessions.printed

    assert "could not be checked" in sessions.printed


def test_max_tokens_below_one_is_refused(sessions: Sessions) -> None:
    assert sessions.run("--max-tokens", "0", engine="simulator") == 1

    sessions.assert_nothing_started()


def test_an_interrupt_before_the_session_says_where_to_look(
    sessions: Sessions,
) -> None:
    def interrupted(directory: Path) -> images.Files:
        raise KeyboardInterrupt

    assert sessions.run("--deploy", files_of=interrupted) == 1

    sessions.assert_nothing_started()
    assert "just modal-spend" in sessions.printed
    assert LIST_APPS in sessions.printed


@contextmanager
def admitted(sessions: Sessions) -> Generator[Admitted]:
    """A session as the launcher gives it, with its handling of signals, and
    nothing of the launcher that would drop a signal first."""
    with _signals_as_interrupts() as hold:
        try:
            yield Admitted(
                "0a1b2c3d", NOW + timedelta(minutes=30), printer(sessions.out), hold
            )
        # Which would otherwise end the whole test run.
        except KeyboardInterrupt:
            pytest.fail("a Ctrl-C cut the clean-up short")


def target(sessions: Sessions, *, deploy: bool) -> TargetSession:
    return TargetSession(
        "vllm-glm-ocr",
        files(sessions.directory),
        deploy=deploy,
        extra_engine_headers=None,
        max_tokens=None,
        control=sessions.modal,
        build=sessions.modal.build,
        sleep=sessions.time.sleep,
        monotonic=sessions.time.monotonic,
    )


def interrupt() -> None:
    signal.raise_signal(signal.SIGINT)


@pytest.mark.parametrize(
    ("deploy", "step"), [(False, "exit"), (True, "stop")], ids=KIND_IDS
)
def test_a_first_ctrl_c_as_the_app_is_being_stopped_is_dropped(
    sessions: Sessions, deploy: bool, step: str
) -> None:
    sessions.modal.ledger = None
    sessions.modal.before[step] = interrupt

    with admitted(sessions) as session, target(sessions, deploy=deploy).run(session):
        pass

    assert not sessions.modal.deployed
    assert not sessions.modal.running


def test_a_first_ctrl_c_as_the_dict_is_being_deleted_is_dropped(
    sessions: Sessions,
) -> None:
    """With no app started, nothing before the deletion has held the signals."""
    sessions.modal.ledger = None
    sessions.modal.fail["create_dict"] = [ConnectionError("lost")]
    sessions.modal.takes_effect_on_failure.add("create_dict")
    sessions.modal.before["delete_dict"] = interrupt

    with (
        admitted(sessions) as session,
        pytest.raises(ConnectionError),
        target(sessions, deploy=True).run(session),
    ):
        pass

    assert sessions.modal.dicts == set()


def test_a_first_ctrl_c_as_a_failed_deploy_is_cleaned_up_is_dropped(
    sessions: Sessions,
) -> None:
    sessions.modal.fail["deploy"] = [RuntimeError("answer lost")]
    sessions.modal.takes_effect_on_failure.add("deploy")
    sessions.modal.fail["stop"] = [ConnectionError("lost")]

    # The find that the clean-up makes, not the one before the session.
    def on_clean_up() -> None:
        sessions.modal.before["find"] = interrupt

    sessions.modal.before["create_dict"] = on_clean_up

    assert sessions.run("--deploy") == 1, sessions.printed

    assert not sessions.modal.deployed


class Cut(BaseException):
    """What is no ``Exception``, and so is not tried again."""


@pytest.mark.parametrize("kind", KINDS, ids=KIND_IDS)
def test_a_confirmation_that_is_cut_short_leaves_the_session_open(
    sessions: Sessions, kind: tuple[str, ...]
) -> None:
    sessions.modal.fail["app_list"] = [Cut()]

    assert sessions.run(*kind) == 1, sessions.printed

    assert sessions.session().ended is None


def test_a_list_that_cannot_be_read_is_an_error_with_no_app_started(
    sessions: Sessions,
) -> None:
    """An interrupt while the Dict is made ends the session well, but for what is
    then unknown."""
    sessions.modal.during["create_dict"] = interrupt
    sessions.modal.fail["app_list"] = [ConnectionError("lost")] * 4

    assert sessions.run() == 1, sessions.printed

    assert "start" not in sessions.modal.events
    assert f"run `{LIST_APPS}`" in sessions.printed
    # Nothing was started, so nothing keeps the session open.
    assert sessions.session().ended is not None
