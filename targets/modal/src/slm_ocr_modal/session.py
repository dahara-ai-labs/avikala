"""The launcher every spending command goes through (C52).

It runs an app after the budget guard has let the session through, and stops it
at the session limit, on Ctrl-C, or when asked to end by SIGTERM or SIGHUP. An
engine's app is *ephemeral*, never deployed. The Modal target's may also be
deployed for a session (``target_session``).

A **session** is one such run. Its ceiling is in the ledger before the app
starts, so it counts even if the launcher is killed.
"""

import signal
import sys
import threading
import time
import warnings
from collections.abc import Callable, Generator, Mapping, Sequence
from contextlib import AbstractContextManager, contextmanager, suppress
from dataclasses import dataclass
from datetime import datetime, timedelta
from types import FrameType
from typing import Any, Literal, Protocol, TextIO, cast

import modal

from slm_ocr_modal.budget import (
    AlreadyEndedError,
    FunctionResources,
    Guard,
    RefusedError,
    money,
    session_ceiling,
)

DEFAULT_LIMIT = timedelta(minutes=30)
MAX_LIMIT = timedelta(minutes=90)
MAX_SCALEDOWN_WINDOW = 300
"""In seconds (C55)."""

# The longest one sleep, so that a machine that slept through the limit stops
# the app soon after it wakes.
_TICK_SECONDS = 5.0

# Waited before each attempt to stop an app or delete what it left, as a machine
# that has just woken may have no network yet.
RETRY_DELAYS = (0, 2, 5, 15)

LIST_APPS = "uv run modal app list"

# Besides Ctrl-C, what asks a launcher to end: ``kill``, a supervisor or a
# command's timeout, and a closed terminal (SIGHUP, which Windows lacks).
_STOP_SIGNALS = tuple(
    each for each in signal.Signals if each.name in ("SIGTERM", "SIGHUP")
)

Ending = Literal["limit", "interrupt"]


class NotStoppedError(Exception):
    """The app may still be running. The message says how to stop it."""


@dataclass(frozen=True)
class Admitted:
    """A session that the guard has let through, as the launcher tells its app."""

    id: str
    deadline: datetime
    """When the launcher stops the app, on the wall clock."""

    say: Callable[[str], None]
    hold_interrupts: Callable[[], None]
    """From this call on, Ctrl-C, SIGTERM and SIGHUP are dropped, so that they do
    not cut short a stop."""


class LaunchableApp(Protocol):
    """An app the launcher can run."""

    @property
    def name(self) -> str: ...

    @property
    def functions(self) -> Sequence[FunctionResources]:
        """Every function of the app, with what it may use."""
        ...

    def run(self, session: Admitted) -> AbstractContextManager[Sequence[str]]:
        """Start the app, give its web URLs, and stop it on the way out. Raises
        ``NotStoppedError`` from the way out if the app may still be running."""
        ...


class _WebFunction(Protocol):
    def get_web_url(self) -> str | None: ...


class _Deployable(Protocol):
    """What is used of a ``modal.App`` to deploy it."""

    def deploy(self) -> object: ...

    def stop(self) -> None: ...


class _Registry(Protocol):
    """What is read of a ``modal.App``, whose own types are incomplete."""

    @property
    def registered_functions(self) -> Mapping[str, _WebFunction]: ...

    @property
    def registered_classes(self) -> Mapping[str, object]: ...


class ModalApp:
    """A ``modal.App`` as the launcher runs it.

    ``functions`` says what the app's functions may use: their names must be
    the app's, so that none goes unpriced. Their values must be the ones the
    app was built with, which the guard cannot read back from Modal, so both
    are to come from one place.
    """

    def __init__(self, app: modal.App, functions: Sequence[FunctionResources]) -> None:
        self._app = app
        self.name = app.name or "(unnamed)"
        self.functions = tuple(functions)
        self._check()

    def _check(self) -> None:
        """Refuse an app that holds anything ``functions`` does not price."""
        registered, classes = _registered(self._app)
        if classes:
            raise RefusedError(
                f"the app has a class ({', '.join(classes)}); the launcher prices "
                "functions only"
            )
        declared = sorted(function.name for function in self.functions)
        if declared != sorted(registered):
            raise RefusedError(
                f"the app's functions are {sorted(registered)}, and the resources "
                f"given are for {declared}"
            )

    @contextmanager
    def run(self, session: Admitted) -> Generator[list[str]]:
        # Again, as the app can have been added to since.
        self._check()
        # `detach` is left off, so Modal also stops the app if this process dies.
        with self._app.run():
            yield self._urls()

    def deploy(self) -> list[str]:
        """Deploy the app, which then stays until it is stopped, and give its web
        URLs."""
        self._check()
        cast("_Deployable", self._app).deploy()
        return self._urls()

    def stop(self) -> None:
        """Stop the app that ``deploy`` or ``run`` started."""
        cast("_Deployable", self._app).stop()

    @property
    def app_id(self) -> str | None:
        """Modal's ID of the app, while it has one."""
        return self._app.app_id

    def _urls(self) -> list[str]:
        functions, _ = _registered(self._app)
        return [
            url
            for function in functions.values()
            if (url := function.get_web_url()) is not None
        ]


