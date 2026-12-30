"""``AvikalaLoader`` against running servers, one for each way a job ends: in CI
the Rust API with the worker, twice over, and the simulator as their engine
(job ``contract-api``).

Their addresses are given by environment variables, and without them every test
here is skipped:

- ``AVIKALA_TEST_SERVER_SUCCEEDED``, ``..._PARTIAL`` and ``..._FAILED``: the
  server whose jobs end so;
- ``AVIKALA_TEST_SERVER_METRICS``: where the first of them serves its metrics,
  by which the jobs it made are counted;
- ``AVIKALA_REQUIRE_SERVERS=1``: fail, rather than skip, without all four.

The servers must be on this computer, ask for no credential, take a PDF of 10
pages and refuse one of more than 500. Nothing here depends on what the
recogniser reads: each reading is compared with what the server itself says of
the same job.
"""

import asyncio
import hashlib
import logging
import os
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx
import pytest
from langchain_core.documents import Document
from prometheus_client.openmetrics.parser import (
    text_string_to_metric_families,  # pyright: ignore[reportUnknownVariableType]
)

from avikala.result import Result
from langchain_avikala import AvikalaLoader, DocumentNotReadError, _server
from langchain_avikala._pieces import Mode, pieces
from langchain_support import MODES, pdf

_NAMES = ("SUCCEEDED", "PARTIAL", "FAILED", "METRICS")
_GIVEN = {name: os.environ.get(f"AVIKALA_TEST_SERVER_{name}", "") for name in _NAMES}
_REQUIRED = os.environ.get("AVIKALA_REQUIRE_SERVERS") == "1"

pytestmark = pytest.mark.skipif(
    not _REQUIRED and not any(_GIVEN.values()),
    reason="no server is given (AVIKALA_TEST_SERVER_SUCCEEDED, _PARTIAL, _FAILED)",
)

DOCUMENTS = Path(__file__).resolve().parents[3] / "contracts" / "examples" / "documents"
TWO_PAGES = str(DOCUMENTS / "two-page-text.pdf")

# The most one document may take here, so that a server that works no job fails
# a test long before the job that runs it is out of time.
TIMEOUT = 180.0

HOW = ("load", "aload")


@pytest.fixture(autouse=True)
def process(monkeypatch: pytest.MonkeyPatch) -> None:
    """A process that has asked no server yet, whatever the environment the
    tests run in holds."""
    for name in list(os.environ):
        if name.startswith("AVIKALA_LANGCHAIN_") or name.lower().endswith("_proxy"):
            monkeypatch.delenv(name)
    monkeypatch.setattr(_server, "jobs", _server.Jobs())


@pytest.fixture(scope="module")
def servers() -> dict[str, str]:
    needed = _NAMES if _REQUIRED else _NAMES[:3]
    if missing := [name for name in needed if not _GIVEN[name]]:
        pytest.fail(
            "not given: " + ", ".join(f"AVIKALA_TEST_SERVER_{name}" for name in missing)
        )
    return {name.lower(): url.rstrip("/") for name, url in _GIVEN.items()}


@pytest.fixture
def submitted(caplog: pytest.LogCaptureFixture) -> Callable[[], list[str]]:
    """The IDs of the jobs that the loader has submitted so far in this test, as
    its log names them."""
    caplog.set_level(logging.INFO, "langchain_avikala")

    def ids() -> list[str]:
        return [
            found[1]
            for record in caplog.get_records("call")
            if record.name == "langchain_avikala"
            and (found := re.fullmatch(r"job (\S+): submitted", record.getMessage()))
        ]

    return ids


def loader(url: str, sources: Any, **named: Any) -> AvikalaLoader:
    named.setdefault("timeout", TIMEOUT)
    return AvikalaLoader(sources, server=url, auth="none", **named)


def load(how: str, found: AvikalaLoader) -> list[Document]:
    return found.load() if how == "load" else asyncio.run(found.aload())


def asked(url: str, path: str) -> httpx.Response:
    """What the server itself answers, without the loader."""
    return httpx.get(f"{url}{path}", trust_env=False, timeout=30).raise_for_status()


def as_the_server_has_it(
    url: str, job_id: str, source: str, mode: Mode
) -> tuple[dict[str, Any], list[Document]]:
    """The result of the job as the server gives it, and the pieces of it."""
    answer = asked(url, f"/v1/jobs/{job_id}/result")
    sha = hashlib.sha256(Path(source).read_bytes()).hexdigest()
    result = Result.model_validate_json(answer.content)
    return answer.json(), pieces(result, source=source, sha=sha, mode=mode)


