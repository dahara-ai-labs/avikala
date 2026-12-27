"""The gateway on kind (tasks 12.2 to 12.4 of ``plans/milestone-12-gateway.md``).
Run with
``just kind-test``, after ``just kind-up``, ``just kind-secrets`` and ``just
kind-deploy``. Each test reaches the proxies through ``kubectl port-forward`` to
their Service, over TLS with the authority that ``just kind-secrets`` made, and
with an API key that it wrote too. The tests that add keys to the Secret take
them out again, and the one that lowers a rate limit puts it back. The tests of
the rate limits come before those that change routes or keys, since each such
change fills every client's bucket again.

``echo`` is a test pod that answers with what it received, after as long as it is
asked to wait: a short script run in the worker's image, so that no other image
is needed, behind a route and an ingress policy of its own that each test that
uses it adds, as the namespace denies all it does not name (C108).
"""

import base64
import contextlib
import json
import socket
import ssl
import subprocess
import time
import uuid
from collections.abc import Callable, Generator, Iterator
from concurrent.futures import ThreadPoolExecutor
from typing import Any, cast

import httpx
import pytest

from gateway_support import (
    CA,
    GATEWAY_NAMESPACE,
    OWNED,
    access_log,
    api_key,
    bearer,
    client,
    forwarded,
    proxies,
    proxy_service,
    traces,
)
from kind_jobs import drained, one_pod, run_contract_suite, two_pages
from kind_support import (
    IN,
    apply,
    get,
    is_ready,
    kubectl,
    pod,
    pods,
    port_forward,
    sampling,
    scale,
    unfinished,
    wait_until,
)
from slm_kube import (
    OVERLAYS,
    ROOT,
    api_keys,
    cluster,
    gateway,
    kind_secrets,
    manifests,
    registries,
)
from slm_kube import tools as kube_tools

pytestmark = pytest.mark.kubernetes


@pytest.fixture(scope="module", autouse=True)
def one_of_each(scaled_by_hand: None) -> None:
    """One API, one engine and one worker, ready, as the contract suite needs."""
    for app in ("api", "engine", "worker"):
        scale(f"deployment/{app}", 1)


# A job that is not there: 404 from the API means the gateway let the call by.
_NOWHERE = "/v1/jobs/no-such-job"


def _status(gate: httpx.Client, key: str | None) -> int:
    """The status of a call of a job that is not there, with ``key``; 0 for the
    gateway's own 404, which is empty, as of a route it has lost."""
    headers = bearer(key) if key else {}
    answer = gate.get(_NOWHERE, headers=headers)
    if answer.status_code == 404 and not answer.content:
        return 0
    return answer.status_code


def _seconds_until(
    gate: httpx.Client,
    key: str,
    status: int,
    change: Callable[[], None] = lambda: None,
) -> float:
    """The seconds from ``change`` until the gateway answers a call with ``key``
    with ``status``."""
    began = time.monotonic()
    change()

    def answered() -> bool | None:
        return True if _status(gate, key) == status else None

    wait_until(f"the gateway to answer {status}", answered, 120, every=0.1)
    return time.monotonic() - began


@pytest.fixture(scope="module", autouse=True)
def keys_in_force(one_of_each: None) -> None:
    """The gateway asks for a key, and takes the contract client's."""
    with client(None) as gate:

        def in_force() -> bool | None:
            answers = _status(gate, None), _status(gate, api_key())
            return True if answers == (401, 404) else None

        wait_until("the gateway to ask for a key and take one", in_force, 180)


def test_the_gateway_is_programmed_and_its_proxies_run_as_c104_says() -> None:
    conditions = get("gateway", gateway.NAME, IN)["status"]["conditions"]
    found = {c["type"]: c["status"] for c in conditions}
    assert found["Accepted"] == found["Programmed"] == "True"
    # Its TLS minimum is taken: Envoy's own is the same, so nothing else on kind
    # would show a rejected policy.
    policy = get("clienttrafficpolicy", gateway.NAME, IN)
    [ancestor] = policy["status"]["ancestors"]
    accepted = {c["type"]: c["status"] for c in ancestor["conditions"]}
    assert accepted["Accepted"] == "True", ancestor

    [proxy] = proxies()
    assert is_ready(proxy)
    assert proxy["spec"]["nodeName"] == cluster.cpu_node()
    assert gateway.PROXY_LABELS.items() <= proxy["metadata"]["labels"].items()
    spec = proxy["spec"]
    containers = {c["name"] for c in spec["containers"]}
    assert containers == {"envoy", "shutdown-manager"}
    assert manifests.security_problems(spec) == []
    assert not [v for v in spec["volumes"] if "projected" in v]
    [status] = [s for s in proxy["status"]["containerStatuses"] if s["name"] == "envoy"]
    node = spec["nodeName"]
    inspected = registries.docker(
        "exec",
        node,
        "crictl",
        "inspect",
        status["containerID"].removeprefix("containerd://"),
    )
    runtime = json.loads(inspected)["info"]["runtimeSpec"]
    assert runtime["process"]["user"]["uid"] == 65532
    assert runtime["root"]["readonly"] is True

    # Its Service listens for TLS alone.
    assert [p["port"] for p in proxy_service()["spec"]["ports"]] == [443]


def test_the_contract_suite_passes_through_the_gateway_over_tls() -> None:
    with forwarded() as url:
        began = time.monotonic()
        # HTTPX builds its TLS context from SSL_CERT_FILE.
        run_contract_suite(url, {"SSL_CERT_FILE": str(CA)}, key=api_key())
    wait_until("the worker to finish the suite's jobs", drained, 600)
    print(f"the suite, and its jobs, took {time.monotonic() - began:.0f} s")
    assert unfinished() == (0, 0)


def test_the_health_paths_and_what_is_outside_v1_jobs_are_not_routed() -> None:
    with port_forward("service/api", 8080) as url:
        assert httpx.get(f"{url}/healthz").status_code == 200
    with client() as gate:
        for path in ("/healthz", "/readyz", "/metrics", "/v1", "/v1/jobsx", "/"):
            answer = gate.get(path)
            # The gateway's own 404 is empty; the API's carries a contract error.
            assert (answer.status_code, answer.content) == (404, b""), path
        routed = gate.get(_NOWHERE)
        assert routed.status_code == 404
        assert routed.json()["code"] == "job_not_found"
    # What is not routed is not there with no key either.
    with client(None) as gate:
        assert gate.get("/healthz").status_code == 404


def test_a_plain_http_request_is_not_answered() -> None:
    with forwarded() as url:
        host, port = url.removeprefix("https://").split(":")
        received = b""
        with socket.create_connection((host, int(port)), timeout=30) as plain:
            plain.sendall(b"GET /v1/jobs/x HTTP/1.1\r\nHost: localhost\r\n\r\n")
            try:
                while chunk := plain.recv(4096):
                    received += chunk
            except ConnectionResetError:
                pass
    print(f"a plain-HTTP request was answered with {received!r}")
    assert b"HTTP/" not in received


# Rate limits (C134) and the limits on clients (C136).

