"""``AvikalaLoader`` reading on this computer, with stand-ins (C401, C407,
C409, C412, C413, C417)."""

import asyncio
import hashlib
import logging
import os
import pickle
import sys
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from langchain_core.document_loaders import Blob
from langchain_core.documents import Document

from avikala.local.engine import Local
from avikala.pipeline.layout import Region
from avikala.pipeline.models import ModelFile
from avikala.pipeline.parsing import ParseOutcome, Pipeline
from avikala.pipeline.settings import read_options
from avikala.result import (
    SCHEMA_VERSION,
    Check,
    CheckState,
    Finding,
    FindingKind,
)
from langchain_avikala import (
    AvikalaLoader,
    DocumentNotReadError,
    LoaderSetupError,
    _engine,
)
from langchain_support import MODES, Engines, broken_pdf, element, pdf, result_of
from local_engine_support import READ
from pipeline_support import StandInLayout, small_pdf

NOT_ON_WINDOWS = pytest.mark.skipif(
    sys.platform == "win32", reason="there is no local engine for Windows"
)


def sha_of(path: str) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def load(*arguments: Any, **named: Any) -> list[Document]:
    return AvikalaLoader(*arguments, **named).load()


def test_a_document_is_read_page_by_page_by_default(
    engines: Engines, tmp_path: Path
) -> None:
    path = pdf(tmp_path, "report.pdf", pages=2)

    first, second = load(path)

    assert first.page_content == f"{READ}\n"
    assert first.metadata == {
        "source": path,
        "document_sha256": sha_of(path),
        "mode": "page",
        "schema_version": SCHEMA_VERSION,
        "pages": 2,
        "page": 1,
        "page_width": 200.0,
        "page_height": 200.0,
        "page_unit": "point",
        "status": "succeeded",
        "failed_elements": 0,
        "elements_without_text": 0,
        "findings": 0,
        "not_judged": 0,
        "checks": "done",
        "checks_named": "lost_column",
        "dates": 0,
        "dates_unsure": 0,
        "dates_open": 0,
        "script": "Latin",
        "scripts": "Latin",
        "tables": 0,
        "pictures": 0,
        "charts": 0,
        "characters": len(READ),
        "personal_left_out": 0,
        "document_dates": 0,
        "document_dates_unsure": 0,
        "document_dates_open": 0,
    }
    assert second.metadata["page"] == 2
    assert len(engines.started) == 1


@pytest.mark.parametrize("mode", MODES)
def test_each_mode_reads_the_document(
    engines: Engines, tmp_path: Path, mode: str
) -> None:
    path = pdf(tmp_path, "report.pdf", pages=2)

    found = load(path, mode=mode)

    assert len(found) == (1 if mode == "document" else 2)
    assert all(READ in piece.page_content for piece in found)
    assert [piece.metadata["mode"] for piece in found] == [mode] * len(found)