def assert_the_shape_of(
    found: list[Document], result: dict[str, Any], mode: Mode
) -> None:
    """The pieces against the result's own JSON, apart from the loader's code."""
    assert {piece.metadata["pages"] for piece in found} == {len(result["pages"])}
    assert {piece.metadata["schema_version"] for piece in found} == {
        result["schema_version"]
    }
    if mode == "document":
        assert [piece.page_content for piece in found] == [result["markdown"]]
    elif mode == "page":
        assert [piece.metadata["page"] for piece in found] == [
            page["number"] for page in result["pages"]
        ]
    else:
        ordered = sorted(result["elements"], key=lambda e: e["reading_order"])
        assert [
            piece.metadata["element_id"]
            for piece in found
            if "element_id" in piece.metadata
        ] == [element["id"] for element in ordered]


def accepted(servers: dict[str, str]) -> float | None:
    """The submissions that the server of the ``succeeded`` outcome has made a
    job for, by its own count, or ``None`` where its metrics are not given."""
    if not servers["metrics"]:
        return None
    said = asked(servers["metrics"], "/metrics").text
    assert "avikala_api_job_store_up 1" in said.splitlines()
    return sum(
        sample.value
        for family in text_string_to_metric_families(said)
        for sample in family.samples
        if sample.name == "avikala_api_request_seconds_count"
        and sample.labels.get("operation") == "submitDocument"
        and sample.labels.get("status") == "202"
    )


def assert_jobs_made(
    servers: dict[str, str], before: float | None, number: int
) -> None:
    now = accepted(servers)
    if before is not None and now is not None:
        assert now - before == number


# A document that is read.


@pytest.mark.parametrize("how", HOW)
@pytest.mark.parametrize("mode", MODES)
def test_the_pieces_are_those_of_the_server_s_own_result(
    servers: dict[str, str],
    submitted: Callable[[], list[str]],
    mode: Mode,
    how: str,
) -> None:
    url = servers["succeeded"]

    found = load(how, loader(url, TWO_PAGES, mode=mode))

    (job_id,) = submitted()
    assert asked(url, f"/v1/jobs/{job_id}").json()["status"] == "succeeded"
    result, expected = as_the_server_has_it(url, job_id, TWO_PAGES, mode)
    assert len(result["pages"]) == 2
    assert found == expected
    assert [piece.id for piece in found] == [piece.id for piece in expected]
    assert_the_shape_of(found, result, mode)
    for piece in found:
        assert piece.metadata["status"] == "succeeded"
        assert piece.metadata["failed_elements"] == 0
        assert job_id not in str(piece.metadata) + piece.page_content + str(piece.id)


@pytest.mark.parametrize("mode", MODES)
def test_loading_the_same_file_twice_gives_the_same_ids(
    servers: dict[str, str], submitted: Callable[[], list[str]], mode: Mode
) -> None:
    before = accepted(servers)
    reads = loader(servers["succeeded"], TWO_PAGES, mode=mode)

    first, second = reads.load(), reads.load()

    assert [piece.id for piece in first] == [piece.id for piece in second]
    assert len({piece.id for piece in first}) == len(first)
    # The first job had given its answer, so the second load made one of its own.
    assert len(set(submitted())) == 2
    assert_jobs_made(servers, before, 2)


# A document of which a part is not read.


@pytest.mark.parametrize("how", HOW)
@pytest.mark.parametrize("mode", MODES)
def test_what_a_partial_job_did_not_read_is_counted_and_named(
    servers: dict[str, str],
    submitted: Callable[[], list[str]],
    mode: Mode,
    how: str,
) -> None:
    url = servers["partial"]

    found = load(how, loader(url, TWO_PAGES, mode=mode))

    (job_id,) = submitted()
    assert asked(url, f"/v1/jobs/{job_id}").json()["status"] == "partial"
    result, expected = as_the_server_has_it(url, job_id, TWO_PAGES, mode)
    assert found == expected
    assert_the_shape_of(found, result, mode)
    failed = [e for e in result["elements"] if e["status"] == "failed"]
    assert failed
    assert sum(piece.metadata["failed_elements"] for piece in found) == len(failed)
    for piece in found:
        has_one = bool(piece.metadata["failed_elements"])
        assert piece.metadata["status"] == ("partial" if has_one else "succeeded")
    remarks = "\n".join(str(piece.metadata.get("remarks", "")) for piece in found)
    for element in failed:
        assert f"page {element['page']}, {element['id']}: not read" in remarks


# A job that fails.


def another(folder: Path) -> str:
    """A second document with the print of ``TWO_PAGES`` and bytes of its own,
    so that it has a job of its own. A blank page would not do: a worker has
    nothing to recognise on it, and its job succeeds whatever the engine
    answers."""
    path = folder / "another.pdf"
    path.write_bytes(Path(TWO_PAGES).read_bytes() + b"\n% another document\n")
    return str(path)


