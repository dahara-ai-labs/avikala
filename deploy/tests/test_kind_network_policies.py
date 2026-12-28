"""The network policies on kind, as kindnet enforces them (task 9.7 of
``plans/milestone-09-kubernetes.md``, and task 12.5 of
``plans/milestone-12-gateway.md``, which narrows the API's ingress to the
gateway's proxies). Run with ``just kind-test``, after ``just kind-up``, ``just
kind-secrets`` and ``just kind-deploy``.

Each connection is a new one, from a pod to another's address: one made before a
policy is applied would survive it. A refused one is dropped, so it times out,
where one to a port that nothing listens on is answered at once; the two are told
apart, and only the first counts as refused. The tests of the other modules run
with the policies in place too: they show that the allowed flows carry jobs, and
KEDA's operator reading the job store; the gateway's tests, the contract suite
among them, show that its proxies still reach the API. The last test makes the
policies as a cluster that ran an earlier version holds them and applies these
manifests over them.

A proxy's image has no shell to try a connection from, so a pod with the labels
Envoy Gateway gives its proxies, beside them, stands for one: what it reaches and
others do not is down to the labels and the namespace that the rule names.
"""

import json
import os
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass
from subprocess import CompletedProcess
from typing import cast

import pytest
import yaml

from avikala_kube import NAMESPACE, OVERLAYS, cluster, gateway, manifests, tools
from kind_jobs import api_client
from kind_support import (
    IN,
    apply,
    get,
    is_ready,
    kubectl,
    pod,
    pods,
    scale,
    wait_until,
)

pytestmark = pytest.mark.kubernetes

# A namespace of the tests', which no policy restricts.
OUTSIDE = "avikala-outside"
PROMETHEUS = "prometheus-avikala-0"
# A name every pod of the stack asks the cluster's DNS for.
NAME = f"valkey.{NAMESPACE}.svc.cluster.local"

# The pods that the tests make. Those that borrow a program's labels get its
# policies, and are never ready, so that no Service sends them anything.
_NEVER_READY = {"exec": {"command": ["false"]}, "periodSeconds": 60}
# A label of the tests' own, which opens every egress of the pod that has it, so
# that only the other end's ingress can refuse it.
_OPEN_EGRESS = {"avikala.dev/test-egress": "open"}
_OPEN_EGRESS_POLICY = "network-open-egress"
_STAND_INS: dict[str, tuple[str, dict[str, str]]] = {
    "unlabelled": (NAMESPACE, {}),
    "engine": (NAMESPACE, {"app.kubernetes.io/name": "engine"}),
    # A proxy's labels in the stack's own namespace.
    "borrowed": (NAMESPACE, gateway.PROXY_LABELS | _OPEN_EGRESS),
    "proxy": (gateway.NAMESPACE, gateway.PROXY_LABELS),
    "gateway-namespace": (gateway.NAMESPACE, {}),
    "other-proxy": (
        gateway.NAMESPACE,
        gateway.PROXY_LABELS | {"gateway.envoyproxy.io/owning-gateway-name": "another"},
    ),
    "outside": (OUTSIDE, {}),
    "borrowed-outside": (OUTSIDE, gateway.PROXY_LABELS),
    "monitoring": ("monitoring", {}),
    "keda": ("keda", {}),
    "keda-operator": ("keda", {"app": "keda-operator"}),
}

# Who reaches what, of the addresses below. Every other connection is refused.
# A program is not tried against its own pod. The API's port is the proxies'
# alone; the same pod without their labels, or elsewhere, reaches the server
# outside the stack and not the API.
_SERVERS = {"server", "server-80"}
REACHES: dict[str, set[str]] = {
    "unlabelled": set(),
    "engine": set(),
    "api": {"valkey"},
    "worker": {"valkey", "engine"},
    "valkey": set(),
    "proxy": {"api", *_SERVERS},
    "gateway-namespace": _SERVERS,
    "other-proxy": _SERVERS,
    # Its egress is open, as the servers show.
    "borrowed": _SERVERS,
    "borrowed-outside": _SERVERS,
    "outside": _SERVERS,
    "monitoring": _SERVERS,
    "prometheus": {"api-metrics", "worker", "engine", *_SERVERS},
    "keda": _SERVERS,
    "keda-operator": {"valkey", *_SERVERS},
}
_OWN = {"api": {"api", "api-metrics"}, "worker": {"worker"}, "valkey": {"valkey"}}


