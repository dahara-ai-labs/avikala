"""The gateway of the manifests, read as C132 to C136 of
``plans/milestone-12-gateway.md`` hold it: its listeners, the images it names, its
route's timeout against the time the API may take, whether every route on it
needs an API key and has its rate limits, and its limits on clients."""

import functools
import re
from typing import Any

import yaml

from avikala_kube import ROOT
from avikala_kube.manifests import Manifests, Object

NAME = "avikala"
ROUTE_KINDS = ("HTTPRoute", "GRPCRoute", "TCPRoute", "TLSRoute", "UDPRoute")
_GROUP = "gateway.networking.k8s.io"
# Where Envoy Gateway runs, and the proxies it makes: its default, the
# controller's namespace.
NAMESPACE = "envoy-gateway-system"
# What it labels the proxies of one gateway with.
PROXY_LABELS = {
    "app.kubernetes.io/component": "proxy",
    "gateway.envoyproxy.io/owning-gateway-name": NAME,
    "gateway.envoyproxy.io/owning-gateway-namespace": NAME,
}

# The API's settings in C132's figure for what holds back its answer to a
# submission it has received in full, which the route's timeout counts from.
_AFTER_THE_LAST_BYTE = (
    "API_SUBMISSION_WAIT",
    "API_REDIS_POOL_TIMEOUT",
    "API_CHECK_TIMEOUT",
)
_DURATION = re.compile(r"(\d+)(h|ms|m|s)")
_SECONDS = {"h": 3600, "m": 60, "s": 1, "ms": 0.001}


def listeners_without_tls(objects: Manifests) -> list[str]:
    """``gateway/listener`` of every listener that does not end TLS itself with a
    certificate."""
    return [
        f"{found['metadata']['name']}/{listener['name']}"
        for found in objects.objects
        if found["kind"] == "Gateway"
        for listener in found["spec"]["listeners"]
        if listener["protocol"] != "HTTPS"
        or listener.get("tls", {}).get("mode") != "Terminate"
        or not listener["tls"].get("certificateRefs")
    ]


def _config_images(config: Object) -> list[str]:
    """The images that Envoy Gateway's configuration names: its shutdown
    manager's and, if it has one, its rate-limit service's."""
    kube = yaml.safe_load(config["data"]["envoy-gateway.yaml"])["provider"][
        "kubernetes"
    ]
    containers: list[dict[str, Any]] = [
        kube.get("shutdownManager", {}),
        kube.get("rateLimitDeployment", {}).get("container", {}),
    ]
    return [c["image"] for c in containers if "image" in c]


def images(objects: Manifests) -> list[str]:
    """Every image the gateway's objects name: Envoy Gateway's containers, the
    images of its configuration, and the proxies' that an ``EnvoyProxy`` sets."""
    found: list[str] = []
    for object_ in objects.objects:
        if object_["kind"] == "EnvoyProxy":
            deployment = object_["spec"]["provider"]["kubernetes"]["envoyDeployment"]
            found.append(deployment["container"]["image"])
        elif object_["metadata"].get("namespace") == NAMESPACE:
            found += [c["image"] for c in Manifests([object_]).containers()]
            if object_["kind"] == "ConfigMap" and "envoy-gateway.yaml" in object_.get(
                "data", {}
            ):
                found += _config_images(object_)
    return found


def _api_default(name: str) -> int:
    """The API's default of a setting in seconds, read from its code, so that the
    gateway is checked against what the API does."""
    source = (ROOT / "services" / "api" / "src" / "config.rs").read_text(
        encoding="utf-8"
    )
    # rustfmt breaks a long call across lines.
    match = re.search(
        rf'read\(\s*"{name}",\s*seconds,\s*\|\|\s*Duration::from_secs\((\d+)\)\s*\)',
        source,
    )
    if not match:
        raise LookupError(f"config.rs has no default of {name}")
    return int(match[1])


