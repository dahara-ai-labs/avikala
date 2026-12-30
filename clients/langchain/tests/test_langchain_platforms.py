"""What a load does that may differ from one computer to another, and runs on
all of them: CI runs it on Linux and on Windows."""

import asyncio
from pathlib import Path

import pytest

from langchain_avikala import AvikalaLoader, _server
from langchain_support import pdf
from mcp_targets import memory


@pytest.fixture(autouse=True)
def process(monkeypatch: pytest.MonkeyPatch) -> None:
    """A process that has asked no server yet."""
    monkeypatch.setattr(_server, "jobs", _server.Jobs())


@pytest.mark.parametrize(
    "how", ["load", "aload"], ids=["load-holding-it-up", "aload-on-it"]
)
def test_a_load_through_a_server_works_from_a_selector_loop(
    tmp_path: Path, how: str
) -> None:
    """Windows has two kinds of event loop, and a program may have chosen the one
    that is not its default. ``aload`` asks the server from that loop; ``load``
    holds it up, and asks from a loop of the system's default kind on a thread of
    its own."""

    async def read(url: str) -> int:
        loader = AvikalaLoader(pdf(tmp_path, "a.pdf"), server=url, auth="none")
        return len(loader.load() if how == "load" else await loader.aload())

    with memory() as served:
        found = asyncio.run(read(served.url), loop_factory=asyncio.SelectorEventLoop)

    assert found


@pytest.mark.parametrize("ending", [b"", b"\n", b"\r\n"], ids=["none", "lf", "crlf"])
def test_a_credential_s_file_may_end_its_line_as_any_system_does(
    tmp_path: Path, ending: bytes
) -> None:
    file = tmp_path / "key"
    file.write_bytes(b"a-made-up-key" + ending)

    access = _server.access(
        {"AVIKALA_LANGCHAIN_API_KEY_FILE": str(file)},
        "https://ocr.example.com",
        "gateway",
    )

    assert access.headers == {"Authorization": "Bearer a-made-up-key"}
