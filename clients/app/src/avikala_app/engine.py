"""The **engine**: where it is, what starts it, whether it answers and what a
document is read with. It is the one host the app contacts (C314).

The address comes from ``--engine-url``, from ``AVIKALA_ENGINE_URL`` or is that
of ``just mac-engine`` (``choose_address``). Where no engine was named, what
listens there is used only if it names the model that is read with; else the local
engine that ``avikala setup`` installed is started by the app itself
(``LocalEngine``). What that engine is, which recogniser is the
default and what a download holds are ``avikala.local``'s to say, and nothing
here names a model.
"""

import asyncio
import concurrent.futures
import contextlib
import ipaddress
import threading
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

import httpx
from pydantic import SecretStr

from avikala.local import engine as local_engine
from avikala.local.engine import Local, LocalEngineError, RunningEngine
from avikala.pipeline import models
from avikala.pipeline.config import PipelineConfig
from avikala.pipeline.settings import (
    HEADERS_VARIABLE,
    REPORT_VARIABLE,
    SETTINGS,
    SettingsError,
    read_header_variable,
    read_options,
)
from avikala_app.commands import as_run

# Where `just mac-engine` listens (docs/pipeline.md, Try it on a Mac).
DEFAULT_URL = f"http://{local_engine.HOST}:{local_engine.PORT}"

# How long the engine may take to say that it is ready.
_TIMEOUT = 2.0
# How long the local engine may take to start, as `parse` gives it.
_START_SECONDS = 600.0

# Of a document that is read here: the contract's 10 MiB is the job store's, and
# a scanned report is often larger (question 4 of the milestone 14 breakdown).
MAX_DOCUMENT_BYTES = 100 * 1024**2

# The pipeline's own settings, so that they mean here what they mean to `parse`.
ENGINE_URL = next(one for one in SETTINGS if one.flag == "--engine-url")

# What an engine on this computer is read with where nothing is said: the local
# engine takes two requests at once, and a third would wait in its queue while
# its time limits run (docs/pipeline.md, Try it on a Mac).
_LOCAL_DEFAULTS = {
    "--concurrency": str(local_engine.SLOTS),
    "--read-timeout": "1800",
    "--overall-timeout": "1800",
}


@dataclass(frozen=True)
class EngineAddress:
    url: str = field(repr=False)
    """Without ``/v1``. It can hold a password, so it is never shown."""

    headers: Mapping[str, SecretStr] = field(
        default_factory=dict[str, SecretStr], repr=False
    )
    """Sent with every request to it. They can be secrets."""

    named: bool = False
    """Whether the person gave the address, or it is the local engine's."""

    @property
    def host(self) -> str:
        """The host and, if the address has one, the port: what may be shown."""
        url = httpx.URL(self.url)
        host = f"[{url.host}]" if ":" in url.host else url.host
        return host if url.port is None else f"{host}:{url.port}"

    @property
    def on_this_computer(self) -> bool:
        """Only ``localhost`` and the loopback addresses. Any other name is taken
        to be elsewhere, whatever it may resolve to."""
        host = httpx.URL(self.url).host
        if host == "localhost":
            return True
        try:
            return ipaddress.ip_address(host).is_loopback
        except ValueError:
            return False


def choose_address(
    flag: str | None, environment: Mapping[str, str], say: Callable[[str], None]
) -> EngineAddress:
    """The engine the flag or the variable names, or else the local one's;
    ``SettingsError``. The headers, which can hold a secret, are for an engine
    that was named: at the default address is whatever happens to listen
    there."""
    source = ENGINE_URL.flag
    url = flag
    if url is None:
        source = ENGINE_URL.variable
        url = environment.get(source) or None
    if url is not None:
        try:
            ENGINE_URL.convert(url)
        except ValueError as error:
            raise SettingsError(f"{source}: {error}") from None
    headers = read_header_variable(environment, HEADERS_VARIABLE)
    if url is None and headers:
        say(
            f"avikala app: {HEADERS_VARIABLE} is not sent, as no engine is named "
            f"with {ENGINE_URL.flag} or {ENGINE_URL.variable}"
        )
        headers = {}
    return EngineAddress(url or DEFAULT_URL, headers=headers, named=url is not None)


@dataclass(frozen=True)
class ReadSettings:
    """What a document is read with."""

    config: PipelineConfig
    wait_ready: float | None = None
    """Seconds to wait for the engine first, for one that has to start."""


