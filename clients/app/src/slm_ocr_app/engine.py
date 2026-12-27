"""The **engine**: where it is, what starts it, whether it answers and what a
document is read with. It is the one host the app contacts (C314).

The address comes from ``--engine-url``, from ``SLM_OCR_ENGINE_URL`` or is that
of ``just mac-engine`` (``choose_address``). Another source of an engine is
added there, with its command in ``command`` and its readiness in ``probe``.
"""

import ipaddress
import platform
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Literal

import httpx
from pydantic import SecretStr

from slm_ocr.local import pins
from slm_ocr.pipeline.config import PipelineConfig
from slm_ocr.pipeline.settings import (
    HEADERS_VARIABLE,
    REPORT_VARIABLE,
    SETTINGS,
    SettingsError,
    read_header_variable,
    read_options,
)

# Where `just mac-engine` listens (docs/pipeline.md, Try it on a Mac).
DEFAULT_URL = "http://127.0.0.1:18080"

# How long the engine may take to say that it is ready.
_TIMEOUT = 2.0

# Of a document that is read here: the contract's 10 MiB is the job store's, and
# a scanned report is often larger (question 4 of the milestone 14 breakdown).
MAX_DOCUMENT_BYTES = 100 * 1024**2

# The pipeline's own settings, so that they mean here what they mean to `parse`.
ENGINE_URL = next(one for one in SETTINGS if one.flag == "--engine-url")

# What an engine on this computer is read with where nothing is said: `just
# mac-engine` takes two requests at once, and a third would wait in its queue
# while its time limits run (docs/pipeline.md, Try it on a Mac).
_LOCAL_DEFAULTS = {
    "--concurrency": "2",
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
            f"slm-ocr app: {HEADERS_VARIABLE} is not sent, as no engine is named "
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
) -> ReadSettings:
    """The settings of ``slm-ocr parse`` for the engine at ``address``, from its
    flags and variables; ``SettingsError``.

    Where they do not say, the recogniser is the default profile's, served under
    the name `just mac-engine` gives it, and an engine on this computer is asked
    for no more at once than that engine takes.
    """
    flags = dict(flags)
    flags[ENGINE_URL.flag] = address.url

    def said(flag: str) -> str | None:
        variable = next(one.variable for one in SETTINGS if one.flag == flag)
        return flags.get(flag) or environment.get(variable) or None

    profile = said("--profile")
    if profile is None:
        profile = flags["--profile"] = pins.DEFAULT_PROFILE
    if said("--model") is None and profile in pins.PINS.recognisers:
        flags["--model"] = pins.PINS.recognisers[profile].served_as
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


def _is_local_engine_s(address: EngineAddress, profile: str) -> bool:
    """Whether `just mac-engine` starts an engine for ``profile`` that the app
    would find at ``address``: on a Mac with an Apple chip, where no engine was
    named."""
    mac = (platform.system(), platform.machine()) == ("Darwin", "arm64")
    return mac and not address.named and profile in pins.PINS.recognisers


def command(address: EngineAddress, profile: str = pins.DEFAULT_PROFILE) -> str | None:
    """What starts an engine at ``address``, where the project has such a
    thing."""
    if not _is_local_engine_s(address, profile):
        return None
    return f"just mac-engine {profile}"


def download_bytes(
    address: EngineAddress, profile: str = pins.DEFAULT_PROFILE
) -> int | None:
    """What the first start of ``command`` downloads."""
    if not _is_local_engine_s(address, profile):
        return None
    return pins.download_size(profile)


async def probe(
    address: EngineAddress,
) -> Literal["ready", "starting", "not_answering", "none"]:
    """Ask the engine's ``/health``. ``starting`` is that it answers 503, as
    llama-server does while it loads its model; ``none``, that no engine was named
    and nothing listens where the local one would.

    The request goes to the address and nowhere else: no proxy of the
    environment, and no redirect. What is answered is not read.
    """
    headers = {
        name: value.get_secret_value() for name, value in address.headers.items()
    }
    try:
        async with (
            httpx.AsyncClient(
                base_url=address.url,
                headers=headers,
                timeout=_TIMEOUT,
                trust_env=False,
                follow_redirects=False,
            ) as client,
            client.stream("GET", "/health") as answer,
        ):
            if answer.status_code == 503:
                return "starting"
            return "ready" if answer.is_success else "not_answering"
    except httpx.ConnectError:
        return "not_answering" if address.named else "none"
    except (httpx.HTTPError, httpx.InvalidURL):
        return "not_answering"
