"""``just modal-session <engine>``: the whole paid session of one **engine**, as
tasks 4.5 to 4.7 ask for it; and ``just modal-engine <engine>``, which serves one
for a session and does nothing else.

The session checks what it can before anything is paid for, then starts the
engine's app through the launcher and the budget guard, runs the steps of
``engine_steps`` against it, each with a time limit, and stops the app: when the
steps are done, at the session limit, on an error, or on Ctrl-C, SIGTERM or
SIGHUP. Each step's record is written as it goes to a run directory outside the
checkout; the cold-start files and the smoke output go under ``results/``. At the
end it says what of the project still runs on Modal, which is to be nothing.

``--only`` and ``--skip`` run some steps: each run is a session of its own, with
its own app. ``--dry-run`` goes through every step with no Modal and no spend,
against a stand-in engine, or against ``--engine-url``, such as the simulator.

No address, header, secret, workspace name or month's cost is printed or written:
the engine's address is kept off the output, and of the cost only the session's
difference is recorded.

It exits with 0 if every step passed; 3 if one did not find what it expected; 1
if the session was refused or cut short, or something may still run; 2 for a
wrong command line or setting; 130 if it was interrupted.
"""

import argparse
import contextlib
import json
import os
import platform
import re
import signal
import sys
import time
import traceback
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from types import FrameType
from typing import Protocol, TextIO

import httpx

from slm_ocr.pipeline import models
from slm_ocr.pipeline.profiles import load_profile
from slm_ocr.pipeline.settings import SettingsError
from slm_ocr_modal import engine_dry_run, engine_steps
from slm_ocr_modal.apps import engine as apps
from slm_ocr_modal.budget import (
    CostSummary,
    Guard,
    RefusedError,
    engine_resources,
    guard_from_environment,
    modal_rate_table,
    modal_summary,
    money,
    session_ceiling,
)
from slm_ocr_modal.engine_cloud import Cloud, CloudError, ModalCloud
from slm_ocr_modal.engine_cold_start import (
    HEADERS_FILE_OPTION,
    HEADERS_VARIABLE,
    REPOSITORY,
    ColdStartError,
    Recorder,
    address_file,
    app_name,
    containers_of,
    has_proxy_headers,
    read_headers,
)
from slm_ocr_modal.engine_probe import Engine, ProbeError
from slm_ocr_modal.engine_steps import (
    PAPER_URL,
    Context,
    Report,
    Step,
    StopSessionError,
)
from slm_ocr_modal.engines import ENGINES, EngineSpec
from slm_ocr_modal.published import (
    Machine,
    Secrets,
    UncommittedChangesError,
    clean_commit,
    recorded_command,
    write_atomically,
)
from slm_ocr_modal.session import (
    Admitted,
    AppRow,
    LaunchableApp,
    ModalApp,
    NotStoppedError,
    check_limit,
    is_stopped,
    launch,
    printer,
)
from slm_ocr_modal.target_session import exported_commit

# A session of 4.5 to 4.7 is planned at 45 minutes, and no task's session is
# longer than 60 ("What it costs" of the breakdown).
PLANNED_LIMIT = 45
LONGEST_LIMIT = 60
# Kept of the session for the last record and the start of the stop.
STOP_MARGIN = 45.0
# Under this there is no time for another step.
SHORTEST_STEP = 30.0
# How long, and how often, the app list is read for the app to show as stopped.
_STOPPED_SECONDS = 180.0
_STOPPED_EVERY = 1.0
# And for this long for nothing of the project to show, before it is said to run.
_SETTLE_SECONDS = 30.0
_SETTLE_EVERY = 3.0

# The steps that read a layout model's weights, and that read the paper.
_NEED_LAYOUT = frozenset({"smoke", "paper"})
_PAPER = "paper"

# A dry run's paper: a short document of the contract's examples.
_DRY_PAPER = Path("contracts/examples/documents/two-page-text.pdf")

# The month's cost in a refusal of the guard, which no output is to hold.
_MONTH = re.compile(r"month's spend \$[0-9.,]+")