@functools.cache
def api_defaults() -> dict[str, int]:
    """The API's defaults of the settings above."""
    return {name: _api_default(name) for name in _AFTER_THE_LAST_BYTE}


@functools.cache
def api_body_timeout_default() -> int:
    """The API's default of ``API_BODY_TIMEOUT``."""
    return _api_default("API_BODY_TIMEOUT")


@functools.cache
def longest_poll_pause() -> float:
    """The longest the MCP tool waits between two reads of a job, read from its
    code."""
    source = (ROOT / "clients" / "mcp" / "src" / "avikala_mcp" / "target.py").read_text(
        encoding="utf-8"
    )
    match = re.search(r"^ {4}longest: float = ([0-9.]+)$", source, re.MULTILINE)
    if not match:
        raise LookupError("target.py has no longest pause between polls")
    return float(match[1])


@functools.cache
def job_store_response_timeout() -> int:
    """The longest the API waits for the job store to answer a command, which no
    setting changes."""
    source = (ROOT / "services" / "api" / "src" / "store" / "mod.rs").read_text(
        encoding="utf-8"
    )
    match = re.search(
        r"const RESPONSE_TIMEOUT: Duration = Duration::from_secs\((\d+)\);", source
    )
    if not match:
        raise LookupError("store/mod.rs has no RESPONSE_TIMEOUT")
    return int(match[1])


def api_time_after_the_last_byte(overlay: Manifests) -> int:
    """C132's figure for what the API may take to answer a submission after its
    last byte: the wait for a turn, one for a connection to the job store, the
    check and one command of the job store's at its limit. It is not a bound: it
    leaves out the wait for a check slot and the other commands
    (``docs/kubernetes.md``, "The gateway")."""
    settings = overlay.one("ConfigMap", "api-config")["data"]
    waits = (
        int(settings.get(name, default)) for name, default in api_defaults().items()
    )
    return sum(waits) + job_store_response_timeout()


def _seconds(duration: str) -> float:
    """A duration of the Gateway API, such as ``1m30s``."""
    parts = _DURATION.findall(duration)
    if "".join(f"{n}{unit}" for n, unit in parts) != duration:
        raise ValueError(f"{duration!r} is not a duration")
    return sum(int(n) * _SECONDS[unit] for n, unit in parts)


def route_timeout(overlay: Manifests) -> float:
    """The seconds the gateway gives the API to answer on its route."""
    [rule] = overlay.one("HTTPRoute", "api")["spec"]["rules"]
    return _seconds(rule["timeouts"]["request"])


def route_timeout_problem(overlay: Manifests) -> str | None:
    """Why the route's timeout would cut the API off, or ``None``. A timeout of
    zero is none at all, which would leave nothing to end a hung request."""
    given, needed = route_timeout(overlay), api_time_after_the_last_byte(overlay)
    if given <= needed:
        return f"the route's timeout, {given} s, is not above the API's {needed} s"
    return None


def _on_the_gateway(policy: Object, namespace: str) -> bool:
    """Whether the policy is attached to the whole of the gateway, which is in
    ``namespace``: from that namespace, to no one listener, and by name."""
    return policy["metadata"].get("namespace") == namespace and any(
        (ref.get("group"), ref.get("kind"), ref.get("name"), ref.get("sectionName"))
        == (_GROUP, "Gateway", NAME, None)
        for ref in policy["spec"].get("targetRefs", [])
    )


def _is_the_gateway(parent: dict[str, Any], route: str, namespace: str) -> bool:
    """Whether ``parent``, named by a route of the namespace ``route``, is the
    gateway, which is in ``namespace``."""
    return (
        parent.get("group", _GROUP),
        parent.get("kind", "Gateway"),
        parent.get("namespace", route),
        parent["name"],
    ) == (_GROUP, "Gateway", namespace, NAME)


