"""The gateway in front of the API as ``kubectl kustomize`` renders it (C131,
C132, C133 and C135 of ``plans/milestone-12-gateway.md``), and Envoy Gateway's install
on kind. No cluster: CI's Python job runs these."""

import base64
import copy
import random
import re
import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
import yaml

from avikala_kube import PLATFORM, api_keys, gateway, manifests, pins, tools
from avikala_kube.manifests import Manifests
from kind_jobs import run_contract_suite
from render_support import require_kubectl

ROOT = Path(__file__).resolve().parents[2]
OVERLAYS = ("kind", "production")


@pytest.fixture(params=OVERLAYS)
def overlay(
    request: pytest.FixtureRequest, rendered: dict[str, Manifests]
) -> Manifests:
    return rendered[request.param]


def _of_kind(objects: Manifests, kind: str) -> list[dict[str, Any]]:
    return [o for o in objects.objects if o["kind"] == kind]


# The gateway.


def test_there_is_one_gateway_of_the_class_avikala(overlay: Manifests) -> None:
    [class_] = _of_kind(overlay, "GatewayClass")
    assert class_["metadata"]["name"] == "avikala"
    assert class_["spec"]["controllerName"] == (
        "gateway.envoyproxy.io/gatewayclass-controller"
    )
    [found] = _of_kind(overlay, "Gateway")
    assert found["metadata"]["name"] == "avikala"
    assert found["spec"]["gatewayClassName"] == "avikala"


def test_every_listener_serves_tls(overlay: Manifests) -> None:
    [listener] = overlay.one("Gateway", "avikala")["spec"]["listeners"]
    assert listener["port"] == 443
    assert gateway.listeners_without_tls(overlay) == []
    assert listener["tls"]["certificateRefs"] == [
        {"kind": "Secret", "name": "gateway-tls"}
    ]


@pytest.mark.parametrize(
    "change",
    [
        {"protocol": "HTTP"},
        {"tls": {"mode": "Passthrough"}},
        {"tls": {"mode": "Terminate", "certificateRefs": []}},
    ],
    ids=["plain-http", "passthrough", "no-certificate"],
)
def test_the_listener_check_fails_a_listener_that_does_not_end_tls(
    rendered: dict[str, Manifests], change: dict[str, object]
) -> None:
    broken = copy.deepcopy(rendered["kind"])
    [listener] = broken.one("Gateway", "avikala")["spec"]["listeners"]
    listener.update(change)
    assert gateway.listeners_without_tls(broken) == ["avikala/https"]


def test_the_listener_asks_for_tls_1_2_at_least(overlay: Manifests) -> None:
    [policy] = _of_kind(overlay, "ClientTrafficPolicy")
    assert policy["spec"]["targetRefs"] == [
        {
            "group": "gateway.networking.k8s.io",
            "kind": "Gateway",
            "name": "avikala",
        }
    ]
    assert policy["spec"]["tls"]["minVersion"] == "1.2"


def test_only_v1_jobs_is_routed_to_the_api(overlay: Manifests) -> None:
    routes = [o for o in overlay.objects if o["kind"] in gateway.ROUTE_KINDS]
    [route] = routes
    assert route["kind"] == "HTTPRoute"
    assert route["spec"]["parentRefs"] == [{"name": "avikala"}]
    [rule] = route["spec"]["rules"]
    assert rule["matches"] == [{"path": {"type": "PathPrefix", "value": "/v1/jobs"}}]
    assert rule["backendRefs"] == [{"name": "api", "port": 8080}]


# The route's timeout (C132).


def test_the_routes_timeout_is_above_the_apis_time_after_the_last_byte(
    overlay: Manifests,
) -> None:
    # C132's figure, 55 s: 10 s for a turn, 5 s for a connection, 10 s for the
    # check and 30 s for one of the job store's answers (docs/kubernetes.md says
    # what it leaves out).
    assert gateway.api_time_after_the_last_byte(overlay) == 55
    assert gateway.route_timeout(overlay) == 90
    assert gateway.route_timeout_problem(overlay) is None


@pytest.mark.parametrize("timeout", ["55s", "15s", "0s"])
def test_the_timeout_check_fails_a_route_not_above_it(
    rendered: dict[str, Manifests], timeout: str
) -> None:
    broken = copy.deepcopy(rendered["kind"])
    [rule] = broken.one("HTTPRoute", "api")["spec"]["rules"]
    rule["timeouts"]["request"] = timeout
    assert gateway.route_timeout_problem(broken)


def test_the_timeout_check_reads_the_overlays_settings(
    rendered: dict[str, Manifests],
) -> None:
    changed = copy.deepcopy(rendered["kind"])
    changed.one("ConfigMap", "api-config")["data"] |= {"API_CHECK_TIMEOUT": "60"}
    assert gateway.api_time_after_the_last_byte(changed) == 105
    assert gateway.route_timeout_problem(changed)


def test_the_defaults_it_reads_are_those_of_the_apis_code() -> None:
    assert gateway.api_defaults() == {
        "API_SUBMISSION_WAIT": 10,
        "API_REDIS_POOL_TIMEOUT": 5,
        "API_CHECK_TIMEOUT": 10,
    }
    assert gateway.job_store_response_timeout() == 30