# The lines of the engine's log that a task asks about.
_LOG_LINES = {
    "encoder_cache": r"(?i)encoder_cache_size|encoder cache",
    "weights_loaded": r"Loading weights took|Load weight end",
    "stops": r"(?i)shutting down|shutdown|sigterm|sigint|sigkill|abort",
    "errors": r"ERROR|Traceback",
}
_LOG_LINES_KEPT = 60


class StepTimeoutError(BaseException):
    """A step, or the start of the session, ran past its time. Not an
    ``Exception``, so that no step takes it for a failure of its own."""


class Alarm:
    """One ``SIGALRM`` at a time, which raises ``StepTimeoutError``."""

    def __init__(self) -> None:
        self._previous: object = None

    def __enter__(self) -> "Alarm":
        if sys.platform == "win32":
            raise RefusedError(
                "refused: the session keeps its time limits with SIGALRM, which "
                "Windows lacks"
            )
        self._previous = signal.signal(signal.SIGALRM, self._ring)
        return self

    def __exit__(self, *raised: object) -> None:
        if sys.platform != "win32":
            self.clear()
            previous = self._previous
            signal.signal(
                signal.SIGALRM,
                signal.SIG_DFL if previous is None else previous,  # type: ignore[arg-type]
            )

    def _ring(self, number: int, frame: FrameType | None) -> None:
        raise StepTimeoutError

    def set(self, seconds: float) -> None:
        if sys.platform != "win32":
            signal.setitimer(signal.ITIMER_REAL, max(seconds, 0.001))

    def clear(self) -> None:
        if sys.platform != "win32":
            signal.setitimer(signal.ITIMER_REAL, 0)


class EngineApp(LaunchableApp, Protocol):
    @property
    def app_id(self) -> str | None: ...


Listing = Callable[[], Sequence[AppRow]]
Build = Callable[[EngineSpec, Listing | None], EngineApp]


def modal_engine_app(spec: EngineSpec, listing: Listing | None) -> ModalApp:
    """``spec``'s app, checked to hold what the guard priced."""
    return ModalApp(apps.engine_app(spec), [engine_resources(spec)], listing=listing)


class StopTimer:
    """The app list as the launcher reads it at the end, read every second until
    the app shows stopped, so that how soon it does is known."""

    def __init__(
        self,
        name: str,
        listing: Listing,
        *,
        monotonic: Callable[[], float],
        sleep: Callable[[float], None],
    ) -> None:
        self._name = name
        self._listing = listing
        self._monotonic = monotonic
        self._sleep = sleep
        self._started: float | None = None
        self.seconds: float | None = None
        """From the first reading, made as the app was left, until the list
        showed it stopped; ``None`` if it did not."""

    def __call__(self) -> Sequence[AppRow]:
        if self._started is None:
            self._started = self._monotonic()
        while True:
            rows = self._listing()
            waited = self._monotonic() - self._started
            if not any(
                row.description == self._name and not is_stopped(row) for row in rows
            ):
                if self.seconds is None:
                    self.seconds = round(waited, 1)
                return rows
            if waited >= _STOPPED_SECONDS:
                return rows
            self._sleep(_STOPPED_EVERY)


def fetch_paper(cache: Path) -> Path:
    """The public paper, fetched once into ``cache``."""
    path = cache / "1706.03762v7.pdf"
    if not path.is_file():
        cache.mkdir(parents=True, exist_ok=True)
        response = httpx.get(
            PAPER_URL,
            follow_redirects=True,
            timeout=120,
            headers={"User-Agent": "slm-ocr-pipeline"},
        )
        response.raise_for_status()
        partial = path.with_suffix(".partial")
        partial.write_bytes(response.content)
        partial.replace(path)
    return path


def sessions_directory() -> Path:
    return Path.home() / ".cache" / "slm-ocr" / "modal-sessions"


