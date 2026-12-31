"""``avikala details``, which takes out what a result's document states."""

import json
from pathlib import Path

import pytest

from avikala.pipeline import cli
from details_support import FAILED, result_of

TEXT = "Invoice date: 03/04/2026. Write to someone@example.com."


def saved(tmp_path: Path, *blocks: object) -> str:
    path = tmp_path / "result.json"
    result = result_of(*blocks or (TEXT,))  # pyright: ignore[reportArgumentType]
    path.write_text(result.model_dump_json())
    return str(path)


def dates(written: str) -> list[dict[str, object]]:
    return [one for one in json.loads(written)["details"] if one["kind"] == "date"]


def test_the_details_are_written_as_json(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = cli.main(["details", saved(tmp_path)])

    out = capsys.readouterr()
    assert code == 0
    written = json.loads(out.out)
    assert dates(out.out) == [
        {
            "kind": "date",
            "mark": "unsure",
            "text": "03/04/2026",
            "readings": ["2026-03-04", "2026-04-03"],
            "label": "Invoice date",
            "why": "day and month can be read either way",
            "personal": False,
            "page": 1,
            "element": "p1-1",
        }
    ]
    assert written["left_out"] == [
        {"kind": "email", "page": 1, "element": "p1-1", "count": 1}
    ]
    assert {"kind": "date", "state": "done"} in written["looked_for"]
    # What is said beside it quotes nothing of the document.
    total = len(written["details"])
    assert out.err == (
        f"avikala: details: {total}; left out as known to be personal: 1\n"
    )


@pytest.mark.parametrize(
    ("options", "value"),
    [(["--date-order", "dmy"], "2026-04-03"), (["--date-order=mdy"], "2026-03-04")],
)
def test_the_order_of_day_and_month_can_be_said(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    options: list[str],
    value: str,
) -> None:
    assert cli.main(["details", saved(tmp_path), *options]) == 0

    assert [one["value"] for one in dates(capsys.readouterr().out)] == [value]


@pytest.mark.parametrize(
    "options",
    [
        ["--personal", "email", "--personal", "pan"],
        ["--personal", "email,pan"],
    ],
)
def test_personal_kinds_are_given_when_named(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], options: list[str]
) -> None:
    assert cli.main(["details", saved(tmp_path), *options]) == 0

    out = capsys.readouterr()
    assert "someone@example.com" in out.out
    assert "someone" not in out.err


def test_the_json_goes_to_the_output_file_and_a_missing_part_is_said(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    output = tmp_path / "details.json"

    code = cli.main(["details", saved(tmp_path, FAILED), "--output", str(output)])

    out = capsys.readouterr()
    assert (code, out.out) == (0, "")
    written = json.loads(output.read_text())
    assert written["counts"]["characters"] == 0
    assert [page["page"] for page in written["pages"]] == [1]
    assert out.err.endswith(
        "avikala: not all of the result could be looked at: 1 part was not read\n"
    )


@pytest.mark.parametrize(
    "options",
    [["--personal", "all"], ["--personal", "secret-word"], ["--date-order", "ydm"]],
)
def test_a_wrong_command_line_exits_2_and_quotes_nothing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], options: list[str]
) -> None:
    with pytest.raises(SystemExit) as exit_:
        cli.main(["details", saved(tmp_path), *options])

    assert exit_.value.code == 2
    error = capsys.readouterr().err
    assert "secret-word" not in error
    assert "ydm" not in error


@pytest.mark.parametrize("content", [None, "{}", "someone's words"])
def test_what_is_no_result_exits_1_and_quotes_nothing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], content: str | None
) -> None:
    path = tmp_path / "result.json"
    if content is not None:
        path.write_text(content)

    assert cli.main(["details", str(path)]) == 1

    out = capsys.readouterr()
    assert out.out == ""
    assert "someone" not in out.err


def test_an_output_that_cannot_be_written_exits_1(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    missing = tmp_path / "no" / "such.json"

    assert cli.main(["details", saved(tmp_path), "--output", str(missing)]) == 1
    assert capsys.readouterr().out == ""


@pytest.mark.parametrize(
    "options", [["--personal"], ["--personal", "--date-order", "dmy"]]
)
def test_personal_alone_asks_for_every_personal_kind(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], options: list[str]
) -> None:
    path = saved(tmp_path, "DOB 25/03/1990. PAN: ABCPE1234F. a@example.com")

    assert cli.main(["details", path, *options]) == 0

    written = json.loads(capsys.readouterr().out)
    assert written["left_out"] == []
    kinds = {one["kind"] for one in written["details"] if one["personal"]}
    assert kinds == {"birth_date", "pan", "email"}


def test_each_page_and_the_document_are_counted(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert cli.main(["details", saved(tmp_path, TEXT, "two words")]) == 0

    written = json.loads(capsys.readouterr().out)
    first, second = written["pages"]
    assert (second["page"], second["words"]) == (2, 2)
    assert written["counts"]["words"] == first["words"] + 2
    assert written["counts"]["page_empty_percent"] > 0


def test_the_help_says_that_a_date_can_be_a_birth_date(
    capsys: pytest.CaptureFixture[str],
) -> None:
    with pytest.raises(SystemExit):
        cli.main(["details", "--help"])

    said = " ".join(capsys.readouterr().out.split())
    assert "known to be personal (a labelled birth date" in said
    assert "A date can be somebody's birth date" in said