# The proxies (C131).


def _proxy(overlay: Manifests) -> dict[str, Any]:
    return overlay.one("EnvoyProxy", "avikala")["spec"]["provider"]["kubernetes"]


def test_the_proxies_are_as_many_as_the_overlay_says(overlay: Manifests) -> None:
    # Each counts on its own (C134), so no autoscaler may add one.
    assert "envoyHpa" not in _proxy(overlay)


def test_the_gateway_names_its_proxies_settings(overlay: Manifests) -> None:
    spec = overlay.one("Gateway", "avikala")["spec"]
    assert spec["infrastructure"]["parametersRef"] == {
        "group": "gateway.envoyproxy.io",
        "kind": "EnvoyProxy",
        "name": "avikala",
    }


@pytest.mark.parametrize(
    ("name", "replicas", "service"),
    [("kind", 1, "ClusterIP"), ("production", 2, "LoadBalancer")],
)
def test_the_proxies_have_the_overlays_replicas_and_service(
    rendered: dict[str, Manifests], name: str, replicas: int, service: str
) -> None:
    proxy = _proxy(rendered[name])
    assert proxy["envoyDeployment"]["replicas"] == replicas
    assert proxy["envoyService"]["type"] == service


def test_the_proxies_run_the_pinned_image_on_the_cpu_pool(
    overlay: Manifests,
) -> None:
    deployment = _proxy(overlay)["envoyDeployment"]
    assert deployment["pod"]["nodeSelector"] == {"avikala.dev/pool": "cpu"}
    assert deployment["container"]["image"] == (
        "docker.io/envoyproxy/envoy:distroless-v1.40.2@sha256:"
        "09ca6f2140a61ad8df11779a4a30d52b48433d444466328494f9188c9c35eded"
    )


def test_the_proxies_containers_have_a_read_only_root(overlay: Manifests) -> None:
    # The rest of C104 is what Envoy Gateway sets by default, which the tests on
    # kind read from the running pods.
    deployment = _proxy(overlay)["envoyDeployment"]
    assert deployment["container"]["securityContext"] == {
        "readOnlyRootFilesystem": True
    }


def test_every_image_of_the_gateway_is_pinned(overlay: Manifests) -> None:
    assert gateway.images(overlay)
    assert [
        problem
        for image in gateway.images(overlay)
        if (problem := manifests.image_problem({"image": image}))
    ] == []


# API keys (C133).

_API_KEY_AUTH = {
    "credentialRefs": [{"group": "", "kind": "Secret", "name": "gateway-api-keys"}],
    "extractFrom": [{"headers": ["Authorization"]}],
    "forwardClientIDHeader": "x-avikala-client",
    "sanitize": True,
}
_TO_THE_GATEWAY = {
    "group": "gateway.networking.k8s.io",
    "kind": "Gateway",
    "name": "avikala",
}
_TO_THE_ROUTE = {
    "group": "gateway.networking.k8s.io",
    "kind": "HTTPRoute",
    "name": "api",
}


def test_every_route_on_the_gateway_needs_a_key(overlay: Manifests) -> None:
    [policy] = _of_kind(overlay, "SecurityPolicy")
    assert policy["spec"]["targetRefs"] == [_TO_THE_GATEWAY]
    # Envoy strips "Bearer " from the Authorization header, takes the key out of
    # the request and sends the client's ID on in its place (C133).
    assert policy["spec"]["apiKeyAuth"] == _API_KEY_AUTH
    assert set(policy["spec"]) == {"targetRefs", "apiKeyAuth"}
    assert gateway.key_problems(overlay) == []


def _policy(objects: Manifests) -> dict[str, Any]:
    return objects.one("SecurityPolicy", "avikala")


def _without_the_policy(objects: Manifests) -> None:
    objects.objects.remove(_policy(objects))


def _policy_targets(**target: object) -> Callable[[Manifests], None]:
    def change(objects: Manifests) -> None:
        spec = _policy(objects)["spec"]
        del spec["targetRefs"]
        spec.update(target)

    return change


def _policy_without_api_key_auth(objects: Manifests) -> None:
    del _policy(objects)["spec"]["apiKeyAuth"]


def _route_parents(*parents: dict[str, str]) -> Callable[[Manifests], None]:
    def change(objects: Manifests) -> None:
        objects.one("HTTPRoute", "api")["spec"]["parentRefs"] = list(parents)

    return change


def _moved(kind: str, name: str) -> Callable[[Manifests], None]:
    def change(objects: Manifests) -> None:
        objects.one(kind, name)["metadata"]["namespace"] = "other"

    return change


def _second_policy(spec: dict[str, object]) -> Callable[[Manifests], None]:
    def change(objects: Manifests) -> None:
        objects.objects.append(
            {
                "apiVersion": "gateway.envoyproxy.io/v1alpha1",
                "kind": "SecurityPolicy",
                "metadata": {"name": "second", "namespace": "avikala"},
                "spec": copy.deepcopy(spec),
            }
        )

    return change


