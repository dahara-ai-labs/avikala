"""What the loader's page, ``docs/langchain.md``, and its README on the package
index tell a reader to type is run, and what they show is what the loader gives.
The engine is a stand-in, and a server is the in-memory implementation."""

import ast
import re
import runpy
import shlex
import sys
from collections.abc import Generator
from pathlib import Path
from typing import Any

import pytest

from avikala.local.engine import DEFAULT_PROFILE, Local
from avikala.local.setup import sized
from avikala.pipeline.figure_lines import COLUMN_REASON
from langchain_avikala import DocumentNotReadError, _server
from langchain_avikala._pieces import pieces
from langchain_support import (
    Engines,
    broken_pdf,
    element,
    finding,
    pdf,
    ran,
    result_of,
)
from mcp_targets import Memory, memory

ROOT = Path(__file__).resolve().parents[3]
PAGE = ROOT / "docs" / "langchain.md"
README = ROOT / "clients" / "langchain" / "README.md"
EXAMPLE = ROOT / "clients" / "langchain" / "examples" / "ask_a_pdf.py"
ADDRESS = "https://ocr.example.com"

pytestmark = pytest.mark.skipif(
    sys.platform == "win32", reason="there is no local engine for Windows"
)


def blocks(path: Path, language: str) -> list[str]:
    """The fenced blocks of ``language``, without the indentation of a list."""
    found = re.findall(
        rf"^( *)```{language}\n(.*?)^\1```$",
        path.read_text(encoding="utf-8"),
        flags=re.MULTILINE | re.DOTALL,
    )
    return [
        "".join(line.removeprefix(indent) for line in body.splitlines(keepends=True))
        for indent, body in found
    ]


def _programs() -> list[Any]:
    # The metadata that the README shows is a Python value, not a program.
    return [
        pytest.param(block, id=f"{path.name}-{number}")
        for path in (PAGE, README)
        for number, block in enumerate(blocks(path, "python"))
        if not block.startswith("{")
    ]


@pytest.fixture
def server(monkeypatch: pytest.MonkeyPatch) -> Generator[Memory]:
    """A process that has asked no server yet, with a key, and a server."""
    monkeypatch.setenv("AVIKALA_LANGCHAIN_API_KEY", "a-made-up-key")
    monkeypatch.setattr(_server, "jobs", _server.Jobs())
    monkeypatch.setattr(_server, "PACING", _server.Pacing(first=0.05, longest=0.2))
    with memory() as served:
        yield served