# The header the gateway counts a client by, which it sets itself.
_CLIENT_HEADER = "x-slm-ocr-client"


def _nodes(found: object) -> Iterator[dict[str, Any]]:
    """Every object in a tree of JSON."""
    if isinstance(found, dict):
        node = cast("dict[str, Any]", found)
        yield node
        for value in node.values():
            yield from _nodes(value)
    elif isinstance(found, list):
        for value in cast("list[object]", found):
            yield from _nodes(value)


def _in_the_proxy(kind: str) -> list[dict[str, Any]]:
    """The objects of the protobuf type whose name ends in ``kind``, in the
    configuration the proxy has."""
    return [
        node
        for node in _nodes(json.loads(_config_dump()))
        if str(node.get("@type", "")).endswith(kind)
    ]


def _buckets() -> list[int]:
    """What each bucket of the route's limits holds, in the order of the rules,
    as the proxy has them."""
    found = [
        config
        for config in _in_the_proxy("local_ratelimit.v3.LocalRateLimit")
        if config.get("descriptors")
    ]
    assert len(found) <= 1, found
    return [
        bucket["token_bucket"]["max_tokens"]
        for config in found
        for bucket in config["descriptors"]
    ]


def test_the_proxy_has_the_limits_and_their_policies_are_accepted() -> None:
    [ancestor] = get("backendtrafficpolicy", gateway.NAME, IN)["status"]["ancestors"]
    conditions = {c["type"]: c["status"] for c in ancestor["conditions"]}
    assert conditions["Accepted"] == "True", ancestor
    # A policy can read Accepted and not be in the proxy, so what it has is read.
    assert _buckets() == [600, 600, 5]
    connections = _in_the_proxy("connection_limit.v3.ConnectionLimit")
    assert {c["max_connections"] for c in connections} == {"64"}
    managers = [
        m for m in _in_the_proxy("v3.HttpConnectionManager") if "request_timeout" in m
    ]
    assert {m["request_timeout"] for m in managers} == {"75s"}
    idle = {m["common_http_protocol_options"]["idle_timeout"] for m in managers}
    assert idle == {"60s"}
    handshakes = [
        node["transport_socket_connect_timeout"]
        for node in _nodes(json.loads(_config_dump()))
        if "transport_socket_connect_timeout" in node and "filters" in node
    ]
    assert handshakes == ["10s"]


def test_a_client_over_its_limit_is_429_and_another_is_not() -> None:
    """``limit-test`` may make 5 requests a minute: the sixth within seconds is
    429 while the ``contract`` client's pass. A client is its key's ID, whatever
    it says it is, and calls without a valid key use nobody's allowance. The API
    sees none of what the gateway refuses."""
    document = {"document": ("document", b"%PDF-1.7")}
    before = _api_requests()
    # A port forward of its own for the refused upload, which may end one.
    with (
        client("limit-test") as limited,
        client() as beside,
        client(None) as unkeyed,
        client("limit-test") as submitting,
    ):
        began = time.monotonic()
        # Each says it is the other.
        claims = {_CLIENT_HEADER: "contract"}
        passed = [limited.get(_NOWHERE, headers=claims)]
        # More calls without a valid key, in its name, than limit-test may make.
        nameless = [
            unkeyed.get(_NOWHERE, headers=sent | {_CLIENT_HEADER: "limit-test"})
            for sent in [{}, bearer(api_keys.new_key())] * 4
        ]
        others: list[httpx.Response] = []
        for _ in range(4):
            others.append(beside.get(_NOWHERE, headers={_CLIENT_HEADER: "limit-test"}))
            passed.append(limited.get(_NOWHERE, headers=claims))
        sixth = limited.get(_NOWHERE, headers=claims)
        submitted = submitting.post("/v1/jobs", files=document)
        others.append(beside.get(_NOWHERE))
        took = time.monotonic() - began
    print(f"the calls took {took:.2f} s")
    # A token comes back to limit-test's bucket every 12 s.
    assert took < 12, f"precondition: the calls took {took:.1f} s, not under 12 s"

    left = [answer.headers.get("x-ratelimit-remaining") for answer in passed]
    full = ["4", "3", "2", "1", "0"]
    assert left[0] == full[0], f"precondition: limit-test's bucket was not full: {left}"
    if left != full:
        refilled = any(
            int(had or 0) > int(want) for had, want in zip(left, full, strict=True)
        )
        pytest.fail(
            "precondition: the buckets were filled again during the calls"
            if refilled
            else "behaviour: other calls used limit-test's allowance"
        )
    assert [answer.status_code for answer in passed] == [404] * 5, "behaviour"
    assert [answer.status_code for answer in nameless] == [401] * 8, (
        "behaviour: a call without a valid key is not 401"
    )
    assert [answer.status_code for answer in others] == [404] * 5, (
        "behaviour: the contract client was limited with limit-test"
    )
    for refused in (sixth, submitted):
        assert refused.status_code == 429, "behaviour: a call over the limit passed"
        assert refused.content == b"local_rate_limited", "behaviour"
        assert refused.headers["x-ratelimit-limit"] == "5", "behaviour"
        assert int(refused.headers["retry-after"]) >= 1, "behaviour"
    assert _api_requests() == before + len(passed) + len(others), (
        "behaviour: the API counted a call that the gateway refused"
    )


# Sent from a pod straight to the proxies' Service, as a client of a load
# balancer is: kubectl port-forward, between the two, would change what a closed
# connection looks like. It sends a document as the MCP tool does, with HTTPX,
# and says what came of each attempt. The keys come on standard input.
_REFUSED_UPLOADS = """
import asyncio, json, ssl, sys

import httpx

given = json.load(sys.stdin)
trusted = ssl.create_default_context(cadata=given["authority"])


def client(key):
    return httpx.AsyncClient(
        base_url="https://api.slm-ocr.test",
        verify=trusted,
        headers={"Authorization": "Bearer " + key},
        timeout=60,
    )


async def over_its_limit(key):
    async with client(key) as reading:
        for _ in range(20):
            if (await reading.get("/v1/jobs/no-such-job")).status_code == 429:
                return
    raise SystemExit("precondition: the client was not over its limit")


async def submit(key, size, agent):
    document = b"%PDF-1.7".ljust(size, b"0")
    async with client(key) as sending:
        try:
            answer = await sending.post(
                "/v1/jobs",
                files={"document": ("document", document)},
                headers={"User-Agent": agent},
            )
        except httpx.HTTPError as error:
            return type(error).__name__
    return str(answer.status_code)


async def main():
    saw = []
    for case in given["cases"]:
        for _ in range(case["times"]):
            if case["over_its_limit"]:
                await over_its_limit(case["key"])
            outcome = await submit(case["key"], case["size"], case["agent"])
            saw.append([case["agent"], outcome])
    print(json.dumps(saw))


asyncio.run(main())
"""
# What a client may see of an answer that comes while it is still sending.
_BROKEN = {"ReadError", "WriteError", "RemoteProtocolError"}