def _names(value: str) -> list[str]:
    return [name for name in value.split(",") if name]


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="just modal-session", allow_abbrev=False)
    commands = parser.add_subparsers(required=True, dest="command")
    serve = commands.add_parser(
        "serve",
        prog="just modal-engine",
        description="Serve an engine for one session. It spends.",
        allow_abbrev=False,
    )
    serve.add_argument("engine", choices=sorted(ENGINES))
    serve.add_argument("--limit", type=int, default=30, metavar="MINUTES")
    session = commands.add_parser(
        "session",
        prog="just modal-session",
        description="The whole session of one engine: checks, cold starts, smoke "
        "parses, the paper and the observations. It spends.",
        allow_abbrev=False,
    )
    session.add_argument("engine", choices=sorted(ENGINES))
    session.add_argument(
        "--limit",
        type=int,
        default=PLANNED_LIMIT,
        metavar="MINUTES",
        help=f"the session limit, at most {LONGEST_LIMIT} (default: %(default)s)",
    )
    session.add_argument(
        "--only", type=_names, default=[], metavar="STEP,…", help="run these steps"
    )
    session.add_argument(
        "--skip", type=_names, default=[], metavar="STEP,…", help="leave these out"
    )
    session.add_argument(
        "--paper", type=Path, metavar="FILE", help="parse this, not the fetched paper"
    )
    session.add_argument(
        "--run-dir", type=Path, metavar="DIR", help="where the records go"
    )
    session.add_argument(
        HEADERS_FILE_OPTION,
        type=Path,
        metavar="FILE",
        help=f"the proxy's headers, in place of ${HEADERS_VARIABLE}",
    )
    session.add_argument(
        "--dry-run",
        action="store_true",
        help="no Modal and no spend: every step against a stand-in",
    )
    session.add_argument(
        "--engine-url",
        metavar="URL",
        help="in a dry run, an engine to send to, such as the simulator",
    )
    session.add_argument(
        "--model",
        metavar="NAME",
        help="in a dry run, the name that engine serves (the simulator's is "
        "test/recogniser)",
    )
    return parser


def _chosen(spec: EngineSpec, only: Sequence[str], skip: Sequence[str]) -> list[Step]:
    steps = engine_steps.steps_of(spec)
    known = [step.name for step in steps]
    if unknown := sorted({*only, *skip} - set(known)):
        raise RefusedError(
            f"refused: {spec.name} has no step {', '.join(unknown)}; its steps are "
            f"{', '.join(known)}"
        )
    chosen = [
        step
        for step in steps
        if (not only or step.name in only) and step.name not in skip
    ]
    if not chosen:
        raise RefusedError("refused: no step is left to run")
    return chosen


@dataclass
class _Run:
    """One session's parts that do not depend on the app."""

    spec: EngineSpec
    repository: Path
    run_dir: Path
    results: Path
    commit: str
    command: str
    cloud: Cloud
    headers: Mapping[str, str]
    environment: Mapping[str, str]
    paper: Path | None
    model: str
    parse_max_tokens: int | None
    connect: Callable[[str, Mapping[str, str]], Engine]
    say: Callable[[str], None]
    sleep: Callable[[float], None]
    monotonic: Callable[[], float]

    def context(self, url: str) -> Context:
        secrets = Secrets(url, self.headers)
        machine = Machine(Path.home(), platform.node())
        engine = self.connect(url, self.headers)
        recorder = Recorder(
            self.spec,
            engine,
            self.cloud,
            self.repository,
            self.results / "cold-start",
            self.commit,
            self.command,
            secrets,
            machine,
            sleep=self.sleep,
            monotonic=self.monotonic,
        )
        return Context(
            spec=self.spec,
            profile=load_profile(self.spec.profile),
            model=self.model,
            engine=engine,
            cloud=self.cloud,
            repository=self.repository,
            run_dir=self.run_dir,
            results=self.results,
            recorder=recorder,
            secrets=secrets,
            machine=machine,
            headers=self.headers,
            environment=self.environment,
            paper=self.paper,
            say=self.say,
            parse_max_tokens=self.parse_max_tokens,
            sleep=self.sleep,
            monotonic=self.monotonic,
        )