# The two policies that let every pod open the API's port, as the manifests had
# them up to v0.6.0.
_PORT_8080 = [{"port": 8080}]
# Their names: the manifests keep both, admitting nothing.
_EMPTIED = ("api-from-anyone", "to-the-api")
# The policy that no earlier version had.
_ADDED = "api-from-the-gateway"
# On the namespace once the upgrade test has made the policies again.
_REMADE = "avikala.dev/test-remade-policies"
_EARLIER: list[dict[str, object]] = [
    {
        "apiVersion": "networking.k8s.io/v1",
        "kind": "NetworkPolicy",
        "metadata": {"name": "api-from-anyone", "namespace": NAMESPACE},
        "spec": {
            "podSelector": {"matchLabels": {"app.kubernetes.io/name": "api"}},
            "policyTypes": ["Ingress"],
            "ingress": [{"ports": _PORT_8080}],
        },
    },
    {
        "apiVersion": "networking.k8s.io/v1",
        "kind": "NetworkPolicy",
        "metadata": {"name": "to-the-api", "namespace": NAMESPACE},
        "spec": {
            "podSelector": {},
            "policyTypes": ["Egress"],
            "egress": [
                {
                    "to": [
                        {
                            "podSelector": {
                                "matchLabels": {"app.kubernetes.io/name": "api"}
                            }
                        }
                    ],
                    "ports": _PORT_8080,
                }
            ],
        },
    },
]


def _stand_in(name: str) -> str:
    return f"network-{name}"


@pytest.fixture(scope="module", autouse=True)
def one_of_each(scaled_by_hand: None) -> None:
    for app in ("api", "engine", "worker"):
        scale(f"deployment/{app}", 1)


def _outside_server() -> dict[str, object]:
    """A pod that listens on a port the policies name, 6379, and on one they do
    not, 80, which its user may bind with this sysctl."""
    lowest = {"name": "net.ipv4.ip_unprivileged_port_start", "value": "0"}
    server = pod(
        "network-server", namespace=OUTSIDE, securityContext={"sysctls": [lowest]}
    )
    [sleeper] = server["spec"]["containers"]  # type: ignore[index]
    serve = ["valkey-server", "--protected-mode", "no", "--save", "", "--port"]
    server["spec"]["containers"] = [  # type: ignore[index]
        sleeper
        | {
            "name": f"port-{port}",
            "command": [*serve, str(port)],
            "readinessProbe": {"tcpSocket": {"port": port}},
        }
        for port in (6379, 80)
    ]
    return server


def _open_egress() -> dict[str, object]:
    anywhere: dict[str, object] = {}
    return {
        "apiVersion": "networking.k8s.io/v1",
        "kind": "NetworkPolicy",
        "metadata": {"name": _OPEN_EGRESS_POLICY, "namespace": NAMESPACE},
        "spec": {
            "podSelector": {"matchLabels": _OPEN_EGRESS},
            "policyTypes": ["Egress"],
            "egress": [anywhere],
        },
    }