@contextlib.contextmanager
def _a_client_in_the_cluster() -> Generator[str]:
    """A pod of the worker's image in the ``default`` namespace, which no network
    policy closes, that resolves ``api.slm-ocr.test``, one of the certificate's
    names, to the proxies' Service."""
    worker = get("deployment", "worker", IN)["spec"]["template"]["spec"]
    [container] = worker["containers"]
    name = "refused-uploads"
    manifest = pod(
        name,
        container["image"],
        namespace="default",
        nodeSelector={"slm-ocr.dev/pool": "cpu"},
        hostAliases=[
            {
                "ip": proxy_service()["spec"]["clusterIP"],
                "hostnames": ["api.slm-ocr.test"],
            }
        ],
    )
    try:
        apply(manifest)
        kubectl(
            "wait",
            f"pod/{name}",
            "--namespace=default",
            "--for=condition=Ready",
            "--timeout=180s",
        )
        yield name
    finally:
        kubectl(
            "delete",
            "pod",
            name,
            "--namespace=default",
            "--ignore-not-found",
            "--wait",
            "--timeout=120s",
        )


def _submissions() -> float:
    """The submissions the API has counted."""
    with port_forward(f"pod/{one_pod('api')}", 8082) as url:
        text = httpx.get(f"{url}/metrics", timeout=30).text
    return sum(
        float(line.rsplit(" ", 1)[1])
        for line in text.splitlines()
        if line.startswith("slm_ocr_api_request_seconds_count{")
        and 'operation="submitDocument"' in line
    )


def test_a_refused_submission_is_not_always_seen_as_refused() -> None:
    """The gateway answers a call over its limit, or with a wrong key, once its
    headers are in, and closes the connection soon after. A client that is still
    sending a large document may see a broken connection in place of the answer,
    as ``docs/kubernetes.md`` says. This records what one sees here."""
    run = uuid.uuid4().hex
    sizes = {"8 B": 8, "1 MiB": 1 << 20, "10 MiB": 10 << 20}
    cases: list[dict[str, Any]] = [
        {
            "status": status,
            "agent": f"refused-{run}-{status}-{size}",
            "key": key,
            "over_its_limit": status == "429",
            "size": sizes[size],
            "times": 3,
        }
        for status, key in (
            ("429", api_key("limit-test")),
            ("401", api_keys.new_key()),
        )
        for size in sizes
    ]
    before = _submissions()
    given = {"authority": CA.read_text(encoding="utf-8"), "cases": cases}
    with _a_client_in_the_cluster() as name:
        ran = kubectl(
            "exec",
            "--stdin",
            "--namespace=default",
            name,
            "--",
            "python",
            "-c",
            _REFUSED_UPLOADS,
            stdin=json.dumps(given),
            check=False,
        )
    assert ran.returncode == 0, ran.stderr
    saw: list[list[str]] = json.loads(ran.stdout)
    for case in cases:
        outcomes = [outcome for agent, outcome in saw if agent == case["agent"]]
        print(f"refused {case['status']}, {case['size']} bytes: {outcomes}")
        allowed: set[str] = {case["status"]}
        allowed |= set() if case["size"] == 8 else _BROKEN
        wrong = (
            "behaviour, or a token came back to the bucket (precondition): "
            f"{case['status']}, {case['size']} bytes: {outcomes}"
        )
        assert len(outcomes) == 3, wrong
        assert set(outcomes) <= allowed, wrong
    # The gateway's own record: it answered each with the refusal.
    logged = access_log("user-agent", f"refused-{run}-", len(saw))
    for case in cases:
        answered = [
            str(line["response_code"])
            for line in logged
            if line["user-agent"] == case["agent"]
        ]
        assert answered == [case["status"]] * 3, "behaviour"
    assert _submissions() == before, "behaviour: the API got a refused submission"


# The MCP tool's own submission, from the same pod. The image has none of the
# tool, so the modules that submit are sent to it, as their sources, with the
# keys. The limit is used up once, to a known point of the bucket (a refused call
# takes no token, so none comes back for 11 s), and each case is then submitted.
_TOOL_UPLOADS = """
import asyncio, json, ssl, sys, types

import httpx

given = json.load(sys.stdin)
package = sys.modules["slm_ocr_mcp"] = types.ModuleType("slm_ocr_mcp")
package.__path__ = []
for name, source in given["modules"]:
    full = "slm_ocr_mcp." + name
    module = sys.modules[full] = types.ModuleType(full)
    exec(compile(source, full, "exec"), module.__dict__)
target = sys.modules["slm_ocr_mcp.target"]
trusted = ssl.create_default_context(cadata=given["authority"])


def client(key, agent="python"):
    headers = {"Authorization": "Bearer " + key, "User-Agent": agent}
    return httpx.AsyncClient(verify=trusted, headers=headers, timeout=60)


async def use_up_the_limit(key):
    async with client(key) as reading:

        async def refused():
            for _ in range(20):
                answer = await reading.get(given["url"] + "/v1/jobs/no-such-job")
                if answer.status_code == 429:
                    return answer
            raise SystemExit("precondition: the client was not over its limit")

        await asyncio.sleep(int((await refused()).headers["retry-after"]))
        await refused()


async def quiet(message):
    pass


async def submit(case):
    async with client(case["key"], case["agent"]) as sending:
        call = target.Call(
            sending,
            given["url"],
            limits=target.Limits(),
            pacing=target.Pacing(),
            deadline=target.Deadline(1),
            report=quiet,
            secrets=(case["key"],),
        )
        try:
            return "job " + await call.submit(b"%PDF-1.7".ljust(case["size"], b"0"))
        except target.TargetError as error:
            return str(error)


async def main():
    await use_up_the_limit(given["limited"])
    saw = [[case["agent"], await submit(case)] for case in given["cases"]]
    print(json.dumps(saw))


asyncio.run(main())
"""
_TOOL_MODULES = ("redaction", "early_answer", "target")
# What the tool says of each refusal, after it has read it: with a deadline of
# 1 s it has no time to send a limited document again.
_TOOL_SAYS = {
    "429": (
        "The document was not submitted, and no job was made: the perimeter limits "
        "the rate of requests (429), and the deadline of 1 s leaves no time to try "
        "again."
    ),
    "401": (
        "The target's perimeter refused the credentials (401). Check "
        "SLM_OCR_MCP_AUTH and the credential it sends. No job was made."
    ),
}