def run_steps(
    context: Context,
    steps: Sequence[Step],
    reports: list[Report],
    alarm: Alarm,
    left: Callable[[], float],
) -> None:
    """Run ``steps`` in turn, adding each one's report to ``reports``. The first
    that stops the session, raises or passes its time is the last that runs."""
    stopped = False
    for number, step in enumerate(steps, start=1):
        report = Report(
            step.name,
            context.run_dir / f"{number:02d}-{step.name}.json",
            context.clean,
        )
        reports.append(report)
        seconds = min(step.minutes * 60, left() - STOP_MARGIN)
        if stopped or seconds < SHORTEST_STEP:
            report.status = "not run" if stopped else "not run: the session limit"
            report.save()
            context.say(f"{step.name}: {report.status}")
            continue
        report.save()
        context.say(f"{step.name}: running, for at most {seconds / 60:.0f} min")
        started = context.monotonic()
        try:
            try:
                alarm.set(seconds)
                step.run(context, report)
            finally:
                alarm.clear()
            report.status = "failed" if report.failed else "passed"
        except StepTimeoutError:
            report.status = "timed out"
            stopped = True
        except StopSessionError as error:
            report.status, stopped = "failed", True
            report.error = str(context.clean(str(error)))
        except (ColdStartError, CloudError, ProbeError) as error:
            report.status, stopped = "error", True
            report.error = str(context.clean(str(error)))
        except Exception as error:
            # The type alone: a client's message can name the workspace. The
            # rest is kept, with secrets removed, in the run directory.
            report.status, stopped = "error", True
            report.error = type(error).__name__
            write_atomically(
                report.path.with_suffix(".error.txt"),
                str(context.clean(traceback.format_exc())),
            )
        except BaseException:
            report.status = "interrupted"
            raise
        finally:
            report.seconds = round(context.monotonic() - started, 1)
            report.save()
            _say_report(context.say, report)


def _say_report(say: Callable[[str], None], report: Report) -> None:
    error = f": {report.error}" if report.error else ""
    say(f"{report.name}: {report.status} ({report.seconds} s){error}")
    for what in report.failed:
        say(f"  not so: {what}")


def _record(run_dir: Path, name: str, value: object) -> None:
    write_atomically(
        run_dir / f"{name}.json", json.dumps(value, indent=2, default=str) + "\n"
    )


def _running_now(cloud: Cloud) -> list[str]:
    """This project's apps that are not stopped with no task left, and its
    running containers."""
    running = [
        f"app {row.app_id} {row.description} ({row.state}, tasks {row.tasks})"
        for row in cloud.apps()
        if not is_stopped(row)
    ]
    return running + [
        f"container {each.container_id} of {each.app_name}"
        for each in cloud.containers()
    ]


def _what_runs(
    cloud: Cloud,
    say: Callable[[str], None],
    sleep: Callable[[float], None],
    monotonic: Callable[[], float],
) -> list[str] | None:
    """What of the project still runs, or ``None`` if Modal did not say. Right
    after a stop Modal can still list what has ended, so it is asked again for a
    while before anything is said to run."""
    until = monotonic() + _SETTLE_SECONDS
    try:
        while (running := _running_now(cloud)) and monotonic() < until:
            sleep(_SETTLE_EVERY)
    except Exception as error:
        say(
            f"what still runs could not be read ({type(error).__name__}): run `uv run "
            "modal app list` and `uv run modal container list`"
        )
        return None
    if running:
        say("still running:")
        for each in running:
            say(f"  {each}")
    else:
        say("still running: nothing")
    return running


def _keep_logs(
    cloud: Cloud,
    app_id: str,
    since: datetime,
    run_dir: Path,
    clean: Callable[[object], object],
    say: Callable[[str], None],
) -> None:
    """The app's log, kept in the run directory, and its lines that the task
    asks about."""
    try:
        log = str(clean(cloud.logs(app_id, since)))
    except Exception as error:
        say(
            f"the engine's log could not be read ({type(error).__name__}): run `uv "
            f"run modal app logs {app_id} --since 2h`"
        )
        return
    write_atomically(run_dir / "engine.log", log)
    found = {
        name: [line for line in log.splitlines() if re.search(pattern, line)][
            :_LOG_LINES_KEPT
        ]
        for name, pattern in _LOG_LINES.items()
    }
    _record(run_dir, "log-lines", found)
    say(
        "the engine's log is in engine.log; lines found: "
        + ", ".join(f"{name} {len(lines)}" for name, lines in found.items())
    )


