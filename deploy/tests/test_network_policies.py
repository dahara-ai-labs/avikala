"""Default-deny network policies as ``kubectl kustomize`` renders them (C108 of
``plans/milestone-09-kubernetes.md``), and the gateway's rule on the API's
ingress (C137 of ``plans/milestone-12-gateway.md``). No cluster: CI's Python job
runs these; ``test_kind_network_policies.py`` checks that kind enforces them."""

import copy
import itertools
import shutil
from pathlib import Path

import pytest
import yaml

from avikala_kube import ROOT, gateway, manifests, measure
from avikala_kube.manifests import Manifests, Object
from policy_support import Peer, connects

OVERLAYS = ("kind", "production")
NAMESPACE = "avikala"
KUBERNETES = Path(__file__).resolve().parents[1] / "kubernetes"
OVERLAYS_DIRECTORY = KUBERNETES / "overlays"
_WORKLOADS = (
    "Deployment",
    "StatefulSet",
    "DaemonSet",
    "ReplicaSet",
    "Pod",
    "Job",
    "CronJob",
)
# An object of each kind that Kustomize places by name, of each workload, and two
# more.
_KINDS = {
    "Namespace": "v1",
    "ResourceQuota": "v1",
    "StorageClass": "storage.k8s.io/v1",
    "CustomResourceDefinition": "apiextensions.k8s.io/v1",
    "ServiceAccount": "v1",
    "PodSecurityPolicy": "policy/v1beta1",
    "Role": "rbac.authorization.k8s.io/v1",
    "ClusterRole": "rbac.authorization.k8s.io/v1",
    "RoleBinding": "rbac.authorization.k8s.io/v1",
    "ClusterRoleBinding": "rbac.authorization.k8s.io/v1",
    "ConfigMap": "v1",
    "Secret": "v1",
    "Endpoints": "v1",
    "Service": "v1",
    "LimitRange": "v1",
    "PriorityClass": "scheduling.k8s.io/v1",
    "PersistentVolume": "v1",
    "PersistentVolumeClaim": "v1",
    "Deployment": "apps/v1",
    "StatefulSet": "apps/v1",
    "DaemonSet": "apps/v1",
    "ReplicaSet": "apps/v1",
    "Pod": "v1",
    "Job": "batch/v1",
    "CronJob": "batch/v1",
    "PodDisruptionBudget": "policy/v1",
    "MutatingWebhookConfiguration": "admissionregistration.k8s.io/v1",
    "ValidatingWebhookConfiguration": "admissionregistration.k8s.io/v1",
    "NetworkPolicy": "networking.k8s.io/v1",
    "ScaledObject": "keda.sh/v1alpha1",
}
# The ports the programs and their neighbours use, and two that none of them
# does, so that an opening on an unlisted port is seen. Every port that a policy
# names is tried too.
PORTS = (1, 53, 80, 443, 6379, 8000, 8080, 8081, 8082, 9090)

# What may reach what: (source, destination, port, protocol). Every other
# connection from or to a pod of the stack is refused.
_CLIENTS = (
    "api",
    "worker",
    "engine",
    "valkey",
    "unlabelled",
    "elsewhere",
    "monitoring",
    "prometheus",
    "keda",
    "keda-operator",
    "dns",
    "kube-proxy",
    "proxy",
    "controller",
    "proxy-of-another-gateway",
)
ALLOWED = (
    # The gateway's proxies reach the API, and nothing else does (C137).
    {("proxy", "api", 8080, "TCP")}
    # The API and the worker reach the job store, and the worker its engine.
    | {
        ("api", "valkey", 6379, "TCP"),
        ("worker", "valkey", 6379, "TCP"),
        ("worker", "engine", 8000, "TCP"),
    }
    # KEDA's operator reads the job stream.
    | {("keda-operator", "valkey", 6379, "TCP")}
    # Prometheus scrapes; the engine's one port serves its metrics too.
    | {
        ("prometheus", "api", 8082, "TCP"),
        ("prometheus", "worker", 8081, "TCP"),
        ("prometheus", "engine", 8000, "TCP"),
    }
    # Every pod of the stack asks the cluster's DNS.
    | {
        (program, "dns", 53, protocol)
        for program in ("api", "worker", "engine", "valkey", "unlabelled")
        for protocol in ("TCP", "UDP")
    }
)