def read_settings(
    address: EngineAddress,
    environment: Mapping[str, str],
    flags: Mapping[str, str],
    local: Local | None = None,
) -> ReadSettings:
    """The settings of ``avikala parse`` for the engine at ``address``, from its
    flags and variables; ``SettingsError``.

    Where they do not say, the recogniser is the default profile's, served under
    the name the local engine gives it, and an engine on this computer is asked
    for no more at once than that engine takes.
    """
    flags = dict(flags)
    flags[ENGINE_URL.flag] = address.url

    def said(flag: str) -> str | None:
        variable = next(one.variable for one in SETTINGS if one.flag == flag)
        return flags.get(flag) or environment.get(variable) or None

    profile = said("--profile")
    if profile is None:
        profile = flags["--profile"] = local_engine.DEFAULT_PROFILE
    recognisers = (local or Local()).pins.recognisers
    if said("--model") is None and profile in recognisers:
        flags["--model"] = recognisers[profile].served_as
    if address.on_this_computer:
        for flag, value in _LOCAL_DEFAULTS.items():
            if said(flag) is None:
                flags[flag] = value
    options = read_options(
        environment,
        flags=flags,
        ignored={HEADERS_VARIABLE, REPORT_VARIABLE, ENGINE_URL.variable},
    )
    config = options.config
    engine = config.engine.model_copy(update={"headers": dict(address.headers)})
    documents = config.documents.model_copy(
        update={"max_document_bytes": MAX_DOCUMENT_BYTES}
    )
    return ReadSettings(
        config.model_copy(update={"engine": engine, "documents": documents}),
        options.wait_ready,
    )


class NotSetUpError(LocalEngineError):
    """The files of the local engine are not as ``avikala setup`` leaves them."""


@dataclass
class _Run:
    """One run of the local engine, in a thread that holds it until told to end."""

    thread: threading.Thread
    ready: "concurrent.futures.Future[RunningEngine]"
    stop: threading.Event


class LocalEngine:
    """The local engine as the project installs and starts it (``avikala.local``):
    ``avikala setup`` fetches it, and the app starts it for the first document it
    reads where no other engine listens, and ends it as the app ends.

    It is offered only where no engine was named, on a computer there is one for,
    and with a profile there are files for.
    """

    def __init__(
        self,
        address: EngineAddress,
        settings: ReadSettings,
        local: Local | None = None,
    ) -> None:
        self._local = local or Local()
        self._profile = settings.config.recognition.profile
        self._models_dir = settings.config.models_dir
        self._max_tokens = settings.config.recognition.max_tokens
        self._timeout = settings.wait_ready or _START_SECONDS
        self._model = settings.config.engine.model
        self.offered = (
            not address.named
            and self._profile in self._local.pins.recognisers
            and local_engine.unsupported(self._local, self._profile) is None
        )
        self._run: _Run | None = None

    # --- What is there, and what to run ---

    def _missing(self) -> int:
        """The bytes of the files that ``avikala setup`` would download: those of
        the engine, the recogniser and the layout model that are not there with
        their sizes."""
        files: list[tuple[int | None, Path]] = [
            (pinned.size, path) for pinned, path in self._local.installed(self._profile)
        ]
        directory = models.layout_model_dir(self._models_dir)
        files += [(one.size, directory / one.name) for one in self._local.layout_files]
        return sum(size or 0 for size, path in files if not _there(path, size))

    @property
    def installed(self) -> bool:
        """Whether the app can start it: by the files' sizes. Their SHA-256 is
        checked as it is started."""
        return self.offered and not self._missing()

    @property
    def setup_command(self) -> str:
        return local_engine.with_options(
            as_run("avikala setup"), self._profile, self._models_dir
        )

    def command(self) -> str | None:
        """What to run so that there is an engine, where this is offered and not
        yet set up."""
        if not self.offered or self.installed:
            return None
        return self.setup_command

    def download_bytes(self) -> int | None:
        """What ``command`` downloads."""
        return None if self.command() is None else self._missing()

    # --- Running it ---

    @property
    def state(self) -> Literal["starting", "running"] | None:
        run = self._run
        if run is None:
            return None
        if not run.ready.done():
            return "starting"
        if run.ready.exception() is not None or run.ready.result().stopped():
            return None
        return "running"

    async def wanted(self, address: EngineAddress) -> bool:
        """Whether a reading is to use it: it runs or is starting, or it is set up
        and what listens at ``address``, where an engine of the person's own would,
        is not one to read with."""
        if not self.offered:
            return False
        if self.state is not None:
            return True
        if not self.installed:
            return False
        # One that is loading is waited for, and asked what it serves once it is.
        return await probe(address, self._model) not in ("ready", "starting")

    async def started(self) -> EngineAddress:
        """Where it answers, once it does: it is started if it does not run.
        ``LocalEngineError`` or ``OSError``."""
        if self.state is None:
            await self.close()  # What is left of one that stopped.
            self._run = self._start()
        ready = asyncio.wrap_future(self._run.ready)  # pyright: ignore[reportOptionalMemberAccess]
        # Looked at also where nobody waits for it any more.
        ready.add_done_callback(lambda done: done.cancelled() or done.exception())
        # A reading that is stopped leaves it starting, for the next one.
        return _at(await asyncio.shield(ready))

    def keep_log(self) -> Path | None:
        """The log of the engine that was started, which is now kept."""
        run = self._run
        if run is None or not run.ready.done() or run.ready.exception() is not None:
            return None
        running = run.ready.result()
        running.failed = True
        return running.log

    def address(self) -> EngineAddress | None:
        """Where it answers, while it runs."""
        if self.state != "running":
            return None
        return _at(self._run.ready.result())  # pyright: ignore[reportOptionalMemberAccess]

    def _start(self) -> _Run:
        ready: concurrent.futures.Future[RunningEngine] = concurrent.futures.Future()
        stop = threading.Event()

        def hold() -> None:
            try:
                try:
                    local_engine.check_installed(self._local, self._profile)
                except (LocalEngineError, OSError) as error:
                    raise NotSetUpError(str(error)) from None
                with local_engine.running(
                    self._local,
                    self._profile,
                    timeout=self._timeout,
                    max_tokens=self._max_tokens,
                ) as running:
                    ready.set_result(running)
                    stop.wait()
            except Exception as error:
                if not ready.done():
                    ready.set_exception(error)

        # Not a thread of the loop's: one that is still starting it must not hold
        # up the app's end, and the engine ends with the process anyway.
        thread = threading.Thread(target=hold, daemon=True)
        thread.start()
        return _Run(thread, ready, stop)

    async def close(self) -> None:
        """End it, if it runs. One that is still starting ends once it has
        started, or with the app's process, which its supervisor watches."""
        run, self._run = self._run, None
        if run is None:
            return
        if run.ready.done() and run.ready.exception() is None:
            running = run.ready.result()
            if running.stopped():
                running.failed = True  # So that what it wrote is kept.
        run.stop.set()
        if run.ready.done():
            await asyncio.to_thread(run.thread.join)