@pytest.fixture(scope="module")
def addresses(one_of_each: None) -> Iterator[dict[str, str]]:
    """The address and port of what the stack serves, and of a server outside it,
    with the pods the tests make, which are deleted after."""
    served = {
        "api": ("api", 8080),
        "api-metrics": ("api", 8082),
        "worker": ("worker", 8081),
        "engine": ("engine", 8000),
        "valkey": ("valkey", 6379),
    }
    # Before the stand-ins, which share a program's labels.
    found = {}
    for name, (app, port) in served.items():
        [running] = pods(app)
        found[name] = f"{running['status']['podIP']}:{port}"

    kubectl("create", "namespace", OUTSIDE)
    try:
        apply(_outside_server())
        apply(_open_egress())
        for name, (namespace, labels) in _STAND_INS.items():
            made = pod(_stand_in(name), namespace=namespace, labels=labels)
            if labels:
                [container] = made["spec"]["containers"]  # type: ignore[index]
                container["readinessProbe"] = _NEVER_READY
            apply(made)
        for name, (namespace, _) in _STAND_INS.items():
            kubectl(
                "wait",
                f"pod/{_stand_in(name)}",
                f"--namespace={namespace}",
                "--for=jsonpath={.status.phase}=Running",
                "--timeout=180s",
            )
        kubectl(
            "wait",
            "pod/network-server",
            f"--namespace={OUTSIDE}",
            "--for=condition=Ready",
            "--timeout=180s",
        )
        outside = get("pod", "network-server", f"--namespace={OUTSIDE}")
        found["server"] = f"{outside['status']['podIP']}:6379"
        found["server-80"] = f"{outside['status']['podIP']}:80"
        yield found
    finally:
        kubectl(
            "delete", "networkpolicy", _OPEN_EGRESS_POLICY, IN, "--ignore-not-found"
        )
        for name, (namespace, _) in _STAND_INS.items():
            if namespace != OUTSIDE:
                kubectl(
                    "delete",
                    "pod",
                    _stand_in(name),
                    f"--namespace={namespace}",
                    "--ignore-not-found",
                )
        kubectl("delete", "namespace", OUTSIDE, "--ignore-not-found")


# How each kind of pod opens a connection to each "address:port" it is given,
# printing "open", "dropped" or "refused" for each, in their order.

# In the job store's image, which has bash: a dropped connection is still being
# tried when timeout ends it, with 124.
_BASH = """
for target in "$@"; do
  timeout 3 bash -c 'exec 3<>"/dev/tcp/${0%:*}/${0##*:}"' "$target" 2>/dev/null
  case $? in 0) echo open ;; 124) echo dropped ;; *) echo refused ;; esac
done
"""

_PYTHON = """
import socket, sys
for target in sys.argv[1:]:
    host, _, port = target.rpartition(":")
    try:
        socket.create_connection((host, int(port)), timeout=3).close()
        print("open")
    except TimeoutError:
        print("dropped")
    except ConnectionRefusedError:
        print("refused")
"""

# Prometheus's image has BusyBox's wget alone: it says "timed out" of what is
# dropped and "can't connect" of what is refused, and anything else it says
# comes from a server that it reached.
_WGET = """
for target in "$@"; do
  said=$(wget -T 3 -q -O /dev/null "http://$target/metrics" 2>&1)
  case $said in
    *"timed out"*) echo dropped ;;
    *"can't connect"*) echo refused ;;
    *) echo open ;;
  esac
done
"""


@dataclass(frozen=True)
class Source:
    """A pod, and how to run a program in it that opens connections."""

    name: str
    namespace: str
    command: tuple[str, ...]
    container: str | None = None

    def tries(self, targets: list[str]) -> list[str]:
        chosen = [] if self.container is None else ["--container", self.container]
        ran = kubectl(
            "exec",
            f"--namespace={self.namespace}",
            self.name,
            *chosen,
            "--",
            *self.command,
            *targets,
        )
        return ran.stdout.split()


def _bash(name: str, namespace: str) -> Source:
    return Source(name, namespace, ("bash", "-c", _BASH, "bash"))


def _deployed(app: str) -> str:
    """The name of the Deployment's pod, not of a stand-in with its label."""
    [running] = [p for p in pods(app) if "pod-template-hash" in p["metadata"]["labels"]]
    return running["metadata"]["name"]


def _python(app: str) -> Source:
    return Source(_deployed(app), NAMESPACE, ("python", "-c", _PYTHON))


SOURCES: Mapping[str, Callable[[], Source]] = {
    **{
        name: (lambda name=name, ns=namespace: _bash(_stand_in(name), ns))
        for name, (namespace, _) in _STAND_INS.items()
    },
    "api": lambda: _python("api"),
    "worker": lambda: _python("worker"),
    "valkey": lambda: _bash("valkey-0", NAMESPACE),
    "prometheus": lambda: Source(
        PROMETHEUS,
        "monitoring",
        ("sh", "-c", _WGET, "sh"),
        "prometheus",
    ),
}


