"""``just modal-target``: one **session** of the Modal target (C174, C181).

It goes through the launcher and the budget guard of every session
(``session.launch``). Each has a ``modal.Dict`` of its own for its jobs, made
before the app starts and deleted when it has stopped, and gives every function
of the app a deadline, the session's limit less three minutes, after which the
app takes no document.

A session runs the app as an ephemeral app, or, with ``--deploy``, deploys it and
stops it: a deployed app outlives a launcher that dies, so a deployed session is
made only from a clean checkout of a commit on ``main`` or a release tag (D17),
and only while no other ``slm-ocr-target`` is deployed.

It prints the app's URLs, which name the workspace. Of a call to Modal that
fails it prints the type alone, as what Modal answers can name it too.
"""

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable, Generator, Mapping, Sequence
from contextlib import AbstractContextManager, contextmanager, nullcontext
from dataclasses import dataclass
from datetime import datetime, timedelta
from functools import partial
from pathlib import Path
from shutil import which
from typing import Any, Protocol, TextIO, cast

import modal
from filelock import FileLock, Timeout

from slm_ocr.pipeline.settings import SettingsError as HeaderError
from slm_ocr.pipeline.settings import read_header_variable
from slm_ocr_modal import timeline
from slm_ocr_modal.apps import target as apps
from slm_ocr_modal.budget import (
    CostSummary,
    Guard,
    RefusedError,
    Session,
    guard_from_environment,
    modal_summary,
    read_ledger,
    target_resources,
)
from slm_ocr_modal.published import UncommittedChangesError, clean_commit
from slm_ocr_modal.session import (
    DEFAULT_LIMIT,
    Admitted,
    ModalApp,
    NotStoppedError,
    check_limit,
    launch,
    printer,
)
from slm_ocr_modal.target import images
from slm_ocr_modal.target.settings import SettingsError

# The app refuses documents this long before the launcher stops it (C181).
STOP_BEFORE = timedelta(minutes=3)

# The session's Dict of jobs is this followed by the ledger's session ID (C174).
DICT_PREFIX = f"{apps.APP_NAME}-jobs-"
# Whose apps the record of `modal app list` holds: this project's alone.
APP_PREFIX = "slm-ocr-"
# Waited before each attempt to stop an app or delete a Dict, as a machine that
# has just woken may have no network yet.
RETRY_DELAYS = (0, 2, 5, 15)

LIST_APPS = "uv run modal app list"

REPOSITORY = Path(__file__).resolve().parents[4]

# A release, as CONTRIBUTING.md tags one.
_RELEASE_TAG = re.compile(r"v\d+\.\d+\.\d+")
# Headers that are a proxy token's or a credential, which the Secret gives.
_PROXY_HEADERS = frozenset({"authorization", "modal-key", "modal-secret"})
_HEADER_OPTION = "--engine-header"


@dataclass(frozen=True)
class AppRow:
    """An app, as ``modal app list`` shows it."""

    app_id: str
    description: str
    state: str
    tasks: str


class Stoppable(Protocol):
    def stop(self) -> None: ...


class ControlPlane(Protocol):
    """What a session asks of Modal besides running its app."""

    def create_dict(self, name: str, *, allow_existing: bool = False) -> None: ...

    def delete_dict(self, name: str) -> None:
        """Delete the Dict ``name``, if it is there."""
        ...

    def dict_names(self) -> Sequence[str]: ...

    def check_secret(self, name: str, key: str) -> None:
        """Raises unless the Secret ``name`` is there and holds ``key``. Reads no
        value."""
        ...

    def find_deployed(self, name: str) -> Stoppable | None:
        """The deployed app ``name``, or ``None`` if there is none."""
        ...

    def stop_app(self, app_id: str) -> None: ...

    def app_list(self) -> Sequence[AppRow]:
        """This project's apps."""
        ...