@pytest.fixture(params=OVERLAYS)
def overlay(
    request: pytest.FixtureRequest, rendered: dict[str, Manifests]
) -> Manifests:
    return rendered[request.param]


def _peers(overlay: Manifests) -> dict[str, Peer]:
    """Each program's pods by the labels its workload gives them, and the others
    by the labels their publishers give them."""
    peers = {
        name: Peer(
            NAMESPACE,
            overlay.one(kind, name)["spec"]["template"]["metadata"]["labels"],
        )
        for kind, name in (
            ("Deployment", "api"),
            ("Deployment", "worker"),
            ("Deployment", "engine"),
            ("StatefulSet", "valkey"),
        )
    }
    return peers | {
        "unlabelled": Peer(NAMESPACE),
        "elsewhere": Peer("default", {"app.kubernetes.io/name": "api"}),
        "monitoring": Peer("monitoring", {"app.kubernetes.io/name": "grafana"}),
        "prometheus": Peer("monitoring", {"app.kubernetes.io/name": "prometheus"}),
        "keda": Peer("keda", {"app": "keda-metrics-apiserver"}),
        "keda-operator": Peer("keda", {"app": "keda-operator"}),
        "dns": Peer("kube-system", {"k8s-app": "kube-dns"}),
        # Another pod beside the DNS, which no program may reach.
        "kube-proxy": Peer("kube-system", {"k8s-app": "kube-proxy"}),
        "proxy": _proxy(),
        "controller": Peer(gateway.NAMESPACE, {"control-plane": "envoy-gateway"}),
        "proxy-of-another-gateway": _proxy(
            {"gateway.envoyproxy.io/owning-gateway-name": "another"}
        ),
    }


def _proxy(
    changed: dict[str, str] | None = None, namespace: str = gateway.NAMESPACE
) -> Peer:
    """A proxy of the gateway by the labels Envoy Gateway gives it."""
    return Peer(namespace, gateway.PROXY_LABELS | (changed or {}))


def _ports(overlay: Manifests) -> set[int]:
    return set(PORTS) | {
        listed["port"]
        for policy in overlay.objects
        if policy["kind"] == "NetworkPolicy"
        for side in ("ingress", "egress")
        for rule in policy["spec"].get(side, [])
        for listed in rule.get("ports", [])
    }


def test_only_the_listed_connections_of_the_stacks_pods_are_allowed(
    overlay: Manifests,
) -> None:
    peers = _peers(overlay)
    allowed = {
        (source, destination, port, protocol)
        for (source, one), (destination, other) in itertools.permutations(
            peers.items(), 2
        )
        if NAMESPACE in (one.namespace, other.namespace)
        for port in _ports(overlay)
        for protocol in ("TCP", "UDP")
        if connects(overlay.objects, one, other, port, protocol)
    }
    assert allowed - ALLOWED == set()
    assert ALLOWED - allowed == set()


def test_a_label_borrowed_outside_its_namespace_admits_nothing(
    overlay: Manifests,
) -> None:
    peers = _peers(overlay)
    borrowed = (
        Peer("default", {"app": "keda-operator"}),
        Peer("default", {"app.kubernetes.io/name": "prometheus"}),
        Peer("default", {"app.kubernetes.io/name": "worker"}),
    )
    for source in borrowed:
        for name, port in (("valkey", 6379), ("engine", 8000), ("worker", 8081)):
            assert not connects(overlay.objects, source, peers[name], port)