def test_the_tool_sees_each_refusal_of_a_submission_of_any_size() -> None:
    """The tool reads the connection while it sends (#217), so a refusal reaches
    it where a client that only then reads may see a broken connection, as the
    test above records."""
    run = uuid.uuid4().hex
    sizes = {"8 B": 8, "1 MiB": 1 << 20, "10 MiB": 10 << 20}
    cases: list[dict[str, Any]] = [
        {
            "status": status,
            "agent": f"tool-{run}-{status}-{size}-{attempt}",
            "key": key,
            "size": sizes[size],
        }
        # The limited ones first, while limit-test's next token is still away.
        for status, key in (("429", api_key("limit-test")), ("401", api_keys.new_key()))
        for size in sizes
        for attempt in range(3)
    ]
    sources = ROOT / "clients" / "mcp" / "src" / "slm_ocr_mcp"
    given = {
        "url": "https://api.slm-ocr.test",
        "authority": CA.read_text(encoding="utf-8"),
        "limited": api_key("limit-test"),
        "modules": [
            (name, (sources / f"{name}.py").read_text(encoding="utf-8"))
            for name in _TOOL_MODULES
        ],
        "cases": cases,
    }
    before = _submissions()
    with _a_client_in_the_cluster() as name:
        ran = kubectl(
            "exec",
            "--stdin",
            "--namespace=default",
            name,
            "--",
            "python",
            "-c",
            _TOOL_UPLOADS,
            stdin=json.dumps(given),
            check=False,
        )
    assert ran.returncode == 0, ran.stderr
    saw = dict(json.loads(ran.stdout))
    for case in cases:
        print(f"{case['status']}, {case['size']} bytes: {saw[case['agent']]}")
    for case in cases:
        assert saw[case["agent"]] == _TOOL_SAYS[case["status"]], case["agent"]
    # The gateway answered each once: none was sent again.
    logged = access_log("user-agent", f"tool-{run}-", len(cases))
    answered = sorted(
        (line["user-agent"], str(line["response_code"])) for line in logged
    )
    assert answered == sorted((case["agent"], case["status"]) for case in cases)
    assert _submissions() == before, "behaviour: the API got a refused submission"


def _set_submissions_limit(requests: int) -> None:
    """Change what the bucket of submissions holds, on the cluster."""
    rule = "/spec/rateLimit/local/rules/1"
    patch = [
        {
            "op": "test",
            "path": f"{rule}/clientSelectors/0/methods/0/value",
            "value": "POST",
        },
        {"op": "replace", "path": f"{rule}/limit/requests", "value": requests},
    ]
    kubectl(
        "patch",
        "backendtrafficpolicy",
        gateway.NAME,
        IN,
        "--type=json",
        f"--patch={json.dumps(patch)}",
    )


def _wait_for_buckets(buckets: list[int]) -> None:
    def there() -> bool | None:
        return True if _buckets() == buckets else None

    wait_until(f"the proxy to have the buckets {buckets}", there, 120)


def test_submissions_have_a_bucket_of_their_own(added: list[str]) -> None:
    """On kind both of a client's buckets hold 600, so that of its submissions
    is lowered to 3 here, on a client of the test's own."""
    key = api_keys.new_key()
    added.append("submitter")
    with client(None) as gate:
        _seconds_until(gate, key, 404, lambda: _set_key("submitter", key))
    # A form with no document: the API answers 400, and no job is made.
    nothing = {"other": ("other", b"")}
    try:
        _set_submissions_limit(3)
        _wait_for_buckets([600, 3, 5])
        with client(None) as gate, client(None) as refusing:
            began = time.monotonic()
            passed = [
                gate.post("/v1/jobs", headers=bearer(key), files=nothing)
                for _ in range(3)
            ]
            fourth = refusing.post("/v1/jobs", headers=bearer(key), files=nothing)
            read = gate.get(_NOWHERE, headers=bearer(key))
            another = gate.post("/v1/jobs", headers=bearer(api_key()), files=nothing)
            took = time.monotonic() - began
    finally:
        _set_submissions_limit(600)
        _wait_for_buckets([600, 600, 5])
    # A token comes back to the bucket of 3 every 20 s.
    assert took < 20, f"precondition: the calls took {took:.1f} s, not under 20 s"
    assert [answer.status_code for answer in passed] == [400] * 3, "behaviour"
    assert fourth.status_code == 429, "behaviour: a fourth submission passed"
    assert fourth.headers["x-ratelimit-limit"] == "3", "behaviour"
    assert read.status_code == 404, "behaviour: a read was counted as a submission"
    assert another.status_code == 400, "behaviour: one bucket for two clients"


def test_a_change_of_the_keys_fills_every_bucket_again(added: list[str]) -> None:
    """Envoy Gateway sends the proxies the route afresh, with new buckets, for
    each change of the keys, as ``docs/kubernetes.md`` says."""
    new = api_keys.new_key()
    added.append("refill")
    with client("limit-test") as limited:

        def over() -> bool | None:
            return True if limited.get(_NOWHERE).status_code == 429 else None

        wait_until("limit-test to be over its limit", over, 30, every=0.1)
        with client(None) as gate:
            _seconds_until(gate, new, 404, lambda: _set_key("refill", new))
        answer = limited.get(_NOWHERE)
    # Full again: refilling alone takes 48 s to give back four tokens.
    left = answer.headers.get("x-ratelimit-remaining")
    assert (answer.status_code, left) == (404, "4")


# The route's timeout, where it acts (C132).

_ECHO = """
import json, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit


class Echo(BaseHTTPRequestHandler):
    def answer(self):
        if self.headers.get("transfer-encoding"):
            self.send_error(411)
            return
        self.rfile.read(int(self.headers.get("content-length", 0)))
        query = parse_qs(urlsplit(self.path).query)
        time.sleep(float(query.get("wait", ["0"])[0]))
        body = json.dumps({"headers": self.headers.items()}).encode()
        self.send_response(200)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    do_GET = do_POST = answer


ThreadingHTTPServer(("0.0.0.0", 8080), Echo).serve_forever()
"""
_ECHO_LABELS = {"app.kubernetes.io/name": "echo"}


def _named(kind: str, name: str, version: str, spec: object) -> dict[str, object]:
    return {
        "apiVersion": version,
        "kind": kind,
        "metadata": {"name": name, "namespace": "slm-ocr"},
        "spec": spec,
    }


def _echo_pod() -> dict[str, object]:
    worker = get("deployment", "worker", IN)["spec"]["template"]["spec"]
    [container] = worker["containers"]
    return {
        "apiVersion": "v1",
        "kind": "Pod",
        "metadata": {"name": "echo", "namespace": "slm-ocr", "labels": _ECHO_LABELS},
        "spec": {
            "automountServiceAccountToken": False,
            "enableServiceLinks": False,
            "restartPolicy": "Never",
            "terminationGracePeriodSeconds": 1,
            "nodeSelector": {"slm-ocr.dev/pool": "cpu"},
            "containers": [
                {
                    "name": "echo",
                    "image": container["image"],
                    "imagePullPolicy": "Never",
                    "command": ["python", "-c", _ECHO],
                    "readinessProbe": {"tcpSocket": {"port": 8080}},
                    "securityContext": {
                        "runAsNonRoot": True,
                        "runAsUser": 10001,
                        "runAsGroup": 10001,
                        "allowPrivilegeEscalation": False,
                        "capabilities": {"drop": ["ALL"]},
                        "readOnlyRootFilesystem": True,
                        "seccompProfile": {"type": "RuntimeDefault"},
                    },
                }
            ],
        },
    }


