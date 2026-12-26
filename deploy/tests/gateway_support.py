"""The gateway on kind as the tests reach it: through ``kubectl port-forward`` to
its proxies' Service, over TLS with the authority that ``just kind-secrets``
made, and with an API key that it wrote too."""

import base64
import ssl
import uuid
from collections.abc import Generator, Mapping, Sequence
from contextlib import contextmanager
from typing import Any

import httpx

from kind_jobs import log_lines
from kind_support import (
    Forwarded,
    get,
    kubectl,
    port_forward,
    steady_port_forward,
    wait_until,
)
from slm_kube import api_keys, gateway, kind_secrets

CA = kind_secrets.DIRECTORY / kind_secrets.AUTHORITY
GATEWAY_NAMESPACE = f"--namespace={gateway.NAMESPACE}"
# The proxies of this project's Gateway, and what Envoy Gateway makes for them.
OWNED = ",".join(
    f"{name}={value}"
    for name, value in gateway.PROXY_LABELS.items()
    if name.startswith("gateway.envoyproxy.io/")
)
# The access log's field for a request's path, without its query.
_PATH = "x-envoy-origin-path"


def proxies() -> list[Any]:
    selector = f"--selector={OWNED}"
    found = get("pods", GATEWAY_NAMESPACE, selector)["items"]
    return [p for p in found if "deletionTimestamp" not in p["metadata"]]


def proxy_service() -> Any:
    [service] = get("services", GATEWAY_NAMESPACE, f"--selector={OWNED}")["items"]
    return service


@contextmanager
def forwarded(port: int = 443) -> Generator[str]:
    """The ``https`` base URL of a port forwarded to the gateway."""
    name = f"service/{proxy_service()['metadata']['name']}"
    with port_forward(name, port, namespace=gateway.NAMESPACE, scheme="https") as url:
        yield url


@contextmanager
def steadily_forwarded() -> Generator[Forwarded]:
    """``forwarded``, at one address for as long as the block runs."""
    name = f"service/{proxy_service()['metadata']['name']}"
    with steady_port_forward(name, 443, gateway.NAMESPACE, scheme="https") as found:
        yield found


def api_key(name: str = "contract") -> str:
    """The API key that ``just kind-secrets`` wrote for the client ``name``."""
    return kind_secrets.api_key(name)


def bearer(key: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {key}"}


def traces(key: str) -> tuple[str, ...]:
    """The forms in which a key could be written: whole, without its prefix, and
    in base64, as a Secret's data is."""
    return (
        key,
        key.removeprefix(api_keys.PREFIX),
        base64.b64encode(key.encode()).decode(),
    )


@contextmanager
def client(name: str | None = "contract") -> Generator[httpx.Client]:
    """A client of the gateway that trusts the authority alone and sends the key
    of the client ``name``, or none."""
    trusted = ssl.create_default_context(cafile=CA)
    with (
        forwarded() as url,
        httpx.Client(
            base_url=url,
            verify=trusted,
            timeout=90,
            headers=bearer(api_key(name)) if name else {},
        ) as made,
    ):
        yield made


def _proxys_log() -> list[dict[str, Any]]:
    """The lines of the one proxy's access log."""
    [proxy] = proxies()
    said = kubectl(
        "logs",
        GATEWAY_NAMESPACE,
        proxy["metadata"]["name"],
        "--container=envoy",
        "--tail=-1",
    ).stdout
    return log_lines(said)


def access_log(field: str, start: str, lines: int) -> list[dict[str, Any]]:
    """The proxy's access log's lines whose ``field`` begins with ``start``, once
    there are ``lines`` of them: Envoy writes them every 10 s."""

    def written() -> list[dict[str, Any]] | None:
        found = [
            line for line in _proxys_log() if str(line.get(field, "")).startswith(start)
        ]
        return found if len(found) >= lines else None

    return wait_until(f"{lines} lines of {start} in the access log", written, 90)


def mark() -> str:
    """Make a call that the access log will show, and return its path. It has no
    key, so it is refused and uses no client's rate limit."""
    path = f"/v1/jobs/mark-{uuid.uuid4().hex}"
    with client(None) as gate:
        assert gate.get(path).status_code == 401
    return path


def between(
    lines: Sequence[Mapping[str, Any]], first: str, last: str
) -> list[Mapping[str, Any]]:
    """The lines of an access log between those of the calls of the paths
    ``first`` and ``last``."""
    paths = [line.get(_PATH) for line in lines]
    for path in (first, last):
        assert path in paths, f"{path} is not in the access log"
    return list(lines[paths.index(first) + 1 : paths.index(last)])


def access_log_between(first: str, last: str) -> list[Mapping[str, Any]]:
    """The access log's lines between two marks, once it holds the second."""

    def written() -> list[dict[str, Any]] | None:
        lines = _proxys_log()
        return lines if any(line.get(_PATH) == last for line in lines) else None

    lines = wait_until(f"the call of {last} in the access log", written, 90)
    return between(lines, first, last)