def _registered(app: modal.App) -> tuple[dict[str, _WebFunction], list[str]]:
    """The functions of ``app`` by name, and the names of its classes."""
    registry = cast("_Registry", app)
    # Modal 1.7 deprecates these, with no other public way to list what an app
    # holds. 1.8 removes them, which would stop every launch rather than let a
    # function go unpriced.
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return dict(registry.registered_functions), list(registry.registered_classes)


def check_limit(limit: timedelta) -> None:
    """Refuse a session limit that is not above 0 and at most ``MAX_LIMIT``."""
    if not timedelta(0) < limit <= MAX_LIMIT:
        raise RefusedError(
            f"refused: the session limit is {limit}; it must be above 0 and at most "
            f"{MAX_LIMIT // timedelta(minutes=1)} minutes"
        )


def retrying(
    action: Callable[[], object],
    what: str,
    say: Callable[[str], None],
    sleep: Callable[[float], None],
) -> bool:
    """Whether ``action``, which is ``what``, went through in one of its
    attempts. Each that fails is said, as one can take minutes."""
    for attempt, delay in enumerate(RETRY_DELAYS, start=1):
        if delay:
            sleep(delay)
        try:
            action()
        # Whatever it failed with, the next attempt may go through.
        except Exception as error:
            say(
                f"{what} failed ({type(error).__name__}), attempt {attempt} of "
                f"{len(RETRY_DELAYS)}"
            )
            continue
        return True
    return False


def not_stopped(name: str, app: str, note: str = "") -> NotStoppedError:
    """The error of the app ``name`` that could not be confirmed stopped. ``app``
    is what ``modal app stop`` takes: a deployed app's name, or an ephemeral
    one's ID. ``note`` is added for the operator."""
    return NotStoppedError(
        f"{name} may still be running: it could not be confirmed stopped. Stop it "
        f"with `uv run modal app stop {app}` and check with `{LIST_APPS}`."
        + (f" {note}" if note else "")
    )


def stop_app_by_id(app_id: str) -> None:
    """Stop the app of ``app_id``, which may be an ephemeral one."""
    cast("_Deployable", cast("Any", modal.App).lookup(app_id)).stop()


@contextmanager
def ephemeral_run(
    running: AbstractContextManager[Sequence[str]],
    name: str,
    session: Admitted,
    *,
    app_id: Callable[[], str | None],
    sleep: Callable[[float], None],
    stop: Callable[[str], object] = stop_app_by_id,
    note: str = "",
) -> Generator[Sequence[str]]:
    """``running``, the run of the ephemeral app ``name``, entered and left.

    If leaving it fails, the app is stopped by its ID, and ``NotStoppedError`` is
    raised if that cannot be done either. ``app_id`` is asked for while the app
    runs, as it forgets the ID once it is left.
    """
    try:
        urls = running.__enter__()
    except BaseException:
        session.say(
            f"{name} did not start. Modal stops an ephemeral app whose client goes "
            f"away; check with `{LIST_APPS}`."
        )
        raise
    started = app_id()
    try:
        if started:
            session.say(f"to stop it by hand: `uv run modal app stop {started}`")
        yield urls
    finally:
        session.hold_interrupts()
        try:
            running.__exit__(None, None, None)
        except Exception as error:
            session.say(
                f"leaving {name} failed ({type(error).__name__}): stopping it by its ID"
            )
            if started is None or not retrying(
                lambda: stop(started), f"stopping {name}", session.say, sleep
            ):
                raise not_stopped(
                    name, started or "<the ID in the app list>", note
                ) from None


def _check_limits(app: LaunchableApp, limit: timedelta) -> None:
    check_limit(limit)
    for function in app.functions:
        if not 0 <= function.scaledown_window <= MAX_SCALEDOWN_WINDOW:
            raise RefusedError(
                f"refused: function {function.name!r} has a scaledown_window of "
                f"{function.scaledown_window} s; it must be at most "
                f"{MAX_SCALEDOWN_WINDOW} s"
            )


