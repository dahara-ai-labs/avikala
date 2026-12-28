"""The local mode (issue #338) as far as it needs no engine: when it is chosen,
one reader for all the calls of a server, their turns, the idle timeout, the
deadline, cancelling, progress and what the answer says."""

import subprocess
import sys
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

import anyio
import pytest
from mcp import Client
from mcp_types import CallToolResult

from mcp_calls import DOCUMENTS, call, texts
from mcp_readers import Readers, element, local_environment, result
from slm_ocr_mcp.local import NotReadError, open_reader
from slm_ocr_mcp.server import build_server
from slm_ocr_mcp.settings import SettingsError, load_settings

ARGUMENTS = {"file_path": "one-page.pdf"}


@pytest.fixture
def workspace(tmp_path: Path) -> Path:
    (tmp_path / "one-page.pdf").write_bytes((DOCUMENTS / "one-page.pdf").read_bytes())
    return tmp_path


def serve(
    workspace: Path,
    readers: Readers,
    run: Callable[[Client], Awaitable[None]],
    **changed: str,
) -> None:
    """``run`` with a client of a server in the local mode."""
    settings = load_settings(local_environment(str(workspace), **changed))

    async def served() -> None:
        async with Client(build_server(settings, open_reader=readers)) as client:
            await run(client)

    anyio.run(served)


def parsed(
    workspace: Path, readers: Readers, times: int = 1, **changed: str
) -> list[CallToolResult]:
    env = local_environment(str(workspace), **changed)
    return call(env, *[ARGUMENTS] * times, open_reader=readers).results


@pytest.mark.parametrize("url", ["", "local"])
def test_the_local_mode_is_chosen_by_no_url_or_local(workspace: Path, url: str) -> None:
    settings = load_settings(local_environment(str(workspace), URL=url))

    assert settings.url is None
    assert dict(settings.headers) == {}
    assert settings.idle_timeout == 600


@pytest.mark.parametrize("mode", ["gateway", "modal"])
def test_a_targets_credentials_without_its_url_stop_the_server(
    workspace: Path, mode: str
) -> None:
    with pytest.raises(SettingsError, match=r"^SLM_OCR_MCP_AUTH .*SLM_OCR_MCP_URL"):
        load_settings(local_environment(str(workspace), AUTH=mode))


def test_the_workspace_is_still_required() -> None:
    with pytest.raises(SettingsError, match="SLM_OCR_MCP_WORKSPACE is not set"):
        load_settings({})


@pytest.mark.parametrize("value", ["0", "-1", "soon", "inf"])
def test_a_wrong_idle_timeout_stops_the_server(workspace: Path, value: str) -> None:
    with pytest.raises(SettingsError, match="SLM_OCR_MCP_IDLE_TIMEOUT"):
        load_settings(local_environment(str(workspace), IDLE_TIMEOUT=value))


def test_an_answer_has_the_form_of_a_targets_without_a_job(workspace: Path) -> None:
    [answer] = parsed(workspace, Readers())

    assert not answer.is_error
    assert texts(answer) == [
        "Status: succeeded\nPages: 1\nElements: 1",
        "read here",
    ]


def test_what_was_not_read_is_said_above_the_markdown(workspace: Path) -> None:
    elements = [
        element(1, 1),
        element(2, 1, status="failed", text=None),
        element(3, 2, type="figure", text=""),
        element(4, 3, status="failed", text=None),
        element(5, 3, type="figure", text=None),
        element(6, 5, type="figure", text=""),
    ]
    [answer] = parsed(workspace, Readers(answer=result(*elements, pages=5)))

    header = texts(answer)[0]
    assert "Status: partial" in header
    assert (
        "Not read: 2 elements failed (pages 1 and 3); 3 elements have no text, "
        "such as pictures (pages 2, 3 and 5). The Markdown is without them."
    ) in header
    assert "page 1: p1-e2" in header
    assert texts(answer)[1] == "read here"


def test_one_of_each_not_read_is_said_in_the_singular(workspace: Path) -> None:
    elements = [
        element(1, 1, status="failed", text=None),
        element(2, 1, type="figure", text=""),
    ]
    [answer] = parsed(workspace, Readers(answer=result(*elements)))

    assert (
        "Not read: 1 element failed (page 1); 1 element has no text, such as a "
        "picture (page 1). The Markdown is without them."
    ) in texts(answer)[0]


def test_a_page_number_that_is_no_number_is_left_out(workspace: Path) -> None:
    elements = [element(1, "one", type="figure", text="")]
    [answer] = parsed(workspace, Readers(answer=result(*elements)))

    assert "Not read: 1 element has no text, such as a picture." in texts(answer)[0]


def test_one_reader_reads_for_every_call(workspace: Path) -> None:
    readers = Readers()

    answers = parsed(workspace, readers, times=3)

    assert [answer.is_error for answer in answers] == [False] * 3
    assert len(readers.opened) == 1


def test_the_reader_is_closed_when_the_server_ends(workspace: Path) -> None:
    readers = Readers()

    parsed(workspace, readers)

    assert readers.open == 0


def test_a_file_outside_the_workspace_is_refused_and_no_reader_is_opened(
    workspace: Path,
) -> None:
    readers = Readers()
    env = local_environment(str(workspace))

    [answer] = call(env, {"file_path": "../outside.pdf"}, open_reader=readers).results

    assert answer.is_error
    assert texts(answer) == ["../outside.pdf is outside the workspace"]
    assert readers.opened == []


def test_calls_wait_their_turn(workspace: Path) -> None:
    readers = Readers(delay=0.1)

    async def both(client: Client) -> None:
        async with anyio.create_task_group() as calls:
            for _ in range(3):
                calls.start_soon(client.call_tool, "parse_document", ARGUMENTS)

    serve(workspace, readers, both)

    assert readers.most_at_once == 1
    assert len(readers.opened) == 1