_CORS = {"cors": {"allowOrigins": ["*"]}}
_SELECTOR = {"matchLabels": {"app": "api"}}
# What a second policy may be attached to, each of which would have it replace
# the Gateway's there.
_ELSEWHERE: dict[str, dict[str, object]] = {
    "a-route": {"targetRefs": [_TO_THE_ROUTE]},
    "a-rule": {"targetRefs": [_TO_THE_ROUTE | {"sectionName": "jobs"}]},
    "a-listener": {"targetRefs": [_TO_THE_GATEWAY | {"sectionName": "https"}]},
    "a-route-by-selector": {
        "targetSelectors": [
            {"group": _TO_THE_ROUTE["group"], "kind": "HTTPRoute"} | _SELECTOR
        ]
    },
    "a-rule-by-selector": {
        "targetSelectors": [
            {
                "group": _TO_THE_ROUTE["group"],
                "kind": "HTTPRoute",
                "sectionName": "jobs",
            }
            | _SELECTOR
        ]
    },
    "a-listener-by-selector": {
        "targetSelectors": [
            {
                "group": _TO_THE_GATEWAY["group"],
                "kind": "Gateway",
                "sectionName": "https",
            }
            | _SELECTOR
        ]
    },
    "a-route-by-targetref": {"targetRef": _TO_THE_ROUTE},
    "the-gateway-itself": {"targetRefs": [_TO_THE_GATEWAY]},
}
_OTHER_KEYS = {
    "another-secret": {"credentialRefs": [{"name": "other-keys"}]},
    "another-header": {"extractFrom": [{"headers": ["x-api-key"]}]},
    "a-query-parameter": {"extractFrom": [{"params": ["api_key"]}]},
    "no-sanitize": {"sanitize": False},
    "another-client-header": {"forwardClientIDHeader": "x-client"},
}
# Each case of the check's failing, with a word its message must have.
_DIRECT: dict[str, tuple[Callable[[Manifests], None], str]] = {
    "no-policy": (_without_the_policy, "attached to the Gateway"),
    "the-policy-on-a-route": (
        _policy_targets(targetRefs=[_TO_THE_ROUTE]),
        "attached to the Gateway",
    ),
    "the-policy-on-another-gateway": (
        _policy_targets(targetRefs=[_TO_THE_GATEWAY | {"name": "other"}]),
        "attached to the Gateway",
    ),
    "the-policy-on-one-listener": (
        _policy_targets(targetRefs=[_TO_THE_GATEWAY | {"sectionName": "https"}]),
        "attached to the Gateway",
    ),
    "the-policy-by-selector": (
        _policy_targets(
            targetSelectors=[
                {"group": _TO_THE_GATEWAY["group"], "kind": "Gateway"} | _SELECTOR
            ]
        ),
        "attached to the Gateway",
    ),
    "the-policy-without-keys": (
        _policy_without_api_key_auth,
        "attached to the Gateway",
    ),
    "the-policy-in-another-namespace": (
        _moved("SecurityPolicy", "avikala"),
        "attached to the Gateway",
    ),
    # Its parent, named with no namespace, is a Gateway of its own namespace.
    "a-route-of-another-namespace": (_moved("HTTPRoute", "api"), "HTTPRoute/api"),
    "a-route-on-another-gateway": (_route_parents({"name": "other"}), "HTTPRoute/api"),
    "a-route-on-two-gateways": (
        _route_parents({"name": "avikala"}, {"name": "other"}),
        "HTTPRoute/api",
    ),
    "a-route-on-a-gateway-of-that-name-elsewhere": (
        _route_parents({"name": "avikala", "namespace": "other"}),
        "HTTPRoute/api",
    ),
    "a-route-on-a-listener-set": (
        _route_parents({"name": "avikala", "kind": "ListenerSet"}),
        "HTTPRoute/api",
    ),
}
_FAILING = (
    _DIRECT
    | {
        f"a-second-policy-on-{where}": (
            _second_policy(target | _CORS),
            "SecurityPolicy/second",
        )
        for where, target in _ELSEWHERE.items()
    }
    | {
        f"a-second-policy-with-{what}": (
            _second_policy(
                {"targetRefs": [_TO_THE_ROUTE], "apiKeyAuth": _API_KEY_AUTH | change}
            ),
            "SecurityPolicy/second",
        )
        for what, change in _OTHER_KEYS.items()
    }
)


@pytest.mark.parametrize("case", list(_FAILING))
def test_the_key_check_fails_what_would_serve_a_route_without_a_key(
    rendered: dict[str, Manifests], case: str
) -> None:
    change, said = _FAILING[case]
    broken = copy.deepcopy(rendered["kind"])
    change(broken)
    problems = gateway.key_problems(broken)
    assert any(said in problem for problem in problems), problems


@pytest.mark.parametrize("where", list(_ELSEWHERE))
def test_a_second_policy_with_the_same_keys_passes_the_check(
    rendered: dict[str, Manifests], where: str
) -> None:
    changed = copy.deepcopy(rendered["kind"])
    spec = _ELSEWHERE[where] | _CORS | {"apiKeyAuth": _API_KEY_AUTH}
    _second_policy(spec)(changed)
    assert gateway.key_problems(changed) == []