def _route(name: str, prefix: str, timeouts: object | None) -> dict[str, object]:
    rule: dict[str, object] = {
        "matches": [{"path": {"type": "PathPrefix", "value": prefix}}],
        "backendRefs": [{"name": "echo", "port": 8080}],
    }
    if timeouts is not None:
        rule["timeouts"] = timeouts
    return _named(
        "HTTPRoute",
        name,
        "gateway.networking.k8s.io/v1",
        {"parentRefs": [{"name": gateway.NAME}], "rules": [rule]},
    )


def _admit_the_proxies() -> dict[str, object]:
    proxies: dict[str, object] = {
        "namespaceSelector": {
            "matchLabels": {"kubernetes.io/metadata.name": gateway.NAMESPACE}
        },
        "podSelector": {"matchLabels": gateway.PROXY_LABELS},
    }
    return _named(
        "NetworkPolicy",
        "echo-from-the-gateway",
        "networking.k8s.io/v1",
        {
            "podSelector": {"matchLabels": _ECHO_LABELS},
            "policyTypes": ["Ingress"],
            "ingress": [{"from": [proxies], "ports": [{"port": 8080}]}],
        },
    )


def _delete(*what: str) -> None:
    kubectl("delete", *what, IN, "--ignore-not-found", "--wait", "--timeout=120s")


@pytest.fixture(scope="module")
def echo(one_of_each: None) -> Iterator[None]:
    """The echo pod behind a route of its own, with the ``/v1/jobs`` route's
    timeouts, and behind one that sets none; both admitted to it."""
    rendered = manifests.render(OVERLAYS / "kind", str(kube_tools.kubectl()))
    [rule] = rendered.one("HTTPRoute", "api")["spec"]["rules"]
    service = _named(
        "Service",
        "echo",
        "v1",
        {"selector": _ECHO_LABELS, "ports": [{"port": 8080}]},
    )
    try:
        apply(_echo_pod())
        apply(service)
        apply(_admit_the_proxies())
        apply(_route("echo", "/echo", rule["timeouts"]))
        apply(_route("echo-untimed", "/untimed", None))
        kubectl("wait", "pod/echo", IN, "--for=condition=Ready", "--timeout=180s")
        yield
    finally:
        _delete("httproute", "echo", "echo-untimed")
        _delete("networkpolicy", "echo-from-the-gateway")
        _delete("service", "echo")
        _delete("pod", "echo")


def _ready_to_answer(gate: httpx.Client, path: str) -> None:
    """Until the proxies have the route and reach the pod."""

    def answered() -> bool | None:
        return True if gate.get(path).status_code == 200 else None

    wait_until(f"the gateway to route {path}", answered, 120)


def _passes_a_late_answer(gate: httpx.Client) -> None:
    began = time.monotonic()
    answer = gate.post("/echo?wait=20", content=b"a small document")
    taken = time.monotonic() - began
    print(f"answered {answer.status_code} after {taken:.1f} s")
    assert answer.status_code == 200, answer.text
    assert taken >= 20


def test_an_answer_20_s_after_the_last_byte_is_passed_through(echo: None) -> None:
    with client() as gate:
        _ready_to_answer(gate, "/echo")
        _passes_a_late_answer(gate)
        # Without a timeout of its own, Envoy's default of 15 s applies.
        _ready_to_answer(gate, "/untimed")
        began = time.monotonic()
        cut = gate.post("/untimed?wait=20", content=b"a small document")
        taken = time.monotonic() - began
        print(f"with no timeout set, answered {cut.status_code} after {taken:.1f} s")
        assert cut.status_code == 504
        assert taken < 20


@pytest.fixture
def without_policies(echo: None) -> Iterator[None]:
    """The namespace as it was before 9.7's policies: a policy that allows
    everything, which adds up with them, and no policy of the test's own. The
    stack's own stay, so that a later test sees them made before the workloads."""
    anything: dict[str, object] = {}
    everything = _named(
        "NetworkPolicy",
        "allow-everything",
        "networking.k8s.io/v1",
        {
            "podSelector": {},
            "policyTypes": ["Ingress", "Egress"],
            "ingress": [anything],
            "egress": [anything],
        },
    )
    try:
        apply(everything)
        _delete("networkpolicy", "echo-from-the-gateway")
        yield
    finally:
        _delete("networkpolicy", "allow-everything")
        apply(_admit_the_proxies())


def test_a_late_answer_is_passed_through_without_the_policies_too(
    without_policies: None,
) -> None:
    with client() as gate:
        _ready_to_answer(gate, "/echo")
        _passes_a_late_answer(gate)


# A request that stops arriving, and a connection with none (C136). A request
# goes to the echo pod, which waits for a body without end: the API would end a
# stopped upload after its own 10 s.


def _held(tls: bool, rest: bytes | None) -> tuple[float, bytes]:
    """Open a connection to the gateway on a port forward of its own and, with
    ``tls``, do the handshake; with ``rest``, begin a ``POST /echo`` with the
    ``contract`` client's key and send ``rest`` of it; then nothing. The seconds
    until the connection is closed, and what was answered. The key is added
    here, so that no failure prints it among a function's arguments."""
    head = (
        "POST /echo HTTP/1.1\r\nHost: localhost\r\n"
        f"Authorization: Bearer {api_key()}\r\n"
    )
    trusted = ssl.create_default_context(cafile=CA)
    with forwarded() as url:
        host, port = url.removeprefix("https://").split(":")
        began = time.monotonic()
        received = b""
        with socket.create_connection((host, int(port)), timeout=150) as plain:
            held = trusted.wrap_socket(plain, server_hostname=host) if tls else plain
            with held, contextlib.suppress(ConnectionResetError, ssl.SSLError):
                if rest is not None:
                    held.sendall(head.encode() + rest)
                with contextlib.suppress(TimeoutError):
                    while chunk := held.recv(4096):
                        received += chunk
        return time.monotonic() - began, received


# Each case: whether it shakes hands, what it sends, and the gateway's limit.
_HELD: dict[str, tuple[bool, bytes | None, int]] = {
    # Ten bytes of the hundred it says it has.
    "stopped in its body": (True, b"Content-Length: 100\r\n\r\n0123456789", 75),
    # No blank line, so more headers may come.
    "stopped in its headers": (True, b"", 75),
    "with no request": (True, None, 60),
    "with no handshake": (False, None, 10),
}


def test_a_connection_that_holds_still_is_ended_after_its_time(echo: None) -> None:
    with client() as gate:
        _ready_to_answer(gate, "/echo")
    with ThreadPoolExecutor(len(_HELD)) as pool:
        running = {
            what: pool.submit(_held, tls, rest)
            for what, (tls, rest, _) in _HELD.items()
        }
    ended = {what: future.result() for what, future in running.items()}
    for what, (took, received) in ended.items():
        status = received.partition(b"\r\n")[0]
        print(f"a connection {what} ended after {took:.1f} s with {status!r}")
    for what, (took, _) in ended.items():
        limit = _HELD[what][2]
        assert took > limit - 1, (
            f"precondition: {what}, it ended after {took:.1f} s, before the "
            f"gateway's {limit} s, so something else ended it"
        )
        assert took < limit + 30, f"behaviour: {what}, held for {took:.1f} s"
    assert ended["stopped in its body"][1].startswith(b"HTTP/1.1 408"), "behaviour"
    # With its headers unfinished, closed with or without an answer.
    assert ended["stopped in its headers"][1][:12] in (b"", b"HTTP/1.1 408"), (
        "behaviour"
    )
    for what in ("with no request", "with no handshake"):
        assert ended[what][1] == b"", "behaviour"