def test_the_source_is_the_path_as_it_was_given(
    engines: Engines, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pdf(tmp_path, "report.pdf")
    monkeypatch.chdir(tmp_path)

    sources = [
        piece.metadata["source"] for piece in load(["./report.pdf", Path("report.pdf")])
    ]

    assert sources == ["./report.pdf", "report.pdf"]


def test_a_blob_is_read_from_its_bytes_or_its_file(
    engines: Engines, tmp_path: Path
) -> None:
    path = pdf(tmp_path, "report.pdf")
    data = Path(path).read_bytes()
    held = Blob.from_data(data, metadata={"source": "mail://7/attachment.pdf"})
    with_path = Blob.from_data(data, path="named.pdf")
    on_disk = Blob.from_path(path)
    renamed = Blob.from_path(path, metadata={"source": "the report"})

    found = load([held, with_path, on_disk, renamed])

    assert [piece.metadata["source"] for piece in found] == [
        "mail://7/attachment.pdf",
        "named.pdf",
        path,
        "the report",
    ]
    assert {piece.metadata["document_sha256"] for piece in found} == {sha_of(path)}


def test_sources_are_taken_once_and_read_at_every_load(
    engines: Engines, tmp_path: Path
) -> None:
    paths = [pdf(tmp_path, "a.pdf"), pdf(tmp_path, "b.pdf")]
    loader = AvikalaLoader(path for path in paths)

    first = loader.load()

    assert [piece.metadata["source"] for piece in first] == paths
    assert loader.load() == first
    assert pickle.loads(pickle.dumps(loader)).load() == first  # noqa: S301 - ours


def test_no_source_gives_no_piece(engines: Engines) -> None:
    assert load([]) == []
    assert not engines.started


@pytest.mark.parametrize(
    ("given", "error", "says"),
    [
        ("https://example.org/a.pdf", ValueError, "downloads nothing"),
        ("file:///a.pdf", ValueError, "downloads nothing"),
        (["a.pdf", "s3://bucket/a.pdf"], ValueError, "downloads nothing"),
        (Blob.from_path("https://example.org/a.pdf"), ValueError, "downloads"),
        (Blob.from_data(b"%PDF-"), ValueError, "name its source"),
        (Blob.from_data(b"%PDF-", metadata={"source": 7}), ValueError, "source"),
        (b"%PDF-1.7", TypeError, "Blob"),
        ([None], TypeError, "Blob"),
        (7, TypeError, "Blob"),
    ],
)
def test_what_is_no_document_is_refused_at_once(
    given: Any, error: type[Exception], says: str
) -> None:
    with pytest.raises(error, match=says):
        AvikalaLoader(given)


@pytest.mark.parametrize(
    ("address", "shown"),
    [
        ("https://example.org/a.pdf", "https://example.org/a.pdf"),
        ("https://example.org/a.pdf?token=SECRET", "https://example.org/a.pdf"),
        ("https://example.org/a.pdf#SECRET", "https://example.org/a.pdf"),
        ("https://SECRET:SECRET@example.org/a.pdf", "https://..."),
        ("https://SECRET@example.org/a.pdf", "https://..."),
        ("https://u:SEC?RET@example.org/a.pdf", "https://..."),
        ("https://u:SEC/RET@example.org/a.pdf", "https://..."),
    ],
)
def test_a_refused_address_is_said_without_what_is_secret(
    address: str, shown: str
) -> None:
    for given in (address, Blob.from_path(address)):
        with pytest.raises(ValueError, match="downloads nothing") as raised:
            AvikalaLoader(given)

        assert str(raised.value).startswith(f"{shown} is an address")
        assert "SEC" not in str(raised.value)


@pytest.mark.parametrize(
    ("address", "shown"),
    [
        (" https://SECRET@example.org/a.pdf", " https://..."),
        ("\n\thttps://example.org/a.pdf?token=SECRET", "\n\thttps://example.org/a.pdf"),
        ('"https://u:SECRET@example.org/a.pdf"', '"https://...'),
        ("'HTTPS://example.org/a.pdf?sig=SECRET'", "'HTTPS://example.org/a.pdf"),
        ("\ufeff<https://SECRET@example.org>", "\ufeff<https://..."),
        # What `pathlib` makes of an address, on POSIX and on Windows.
        (Path("https://u:SECRET@example.org/a.pdf"), "https://..."),
        (
            Path("http://example.org/a.pdf?token=SECRET"),
            str(Path("http:/example.org/a.pdf")),
        ),
        (Path(" https://SECRET@example.org/a.pdf"), " https://..."),
        (
            Path("s3://bucket/a.pdf?X-Amz-Signature=SECRET"),
            str(Path("s3:/bucket/a.pdf")),
        ),
        ("https:\\u:SECRET@example.org\\a.pdf", "https://..."),
    ],
    ids=[
        "space",
        "newline",
        "quoted",
        "single quoted",
        "bracketed",
        "Path with a password",
        "Path with a query",
        "Path with a space",
        "Path of a bucket",
        "Windows Path",
    ],
)
def test_an_address_is_refused_however_it_is_dressed(
    address: str | Path, shown: str
) -> None:
    for given in (address, Blob.from_path(str(address))):
        with pytest.raises(ValueError, match="downloads nothing") as raised:
            AvikalaLoader(given)

        said = str(raised.value)
        assert "SECRET" not in said
        assert said.startswith(f"{shown} is an address")


@pytest.mark.parametrize(
    "name",
    [
        "C:\\scans\\a.pdf",
        "c:/scans/a.pdf",
        "C://scans/a.pdf",
        "\\\\server\\share\\a.pdf",
        " leading space.pdf",
        '"quoted".pdf',
        "http.pdf",
        "https-notes/a.pdf",
        "report: final.pdf",
        "notes:/a.pdf",
        "a folder/https:/a.pdf",
        "minutes 10:30/a.pdf",
    ],
)
def test_a_path_that_is_no_address_is_taken(name: str) -> None:
    AvikalaLoader(name)


@pytest.mark.parametrize(
    "given",
    [
        ["a.pdf", "a.pdf"],
        ["a.pdf", Path("a.pdf")],
        ["a.pdf", "b.pdf", Blob.from_data(b"%PDF-", metadata={"source": "b.pdf"})],
    ],
    ids=["twice", "as a Path", "as a Blob s source"],
)
def test_a_source_given_twice_is_refused(given: list[Any]) -> None:
    with pytest.raises(ValueError, match="given twice"):
        AvikalaLoader(given)


@pytest.mark.parametrize(
    "named",
    [
        {"mode": "section"},
        {"on_error": "ignore"},
        {"timeout": 0},
        {"timeout": -1.0},
        {"timeout": float("nan")},
        {"timeout": float("inf")},
    ],
)
def test_a_wrong_setting_is_refused_at_once(named: dict[str, Any]) -> None:
    with pytest.raises(ValueError, match=next(iter(named))):
        AvikalaLoader("a.pdf", **named)


# Files are looked at before anything is read.


def missing(folder: Path) -> str:
    return str(folder / "absent.pdf")


def a_folder(folder: Path) -> str:
    return str(folder)


def a_pipe(folder: Path) -> str:
    """A file that is no regular one, which to open would wait for a writer."""
    path = folder / "pipe"
    os.mkfifo(path)
    return str(path)


def not_a_path(folder: Path) -> str:
    return "a\0.pdf"


def too_large(folder: Path) -> str:
    path = folder / "large.pdf"
    with path.open("wb") as written:
        written.write(b"%PDF-1.7\n")
        written.truncate(100 * 1024 * 1024 + 1)  # Without writing the zeros.
    return str(path)


def text_file(folder: Path) -> str:
    path = folder / "notes.pdf"
    path.write_bytes(b"plain text")
    return str(path)


REFUSED: list[tuple[Callable[[Path], str], str]] = [
    (missing, "cannot_open"),
    (a_folder, "cannot_open"),
    (a_pipe, "cannot_open"),
    (not_a_path, "cannot_open"),
    (too_large, "document_too_large"),
    (text_file, "unsupported_document_type"),
]


@pytest.mark.parametrize(("make", "code"), REFUSED)
def test_a_file_that_cannot_be_taken_fails_before_any_is_read(
    engines: Engines, tmp_path: Path, make: Callable[[Path], str], code: str
) -> None:
    good, bad, last = pdf(tmp_path, "a.pdf"), make(tmp_path), pdf(tmp_path, "c.pdf")

    with pytest.raises(DocumentNotReadError) as raised:
        load([good, bad, last])

    error = raised.value
    assert (error.source, error.code) == (bad, code)
    assert error.not_read == (good, last)
    assert code in str(error)
    assert good in str(error)
    assert not engines.started


@pytest.mark.parametrize(("make", "code"), REFUSED)
def test_a_file_that_cannot_be_taken_has_a_marked_piece_in_its_place(
    engines: Engines, tmp_path: Path, make: Callable[[Path], str], code: str
) -> None:
    good, bad, last = pdf(tmp_path, "a.pdf"), make(tmp_path), pdf(tmp_path, "c.pdf")

    first, failed, third = load([good, bad, last], on_error="mark")

    assert [first.metadata["source"], third.metadata["source"]] == [good, last]
    assert failed.page_content == f"[This document was not read: {code}]"
    assert failed.metadata["source"] == bad
    assert failed.metadata["status"] == "failed"
    assert failed.metadata["error"] == code
    assert failed.metadata["remarks"]
    # The bytes are known where the file could be opened.
    opened = code in {"document_too_large", "unsupported_document_type"}
    assert ("document_sha256" in failed.metadata) == opened
    if opened:
        assert failed.metadata["document_sha256"] == sha_of(bad)
    assert not set(failed.metadata) & {"failed_elements", "findings", "checks"}


def a_device(folder: Path) -> str:
    return os.devnull


@pytest.mark.parametrize(
    ("make", "code"),
    [
        (missing, "cannot_open"),
        (a_folder, "cannot_open"),
        pytest.param(
            a_pipe,
            "cannot_open",
            marks=pytest.mark.skipif(sys.platform == "win32", reason="no mkfifo"),
        ),
        (a_device, "cannot_open"),
        (not_a_path, "cannot_open"),
        (too_large, "document_too_large"),
        (text_file, "unsupported_document_type"),
    ],
)
def test_a_load_through_a_server_looks_at_the_file_first(
    tmp_path: Path, make: Callable[[Path], str], code: str
) -> None:
    """On every system: Windows has no other way to read. Nothing listens at the
    address, so that a file that were sent would end the load."""
    nobody = "http://127.0.0.1:9"

    (piece,) = load(make(tmp_path), server=nobody, auth="none", on_error="mark")

    assert piece.metadata["error"] == code


def test_a_blob_that_cannot_be_taken_is_said_too(engines: Engines) -> None:
    (piece,) = load(
        Blob.from_data("words", metadata={"source": "words"}), on_error="mark"
    )

    assert piece.metadata["error"] == "unsupported_document_type"
    assert piece.metadata["document_sha256"] == hashlib.sha256(b"words").hexdigest()


def test_a_document_past_the_contract_s_limit_is_read_here(
    engines: Engines, tmp_path: Path
) -> None:
    path = tmp_path / "large.pdf"
    data = small_pdf(["large"])
    # A comment after the end, which a reader of the file passes over.
    path.write_bytes(data + b"%" + b"x" * (11 * 1024 * 1024) + b"\n%%EOF\n")

    (piece,) = load(path)

    assert piece.metadata["status"] == "succeeded"


# A document that could not be read.


@pytest.mark.parametrize("how", ["load", "aload"])
def test_by_default_the_load_stops_and_names_what_was_not_read(
    engines: Engines, tmp_path: Path, how: str
) -> None:
    first, second = pdf(tmp_path, "a.pdf"), broken_pdf(tmp_path, "b.pdf")
    third, fourth = pdf(tmp_path, "c.pdf"), pdf(tmp_path, "d.pdf")
    loader = AvikalaLoader([first, second, third, fourth])
    given: list[Document] = []

    def read() -> None:
        if how == "load":
            given.extend(loader.lazy_load())
        else:

            async def every() -> None:
                async for piece in loader.alazy_load():
                    given.append(piece)

            asyncio.run(every())

    with pytest.raises(DocumentNotReadError) as raised:
        read()

    error = raised.value
    assert (error.source, error.code) == (second, "unreadable_document")
    assert error.not_read == (third, fourth)
    assert error.reason
    assert [piece.metadata["source"] for piece in given] == [first]
    again = pickle.loads(pickle.dumps(error))  # noqa: S301 - ours
    assert (str(again), again.not_read) == (str(error), error.not_read)


@pytest.mark.parametrize("mode", MODES)
def test_with_mark_the_others_are_read_and_one_piece_says_why_not(
    engines: Engines, tmp_path: Path, mode: str
) -> None:
    first, third = pdf(tmp_path, "a.pdf"), pdf(tmp_path, "c.pdf")
    second = broken_pdf(tmp_path, "b.pdf")

    found = load([first, second, third], mode=mode, on_error="mark")

    assert [piece.metadata["source"] for piece in found] == [first, second, third]
    failed = found[1]
    assert failed.metadata == {
        "source": second,
        "document_sha256": sha_of(second),
        "mode": mode,
        "status": "failed",
        "error": "unreadable_document",
        "remarks": "the PDF does not parse, or needs a password",
        "dates": 0,
        "dates_open": 1,
        "document_dates": 0,
        "document_dates_open": 1,
    }
    assert len({piece.id for piece in found}) == 3
    assert len(engines.started) == 1


def test_a_document_that_is_partly_read_is_given_marked(
    engines: Engines, local: Local, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # A region away from the page's print, which is then in no region.
    below = Region(label="text", box=(0, 400, 500, 500), score=1.0, order=0)
    monkeypatch.setattr(
        _engine, "installed", lambda: (local, StandInLayout({1: [below]}))
    )

    (page,) = load(pdf(tmp_path, "a.pdf"))

    assert page.metadata["status"] == "partial"
    assert page.metadata["failed_elements"] == 1
    assert "p1-2: not read: print here is in no region" in str(page.metadata["remarks"])
    assert "[Print p1-2 on page 1: not read]" in page.page_content
    # The engine's log is kept, as something was not read.
    assert list(local.directory.glob("engine-*.log"))


def test_one_warning_for_each_document_with_something_not_read(
    engines: Engines, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    good, bad = pdf(tmp_path, "a.pdf"), broken_pdf(tmp_path, "b.pdf")

    with caplog.at_level(logging.WARNING, "langchain_avikala"):
        load([good, bad], on_error="mark")

    (warning,) = [r for r in caplog.records if r.name == "langchain_avikala"]
    assert bad in warning.getMessage()
    assert "unreadable_document" in warning.getMessage()


def test_the_warning_gives_numbers_and_no_text(
    engines: Engines,
    local: Local,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    below = Region(label="text", box=(0, 400, 500, 500), score=1.0, order=0)
    monkeypatch.setattr(
        _engine, "installed", lambda: (local, StandInLayout({1: [below]}))
    )
    path = pdf(tmp_path, "a.pdf")

    with caplog.at_level(logging.WARNING, "langchain_avikala"):
        load(path, mode="element")

    (warning,) = [r for r in caplog.records if r.name == "langchain_avikala"]
    said = warning.getMessage()
    assert path in said
    assert "1 part could not be read" in said
    assert READ not in said


def test_the_traceback_of_a_fault_is_logged_without_its_message(
    engines: Engines,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    # Not written in the lines that raise: a traceback quotes those.
    words = "words of the document"

    async def fails_in_here(*arguments: object, **named: object) -> None:
        try:
            raise KeyError(words)
        except KeyError as error:
            raise RuntimeError(words) from error

    monkeypatch.setattr("avikala.pipeline.parsing.Pipeline.parse", fails_in_here)
    path = pdf(tmp_path, "a.pdf")

    with caplog.at_level(logging.DEBUG, "langchain_avikala"):
        load(path, on_error="mark")

    (warning,) = [r for r in caplog.records if r.name == "langchain_avikala"]
    assert warning.exc_info is not None
    assert "fails_in_here" in caplog.text
    assert "RuntimeError" in caplog.text
    assert "words of the document" not in caplog.text


def test_a_fault_of_the_reader_is_one_document_s(
    engines: Engines, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def fail(*arguments: object, **named: object) -> None:
        raise RuntimeError("a fault with words of the document")

    monkeypatch.setattr("avikala.pipeline.parsing.Pipeline.parse", fail)
    paths = [pdf(tmp_path, "a.pdf"), pdf(tmp_path, "b.pdf")]

    found = load(paths, on_error="mark")
    with pytest.raises(DocumentNotReadError) as raised:
        load(paths)

    assert [piece.metadata["error"] for piece in found] == ["processing_failed"] * 2
    assert found[0].metadata["remarks"] == "the reader failed (RuntimeError)"
    assert isinstance(raised.value.__cause__, RuntimeError)
    assert raised.value.not_read == (paths[1],)


# What would fail every document raises, whatever `on_error` is.


def not_set_up(local: Local) -> Local:
    next(local.directory.rglob("model.gguf")).unlink()
    return local


def another_platform(local: Local) -> Local:
    return replace(local, pins=replace(local.pins, platform=("Plan9", "mips")))


@pytest.mark.parametrize(
    ("spoil", "says"),
    [
        pytest.param(not_set_up, "avikala setup", marks=NOT_ON_WINDOWS),
        (another_platform, "Plan9"),
    ],
)
def test_without_a_reader_on_this_computer_every_load_raises(
    stand_ins: Engines,
    local: Local,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    spoil: Callable[[Local], Local],
    says: str,
) -> None:
    spoilt = spoil(local)
    monkeypatch.setattr(_engine, "installed", lambda: (spoilt, StandInLayout({})))

    with pytest.raises(LoaderSetupError, match=says):
        load(pdf(tmp_path, "a.pdf"), on_error="mark")

    assert not stand_ins.started


@pytest.mark.parametrize("on_error", ["raise", "mark"])
def test_where_the_local_engine_does_not_run_a_load_is_refused_before_any_file(
    stand_ins: Engines,
    local: Local,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    on_error: str,
) -> None:
    elsewhere = another_platform(local)
    monkeypatch.setattr(_engine, "installed", lambda: (elsewhere, None))
    loader = AvikalaLoader(missing(tmp_path), on_error=on_error)  # pyright: ignore[reportArgumentType]

    with pytest.raises(LoaderSetupError, match=r"on this computer.*Plan9.*server="):
        loader.load()
    with pytest.raises(LoaderSetupError):
        asyncio.run(loader.aload())

    assert not stand_ins.started


@pytest.mark.skipif(sys.platform == "darwin", reason="a Mac may run the engine")
@pytest.mark.parametrize("how", ["load", "aload"])
def test_on_this_computer_a_load_says_to_name_a_server(
    tmp_path: Path, how: str
) -> None:
    """With nothing stood in: what somebody on Windows or Linux is told."""
    loader = AvikalaLoader(pdf(tmp_path, "a.pdf"), on_error="mark")

    with pytest.raises(LoaderSetupError) as raised:
        loader.load() if how == "load" else asyncio.run(loader.aload())

    said = str(raised.value)
    assert "there is a local engine for an Apple-silicon Mac only" in said
    assert "name it with server= (and auth=)" in said


def test_without_the_layout_model_every_load_raises(
    engines: Engines,
    local: Local,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    absent = ModelFile(name="model.onnx", sha256="0" * 64, size=1)
    spoilt = replace(local, layout_files=(absent,))
    monkeypatch.setattr(_engine, "installed", lambda: (spoilt, None))
    monkeypatch.setenv("AVIKALA_MODELS_DIR", str(tmp_path / "models"))

    with pytest.raises(LoaderSetupError, match="avikala setup"):
        load(pdf(tmp_path, "a.pdf"), on_error="mark")

    assert not engines.started


def test_an_engine_that_does_not_start_raises(
    engines: Engines, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("STANDIN_MODE", "exit")

    with pytest.raises(LoaderSetupError, match="stopped while it started"):
        load(pdf(tmp_path, "a.pdf"), on_error="mark")


def test_a_setting_of_the_environment_changes_nothing(
    engines: Engines, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A document cannot leave the computer because of a setting that nobody
    remembers (C404)."""
    given: list[object] = []

    def watched(environ: object, **named: Any) -> object:
        given.append(environ)
        return read_options({}, **named)

    monkeypatch.setattr(_engine, "read_options", watched)
    for name, value in {
        "AVIKALA_MAX_PAGES": "1",
        "AVIKALA_ENGINE_URL": "https://example.org",
        "AVIKALA_PROFILE": "qwen3.5-4b",
        "AVIKALA_SHAPE": "single-stage",
        "AVIKALA_LANGCHAIN_URL": "https://example.org",
    }.items():
        monkeypatch.setenv(name, value)

    first, second = load(pdf(tmp_path, "a.pdf", pages=2))

    assert first.page_content == f"{READ}\n"
    assert second.metadata["status"] == "succeeded"
    assert len(engines.started) == 1
    assert given == [{}]


def test_a_file_that_goes_before_its_turn_is_not_read(
    engines: Engines, tmp_path: Path
) -> None:
    first, second = pdf(tmp_path, "a.pdf"), pdf(tmp_path, "b.pdf")
    found = AvikalaLoader([first, second], on_error="mark").lazy_load()
    next(found)

    Path(second).unlink()
    (failed,) = found

    assert failed.metadata["error"] == "cannot_open"
    assert "document_sha256" not in failed.metadata


@pytest.mark.parametrize(
    ("changed", "code"),
    [
        (b"no longer a PDF", "unsupported_document_type"),
        (None, "document_too_large"),
        (small_pdf(["another document"]), None),
    ],
    ids=["another type", "grown too large", "another document"],
)
def test_a_file_that_changes_before_its_turn_is_checked_again(
    engines: Engines, tmp_path: Path, changed: bytes | None, code: str | None
) -> None:
    first, second = pdf(tmp_path, "a.pdf"), pdf(tmp_path, "b.pdf")
    found = AvikalaLoader([first, second], on_error="mark").lazy_load()
    next(found)

    if changed is None:
        with Path(second).open("r+b") as written:
            written.truncate(100 * 1024 * 1024 + 1)
    else:
        Path(second).write_bytes(changed)
    (piece,) = found

    assert piece.metadata.get("error") == code
    assert piece.metadata["document_sha256"] == sha_of(second)
    if code == "document_too_large":
        # Refused by the loader itself, which reads no more than the limit: not
        # by the pipeline, whose reason would give what was read as the size.
        assert piece.metadata["remarks"] == "the document is more than 100 MiB"


def test_a_path_of_bytes_is_no_source() -> None:
    class Bytes(os.PathLike[bytes]):
        def __fspath__(self) -> bytes:
            return b"a.pdf"

    with pytest.raises(TypeError, match="Blob"):
        AvikalaLoader(Bytes())  # pyright: ignore[reportArgumentType]


def test_checks_that_did_not_finish_are_warned_of(
    engines: Engines,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    parse = Pipeline.parse

    async def unfinished(self: Pipeline, data: bytes) -> ParseOutcome:
        outcome = await parse(self, data)
        assert outcome.result is not None
        check = Check(id="totals", state=CheckState.INCOMPLETE, why="Some of them.")
        result = outcome.result.model_copy(update={"checks": (check,)})
        return replace(outcome, result=result)

    monkeypatch.setattr(Pipeline, "parse", unfinished)

    with caplog.at_level(logging.WARNING, "langchain_avikala"):
        load(pdf(tmp_path, "a.pdf"))

    (warning,) = [r for r in caplog.records if r.name == "langchain_avikala"]
    assert "not every check could finish" in warning.getMessage()


def test_the_warning_counts_what_is_of_the_whole_document_once(
    engines: Engines,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    parse = Pipeline.parse

    async def latin(self: Pipeline, data: bytes) -> ParseOutcome:
        outcome = await parse(self, data)
        assert outcome.result is not None
        found = Finding(
            check="language_script",
            rule="latin_only",
            kind=FindingKind.DOUBTFUL,
            reason="Latin letters.",
        )
        result = outcome.result.model_copy(update={"findings": (found,)})
        return replace(outcome, result=result)

    monkeypatch.setattr(Pipeline, "parse", latin)

    with caplog.at_level(logging.WARNING, "langchain_avikala"):
        found = load(pdf(tmp_path, "a.pdf", pages=3))

    assert [piece.metadata["findings"] for piece in found] == [1, 1, 1]
    (warning,) = [r for r in caplog.records if r.name == "langchain_avikala"]
    assert "1 doubt about what was read" in warning.getMessage()


# The types of the pictures that stand in a page header or footer.
OF_FURNITURE = {"header_image": "page_header", "footer_image": "page_footer"}


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize(
    ("labels", "warned", "told"),
    [
        (["image", "image"], None, "2 pictures found; what they show is not read"),
        (["image"], None, "1 picture found; what it shows is not read"),
        (["header_image"], None, "1 picture found"),
        (["footer_image"], None, "1 picture found"),
        (["aside_text"], None, "1 picture found"),
        (["seal"], None, "1 picture found"),
        (["chart"], "1 chart was not read, so its numbers are missing", None),
        (
            ["chart", "image", "chart"],
            "2 charts were not read, so their numbers are missing",
            "1 picture found",
        ),
    ],
)
def test_a_picture_is_no_warning_and_a_chart_is_one(
    engines: Engines,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    mode: str,
    labels: list[str],
    warned: str | None,
    told: str | None,
) -> None:
    parse = Pipeline.parse
    figures = [
        element(1, n, OF_FURNITURE.get(label, "figure"), label=label)
        for n, label in enumerate(labels, 1)
    ]

    async def with_figures(self: Pipeline, data: bytes) -> ParseOutcome:
        return replace(await parse(self, data), result=result_of(figures))

    monkeypatch.setattr(Pipeline, "parse", with_figures)

    with caplog.at_level(logging.INFO, "langchain_avikala"):
        found = load(pdf(tmp_path, "a.pdf"), mode=mode)

    # The metadata counts both, whatever is logged.
    assert sum(p.metadata["elements_without_text"] for p in found) == len(labels)
    said = {
        level: [
            r.getMessage()
            for r in caplog.records
            if r.name == "langchain_avikala" and r.levelno == level
        ]
        for level in (logging.WARNING, logging.INFO)
    }
    for level, expected in ((logging.WARNING, warned), (logging.INFO, told)):
        assert len(said[level]) == (expected is not None)
        assert all(expected in one for one in said[level] if expected)


def test_a_part_that_is_no_picture_and_came_back_empty_is_warned_of(
    engines: Engines,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    parse = Pipeline.parse
    empty = result_of([element(1, 1, "paragraph"), element(1, 2, "paragraph", "Read.")])

    async def with_an_empty_part(self: Pipeline, data: bytes) -> ParseOutcome:
        return replace(await parse(self, data), result=empty)

    monkeypatch.setattr(Pipeline, "parse", with_an_empty_part)

    with caplog.at_level(logging.INFO, "langchain_avikala"):
        load(pdf(tmp_path, "a.pdf"))

    (warning,) = [r for r in caplog.records if r.name == "langchain_avikala"]
    assert warning.levelno == logging.WARNING
    assert "1 part came back without text" in warning.getMessage()


def test_a_place_that_no_check_could_judge_is_warned_of(
    engines: Engines,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    parse = Pipeline.parse

    async def not_judged(self: Pipeline, data: bytes) -> ParseOutcome:
        outcome = await parse(self, data)
        assert outcome.result is not None
        found = Finding(
            check="lost_column",
            rule="columns",
            kind=FindingKind.COULD_NOT_BE_JUDGED,
            reason="Too large.",
            page=1,
        )
        result = outcome.result.model_copy(update={"findings": (found,)})
        return replace(outcome, result=result)

    monkeypatch.setattr(Pipeline, "parse", not_judged)

    with caplog.at_level(logging.WARNING, "langchain_avikala"):
        load(pdf(tmp_path, "a.pdf"))

    (warning,) = [r for r in caplog.records if r.name == "langchain_avikala"]
    assert "1 place could not be judged by a check" in warning.getMessage()
    assert "doubt" not in warning.getMessage()
