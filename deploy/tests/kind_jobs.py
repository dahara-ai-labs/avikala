"""Jobs on the kind cluster, as the tests submit them and watch the workers take
them."""

import contextlib
import json
import os
import subprocess
import sys
import threading
import time
from collections.abc import Generator, Mapping
from contextlib import contextmanager
from datetime import datetime
from io import BytesIO
from typing import Any

import httpx
from pypdf import PdfReader, PdfWriter

from avikala_contract.suite.checks import check_response
from avikala_kube import ROOT
from kind_support import (
    IN,
    Followed,
    Pending,
    following,
    get,
    inspect,
    kubectl,
    pending_entries,
    pods,
    port_forward,
    unfinished,
    wait_until,
)

DOCUMENTS = ROOT / "contracts" / "examples" / "documents"
SUITE = ROOT / "contract-suite" / "src" / "avikala_contract" / "suite"


def run_contract_suite(
    url: str,
    environment: Mapping[str, str] | None = None,
    key: str | None = None,
) -> None:
    """The contract suite against the target at ``url``, a kind cluster's, with
    ``environment`` added to this one; it fails unless every test passes. With
    ``key``, every request carries it as ``Authorization: Bearer``, as the
    gateway asks: the suite reads it from ``AVIKALA_CONTRACT_HEADERS``, so it
    is on no command line, and hides it in what it prints. The options that this
    run's ``PYTEST_ADDOPTS`` adds, such as a CI job's selection of tests, are
    not passed on to it."""
    inherited = {k: v for k, v in os.environ.items() if k != "PYTEST_ADDOPTS"}
    bearer = {"AVIKALA_CONTRACT_HEADERS": f"Authorization: Bearer {key}"} if key else {}
    ran = subprocess.run(  # noqa: S603 - this interpreter, on the suite
        [
            sys.executable,
            "-m",
            "pytest",
            str(SUITE),
            "--no-cov",
            "--verbose",
            "-rP",
            "-p",
            "no:cacheprovider",
            f"--base-url={url}",
            "--expect-outcome=succeeded",
            "--page-limit=500",
            "--require-unfinished",
            "--poll-interval=0.5",
        ],
        cwd=ROOT,
        env=inherited | bearer | dict(environment or {}),
        capture_output=True,
        text=True,
        timeout=900,
        check=False,
    )
    print(ran.stdout[-20_000:])
    assert ran.returncode == 0, ran.stderr


# The replicas of an idle cluster.
IDLE = {"worker": 0, "engine": 0}


@contextmanager
def api_client() -> Generator[httpx.Client]:
    """A client of the API, through its Service."""
    with (
        port_forward("service/api", 8080) as url,
        httpx.Client(base_url=url, timeout=120) as client,
    ):
        yield client


def submit(client: httpx.Client, document: bytes) -> str:
    response = client.post("/v1/jobs", files={"document": ("document", document)})
    assert response.status_code == 202, response.text
    return response.json()["job_id"]


def finished_job(client: httpx.Client, job_id: str, timeout: float = 180) -> Any:
    """The job once it has ended."""

    def ended() -> Any:
        job = client.get(f"/v1/jobs/{job_id}").json()
        return job if job["status"] in ("succeeded", "partial", "failed") else None

    return wait_until(f"job {job_id} to finish", ended, timeout)


def assert_succeeded(client: httpx.Client, job: Any) -> None:
    """The ended job succeeded, and its result is what the contract describes."""
    assert job["status"] == "succeeded", job
    response = client.get(f"/v1/jobs/{job['job_id']}/result")
    assert response.status_code == 200, response.text
    check_response(response, "get", "/v1/jobs/{job_id}/result")


def seconds(job: Any) -> float:
    """How long the job ran, from the times of its record."""
    started, finished = (
        datetime.fromisoformat(job[name]) for name in ("started_at", "finished_at")
    )
    return (finished - started).total_seconds()


def two_pages() -> bytes:
    return (DOCUMENTS / "two-page-text.pdf").read_bytes()


def four_pages() -> bytes:
    """The two pages of text twice: 20 requests to the slowed engine, which takes
    two at once, so 15 s or more, and a result of about 1.6 MiB, within the 2 MiB
    that the kind workers keep (the simulator echoes each image back)."""
    return repeated_pages(2)


def repeated_pages(times: int) -> bytes:
    """The two pages of text ``times`` over, each time 10 requests and about
    0.8 MiB of result."""
    pages = PdfReader(BytesIO(two_pages())).pages
    writer = PdfWriter()
    for _ in range(times):
        for page in pages:
            writer.add_page(page)
    written = BytesIO()
    writer.write(written)
    return written.getvalue()


def second_page() -> bytes:
    """The second of the two pages of text alone: under 5 KiB, and with text for
    the pipeline to read, where the contract's one-page document is blank."""
    writer = PdfWriter()
    writer.add_page(PdfReader(BytesIO(two_pages())).pages[1])
    written = BytesIO()
    writer.write(written)
    return written.getvalue()


