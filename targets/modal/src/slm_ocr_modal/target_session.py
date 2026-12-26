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

It runs from an export of the checked-out commit, which
``scripts/modal_target.py`` makes, so that nothing Git does not track at that
commit is uploaded, and refuses to run otherwise.

It exits with 0 only once it has confirmed that no app of its session runs.
Whenever that is not known, the session stays open in the ledger and the commands
to check and stop are printed.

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

import slm_ocr
import slm_ocr_modal
import slm_ocr_worker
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
    LIST_APPS,
    Admitted,
    ModalApp,
    NotStoppedError,
    check_limit,
    ephemeral_run,
    launch,
    not_stopped,
    printer,
    retrying,
    stop_app_by_id,
)
from slm_ocr_modal.target import images
from slm_ocr_modal.target.settings import SettingsError

# The app refuses documents this long before the launcher stops it (C181).
STOP_BEFORE = timedelta(minutes=3)

# The session's Dict of jobs is this followed by the ledger's session ID (C174).
DICT_PREFIX = f"{apps.APP_NAME}-jobs-"
# Whose apps the record of `modal app list` holds: this project's alone.
APP_PREFIX = "slm-ocr-"
# Said of a target that could not be stopped.
_STILL_SERVING = (
    "From its deadline it takes no document, but a request can still start a "
    "container until it is stopped."
)

