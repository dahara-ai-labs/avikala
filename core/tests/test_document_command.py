"""``--html`` and ``--docx``, of ``avikala parse`` and ``avikala export``."""

import json
from pathlib import Path

import pytest

from avikala.pipeline import cli, document_command
from avikala.pipeline.documents import DocumentError
from avikala.result import Result
from document_export_support import docx_words, parts, visible, words
from engine_server_support import Answer, Asked, engine_server, reads
from export_support import element, failed, result
from pipeline_support import small_pdf


def saved(tmp_path: Path, source: Result) -> str:
    path = tmp_path / "result.json"
    path.write_text(source.model_dump_json(), encoding="utf-8")
    return str(path)


def run(arguments: list[str]) -> int:
    try:
        return cli.main(arguments)
    except SystemExit as stopped:
        code = stopped.code
    assert isinstance(code, int)
    return code


def a_result() -> Result:
    return result(
        element("Title of it", kind="title", text_format=None),
        failed(element_id="p1-2", order=1),
    )


def test_a_saved_result_gives_an_html_and_a_word_file(tmp_path: Path) -> None:
    page, word = tmp_path / "out.html", tmp_path / "out.docx"

    code = run(
        [
            "export",
            saved(tmp_path, a_result()),
            "--html",
            str(page),
            "--docx",
            str(word),
        ]
    )

    assert code == 0
    assert "Title of it" in visible(page.read_text(encoding="utf-8"))
    assert "<title>result</title>" in page.read_text(encoding="utf-8")
    assert "Title" in docx_words(word.read_bytes())


@pytest.mark.parametrize(
    ("flag", "name", "why"),
    [
        ("--html", "out.txt", ".html"),
        ("--docx", "out.doc", ".docx"),
    ],
)
def test_a_file_of_another_name_is_a_wrong_command_line(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    flag: str,
    name: str,
    why: str,
) -> None:
    out = tmp_path / name

    assert run(["export", saved(tmp_path, a_result()), flag, str(out)]) == 2
    assert why in capsys.readouterr().err
    assert not out.exists()


def test_nothing_asked_for_is_a_wrong_command_line(tmp_path: Path) -> None:
    assert run(["export", saved(tmp_path, a_result())]) == 2


def test_a_file_that_cannot_be_written_exits_1_and_the_other_is_written(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    word = tmp_path / "out.docx"
    gone = tmp_path / "none" / "out.html"

    code = run(
        [
            "export",
            saved(tmp_path, a_result()),
            "--html",
            str(gone),
            "--docx",
            str(word),
        ]
    )

    assert code == 1
    assert word.is_file()
    assert "Title of it" not in capsys.readouterr().err


def read(number: int, asked: Asked) -> Answer:
    return reads(f"text {number}")


def parse(tmp_path: Path, base_url: str, *more: str) -> int:
    document = tmp_path / "scan.pdf"
    document.write_bytes(small_pdf(["one page"]))
    return run(
        [
            "parse",
            str(document),
            "--engine-url",
            base_url,
            "--model",
            "m",
            "--profile",
            "glm-ocr",
            "--shape",
            "single-stage",
            "--output",
            str(tmp_path / "result.json"),
            *more,
        ]
    )


def test_a_parse_writes_the_files_beside_its_result(tmp_path: Path) -> None:
    page, word = tmp_path / "out.html", tmp_path / "out.docx"
    with engine_server(read) as server:
        code = parse(
            tmp_path,
            server.base_url,
            "--html",
            str(page),
            "--docx",
            str(word),
            "--language",
            "hindi",
            "--page-breaks",
        )

    assert code == 0
    written = page.read_text(encoding="utf-8")
    assert '<html lang="hi">' in written
    assert "<title>scan</title>" in written
    assert "text" in words(visible(written))
    assert (
        b"<dc:language>hi</dc:language>"
        in parts(word.read_bytes())["docProps/core.xml"]
    )
    assert json.loads((tmp_path / "result.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize(
    "more",
    [
        ["--html", "result.json.html", "--markdown", "result.json.html"],
        ["--docx", "a.docx", "--output", "a.docx"],
        ["--page-breaks"],
    ],
)
def test_one_file_is_not_written_over_another(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, more: list[str]
) -> None:
    monkeypatch.chdir(tmp_path)

    assert parse(tmp_path, "http://127.0.0.1:1", *more) == 2


def test_the_pictures_of_a_document_are_put_into_the_files(tmp_path: Path) -> None:
    source = result(
        element("", kind="figure", text_format=None, element_id="p1-1"),
    )
    page = tmp_path / "out.html"
    said: list[str] = []

    complete = document_command.write_with_pictures(
        document_command.Asked(html=page, docx=None, page_breaks=False),
        source,
        small_pdf(["one page"]),
        said.append,
        title="t",
    )

    assert complete
    assert not said
    assert "data:image/png;base64," in page.read_text(encoding="utf-8")


def test_a_picture_that_cannot_be_cut_is_said_and_the_file_is_written(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuses(*_: object, **__: object) -> None:
        raise DocumentError("the document cannot be opened")

    monkeypatch.setattr(document_command, "save_figures", refuses)
    source = result(element("", kind="figure", text_format=None, element_id="p1-1"))
    page = tmp_path / "out.html"
    said: list[str] = []

    complete = document_command.write_with_pictures(
        document_command.Asked(html=page, docx=None, page_breaks=False),
        source,
        small_pdf(["one page"]),
        said.append,
        title="t",
    )

    assert not complete
    assert "A picture on page 1 was not read." in page.read_text(encoding="utf-8")
    assert said == [
        "avikala: the pictures are not in the file: the document cannot be opened"
    ]


def test_more_than_a_file_takes_exits_1(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("avikala.pipeline.document_export.MAX_CHARACTERS", 3)
    page = tmp_path / "out.html"

    assert run(["export", saved(tmp_path, a_result()), "--html", str(page)]) == 1
    assert "characters" in capsys.readouterr().err
    assert not page.exists()
