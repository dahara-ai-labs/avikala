"""The local engine: what starts it, what it needs, and its life.

``running`` starts ``llama-server`` for a recogniser profile on a free port of
this computer, with a key and a name of its own, and ends it when the block is
left, however it is left. ``supervise`` ends it too if this process dies, and
this process ends it if the supervisor does. On Linux and on Windows the system
ends it with its supervisor; macOS has nothing of the kind, so there an engine
outlives only the case where the supervisor and this process are both killed
outright.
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
from collections.abc import Generator, Sequence
from contextlib import contextmanager, suppress
from dataclasses import dataclass, field
from pathlib import Path

import httpx
from pydantic import SecretStr

from avikala.local import files
from avikala.local.pins import (
    BUILDS,
    PINS,
    PinnedFile,
    Pins,
    Recogniser,
    pins_here,
)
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

# The engine reads a setting from a variable of these prefixes when the command
# line does not give it.
_ENGINE_VARIABLES = ("LLAMA_", "MTMD_")

# The computers there is a build for, as they are named to the person.
_COMPUTERS = "an Apple-silicon Mac, Windows (x64 or Arm64) and Linux (x64 or Arm64)"

# What of the fitted memory may be kept from a system other than macOS, by its
# firmware and by graphics that have no memory of their own. macOS tells all of it.
_KEPT_FROM_THE_SYSTEM = 2**30

# How long the supervisor has to end the engine before it is killed itself.
_STOP_SECONDS = 30.0

# The supervisor is kept from the terminal's Ctrl-C, which is for this process to
# take: elsewhere by a session of its own, on Windows by a group of its own.
if sys.platform == "win32":  # pragma: no cover - Windows alone
    _APART = subprocess.CREATE_NEW_PROCESS_GROUP
else:
    _APART = 0


class LocalEngineError(Exception):
    """Why the local engine cannot be used, and what to do, for the person who
    asked."""


class StartCancelledError(LocalEngineError):
    """The engine was not waited for: whoever started it no longer wants it."""


@dataclass(frozen=True)
class Local:
    """What the local engine is, and where it is kept."""

    pins: Pins = field(default_factory=pins_here)
    """By default those for this computer."""

    cache: Path | None = None
    """``None`` for ``cache_dir()``."""

    layout_files: Sequence[models.ModelFile] = models.LAYOUT_FILES
    """The files of the layout model, which a two-stage parse needs too."""

    @property
    def directory(self) -> Path:
        return self.cache or cache_dir()

    def weights_directory(self, recogniser: Recogniser) -> Path:
        return self.directory / recogniser.directory / recogniser.revision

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
    # On a Mac the folder keeps the name it has had, so that nothing that is
    # there is downloaded again.
    return models.cache_folder("mac-engine" if sys.platform == "darwin" else "engine")


def physical_memory() -> int:
    """The memory of this computer, in bytes: on Windows what is fitted, and
    elsewhere what the system says it has."""
    if sys.platform == "win32":  # pragma: no cover - measured on Windows alone
        return _windows_memory()
    return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")


def _windows_memory() -> int:  # pragma: no cover - Windows alone
    import ctypes

    kilobytes = ctypes.c_ulonglong()
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)  # pyright: ignore
    installed = kernel32.GetPhysicallyInstalledSystemMemory  # pyright: ignore
    if not installed(ctypes.byref(kilobytes)):
        raise ctypes.WinError(ctypes.get_last_error())  # pyright: ignore
    return kilobytes.value * 1024


def unsupported(local: Local, name: str) -> str | None:
    """Why the local engine for profile ``name`` cannot run on this computer, or
    ``None`` if it can."""
    system, machine = platform.system(), platform.machine()
    if (system, machine) != local.pins.platform:
        wanted_system, wanted_machine = local.pins.platform
        wanted = (
            _COMPUTERS
            if local.pins.platform in BUILDS
            else f"{wanted_system} on {wanted_machine}"
        )
        return (
            f"there is a local engine for {wanted} only, and this is {system} on "
            f"{machine}"
        )
    needed = local.pins.recognisers[name].memory_gib
    have = physical_memory()
    kept = 0 if system == "Darwin" else _KEPT_FROM_THE_SYSTEM
    if have < needed * 2**30 - kept:
        return (
            f"the local engine for {name} needs a computer with at least {needed} "
            f"GiB of memory, and this one has {have / 2**30:.0f} GiB"
        )
    return None


def check_installed(local: Local, name: str) -> None:
    """Raise ``LocalEngineError`` unless each file of the engine for profile
    ``name`` is there, with its size and SHA-256."""
    for pinned, path in local.installed(name):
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


@contextmanager
def running(
    local: Local,
    name: str,
    *,
    timeout: float,
    max_tokens: int | None = None,
    cancelled: threading.Event | None = None,
) -> Generator[RunningEngine]:
    """The engine for profile ``name``, whose files ``check_installed`` has
    passed, started on a free port and ready within ``timeout`` seconds.

    Raises ``LocalEngineError``. The engine is ended when the block is left, and
    as soon as its supervisor is gone, however that happens. Setting
    ``cancelled``, from another thread, ends the wait for the engine with
    ``StartCancelledError``.
    """
    profile = load_profile(name)
    if max_tokens is not None:  # The context has to hold the longer answer.
        profile = profile.model_copy(update={"max_tokens": max_tokens})
    recogniser = local.pins.recognisers[name]
    key = secrets.token_urlsafe(32)
    # A name that only this engine is given, so that what answers can be told
    # from any other server that has taken the port.
    own_name = f"avikala-{secrets.token_hex(16)}"
    directory = local.directory
    unpacked = Path(tempfile.mkdtemp(dir=directory, prefix="run-"))
    try:
        files.unpack(directory / local.pins.engine.name, unpacked)
        server = unpacked / local.pins.server
        if not server.is_file():
            raise LocalEngineError(
                f"{local.pins.server} is not in {local.pins.engine.name}"
            )
    except BaseException:
        shutil.rmtree(unpacked, ignore_errors=True)
        raise
    descriptor, log_name = tempfile.mkstemp(
        dir=directory, prefix="engine-", suffix=".log"
    )
    os.close(descriptor)
    log = Path(log_name)
    port = free_port()  # Now, so that it is free for as short a time as can be.
    command = engine_command(
        name,
        profile,
        server=server,
        directory=local.weights_directory(recogniser),
        pins=local.pins,
        port=port,
    )
    # The names go in a variable instead, which another user cannot read.
    alias = command.index("--alias")
    del command[alias : alias + 2]
    variables = {
        "LLAMA_API_KEY": key,
        "LLAMA_ARG_ALIAS": f"{recogniser.served_as},{own_name}",
    }
    # In a session of its own, so that Ctrl-C reaches this process alone, which
    # then ends the engine. Isolated, so that nothing in the working directory is
    # run in its place.
    process = subprocess.Popen(  # noqa: S603 - this interpreter and a checked file
        [sys.executable, "-I", "-m", "avikala.local.supervise",
         str(log), str(unpacked), *command],
        stdin=subprocess.PIPE,
        env=environment(directory) | variables,
        start_new_session=True,  # Which Windows has not.
        creationflags=_APART,
    )  # fmt: skip
    watcher = threading.Thread(target=_end_group_after, args=(process,), daemon=True)
    watcher.start()
    engine = RunningEngine(f"http://{HOST}:{port}", key, log, process)
    ended_well = False
    try:
        _wait_until_ready(engine, own_name, timeout, cancelled)
        yield engine
        ended_well = not (engine.failed or engine.stopped())
    except StartCancelledError:
        ended_well = True  # Nothing went wrong, so there is no log to keep.
        raise
    finally:
        _stop(process)
        watcher.join()
        # The supervisor removes it, unless it was killed.
        shutil.rmtree(unpacked, ignore_errors=True)
        if ended_well:
            # Windows may hold it a moment after the engine is gone, and a log
            # that stays is no reason to lose what was read.
            with suppress(PermissionError):
                log.unlink(missing_ok=True)


def _answers(client: httpx.Client, url: str) -> bool:
    with suppress(httpx.HTTPError):
        return client.get(f"{url}/health").is_success
    return False


def _wait_until_ready(
    engine: RunningEngine,
    own_name: str,
    timeout: float,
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
                    + _missing_from_windows()
                )
            if late:
                raise LocalEngineError(
                    f"the local engine was not ready within {timeout:g} seconds "
                    f"(--wait-ready gives it longer); what it wrote is in {engine.log}"
                )
            time.sleep(0.2)


def _missing_from_windows() -> str:
    """What else to say on Windows of an engine that did not start: its build
    needs a library that not every computer has, and writes nothing without it."""
    if sys.platform != "win32":
        return ""
    return (
        "; if it wrote nothing, install the Microsoft Visual C++ Redistributable "
        "(https://learn.microsoft.com/cpp/windows/latest-supported-vc-redist)"
    )


def _kill_group(process: "subprocess.Popen[bytes]") -> None:
    """Kill what is left of the supervisor and the engine."""
    if sys.platform == "win32":  # pragma: no cover - Windows alone
        # The supervisor's job ends the engine with it.
        process.kill()
        return
    with suppress(OSError):  # Nothing is left of it.
        os.killpg(process.pid, signal.SIGKILL)


def _end_group_after(process: "subprocess.Popen[bytes]") -> None:
    """Once the supervisor is gone, however it went, so is the engine."""
    process.wait()
    _kill_group(process)


def _stop(process: "subprocess.Popen[bytes]") -> None:
    if process.stdin is not None:  # pragma: no branch
        # The supervisor may have ended already.
        with suppress(BrokenPipeError):
            process.stdin.close()
    try:
        process.wait(timeout=_STOP_SECONDS)
    except subprocess.TimeoutExpired:
        _kill_group(process)
        process.wait()