# The file at the root of an export, which holds its commit.
EXPORT_MARKER = ".slm-ocr-export"
# How long, and how often, what a deploy that did not return may have published is
# looked for.
_DEPLOY_LOOK_SECONDS = 60
_DEPLOY_LOOK_EVERY_SECONDS = 5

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
        stop_app_by_id(app_id)

    def app_list(self) -> list[AppRow]:
        # Without what makes the client colour its JSON, which then cannot be
        # read.
        environment = {
            name: value
            for name, value in os.environ.items()
            if name not in ("FORCE_COLOR", "TTY_COMPATIBLE")
        }
        done = subprocess.run(  # noqa: S603 - a fixed command
            [*self._cli, "app", "list", "--json"],
            capture_output=True,
            text=True,
            timeout=60,
            check=True,
            env=environment | {"TERM": "dumb"},
            # A Ctrl-C that the launcher drops must not end the child either.
            start_new_session=True,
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


def exported_commit() -> str:
    """The commit that what would be uploaded is an export of. Refused unless
    every package that is uploaded was loaded from such an export."""
    root = images.CHECKOUT.resolve()
    marker = root / EXPORT_MARKER
    packages = (slm_ocr, slm_ocr_worker, slm_ocr_modal)
    if not marker.is_file() or not all(
        Path(str(package.__file__)).resolve().is_relative_to(root)
        for package in packages
    ):
        raise RefusedError(
            "refused: what would be uploaded is not an export of a commit. Run this "
            "with `just modal-target`, which makes one."
        )
    return marker.read_text("ascii").strip()


def say_what_is_not_uploaded(repository: Path, say: Callable[[str], None]) -> None:
    """Name the changes of ``repository`` that are in no commit, so that none is
    taken to run."""
    status = _git(repository, "status", "--porcelain", "--untracked-files=all")
    if changes := status.stdout.splitlines():
        say("not committed, and so not in this session:\n" + "\n".join(changes))


def check_deployable(repository: Path, commit: str) -> None:
    """Refuse to deploy ``commit``, which is to be uploaded (D17): from a
    checkout with uncommitted changes or that has moved off it, or unless it is
    on ``origin``'s ``main``, as last fetched, or a release."""
    try:
        current = clean_commit(repository)
    except UncommittedChangesError as error:
        raise RefusedError(f"refused: {error}") from None
    if current != commit:
        raise RefusedError(
            "refused: the checkout has moved since the commit was exported"
        )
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


def _delete_command(jobs_dict: str) -> str:
    return f"uv run modal dict delete {jobs_dict}"


def _not_stopped(app: str) -> NotStoppedError:
    """For the deployed app ``app``."""
    return not_stopped(apps.APP_NAME, app, _STILL_SERVING)


class _StillListedError(Exception):
    """The app list still shows an app of the session as not stopped."""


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
        monotonic: Callable[[], float] = time.monotonic,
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
        self._monotonic = monotonic
        # Whether a start or a deploy of the app has been asked for, and Modal's
        # ID of it, once it is known.
        self._started = False
        self._deploying = False
        self._app_id: str | None = None
        self.left_behind = False
        """Whether something of the session is left, or may be, that the ledger
        does not say."""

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
            served = (
                self._deployed(app, session)
                if self._deploy
                else ephemeral_run(
                    app.run(session),
                    self.name,
                    session,
                    app_id=lambda: self._remember(app.app_id),
                    sleep=self._sleep,
                    stop=self._control.stop_app,
                    note=_STILL_SERVING,
                )
            )
            self._started = True
            with served as urls:
                yield urls
        finally:
            session.hold_interrupts()
            # After the app has stopped, so that nothing writes to it (C174).
            self._delete(jobs_dict, session.say)
            self._confirm_stopped(session.say)

    def _remember(self, app_id: str | None) -> str | None:
        self._app_id = app_id
        return app_id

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
    def _deployed(self, app: SessionApp, session: Admitted) -> Generator[Sequence[str]]:
        self._deploying = True
        try:
            urls = app.deploy()
        except BaseException as error:
            # It may have been published all the same, or still be.
            session.hold_interrupts()
            self._stop_what_was_deployed(type(error).__name__, session.say)
            raise
        self._remember(app.app_id)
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

        if not retrying(stop, f"stopping {self.name}", say, self._sleep):
            raise _not_stopped(self.name)

    def _stop_what_was_deployed(self, failure: str, say: Callable[[str], None]) -> None:
        """Look for what a deploy that did not return may have published, and stop
        it. Unless it is found, nothing is confirmed, as a publish may still be on
        its way. ``failure`` names the type of what the deploy raised, which is
        said here, as the error of an unconfirmed stop takes its place."""
        say(
            f"the deploy did not return ({failure}): looking for "
            f"{_DEPLOY_LOOK_SECONDS} s for what it may have published"
        )
        until = self._monotonic() + _DEPLOY_LOOK_SECONDS
        while True:
            # No other was deployed when the session started, so what is found is
            # this one.
            try:
                found = self._control.find_deployed(self.name)
            except Exception as error:
                say(f"looking for {self.name} failed ({type(error).__name__})")
                found = None
            if found is not None:
                self._stop(found, say)
                say("stopped what the deploy had published")
                return
            if self._monotonic() >= until:
                break
            self._sleep(_DEPLOY_LOOK_EVERY_SECONDS)
        raise not_stopped(
            self.name,
            self.name,
            "Nothing deployed was found, but a publish may still be on its way: "
            "look again before the session is ended.",
        )

    def _delete(self, jobs_dict: str, say: Callable[[str], None]) -> None:
        if retrying(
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

    def _confirm_stopped(self, say: Callable[[str], None]) -> None:
        """Read the app list until it shows nothing of this session running, and
        print this project's apps. Raises ``NotStoppedError`` if an app was asked
        for and that is not confirmed."""
        rows: Sequence[AppRow] | None = None

        def look() -> None:
            nonlocal rows
            rows = self._control.app_list()
            if self._started and any(map(self._running, rows)):
                raise _StillListedError

        confirmed = retrying(
            look, "confirming that no app of this session runs", say, self._sleep
        )
        if rows is None:
            say(f"the app list could not be read: run `{LIST_APPS}`")
            self.left_behind = True
        else:
            say(f"`{LIST_APPS}`, this project's apps:")
            for row in rows:
                say(f"  {row.app_id} {row.description} {row.state}, tasks {row.tasks}")
            if not rows:
                say("  none")
        if self._started and not confirmed:
            stop = self.name if self._deploying else self._app_id
            raise _not_stopped(stop or "<the ID in the app list>")

    def _running(self, row: AppRow) -> bool:
        """Whether ``row`` is, or may be, an app of this session that is not
        stopped."""
        if row.description != self.name or row.state == "stopped":
            return False
        if row.app_id == self._app_id:
            return True
        if self._deploying:
            # One deployed app at a time is this project's: the session's own.
            return row.state == "deployed" or (
                self._app_id is None and row.state.startswith("initializing")
            )
        # Another's is its own session's concern, once this one's ID is known.
        return self._app_id is None and row.state != "deployed"


def _clean_up_earlier(
    control: ControlPlane,
    guard: Guard,
    say: Callable[[str], None],
    sleep: Callable[[float], None],
) -> bool:
    """Delete the Dicts of the sessions that are over, and say which sessions may
    still have an app running. Answers whether a Dict of an earlier session may
    be left."""
    left = False
    try:
        names = control.dict_names()
    except Exception as error:
        say(
            f"the Dicts could not be listed ({type(error).__name__}): those of "
            "earlier sessions are left"
        )
        names = ()
        left = True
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
            if retrying(
                partial(control.delete_dict, name),
                f"deleting the Dict {name}",
                say,
                sleep,
            ):
                say(f"deleted the Dict {name}, of a session that is over")
            else:
                left = True
                say(
                    f"the Dict {name}, of a session that is over, could not be "
                    f"deleted: delete it with `{_delete_command(name)}`"
                )
    return left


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
    repository: Path,
    uploads: Callable[[], str] = exported_commit,
    control_plane: ControlPlane | None = None,
    build: Builder = modal_target,
    files: Callable[[Path], images.Files] = images.local_files,
    ledger: Path | None = None,
    summary: Callable[[datetime], CostSummary] = modal_summary,
    clock: Callable[[], datetime] | None = None,
    sleep: Callable[[float], None] = time.sleep,
    monotonic: Callable[[], float] = time.monotonic,
) -> int:
    """Run one session of the app that ``uploads`` says the commit of, from the
    checkout ``repository``. It exits with 0 once the session has ended, its app
    confirmed stopped and nothing left on Modal; 1 if it was refused, failed,
    left something, or cannot tell; 2 for a wrong command line or setting."""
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
        commit = uploads()
        say(f"this session uploads commit {commit[:12]} and nothing that is not in it")
        if options.deploy:
            check_deployable(repository, commit)
        else:
            say_what_is_not_uploaded(repository, say)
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
            left = _clean_up_earlier(control, guard, say, sleep)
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
                monotonic=monotonic,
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
    return 1 if left or target.left_behind else 0