def key_problems(objects: Manifests) -> list[str]:
    """Why a route could be served with no API key, or nothing (C133, S4): the
    gateway has no ``SecurityPolicy`` with ``apiKeyAuth``, a route attaches to
    something else, or another ``SecurityPolicy`` lacks the same ``apiKeyAuth``.
    Envoy Gateway does not merge policies: one on a route, a rule or a listener
    takes the place of the gateway's there, so every other one is held to it,
    whatever it targets and however."""
    namespace = objects.one("Gateway", NAME)["metadata"]["namespace"]
    policies = [o for o in objects.objects if o["kind"] == "SecurityPolicy"]
    keys = [
        policy["spec"]["apiKeyAuth"]
        for policy in policies
        if _on_the_gateway(policy, namespace) and "apiKeyAuth" in policy["spec"]
    ]
    if not keys:
        return [f"no SecurityPolicy with apiKeyAuth is attached to the Gateway {NAME}"]
    problems = [
        f"SecurityPolicy/{policy['metadata']['name']} has not the Gateway's apiKeyAuth"
        for policy in policies
        if policy["spec"].get("apiKeyAuth") != keys[0]
    ]
    problems += [
        f"{route['kind']}/{route['metadata']['name']} attaches to {parent}, "
        f"not to the Gateway {NAME} alone"
        for route in objects.objects
        if route["kind"] in ROUTE_KINDS
        for parent in route["spec"].get("parentRefs", [])
        if not _is_the_gateway(
            parent, route["metadata"].get("namespace", ""), namespace
        )
    ]
    return problems


def _on_the_route(policy: Object, route: Object) -> bool:
    """Whether the policy names the whole of the route: from the route's
    namespace, to no one rule, and by name."""
    metadata = route["metadata"]
    return policy["metadata"].get("namespace") == metadata.get("namespace") and any(
        (ref.get("group"), ref.get("kind"), ref.get("name"), ref.get("sectionName"))
        == (_GROUP, route["kind"], metadata["name"], None)
        for ref in policy["spec"].get("targetRefs", [])
    )


def _rules(policy: Object) -> list[dict[str, Any]]:
    return policy["spec"].get("rateLimit", {}).get("local", {}).get("rules", [])


def _refused_by_the_proxies(
    rule: dict[str, Any], selectors: list[dict[str, Any]]
) -> list[str]:
    """What of the rule Envoy Gateway would take and the proxies refuse, their
    route configuration whole. The admission policy of the limits holds a cluster
    to the same."""
    problems: list[str] = []
    if rule["limit"]["requests"] < 1:
        problems.append("must allow at least 1 request")
    # Each method makes a bucket of its own with the same descriptor.
    if sum(len(s.get("methods", [])) for s in selectors) > 1:
        problems.append("names more than one method")
    matches = [
        match for s in selectors for match in (*s.get("headers", []), s.get("path", {}))
    ] + [match for s in selectors for match in s.get("queryParams", [])]
    if any(match.get("type") == "RegularExpression" for match in matches):
        problems.append("uses a regular expression")
    return problems


def _rule_problems(rules: list[dict[str, Any]], client_header: str) -> list[str]:
    """Why the rules would not limit each client by the ID of its key."""
    problems: list[str] = []
    for_each_client = False
    for at, rule in enumerate(rules):
        selectors = rule.get("clientSelectors", [])
        headers = [header for s in selectors for header in s.get("headers", [])]
        if not headers:
            problems.append(f"rule {at} has no bucket for each client, but one for all")
        problems += [
            f"rule {at} counts by the header {header['name']}, which a client sets"
            for header in headers
            if header["name"] != client_header
        ]
        if rule.get("shadowMode"):
            problems.append(f"rule {at} is in shadow mode, which refuses nothing")
        problems += [
            f"rule {at} {problem}, which the proxies would refuse with every "
            "route and key"
            for problem in _refused_by_the_proxies(rule, selectors)
        ]
        # A rule for each client's every request.
        for_each_client |= [set(s) for s in selectors] == [{"headers"}] and [
            (h["name"], h.get("type")) for h in headers
        ] == [(client_header, "Distinct")]
    if not for_each_client:
        problems.append("there is no rule for each client's every request")
    return problems