def _refusal(error: Exception) -> str:
    return _MONTH.sub("month's spend (see `just modal-spend`)", str(error))


def _run_session(
    options: argparse.Namespace,
    run: _Run,
    guard: Guard,
    build: Build,
    out: TextIO,
) -> int:
    say, spec, cloud = run.say, run.spec, run.cloud
    steps = _chosen(spec, options.only, options.skip)
    limit = timedelta(minutes=options.limit)
    ceiling = session_ceiling([engine_resources(spec)], limit)
    say(
        f"{spec.name}: {', '.join(step.name for step in steps)}; at most "
        f"{options.limit} min, ceiling {money(ceiling)}; records in "
        f"{Machine(Path.home(), platform.node()).shorten(str(run.run_dir))}"
    )
    timer = StopTimer(
        app_name(spec), cloud.apps, monotonic=run.monotonic, sleep=run.sleep
    )
    reports: list[Report] = []
    seen: dict[str, str] = {}
    contexts: list[Context] = []
    try:
        metered_before: Decimal | None = cloud.metered(datetime.now(UTC))
    except Exception:
        metered_before = None
    since = datetime.now(UTC)
    interrupted = cut_short = not_stopped = False

    with Alarm() as alarm:
        app = build(spec, timer)

        def work(admitted: Admitted, urls: Sequence[str]) -> None:
            alarm.clear()
            if app.app_id:
                seen["app_id"] = app.app_id
            context = run.context(urls[0])
            contexts.append(context)

            def left() -> float:
                return (admitted.deadline - guard.clock()).total_seconds()

            run_steps(context, steps, reports, alarm, left)

        try:
            # For a start that hangs; each step then has its own.
            alarm.set(limit.total_seconds())
            ending = launch(app, guard, limit, work=work, show_urls=False, out=out)
            interrupted = ending == "interrupt"
        except NotStoppedError:
            not_stopped = True
        except StepTimeoutError:
            alarm.clear()
            say("the app did not start within the session limit")
            cut_short = True
        except RefusedError as error:
            say(_refusal(error))
            return 1
        except Exception as error:
            alarm.clear()
            say(f"the session failed ({type(error).__name__})")
            cut_short = True

    clean: Callable[[object], object] = (
        contexts[0].clean if contexts else (lambda value: value)
    )
    stopped: dict[str, object] = {
        "seconds_until_the_app_list_showed_it_stopped": timer.seconds,
        "the_launcher_waits": "22 s of retries after its first reading",
    }
    _record(run.run_dir, "app-stopped", stopped)
    say(f"the app list showed the app stopped after {timer.seconds} s")

    if (app_id := seen.get("app_id")) and not interrupted:
        _keep_logs(cloud, app_id, since, run.run_dir, clean, say)
    _say_cost(run, ceiling, metered_before, interrupted)
    running = _what_runs(cloud, say, run.sleep, run.monotonic)

    say("steps:")
    for report in reports:
        say(f"  {report.name}: {report.status}")
    if not reports:
        say("  none ran")
    _record(
        run.run_dir,
        "summary",
        {
            "engine": spec.name,
            "commit": run.commit,
            "command": run.command,
            "steps": {report.name: report.status for report in reports},
            "still_running": running,
        },
    )
    if interrupted:
        return 130
    incomplete = any(report.status not in ("passed", "failed") for report in reports)
    stopped_early = any(report.error for report in reports)
    if cut_short or not_stopped or not reports or incomplete or stopped_early:
        return 1
    if running is None or any(app_name(spec) in each for each in running):
        return 1
    return 3 if any(report.failed for report in reports) else 0


