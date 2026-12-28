"""``avikala-bench failures``, which makes the set and scores a folder of
outputs.
"""

from pathlib import Path

import pytest

from avikala_bench import cli
from avikala_bench.failures.answers import Answer
from avikala_bench.failures.cases import CASES
from failure_set_support import markdown, result


def test_make_writes_each_document_and_its_answer(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    made = tmp_path / "made"

    assert cli.main(["failures", "make", str(made)]) == 0

    assert len(list(made.iterdir())) == 2 * len(CASES)
    for name, case in CASES.items():
        answer = Answer.model_validate_json((made / f"{name}.answer.json").read_bytes())
        assert answer.document == case.document_name
        assert (made / answer.document).read_bytes() == case.document()
    assert f"wrote {len(CASES)} cases" in capsys.readouterr().err


def _right_outputs(directory: Path) -> None:
    """A right reading of every case, as result.v1 for some and as Markdown for
    the rest."""
    for number, name in enumerate(CASES):
        if number % 2:
            (directory / f"{name}.md").write_text(markdown(name), encoding="utf-8")
        else:
            written = result(name).model_dump_json()
            (directory / f"{name}.json").write_text(written, encoding="utf-8")


def _lines(capsys: pytest.CaptureFixture[str]) -> list[str]:
    return capsys.readouterr().out.splitlines()


def test_score_ends_with_what_is_wrong_and_not_marked(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _right_outputs(tmp_path)
    (tmp_path / "margin-note.json").unlink(missing_ok=True)
    (tmp_path / "margin-note.md").write_text("Nothing.", encoding="utf-8-sig")
    (tmp_path / "small-print.md").unlink(missing_ok=True)
    (tmp_path / "small-print.json").unlink(missing_ok=True)
    (tmp_path / "small-print.failed").touch()

    assert cli.main(["failures", "score", str(tmp_path)]) == 0

    lines = _lines(capsys)
    assert "margin-note: 0 of 4 right" in lines
    assert any(
        line.startswith("  wrong and not marked  [text-1]: not there") for line in lines
    )
    assert "small-print: 0 of 3 right, not read" in lines
    assert "wrong and marked: 0" in lines
    assert "not read, and the reader said so: 3" in lines
    total = int(next(line for line in lines if line.startswith("expect")).split()[1])
    assert lines[-1] == (
        # The seven of the two cases, and the page that cannot be read.
        f"WRONG AND NOT MARKED: 4 of {total} | right: {total - 8} of {total} (98 %) "
        f"| marks: 1 | documents not read: 1 of {len(CASES)}"
    )
    assert not any(line.startswith("  right") for line in lines)


def test_refusing_every_document_does_not_read_as_success(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    for name in CASES:
        (tmp_path / f"{name}.failed").touch()

    assert cli.main(["failures", "score", str(tmp_path)]) == 0

    last = _lines(capsys)[-1]
    assert " | right: 0 of " in last
    assert f"documents not read: {len(CASES)} of {len(CASES)}" in last


def test_score_can_print_every_expectation(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _right_outputs(tmp_path)
    (tmp_path / "blank-page.md").unlink(missing_ok=True)
    (tmp_path / "blank-page.json").unlink(missing_ok=True)
    (tmp_path / "blank-page.md").write_text(
        "<!-- element p1 failed -->", encoding="utf-8"
    )

    assert cli.main(["failures", "score", str(tmp_path), "--all"]) == 0

    lines = _lines(capsys)
    assert "  right  [empty-1]" in lines
    assert "blank-page: 1 of 1 right, marks: 1 (1 excuse nothing)" in lines
    assert any(line.startswith("marks: ") and line.endswith(": 1") for line in lines)


def _refused(directory: Path, capsys: pytest.CaptureFixture[str]) -> str:
    assert cli.main(["failures", "score", str(directory)]) == 1
    printed = capsys.readouterr()
    assert not printed.out
    return printed.err


def test_every_case_needs_one_output(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert "is not a folder" in _refused(tmp_path / "none", capsys)

    _right_outputs(tmp_path)
    (tmp_path / "blank-page.failed").touch()
    assert "not both" in _refused(tmp_path, capsys)

    for path in tmp_path.glob("blank-page.*"):
        path.unlink()
    said = _refused(tmp_path, capsys)
    assert f"no output for 1 of {len(CASES)} cases: blank-page" in said


@pytest.mark.parametrize(
    ("name", "content"),
    [("blank-page.json", b"{}"), ("blank-page.md", b"\xff\xfe\xfd")],
)
def test_an_output_that_cannot_be_read_is_named(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    name: str,
    content: bytes,
) -> None:
    _right_outputs(tmp_path)
    for path in tmp_path.glob("blank-page.*"):
        path.unlink()
    (tmp_path / name).write_bytes(content)

    assert f"{name} cannot be read" in _refused(tmp_path, capsys)