# API keys (C133).


def test_the_gateways_policy_is_accepted() -> None:
    [ancestor] = get("securitypolicy", gateway.NAME, IN)["status"]["ancestors"]
    conditions = {c["type"]: c["status"] for c in ancestor["conditions"]}
    assert conditions["Accepted"] == "True", ancestor


def _set_key(client_id: str, key: str | None) -> None:
    """Put the client's key in the Secret, or with ``None`` delete it. The patch
    goes to kubectl's standard input, so that no key is among its arguments."""
    patch = {"stringData": {client_id: key}} if key else {"data": {client_id: None}}
    kubectl(
        "patch",
        "secret",
        api_keys.SECRET,
        IN,
        "--type=merge",
        "--patch-file=/dev/stdin",
        stdin=json.dumps(patch),
    )


@pytest.fixture
def added() -> Iterator[list[str]]:
    """The client IDs a test adds to the Secret, which are deleted after it."""
    client_ids: list[str] = []
    yield client_ids
    for client_id in client_ids:
        _set_key(client_id, None)


def _api_requests() -> float:
    """The requests the API has counted (C105), but for the kubelet's probes of
    its health."""
    with port_forward(f"pod/{one_pod('api')}", 8082) as url:
        text = httpx.get(f"{url}/metrics", timeout=30).text
    return sum(
        float(line.rsplit(" ", 1)[1])
        for line in text.splitlines()
        if line.startswith("slm_ocr_api_request_seconds_count{")
        and 'operation="healthz"' not in line
        and 'operation="readyz"' not in line
    )


def _gateway_restarts() -> dict[str, int]:
    """How often the containers of each pod of the gateway, the proxies and the
    controller, have restarted."""
    return {
        p["metadata"]["name"]: _restarts(p)
        for p in get("pods", GATEWAY_NAMESPACE)["items"]
        if "deletionTimestamp" not in p["metadata"]
    }


def test_a_call_without_a_valid_key_is_401_and_never_reaches_the_api(
    added: list[str],
) -> None:
    deleted = api_keys.new_key()
    with client(None) as gate:
        added.append("deleted")
        _seconds_until(gate, deleted, 404, lambda: _set_key("deleted", deleted))
        _seconds_until(gate, deleted, 401, lambda: _set_key("deleted", None))
        contract = api_key()
        calls: dict[str, dict[str, Any]] = {
            "no Authorization header": {},
            "a wrong key": {"headers": bearer(api_keys.new_key())},
            "a key in a query parameter": {
                "params": {"api_key": contract, "Authorization": f"Bearer {contract}"}
            },
            "a key under another header": {"headers": {"X-API-Key": contract}},
            "a deleted key": {"headers": bearer(deleted)},
        }
    restarts = _gateway_restarts()
    before = _api_requests()
    document = {"document": ("document", b"%PDF-1.7")}
    for what, sent in calls.items():
        # A port forward for each: kubectl ends one in which a connection fails,
        # and after a refused submission CI has found it gone at the next call.
        with client(None) as gate:
            read = gate.get(_NOWHERE, **sent)
            assert read.status_code == 401, what
            submitted = gate.post("/v1/jobs", files=document, **sent)
            assert submitted.status_code == 401, what
    assert _api_requests() == before
    # And the count does move for a call that the gateway lets by.
    with client(None) as gate:
        assert _status(gate, contract) == 404
    assert _api_requests() == before + 1
    # No proxy and no controller fell over on a refused upload.
    assert _gateway_restarts() == restarts


@pytest.mark.parametrize("name", ["contract", "mcp"])
def test_the_api_gets_the_clients_id_and_no_authorization_header(
    echo: None, name: str
) -> None:
    with client(name) as gate:
        _ready_to_answer(gate, "/echo")
        # A client cannot choose the ID it is counted by.
        answer = gate.get(
            "/echo",
            headers=[
                ("x-slm-ocr-client", "someone-else"),
                ("X-SLM-OCR-Client", "another"),
            ],
        )
    assert answer.status_code == 200, answer.text
    received = [(header.lower(), value) for header, value in answer.json()["headers"]]
    assert [value for header, value in received if header == "x-slm-ocr-client"] == [
        name
    ]
    assert "authorization" not in dict(received)
    assert api_key(name) not in answer.text


def _pods_of_the_gateway_and_api() -> list[Any]:
    found = get("pods", GATEWAY_NAMESPACE)["items"]
    return [p for p in found if "deletionTimestamp" not in p["metadata"]] + pods("api")


def _restarts(found: Any) -> int:
    return sum(s["restartCount"] for s in found["status"].get("containerStatuses", []))


def _running_as() -> dict[str, tuple[str, int]]:
    """Each pod of the gateway's namespace and of the API, by name, with its UID
    and, for the proxies and the API, how often its containers have restarted.
    The controller restarts when the API server is too slow to renew its leader
    lease, which is nothing of the keys'."""
    return {
        p["metadata"]["name"]: (
            p["metadata"]["uid"],
            0
            if p["metadata"]["labels"].get("control-plane") == "envoy-gateway"
            else _restarts(p),
        )
        for p in _pods_of_the_gateway_and_api()
    }


def test_a_key_added_and_deleted_takes_effect_with_no_restart_and_no_gap(
    added: list[str],
) -> None:
    """A rotation: the client's new key under a new ID, then its old one deleted
    (C133). The key that stays is taken throughout each change."""
    before = _running_as()
    old, new = api_keys.new_key(), api_keys.new_key()
    added += ["rotating", "rotating.new"]
    with client(None) as gate, client(None) as beside:
        _seconds_until(gate, old, 404, lambda: _set_key("rotating", old))
        with sampling(lambda: _status(beside, old), every=0.05) as kept_old:
            accepted = _seconds_until(
                gate, new, 404, lambda: _set_key("rotating.new", new)
            )
        with sampling(lambda: _status(beside, new), every=0.05) as kept_new:
            refused = _seconds_until(gate, old, 401, lambda: _set_key("rotating", None))
    print(f"a key added was taken after {accepted:.2f} s")
    print(f"a key deleted was refused after {refused:.2f} s")
    print(f"meanwhile the other key: {len(kept_old)} and {len(kept_new)} calls")
    assert set(kept_old) == set(kept_new) == {404}
    assert _running_as() == before


def _asks_for(missing: str) -> None:
    """Have the SecurityPolicy read the keys from the Secret ``missing``."""
    patch = {"spec": {"apiKeyAuth": {"credentialRefs": [{"name": missing}]}}}
    kubectl(
        "patch",
        "securitypolicy",
        gateway.NAME,
        IN,
        "--type=merge",
        f"--patch={json.dumps(patch)}",
    )