def test_production_publishes_the_gateway_only_with_a_key_on_every_route(
    rendered: dict[str, Manifests],
) -> None:
    production = rendered["production"]
    assert _proxy(production)["envoyService"]["type"] == "LoadBalancer"
    assert gateway.key_problems(production) == []


def test_the_policy_is_applied_before_any_route(overlay: Manifests) -> None:
    # So that a new cluster's gateway never has a route without it.
    kinds = [o["kind"] for o in overlay.objects]
    assert kinds.index("SecurityPolicy") < kinds.index("HTTPRoute")


def test_kind_makes_a_key_for_each_test_client(
    rendered: dict[str, Manifests],
) -> None:
    secret = rendered["kind"].one("Secret", "gateway-api-keys")
    # Named by the SecurityPolicy, so without the hash of a generator.
    assert secret["metadata"]["name"] == "gateway-api-keys"
    assert secret["type"] == "Opaque"
    assert set(secret["data"]) == {"contract", "mcp", "limit-test"}


def test_production_names_the_keys_and_makes_none(
    rendered: dict[str, Manifests],
) -> None:
    assert rendered["production"].find("Secret", "gateway-api-keys") == []


# What the keys' Secret may hold (C133).

_KEYS_POLICY = "avikala-gateway-api-keys"


def test_the_keys_secret_is_held_to_values_the_gateway_can_read(
    overlay: Manifests,
) -> None:
    policy = overlay.one("ValidatingAdmissionPolicy", _KEYS_POLICY)["spec"]
    assert policy["failurePolicy"] == "Fail"
    # The Secret that the SecurityPolicy reads the keys from, and no other.
    [ref] = _policy(overlay)["spec"]["apiKeyAuth"]["credentialRefs"]
    assert ref["name"] == api_keys.SECRET
    assert policy["matchConstraints"] == {
        "resourceRules": [
            {
                "apiGroups": [""],
                "apiVersions": ["v1"],
                "operations": ["CREATE", "UPDATE"],
                "resources": ["secrets"],
                "resourceNames": [api_keys.SECRET],
            }
        ]
    }
    binding = overlay.one("ValidatingAdmissionPolicyBinding", _KEYS_POLICY)["spec"]
    assert binding == {
        "policyName": _KEYS_POLICY,
        "validationActions": ["Deny"],
        "matchResources": {
            "namespaceSelector": {
                "matchLabels": {
                    "kubernetes.io/metadata.name": _policy(overlay)["metadata"][
                        "namespace"
                    ]
                }
            }
        },
    }


def _value_pattern(objects: Manifests) -> re.Pattern[str]:
    """The pattern that the policy holds each value to, read from its CEL."""
    spec = objects.one("ValidatingAdmissionPolicy", _KEYS_POLICY)["spec"]
    [variable] = spec["variables"]
    # An empty value matches the pattern, so its size is checked beside it.
    assert "size(dyn(object.data[client])) == 0" in variable["expression"]
    [pattern] = re.findall(r"matches\('([^']*)'\)", variable["expression"])
    return re.compile(pattern)


def test_the_policys_pattern_takes_the_base64_of_ascii_alone(
    rendered: dict[str, Manifests],
) -> None:
    # At admission, a Secret's value is its base64 text.
    pattern = _value_pattern(rendered["kind"])
    given = random.Random(0)  # noqa: S311 - test values, not keys
    values = [bytes([a]) for a in range(256)]
    values += [bytes([a, b]) for a in range(256) for b in range(256)]
    for length in range(3, 61):
        for _ in range(200):
            ascii_ = bytes(given.randrange(128) for _ in range(length))
            at = given.randrange(length)
            high = bytes([given.randrange(128, 256)])
            values += [ascii_, ascii_[:at] + high + ascii_[at + 1 :]]
    values += [api_keys.new_key().encode() for _ in range(1000)]
    wrong = [
        value
        for value in values
        if bool(pattern.fullmatch(base64.b64encode(value).decode())) != value.isascii()
    ]
    assert wrong == []


# Rate limits (C134).


def _rule(requests: int, *, header: dict[str, str] | None = None, post: bool = False):
    """A rule of one bucket, or one for each client, of ``requests`` a minute."""
    header = header or {"name": "x-avikala-client", "type": "Distinct"}
    selector: dict[str, Any] = {"headers": [header]}
    if post:
        selector["methods"] = [{"value": "POST"}]
    return {
        "clientSelectors": [selector],
        "limit": {"requests": requests, "unit": "Minute"},
    }


_LIMIT_TEST = {"name": "x-avikala-client", "type": "Exact", "value": "limit-test"}
_RULES = {
    "production": [_rule(600), _rule(60, post=True)],
    # So that the contract suite can run several times within a minute, and the
    # client `limit-test` can pass a limit in seconds.
    "kind": [_rule(600), _rule(600, post=True), _rule(5, header=_LIMIT_TEST)],
}


def _limits(objects: Manifests) -> dict[str, Any]:
    return objects.one("BackendTrafficPolicy", "avikala")


