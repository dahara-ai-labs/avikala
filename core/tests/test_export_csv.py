"""The tables of a result as CSV files (issue #253)."""

import csv
import io
import re

import pytest

from export_support import BOX, element, failed, html, of_tables, result
from slm_ocr.pipeline.export import (
    Correction,
    ExportFinding,
    ExtraSheet,
    Kind,
    SheetTable,
)
from slm_ocr.pipeline.export_csv import to_csv
from slm_ocr.pipeline.table_grid import read_table
from slm_ocr.result import TextFormat


def rows(written: bytes, delimiter: str = ",") -> list[list[str]]:
    assert written.startswith(b"\xef\xbb\xbf"), "Excel reads UTF-8 by the mark"
    text = written.decode("utf-8-sig")
    return list(csv.reader(io.StringIO(text, newline=""), delimiter=delimiter))


def listed(written: bytes) -> list[dict[str, str]]:
    heading, *rest = rows(written)
    return [dict(zip(heading, row, strict=True)) for row in rest]


def test_a_file_a_table_with_the_text_as_read_and_a_list_of_them() -> None:
    source = result(
        element(
            html(
                ["[2x1]Item", "[1x2]Amount"],
                ["Net", "Tax"],
                ["000123", "1.265,30", "12 %"],
                ["Total \u20ac", "(1,000.00)", "-5"],
                head=2,
                caption="Lines",
            ),
            order=0,
        ),
        failed(element_id="p1-2", order=1),
        element(html(["a"]), element_id="p1-3", order=2),
    )

    files = to_csv(source)

    assert list(files) == [
        "tables.csv",
        "table-001.csv",
        "table-003.csv",
        "findings.csv",
    ]
    assert rows(files["table-001.csv"]) == [
        ["Item", "Amount", ""],
        ["", "Net", "Tax"],
        ["000123", "1.265,30", "12 %"],
        ["Total \u20ac", "(1,000.00)", "-5"],
    ]
    first, second, third = listed(files["tables.csv"])
    assert first == {
        "Table": "1",
        "File": "table-001.csv",
        "Page": "1",
        "Element": "p1-1",
        "Box left": str(BOX[0]),
        "Box top": str(BOX[1]),
        "Box right": str(BOX[2]),
        "Box bottom": str(BOX[3]),
        "Rows": "4",
        "Columns": "3",
        "Status": "read",
        "Corrections": "0",
        "Findings": first["Findings"],
        "Caption": "Lines",
    }
    assert (second["File"], second["Status"]) == (
        "",
        "failed: the engine did not answer",
    )
    assert third["File"] == "table-003.csv"
    assert [f["Kind"] for f in listed(files["findings.csv"])][-1] == "Failed"


@pytest.mark.parametrize(
    "text",
    [
        "=1+1",
        '=HYPERLINK("http://evil.example/","open")',
        "+1+1",
        "-1+1",
        "@SUM(A1)",
        "-cmd|' /C calc'!A0",
        "\uff1d1+1",
        "\uff0b1",
        "\uff0d1",
        "\uff20a",
        "- item",
        "-$5",
    ],
)
def test_a_cell_that_could_start_a_formula_is_guarded_and_listed(text: str) -> None:
    fix = Correction(element_id="p1-1", row=1, column=1, read="x", now=text)

    files = to_csv(of_tables(html(["x", "kept"])), corrections=[fix])

    assert rows(files["table-001.csv"]) == [["'" + text, "kept"]]
    assert {"File": "table-001.csv", "Row": "1", "Column": "1"} in listed(
        files["guarded.csv"]
    )


@pytest.mark.parametrize("start", ["\t", "\r", "\n"])
def test_a_cell_that_starts_with_a_separator_is_guarded_on_both_sides(
    start: str,
) -> None:
    fix = Correction(element_id="p1-1", row=1, column=1, read="x", now=f"{start}=1+1")

    files = to_csv(of_tables(html(["x"])), corrections=[fix])

    assert rows(files["table-001.csv"]) == [[f"'{start}'=1+1"]]