def _assert_serves_nothing(gate: httpx.Client, key: str) -> None:
    before = _api_requests()
    assert [_status(gate, key), _status(gate, None)] == [500, 500]
    assert _api_requests() == before


def test_keys_the_gateway_cannot_use_serve_no_route(added: list[str]) -> None:
    """Without its Secret, or with one key under two clients, the gateway answers
    every call 500 and passes none on: it is never open (C133)."""
    contract = api_key()
    added.append("twin")
    with client(None) as gate:
        try:
            _seconds_until(gate, contract, 500, lambda: _asks_for("no-such-secret"))
            _assert_serves_nothing(gate, contract)
        finally:
            _asks_for(api_keys.SECRET)
        _seconds_until(gate, contract, 404)
        _seconds_until(gate, contract, 500, lambda: _set_key("twin", contract))
        _assert_serves_nothing(gate, contract)
        _seconds_until(gate, contract, 404, lambda: _set_key("twin", None))


# What the keys' Secret may hold (C133).

_KEYS_POLICY = "slm-ocr-gateway-api-keys"


def _patch_keys(
    data: dict[str, str], *options: str
) -> subprocess.CompletedProcess[str]:
    """A patch of the Secret's data, which is base64, that may be refused."""
    return kubectl(
        "patch",
        "secret",
        api_keys.SECRET,
        IN,
        "--type=merge",
        "--patch-file=/dev/stdin",
        *options,
        stdin=json.dumps({"data": data}),
        check=False,
    )


def _data(value: bytes) -> str:
    return base64.b64encode(value).decode()


def _refused(ran: subprocess.CompletedProcess[str]) -> bool:
    return ran.returncode != 0 and _KEYS_POLICY in ran.stderr


def _refuses_an_empty_value() -> bool:
    return _refused(_patch_keys({"probe": ""}, "--dry-run=server"))


def _wait_for_the_policy(bound: bool) -> None:
    """Until the API server holds the Secret to the policy, or no longer does."""

    def as_asked() -> bool | None:
        return True if _refuses_an_empty_value() == bound else None

    wait_until(f"the policy to be {'in' if bound else 'out of'} force", as_asked, 120)


def test_a_value_the_gateway_cannot_read_is_refused_and_revocation_holds(
    added: list[str],
) -> None:
    """An empty value or one that is not text would stop the gateway taking any
    later change of the keys, so it is never stored."""
    doomed = api_keys.new_key()
    added += ["doomed", "bad"]
    _wait_for_the_policy(True)
    values = {"empty": b"", "binary": b"\xff\xfe", "not ASCII": "\u00e9".encode()}
    with client(None) as gate:
        _seconds_until(gate, doomed, 404, lambda: _set_key("doomed", doomed))
        for what, value in values.items():
            # A new entry, and an old one blanked so as to revoke it.
            for client_id in ("bad", "doomed"):
                assert _refused(_patch_keys({client_id: _data(value)})), what
        created = kubectl(
            "create",
            "secret",
            "generic",
            api_keys.SECRET,
            IN,
            "--from-literal=bad=",
            "--dry-run=server",
            check=False,
        )
        assert _refused(created), created.stderr
        _seconds_until(gate, doomed, 401, lambda: _set_key("doomed", None))
        assert _status(gate, api_key()) == 404


def test_a_bad_value_stored_before_the_policy_can_be_found_and_removed(
    added: list[str],
) -> None:
    """With such a value the gateway keeps the keys it had, a deleted one among
    them, until the value is removed."""
    leaked = api_keys.new_key()
    # The bad entry first: while it is there, no other change is taken.
    added += ["early", "leaked"]
    _wait_for_the_policy(True)
    with client(None) as gate:
        _seconds_until(gate, leaked, 404, lambda: _set_key("leaked", leaked))
        binding = get("validatingadmissionpolicybinding", _KEYS_POLICY)
        try:
            kubectl("delete", "validatingadmissionpolicybinding", _KEYS_POLICY)
            _wait_for_the_policy(False)
            assert _patch_keys({"early": ""}).returncode == 0
            _set_key("leaked", None)
            # Far longer than a change takes to reach the proxies.
            time.sleep(10)
            assert _status(gate, leaked) == 404
        finally:
            apply(
                {
                    "apiVersion": binding["apiVersion"],
                    "kind": binding["kind"],
                    "metadata": {"name": _KEYS_POLICY},
                    "spec": binding["spec"],
                }
            )
        _wait_for_the_policy(True)
        # The check that docs/kubernetes.md gives: it names the bad entry.
        checked = kubectl(
            "annotate",
            "secret",
            api_keys.SECRET,
            IN,
            "slm-ocr/check=1",
            "--overwrite",
            "--dry-run=server",
            check=False,
        )
        assert _refused(checked), checked.stderr
        assert "early" in checked.stderr
        # No write that leaves it is taken, and the one that removes it is.
        assert _refused(_patch_keys({"other": _data(api_keys.new_key().encode())}))
        _seconds_until(gate, leaked, 401, lambda: _set_key("early", None))


# What a BackendTrafficPolicy may say of limits (C134).

_LIMITS_POLICY = "slm-ocr-gateway-rate-limits"


def _rules_now() -> list[Any]:
    policy = get("backendtrafficpolicy", gateway.NAME, IN)
    return policy["spec"]["rateLimit"]["local"]["rules"]


def _patch_rules(rules: list[Any], *options: str) -> subprocess.CompletedProcess[str]:
    """A change of the route's limits, which may be refused."""
    patch = {"spec": {"rateLimit": {"local": {"rules": rules}}}}
    return kubectl(
        "patch",
        "backendtrafficpolicy",
        gateway.NAME,
        IN,
        "--type=merge",
        f"--patch={json.dumps(patch)}",
        *options,
        check=False,
    )


def _limit(requests: int, *selectors: dict[str, Any]) -> dict[str, Any]:
    return {
        "clientSelectors": list(selectors),
        "limit": {"requests": requests, "unit": "Minute"},
    }


def _refused_limits(ran: subprocess.CompletedProcess[str]) -> bool:
    return ran.returncode != 0 and _LIMITS_POLICY in ran.stderr