@pytest.mark.parametrize("name", OVERLAYS)
def test_the_route_has_the_overlays_limits(
    rendered: dict[str, Manifests], name: str
) -> None:
    [policy] = _of_kind(rendered[name], "BackendTrafficPolicy")
    assert policy["spec"] == {
        "targetRefs": [_TO_THE_ROUTE],
        "rateLimit": {"local": {"rules": _RULES[name]}},
    }
    assert gateway.limit_problems(rendered[name]) == []


def test_the_limits_are_applied_before_any_route(overlay: Manifests) -> None:
    kinds = [o["kind"] for o in overlay.objects]
    assert kinds.index("BackendTrafficPolicy") < kinds.index("HTTPRoute")


def _without_the_limits(objects: Manifests) -> None:
    objects.objects.remove(_limits(objects))


def _limits_target(**target: object) -> Callable[[Manifests], None]:
    def change(objects: Manifests) -> None:
        spec = _limits(objects)["spec"]
        del spec["targetRefs"]
        spec.update(target)

    return change


def _limit_rules(*rules: dict[str, Any]) -> Callable[[Manifests], None]:
    def change(objects: Manifests) -> None:
        _limits(objects)["spec"]["rateLimit"]["local"]["rules"] = list(rules)

    return change


def _second_route(objects: Manifests) -> None:
    route = copy.deepcopy(objects.one("HTTPRoute", "api"))
    route["metadata"]["name"] = "another"
    objects.objects.append(route)


def _second_limits(spec: dict[str, object]) -> Callable[[Manifests], None]:
    def change(objects: Manifests) -> None:
        objects.objects.append(
            {
                "apiVersion": "gateway.envoyproxy.io/v1alpha1",
                "kind": "BackendTrafficPolicy",
                "metadata": {"name": "second", "namespace": "avikala"},
                "spec": copy.deepcopy(spec),
            }
        )

    return change


_FOR_ALL: dict[str, Any] = {"limit": {"requests": 600, "unit": "Minute"}}


def _selecting(*selectors: dict[str, Any]) -> dict[str, Any]:
    return {"clientSelectors": list(selectors)} | _FOR_ALL


_EACH: dict[str, Any] = {"headers": [{"name": "x-avikala-client", "type": "Distinct"}]}
_POST: dict[str, Any] = {"methods": [{"value": "POST"}]}
_PUT: dict[str, Any] = {"methods": [{"value": "PUT"}]}
_BY_METHOD: dict[str, Any] = {
    "clientSelectors": [{"methods": [{"value": "POST"}]}],
    "limit": {"requests": 60, "unit": "Minute"},
}
_TIMEOUT_ONLY: dict[str, object] = {"timeout": {"http": {"requestTimeout": "5s"}}}
_FAILING_LIMITS: dict[str, tuple[Callable[[Manifests], None], str]] = {
    "no-policy": (_without_the_limits, "HTTPRoute/api"),
    "on-another-route": (
        _limits_target(targetRefs=[_TO_THE_ROUTE | {"name": "other"}]),
        "HTTPRoute/api",
    ),
    "on-one-rule": (
        _limits_target(targetRefs=[_TO_THE_ROUTE | {"sectionName": "jobs"}]),
        "HTTPRoute/api",
    ),
    "by-selector": (
        _limits_target(
            targetSelectors=[
                {"group": _TO_THE_ROUTE["group"], "kind": "HTTPRoute"} | _SELECTOR
            ]
        ),
        "HTTPRoute/api",
    ),
    "in-another-namespace": (
        _moved("BackendTrafficPolicy", "avikala"),
        "HTTPRoute/api",
    ),
    "a-route-without-limits": (_second_route, "HTTPRoute/another"),
    "no-rules": (_limit_rules(), "HTTPRoute/api"),
    "no-rule-for-each-client": (
        _limit_rules(_rule(5, header=_LIMIT_TEST)),
        "for each client",
    ),
    "by-a-header-a-client-sets": (
        _limit_rules(_rule(600, header={"name": "x-client", "type": "Distinct"})),
        "x-client",
    ),
    "one-bucket-for-all": (_limit_rules(_rule(600), _FOR_ALL), "for each client"),
    "one-bucket-by-method": (_limit_rules(_rule(600), _BY_METHOD), "for each client"),
    "a-limit-of-none": (_limit_rules(_rule(600), _rule(0, post=True)), "at least 1"),
    "two-methods-in-a-selector": (
        _limit_rules(
            _rule(600),
            _selecting(
                _EACH | {"methods": [{"value": "POST"}, {"value": "PUT"}]},
            ),
        ),
        "more than one method",
    ),
    "a-method-in-each-of-two-selectors": (
        _limit_rules(_rule(600), _selecting(_EACH | _POST, _PUT)),
        "more than one method",
    ),
    "a-regular-expression-for-a-path": (
        _limit_rules(
            _rule(600),
            _selecting(_EACH, {"path": {"type": "RegularExpression", "value": ""}}),
        ),
        "regular expression",
    ),
    "not-enforced": (
        _limit_rules(_rule(600) | {"shadowMode": True}),
        "shadow",
    ),
    "a-second-policy-on-a-rule": (
        _second_limits(
            {"targetRefs": [_TO_THE_ROUTE | {"sectionName": "jobs"}]} | _TIMEOUT_ONLY
        ),
        "BackendTrafficPolicy/second",
    ),
    "a-second-policy-on-the-route": (
        _second_limits({"targetRefs": [_TO_THE_ROUTE]} | _TIMEOUT_ONLY),
        "BackendTrafficPolicy/second",
    ),
}


