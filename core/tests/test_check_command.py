"""``avikala check``, which checks the tables of a result."""

import json
from pathlib import Path

import pytest

from avikala.pipeline import cli

WRONG = (
    "<table><tr><td>a</td><td>1.00</td></tr><tr><td>b</td><td>2.00</td></tr>"
    "<tr><td>Total</td><td>4.00</td></tr></table>"
)
SOUND = WRONG.replace("4.00", "3.00")


def result_file(tmp_path: Path, table: str, element_id: str = "p1-1") -> Path:
    path = tmp_path / "result.json"
    element = {
        "id": element_id,
        "type": "table",
        "page": 1,
        "bounding_box": [0.1, 0.1, 0.9, 0.2],
        "reading_order": 0,
        "status": "succeeded",
        "text": table,
        "text_format": "html",
    }
    path.write_text(
        json.dumps(
            {
                "schema_version": "1.0.0",
                "pages": [{"number": 1, "width": 9, "height": 9, "unit": "pixel"}],
                "markdown": "",
                "elements": [element],
            }
        )
    )
    return path


def test_findings_are_said_and_written_as_json_and_exit_3(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = cli.main(["check", str(result_file(tmp_path, WRONG))])

    out = capsys.readouterr()
    assert code == 3
    report = json.loads(out.out)
    assert report["tables"] == 1
    [finding] = report["findings"]
    assert finding["reason"] == "total_does_not_add_up"
    assert out.err.splitlines() == [
        f"page 1, element p1-1: {finding['message']}",
        "avikala: tables checked: 1, not checked: 0; findings: 1; stated totals "
        "that hold: 0, do not add up: 1, could not be judged: 0",
    ]


def test_no_finding_exits_0_and_the_json_goes_to_the_output_file(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    findings = tmp_path / "findings.json"

    code = cli.main(
        ["check", str(result_file(tmp_path, SOUND)), "--output", str(findings)]
    )

    out = capsys.readouterr()
    assert code == 0
    assert out.out == ""
    assert json.loads(findings.read_text())["findings"] == []
    assert out.err.endswith(
        "findings: 0; stated totals that hold: 1, do not add up: 0, "
        "could not be judged: 0\n"
    )


def test_a_total_that_could_not_be_judged_is_listed_only_on_request(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # A rebate written as a positive figure.
    table = (
        "<table><tr><td>a</td><td>80.00</td></tr><tr><td>b</td><td>10.00</td></tr>"
        "<tr><td>Subtotal</td><td>90.00</td></tr><tr><td>c</td><td>20.00</td></tr>"
        "<tr><td>Total</td><td>70.00</td></tr></table>"
    )
    path = result_file(tmp_path, table)

    assert cli.main(["check", str(path)]) == 0
    quiet = capsys.readouterr()
    assert cli.main(["check", str(path), "--unjudged"]) == 0
    listed = capsys.readouterr()

    [held] = json.loads(quiet.out)["totals"]
    assert held["answer"] == "holds"
    assert quiet.err.endswith("could not be judged: 1\n")
    assert "element p1-1" not in quiet.err
    [_, total] = json.loads(listed.out)["totals"]
    assert total["answer"] == "not_judged"
    assert listed.err.splitlines()[0] == (
        "page 1, element p1-1: the total in row 5, column 2 could not be judged: "
        f"{total['why_not']}."
    )


def test_an_element_id_cannot_write_to_the_terminal(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    cli.main(["check", str(result_file(tmp_path, WRONG, "a\x1b[2J"))])

    assert "\x1b" not in capsys.readouterr().err


@pytest.mark.parametrize(
    "content", [None, b"\xff", b"SECRET", b'{"schema_version": "1.0.0"}']
)
def test_a_file_that_is_no_result_exits_1_and_is_not_quoted(
    content: bytes | None, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "other.json"
    if content is not None:
        path.write_bytes(content)

    code = cli.main(["check", str(path)])

    out = capsys.readouterr()
    assert code == 1
    assert out.out == ""
    [line] = out.err.splitlines()
    assert line.startswith("avikala: ")
    assert "SECRET" not in line


def test_an_output_that_cannot_be_written_exits_1(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    result = result_file(tmp_path, SOUND)

    code = cli.main(["check", str(result), "--output", str(tmp_path)])

    assert code == 1
    assert capsys.readouterr().err.startswith("avikala: ")


def test_a_column_not_summed_for_raised_digits_is_said_without_being_asked(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    table = (
        "<table><tr><td>a</td><td>80.00<sup>1</sup></td></tr>"
        "<tr><td>b</td><td>10.00</td></tr>"
        "<tr><td>Total</td><td>90.00</td></tr></table>"
    )

    assert cli.main(["check", str(result_file(tmp_path, table))]) == 0
    said = capsys.readouterr()

    [total] = json.loads(said.out)["totals"]
    assert total["why"] == "raised_digits"
    assert said.err.splitlines()[0] == (
        "page 1, element p1-1: the total in row 3, column 2 could not be judged: "
        "it is not summed because of raised digits."
    )
