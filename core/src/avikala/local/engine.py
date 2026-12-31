"""The local engine: what starts it, what it needs, and its life.

``running`` starts ``llama-server`` for a recogniser profile on a free port of
this computer, with a key and a name of its own, and ends it when the block is
left, however it is left. ``supervise`` ends it too if this process dies, and
this process ends it if the supervisor does. On Linux the kernel ends it with its
supervisor; macOS has no such signal, so there an engine outlives only the case
where the supervisor and this process are both killed outright.
"""

import json
import math
import os
import platform
import secrets
import shlex
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Callable, Generator, Sequence
from contextlib import AbstractContextManager, contextmanager, suppress
from dataclasses import dataclass
from pathlib import Path

import httpx
from pydantic import SecretStr

from avikala.local import files
from avikala.local.pins import PINS, DecisionModel, PinnedFile, Pins, Recogniser
from avikala.pipeline import models
from avikala.pipeline.config import PipelineConfig
from avikala.pipeline.documents import DocumentConfig
from avikala.pipeline.profiles import RecogniserProfile, load_profile

DEFAULT_PROFILE = "paddleocr-vl-1.8"
"""The recogniser the local engine reads with when no profile is named."""

# The loopback address only.
HOST = "127.0.0.1"
PORT = 18080
"""The port of ``just mac-engine``. ``running`` takes a free one."""

SLOTS = 2
"""The requests the engine takes at once; ``parse`` sends no more, so that none
waits in its queue past the client's read timeout."""

REQUEST_SECONDS = 1800
"""How long a recognition request may take: a local engine takes its time."""

START_SECONDS = 600.0
"""How long the engine is given to be ready."""

# C59's bound: the largest image a page becomes, this much for the prompt and
# the profile's token limit, rounded up to a multiple of this.
_PROMPT_TOKENS = 256
_CONTEXT_STEP = 4096

DECIDER_SETTINGS = (
    "--threads", "4",
    "--parallel", "1",
    # A question is read in one batch, so the batches hold the context.
    "--ctx-size", "8192",
    "--batch-size", "8192",
    "--ubatch-size", "8192",
    "--n-gpu-layers", "999",
    "--cache-ram", "0",
)  # fmt: skip
"""The decision model's settings that can change an answer, as it was tested:
one question at a time. A change of any of them needs a new test, and changes
the stamp of an answer."""

# Beside the engine's files, held while an engine runs from them.
_LOCK = "engine.lock"

# The engine reads a setting from a variable of these prefixes when the command
# line does not give it.
_ENGINE_VARIABLES = ("LLAMA_", "MTMD_", "GGML_")

# The supervisor takes its modules from where this interpreter has them, the
# user's own packages among them, where `pip install --user` puts this one: not
# from the current folder (`-P`), and nothing from `PYTHON*` variables (`-E`).
SUPERVISOR = (sys.executable, "-E", "-P", "-m", "avikala.local.supervise")

# How long the supervisor has to end the engine before it is killed itself.
_STOP_SECONDS = 30.0


class LocalEngineError(Exception):
    """Why the local engine cannot be used, and what to do, for the person who
    asked."""


class StartCancelledError(LocalEngineError):
    """The engine was not waited for: whoever started it no longer wants it."""


@dataclass(frozen=True)
class Local:
    """What the local engine is, and where it is kept."""

    pins: Pins = PINS
    cache: Path | None = None
    """``None`` for ``cache_dir()``."""

    layout_files: Sequence[models.ModelFile] = models.LAYOUT_FILES
    """The files of the layout model, which a two-stage parse needs too."""

    @property
    def directory(self) -> Path:
        return self.cache or cache_dir()

    def weights_directory(self, model: Recogniser | DecisionModel) -> Path:
        return self.directory / model.directory / model.revision

    @property
    def decider(self) -> DecisionModel:
        """The model that says what kind a document is."""
        if self.pins.decider is None:
            raise LocalEngineError("there is no model for the kind of a document")
        return self.pins.decider

    def installed_decider(self) -> list[tuple[PinnedFile, Path]]:
        """The files of the engine for the decision model, with where each is."""
        model = self.decider
        return [
            (self.pins.engine, self.directory / self.pins.engine.name),
            (model.weights, self.weights_directory(model) / model.weights.name),
        ]

    def installed(self, name: str) -> list[tuple[PinnedFile, Path]]:
        """The files of the engine for profile ``name``, with where each is."""
        recogniser = self.pins.recognisers[name]
        weights = self.weights_directory(recogniser)
        return [
            (self.pins.engine, self.directory / self.pins.engine.name),
            (recogniser.weights, weights / recogniser.weights.name),
            (recogniser.projector, weights / recogniser.projector.name),
        ]


