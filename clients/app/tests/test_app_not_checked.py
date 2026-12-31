"""A check that was never asked, of a result read before it could be, is said in
every file as the screen says it: not checked, quietly and once. One that was
asked and could not run is said to have not run, with why."""

import csv
import io
import json
import zipfile
from pathlib import Path
from typing import Any

import pytest

from avikala_app.engine import EngineAddress
from document_support import text_pages
from engine_support import standin_engine
from library_support import answered, document, read, taken
from test_app_language import app, downloaded
from test_app_unsure import a_document
from test_app_word_and_web import _words  # pyright: ignore[reportPrivateUsage]
from webapp_support import running
from xlsx_reader import read_xlsx

_NAME = "Parts the reader was not sure of"
_QUIET = "Not checked: parts the reader was not sure of."
_WHY = "The engine gave no token probabilities, so no part was judged."


def _files(one: Any, id_: str) -> tuple[dict[str, str], dict[str, list[str]]]:
    """The words of each file that says what was checked, and the row of this
    check in each list of the checks."""
    words = {"markdown": downloaded(one, id_, "markdown").decode()}
    for kind in ("docx", "html"):
        words[kind] = _words(kind, downloaded(one, id_, kind))
    paper = answered(one.call(f"/api/documents/{id_}/downloads?paper=1"))
    words["paper"] = "\n".join(line["text"] for line in paper["changed"])
    sheet = read_xlsx(downloaded(one, id_, "xlsx"))["Checks"].rows()
    held = zipfile.ZipFile(io.BytesIO(downloaded(one, id_, "csv")))
    listed = held.read("extra-1-checks.csv").decode("utf-8-sig")
    rows = {
        "xlsx": [[str(cell or "") for cell in row] for row in sheet if row[0] == _NAME],
        "csv": [row for row in csv.reader(listed.splitlines()) if row[0] == _NAME],
    }
    return words, {
        kind: [cell for row in found for cell in row] for kind, found in rows.items()
    }


def test_an_older_result_is_said_in_every_file_to_be_not_checked(
    tmp_path: Path,
) -> None:
    table = "<table><tr><th>Item</th></tr><tr><td>Pens</td></tr></table>"
    with app(tmp_path / "kept", how_sure=True) as one:
        id_ = taken(one, a_document((table,), ran=()))
        read(one, id_)
        [check] = [each for each in document(one, id_)["checks"] if each.get("quiet")]
        words, rows = _files(one, id_)
        held = json.loads(downloaded(one, id_, "json"))

    assert check["id"] == "unsure_reading"
    for kind, said in words.items():
        assert said.count(_QUIET) == 1, (kind, said)
        assert "Could not run" not in said, kind
    for kind, row in rows.items():
        assert row[:2] == [_NAME, "Not checked"], (kind, row)
    # The JSON is the result as read, which holds no such check.
    assert not [
        each for each in held.get("checks", []) if each["id"] == "unsure_reading"
    ]


@pytest.mark.usefixtures("layout_weights")
def test_an_engine_that_gives_no_probabilities_is_said_to_have_given_none(
    tmp_path: Path,
) -> None:
    with (
        standin_engine("--no-probabilities") as engine,
        running(
            EngineAddress(engine.url, named=True),
            folder=tmp_path,
            flags={"--concurrency": "1"},
        ) as one,
    ):
        id_ = taken(one, text_pages(1))
        read(one, id_)
        words, rows = _files(one, id_)

    for kind, said in words.items():
        assert said.count(_WHY) == 1, (kind, said)
        assert f"Not checked: {_NAME[0].lower()}{_NAME[1:]}. {_WHY}" in said, kind
    for kind, row in rows.items():
        assert row[:3] == [_NAME, "Could not run", _WHY], (kind, row)