@contextmanager
def _signals_as_interrupts() -> Generator[Callable[[], None]]:
    """Make the first of Ctrl-C and ``_STOP_SIGNALS`` to arrive raise
    ``KeyboardInterrupt``, and restore the handlers on the way out.

    A later one is dropped, so that it does not cut short the stop that the first
    began. So is one that arrives after the function given here has been called.
    One that is ignored stays so, as under ``nohup``.
    """
    # Python sets handlers from the main thread only.
    if threading.current_thread() is not threading.main_thread():
        yield lambda: None
        return
    interrupted = False

    def interrupt(number: int, frame: FrameType | None) -> None:
        nonlocal interrupted
        if not interrupted:
            interrupted = True
            raise KeyboardInterrupt

    def hold() -> None:
        nonlocal interrupted
        interrupted = True

    previous = {
        each: signal.signal(each, interrupt)
        for each in (signal.SIGINT, *_STOP_SIGNALS)
        if signal.getsignal(each) != signal.SIG_IGN
    }
    try:
        yield hold
    finally:
        for each, handler in previous.items():
            # None stands for a handler that was not set from Python.
            signal.signal(each, signal.SIG_DFL if handler is None else handler)


def printer(stream: TextIO) -> Callable[[str], None]:
    """Prints a line to ``stream``. A terminal that has closed must not change how
    an app is left."""

    def say(line: str) -> None:
        with suppress(OSError):
            print(line, file=stream, flush=True)

    return say


def launch(
    app: LaunchableApp,
    guard: Guard,
    limit: timedelta = DEFAULT_LIMIT,
    *,
    sleep: Callable[[float], None] = time.sleep,
    monotonic: Callable[[], float] = time.monotonic,
    out: TextIO | None = None,
) -> Ending:
    """Run ``app`` until ``limit`` has passed since it was asked to start, or
    until Ctrl-C, SIGTERM or SIGHUP, and say which. Raises ``RefusedError``,
    before anything starts, for a session that breaks a rule or does not fit in
    the budget, and ``NotStoppedError`` for one whose app may still be running,
    which stays open in the ledger."""
    say = printer(out or sys.stdout)

    _check_limits(app, limit)
    try:
        ceiling = session_ceiling(app.functions, limit)
    except RefusedError as error:
        raise RefusedError(
            f"refused: this session's ceiling is missing ({error}). The month's "
            f"spend was not read; budget {money(guard.budget.budget)}, reserve "
            f"{money(guard.budget.reserve)}."
        ) from error
    with _signals_as_interrupts() as hold:
        session = guard.admit(app.name, ceiling, limit)
        stopped = True
        try:
            # Two deadlines, and the first reached stops the app: the wall clock
            # counts time the machine slept, and the monotonic one cannot be set
            # back.
            deadline = guard.clock() + limit
            monotonic_deadline = monotonic() + limit.total_seconds()

            def left() -> float:
                wall = (deadline - guard.clock()).total_seconds()
                return min(wall, monotonic_deadline - monotonic())

            say(
                f"session {session}: starting {app.name} for at most {limit}, ceiling "
                f"{money(ceiling)}, recorded in {guard.ledger}"
            )
            with app.run(Admitted(session, deadline, say, hold)) as urls:
                # Caught in here, so that the app is left the ordinary way, whatever
                # its context does with an interrupt.
                try:
                    say(f"{app.name} is running; Ctrl-C stops it")
                    for url in urls:
                        say(f"  {url}")
                    while (seconds := left()) > 0:
                        sleep(min(seconds, _TICK_SECONDS))
                except KeyboardInterrupt:
                    say("interrupted: stopping")
                    return "interrupt"
                finally:
                    hold()
                say("the session limit is reached: stopping")
            return "limit"
        except KeyboardInterrupt:
            say("interrupted while the app was starting or stopping")
            return "interrupt"
        except NotStoppedError:
            stopped = False
            raise
        finally:
            hold()
            if stopped:
                _record_end(guard, session, say)
            else:
                say(
                    f"session {session} stays open in the ledger, so that it counts. "
                    "Once its app is stopped, end it with `just modal-spend "
                    f"--end-session {session}`"
                )


def _record_end(guard: Guard, session: str, say: Callable[[str], None]) -> None:
    try:
        guard.end(session)
    except AlreadyEndedError:
        say(f"session {session} was already ended in the ledger")
    # A failure here must not hide why the session ended.
    except (RefusedError, OSError) as error:
        say(f"the end of session {session} was not recorded: {error}")
    else:
        say(f"session {session} ended")