# Every pod that might pass for a proxy, or try the API directly.
_NOT_A_PROXY = {
    "a pod of the stack": Peer(NAMESPACE),
    "a worker": Peer(NAMESPACE, {"app.kubernetes.io/name": "worker"}),
    "a proxy's labels in the stack's namespace": _proxy(namespace=NAMESPACE),
    "a proxy's labels in another namespace": _proxy(namespace="default"),
    "a pod of the gateway's namespace": Peer(gateway.NAMESPACE),
    "a proxy of a gateway of another namespace": _proxy(
        {"gateway.envoyproxy.io/owning-gateway-namespace": "other"}
    ),
    **{
        f"a pod of the gateway's namespace without {missing}": Peer(
            gateway.NAMESPACE,
            {k: v for k, v in gateway.PROXY_LABELS.items() if k != missing},
        )
        for missing in gateway.PROXY_LABELS
    },
}


def _open_egress() -> Object:
    """A policy that lets every pod of the stack open any connection, so that
    only the other end's ingress can refuse it."""
    anywhere: dict[str, object] = {}
    return {
        "apiVersion": "networking.k8s.io/v1",
        "kind": "NetworkPolicy",
        "metadata": {"name": "open-egress", "namespace": NAMESPACE},
        "spec": {"podSelector": {}, "policyTypes": ["Egress"], "egress": [anywhere]},
    }


@pytest.mark.parametrize("source", _NOT_A_PROXY)
def test_the_apis_ingress_refuses_all_but_the_gateways_proxies_by_itself(
    overlay: Manifests, source: str
) -> None:
    """With every egress of the stack's pods open, so that a pod given a way
    out, as ``just kind-measure`` gives its own, still cannot reach the API,
    which asks for no key itself."""
    api = _peers(overlay)["api"]
    objects = [*overlay.objects, _open_egress()]
    assert connects(objects, _proxy(), api, 8080)
    assert not connects(objects, _NOT_A_PROXY[source], api, 8080)


def test_the_rule_names_the_gateway_of_the_stacks_namespace(
    overlay: Manifests,
) -> None:
    [rule] = overlay.one("NetworkPolicy", "api-from-the-gateway")["spec"]["ingress"]
    [admitted] = rule["from"]
    assert rule["ports"] == [{"port": 8080}]
    assert admitted["podSelector"]["matchLabels"] == gateway.PROXY_LABELS | {
        "gateway.envoyproxy.io/owning-gateway-namespace": overlay.one(
            "Gateway", gateway.NAME
        )["metadata"]["namespace"]
    }
    assert admitted["namespaceSelector"]["matchLabels"] == {
        "kubernetes.io/metadata.name": gateway.NAMESPACE
    }


def _documented_patch() -> str:
    """The block of ``docs/kubernetes.md`` for a cluster that installed Envoy
    Gateway elsewhere, as a reader copies it."""
    text = (ROOT / "docs" / "kubernetes.md").read_text(encoding="utf-8")
    after = text.split("**Envoy Gateway in another namespace.**", 1)[1]
    return after.split("```yaml\n", 1)[1].split("```", 1)[0]


def test_the_documented_patch_moves_the_gateways_namespace_and_nothing_else(
    tmp_path: Path, rendered: dict[str, Manifests]
) -> None:
    """Followed as the text says: its block is added to the end of the
    ``patches:`` list that the production overlay already has. A second
    ``patches:`` key would replace the first without a word, and the sizes with
    it."""
    for part in ("base", "overlays/production"):
        shutil.copytree(KUBERNETES / part, tmp_path / part)
    file = tmp_path / "overlays" / "production" / "kustomization.yaml"
    lines = file.read_text(encoding="utf-8").splitlines(keepends=True)
    end = lines.index("patches:\n") + 1
    while lines[end].startswith(" "):
        end += 1
    lines.insert(end, _documented_patch())
    file.write_text("".join(lines), encoding="utf-8")
    patched = manifests.render(file.parent)

    expected = copy.deepcopy(rendered["production"].objects)
    [policy] = [o for o in expected if o["metadata"]["name"] == "api-from-the-gateway"]
    selector = policy["spec"]["ingress"][0]["from"][0]["namespaceSelector"]
    selector["matchLabels"]["kubernetes.io/metadata.name"] = "your-gateway-namespace"
    assert patched.objects == expected
    api = _peers(patched)["api"]
    moved = _proxy(namespace="your-gateway-namespace")
    assert connects(patched.objects, moved, api, 8080)
    assert not connects(patched.objects, _proxy(), api, 8080)