class SessionApp(Protocol):
    """The app of one session, as ``session.ModalApp`` is."""

    def run(self, session: Admitted) -> AbstractContextManager[Sequence[str]]: ...

    def deploy(self) -> Sequence[str]: ...

    def stop(self) -> None: ...

    @property
    def app_id(self) -> str | None: ...


Builder = Callable[[apps.Options, images.Files], SessionApp]


class ModalControlPlane:
    """``ControlPlane`` over Modal's client, in the active profile."""

    def __init__(self, cli: Sequence[str] = (sys.executable, "-m", "modal")) -> None:
        self._cli = tuple(cli)

    def create_dict(self, name: str, *, allow_existing: bool = False) -> None:
        cast("Any", modal.Dict).objects.create(name, allow_existing=allow_existing)

    def delete_dict(self, name: str) -> None:
        cast("Any", modal.Dict).objects.delete(name, allow_missing=True)

    def dict_names(self) -> list[str]:
        return [str(each.name) for each in cast("Any", modal.Dict).objects.list()]

    def check_secret(self, name: str, key: str) -> None:
        cast("Any", modal.Secret.from_name(name, required_keys=[key])).hydrate()

    def find_deployed(self, name: str) -> Stoppable | None:
        try:
            app = cast("Any", modal.App).lookup(name)
        except modal.exception.NotFoundError:
            return None
        # A name can still answer with the app that was stopped last.
        if str(app.info().lifecycle.state.value) == "stopped":
            return None
        return cast("Stoppable", app)

    def stop_app(self, app_id: str) -> None:
        cast("Any", modal.App).lookup(app_id).stop()

    def app_list(self) -> list[AppRow]:
        done = subprocess.run(  # noqa: S603 - a fixed command
            [*self._cli, "app", "list", "--json"],
            capture_output=True,
            text=True,
            timeout=60,
            check=True,
        )
        return [
            AppRow(
                str(row["app_id"]),
                str(row["description"]),
                str(row["state"]),
                str(row["tasks"]),
            )
            for row in json.loads(done.stdout)
            if str(row["description"]).startswith(APP_PREFIX)
        ]


def modal_target(options: apps.Options, files: images.Files) -> SessionApp:
    """The app of one session, checked to hold what the guard priced."""
    target = apps.target_app(options, files)
    return ModalApp(target.app, target_resources(options.engine))


def _git(repository: Path, *arguments: str) -> subprocess.CompletedProcess[str]:
    git = which("git")
    if git is None:
        raise RefusedError("refused: git is not on PATH, so no commit is known")
    return subprocess.run(  # noqa: S603 - fixed arguments, no shell
        [git, "-C", str(repository), *arguments], capture_output=True, text=True
    )


def _is_release(repository: Path, tag: str) -> bool:
    """Whether ``tag`` is an annotated release tag that ``origin`` has too."""
    ref = f"refs/tags/{tag}"
    if not _RELEASE_TAG.fullmatch(tag):
        return False
    if _git(repository, "cat-file", "-t", ref).stdout.strip() != "tag":
        return False
    local = _git(repository, "rev-parse", ref).stdout.strip()
    remote = _git(repository, "ls-remote", "origin", ref).stdout.split()
    return remote[:1] == [local]


def check_deployable(repository: Path) -> None:
    """Refuse a checkout that may not be deployed (D17): one with uncommitted
    changes, or whose commit is neither on ``origin``'s ``main``, as last
    fetched, nor a release."""
    try:
        commit = clean_commit(repository)
    except UncommittedChangesError as error:
        raise RefusedError(f"refused: {error}") from None
    on_main = _git(
        repository, "merge-base", "--is-ancestor", commit, "refs/remotes/origin/main"
    )
    if on_main.returncode == 0:
        return
    tags = _git(repository, "tag", "--points-at", commit).stdout.split()
    if any(_is_release(repository, tag) for tag in tags):
        return
    raise RefusedError(
        "refused: the commit is neither on origin/main nor a release tag, so it "
        "is not deployed (D17). If it has just merged, run `git fetch origin`."
    )


