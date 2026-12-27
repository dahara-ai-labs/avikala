"""Where the **engine** is, and whether it answers. It is the one host the app
contacts (C314)."""

import ipaddress
import platform
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Literal

import httpx
from pydantic import SecretStr

from slm_ocr.local import pins

# Where `just mac-engine` listens (docs/pipeline.md, Try it on a Mac).
DEFAULT_URL = "http://127.0.0.1:18080"

# How long the engine may take to say that it is ready.
_TIMEOUT = 2.0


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


async def probe(address: EngineAddress) -> Literal["ready", "not_answering", "none"]:
    """Ask the engine's ``/health``. ``none`` is that no engine was named and
    nothing listens where the local one would.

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
            return "ready" if answer.is_success else "not_answering"
    except httpx.ConnectError:
        return "not_answering" if address.named else "none"
    except (httpx.HTTPError, httpx.InvalidURL):
        return "not_answering"