@pytest.mark.parametrize("case", list(_FAILING_LIMITS))
def test_the_limit_check_fails_what_would_leave_a_route_unlimited(
    rendered: dict[str, Manifests], case: str
) -> None:
    change, said = _FAILING_LIMITS[case]
    broken = copy.deepcopy(rendered["kind"])
    change(broken)
    problems = gateway.limit_problems(broken)
    assert any(said in problem for problem in problems), problems


# Limits on clients (C136).


def _client_policy(objects: Manifests) -> dict[str, Any]:
    return objects.one("ClientTrafficPolicy", "avikala")


@pytest.mark.parametrize(("name", "connections"), [("kind", 64), ("production", 1024)])
def test_the_listener_has_the_overlays_limits_on_clients(
    rendered: dict[str, Manifests], name: str, connections: int
) -> None:
    spec = _client_policy(rendered[name])["spec"]
    assert spec["connection"] == {"connectionLimit": {"value": connections}}
    assert spec["timeout"] == {
        "http": {"requestReceivedTimeout": "75s", "idleTimeout": "60s"},
        "tcp": {"tlsHandshakeTimeout": "10s"},
    }
    assert gateway.client_limit_problems(rendered[name]) == []


def test_a_request_has_longer_to_arrive_than_the_api_gives_it() -> None:
    # 10 s for a turn and 60 s for the body, under the gateway's 75 s.
    assert gateway.api_defaults()["API_SUBMISSION_WAIT"] == 10
    assert gateway.api_body_timeout_default() == 60


def _client_time(
    section: str, name: str, value: str | None
) -> Callable[[Manifests], None]:
    def change(objects: Manifests) -> None:
        timeouts = _client_policy(objects)["spec"]["timeout"][section]
        if value is None:
            del timeouts[name]
        else:
            timeouts[name] = value

    return change


def test_the_mcp_tools_polls_are_closer_than_an_idle_connection_lasts() -> None:
    assert gateway.longest_poll_pause() == 10


def _no_connection_limit(objects: Manifests) -> None:
    del _client_policy(objects)["spec"]["connection"]


def _body_timeout(objects: Manifests) -> None:
    objects.one("ConfigMap", "api-config")["data"]["API_BODY_TIMEOUT"] = "70"


def _second_client_policy(objects: Manifests) -> None:
    objects.objects.append(
        {
            "apiVersion": "gateway.envoyproxy.io/v1alpha1",
            "kind": "ClientTrafficPolicy",
            "metadata": {"name": "second", "namespace": "avikala"},
            "spec": {"targetRefs": [_TO_THE_GATEWAY | {"sectionName": "https"}]},
        }
    )


_FAILING_CLIENTS: dict[str, tuple[Callable[[Manifests], None], str]] = {
    "no-time-limit": (
        _client_time("http", "requestReceivedTimeout", None),
        "requestReceivedTimeout",
    ),
    # Envoy takes 0 as no limit.
    "a-time-limit-of-none": (
        _client_time("http", "requestReceivedTimeout", "0s"),
        "requestReceivedTimeout",
    ),
    "a-time-limit-under-the-apis": (
        _client_time("http", "requestReceivedTimeout", "70s"),
        "requestReceivedTimeout",
    ),
    "the-api-given-longer": (_body_timeout, "requestReceivedTimeout"),
    "no-idle-timeout": (_client_time("http", "idleTimeout", None), "idleTimeout"),
    "an-idle-timeout-under-a-polls-pause": (
        _client_time("http", "idleTimeout", "10s"),
        "idleTimeout",
    ),
    "no-handshake-timeout": (
        _client_time("tcp", "tlsHandshakeTimeout", None),
        "tlsHandshakeTimeout",
    ),
    "a-handshake-timeout-of-none": (
        _client_time("tcp", "tlsHandshakeTimeout", "0s"),
        "tlsHandshakeTimeout",
    ),
    "no-connection-limit": (_no_connection_limit, "connectionLimit"),
    "a-policy-on-the-listener": (_second_client_policy, "ClientTrafficPolicy/second"),
}


@pytest.mark.parametrize("case", list(_FAILING_CLIENTS))
def test_the_client_limit_check_fails_what_would_lose_a_limit(
    rendered: dict[str, Manifests], case: str
) -> None:
    change, said = _FAILING_CLIENTS[case]
    broken = copy.deepcopy(rendered["kind"])
    change(broken)
    problems = gateway.client_limit_problems(broken)
    assert any(said in problem for problem in problems), problems


# What a BackendTrafficPolicy may say of limits (C134).