def _say_cost(
    run: _Run, ceiling: Decimal, before: Decimal | None, interrupted: bool
) -> None:
    """The session's cost as far as billing holds it: a difference of two
    readings, neither of which is kept."""
    difference: Decimal | None = None
    if before is not None and not interrupted:
        try:
            difference = run.cloud.metered(datetime.now(UTC)) - before
        except Exception:
            difference = None
    _record(
        run.run_dir,
        "cost",
        {
            "ledger_ceiling_usd": str(ceiling),
            "metered_difference_usd": None if difference is None else str(difference),
            "note": "Modal's billing can lag by minutes to hours; see the app's "
            "cost on the dashboard. The difference holds any other use of the "
            "workspace during the session.",
        },
    )
    seen = "not known" if difference is None else f"${difference}"
    say = run.say
    say(
        f"cost: ceiling {money(ceiling)}; metered during the session so far {seen} "
        "(billing lags: check the dashboard's figure for the app later)"
    )


def _serve(
    spec: EngineSpec,
    guard: Guard,
    limit: timedelta,
    build: Build,
    say: Callable[[str], None],
    sleep: Callable[[float], None],
    out: TextIO,
) -> int:
    """Serve ``spec`` until the limit or Ctrl-C, its address in a file."""
    file = address_file(spec.name)
    app = build(spec, None)

    def work(admitted: Admitted, urls: Sequence[str]) -> None:
        write_atomically(file, urls[0] + "\n")
        file.chmod(0o600)
        say(
            f"the engine's address is in {Machine(Path.home(), '').shorten(str(file))} "
            "(it names the workspace, so it is not printed)"
        )
        say(f'for parse: export SLM_OCR_ENGINE_URL="$(cat {file.as_posix()!r})"')
        while (left := (admitted.deadline - guard.clock()).total_seconds()) > 0:
            sleep(min(left, 5.0))

    try:
        ending = launch(app, guard, limit, work=work, show_urls=False, out=out)
    except RefusedError as error:
        say(_refusal(error))
        return 1
    except NotStoppedError:
        return 1
    except Exception as error:
        say(f"the session failed ({type(error).__name__})")
        return 1
    finally:
        file.unlink(missing_ok=True)
    return 130 if ending == "interrupt" else 0