def log_lines(text: str) -> list[dict[str, Any]]:
    return [json.loads(line) for line in text.splitlines() if line.startswith("{")]


def logged(text: str, message: str, job_id: str) -> list[dict[str, Any]]:
    return [
        line
        for line in log_lines(text)
        if line.get("message") == message and line.get("job_id") == job_id
    ]


def drained() -> bool | None:
    """Whether the job stream holds no job."""
    return True if unfinished() == (0, 0) else None


def one_pod(app: str) -> str:
    [found] = pods(app)
    return found["metadata"]["name"]


def holder(timeout: float = 60) -> Pending:
    """The one job's entry, once a worker holds it."""

    def held() -> Pending | None:
        entries = pending_entries()
        return entries[0] if entries else None

    return wait_until("a worker to take the job", held, timeout, every=0.1)


def pod_of(consumer: str) -> str:
    """The pod of a worker's consumer name, ``<hostname>-<pid>-<8 hex>``."""
    return consumer.rsplit("-", 2)[0]


def scaled_replicas() -> dict[str, int]:
    """The replicas each Deployment that KEDA scales is set to."""
    found = get("deployments", "worker", "engine", IN)["items"]
    return {d["metadata"]["name"]: d["spec"]["replicas"] for d in found}


def idle() -> bool | None:
    return True if scaled_replicas() == IDLE else None


def cool_down_and_two_polls(name: str) -> int:
    """How long KEDA may take, by its ``ScaledObject`` of that name, to take a
    Deployment to none once nothing is left for it."""
    spec = scaled_object(name)
    return spec["cooldownPeriod"] + 2 * spec["pollingInterval"]


def worker_and_engine_pods() -> list[str]:
    """The names of the workers' and the engine's pods, those being deleted among
    them, and said to be."""
    selector = "--selector=app.kubernetes.io/name in (worker,engine)"
    return [
        found["metadata"]["name"]
        + (" (terminating)" if "deletionTimestamp" in found["metadata"] else "")
        for found in get("pods", IN, selector)["items"]
    ]


def at_rest() -> bool | None:
    """No worker and no engine asked for, and no pod of either left."""
    if not idle():
        return None
    return True if not worker_and_engine_pods() else None


def scaled_object(name: str) -> Any:
    """The spec of KEDA's ``ScaledObject`` of that name."""
    return get("scaledobject", name, IN)["spec"]


def one_worker_at_most() -> bool | None:
    """One replica at most, and no pod of a removed one left, being deleted or
    not."""
    left = get("pods", IN, "--selector=app.kubernetes.io/name=worker")["items"]
    return True if scaled_replicas()["worker"] <= 1 and len(left) <= 1 else None


def _has_run(pod: Any) -> bool:
    return any(
        "running" in status["state"] or "terminated" in status["state"]
        for status in pod["status"].get("containerStatuses", [])
    )


@contextmanager
def following_every_worker() -> Generator[list[str]]:
    """The log of every worker pod that runs while the block does, those started
    or removed during it too; the list is filled when the block ends."""
    logs: list[str] = []
    stop = threading.Event()
    followed: list[Followed] = []
    with contextlib.ExitStack() as follows:

        def watch() -> None:
            seen: set[str] = set()
            selector = "--selector=app.kubernetes.io/name=worker"
            while not stop.is_set():
                for found in get("pods", IN, selector)["items"]:
                    name = found["metadata"]["name"]
                    if name not in seen and _has_run(found):
                        seen.add(name)
                        follow = following("logs", "--follow", name, IN)
                        followed.append(follows.enter_context(follow))
                stop.wait(1)

        watcher = threading.Thread(target=watch)
        watcher.start()
        try:
            yield logs
            # So that the last lines of a job just ended are heard.
            time.sleep(2)
        finally:
            stop.set()
            watcher.join(timeout=60)
    logs.extend(log() for log in followed)


def dead_letters() -> int:
    [length] = inspect("XLEN avikala:jobs:dead")
    return int(length)


def is_gone(name: str) -> bool | None:
    found = kubectl("get", "pod", name, IN, "--ignore-not-found", "--output=name")
    return True if not found.stdout.strip() else None


# Run in a worker's pod: it asks for the metrics as fast as it can, and prints
# each count of how the worker let go of an entry that it has not seen yet, so
# that what the worker counts as it shuts down is heard before it is gone.
HEAR_ENDINGS = """
import socket
import threading

heard = set()


def ask():
    while True:
        try:
            with socket.create_connection(("127.0.0.1", 8081), timeout=1) as server:
                server.sendall(b"GET /metrics HTTP/1.1\\r\\n\\r\\n")
                answer = b""
                while chunk := server.recv(65536):
                    answer += chunk
        except OSError:
            continue
        for line in answer.decode().splitlines():
            if line.startswith("avikala_worker_attempts_ended_total{"):
                if line not in heard:
                    heard.add(line)
                    print(line, flush=True)


for _ in range(8):
    threading.Thread(target=ask).start()
"""