_LIMITS_POLICY = "avikala-gateway-rate-limits"


def test_the_limits_are_held_to_values_the_proxy_takes(overlay: Manifests) -> None:
    policy = overlay.one("ValidatingAdmissionPolicy", _LIMITS_POLICY)["spec"]
    assert policy["failurePolicy"] == "Fail"
    # Every BackendTrafficPolicy of the namespace: each can reach the proxy's
    # route configuration.
    assert policy["matchConstraints"] == {
        "resourceRules": [
            {
                "apiGroups": ["gateway.envoyproxy.io"],
                "apiVersions": ["v1alpha1"],
                "operations": ["CREATE", "UPDATE"],
                "resources": ["backendtrafficpolicies"],
            }
        ]
    }
    binding = overlay.one("ValidatingAdmissionPolicyBinding", _LIMITS_POLICY)["spec"]
    assert binding == {
        "policyName": _LIMITS_POLICY,
        "validationActions": ["Deny"],
        "matchResources": {
            "namespaceSelector": {
                "matchLabels": {
                    "kubernetes.io/metadata.name": _limits(overlay)["metadata"][
                        "namespace"
                    ]
                }
            }
        },
    }
    # What each refuses is tried on kind, where the API server judges it.
    assert [v["message"] for v in policy["validations"]] == [
        "every limit must be at least 1 request",
        "a rule may name one method",
        "a selector may use no regular expression",
        "a header's name must be an HTTP token",
    ]


# The access log (C133).

# Envoy Gateway v1.10.1's own JSON fields (internal/xds/translator/accesslog.go),
# but for the path, which its default writes with the query, where a key sent by
# mistake would be.
_ACCESS_LOG = {
    "start_time": "%START_TIME%",
    "method": "%REQ(:METHOD)%",
    "x-envoy-origin-path": "%PATH(NQ)%",
    "protocol": "%PROTOCOL%",
    "response_code": "%RESPONSE_CODE%",
    "response_flags": "%RESPONSE_FLAGS%",
    "response_code_details": "%RESPONSE_CODE_DETAILS%",
    "connection_termination_details": "%CONNECTION_TERMINATION_DETAILS%",
    "upstream_transport_failure_reason": "%UPSTREAM_TRANSPORT_FAILURE_REASON%",
    "bytes_received": "%BYTES_RECEIVED%",
    "bytes_sent": "%BYTES_SENT%",
    "duration": "%DURATION%",
    "x-envoy-upstream-service-time": "%RESP(X-ENVOY-UPSTREAM-SERVICE-TIME)%",
    "x-forwarded-for": "%REQ(X-FORWARDED-FOR)%",
    "user-agent": "%REQ(USER-AGENT)%",
    "x-request-id": "%REQ(X-REQUEST-ID)%",
    ":authority": "%REQ(:AUTHORITY)%",
    "upstream_host": "%UPSTREAM_HOST%",
    "upstream_cluster": "%UPSTREAM_CLUSTER%",
    "upstream_local_address": "%UPSTREAM_LOCAL_ADDRESS%",
    "downstream_local_address": "%DOWNSTREAM_LOCAL_ADDRESS%",
    "downstream_remote_address": "%DOWNSTREAM_REMOTE_ADDRESS%",
    "requested_server_name": "%REQUESTED_SERVER_NAME%",
    "route_name": "%ROUTE_NAME%",
}


def test_the_access_log_is_the_default_without_the_query(
    overlay: Manifests,
) -> None:
    telemetry = overlay.one("EnvoyProxy", "avikala")["spec"]["telemetry"]
    [setting] = telemetry["accessLog"]["settings"]
    assert setting == {
        "format": {"type": "JSON", "json": _ACCESS_LOG},
        "sinks": [{"type": "File", "file": {"path": "/dev/stdout"}}],
    }


# Envoy Gateway's install on kind.


@pytest.fixture(scope="module")
def installed() -> Manifests:
    require_kubectl()
    tools.fetch(
        pins.ENVOY_GATEWAY.url,
        pins.ENVOY_GATEWAY.sha256,
        PLATFORM / pins.ENVOY_GATEWAY.path,
    )
    return manifests.render(PLATFORM / "envoy-gateway")


def _config(installed: Manifests) -> dict[str, Any]:
    text = installed.one("ConfigMap", "envoy-gateway-config")["data"]
    return yaml.safe_load(text["envoy-gateway.yaml"])


def test_every_image_of_the_install_is_pinned(installed: Manifests) -> None:
    images = gateway.images(installed)
    # The controller, its certificate job and the proxies' shutdown manager.
    assert len(images) == 3
    assert set(images) == {
        "envoyproxy/gateway:v1.10.1@sha256:"
        "2a44052a88f02ae07e693543b19f88a8b800e6487433b9ec63d3eefff05cf9fd"
    }


def test_the_installs_configuration_names_no_rate_limit_image(
    installed: Manifests,
) -> None:
    config = _config(installed)
    assert "rateLimitDeployment" not in config["provider"]["kubernetes"]
    text = yaml.safe_dump(installed.objects)
    assert "envoyproxy/ratelimit" not in text
    # What else the publisher sets is kept.
    assert config["gateway"]["controllerName"] == (
        "gateway.envoyproxy.io/gatewayclass-controller"
    )


