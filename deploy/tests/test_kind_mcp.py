"""The milestone's exit evidence on the Kubernetes target (task 12.6 of
``plans/milestone-12-gateway.md``): the MCP client of the official SDK, driven by
this test and not by a model (C145), starts ``slm-ocr-mcp`` over stdio as
``docs/mcp.md`` says to run it from a checkout, and parses a file of a workspace
with the stack on kind, through the gateway: over TLS, with an API key. Run with
``just kind-test``, after ``just kind-up``, ``just kind-secrets`` and ``just
kind-deploy``.

The engine is the simulator, which answers with what it is sent, and the GPUs are
fake: this shows that the path works, and nothing of how well a document is
recognised. The kind workers take documents of 10 pages at most.

The tool is given the gateway's address once, a port that ``kubectl
port-forward`` holds. It is given the name of the key's file, in its environment,
and the keys are looked for in all it answers and writes.
"""

import time
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass, field, replace
from pathlib import Path

import anyio
import pytest
from mcp import Client, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp_types import CallToolResult

from exit_timeline import sample, timeline
from gateway_support import (
    CA,
    access_log_between,
    api_key,
    client,
    mark,
    steadily_forwarded,
    traces,
)
from kind_jobs import (
    DOCUMENTS,
    IDLE,
    api_client,
    assert_succeeded,
    at_rest,
    cool_down_and_two_polls,
    dead_letters,
    drained,
    idle,
    scaled_object,
    scaled_replicas,
    two_pages,
)
from kind_support import (
    assert_no_program_was_refused,
    reset_refusals,
    sampling,
    unfinished,
    wait_until,
    without_restarts,
)
from mcp_calls import texts
from slm_kube import ROOT, kind_secrets

pytestmark = pytest.mark.kubernetes

# The tool's deadline here, in place of its 900 s, so that a job that does not
# end fails the test in time: well above KEDA's polling of 5 s, a cold start and
# the job together.
_DEADLINE = 300
# Above the largest result the kind workers keep, 2 MiB, so that the Markdown
# comes back whole: the simulator answers with each page's image, as text.
_WHOLE = 2 * 1024 * 1024
_DOCUMENT = "two-page-text.pdf"
# How the tool says that the gateway limits it (C141).
_LIMITED = "the perimeter limits the rate of requests (429)"


def _wait_for_the_replicas(
    what: str, probe: Callable[[], bool | None], timeout: float
) -> None:
    """``wait_until``, whose failure also says how many replicas there were."""
    try:
        wait_until(what, probe, timeout)
    except TimeoutError:
        raise TimeoutError(
            f"{what}: not after {timeout:.0f} s, with {scaled_replicas()} replicas"
        ) from None


@pytest.fixture(autouse=True)
def refused_nothing() -> Iterator[None]:
    """No job is left over from the test before, and the job store refuses no
    program during this one."""
    wait_until("the job stream to be empty", drained, 600)
    reset_refusals()
    yield
    assert_no_program_was_refused()


def _environment(
    workspace: Path, url: str, client_id: str, deadline: int = _DEADLINE
) -> dict[str, str]:
    """What the tool is configured with: the key of the client ``client_id`` by
    the name of its file."""
    variables = {
        "WORKSPACE": str(workspace),
        "URL": url,
        "AUTH": "gateway",
        "API_KEY_FILE": str(kind_secrets.key_file(kind_secrets.DIRECTORY, client_id)),
        "CA_FILE": str(CA),
        "TIMEOUT": str(deadline),
        "MAX_CHARS": str(_WHOLE),
    }
    return {f"SLM_OCR_MCP_{name}": value for name, value in variables.items()}


@dataclass(repr=False)
class _Heard:
    """What one run of the tool answered, notified and wrote. Not in a failure's
    traceback, which must hold nothing the tool wrote before it is searched."""

    tools: list[str] = field(default_factory=list[str])
    results: list[CallToolResult] = field(default_factory=list[CallToolResult])
    # When each call was made, on the monotonic clock, and how long it took.
    called_at: list[float] = field(default_factory=list[float])
    took: list[float] = field(default_factory=list[float])
    # Each call's notifications: the tool's seconds since the call, and what it
    # said.
    progress: list[list[tuple[float, str]]] = field(
        default_factory=list[list[tuple[float, str]]]
    )
    # What the tool wrote to standard error.
    log: str = ""


def _assert_no_key(heard: _Heard) -> None:
    """No API key of kind, in any form, is in anything the tool answered,
    notified or wrote."""
    written = {
        "an answer": [t for result in heard.results for t in texts(result)],
        "a progress message": [m for call in heard.progress for _, m in call],
        "standard error": [heard.log],
    }
    keys = [trace for name in kind_secrets.CLIENTS for trace in traces(api_key(name))]
    holding = [
        where
        for where, found in written.items()
        if any(key in text for text in found for key in keys)
    ]
    assert not holding, f"an API key is in {holding}"