@pytest.mark.parametrize(
    "text", ["-5", "+5", "-1,265.30", "+12.5%", "-", "--", "(5)", "a=b", "1-2"]
)
def test_a_number_and_a_dash_are_left_as_they_are(text: str) -> None:
    files = to_csv(of_tables(html([text])))

    assert rows(files["table-001.csv"]) == [[text]]
    assert "guarded.csv" not in files


@pytest.mark.parametrize(
    "text",
    [
        "a;=1+1",
        'a;"=1+1"',
        "a; +1+1",
        "a\t@x",
        "a\n=1+1",
        ";=cmd|' /C calc'!A0",
    ],
)
@pytest.mark.parametrize("delimiter", [";", "\t", ","])
def test_no_cell_starts_a_formula_in_a_spreadsheet_that_splits_elsewhere(
    text: str, delimiter: str
) -> None:
    fix = Correction(element_id="p1-1", row=1, column=2, read="x", now=text)

    files = to_csv(of_tables(html(["w", "x", "y"])), corrections=[fix])

    split = rows(files["table-001.csv"], delimiter)
    assert not any(re.match(r'[ "]*[=+@-]', cell) for row in split for cell in row)
    assert "guarded.csv" in files


def test_text_of_the_document_is_guarded_in_every_file() -> None:
    source = result(
        element(html(["a"], caption="=1+1"), element_id="=1+1"),
    )

    files = to_csv(source)

    [row] = listed(files["tables.csv"])
    assert (row["Element"], row["Caption"]) == ("'=1+1", "'=1+1")
    guarded = listed(files["guarded.csv"])
    assert [(g["File"], g["Row"], g["Column"]) for g in guarded] == [
        ("tables.csv", "2", "4"),
        ("tables.csv", "2", "14"),
    ]


def test_quotes_separators_and_halves_of_a_character_are_written_whole() -> None:
    fix = Correction(element_id="p1-1", row=1, column=1, read="x", now='a,"b"\n\ud800')

    files = to_csv(of_tables(html(["x"])), corrections=[fix])

    assert rows(files["table-001.csv"]) == [['a,"b"\n\ufffd']]


def test_a_cell_of_any_length_is_written_whole() -> None:
    long = "a" * 40_000

    files = to_csv(of_tables(html([long])))

    assert files["table-001.csv"].decode("utf-8-sig") == f'"{long}"\r\n'


def test_corrections_findings_and_further_sheets_have_files() -> None:
    table = read_table(html(["a", "7"]), TextFormat.HTML)
    given = [SheetTable("p2-1", 2, BOX, table)]
    findings = [
        ExportFinding(
            kind=Kind.DOUBTFUL,
            page=2,
            element_id="p2-1",
            rows=(1,),
            columns=(2,),
            check="statement",
            reason="Look again.",
            found="7",
            expected="8",
        )
    ]
    fix = Correction(element_id="p2-1", row=1, column=2, read="7", now="8", at="now")

    files = to_csv(
        given,
        findings,
        [fix],
        extra_sheets=[ExtraSheet("Statement rules", [["=x", "y"]])],
    )

    assert list(files) == [
        "tables.csv",
        "table-001.csv",
        "findings.csv",
        "corrections.csv",
        "extra-1-statement-rules.csv",
        "guarded.csv",
    ]
    assert rows(files["table-001.csv"]) == [["a", "8"]]
    assert listed(files["tables.csv"])[0]["Corrections"] == "1"
    assert listed(files["findings.csv"]) == [
        {
            "Table": "1",
            "Page": "2",
            "Element": "p2-1",
            "Rows": "1",
            "Columns": "2",
            "Kind": "Doubtful",
            "Check": "statement",
            "Reason": "Look again.",
            "Found": "7",
            "Expected": "8",
        }
    ]
    assert listed(files["corrections.csv"]) == [
        {
            "Table": "1",
            "Page": "2",
            "Element": "p2-1",
            "Row": "1",
            "Column": "2",
            "Read": "7",
            "Corrected to": "8",
            "When": "now",
            "In the tables": "yes",
        }
    ]
    assert rows(files["extra-1-statement-rules.csv"]) == [["'=x", "y"]]
