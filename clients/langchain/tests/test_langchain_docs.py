"""What the loader's page, ``docs/langchain.md``, and its README on the package
index tell a reader to type is run, and what they show is what the loader gives.
The engine is a stand-in, and a server is the in-memory implementation."""

import ast
import json
import os
import re
import runpy
import shlex
import subprocess
import sys
import threading
from collections.abc import Generator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest
from langchain_core import indexing
from langchain_core.embeddings import DeterministicFakeEmbedding

from avikala.document_kind import DocumentKind, Kind
from avikala.local.engine import DEFAULT_PROFILE, Local
from avikala.local.setup import sized
from avikala.pipeline.cli import _parser  # pyright: ignore[reportPrivateUsage]
from avikala.pipeline.figure_lines import COLUMN_REASON
from avikala.result import Result
from langchain_avikala import DocumentNotReadError, _server, _ways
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
def folder(stand_ins: Engines, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A folder with the files that the pages name."""
    for name in ("report.pdf", "march.pdf", "april.pdf"):
        pdf(tmp_path, name)
    kinds(tmp_path, {"march.pdf.json": "invoice", "april.pdf.json": "not_known"})
    monkeypatch.chdir(tmp_path)
    return tmp_path


def kinds(folder: Path, given: dict[str, Kind]) -> None:
    """``kinds.json``, as ``avikala kind --json`` writes it."""
    answers = [
        {"file": file}
        | DocumentKind(
            document_kind=kind, probability=0.9, by="model", version="kind-made-up"
        ).model_dump(mode="json")
        for file, kind in given.items()
    ]
    (folder / "kinds.json").write_text(json.dumps(answers), encoding="utf-8")


def run(program: str, server: Memory, names: dict[str, Any] | None = None) -> None:
    code = compile(program.replace(ADDRESS, server.url), "docs", "exec")
    exec(code, names if names is not None else {})  # noqa: S102 - our own pages


def _reads_here(program: str) -> bool:
    """Whether the program makes a loader with no server, which reads with this
    computer's engine."""
    return any(
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "AvikalaLoader"
        and not any(named.arg == "server" for named in node.keywords)
        for node in ast.walk(ast.parse(program))
    )


@pytest.mark.parametrize("program", _programs())
def test_a_python_block_runs(
    program: str, folder: Path, server: Memory, request: pytest.FixtureRequest
) -> None:
    if _reads_here(program):
        request.getfixturevalue("engines")

    run(program, server)


@pytest.mark.usefixtures("engines")
def test_every_piece_gets_the_kind_of_its_document_or_not_known(
    folder: Path, server: Memory, capsys: pytest.CaptureFixture[str]
) -> None:
    [program] = [b for b in blocks(PAGE, "python") if "kinds.json" in b]
    pdf(folder, "march.pdf", pages=3)

    def kinds_of_pieces() -> list[tuple[object, object]]:
        names: dict[str, Any] = {}
        run(program, server, names)
        return [
            (piece.metadata["source"], piece.metadata.get("document_kind"))
            for piece in names["pieces"]
        ]

    expected = [("march.pdf", "invoice")] * 3 + [("april.pdf", "not_known")]
    assert kinds_of_pieces() == expected
    assert "no answer" not in capsys.readouterr().out

    # The model ended before the second result, whose document cannot be opened.
    kinds(folder, {"march.pdf.json": "invoice"})
    (folder / "april.pdf").unlink()
    assert kinds_of_pieces() == expected
    assert capsys.readouterr().out == ("april.pdf.json: avikala kind gave no answer\n")


def test_the_commands_for_the_kinds_are_the_program_s_and_leave_nothing_old() -> None:
    [block] = [b for b in blocks(PAGE, "sh") if "kinds.json" in b]
    [program] = [b for b in blocks(PAGE, "python") if "kinds.json" in b]
    names: dict[str, Any] = {}
    exec(program.split("answers =")[0], names)  # noqa: S102 - our own page
    removed, *commands = [shlex.split(line) for line in block.splitlines()]
    asked = commands.pop()
    assert asked[-2:] == [">", "kinds.json"]

    parser = _parser(Local())
    parsed = [parser.parse_args(words[1:]) for words in commands]
    kind = parser.parse_args(asked[1:-2])

    assert {words[0] for words in [*commands, asked]} == {"avikala"}
    # Each document has a result of its own, all of them asked about by the
    # names that the program looks for.
    assert {str(p.file): str(p.output) for p in parsed} == names["results"]
    assert len(set(names["results"].values())) == len(parsed)
    assert asked[1] == "kind"
    assert kind.json
    assert kind.results == list(names["results"].values())
    # A parse that fails leaves what was at its output.
    assert removed == ["rm", "-f", *kind.results, "kinds.json"]


def _commands(path: Path) -> list[list[str]]:
    lines = "".join(blocks(path, "sh")).splitlines()
    return [shlex.split(line, comments=True) for line in lines if line]


def test_the_commands_of_the_example_run(
    engines: Engines, folder: Path, capsys: pytest.CaptureFixture[str]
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
        r"https://(?:github\.com/dahara-ai-labs/avikala/(?:blob|tree)"
        r"|raw\.githubusercontent\.com/dahara-ai-labs/avikala)/main/"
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
    on_error: str, engines: Engines, folder: Path, server: Memory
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
    engines: Engines, folder: Path, server: Memory
) -> None:
    set_up, load_and_index = _storing()
    names: dict[str, Any] = {}
    run(set_up + load_and_index, server, names)
    ids = set(names["vector_store"].store)

    run(load_and_index, server, names)

    assert set(names["vector_store"].store) == ids


# The documented way of storing keeps what it has, however many pieces a
# document has: `index()` works in batches, of 100 by default.


def _long_documents(monkeypatch: pytest.MonkeyPatch) -> None:
    """Give the loader a reader that finds 150 pages in every document."""
    result = result_of(
        [element(page, 1, "paragraph", f"line {page}") for page in range(1, 151)],
        pages=150,
    )

    async def answer(self: _ways.Here, *given: object) -> Result:
        return result

    async def ready(self: _ways.Here) -> None:
        return None

    monkeypatch.setattr(_ways.Here, "read", answer)
    monkeypatch.setattr(_ways.Here, "prepare", ready)


def _counted(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    """What each call of ``index()`` says it did."""
    said: list[dict[str, Any]] = []
    index = indexing.index

    def counted(*arguments: Any, **named: Any) -> Any:
        said.append(dict(index(*arguments, **named)))
        return said[-1]

    monkeypatch.setattr(indexing, "index", counted)
    return said


def _embedding_fails_from(monkeypatch: pytest.MonkeyPatch, call: int) -> None:
    calls: list[int] = []
    embed = DeterministicFakeEmbedding.embed_documents

    def failing(self: DeterministicFakeEmbedding, texts: list[str]) -> Any:
        calls.append(len(texts))
        if len(calls) >= call:
            raise RuntimeError("the embedding service is down")
        return embed(self, texts)

    monkeypatch.setattr(DeterministicFakeEmbedding, "embed_documents", failing)


def test_a_long_document_loaded_again_is_neither_added_nor_deleted(
    folder: Path, server: Memory, monkeypatch: pytest.MonkeyPatch
) -> None:
    _long_documents(monkeypatch)
    said = _counted(monkeypatch)
    set_up, load_and_index = _storing()
    names: dict[str, Any] = {}
    run(set_up + load_and_index, server, names)
    ids = set(names["vector_store"].store)
    assert len(ids) == 300
    said.clear()

    run(load_and_index, server, names)

    assert said
    assert sum(done["num_added"] + done["num_deleted"] for done in said) == 0
    assert sum(done["num_skipped"] for done in said) == 300
    assert set(names["vector_store"].store) == ids


@pytest.mark.parametrize("call", [1, 2])
def test_a_failing_embedding_leaves_the_old_pieces_of_the_document(
    call: int, folder: Path, server: Memory, monkeypatch: pytest.MonkeyPatch
) -> None:
    _long_documents(monkeypatch)
    set_up, load_and_index = _storing()
    names: dict[str, Any] = {}
    run(set_up + load_and_index, server, names)
    before = _stored(names)
    pdf(folder, "march.pdf", pages=2)
    pdf(folder, "april.pdf", pages=3)
    _embedding_fails_from(monkeypatch, call)

    with pytest.raises(RuntimeError, match="embedding service is down"):
        run(load_and_index, server, names)

    after = _stored(names)
    # Where the first document's embedding went through, it is the new one, and
    # the other is as it was: each is stored whole, or not at all.
    assert after["april.pdf"] == before["april.pdf"]
    assert (after["march.pdf"] == before["march.pdf"]) == (call == 1)
    assert len(names["vector_store"].store) == 300


# What the chains and retrievers see is sent to LangSmith while tracing is on.

_TRACED = """
import sys
from avikala.result import Result
from langchain_avikala import _ways
from langchain_support import element, result_of

result = result_of([element(1, 1, "paragraph", "The notice is thirty days.")])


async def answer(self, *given):
    return result


async def ready(self):
    return None


_ways.Here.read, _ways.Here.prepare = answer, ready
exec(compile(sys.argv[1], "docs", "exec"), {})
from langchain_core.tracers.langchain import wait_for_all_tracers
import langsmith.run_trees

wait_for_all_tracers()
langsmith.run_trees.get_cached_client().flush()
"""


@pytest.fixture
def langsmith_stand_in() -> Generator[tuple[str, list[str]]]:
    """A server that takes what LangSmith would, and the paths it was sent."""
    asked: list[str] = []

    class Taking(BaseHTTPRequestHandler):
        def answer(self) -> None:
            self.rfile.read(int(self.headers.get("Content-Length") or 0))
            asked.append(self.path)
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", "2")
            self.end_headers()
            self.wfile.write(b"{}")

        do_GET = do_POST = do_PATCH = answer  # noqa: N815 - the handler's names

        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            pass

    served = ThreadingHTTPServer(("127.0.0.1", 0), Taking)
    thread = threading.Thread(target=served.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{served.server_port}", asked
    finally:
        served.shutdown()
        thread.join()
        served.server_close()


@pytest.mark.parametrize("in_the_block", [True, False], ids=["in", "without"])
def test_the_documented_block_keeps_a_retrieval_from_langsmith(
    in_the_block: bool,
    langsmith_stand_in: tuple[str, list[str]],
    tmp_path: Path,
) -> None:
    address, asked = langsmith_stand_in
    (block,) = [b for b in blocks(PAGE, "python") if "tracing_context" in b]
    off = "with langsmith.tracing_context(enabled=False):"
    assert off in block
    if not in_the_block:
        block = block.replace(off, "if True:")
    pdf(tmp_path, "report.pdf")
    env = {
        name: value
        for name, value in os.environ.items()
        if not name.startswith(("LANGSMITH", "LANGCHAIN"))
        and not name.lower().endswith("_proxy")
    }
    env |= {
        "LANGSMITH_TRACING": "true",
        "LANGSMITH_ENDPOINT": address,
        "LANGSMITH_API_KEY": "a-made-up-key",
        "NO_PROXY": "*",
        "PYTHONPATH": os.pathsep.join(
            str(ROOT / folder / "tests") for folder in ("clients/langchain", "core")
        ),
    }

    done = subprocess.run(  # noqa: S603 - this interpreter, on our own page
        [sys.executable, "-c", _TRACED, block],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )

    assert done.returncode == 0, done.stderr
    uploads = [path for path in asked if "/runs" in path]
    assert bool(uploads) != in_the_block, asked


def test_the_documented_search_names_a_document_that_was_not_read(
    engines: Engines, folder: Path, server: Memory
) -> None:
    [program] = [b for b in blocks(PAGE, "python") if "filter=lambda" in b]
    pdf(folder, "march.pdf", pages=2)
    broken_pdf(folder, "april.pdf")
    names: dict[str, Any] = {}

    run(program, server, names)

    found = {(p.metadata["source"], p.metadata.get("page")) for p in names["found"]}
    assert found == {("march.pdf", 2)}
    assert names["unread"] == ["april.pdf"]