def _agent(
    environment: Mapping[str, str],
    log: Path,
    *files: str,
    before: Callable[[], None] = lambda: None,
) -> _Heard:
    """Start the tool, list its tools and call ``parse_document`` for each of
    ``files``, as an agent does; ``before`` runs just before each call. What the
    tool wrote is printed once it holds no key."""
    heard = _Heard()
    command = StdioServerParameters(
        command="uv",
        args=[
            *("run", "--directory", str(ROOT), "--package", "slm-ocr-mcp"),
            "slm-ocr-mcp",
        ],
        env=dict(environment),
    )
    # Longer than the tool's own deadline, which ends a call first.
    silence = float(environment["SLM_OCR_MCP_TIMEOUT"]) + 60

    async def run() -> None:
        with log.open("w", encoding="utf-8") as errlog:
            transport = stdio_client(command, errlog=errlog)
            async with Client(transport, read_timeout_seconds=silence) as agent:
                heard.tools = [tool.name for tool in (await agent.list_tools()).tools]
                for file_path in files:
                    notified: list[tuple[float, str]] = []
                    heard.progress.append(notified)

                    async def progress(
                        progress: float,
                        total: float | None,
                        message: str | None,
                        notified: list[tuple[float, str]] = notified,
                    ) -> None:
                        notified.append((progress, message or ""))

                    before()
                    heard.called_at.append(time.monotonic())
                    heard.results.append(
                        await agent.call_tool(
                            "parse_document",
                            {"file_path": file_path},
                            progress_callback=progress,
                        )
                    )
                    heard.took.append(time.monotonic() - heard.called_at[-1])

    try:
        anyio.run(run)
    finally:
        heard.log = log.read_text(encoding="utf-8")
        _assert_no_key(heard)
        print(f"the tool's standard error:\n{heard.log}")
    assert heard.tools == ["parse_document"]
    return heard


def _job_id(result: CallToolResult) -> str:
    """The job's ID, from the summary of a result."""
    assert not result.is_error, texts(result)
    first = texts(result)[0].splitlines()[0]
    assert first.startswith("Job ID: "), first
    return first.removeprefix("Job ID: ")


def _assert_the_jobs_markdown(result: CallToolResult) -> str:
    """The job of ``result`` ended ``succeeded`` and the tool returned the whole
    of its Markdown. Returns a line on the job's times."""
    job_id = _job_id(result)
    summary, markdown = texts(result)
    assert "Status: succeeded" in summary.splitlines(), summary
    # Read from the API itself, past the gateway.
    with api_client() as api:
        job = api.get(f"/v1/jobs/{job_id}").json()
        assert_succeeded(api, job)
        expected = api.get(f"/v1/jobs/{job_id}/result").json()["markdown"]
    assert expected
    # Not compared in the assert itself, which would print both.
    same = markdown == expected
    assert same, f"{len(markdown)} characters returned, {len(expected)} in the job's"
    return (
        f"the job {job_id}: created {job['created_at']}, started "
        f"{job['started_at']}, finished {job['finished_at']}; its Markdown, "
        f"{len(markdown)} characters, returned whole"
    )


def _tools_calls(first: str, last: str) -> list[tuple[str, str, int]]:
    """The method, path and status of each call the gateway's proxy logged from
    the tool between the marks ``first`` and ``last``."""
    return [
        (line["method"], line["x-envoy-origin-path"], int(line["response_code"]))
        for line in access_log_between(first, last)
        if str(line.get("user-agent", "")).startswith("slm-ocr-mcp/")
    ]