@contextmanager
def _one_deployed_at_a_time(ledger: Path) -> Generator[None]:
    """Held for a whole deployed session: a second would deploy over the first,
    and either would stop both. The system releases it when the process ends."""
    lock = FileLock(f"{ledger}.target.lock", timeout=0)
    try:
        lock.acquire()
    except Timeout:
        raise RefusedError(
            "refused: another deployed session of this machine is running"
        ) from None
    except OSError as error:
        raise RefusedError(f"refused: the lock cannot be taken: {error}") from None
    try:
        yield
    finally:
        lock.release()


def _retrying(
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


def _delete_command(jobs_dict: str) -> str:
    return f"uv run modal dict delete {jobs_dict}"


def _not_stopped(app: str) -> NotStoppedError:
    """``app`` is the name of a deployed app, or an ephemeral one's ID."""
    return NotStoppedError(
        f"{apps.APP_NAME} may still be running: it could not be confirmed stopped. "
        f"Stop it with `uv run modal app stop {app}` and check with `{LIST_APPS}`. "
        "From its deadline it takes no document, but a request can still start a "
        "container until it is stopped."
    )


class TargetSession:
    """The Modal target's app as ``session.launch`` runs it, with the session's
    Dict and deadline."""

    name = apps.APP_NAME

    def __init__(
        self,
        engine: str,
        files: images.Files,
        *,
        deploy: bool,
        extra_engine_headers: str | None,
        max_tokens: int | None,
        control: ControlPlane,
        build: Builder,
        sleep: Callable[[float], None],
    ) -> None:
        self.functions = tuple(target_resources(engine))
        self._engine = engine
        self._files = files
        self._deploy = deploy
        self._extra = extra_engine_headers
        self._max_tokens = max_tokens
        self._control = control
        self._build = build
        self._sleep = sleep
        self._deploying = False
        self.left_behind = False
        """Whether something of the session is left on Modal that is not an app."""

    @contextmanager
    def run(self, session: Admitted) -> Generator[Sequence[str]]:
        jobs_dict = f"{DICT_PREFIX}{session.id}"
        stop_at = session.deadline - STOP_BEFORE
        self._say_if_killed(session, jobs_dict, stop_at)
        try:
            self._control.create_dict(jobs_dict)
            app = self._build(
                apps.Options(
                    self._engine, jobs_dict, stop_at, self._extra, self._max_tokens
                ),
                self._files,
            )
            served = self._deployed if self._deploy else self._ephemeral
            with served(app, session) as urls:
                yield urls
        finally:
            session.hold_interrupts()
            # After the app has stopped, so that nothing writes to it (C174).
            self._delete(jobs_dict, session.say)
            self._record_apps(session.say)

    def _say_if_killed(
        self, session: Admitted, jobs_dict: str, stop_at: datetime
    ) -> None:
        stop = (
            f"stop it with `uv run modal app stop {self.name}`"
            if self._deploy
            else "Modal should stop it, as it is ephemeral"
        )
        session.say(
            f"if this launcher is killed or its machine stops: {self.name} takes no "
            f"document from {stop_at:%Y-%m-%d %H:%MZ}. Check `{LIST_APPS}`; {stop}. "
            f"Then `{_delete_command(jobs_dict)}` and `just modal-spend "
            f"--end-session {session.id}`."
        )

    @contextmanager
    def _ephemeral(
        self, app: SessionApp, session: Admitted
    ) -> Generator[Sequence[str]]:
        running = app.run(session)
        try:
            urls = running.__enter__()
        except BaseException:
            session.say(
                f"{self.name} did not start. Modal stops an ephemeral app whose "
                f"client goes away; check with `{LIST_APPS}`."
            )
            raise
        # Read while it runs: the app forgets it once it is left.
        app_id = app.app_id
        try:
            if app_id:
                session.say(f"to stop it by hand: `uv run modal app stop {app_id}`")
            yield urls
        finally:
            session.hold_interrupts()
            try:
                running.__exit__(None, None, None)
            except Exception as error:
                session.say(
                    f"leaving {self.name} failed ({type(error).__name__}): stopping "
                    "it by its ID"
                )
                if app_id is None or not _retrying(
                    lambda: self._control.stop_app(app_id),
                    f"stopping {self.name}",
                    session.say,
                    self._sleep,
                ):
                    raise _not_stopped(app_id or "<the ID in the app list>") from None

    @contextmanager
    def _deployed(self, app: SessionApp, session: Admitted) -> Generator[Sequence[str]]:
        self._deploying = True
        try:
            urls = app.deploy()
        except BaseException:
            # It may have been published all the same.
            session.hold_interrupts()
            self._stop_what_was_deployed(session.say)
            session.say(
                f"the deployment was not confirmed, and no deployed {self.name} is "
                f"left; check `{LIST_APPS}` again in a few minutes"
            )
            raise
        try:
            yield urls
        finally:
            session.hold_interrupts()
            self._stop(app, session.say)

    def _stop(self, app: Stoppable, say: Callable[[str], None]) -> None:
        def stop() -> None:
            try:
                app.stop()
            except Exception:
                # It may be gone already, as when its own sweep stopped it.
                if self._control.find_deployed(self.name) is not None:
                    raise

        if not _retrying(stop, f"stopping {self.name}", say, self._sleep):
            raise _not_stopped(self.name)

    def _stop_what_was_deployed(self, say: Callable[[str], None]) -> None:
        def stop() -> None:
            # No other was deployed when the session started, so it is this one.
            found = self._control.find_deployed(self.name)
            if found is not None:
                found.stop()

        if not _retrying(stop, f"stopping {self.name}", say, self._sleep):
            raise _not_stopped(self.name)

    def _delete(self, jobs_dict: str, say: Callable[[str], None]) -> None:
        if _retrying(
            lambda: self._control.delete_dict(jobs_dict),
            f"deleting the Dict {jobs_dict}",
            say,
            self._sleep,
        ):
            say(f"deleted the Dict {jobs_dict}")
            return
        self.left_behind = True
        say(
            f"the Dict {jobs_dict} could not be deleted, and may hold documents and "
            f"results: delete it with `{_delete_command(jobs_dict)}`"
        )

    def _record_apps(self, say: Callable[[str], None]) -> None:
        try:
            rows = self._control.app_list()
        except Exception as error:
            say(
                f"the app list could not be read ({type(error).__name__}): run "
                f"`{LIST_APPS}`"
            )
            return
        say(f"`{LIST_APPS}`, this project's apps:")
        for row in rows:
            say(f"  {row.app_id} {row.description} {row.state}, tasks {row.tasks}")
        if not rows:
            say("  none")
        if self._deploying and any(
            row.description == self.name and row.state == "deployed" for row in rows
        ):
            raise _not_stopped(self.name)


def _clean_up_earlier(
    control: ControlPlane,
    guard: Guard,
    say: Callable[[str], None],
    sleep: Callable[[float], None],
) -> None:
    """Delete the Dicts of the sessions that are over, and say which sessions may
    still have an app running."""
    try:
        names = control.dict_names()
    except Exception as error:
        say(
            f"the Dicts could not be listed ({type(error).__name__}): those of "
            "earlier sessions are left"
        )
        names = ()
    # Read after the Dicts were listed: each was made after its session was
    # written to the ledger.
    sessions = {each.id: each for each in read_ledger(guard.ledger).sessions}
    now = guard.clock()
    for session in sessions.values():
        if session.app == apps.APP_NAME and session.ended is None:
            say(
                f"session {session.id} of {session.app}, started "
                f"{session.started:%Y-%m-%d %H:%MZ}, is open in the ledger. If its "
                f"launcher is gone, check `{LIST_APPS}`, stop its app, then `just "
                f"modal-spend --end-session {session.id}`."
            )
    for name in names:
        if not name.startswith(DICT_PREFIX):
            continue
        session = sessions.get(name.removeprefix(DICT_PREFIX))
        if session is None:
            say(
                f"{name} is of no session in this machine's ledger, and is left. If "
                f"no session is using it, delete it: `{_delete_command(name)}`"
            )
        elif _over(session, now):
            if _retrying(
                partial(control.delete_dict, name),
                f"deleting the Dict {name}",
                say,
                sleep,
            ):
                say(f"deleted the Dict {name}, of a session that is over")
            else:
                say(
                    f"the Dict {name}, of a session that is over, could not be "
                    f"deleted: delete it with `{_delete_command(name)}`"
                )


def _over(session: Session, now: datetime) -> bool:
    """Ended, or past its limit."""
    limit = timedelta(seconds=session.limit_seconds)
    return session.ended is not None or now - session.started >= limit


def _check_deployed(
    control: ControlPlane, deploy: bool, say: Callable[[str], None]
) -> None:
    """A deployed session starts only while no target is deployed; an ephemeral
    one says that one is."""
    stop = f"`uv run modal app stop {apps.APP_NAME}`"
    try:
        found = control.find_deployed(apps.APP_NAME)
    except Exception as error:
        unknown = (
            f"whether {apps.APP_NAME} is deployed could not be checked "
            f"({type(error).__name__})"
        )
        if deploy:
            raise RefusedError(f"refused: {unknown}") from None
        say(f"{unknown}: check `{LIST_APPS}`")
        return
    if found is None:
        return
    if deploy:
        raise RefusedError(
            f"refused: {apps.APP_NAME} is already deployed. If no session is using "
            f"it, stop it with {stop}."
        )
    say(f"{apps.APP_NAME} is deployed: if no session is using it, stop it with {stop}")


def _check_needs(control: ControlPlane) -> None:
    """What the app needs on Modal, before anything is spent."""
    try:
        control.check_secret(apps.SECRET_NAME, apps.SECRET_KEY)
    except Exception as error:
        raise RefusedError(
            f"refused: the Secret {apps.SECRET_NAME}, holding {apps.SECRET_KEY}, "
            f"could not be found ({type(error).__name__}); see docs/modal.md"
        ) from None
    # The cold-start recorder reads it before it sends anything (#175).
    try:
        control.create_dict(timeline.DICT_NAME, allow_existing=True)
    except Exception as error:
        raise RefusedError(
            f"refused: the Dict {timeline.DICT_NAME} could not be made "
            f"({type(error).__name__})"
        ) from None


def _test_headers(given: Sequence[Sequence[str]] | None) -> str | None:
    """The headers of ``--engine-header``, each given as one word or as the words
    ``just`` splits it into. No refusal quotes a value."""
    if not given:
        return None
    lines = "\n".join(" ".join(words) for words in given)
    try:
        headers = read_header_variable({_HEADER_OPTION: lines}, _HEADER_OPTION)
    except HeaderError as error:
        raise RefusedError(f"refused: {error}") from None
    if any(name.lower() in _PROXY_HEADERS for name in headers):
        raise RefusedError(
            f"refused: {_HEADER_OPTION} takes a test's header, never Authorization "
            "or a proxy token's"
        )
    return lines


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="just modal-target",
        description="Run the Modal target for one session. It spends.",
        # An abbreviation that could be two options would be printed back.
        allow_abbrev=False,
    )
    parser.add_argument("engine", choices=apps.ENGINE_CHOICES)
    parser.add_argument(
        "--deploy",
        action="store_true",
        help="deploy the app and stop it at the end, from a clean checkout of a "
        "commit on main or a release tag, with the owner's approval (D17)",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=DEFAULT_LIMIT // timedelta(minutes=1),
        metavar="MINUTES",
        help="the session limit (default: %(default)s, at most 90)",
    )
    parser.add_argument(
        _HEADER_OPTION,
        action="append",
        nargs="+",
        metavar="HEADER",
        help="a header for the simulator, as 'Name: value' (C183)",
    )
    parser.add_argument(
        "--max-tokens",
        type=int,
        metavar="N",
        help="the most a response may have, for the simulator (C183)",
    )
    return parser


