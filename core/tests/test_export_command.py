"""``--tables`` and ``--tables-csv``, of ``avikala parse`` and ``avikala
tables``."""

import importlib.util
from importlib.machinery import ModuleSpec
from pathlib import Path

import pytest

from avikala.pipeline import cli
from avikala.result import Result
from engine_server_support import Answer, Asked, engine_server, reads
from export_support import element, failed, html, of_tables, result
from pipeline_support import small_pdf
from xlsx_reader import read_xlsx

SUM = html(["a", "1.00"], ["b", "2.00"], ["Total", "4.00"])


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


def test_a_saved_result_gives_a_workbook_and_csv_files(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source = result(failed(element_id="p1-1"))
    out = tmp_path / "out.xlsx"
    folder = tmp_path / "csv"

    code = run(
        [
            "tables",
            saved(tmp_path, source),
            "--tables",
            str(out),
            "--tables-csv",
            str(folder),
        ]
    )

    assert code == 0
    assert list(read_xlsx(out.read_bytes())) == [
        "Tables",
        "Findings",
        "Left out",
        "As read",
    ]
    assert sorted(path.name for path in folder.iterdir()) == [
        "findings.csv",
        "tables.csv",
    ]
    said = capsys.readouterr()
    assert said.out == ""
    assert said.err == "avikala: tables written: 0, not read: 1\n"


def test_findings_do_not_change_the_exit_status_and_guards_are_counted(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source = of_tables(SUM, html(["=1+1"]))

    code = run(
        ["tables", saved(tmp_path, source), "--tables-csv", str(tmp_path / "csv")]
    )

    assert code == 0
    assert capsys.readouterr().err == (
        "avikala: tables written: 2, not read: 0\n"
        "avikala: 1 cell of the CSV files was given an apostrophe, so that a "
        "spreadsheet takes it for text; guarded.csv lists them\n"
    )


@pytest.mark.parametrize(
    "arguments",
    [[], ["--tables", "out.csv"], ["--tables", "out"]],
)
def test_a_wrong_command_line_exits_2(
    tmp_path: Path, arguments: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(["tables", saved(tmp_path, of_tables(SUM)), *arguments]) == 2
    assert ".xlsx" in capsys.readouterr().err


def test_a_folder_that_holds_files_is_left_alone(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    folder = tmp_path / "csv"
    folder.mkdir()
    (folder / "table-009.csv").write_text("of an earlier document")

    code = run(["tables", saved(tmp_path, of_tables(SUM)), "--tables-csv", str(folder)])

    assert code == 1
    assert "not empty" in capsys.readouterr().err
    assert [path.name for path in folder.iterdir()] == ["table-009.csv"]


def test_a_folder_that_cannot_be_read_exits_1(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def refused(path: Path) -> None:
        raise PermissionError(13, "Permission denied")

    source = saved(tmp_path, of_tables(SUM))
    folder = tmp_path / "csv"
    folder.mkdir()
    monkeypatch.setattr(Path, "iterdir", refused)

    code = run(["tables", source, "--tables-csv", str(folder)])

    assert code == 1
    assert "cannot be read: Permission denied" in capsys.readouterr().err


@pytest.mark.parametrize("path", ["result.json", "missing.json"])
def test_a_result_that_cannot_be_read_exits_1(
    tmp_path: Path, path: str, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "result.json").write_text('{"words": "of the document"}')

    code = run(["tables", str(tmp_path / path), "--tables", str(tmp_path / "o.xlsx")])

    assert code == 1
    said = capsys.readouterr().err
    assert said.startswith("avikala: ")
    assert "words" not in said
    assert not (tmp_path / "o.xlsx").exists()


def test_a_text_too_long_for_excel_stops_nothing_and_is_said(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "out.xlsx"
    folder = tmp_path / "csv"
    source = of_tables(html(["secret" * 6000]), SUM)

    code = run(
        [
            "tables",
            saved(tmp_path, source),
            "--tables",
            str(out),
            "--tables-csv",
            str(folder),
        ]
    )

    assert code == 0
    assert "Table 2" in read_xlsx(out.read_bytes())
    assert (folder / "table-001.csv").read_text("utf-8-sig").count("secret") == 6000
    said = capsys.readouterr().err
    assert (
        "avikala: 1 text is not in the .xlsx file: its Left out sheet lists it\n"
        in said
    )
    assert "secret" not in said


@pytest.mark.parametrize("failing", ["xlsx", "csv"])
def test_a_format_that_cannot_be_written_does_not_stop_the_other(
    tmp_path: Path, failing: str, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "out.xlsx"
    folder = tmp_path / "csv"
    if failing == "xlsx":
        out = tmp_path / "no" / "out.xlsx"
    else:
        folder.write_text("")

    code = run(
        [
            "tables",
            saved(tmp_path, of_tables(SUM)),
            "--tables",
            str(out),
            "--tables-csv",
            str(folder),
        ]
    )

    assert code == 1
    assert capsys.readouterr().err.startswith("avikala: ")
    assert (folder / "tables.csv" if failing == "xlsx" else out).exists()


@pytest.mark.parametrize("command", ["tables", "parse"])
def test_without_the_excel_extra_nothing_is_done(
    tmp_path: Path,
    command: str,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    find_spec = importlib.util.find_spec

    def without_xlsxwriter(name: str) -> ModuleSpec | None:
        return None if name == "xlsxwriter" else find_spec(name)

    monkeypatch.setattr(importlib.util, "find_spec", without_xlsxwriter)
    arguments = ["--tables", str(tmp_path / "out.xlsx")]
    if command == "parse":
        # Before the document is read or the engine asked.
        arguments += [
            "--engine-url",
            "http://127.0.0.1:9/v1",
            "--model",
            "m",
            "--profile",
            "glm-ocr",
        ]

    code = run([command, str(tmp_path / "not-there"), *arguments])

    assert code == 1
    assert "excel extra" in capsys.readouterr().err


def whole_page(number: int, asked: Asked) -> Answer:
    return reads("| a | b |\n|---|---|\n| 1 | 2 |")


def parse(tmp_path: Path, base_url: str, *more: str) -> int:
    document = tmp_path / "document.pdf"
    document.write_bytes(small_pdf(["page one"]))
    return run(
        [
            "parse",
            str(document),
            "--engine-url",
            base_url,
            "--model",
            "test/recogniser",
            "--profile",
            "glm-ocr",
            "--shape",
            "single-stage",
            "--output",
            str(tmp_path / "result.json"),
            *more,
        ]
    )


def test_a_parse_writes_the_tables_beside_its_result(tmp_path: Path) -> None:
    out = tmp_path / "out.xlsx"

    with engine_server(whole_page) as engine:
        code = parse(tmp_path, engine.base_url, "--tables", str(out))

    assert code == 0
    assert (tmp_path / "result.json").exists()
    index = read_xlsx(out.read_bytes())["Tables"]
    assert "not read: a table inside the text of a whole page" in {
        value for row in index.rows() for value in row
    }


def test_tables_that_cannot_be_written_leave_the_result(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    with engine_server(whole_page) as engine:
        code = parse(
            tmp_path, engine.base_url, "--tables", str(tmp_path / "no" / "out.xlsx")
        )

    assert code == 1
    assert (tmp_path / "result.json").exists()
    assert "avikala: " in capsys.readouterr().err


def test_what_is_guarded_and_what_is_read_in_part_is_said(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    markdown = "| =a | =b |\n|---|---|\n| 1 | 2 |\n\nA line below."
    source = result(element(markdown, text_format="markdown"))

    code = run(
        ["tables", saved(tmp_path, source), "--tables-csv", str(tmp_path / "csv")]
    )

    assert code == 0
    said = capsys.readouterr().err
    assert "avikala: 2 cells of the CSV files were given an apostrophe" in said
    assert "avikala: 1 table is read in part" in said


# The tables are written last, so they would take the place of what was written.
@pytest.mark.parametrize(
    ("more", "said"),
    [
        (("--output", "x.xlsx", "--tables", "x.xlsx"), "--output and --tables name"),
        (("--markdown", "x.xlsx", "--tables", "X.XLSX"), "--markdown and --tables"),
        (("--tables-csv", "csv", "--markdown", "csv/tables.csv"), "--markdown: it is"),
        (("--tables-csv", "csv", "--output", "csv/table-001.csv"), "--output: it is"),
        (("--tables-csv", "csv", "--output", "csv"), "--output: it is"),
        (("--tables-csv", "x.xlsx", "--tables", "x.xlsx"), "--tables: it is"),
        (
            ("--shape", "two-stage", "--figures", "d.xlsx", "--tables", "d.xlsx"),
            "--tables: it is the folder of --figures",
        ),
    ],
)
def test_a_parse_whose_tables_would_write_over_something_is_not_started(
    more: tuple[str, ...],
    said: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.chdir(tmp_path)

    with engine_server(whole_page) as engine:
        code = parse(tmp_path, engine.base_url, *more)

    assert code == 2
    assert said in capsys.readouterr().err
    assert engine.completions == []
    assert [path.name for path in tmp_path.iterdir()] == ["document.pdf"]