def test_the_tool_parses_a_document_through_the_gateway_from_an_idle_cluster(
    tmp_path: Path,
) -> None:
    """An agent's call, with no worker and no engine, returns the document's
    Markdown from a job that ended ``succeeded``; the workers and the engine then
    go back to none. A path that leads outside the workspace, by ``..`` or by a
    link, is refused and nothing of it is sent."""
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    (workspace / _DOCUMENT).write_bytes(two_pages())
    # Documents like the one inside, so that only where they are refuses them.
    (tmp_path / "outside.pdf").write_bytes(two_pages())
    (workspace / "link.pdf").symlink_to(tmp_path / "outside.pdf")
    _wait_for_the_replicas(
        "an idle cluster, with no worker and no engine", at_rest, 300
    )
    bound = max(cool_down_and_two_polls(name) for name in ("worker", "engine"))
    maximum = {
        name: scaled_object(name)["maxReplicaCount"] for name in ("worker", "engine")
    }
    dead_before = dead_letters()

    first_mark = mark()
    with without_restarts() as restarts, steadily_forwarded() as gate:
        idle_before = sample(0)
        with sampling(lambda: sample(0), every=2) as during:
            heard = _agent(
                _environment(workspace, gate.url, "mcp"),
                tmp_path / "log",
                *(_DOCUMENT, "../outside.pdf", "link.pdf"),
            )
            _wait_for_the_replicas("no worker and no engine again", idle, 2 * bound)
            # Long enough for a sample to show it.
            time.sleep(5)
    last_mark = mark()
    parsed, outside, linked = heard.results
    waited = heard.progress[0]

    times = _assert_the_jobs_markdown(parsed)
    for refused, path in ((outside, "../outside.pdf"), (linked, "link.pdf")):
        assert refused.is_error, path
        assert texts(refused) == [f"{path} is outside the workspace"]
    assert heard.progress[1:] == [[], []]

    # The gateway's own record: one submission, of the document inside the
    # workspace, and reads of its job alone.
    job = f"/v1/jobs/{_job_id(parsed)}"
    calls = _tools_calls(first_mark, last_mark)
    assert [c for c in calls if c[0] == "POST"] == [("POST", "/v1/jobs", 202)], calls
    read = [(path, status) for method, path, status in calls if method == "GET"]
    assert read[-1:] == [(f"{job}/result", 200)], calls
    assert {path for path, _ in read} == {job, f"{job}/result"}, calls
    assert len(read) == len(calls) - 1, calls

    samples = [replace(s, at=s.at - heard.called_at[0]) for s in (idle_before, *during)]
    assert samples[0].replicas == IDLE, samples[0]
    assert samples[-1].replicas == IDLE, samples[-1]
    seen = timeline(samples, heard.took[0])
    assert 1 <= seen.most_workers <= maximum["worker"]
    assert 1 <= seen.most_engines <= maximum["engine"]
    assert seen.jobs_ended <= min(seen.workers_none, seen.engine_none)
    containers = {name.partition("/")[2] for name in restarts}
    assert {"worker", "engine"} <= containers, restarts
    assert unfinished() == (0, 0)
    assert dead_letters() == dead_before == 0

    print(
        "from an idle cluster, in seconds after the call:",
        *(f"  {at:6.1f}  the tool: {message}" for at, message in waited),
        f"  {heard.took[0]:6.1f}  the tool's result",
        f"  {seen.engine_ready:6.1f}  a ready engine",
        f"  {seen.worker_ready:6.1f}  a ready worker",
        f"  {seen.workers_none:6.1f}  no worker again ({seen.most_workers} at most)",
        f"  {seen.engine_none:6.1f}  no engine again ({seen.most_engines} at most)",
        times,
        f"{len(calls)} calls of the tool at the gateway; the port forward to it "
        f"was started again {len(gate.ended)} times",
        sep="\n",
    )


def _use_up_the_limit() -> None:
    """Call as ``limit-test``, which may make 5 calls a minute, until the gateway
    answers 429. A token then comes back to its bucket within 12 s."""
    with client("limit-test") as limited:
        answered: list[int] = []
        for _ in range(12):
            answered.append(limited.get("/v1/jobs/no-such-job").status_code)
            if answered[-1] == 429:
                return
    raise AssertionError(f"precondition: limit-test was not over its limit: {answered}")


def _as_the_limited_client(tmp_path: Path, deadline: int) -> tuple[_Heard, list[int]]:
    """One call of the tool with the key of ``limit-test``, over its limit when
    the call is made: what was heard, and the statuses the gateway logged for the
    tool's submissions."""
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    # Small, so that it is all sent before the gateway's answer: a large one that
    # is refused may not be seen as refused (issue #217).
    document = (DOCUMENTS / "one-page.pdf").read_bytes()
    (workspace / "one-page.pdf").write_bytes(document)
    first_mark = mark()
    with steadily_forwarded() as gate:
        heard = _agent(
            _environment(workspace, gate.url, "limit-test", deadline),
            tmp_path / "log",
            "one-page.pdf",
            before=_use_up_the_limit,
        )
    calls = _tools_calls(first_mark, mark())
    submitted = [status for method, _, status in calls if method == "POST"]
    print(
        f"over its limit, the tool's submissions were answered {submitted}; the "
        f"call took {heard.took[0]:.1f} s; the port forward was started again "
        f"{len(gate.ended)} times",
        *(f"  {at:6.1f}  the tool: {message}" for at, message in heard.progress[0]),
        sep="\n",
    )
    return heard, submitted


def test_over_its_limit_the_tool_reports_the_429_and_recovers(tmp_path: Path) -> None:
    heard, submitted = _as_the_limited_client(tmp_path, _DEADLINE)

    [result] = heard.results
    said = [message for _, message in heard.progress[0]]
    assert f"{_LIMITED}; submitting again" in said, said
    assert submitted[-1:] == [202], submitted
    assert set(submitted[:-1]) == {429}, submitted
    print(_assert_the_jobs_markdown(result))


def test_over_its_limit_with_no_time_left_the_tool_names_the_rate_limit(
    tmp_path: Path,
) -> None:
    """A deadline of 5 s, below the 12 s in which a token comes back."""
    heard, submitted = _as_the_limited_client(tmp_path, 5)

    [result] = heard.results
    assert result.is_error
    assert texts(result) == [
        f"The document was not submitted, and no job was made: {_LIMITED}, and the "
        "deadline of 5 s leaves no time to try again."
    ]
    assert set(submitted) == {429}, submitted
    assert unfinished() == (0, 0)