@pytest.fixture
def folder(engines: Engines, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A folder with the files that the pages name."""
    for name in ("report.pdf", "march.pdf", "april.pdf"):
        pdf(tmp_path, name)
    monkeypatch.chdir(tmp_path)
    return tmp_path


def run(program: str, server: Memory, names: dict[str, Any] | None = None) -> None:
    code = compile(program.replace(ADDRESS, server.url), "docs", "exec")
    exec(code, names if names is not None else {})  # noqa: S102 - our own pages


@pytest.mark.parametrize("program", _programs())
def test_a_python_block_runs(program: str, folder: Path, server: Memory) -> None:
    run(program, server)


def _commands(path: Path) -> list[list[str]]:
    lines = "".join(blocks(path, "sh")).splitlines()
    return [shlex.split(line, comments=True) for line in lines if line]


def test_the_commands_of_the_example_run(
    folder: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    asked = [words for words in _commands(PAGE) if EXAMPLE.name in words]
    assert [words[:3] for words in asked] == [["uv", "run", "python"]]
    (fetched,) = [words for words in _commands(PAGE) if words[0] == "curl"]
    assert fetched[-1].endswith(f"/main/{EXAMPLE.relative_to(ROOT).as_posix()}")

    runpy.run_path(str(EXAMPLE))["main"](asked[0][4:])

    said = capsys.readouterr().out
    assert said.strip()


@pytest.mark.parametrize("path", [PAGE, README], ids=lambda path: path.name)
def test_the_install_lines_name_this_package(path: Path) -> None:
    added = [words for words in _commands(path) if words[:2] == ["uv", "add"]]
    assert ["uv", "add", "langchain-avikala"] in added


@pytest.mark.parametrize("path", [PAGE, README], ids=lambda path: path.name)
def test_the_size_of_the_download_is_the_pins(path: Path) -> None:
    # What `avikala setup` fetches: the engine, the default recogniser and the
    # layout model.
    local = Local()
    recogniser = local.pins.recognisers[DEFAULT_PROFILE]
    files = [local.pins.engine, recogniser.weights, recogniser.projector]
    sizes = [file.size for file in [*files, *local.layout_files]]
    assert None not in sizes
    total = sized(sum(size or 0 for size in sizes))

    assert f"it will download, {total}" in path.read_text(encoding="utf-8")


def _slugs(path: Path) -> set[str]:
    """The anchors that GitHub gives the headings of a Markdown file."""
    written = path.read_text(encoding="utf-8")
    text = re.sub(r"^```.*?^```", "", written, flags=re.MULTILINE | re.DOTALL)
    return {
        re.sub(r"[^\w\- ]", "", heading.lower()).replace(" ", "-")
        for heading in re.findall(r"^#+ (.+)$", text, flags=re.M)
    }


@pytest.mark.parametrize("path", [PAGE, README], ids=lambda path: path.name)
def test_a_link_into_the_repository_is_to_what_is_there(path: Path) -> None:
    links = re.findall(
        r"https://(?:github\.com/daharalabs/avikala/(?:blob|tree)"
        r"|raw\.githubusercontent\.com/daharalabs/avikala)/main/"
        r"([^)#\s]*)(?:#([^)\s]+))?",
        path.read_text(encoding="utf-8"),
    )

    assert links
    for target, anchor in links:
        assert (ROOT / target).exists(), target
        if anchor:
            assert anchor in _slugs(ROOT / target), f"{target}#{anchor}"


def test_every_code_of_a_document_that_is_not_read_is_listed() -> None:
    source = ROOT / "clients" / "langchain" / "src" / "langchain_avikala"
    given = {
        code
        for module in source.glob("*.py")
        for code in re.findall(
            r'(?:NotRead|_no_result|_Again)\(\s*(?:job_id,\s*)?"([a-z_]+)"',
            module.read_text(encoding="utf-8"),
        )
    }
    contract = (ROOT / "contracts" / "openapi.yaml").read_text(encoding="utf-8")
    table = PAGE.read_text(encoding="utf-8").partition("| Code | What happened |")[2]
    # The codes are the first cells of the rows.
    rows = table.partition("\n\n")[0].splitlines()
    cells = " ".join(row.split("|")[1] for row in rows if row.startswith("|"))
    listed = set(re.findall(r"`([a-z_]+)`", cells))

    assert given <= listed, given - listed
    assert all(code in given or code in contract for code in listed)


# What the pages show is what the loader gives.


def _shown() -> tuple[str, dict[str, Any]]:
    """The piece of the second page of the made-up document that the pages
    describe."""
    result = result_of(
        [
            element(1, 1, "title", "Service agreement"),
            element(2, 1, "section_heading", "Fees"),
            element(
                2,
                2,
                "table",
                "<table><tr><td>Item</td><td>Amount</td></tr>"
                "<tr><td>Set-up</td><td>400</td></tr></table>",
                label="table",
            ),
            element(
                2, 3, "paragraph", failed="the response was cut off at the token limit"
            ),
        ],
        pages=2,
        findings=[finding(2, 2, check="lost_column", reason=COLUMN_REASON)],
        checks=[ran("lost_column")],
    )
    result = result.model_copy(
        update={"pages": [p.model_copy(update={"height": 792}) for p in result.pages]}
    )
    second = pieces(result, source="agreement.pdf", sha="0" * 64, mode="page")[1]
    return second.page_content, second.metadata


def test_the_documentation_s_piece_is_what_the_loader_gives() -> None:
    text, metadata = _shown()
    shown_text, shown_remarks = blocks(PAGE, "text")

    assert shown_text.strip() == text.strip()
    assert shown_remarks.strip() == metadata["remarks"]
    said = PAGE.read_text(encoding="utf-8")
    assert "Its `status` is `partial`, `failed_elements` is 1, `findings` is 1" in said
    assert (metadata["status"], metadata["failed_elements"]) == ("partial", 1)
    assert (metadata["findings"], metadata["checks"]) == (1, "done")


def test_the_readme_s_piece_is_what_the_loader_gives() -> None:
    text, metadata = _shown()
    (shown_text,) = blocks(README, "text")
    (shown,) = [b for b in blocks(README, "python") if b.startswith("{")]
    described = ast.literal_eval(shown)

    assert shown_text.strip() == text.strip()
    assert described.pop("document_sha256") == "…"
    assert described == {k: v for k, v in metadata.items() if k != "document_sha256"}


# The documented way of storing (C410).


def _stored(names: dict[str, Any]) -> dict[str, set[str]]:
    """The documents' SHA-256 in the store, by source."""
    found: dict[str, set[str]] = {}
    for held in names["vector_store"].store.values():
        metadata = held["metadata"]
        found.setdefault(metadata["source"], set()).add(metadata["document_sha256"])
    return found


def _storing() -> tuple[str, str]:
    """The block of the page that stores: its set-up, and the load and index."""
    (block,) = [b for b in blocks(PAGE, "python") if "index(\n" in b]
    set_up, mark, again = block.partition("record_manager.create_schema()\n")
    assert mark
    return set_up + mark, again


@pytest.mark.parametrize("on_error", ["mark", "raise"])
def test_storing_keeps_what_was_stored_of_a_document_that_cannot_be_read(
    on_error: str, folder: Path, server: Memory
) -> None:
    set_up, load_and_index = _storing()
    assert ', on_error="mark"' in load_and_index
    names: dict[str, Any] = {}
    run(set_up + load_and_index, server, names)
    before = _stored(names)
    assert set(before) == {"march.pdf", "april.pdf"}
    # One file changes, and the other can no longer be read.
    pdf(folder, "march.pdf", pages=2)
    broken_pdf(folder, "april.pdf")

    if on_error == "mark":
        run(load_and_index, server, names)

        after = _stored(names)
        assert after["april.pdf"] == before["april.pdf"]
        assert after["march.pdf"] != before["march.pdf"]
        assert len(after["march.pdf"]) == 1
    else:
        with pytest.raises(DocumentNotReadError):
            run(load_and_index.replace(', on_error="mark"', ""), server, names)

        assert _stored(names) == before


def test_storing_the_same_documents_again_writes_nothing(
    folder: Path, server: Memory
) -> None:
    set_up, load_and_index = _storing()
    names: dict[str, Any] = {}
    run(set_up + load_and_index, server, names)
    ids = set(names["vector_store"].store)

    run(load_and_index, server, names)

    assert set(names["vector_store"].store) == ids
