"""``slm-ocr check --kind statement``."""

import json
from pathlib import Path

import pytest

from slm_ocr.pipeline import cli
from statement_support import Block, british, edited, result, text


def written(tmp_path: Path, *blocks: Block) -> str:
    path = tmp_path / "result.json"
    path.write_text(result(*blocks).model_dump_json())
    return str(path)


def check(path: str, *more: str) -> int:
    return cli.main(["check", path, "--kind", "statement", *more])


def test_a_sound_statement_exits_0_and_says_what_holds(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = check(written(tmp_path, *british()))

    out = capsys.readouterr()
    assert code == 0
    report = json.loads(out.out)
    assert report["statement"]
    assert report["findings"] == []
    assert "7 follow, 0 do not, 1 could not be judged" in out.err


def test_a_fault_exits_3_and_names_its_line(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    output = tmp_path / "findings.json"

    code = check(
        written(tmp_path, *british(edited(6, 3, "275.35"))), "--output", str(output)
    )

    out = capsys.readouterr()
    assert code == 3
    assert out.out == ""
    assert out.err.startswith("page 1, table p1-3, row 6: The balance does not add")
    [finding] = json.loads(output.read_text())["findings"]
    assert finding["rows"] == [6]


def test_what_is_not_a_statement_exits_1(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = check(written(tmp_path, text("Dear Sir")))

    out = capsys.readouterr()
    assert code == 1
    assert out.err.startswith("not judged as a statement: ")
    assert not json.loads(out.out)["statement"]


def test_an_output_that_cannot_be_written_exits_1(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = check(written(tmp_path, *british()), "--output", str(tmp_path))

    assert code == 1
    assert capsys.readouterr().err.splitlines()[-1].startswith("slm-ocr: ")


def test_an_element_id_with_control_codes_is_not_written_as_it_is(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = Path(written(tmp_path, *british(edited(6, 3, "275.35"))))
    path.write_text(path.read_text().replace("p1-3", "p1-\\u001b[2J"))

    check(str(path))

    assert "\x1b" not in capsys.readouterr().err


def test_unjudged_is_for_the_table_check_only(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert check(written(tmp_path, *british()), "--unjudged") == 2
    assert "--unjudged" in capsys.readouterr().err