@pytest.mark.parametrize("how", HOW)
def test_a_failed_job_stops_the_load_with_the_contract_s_code(
    servers: dict[str, str],
    submitted: Callable[[], list[str]],
    tmp_path: Path,
    how: str,
) -> None:
    url, second = servers["failed"], another(tmp_path)

    with pytest.raises(DocumentNotReadError) as raised:
        load(how, loader(url, [TWO_PAGES, second]))

    (job_id,) = submitted()
    job = asked(url, f"/v1/jobs/{job_id}").json()
    assert job["status"] == "failed"
    assert raised.value.code == job["error"]["code"] == "processing_failed"
    assert raised.value.source == TWO_PAGES
    assert raised.value.not_read == (second,)
    assert f"job {job_id}" in raised.value.reason
    assert job["error"]["message"] in raised.value.reason


@pytest.mark.parametrize("how", HOW)
@pytest.mark.parametrize("mode", MODES)
def test_with_mark_a_failed_job_has_a_piece_and_the_next_document_is_tried(
    servers: dict[str, str],
    submitted: Callable[[], list[str]],
    tmp_path: Path,
    mode: Mode,
    how: str,
) -> None:
    url, paths = servers["failed"], [TWO_PAGES, another(tmp_path)]

    found = load(how, loader(url, paths, mode=mode, on_error="mark"))

    assert [piece.metadata["source"] for piece in found] == paths
    for piece in found:
        assert piece.page_content == "[This document was not read: processing_failed]"
        assert piece.metadata["status"] == "failed"
        assert piece.metadata["error"] == "processing_failed"
    assert len(set(submitted())) == 2
    for job_id in submitted():
        assert job_id not in str([(p.metadata, p.id) for p in found])


# A document that the server refuses, or that is not sent to it.


def refused(folder: Path, what: str) -> str:
    if what == "too many pages":
        # One more than the API's limit unless it is told another.
        return pdf(folder, "too-long.pdf", pages=501)
    return str(DOCUMENTS / what)


@pytest.mark.parametrize("how", HOW)
@pytest.mark.parametrize(
    ("what", "code"),
    [
        ("encrypted.pdf", "unreadable_document"),
        ("truncated.png", "unreadable_document"),
        ("too many pages", "too_many_pages"),
    ],
)
def test_a_document_the_server_refuses_stops_the_load_with_its_code(
    servers: dict[str, str], tmp_path: Path, what: str, code: str, how: str
) -> None:
    before = accepted(servers)

    with pytest.raises(DocumentNotReadError) as raised:
        load(how, loader(servers["succeeded"], refused(tmp_path, what)))

    assert raised.value.code == code
    assert "the server refused the document (422)" in raised.value.reason
    assert "no job was made" in raised.value.reason
    assert_jobs_made(servers, before, 0)


@pytest.mark.parametrize("mode", MODES)
def test_after_refused_documents_the_next_one_is_read(
    servers: dict[str, str], tmp_path: Path, mode: Mode
) -> None:
    before = accepted(servers)
    paths = [
        refused(tmp_path, "encrypted.pdf"),
        refused(tmp_path, "too many pages"),
        # Not a PDF by its first bytes: the loader says so and does not send it.
        refused(tmp_path, "text-named.pdf"),
        TWO_PAGES,
    ]

    found = loader(servers["succeeded"], paths, mode=mode, on_error="mark").load()

    marked, read = found[:3], found[3:]
    assert [piece.metadata["error"] for piece in marked] == [
        "unreadable_document",
        "too_many_pages",
        "unsupported_document_type",
    ]
    assert read
    for piece in read:
        assert piece.metadata["source"] == TWO_PAGES
        assert piece.metadata["status"] == "succeeded"
    assert_jobs_made(servers, before, 1)


# A job that outlasts the time the load gives it.


@pytest.mark.parametrize("how", HOW)
def test_after_a_timeout_the_same_load_continues_the_same_job(
    servers: dict[str, str],
    submitted: Callable[[], list[str]],
    tmp_path: Path,
    how: str,
) -> None:
    url = servers["succeeded"]
    # Ten pages, the most CI's workers take: their layout detection alone is far
    # longer than the time that is given.
    document = pdf(tmp_path, "long.pdf", pages=10)
    before = accepted(servers)

    with pytest.raises(DocumentNotReadError) as raised:
        load(how, loader(url, document, timeout=0.1))

    (job_id,) = submitted()
    assert raised.value.code == "timed_out"
    assert f"job {job_id}" in raised.value.reason

    found = load(how, loader(url, document))

    assert submitted() == [job_id]
    assert_jobs_made(servers, before, 1)
    result, expected = as_the_server_has_it(url, job_id, document, "page")
    assert found == expected
    assert_the_shape_of(found, result, "page")