def main(
    arguments: Sequence[str],
    environment: Mapping[str, str],
    out: TextIO,
    *,
    control_plane: ControlPlane | None = None,
    build: Builder = modal_target,
    files: Callable[[Path], images.Files] = images.local_files,
    repository: Path = REPOSITORY,
    ledger: Path | None = None,
    summary: Callable[[datetime], CostSummary] = modal_summary,
    clock: Callable[[], datetime] | None = None,
    sleep: Callable[[float], None] = time.sleep,
    monotonic: Callable[[], float] = time.monotonic,
) -> int:
    """Run one session. It exits with 0 once the session has ended and left
    nothing on Modal; 1 if it was refused, failed, or left something; 2 for a
    wrong command line or setting."""
    say = printer(out)
    parser = _parser()
    options, rest = parser.parse_known_args(arguments)
    if rest:
        # Not repeated: it can be a header.
        parser.error("arguments it does not take (not repeated)")
    control = control_plane or ModalControlPlane()
    try:
        guard = (
            guard_from_environment(environment, ledger=ledger, summary=summary)
            if clock is None
            else guard_from_environment(
                environment, ledger=ledger, summary=summary, clock=clock
            )
        )
    except RefusedError as error:
        say(f"wrong setting: {error}")
        return 2
    limit = timedelta(minutes=options.limit)
    try:
        check_limit(limit)
        if limit <= STOP_BEFORE:
            raise RefusedError(
                f"refused: the session limit is {limit}; the app takes no document "
                f"in its last {STOP_BEFORE // timedelta(minutes=1)} minutes, so it "
                "must be longer"
            )
        headers = _test_headers(options.engine_header)
        if options.max_tokens is not None and options.max_tokens < 1:
            raise RefusedError("refused: --max-tokens is a whole number from 1")
        # What the app refuses, refused before a session is recorded.
        apps.Options(
            options.engine, DICT_PREFIX, guard.clock(), headers, options.max_tokens
        )
        if not guard.ledger.is_file():
            # The guard would refuse; this is before anything else is done.
            raise RefusedError(
                f"refused: the ledger {guard.ledger} is missing; create it with "
                "`just modal-spend --create-ledger`"
            )
        if options.deploy:
            check_deployable(repository)
        alone = (
            _one_deployed_at_a_time(guard.ledger) if options.deploy else nullcontext()
        )
        with alone, tempfile.TemporaryDirectory() as directory:
            try:
                built_from = files(Path(directory))
            except Exception as error:
                raise RefusedError(
                    "refused: the images' files could not be made "
                    f"({type(error).__name__}); is the layout model fetched "
                    "(`just fetch-models`)?"
                ) from None
            _clean_up_earlier(control, guard, say, sleep)
            _check_deployed(control, options.deploy, say)
            _check_needs(control)
            target = TargetSession(
                options.engine,
                built_from,
                deploy=options.deploy,
                extra_engine_headers=headers,
                max_tokens=options.max_tokens,
                control=control,
                build=build,
                sleep=sleep,
            )
            launch(target, guard, limit, sleep=sleep, monotonic=monotonic, out=out)
    except (RefusedError, SettingsError, NotStoppedError) as error:
        say(str(error))
        return 1
    except KeyboardInterrupt:
        say(
            "interrupted. If a session was recorded, `just modal-spend` shows it; "
            f"check `{LIST_APPS}`."
        )
        return 1
    # Not a traceback: what Modal raises can name the workspace.
    except Exception as error:
        say(f"the session failed: {type(error).__name__}")
        return 1
    return 1 if target.left_behind else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:], os.environ, sys.stdout))