def limit_problems(objects: Manifests) -> list[str]:
    """Why a route could be served with no rate limit, or with one counted by
    what a client chooses, or nothing (C134): a route is not named whole by a
    ``BackendTrafficPolicy`` with local limits, the limits do not count each
    client by the header the ``SecurityPolicy`` sends its ID in, or another
    ``BackendTrafficPolicy`` lacks the same limits, which on a rule of a route
    would take their place."""
    namespace = objects.one("Gateway", NAME)["metadata"]["namespace"]
    [client_header] = {
        policy["spec"]["apiKeyAuth"]["forwardClientIDHeader"]
        for policy in objects.objects
        if policy["kind"] == "SecurityPolicy" and _on_the_gateway(policy, namespace)
    }
    policies = [o for o in objects.objects if o["kind"] == "BackendTrafficPolicy"]
    problems: list[str] = []
    limits: list[Object] = []
    for route in objects.objects:
        if route["kind"] not in ROUTE_KINDS:
            continue
        named = f"{route['kind']}/{route['metadata']['name']}"
        found = [p for p in policies if _on_the_route(p, route) and _rules(p)]
        if len(found) != 1:
            problems.append(f"{named} is named by {len(found)} policies with limits")
            continue
        limits += found
        problems += [
            f"{named}: {problem}"
            for problem in _rule_problems(_rules(found[0]), client_header)
        ]
    if limits:
        problems += [
            f"BackendTrafficPolicy/{policy['metadata']['name']} has not the "
            "route's rateLimit"
            for policy in policies
            if policy["spec"].get("rateLimit") != limits[0]["spec"]["rateLimit"]
        ]
    return problems


def client_limit_problems(overlay: Manifests) -> list[str]:
    """Why the gateway could lack a limit on its clients, or nothing (C136): no
    limit on connections, a request given no longer to arrive than the API may
    take to read it, a connection that could idle for Envoy's hour or take as
    long to shake hands, an idle one closed between a client's polls, or a second
    ``ClientTrafficPolicy``, which on a listener would take the place of the
    gateway's."""
    namespace = overlay.one("Gateway", NAME)["metadata"]["namespace"]
    policies = [o for o in overlay.objects if o["kind"] == "ClientTrafficPolicy"]
    problems = [
        f"ClientTrafficPolicy/{policy['metadata']['name']} is not on the Gateway "
        f"{NAME} as a whole"
        for policy in policies
        if not _on_the_gateway(policy, namespace)
    ]
    whole = [p for p in policies if _on_the_gateway(p, namespace)]
    if len(whole) != 1:
        return [*problems, f"the Gateway {NAME} has {len(whole)} policies on clients"]
    spec = whole[0]["spec"]
    if spec.get("connection", {}).get("connectionLimit", {}).get("value", 0) < 1:
        problems.append("there is no connectionLimit")
    settings = overlay.one("ConfigMap", "api-config")["data"]
    reading = int(
        settings.get("API_SUBMISSION_WAIT", api_defaults()["API_SUBMISSION_WAIT"])
    ) + int(settings.get("API_BODY_TIMEOUT", api_body_timeout_default()))
    timeouts = spec.get("timeout", {})
    given = timeouts.get("http", {}).get("requestReceivedTimeout")
    if given is None or _seconds(given) <= reading:
        problems.append(
            f"requestReceivedTimeout, {given}, is not above the API's {reading} s "
            "to take a body"
        )
    idle = timeouts.get("http", {}).get("idleTimeout")
    if idle is None or _seconds(idle) <= longest_poll_pause():
        problems.append(
            f"idleTimeout, {idle}, is not above the {longest_poll_pause():g} s "
            "between a client's polls"
        )
    handshake = timeouts.get("tcp", {}).get("tlsHandshakeTimeout")
    if handshake is None or _seconds(handshake) <= 0:
        problems.append(f"tlsHandshakeTimeout, {handshake}, ends no handshake")
    return problems
