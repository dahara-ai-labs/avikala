"""The local engine: what starts it, what it needs, and its life.

``running`` starts ``llama-server`` for a recogniser profile on a free port of
this computer, with a key of its own, and ends it when the block is left, however
it is left. ``supervise`` ends it too if this process dies.
"""

import json
import math
import os
import platform
import secrets
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
from collections.abc import Generator, Sequence
from contextlib import contextmanager, suppress
from dataclasses import dataclass
from pathlib import Path

import httpx

from slm_ocr.local import files
from slm_ocr.local.pins import PINS, PinnedFile, Pins, Recogniser
from slm_ocr.pipeline import models
from slm_ocr.pipeline.documents import DocumentConfig
from slm_ocr.pipeline.profiles import RecogniserProfile, load_profile

DEFAULT_PROFILE = "glm-ocr"
"""The recogniser the local engine reads with when no profile is named."""

# The loopback address only.
HOST = "127.0.0.1"
PORT = 18080
"""The port of ``just mac-engine``. ``running`` takes a free one."""

SLOTS = 2
"""The requests the engine takes at once; ``parse`` sends no more, so that none
waits in its queue past the client's read timeout."""

# C59's bound: the largest image a page becomes, this much for the prompt and
# the profile's token limit, rounded up to a multiple of this.
_PROMPT_TOKENS = 256
_CONTEXT_STEP = 4096

# The engine reads a setting from a variable of these prefixes when the command
# line does not give it.
_ENGINE_VARIABLES = ("LLAMA_", "MTMD_")

# How long the supervisor has to end the engine before it is killed itself.
_STOP_SECONDS = 30.0


class LocalEngineError(Exception):
    """Why the local engine cannot be used, and what to do, for the person who
    asked."""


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


def with_profile(command: str, name: str) -> str:
    """``command``, naming profile ``name`` where it has to."""
    return command if name == DEFAULT_PROFILE else f"{command} --profile {name}"


def cache_dir() -> Path:
    return Path.home() / ".cache" / "slm-ocr" / "mac-engine"


def physical_memory() -> int:
    """The memory of this computer, in bytes."""
    return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")


def unsupported(local: Local, name: str) -> str | None:
    """Why the local engine for profile ``name`` cannot run on this computer, or
    ``None`` if it can."""
    system, machine = platform.system(), platform.machine()
    if (system, machine) != local.pins.platform:
        wanted_system, wanted_machine = local.pins.platform
        wanted = (
            "an Apple-silicon Mac"
            if (wanted_system, wanted_machine) == ("Darwin", "arm64")
            else f"{wanted_system} on {wanted_machine}"
        )
        return (
            f"there is a local engine for {wanted} only, and this is {system} on "
            f"{machine}"
        )
    needed = local.pins.recognisers[name].memory_gib
    have = physical_memory()
    if have < needed * 2**30:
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
    port: int,
    timeout: float,
    max_tokens: int | None = None,
) -> Generator[RunningEngine]:
    """The engine for profile ``name``, whose files ``check_installed`` has
    passed, started on ``port`` and ready within ``timeout`` seconds.

    Raises ``LocalEngineError``. The engine is ended when the block is left.
    """
    profile = load_profile(name)
    if max_tokens is not None:  # The context has to hold the longer answer.
        profile = profile.model_copy(update={"max_tokens": max_tokens})
    recogniser = local.pins.recognisers[name]
    key = secrets.token_urlsafe(32)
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
    command = engine_command(
        name,
        profile,
        server=server,
        directory=local.weights_directory(recogniser),
        pins=local.pins,
        port=port,
    )
    # In a session of its own, so that Ctrl-C reaches this process alone, which
    # then ends the engine. Isolated, so that nothing in the working directory is
    # run in its place.
    process = subprocess.Popen(  # noqa: S603 - this interpreter and a checked file
        [sys.executable, "-I", "-m", "slm_ocr.local.supervise",
         str(log), str(unpacked), *command],
        stdin=subprocess.PIPE,
        env=environment(directory) | {"LLAMA_API_KEY": key},
        start_new_session=True,
    )  # fmt: skip
    engine = RunningEngine(f"http://{HOST}:{port}", key, log, process)
    ended_well = False
    try:
        _wait_until_ready(engine, timeout)
        yield engine
        ended_well = not (engine.failed or engine.stopped())
    finally:
        _stop(process)
        if ended_well:
            log.unlink(missing_ok=True)


def _wait_until_ready(engine: RunningEngine, timeout: float) -> None:
    deadline = time.monotonic() + timeout
    with httpx.Client(trust_env=False, timeout=5) as client:
        while True:
            if engine.stopped():
                raise LocalEngineError(
                    "the local engine stopped while it started, for want of memory "
                    f"or another reason it has written to {engine.log}"
                )
            with suppress(httpx.HTTPError):
                if client.get(f"{engine.url}/health").is_success:
                    return
            if time.monotonic() > deadline:
                raise LocalEngineError(
                    f"the local engine was not ready within {timeout:g} seconds "
                    f"(--wait-ready gives it longer); what it wrote is in {engine.log}"
                )
            time.sleep(0.2)


def _stop(process: "subprocess.Popen[bytes]") -> None:
    if process.stdin is not None:  # pragma: no branch
        # The supervisor may have ended already.
        with suppress(BrokenPipeError):
            process.stdin.close()
    try:
        process.wait(timeout=_STOP_SECONDS)
    except subprocess.TimeoutExpired:
        # The supervisor leads a group of its own, which the engine is in.
        with suppress(ProcessLookupError):
            os.killpg(process.pid, signal.SIGKILL)
        process.wait()