@pytest.mark.parametrize("source", REACHES)
def test_a_pod_reaches_what_it_may_and_nothing_else(
    addresses: dict[str, str], source: str
) -> None:
    tried = [name for name in addresses if name not in _OWN.get(source, set())]
    answers = SOURCES[source]().tries([addresses[name] for name in tried])
    found = dict(zip(tried, answers, strict=True))
    print(source, found)
    assert found == {
        name: "open" if name in REACHES[source] else "dropped" for name in tried
    }


@pytest.mark.parametrize("source", ["unlabelled", "engine", "valkey"])
def test_a_pod_of_the_stack_asks_the_clusters_dns(
    addresses: dict[str, str], source: str
) -> None:
    found = SOURCES[source]()
    ran = kubectl("exec", IN, found.name, "--", "getent", "hosts", NAME, check=False)
    assert ran.returncode == 0, ran.stderr


def test_the_api_servers_proxy_is_restricted_too(addresses: dict[str, str]) -> None:
    """It connects from the control-plane node, which no rule of the engine's or
    the API's admits, so what it sends to a pod on another node is dropped. What
    it sends to Prometheus, which no policy restricts, is answered."""

    def through_the_proxy(
        namespace: str, name: str, port: int, path: str
    ) -> CompletedProcess[str]:
        return kubectl(
            "get",
            "--raw",
            f"/api/v1/namespaces/{namespace}/pods/{name}:{port}/proxy{path}",
            "--request-timeout=5s",
            check=False,
        )

    answered = through_the_proxy("monitoring", PROMETHEUS, 9090, "/-/healthy")
    assert answered.returncode == 0, answered.stderr
    for app, port, path in (("engine", 8000, "/metrics"), ("api", 8080, "/healthz")):
        dropped = through_the_proxy(NAMESPACE, _deployed(app), port, path)
        said = dropped.stderr.lower()
        print(app, said)
        assert dropped.returncode != 0, app
        assert "deadline" in said or "timeout" in said, app


def test_a_port_forward_reaches_the_api_and_its_pod_stays_ready(
    addresses: dict[str, str],
) -> None:
    """A port forward reaches a pod from inside it, and the kubelet's probes
    come from the pod's own node: no policy stops either."""
    with api_client() as client:
        assert client.get("/healthz").status_code == 200
        assert client.get("/readyz").status_code == 200
    [api] = [p for p in pods("api") if "pod-template-hash" in p["metadata"]["labels"]]
    assert is_ready(api)


def test_no_workload_is_older_than_a_policy() -> None:
    """Fails on a cluster that ran the stack before the policies were added: make
    it again, with ``just kind-down``. It cannot show the order on a fresh
    cluster, where all are made within about the one second that a creation time
    tells apart; ``test_the_policies_come_before_every_workload`` checks the
    order they are rendered in. Once the upgrade test has made the policies
    again on a cluster, their ages show nothing: the test is then skipped, or
    fails with ``AVIKALA_REQUIRE_FRESH_CLUSTER=1``, as in CI, where each job
    makes its cluster and this must have run on it."""
    if _REMADE in get("namespace", NAMESPACE)["metadata"].get("annotations", {}):
        remade = "the upgrade test has made the policies again, after the workloads"
        assert os.environ.get("AVIKALA_REQUIRE_FRESH_CLUSTER") != "1", remade
        pytest.skip(remade)

    def created(kind: str) -> list[str]:
        return [
            o["metadata"]["creationTimestamp"]
            for o in get(kind, IN)["items"]
            # The tests' own, made long after the workloads.
            if o["metadata"]["name"] != _OPEN_EGRESS_POLICY
        ]

    policies = created("networkpolicies")
    workloads = created("deployments,statefulsets")
    print(json.dumps({"policies": policies, "workloads": workloads}))
    assert policies
    assert workloads
    # Times of one format, so their order as text is their order in time.
    assert max(policies) <= min(workloads)