def with_options(command: str, name: str, models_dir: Path | None = None) -> str:
    """``command``, naming profile ``name`` where it has to, and the folder of
    the layout model where one was given."""
    if name != DEFAULT_PROFILE:
        command += f" --profile {name}"
    if models_dir is not None:
        command += f" --models-dir {quoted(models_dir)}"
    return command


def quoted(path: Path) -> str:
    """``path`` as one word of a command, for the shell of this system."""
    if sys.platform == "win32":
        return subprocess.list2cmdline([str(path)])
    return shlex.quote(str(path))


def cache_dir() -> Path:
    return models.cache_folder("mac-engine")


def physical_memory() -> int:
    """The memory of this computer, in bytes."""
    return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")


def unsupported(local: Local, name: str) -> str | None:
    """Why the local engine for profile ``name`` cannot run on this computer, or
    ``None`` if it can."""
    if (reason := _other_machine(local)) is not None:
        return reason
    return _short_of_memory(name, local.pins.recognisers[name].memory_gib)


def unsupported_decider(local: Local) -> str | None:
    """Why the local engine for the decision model cannot run on this computer,
    or ``None`` if it can."""
    if (reason := _other_machine(local)) is not None:
        return reason
    return _short_of_memory("the kind of a document", local.decider.memory_gib)


def _other_machine(local: Local) -> str | None:
    system, machine = platform.system(), platform.machine()
    if (system, machine) == local.pins.platform:
        return None
    wanted_system, wanted_machine = local.pins.platform
    wanted = (
        "an Apple-silicon Mac"
        if (wanted_system, wanted_machine) == ("Darwin", "arm64")
        else f"{wanted_system} on {wanted_machine}"
    )
    return (
        f"there is a local engine for {wanted} only, and this is {system} on {machine}"
    )


def _short_of_memory(what: str, needed: int) -> str | None:
    have = physical_memory()
    if have < needed * 2**30:
        return (
            f"the local engine for {what} needs a computer with at least {needed} "
            f"GiB of memory, and this one has {have / 2**30:.0f} GiB"
        )
    return None


def check_installed(local: Local, name: str) -> None:
    """Raise ``LocalEngineError`` unless each file of the engine for profile
    ``name`` is there, with its size and SHA-256."""
    _check(local.installed(name))


def check_decider_installed(local: Local) -> None:
    """``check_installed``, of the decision model."""
    _check(local.installed_decider())


def _check(installed: list[tuple[PinnedFile, Path]]) -> None:
    for pinned, path in installed:
        if not path.is_file():
            problem = f"{path} is missing"
        elif not files.matches(path, pinned):
            problem = f"{path} does not have the size and SHA-256 it should"
        else:
            continue
        raise LocalEngineError(f"the local engine is not set up: {problem}")


def environment(cache: Path) -> dict[str, str]:
    """This process's environment without the engine's variables, and with the
    engine's own cache in ours."""
    kept = {
        name: value
        for name, value in os.environ.items()
        if not name.startswith(_ENGINE_VARIABLES)
    }
    return kept | {"LLAMA_CACHE": str(cache / "llama-cache")}


