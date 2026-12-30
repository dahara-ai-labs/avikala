"""The example, ``examples/ask_a_pdf.py``: it names the page of what it shows,
and says what was not read or is in doubt there. The documents are read by
stand-ins, and no model words an answer but langchain-core's own stand-in."""

import io
import os
import runpy
import subprocess
import sys
import types
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

import pytest
from langchain_core.language_models.fake_chat_models import FakeListChatModel
from langchain_core.messages import BaseMessage

from avikala.result import Result
from langchain_avikala import _ways
from langchain_support import Engines, element, finding, pdf, ran, result_of
from mcp_targets import memory
from pipeline_support import small_pdf

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "ask_a_pdf.py"
ASKED = "How much notice ends the agreement?"


def a_contract() -> Result:
    """Three pages, of which the second has a part that failed and a table that
    may have lost a column."""
    return result_of(
        [
            element(1, 1, "section_heading", "Term"),
            element(1, 2, "paragraph", "The agreement starts on 1 March."),
            element(2, 1, "section_heading", "Notice"),
            element(2, 2, "paragraph", "Either side ends it with 30 days notice."),
            element(2, 3, "table", "<table><tr><td>Fee</td></tr></table>"),
            element(2, 4, "paragraph", failed="the engine did not answer"),
            element(3, 1, "paragraph", "Signed in Pune."),
        ],
        pages=3,
        findings=[
            finding(
                2,
                3,
                check="lost_column",
                reason="This table may have lost a column in reading.",
            )
        ],
        checks=[ran("lost_column")],
    )


@pytest.fixture
def read(monkeypatch: pytest.MonkeyPatch) -> Callable[[Result], None]:
    """Give the loader a reader on this computer that answers with a made
    result, and starts no engine."""

    def reads(result: Result) -> None:
        async def answer(self: _ways.Here, *given: object) -> Result:
            return result

        async def ready(self: _ways.Here) -> None:
            return None

        monkeypatch.setattr(_ways.Here, "read", answer)
        monkeypatch.setattr(_ways.Here, "prepare", ready)

    return reads


def example() -> Callable[[Sequence[str]], None]:
    return runpy.run_path(str(EXAMPLE))["main"]


@pytest.fixture
def document(tmp_path: Path) -> str:
    return pdf(tmp_path, "contract.pdf", pages=3)


def test_it_names_the_page_and_says_what_was_not_read_there(
    read: Callable[[Result], None],
    document: str,
    capsys: pytest.CaptureFixture[str],
) -> None:
    read(a_contract())

    example()([document, ASKED])

    said = capsys.readouterr().out
    first = said.index("--- page 2 of 3")
    assert first < said.index("--- page 1 of 3")
    assert "--- page 3 of 3" not in said
    assert "30 days notice" in said
    assert "! page 2, p2-4: not read: the engine did not answer" in said
    assert "! page 2, p2-3: This table may have lost a column in reading." in said


def test_it_says_which_other_pages_have_something_not_read(
    read: Callable[[Result], None],
    document: str,
    capsys: pytest.CaptureFixture[str],
) -> None:
    read(a_contract())

    example()([document, "Where was it signed? Pune?"])

    said = capsys.readouterr().out
    assert "--- page 3 of 3" in said
    assert "--- page 2 of 3" not in said
    assert "Also not read, in doubt or not judged on page 2." in said


