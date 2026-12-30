"""The LangChain loader through the gateway on kind: over TLS, with the private
authority of ``just kind-secrets`` and an API key, both given to it by the names
of their files. Run with ``just kind-test``, after ``just kind-up``, ``just
kind-secrets`` and ``just kind-deploy``.

The name has it run with the gateway's other tests, after them.

The engine is the simulator, which answers with what it is sent: this shows that
the loader's way through the gateway works, and nothing of how well a document
is recognised.
"""

import hashlib
import logging
import os
import re
import traceback
from pathlib import Path

import pytest
from langchain_core.documents import Document

from avikala.result import Result
from avikala_kube import api_keys, kind_secrets
from gateway_support import CA, api_key, client, forwarded, traces
from kind_jobs import (
    api_client,
    assert_succeeded,
    drained,
    second_page,
    two_pages,
)
from kind_support import scale, unfinished, wait_until
from langchain_avikala import AvikalaLoader, LoaderSetupError, _server
from langchain_avikala._pieces import pieces
from langchain_text_check import assert_the_text_is_the_result_s

pytestmark = pytest.mark.kubernetes

_CLIENT = "contract"
# Above a worker's start and the job together.
_TIMEOUT = 300.0


@pytest.fixture(scope="module", autouse=True)
def one_of_each(scaled_by_hand: None) -> None:
    """One API, one engine and one worker, ready; no job of an earlier test; and
    a gateway that asks for a key and takes this client's."""
    for app in ("api", "engine", "worker"):
        scale(f"deployment/{app}", 1)
    wait_until("the job stream to be empty", drained, 600)
    with client(None) as bare, client(_CLIENT) as keyed:

        def in_force() -> bool | None:
            answers = [
                asked.get("/v1/jobs/no-such-job").status_code for asked in (bare, keyed)
            ]
            return True if answers == [401, 404] else None

        wait_until("the gateway to ask for a key and take one", in_force, 180)


@pytest.fixture(autouse=True)
def settings(monkeypatch: pytest.MonkeyPatch) -> None:
    """The loader's own settings and nothing else of the environment's: the
    private authority by the name of its file, and no job of another test's."""
    for name in list(os.environ):
        if name.startswith("AVIKALA_LANGCHAIN_") or name.lower().endswith("_proxy"):
            monkeypatch.delenv(name)
    monkeypatch.setenv("AVIKALA_LANGCHAIN_CA_FILE", str(CA))
    monkeypatch.setattr(_server, "jobs", _server.Jobs())


def _assert_no_key(said: str, *keys: str) -> None:
    """``said`` holds none of ``keys``, in any form. Not compared in the assert
    itself, which would print what was said."""
    found = any(trace in said for key in keys for trace in traces(key))
    assert not found, "an API key was written"


def test_the_loader_reads_a_document_over_tls_with_an_api_key(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    key_file = kind_secrets.key_file(kind_secrets.DIRECTORY, _CLIENT)
    monkeypatch.setenv("AVIKALA_LANGCHAIN_API_KEY_FILE", str(key_file))
    document = tmp_path / "two-pages.pdf"
    document.write_bytes(two_pages())
    source = str(document)

    with forwarded() as url, caplog.at_level(logging.DEBUG):
        loader = AvikalaLoader(source, server=url, auth="gateway", timeout=_TIMEOUT)
        found: list[Document] = loader.load()

    _assert_no_key(caplog.text + str(found), api_key(_CLIENT))
    [job_id] = [
        match[1]
        for record in caplog.records
        if record.name == "langchain_avikala"
        and (match := re.fullmatch(r"job (\S+): submitted", record.getMessage()))
    ]
    # The job's result as the API itself gives it, past the gateway.
    with api_client() as api:
        job = api.get(f"/v1/jobs/{job_id}").json()
        assert_succeeded(api, job)
        answer = api.get(f"/v1/jobs/{job_id}/result")
    # The text against the result's own JSON, with none of the loader's code.
    assert_the_text_is_the_result_s(found, answer.json(), "page")
    result = Result.model_validate_json(answer.content)
    sha = hashlib.sha256(document.read_bytes()).hexdigest()
    expected = pieces(result, source=source, sha=sha, mode="page")
    assert [piece.metadata["page"] for piece in found] == [1, 2]
    assert [piece.metadata["status"] for piece in found] == ["succeeded"] * 2
    # Not compared in the assert itself, which would print both: the simulator's
    # answers are its images, as text.
    same = found == expected
    assert same, "the pieces are not those of the job's own result"


def test_with_a_key_the_gateway_does_not_take_the_loader_says_so(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """The gateway refuses a key it does not know before the API, so that no job
    is made, and no document could be read with it."""
    wrong = api_keys.new_key()
    key_file = tmp_path / "wrong-key"
    key_file.write_text(wrong + "\n", encoding="utf-8")
    monkeypatch.setenv("AVIKALA_LANGCHAIN_API_KEY_FILE", str(key_file))
    # Small, so that it is all sent before the gateway's answer (issue #217).
    document = tmp_path / "page.pdf"
    document.write_bytes(second_page())

    with forwarded() as url, caplog.at_level(logging.DEBUG):
        loader = AvikalaLoader(
            str(document), server=url, auth="gateway", on_error="mark"
        )
        with pytest.raises(LoaderSetupError) as raised:
            loader.load()

    said = "".join(traceback.format_exception(raised.value))
    _assert_no_key(said + repr(raised.value) + caplog.text, wrong)
    assert "refused the credentials (401)" in str(raised.value)
    assert "no job was made" in str(raised.value)
    assert unfinished() == (0, 0)