def _context_per_slot(profile: RecogniserProfile) -> int:
    """The context one request needs at most (C59)."""
    geometry = profile.geometry
    # A page's longer side is at most the cap, so no page image is larger than a
    # square at the cap, and no image the client sends than `max_pixels`.
    cap = DocumentConfig().max_long_side
    if cap * cap > geometry.max_pixels:
        image = geometry.max_pixels // geometry.multiple**2
    else:
        width, height = geometry.resized(cap, cap)
        image = width * height // geometry.multiple**2
    needed = image + _PROMPT_TOKENS + profile.max_tokens
    return math.ceil(needed / _CONTEXT_STEP) * _CONTEXT_STEP


def engine_command(
    name: str,
    profile: RecogniserProfile,
    *,
    server: Path,
    directory: Path,
    pins: Pins = PINS,
    port: int = PORT,
) -> list[str]:
    """The command that serves the recogniser of profile ``name``, whose pinned
    files are in ``directory``, with the settings that match ``profile`` (C65)."""
    recogniser = pins.recognisers[name]
    geometry = profile.geometry
    # One image token covers a square of this side.
    token = geometry.multiple**2
    command = [
        str(server),
        "--model", str(directory / recogniser.weights.name),
        "--mmproj", str(directory / recogniser.projector.name),
        "--alias", recogniser.served_as,
        "--parallel", str(SLOTS),
        # The engine divides its context among the slots.
        "--ctx-size", str(SLOTS * _context_per_slot(profile)),
        # Never lower the context, or anything else, to fit the memory there is.
        "--fit", "off",
        # The client has resized each image; the engine is not to again.
        "--image-min-tokens", str(geometry.min_pixels // token),
        "--image-max-tokens", str(geometry.max_pixels // token),
        "--no-cache-prompt",
        "--cache-ram", "0",
        "--host", HOST,
        "--port", str(port),
        "--no-webui",
        "--offline",
        # By default any web page open in a browser may call the engine, and
        # read what it is working on.
        "--cors-origins", "localhost",
        "--no-slots",
    ]  # fmt: skip
    if (template := profile.sampling.chat_template_kwargs) is not None:
        # Off at the server as well as in each request.
        command += [
            "--chat-template-kwargs",
            json.dumps(template.model_dump(), separators=(",", ":")),
        ]
    return command


def decider_command(*, server: Path, weights: Path, port: int) -> list[str]:
    """The command that serves the decision model whose file is ``weights``."""
    return [
        str(server),
        "--model", str(weights),
        *DECIDER_SETTINGS,
        # Never lower anything to fit the memory there is.
        "--fit", "off",
        "--host", HOST,
        "--port", str(port),
        "--no-webui",
        "--offline",
        # As for a recogniser: no web page may ask it, or see what it is asked.
        "--cors-origins", "localhost",
        "--no-slots",
    ]  # fmt: skip


def parse_flags(local: Local, name: str) -> dict[str, str]:
    """What a parse with the local engine for profile ``name`` is set to, by the
    flag of ``avikala parse``. The address and the key are the running engine's,
    which ``connected`` puts in their place."""
    recogniser = local.pins.recognisers.get(name)
    return {
        "--engine-url": f"http://{HOST}:{PORT}",
        "--model": recogniser.served_as if recogniser else name,
        "--profile": name,
        "--concurrency": str(SLOTS),
        "--read-timeout": str(REQUEST_SECONDS),
        "--overall-timeout": str(REQUEST_SECONDS),
    }


def connected(config: PipelineConfig, running: "RunningEngine") -> PipelineConfig:
    """``config`` with the address and the key of ``running``."""
    headers = {"Authorization": SecretStr(f"Bearer {running.key}")}
    at = {"base_url": running.url, "headers": headers}
    return config.model_copy(update={"engine": config.engine.model_copy(update=at)})


def free_port() -> int:
    """A port of the loopback address that nothing listens on now."""
    with socket.socket() as bound:
        bound.bind((HOST, 0))
        return bound.getsockname()[1]


@dataclass(eq=False)
class RunningEngine:
    """An engine that answers."""

    url: str
    key: str
    """What a request has to carry, as ``Authorization: Bearer <key>``."""

    log: Path
    """What the engine writes. It is removed if all went well."""

    process: "subprocess.Popen[bytes]"
    failed: bool = False
    """Set it to keep the log."""

    def stopped(self) -> bool:
        """Whether the engine has ended by itself."""
        return self.process.poll() is not None


def running(
    local: Local,
    name: str,
    *,
    timeout: float,
    max_tokens: int | None = None,
    cancelled: threading.Event | None = None,
) -> AbstractContextManager[RunningEngine]:
    """The engine for profile ``name``, whose files ``check_installed`` has
    passed, started on a free port and ready within ``timeout`` seconds.

    Raises ``LocalEngineError``. The engine is ended when the block is left, and
    as soon as its supervisor is gone, however that happens. A fork of this
    process that leaves the block leaves the engine alone. Setting ``cancelled``,
    from another thread, ends the wait for the engine with
    ``StartCancelledError``.
    """
    profile = load_profile(name)
    if max_tokens is not None:  # The context has to hold the longer answer.
        profile = profile.model_copy(update={"max_tokens": max_tokens})
    recogniser = local.pins.recognisers[name]

    def command(server: Path, port: int) -> list[str]:
        written = engine_command(
            name,
            profile,
            server=server,
            directory=local.weights_directory(recogniser).absolute(),
            pins=local.pins,
            port=port,
        )
        # The names go in a variable instead, which another user cannot read.
        alias = written.index("--alias")
        del written[alias : alias + 2]
        return written

    return _serving(
        local,
        recogniser.served_as,
        command,
        timeout=timeout,
        longer="--wait-ready gives it longer",
        cancelled=cancelled,
    )


def running_decider(
    local: Local, *, timeout: float
) -> AbstractContextManager[RunningEngine]:
    """``running``, for the decision model, whose files
    ``check_decider_installed`` has passed. It runs alone: not beside another of
    these, or one that reads."""
    model = local.decider

    def command(server: Path, port: int) -> list[str]:
        weights = local.weights_directory(model).absolute() / model.weights.name
        return decider_command(server=server, weights=weights, port=port)

    return _serving(local, model.served_as, command, timeout=timeout, alone=True)


@contextmanager
def _locked(directory: Path, *, alone: bool) -> Generator[tuple[int, ...]]:
    """Hold the lock of the engine's folder, shared with other readers, or
    ``alone``. Nothing waits for it. Yields what the supervisor is to hold too,
    so that the lock lasts as long as its engine. Where there can be no lock, a
    reader starts without one, and the engine that runs alone not at all."""
    if sys.platform == "win32":  # pragma: no cover - there is no engine there
        yield ()
        return
    import fcntl

    descriptor: int | None = None
    try:
        descriptor = os.open(directory / _LOCK, os.O_RDWR | os.O_CREAT, 0o600)
    except OSError as error:
        if alone:
            raise _no_lock(error) from None
    if descriptor is None:  # As in a folder or a home that cannot be written.
        yield ()
        return
    owner = os.getpid()
    try:
        try:
            how = fcntl.LOCK_EX if alone else fcntl.LOCK_SH
            fcntl.flock(descriptor, how | fcntl.LOCK_NB)
        except BlockingIOError:
            raise LocalEngineError(
                "another engine of avikala is running on this computer; try again "
                "when it has ended"
            ) from None
        except OSError as error:  # A file system with no locks.
            if alone:
                raise _no_lock(error) from None
        yield (descriptor,)
    finally:
        if os.getpid() == owner:  # A fork's copy is only closed.
            with suppress(OSError):
                fcntl.flock(descriptor, fcntl.LOCK_UN)
        os.close(descriptor)


def _no_lock(error: OSError) -> LocalEngineError:
    return LocalEngineError(
        "the engine's folder cannot be locked, so it cannot be told that no other "
        f"engine runs: {error}"
    )


class _Terminated(BaseException):
    """SIGTERM, while an engine was being made ready to start."""


@contextmanager
def _cleared_on_termination() -> Generator[None]:
    """Within the block, SIGTERM unwinds it, so that what was made for an engine
    is removed, and then ends this process as it would have. Only in the main
    thread, where alone it can be arranged, and only where the program has not
    said itself what the signal does."""
    if (
        threading.current_thread() is not threading.main_thread()
        or signal.getsignal(signal.SIGTERM) != signal.SIG_DFL
    ):
        yield
        return

    def terminated(number: int, frame: object) -> None:
        raise _Terminated

    signal.signal(signal.SIGTERM, terminated)
    try:
        yield
    except _Terminated:
        signal.signal(signal.SIGTERM, signal.SIG_DFL)
        os.kill(os.getpid(), signal.SIGTERM)
        raise  # Not reached: the signal has ended the process.
    finally:
        signal.signal(signal.SIGTERM, signal.SIG_DFL)


@contextmanager
def _serving(
    local: Local,
    served_as: str,
    command_for: Callable[[Path, int], list[str]],
    *,
    timeout: float,
    alone: bool = False,
    longer: str | None = None,
    cancelled: threading.Event | None = None,
) -> Generator[RunningEngine]:
    """The engine that ``command_for`` its program and port serves, under the
    name ``served_as``."""
    # Whole, as the engine runs in a folder of its own.
    directory = local.directory.absolute()
    with (
        _locked(directory, alone=alone) as held,
        _supervised(
            local,
            directory,
            served_as,
            command_for,
            held,
            timeout=timeout,
            longer=longer,
            cancelled=cancelled,
        ) as engine,
    ):
        yield engine


def _started(
    local: Local,
    directory: Path,
    served_as: str,
    command_for: Callable[[Path, int], list[str]],
    held: tuple[int, ...],
) -> tuple[RunningEngine, Path, str]:
    """The supervisor started, as the engine that will answer, the folder it runs
    in and the name it was given. Nothing is left behind if it cannot be, or
    SIGTERM comes meanwhile."""
    key = secrets.token_urlsafe(32)
    # A name that only this engine is given, so that what answers can be told
    # from any other server that has taken the port.
    own_name = f"avikala-{secrets.token_hex(16)}"
    with _cleared_on_termination():
        unpacked = Path(tempfile.mkdtemp(dir=directory, prefix="run-"))
        log: Path | None = None
        try:
            files.unpack(directory / local.pins.engine.name, unpacked)
            server = unpacked / local.pins.server
            if not server.is_file():
                raise LocalEngineError(
                    f"{local.pins.server} is not in {local.pins.engine.name}"
                )
            descriptor, log_name = tempfile.mkstemp(
                dir=directory, prefix="engine-", suffix=".log"
            )
            os.close(descriptor)
            log = Path(log_name)
            port = free_port()  # Now, so that it is free for as short as can be.
            command = command_for(server, port)
            variables = {
                "LLAMA_API_KEY": key,
                "LLAMA_ARG_ALIAS": f"{served_as},{own_name}",
            }
            # In a session of its own, so that Ctrl-C reaches this process alone,
            # which then ends the engine.
            process = subprocess.Popen(  # noqa: S603 - this interpreter, a checked file
                [*SUPERVISOR, str(log), str(unpacked), *command],
                stdin=subprocess.PIPE,
                env=environment(directory) | variables,
                start_new_session=True,
                pass_fds=held,
            )  # fmt: skip
        except BaseException:
            shutil.rmtree(unpacked, ignore_errors=True)
            if log is not None:
                log.unlink(missing_ok=True)
            raise
    engine = RunningEngine(f"http://{HOST}:{port}", key, log, process)
    return engine, unpacked, own_name


@contextmanager
def _supervised(
    local: Local,
    directory: Path,
    served_as: str,
    command_for: Callable[[Path, int], list[str]],
    held: tuple[int, ...],
    *,
    timeout: float,
    longer: str | None,
    cancelled: threading.Event | None,
) -> Generator[RunningEngine]:
    """The engine started, ready and, when the block is left, ended."""
    owner = os.getpid()
    engine, unpacked, own_name = _started(
        local, directory, served_as, command_for, held
    )
    process, log = engine.process, engine.log
    watcher = threading.Thread(target=_end_group_after, args=(process,), daemon=True)
    watcher.start()
    ended_well = False
    try:
        _wait_until_ready(engine, own_name, timeout, longer, cancelled)
        yield engine
        ended_well = not (engine.failed or engine.stopped())
    except StartCancelledError:
        ended_well = True  # Nothing went wrong, so there is no log to keep.
        raise
    finally:
        if os.getpid() != owner:
            # A fork: the engine, its folder and its log are its parent's. It
            # closes its own copy of the supervisor's input, which would else
            # keep the engine from ending when the parent closes its own.
            assert process.stdin is not None  # noqa: S101 - it was asked for
            process.stdin.close()
        else:
            _stop(process)
            watcher.join(_STOP_SECONDS)
            # The supervisor removes it, unless it was killed.
            shutil.rmtree(unpacked, ignore_errors=True)
            if ended_well:
                log.unlink(missing_ok=True)


def _answers(client: httpx.Client, url: str) -> bool:
    with suppress(httpx.HTTPError):
        return client.get(f"{url}/health").is_success
    return False


def _wait_until_ready(
    engine: RunningEngine,
    own_name: str,
    timeout: float,
    longer: str | None,
    cancelled: threading.Event | None,
) -> None:
    """Return once the engine that was started answers, and no other server:
    one that gives ``own_name`` back."""
    deadline = time.monotonic() + timeout
    other = False
    with httpx.Client(trust_env=False, timeout=5) as client:
        while True:
            if cancelled is not None and cancelled.is_set():
                raise StartCancelledError("the local engine's start was cancelled")
            stopped = engine.stopped()
            if _answers(client, engine.url):
                with suppress(httpx.HTTPError):
                    named = client.get(
                        f"{engine.url}/v1/models",
                        headers={"Authorization": f"Bearer {engine.key}"},
                    )
                    if named.is_success and own_name in named.text and not stopped:
                        return
                    other = True
            late = time.monotonic() > deadline
            if (stopped or late) and other:
                raise LocalEngineError(
                    f"another program answers on {engine.url} in place of the local "
                    "engine, and no page was sent to it; run the command again"
                )
            if stopped:
                raise LocalEngineError(
                    "the local engine stopped while it started, for want of memory "
                    f"or another reason it has written to {engine.log}"
                )
            if late:
                hint = f" ({longer})" if longer else ""
                raise LocalEngineError(
                    f"the local engine was not ready within {timeout:g} seconds"
                    f"{hint}; what it wrote is in {engine.log}"
                )
            time.sleep(0.2)


def _kill_group(leader: int) -> None:
    """Kill what is left of the group that the supervisor leads, the engine
    among it."""
    with suppress(OSError):  # Nothing is left of it.
        os.killpg(leader, signal.SIGKILL)


def _end_group_after(process: "subprocess.Popen[bytes]") -> None:
    """Once the supervisor is gone, however it went, so is the engine."""
    process.wait()
    _kill_group(process.pid)


def _stop(process: "subprocess.Popen[bytes]") -> None:
    if process.stdin is not None:  # pragma: no branch
        # The supervisor may have ended already.
        with suppress(BrokenPipeError):
            process.stdin.close()
    if sys.is_finalizing():
        _wait_at_shutdown(process)
        return
    try:
        process.wait(timeout=_STOP_SECONDS)
    except subprocess.TimeoutExpired:
        _kill_group(process.pid)
        # Gone at once, unless the system cannot end it, and then no wait would.
        with suppress(subprocess.TimeoutExpired):
            process.wait(timeout=_STOP_SECONDS)


def _wait_at_shutdown(process: "subprocess.Popen[bytes]") -> None:
    """The rest of ``_stop`` while the interpreter shuts down, as when a generator
    that was left inside ``running`` is finalised. The thread of
    ``_end_group_after`` is frozen by then, and may hold the lock that
    ``process.wait`` needs, so the system is asked."""
    if process.returncode is not None:  # That thread saw it end, and did the rest.
        return
    deadline = time.monotonic() + _STOP_SECONDS
    with suppress(ChildProcessError):  # That thread's wait has taken its end.
        while (
            os.waitpid(process.pid, os.WNOHANG) == (0, 0)
            and time.monotonic() <= deadline
        ):
            time.sleep(0.05)
    _kill_group(process.pid)