def test_an_idle_reader_is_closed_and_the_next_call_opens_one(
    workspace: Path,
) -> None:
    readers = Readers()

    async def rest(client: Client) -> None:
        await client.call_tool("parse_document", ARGUMENTS)
        assert readers.open == 1
        with anyio.fail_after(10):
            while readers.open:
                await anyio.sleep(0.01)
        await client.call_tool("parse_document", ARGUMENTS)

    serve(workspace, readers, rest, IDLE_TIMEOUT="0.05")

    assert len(readers.opened) == 2


def test_a_reader_is_not_idle_while_a_call_reads(workspace: Path) -> None:
    readers = Readers(delay=0.3)

    async def twice(client: Client) -> None:
        for _ in range(2):
            answer = await client.call_tool("parse_document", ARGUMENTS)
            assert not answer.is_error

    serve(workspace, readers, twice, IDLE_TIMEOUT="0.2")

    assert len(readers.opened) == 1


def test_a_reader_whose_engine_ended_while_idle_is_replaced(workspace: Path) -> None:
    readers = Readers()

    async def ended(client: Client) -> None:
        await client.call_tool("parse_document", ARGUMENTS)
        readers.opened[0].ended = True
        answer = await client.call_tool("parse_document", ARGUMENTS)
        assert not answer.is_error
        assert readers.opened[0].closed

    serve(workspace, readers, ended)

    assert len(readers.opened) == 2


def test_a_reader_whose_engine_ended_in_a_read_is_closed_at_once(
    workspace: Path,
) -> None:
    readers = Readers(ends_in_a_read=True)

    async def both(client: Client) -> None:
        first = await client.call_tool("parse_document", ARGUMENTS)
        assert first.is_error
        assert texts(first) == ["the engine stopped"]
        assert readers.open == 0
        second = await client.call_tool("parse_document", ARGUMENTS)
        assert not second.is_error

    serve(workspace, readers, both)


@pytest.mark.parametrize("refused", ["refused", "answer"])
def test_what_stops_a_reading_is_the_answer(workspace: Path, refused: str) -> None:
    readers = Readers()
    if refused == "refused":
        readers.refused = "why not"
    else:
        readers.answer = NotReadError("why not")

    [answer] = parsed(workspace, readers)

    assert answer.is_error
    assert texts(answer) == ["why not"]


def test_progress_is_notified_to_a_client_that_asks(workspace: Path) -> None:
    called = call(local_environment(str(workspace)), ARGUMENTS, open_reader=Readers())

    assert called.progress == [
        (0, "starting the local engine"),
        (1, "1 of 2 pages read"),
        (2, "2 of 2 pages read"),
    ]


def test_a_cancelled_call_stops_the_reading(workspace: Path) -> None:
    readers = Readers(delay=30)

    async def give_up(client: Client) -> None:
        with anyio.move_on_after(0.5):
            await client.call_tool("parse_document", ARGUMENTS)
        with anyio.fail_after(10):
            while not readers.cancelled:
                await anyio.sleep(0.01)
        # The turn was given back.
        readers.delay = 0
        with anyio.fail_after(10):
            answer = await client.call_tool("parse_document", ARGUMENTS)
        assert not answer.is_error

    serve(workspace, readers, give_up)


def test_a_reading_past_the_deadline_is_stopped(workspace: Path) -> None:
    readers = Readers(delay=30)

    [answer] = parsed(workspace, readers, TIMEOUT="0.2")

    assert answer.is_error
    assert texts(answer) == [
        "The document had not been read after 0.2 s, and the reading was stopped. "
        "Set SLM_OCR_MCP_TIMEOUT higher for a long document."
    ]
    assert readers.cancelled == 1


def test_without_the_reader_the_answer_is_the_install_command(
    workspace: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(sys.modules, "slm_ocr", None)

    [answer] = parsed(workspace, open_reader)  # type: ignore[arg-type]

    assert answer.is_error
    [text] = texts(answer)
    assert (
        "uv tool install --reinstall "
        '"slm-ocr-mcp[local] @ git+https://github.com/daharalabs/slm-ocr-pipeline.git'
        '#subdirectory=clients/mcp" --with-executables-from slm-ocr'
    ) in text
    assert "slm-ocr setup" in text


@pytest.mark.skipif(sys.platform != "win32", reason="what Windows is answered")
def test_on_windows_there_is_no_local_engine(workspace: Path) -> None:
    [answer] = parsed(workspace, open_reader)  # type: ignore[arg-type]

    assert answer.is_error
    assert "Apple-silicon Mac only" in texts(answer)[0]
    assert "SLM_OCR_MCP_URL" in texts(answer)[0]


def test_the_server_is_built_without_loading_the_reader() -> None:
    """Without the ``local`` extra there is no reader, and with it nothing of it
    is loaded before a call reads."""
    loaded = (
        "import sys, slm_ocr_mcp.cli\n"
        "print(sorted(m for m in sys.modules "
        "if m.split('.')[0] in ('slm_ocr', 'onnxruntime', 'pypdfium2')))"
    )

    done = subprocess.run(  # noqa: S603 - this interpreter and this text
        [sys.executable, "-c", loaded],
        capture_output=True,
        encoding="utf-8",
        check=True,
    )

    assert done.stdout.strip() == "[]"


def test_the_tools_description_says_it_reads_here(workspace: Path) -> None:
    async def described(client: Client) -> None:
        [tool] = (await client.list_tools()).tools
        described: Any = tool.description
        assert "on this computer" in described
        assert "job" not in described

    serve(workspace, Readers(), described)