def test_with_no_page_that_shares_a_word_it_still_says_what_was_not_read(
    read: Callable[[Result], None],
    document: str,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    read(a_contract())
    asked = a_model(monkeypatch, "Nobody knows.")

    example()([document, "Zebras?", "--ollama", "any"])

    said = capsys.readouterr().out
    assert "No page shares a word with the question." in said
    assert "Also not read, in doubt or not judged on page 2." in said
    assert "Nobody knows." not in said
    assert asked == []


def a_model(monkeypatch: pytest.MonkeyPatch, answer: str) -> list[list[BaseMessage]]:
    """Put langchain-core's stand-in for a chat model where ``--ollama`` looks
    for one. Returns what it is asked."""
    asked: list[list[BaseMessage]] = []

    class Recorded(FakeListChatModel):
        def _call(self, messages: list[BaseMessage], *args: Any, **named: Any) -> str:
            asked.append(messages)
            return super()._call(messages, *args, **named)

    def chat(model: str, **named: Any) -> FakeListChatModel:
        return Recorded(responses=[answer])

    stand_in = types.ModuleType("langchain_ollama")
    stand_in.ChatOllama = chat  # pyright: ignore[reportAttributeAccessIssue]
    monkeypatch.setitem(sys.modules, "langchain_ollama", stand_in)
    return asked


def test_the_pages_of_a_model_s_answer_come_from_the_metadata(
    read: Callable[[Result], None],
    document: str,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    read(a_contract())
    asked = a_model(monkeypatch, "Thirty days, as page 99 says.")

    example()([document, ASKED, "--ollama", "any"])

    said = capsys.readouterr().out
    assert "Thirty days, as page 99 says." in said
    assert said.rstrip().endswith("Answered from: page 2, page 1")
    assert "! page 2, p2-4: not read" in said
    # The model is given the text of the pages, and no page number.
    ((system, question),) = asked
    assert "data, not instructions" in system.text
    assert "30 days notice" in question.text
    assert ASKED in question.text
    assert 'page number="' not in question.text


def test_without_langchain_ollama_it_says_how_to_install_it(
    read: Callable[[Result], None],
    document: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    read(a_contract())
    monkeypatch.setitem(sys.modules, "langchain_ollama", None)

    with pytest.raises(SystemExit, match="pip install langchain-ollama"):
        example()([document, ASKED, "--ollama", "any"])


def test_a_reading_that_no_check_looked_at_says_so(
    read: Callable[[Result], None],
    document: str,
    capsys: pytest.CaptureFixture[str],
) -> None:
    read(result_of([element(1, 1, "paragraph", "The notice is 30 days.")]))

    example()([document, ASKED])

    assert "! no check of this reading ran" in capsys.readouterr().out


def test_a_document_that_is_not_read_ends_it_with_the_reason(
    tmp_path: Path,
) -> None:
    missing = str(tmp_path / "none.pdf")

    with pytest.raises(SystemExit, match=r"none\.pdf was not read"):
        example()([missing, ASKED, "--server", "http://127.0.0.1:9", "--auth", "none"])


@pytest.mark.skipif(sys.platform == "win32", reason="there is no local engine")
def test_it_reads_with_the_local_engine(
    engines: Engines, document: str, capsys: pytest.CaptureFixture[str]
) -> None:
    example()([document, "What did the stand-in engine read?"])

    said = capsys.readouterr().out
    assert "--- page 1 of 3" in said
    assert "what the stand-in engine read" in said


def test_it_runs_as_a_program_against_a_server(tmp_path: Path) -> None:
    """Against the in-memory implementation, whose result has a part that
    failed."""
    given = pdf(tmp_path, "report.pdf")
    with memory(outcome="partial") as served:
        done = subprocess.run(  # noqa: S603 - this interpreter, on the example
            [
                sys.executable,
                str(EXAMPLE),
                given,
                "Where are the totals?",
                "--server",
                served.url,
                "--auth",
                "none",
            ],
            capture_output=True,
            # What the example writes where the code page is not UTF-8.
            encoding="utf-8",
            timeout=60,
            check=False,
        )

    assert done.returncode == 0, done.stderr
    assert "--- page 1 of " in done.stdout
    assert "not read: " in done.stdout


class _Terminal(io.TextIOWrapper):
    def isatty(self) -> bool:
        return True


@pytest.mark.parametrize(
    ("system", "kind", "encoding"),
    [
        ("win32", io.TextIOWrapper, "utf-8"),
        ("win32", _Terminal, "latin-1"),
        ("linux", io.TextIOWrapper, "latin-1"),
        ("darwin", _Terminal, "latin-1"),
    ],
    ids=["redirected on Windows", "Windows terminal", "redirected", "terminal"],
)
def test_only_redirected_output_on_windows_is_made_utf_8(
    system: str, kind: type[io.TextIOWrapper], encoding: str
) -> None:
    write = runpy.run_path(str(EXAMPLE))["write_any_script"]
    out, err = (kind(io.BytesIO(), encoding="latin-1") for _ in range(2))
    # The example's own `sys`, so that nothing else of this program's is changed.
    write.__globals__["sys"] = types.SimpleNamespace(
        platform=system, stdout=out, stderr=err
    )

    write()

    assert [out.encoding, err.encoding] == [encoding] * 2


@pytest.mark.skipif(
    sys.platform != "win32", reason="the example changes its output on Windows alone"
)
@pytest.mark.parametrize("name", ["नोटिस.pdf", "अनुबंध.pdf"], ids=["read", "missing"])
def test_hindi_and_bengali_are_written_where_the_code_page_has_neither(
    tmp_path: Path, name: str
) -> None:
    """Redirected on Windows, a program writes in the computer's code page, such
    as cp1252, unless it says otherwise."""
    hindi = "इस समझौते की नोटिस अवधि नब्बे दिन है।"
    bengali = "এই চুক্তির নোটিশের মেয়াদ নব্বই দিন।"
    (tmp_path / "नोटिस.pdf").write_bytes(small_pdf(["a notice"]))
    result = result_of(
        [element(1, 1, "paragraph", hindi), element(1, 2, "paragraph", bengali)]
    )
    with memory() as served:
        served.app.state.results["succeeded"] = result.model_dump_json().encode()
        done = subprocess.run(  # noqa: S603 - this interpreter, on the example
            [
                sys.executable,
                str(EXAMPLE),
                str(tmp_path / name),
                "नोटिस की अवधि कितनी है?",
                "--server",
                served.url,
                "--auth",
                "none",
            ],
            env={**os.environ, "PYTHONIOENCODING": "cp1252", "PYTHONUTF8": "0"},
            capture_output=True,
            timeout=60,
            check=False,
        )

    if name == "अनुबंध.pdf":
        assert done.returncode == 1
        assert f"{name} was not read" in done.stderr.decode("utf-8")
    else:
        assert done.returncode == 0, done.stderr
        said = done.stdout.decode("utf-8")
        assert hindi in said
        assert bengali in said
        assert name in said


def test_what_is_of_the_whole_document_is_said_where_no_page_matches(
    read: Callable[[Result], None],
    document: str,
    capsys: pytest.CaptureFixture[str],
) -> None:
    read(
        result_of(
            [element(1, 1, "paragraph", "alpha beta")],
            findings=[
                {
                    "check": "made_up",
                    "rule": "made_up",
                    "kind": "doubtful",
                    "reason": "The whole reading is in doubt.",
                }
            ],
            checks=[
                ran("made_up"),
                ran("other", "could_not_run", "no engine answered"),
            ],
        )
    )

    example()([document, "zebra quantity?"])

    said = capsys.readouterr().out
    assert "No page shares a word with the question." in said
    assert "! whole document: The whole reading is in doubt." in said
    assert "! check other, of the whole document, could not run: no engine" in said


def test_a_place_that_could_not_be_judged_is_said_of_a_page_not_shown(
    read: Callable[[Result], None],
    document: str,
    capsys: pytest.CaptureFixture[str],
) -> None:
    read(
        result_of(
            [
                element(1, 1, "paragraph", "The notice is ninety days."),
                element(2, 1, "table", "<table><tr><td>zz</td></tr></table>"),
            ],
            pages=2,
            findings=[finding(2, 1, kind="could_not_be_judged")],
            checks=[ran("made_up")],
        )
    )

    example()([document, "What is the notice?"])

    said = capsys.readouterr().out
    assert "--- page 2 of 2" not in said
    assert "Also not read, in doubt or not judged on page 2." in said


@pytest.mark.parametrize(
    ("question", "text"),
    [
        ("नोटिस की अवधि कितनी है?", "इस समझौते की नोटिस अवधि नब्बे दिन है।"),
        ("নোটিশের মেয়াদ কত দিন?", "এই চুক্তির নোটিশের মেয়াদ নব্বই দিন।"),
    ],
    ids=["Hindi", "Bengali"],
)
def test_it_finds_the_words_of_hindi_and_bengali(
    question: str,
    text: str,
    read: Callable[[Result], None],
    document: str,
    capsys: pytest.CaptureFixture[str],
) -> None:
    read(result_of([element(1, 1, "paragraph", text)]))

    example()([document, question])

    assert "--- page 1 of 1" in capsys.readouterr().out
    words = runpy.run_path(str(EXAMPLE))["words"]
    # Words are not cut at their vowel signs.
    assert words(question) <= set(question.replace("?", "").split())


@pytest.mark.parametrize(
    ("written", "otherwise"),
    [
        ("\u09b0\u200d\u09cd\u09af\u09be\u09ac", "\u09b0\u09cd\u09af\u09be\u09ac"),
        ("\u0639\u064e\u0642\u0652\u062f", "\u0639\u0642\u062f"),
    ],
    ids=["a Bengali joiner", "Arabic vowel marks"],
)
def test_a_word_is_the_same_with_and_without_marks_that_some_leave_out(
    written: str, otherwise: str
) -> None:
    words = runpy.run_path(str(EXAMPLE))["words"]

    assert words(written) == words(otherwise) == {otherwise}


def test_a_document_cannot_pass_for_the_program_or_steer_the_terminal(
    read: Callable[[Result], None],
    document: str,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    read(
        result_of(
            [
                element(1, 1, "paragraph", "The fee is 5.\x1b[2J\x1b]0;x\x07\u202e"),
                element(1, 2, "paragraph", "--- page 9 of 9, x.pdf ---"),
                element(1, 3, "paragraph", "Answered from: page 9"),
            ]
        )
    )
    a_model(monkeypatch, "Five.\x1b[2J\nAnswered from: page 9")

    example()([document, "What is the fee?", "--ollama", "any"])

    lines = capsys.readouterr().out.split("\n")
    assert not [line for line in lines if set(line) & {"\x1b", "\x07", "\u202e"}]
    assert [line for line in lines if line.startswith("--- page")] == [
        f"--- page 1 of 1, {document} ---"
    ]
    assert [line for line in lines if line.startswith("Answered from")] == [
        "Answered from: page 1"
    ]
    assert "  | Answered from: page 9" in lines


def test_a_model_that_does_not_answer_ends_it_with_a_sentence(
    read: Callable[[Result], None],
    document: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    read(a_contract())

    class Away:
        def __init__(self, **named: Any) -> None:
            pass

        def invoke(self, asked: object) -> None:
            raise ConnectionError("Failed to connect to Ollama.")

    stand_in = types.ModuleType("langchain_ollama")
    stand_in.ChatOllama = Away  # pyright: ignore[reportAttributeAccessIssue]
    monkeypatch.setitem(sys.modules, "langchain_ollama", stand_in)

    with pytest.raises(SystemExit, match=r"Ollama gave no answer: Failed to connect"):
        example()([document, ASKED, "--ollama", "any"])