def _at(running: RunningEngine) -> EngineAddress:
    headers = {"Authorization": SecretStr(f"Bearer {running.key}")}
    return EngineAddress(running.url, headers=headers)


def _there(path: Path, size: int | None) -> bool:
    with contextlib.suppress(OSError):
        return path.is_file() and (size is None or path.stat().st_size == size)
    return False


type Readiness = Literal["ready", "starting", "not_answering", "none", "other"]


def served_names(answer: httpx.Response) -> list[str]:
    """The names an engine gives the models in its list of them, each with its
    other names, as llama-server gives them; none where the answer is no such
    list."""
    with contextlib.suppress(ValueError, KeyError, TypeError, AttributeError):
        return [
            str(name)
            for one in answer.json()["data"]
            for name in (one["id"], *one.get("aliases", []))
        ]
    return []


async def probe(address: EngineAddress, model: str | None = None) -> Readiness:
    """Ask the engine's ``/health``. ``starting`` is that it answers 503, as
    llama-server does while it loads its model; ``none``, that no engine was named
    and nothing listens where the local one would.

    Where no engine was named, one that is healthy is ``ready`` only if its
    ``/v1/models`` names ``model``; else it is ``other``: something else listens
    there, and is sent no page.

    The requests go to the address and nowhere else: no proxy of the
    environment, and no redirect. What is answered to the first is not read.
    """
    headers = {
        name: value.get_secret_value() for name, value in address.headers.items()
    }
    try:
        async with httpx.AsyncClient(
            base_url=address.url,
            headers=headers,
            timeout=_TIMEOUT,
            trust_env=False,
            follow_redirects=False,
        ) as client:
            async with client.stream("GET", "/health") as answer:
                if answer.status_code == 503:
                    return "starting"
                if not answer.is_success:
                    return "not_answering"
            if address.named or model is None:
                return "ready"
            try:
                listed = await client.get("/v1/models")
            except httpx.HTTPError:
                return "other"
            names = served_names(listed) if listed.is_success else []
            return "ready" if model in names else "other"
    except httpx.ConnectError:
        return "not_answering" if address.named else "none"
    except (httpx.HTTPError, httpx.InvalidURL):
        return "not_answering"