def test_a_limit_the_proxies_cannot_take_is_refused_and_revocation_holds(
    added: list[str],
) -> None:
    """Each of these values would leave the policy ``Accepted`` while the proxies
    refused their route configuration, the keys with it, so none is stored."""
    each = {"headers": [{"name": _CLIENT_HEADER, "type": "Distinct"}]}
    post, put = {"methods": [{"value": "POST"}]}, {"methods": [{"value": "PUT"}]}

    def header(name: str, kind: str = "Distinct", **value: str) -> dict[str, Any]:
        return {"headers": [{"name": name, "type": kind} | value]}

    refused = {
        "a limit of none": _limit(0, each),
        "two methods in a selector": _limit(
            5, each | {"methods": [{"value": "POST"}, {"value": "PUT"}]}
        ),
        "a method in each of two selectors": _limit(5, each | post, put),
        "an empty regular expression": _limit(
            5, header(_CLIENT_HEADER, "RegularExpression", value="")
        ),
        "a header's name with a line break": _limit(5, header("a\nb")),
    }
    compiled = get("validatingadmissionpolicy", _LIMITS_POLICY)
    checked = compiled.get("status", {}).get("typeChecking", {})
    assert not checked.get("expressionWarnings"), checked
    rules = _rules_now()

    def in_force() -> bool | None:
        ran = _patch_rules([refused["a limit of none"]], "--dry-run=server")
        return True if _refused_limits(ran) else None

    wait_until("the limits' policy to be in force", in_force, 120)
    shut_out = api_keys.new_key()
    added.append("shut-out")
    with client(None) as gate:
        _seconds_until(gate, shut_out, 404, lambda: _set_key("shut-out", shut_out))
        try:
            for what, rule in refused.items():
                ran = _patch_rules([*rules, rule])
                assert _refused_limits(ran), f"{what}: {ran.stdout}{ran.stderr}"
            second = {
                "apiVersion": "gateway.envoyproxy.io/v1alpha1",
                "kind": "BackendTrafficPolicy",
                "metadata": {"name": "second", "namespace": "slm-ocr"},
                "spec": {
                    "targetRefs": [
                        {
                            "group": "gateway.networking.k8s.io",
                            "kind": "HTTPRoute",
                            "name": "api",
                        }
                    ],
                    "rateLimit": {"local": {"rules": [refused["a limit of none"]]}},
                },
            }
            created = kubectl(
                "create",
                "--filename=-",
                "--dry-run=server",
                stdin=json.dumps(second),
                check=False,
            )
            assert _refused_limits(created), created.stderr
        finally:
            # Nothing to undo, unless one of them was taken.
            restored = _patch_rules(rules)
        assert restored.returncode == 0, restored.stderr
        # The proxies still take a change: a key deleted now is refused.
        _seconds_until(gate, shut_out, 401, lambda: _set_key("shut-out", None))
    assert _buckets() == [600, 600, 5]


def _config_dump() -> str:
    """Envoy's dump of its configuration, from its admin port, which it opens to
    its own pod alone."""
    [proxy] = proxies()
    name = f"pod/{proxy['metadata']['name']}"
    with port_forward(name, 19000, namespace=gateway.NAMESPACE) as url:
        answer = httpx.get(f"{url}/config_dump", timeout=60)
    assert answer.status_code == 200
    return answer.text


def _logs() -> dict[str, str]:
    """The whole log of every container of the gateway's pods, the proxy's and
    the controller's among them, and of the API's, by pod."""
    found: dict[str, str] = {}
    for p in _pods_of_the_gateway_and_api():
        name, namespace = p["metadata"]["name"], p["metadata"]["namespace"]
        said = ["logs", f"--namespace={namespace}", name, "--all-containers"]
        found[name] = kubectl(*said, "--tail=-1").stdout
        if _restarts(p):
            before = kubectl(*said, "--tail=-1", "--previous", check=False)
            found[f"{name}, before its restart"] = before.stdout
    return found


def test_a_key_is_in_no_log_and_not_in_the_proxys_configuration_dump(
    added: list[str],
) -> None:
    canary = api_keys.new_key()
    added.append("canary")
    path = f"/v1/jobs/canary-{uuid.uuid4().hex}"
    in_the_query = {"api_key": canary, "Authorization": f"Bearer {canary}"}
    with client(None) as gate:
        _seconds_until(gate, canary, 404, lambda: _set_key("canary", canary))
        calls: list[tuple[int, dict[str, Any]]] = [
            (404, {"headers": bearer(canary)}),
            (404, {"headers": bearer(canary), "params": in_the_query}),
            (401, {"params": in_the_query}),
            (401, {"headers": {"X-API-Key": canary}}),
        ]
        for status, sent in calls:
            assert gate.get(path, **sent).status_code == status
        submitted = gate.post(
            "/v1/jobs",
            files={"document": ("document", two_pages())},
            headers=bearer(canary),
            params=in_the_query,
        )
        assert submitted.status_code == 202
        dump = _config_dump()
        _seconds_until(gate, canary, 401, lambda: _set_key("canary", None))
        assert gate.get(path, headers=bearer(canary)).status_code == 401
    wait_until("the worker to finish the canary's job", drained, 600)
    keys = [canary, *(api_key(name) for name in kind_secrets.CLIENTS)]

    # The dump holds the credentials, redacted.
    assert "api_key_auth" in dump
    assert "[redacted]" in dump
    assert not any(trace in dump for key in keys for trace in traces(key))

    # The access log has each call, with its path and without its query.
    lines = access_log("x-envoy-origin-path", path, 5)
    assert {line["x-envoy-origin-path"] for line in lines} == {path}
    answered = sorted(int(line["response_code"]) for line in lines)
    assert answered == [401, 401, 401, 404, 404]

    logs = _logs()
    # The proxy's, the controller's and the API's were read.
    for prefix in ("envoy-slm-ocr-", "envoy-gateway-", "api-"):
        assert any(n.startswith(prefix) and text for n, text in logs.items()), prefix
    leaked = [
        name
        for name, text in logs.items()
        if any(trace in text for key in keys for trace in traces(key))
    ]
    assert leaked == []
    assert not [name for name, text in logs.items() if "api_key=" in text]


# What the gateway takes.


def _containers(selector: str) -> dict[str, tuple[str, Any]]:
    """The node and status of each running container of the gateway's pods that
    ``selector`` matches, by its name."""
    return {
        status["name"]: (running["spec"]["nodeName"], status)
        for running in get("pods", GATEWAY_NAMESPACE, selector)["items"]
        for status in running["status"]["containerStatuses"]
    }


def _memory(node: str, status: Any) -> float:
    """The working set, in MiB, of the running container of ``status``, as the
    node's runtime counts it."""
    said = registries.docker(
        "exec",
        node,
        "crictl",
        "stats",
        "--output",
        "json",
        "--id",
        status["containerID"].removeprefix("containerd://"),
    )
    [stat] = json.loads(said)["stats"]
    return int(stat["memory"]["workingSetBytes"]["value"]) / 1024**2


def test_the_memory_of_the_gateway_is_recorded() -> None:
    controller = _containers("--selector=control-plane=envoy-gateway")
    proxy = _containers(f"--selector={OWNED}")
    taken = {
        name: _memory(node, status)
        for name, (node, status) in {**controller, **proxy}.items()
    }
    for name, (_, status) in {**controller, **proxy}.items():
        print(f"{name}: {taken[name]:.0f} MiB, restarts {status['restartCount']}")
    # Their limits on kind.
    assert taken["envoy-gateway"] < 1024
    assert taken["envoy"] < 512
    # The proxy has not restarted. The controller's count is only printed: it
    # restarts when the API server is too slow to renew its leader lease.
    assert [status["restartCount"] for _, status in proxy.values()] == [0, 0]
    # The stack's pods are as they were.
    assert [len(pods(app)) for app in ("api", "engine", "worker")] == [1, 1, 1]