def main(
    arguments: Sequence[str],
    environment: Mapping[str, str],
    out: TextIO,
    *,
    repository: Path = REPOSITORY,
    uploads: Callable[[], str] = exported_commit,
    cloud: Callable[[], Cloud] = ModalCloud,
    build: Build = modal_engine_app,
    connect: Callable[[str, Mapping[str, str]], Engine] = Engine,
    paper_source: Callable[[Path], Path] = fetch_paper,
    ledger: Path | None = None,
    summary: Callable[[datetime], CostSummary] = modal_summary,
    rates: Callable[[], Mapping[str, Decimal]] = modal_rate_table,
    clock: Callable[[], datetime] | None = None,
    sleep: Callable[[float], None] = time.sleep,
    monotonic: Callable[[], float] = time.monotonic,
    check_layout: Callable[[], object] = models.check_layout_model,
) -> int:
    say = printer(out)
    parser = _parser()
    options, rest = parser.parse_known_args(arguments)
    if rest:
        # Not repeated: it can be an address or a header.
        parser.error("arguments it does not take (not repeated)")
    spec = ENGINES[options.engine]
    dry = options.command == "session" and options.dry_run
    if (
        not dry
        and (options.command == "session")
        and (options.engine_url or options.model)
    ):
        parser.error("--engine-url and --model are for --dry-run")

    def guard_of() -> Guard:
        if clock is None:
            return guard_from_environment(
                environment, ledger=ledger, summary=summary, rates=rates
            )
        return guard_from_environment(
            environment, ledger=ledger, summary=summary, clock=clock, rates=rates
        )

    try:
        if options.command == "serve":
            guard = guard_of()
            guard.require_budget()
            limit = timedelta(minutes=options.limit)
            check_limit(limit)
            uploads()
            _check_weights(spec, cloud())
            return _serve(spec, guard, limit, build, say, sleep, out)

        if not 0 < options.limit <= LONGEST_LIMIT:
            raise RefusedError(
                f"refused: a session of this command is at most {LONGEST_LIMIT} minutes"
            )
        steps = _chosen(spec, options.only, options.skip)
        stamp = f"{datetime.now(UTC):%Y%m%dT%H%M%SZ}"
        run_dir = options.run_dir or sessions_directory() / spec.name / (
            f"dry-{stamp}" if dry else stamp
        )
        run_dir = run_dir.resolve()
        run_dir.mkdir(parents=True, exist_ok=True)
        command = recorded_command(
            ["just", "modal-session", *arguments[1:]], repository
        )
        names = {step.name for step in steps}
        if names & _NEED_LAYOUT:
            check_layout()
        paper = None
        if _PAPER in names:
            paper = options.paper or (
                repository / _DRY_PAPER
                if dry
                else paper_source(sessions_directory() / "papers")
            )
            if not paper.is_file():
                raise RefusedError(f"refused: there is no file {paper.name}")

        if dry:
            with engine_dry_run.stand_ins(spec, run_dir, options.engine_url) as parts:
                run = _Run(
                    spec=spec,
                    repository=repository,
                    run_dir=run_dir,
                    results=run_dir / "results",
                    commit=parts.commit(repository),
                    command=command,
                    cloud=parts.cloud,
                    headers=parts.headers,
                    environment=environment,
                    paper=paper,
                    model=options.model or parts.model,
                    parse_max_tokens=parts.parse_max_tokens,
                    connect=connect,
                    say=say,
                    sleep=parts.sleep,
                    monotonic=monotonic,
                )
                say(
                    "dry run: nothing of Modal is used and nothing is spent; the "
                    "engine is "
                    + (
                        "the one at --engine-url"
                        if options.engine_url
                        else "a stand-in"
                    )
                )
                return _run_session(options, run, parts.guard, parts.build, out)

        headers = read_headers(environment, options.headers_file)
        if not has_proxy_headers(headers):
            say(
                f"no Modal-Key and Modal-Secret: give {HEADERS_FILE_OPTION}, or set "
                f"{HEADERS_VARIABLE} (docs/modal-session.md)"
            )
            return 2
        guard = guard_of()
        guard.require_budget()
        commit = uploads()
        if clean_commit(repository) != commit:
            raise RefusedError(
                "refused: the checkout has moved since the commit was exported"
            )
        modal_cloud = cloud()
        _check_weights(spec, modal_cloud)
        if containers_of(modal_cloud, spec) or any(
            row.description == app_name(spec) and not is_stopped(row)
            for row in modal_cloud.apps()
        ):
            raise RefusedError(
                f"refused: {app_name(spec)} already runs; stop it first (`uv run modal "
                "app list`)"
            )
        modal_cloud.create_timeline()
        say("checked: commit, headers, budget, weights, nothing running")
        run = _Run(
            spec=spec,
            repository=repository,
            run_dir=run_dir,
            results=repository / "results",
            commit=commit,
            command=command,
            cloud=modal_cloud,
            headers=headers,
            environment=environment,
            paper=paper,
            model=spec.weights.repository,
            parse_max_tokens=None,
            connect=connect,
            say=say,
            sleep=sleep,
            monotonic=monotonic,
        )
        return _run_session(options, run, guard, build, out)
    except (RefusedError, UncommittedChangesError, models.ModelError) as error:
        say(_refusal(error))
        return 1
    except SettingsError as error:
        say(f"wrong setting: {error}")
        return 2
    except KeyboardInterrupt:
        say("interrupted")
        return 130
    # The type alone: what Modal answers can name the workspace.
    except Exception as error:
        say(
            f"the session could not be run ({type(error).__name__}); nothing of it "
            "was left running that the launcher did not report above"
        )
        return 1


def _check_weights(spec: EngineSpec, cloud: Cloud) -> None:
    """Refuse an engine whose weights are not on the Volume, checked, before its
    container is paid for."""
    if cloud.weights_marker(spec.weights) != spec.weights.marker.encode():
        raise RefusedError(
            f"refused: the weights of {spec.weights.repository} are not on the "
            "Volume of this workspace, checked: run `just modal-weights`"
        )


if __name__ == "__main__":
    with contextlib.suppress(BrokenPipeError):
        sys.exit(main(sys.argv[1:], os.environ, sys.stdout))