def _apply_objects(
    objects: list[dict[str, object]], *options: str, check: bool = True
) -> CompletedProcess[str]:
    documents = yaml.safe_dump_all(objects)
    return kubectl("apply", *options, "--filename=-", stdin=documents, check=check)


def _policies() -> list[dict[str, object]]:
    """The kind overlay's policies, as they render now."""
    rendered = manifests.render(OVERLAYS / "kind", str(tools.kubectl()))
    return [o for o in rendered.objects if o["kind"] == "NetworkPolicy"]


def _name(policy: Mapping[str, object]) -> str:
    return cast("Mapping[str, str]", policy["metadata"])["name"]


def _delete_the_policies() -> None:
    names = [_name(p) for p in _policies()]
    kubectl("delete", "networkpolicy", *names, IN, "--ignore-not-found")


def _make_it_the_earlier_version(how: str) -> None:
    """Every policy of the stack as a cluster deployed that way by an earlier
    version holds it, the two that opened the API among them. All are made anew,
    so that no other way of applying, and no case before this one, owns any of
    their fields."""
    rendered = _policies()
    assert {*_EMPTIED, _ADDED} <= {_name(p) for p in rendered}
    earlier = {_name(p): p for p in _EARLIER}
    policies = [earlier.get(_name(p), p) for p in rendered if _name(p) != _ADDED]
    _delete_the_policies()
    _apply_objects(policies, *([] if how == "client-side" else ["--server-side"]))


def _apply_server_side(*options: str) -> CompletedProcess[str]:
    """The overlay's policies alone, applied server-side."""
    return _apply_objects(_policies(), "--server-side", *options, check=False)


def _wait_to_reach_the_api(address: str, expected: dict[str, str]) -> None:
    def reached() -> bool | None:
        found = {name: SOURCES[name]().tries([address])[0] for name in expected}
        print(found)
        return True if found == expected else None

    wait_until(f"the API to be reached as {expected}", reached, 120)


@pytest.mark.parametrize(
    ("before", "after"),
    [
        ("client-side", "client-side"),
        ("client-side", "server-side"),
        ("server-side", "server-side"),
        ("server-side", "client-side"),
    ],
)
def test_applying_over_an_earlier_version_closes_the_api(
    addresses: dict[str, str], before: str, after: str
) -> None:
    """An operator upgrades by applying, which removes no object: the policies
    that opened the API are emptied by the ones of the same names. Client-side,
    as ``just kind-deploy`` applies the overlay, that needs nothing more;
    server-side over a cluster deployed client-side is refused until forced,
    for other policies beside those two."""
    opened = {"unlabelled": "open", "outside": "open", "proxy": "open"}
    kubectl("annotate", "namespace", NAMESPACE, f"{_REMADE}=true", "--overwrite")
    try:
        _make_it_the_earlier_version(before)
        _wait_to_reach_the_api(addresses["api"], opened)
        if after == "client-side":
            cluster.apply_overlay()
        else:
            applied = _apply_server_side()
            if before == "client-side":
                # Client-side apply owns the rules: said aloud, and still open.
                print(applied.stderr)
                assert applied.returncode != 0
                assert "conflict" in applied.stderr
                assert ".spec.ingress" in applied.stderr
                # One refusal for each object, the two emptied ones among them.
                refused = applied.stderr.count("Apply failed with")
                assert refused > len(_EMPTIED), applied.stderr
                _wait_to_reach_the_api(addresses["api"], opened)
                applied = _apply_server_side("--force-conflicts")
            assert applied.returncode == 0, applied.stderr
        _wait_to_reach_the_api(
            addresses["api"],
            {"unlabelled": "dropped", "outside": "dropped", "proxy": "open"},
        )
        for name, rules in zip(_EMPTIED, ("ingress", "egress"), strict=True):
            assert not get("networkpolicy", name, IN)["spec"].get(rules), name
    finally:
        # Whatever failed, the API is closed again for the tests that follow,
        # and the policies are as `just kind-deploy` makes them.
        _delete_the_policies()
        cluster.apply_overlay()