def test_notice_names_both_images_by_digest(
    installed: Manifests, rendered: dict[str, Manifests]
) -> None:
    notice = (ROOT / "NOTICE").read_text(encoding="utf-8")
    images = set(gateway.images(installed)) | set(gateway.images(rendered["kind"]))
    assert len(images) == 2
    for image in images:
        name, _, digest = image.partition("@")
        assert digest in notice, image
        assert name.removeprefix("docker.io/").partition(":")[0] in notice, image


def test_the_install_manifest_is_pinned_by_version_and_checksum() -> None:
    assert pins.ENVOY_GATEWAY.url.endswith("/v1.10.1/install.yaml")
    assert re.fullmatch("[0-9a-f]{64}", pins.ENVOY_GATEWAY.sha256)
    assert pins.ENVOY_GATEWAY.sha256.startswith("fee298f4")
    assert pins.ENVOY_GATEWAY in pins.MANIFESTS


# CI: the gateway's tests on kind run in a job of their own, beside `kubernetes`,
# which ran past milestone 12's 25 minutes with them ("What it costs").


def _jobs() -> dict[str, Any]:
    text = (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")
    return yaml.safe_load(text)["jobs"]


def _selections() -> dict[str, str]:
    """What ``-k`` each run of ``just kind-test`` in CI is given, by its job, or
    by its job and shard."""
    found: dict[str, str] = {}
    for name, job in _jobs().items():
        if "just kind-test" not in [step.get("run") for step in job["steps"]]:
            continue
        given = job["env"]["PYTEST_ADDOPTS"].partition(" -k ")[2]
        if shards := job.get("strategy", {}).get("matrix", {}).get("include"):
            assert given == '"${{ matrix.select }}"', name
            found |= {f"{name} ({s['shard']})": s["select"] for s in shards}
        else:
            found[name] = given
    return found


def test_each_kind_job_runs_its_own_tests() -> None:
    assert _selections() == {
        "kubernetes (workloads)": (
            "not (test_kind_exit or test_kind_scaling or test_kind_monitoring"
            " or test_kind_mcp) and not test_kind_gateway"
        ),
        "kubernetes (scaling)": (
            "test_kind_exit or test_kind_scaling or test_kind_monitoring"
            " or test_kind_mcp"
        ),
        "kubernetes-gateway": "test_kind_gateway",
    }


def test_ci_ok_needs_every_kind_job() -> None:
    needed = set(_jobs()["ci-ok"]["needs"])
    assert {"kubernetes", "kubernetes-gateway", "kubernetes-measure"} <= needed


def test_a_jobs_selection_of_tests_does_not_reach_the_contract_suite(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The suite runs in a pytest of its own, which would read the job's
    ``PYTEST_ADDOPTS`` and, with its ``-k``, run none of its tests."""
    given: dict[str, str] = {}

    def run(command: list[str], **options: Any) -> subprocess.CompletedProcess[str]:
        given.update(options["env"])
        return subprocess.CompletedProcess(command, 0, "", "")

    monkeypatch.setenv("PYTEST_ADDOPTS", "-k test_kind_gateway")
    monkeypatch.setattr(subprocess, "run", run)
    run_contract_suite("http://target.invalid", {"SSL_CERT_FILE": "ca.crt"})
    assert "PYTEST_ADDOPTS" not in given
    assert given["SSL_CERT_FILE"] == "ca.crt"


def test_the_contract_suite_gets_the_key_from_the_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    key = api_keys.new_key()
    given: list[str] = []
    environment: dict[str, str] = {}

    def run(
        command: list[str], *, env: dict[str, str], timeout: float, **_: object
    ) -> subprocess.CompletedProcess[str]:
        given.extend(command)
        environment.update(env)
        raise subprocess.TimeoutExpired(command, timeout)

    monkeypatch.setenv("AVIKALA_CONTRACT_HEADERS", "Modal-Key: of-this-shell")
    monkeypatch.setattr(subprocess, "run", run)
    with pytest.raises(subprocess.TimeoutExpired) as raised:
        run_contract_suite("http://target.invalid", key=key)
    assert environment["AVIKALA_CONTRACT_HEADERS"] == f"Authorization: Bearer {key}"
    # On no command line, so in no process list, and not in the message of a
    # time-out, which holds the command.
    assert not any(key in argument for argument in given)
    assert key not in str(raised.value)


@pytest.mark.parametrize(
    ("required", "outcome"),
    [("1", pytest.fail.Exception), ("", pytest.skip.Exception)],
    ids=["required", "not-required"],
)
def test_without_kubectl_a_render_test_fails_where_it_is_required(
    monkeypatch: pytest.MonkeyPatch, required: str, outcome: type[BaseException]
) -> None:
    monkeypatch.setattr(tools, "find_kubectl", lambda: None)
    monkeypatch.setenv("AVIKALA_REQUIRE_KUBECTL", required)
    with pytest.raises(outcome):
        require_kubectl()