# The policies of an earlier version that let every pod open the API's port, by
# the direction each had rules for.
_EMPTIED = {"api-from-anyone": "Ingress", "to-the-api": "Egress"}


@pytest.mark.parametrize("name", _EMPTIED)
def test_an_earlier_versions_open_policy_stays_and_admits_nothing(
    overlay: Manifests, name: str
) -> None:
    """``kubectl apply`` keeps an object that the manifests no longer name, and
    policies add up, so only one of the same name closes it. Its list of rules is
    written out as empty, so that an apply cannot leave the old rules without a
    word: client-side it replaces them, whatever made the object."""
    spec = overlay.one("NetworkPolicy", name)["spec"]
    direction = _EMPTIED[name]
    assert spec["policyTypes"] == [direction]
    assert spec[direction.lower()] == []


def test_the_policies_come_before_every_workload(overlay: Manifests) -> None:
    """``kubectl apply`` makes objects in the order they are rendered, so no pod
    starts before the policies are there."""
    kinds = [o["kind"] for o in overlay.objects]
    last_policy = max(at for at, kind in enumerate(kinds) if kind == "NetworkPolicy")
    first_workload = min(at for at, kind in enumerate(kinds) if kind in _WORKLOADS)
    assert last_policy < first_workload


@pytest.mark.parametrize("name", OVERLAYS)
def test_the_other_objects_keep_kustomizes_order(
    rendered: dict[str, Manifests], tmp_path: Path, name: str
) -> None:
    """An overlay's ``sortOptions`` replaces Kustomize's lists of kinds, so it
    writes them out: an object the overlay does not render today, such as an
    operator's LimitRange, is still applied where Kustomize would apply it."""
    ordered = yaml.safe_load(
        (OVERLAYS_DIRECTORY / name / "kustomization.yaml").read_text()
    )
    (tmp_path / "objects.yaml").write_text(
        yaml.safe_dump_all(
            {"apiVersion": version, "kind": kind, "metadata": {"name": "one"}}
            for kind, version in _KINDS.items()
        )
    )

    def kinds(**options: object) -> list[str]:
        (tmp_path / "kustomization.yaml").write_text(
            yaml.safe_dump({"resources": ["objects.yaml"], **options})
        )
        return [o["kind"] for o in manifests.render(tmp_path).objects]

    theirs = kinds()
    ours = kinds(sortOptions=ordered["sortOptions"])
    assert [k for k in ours if k != "NetworkPolicy"] == [
        k for k in theirs if k != "NetworkPolicy"
    ]
    assert all(ours.index("NetworkPolicy") < ours.index(k) for k in _WORKLOADS)


def test_the_measurements_pod_is_let_through_to_the_job_store(
    rendered: dict[str, Manifests],
) -> None:
    """``just kind-measure`` benchmarks the job store from a pod of its own,
    which the stack's policies do not name."""
    overlay = rendered["kind"]
    bench = Peer(NAMESPACE, {"app.kubernetes.io/name": measure.BENCH})
    valkey = _peers(overlay)["valkey"]
    assert not connects(overlay.objects, bench, valkey, 6379)
    objects = [*overlay.objects, *measure.bench_policies()]
    assert connects(objects, bench, valkey, 6379)
    # And the pod's policies let in nothing else.
    assert not connects(objects, Peer(NAMESPACE), valkey, 6379)
