"""The calls by which a document is taken away (task 14.9): every file of the
samples, of a document with a result, and of one read here, behind the server's
guards, with safe names, and in a process that cannot stop the app."""

import csv
import hashlib
import io
import json
import random
import shutil
import sys
import time
import unicodedata
import urllib.parse
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import pytest
from jsonschema import Draft202012Validator

from avikala.pipeline.markdown import to_markdown
from avikala.result import Result
from avikala_app.downloads import disposition, file_name, stem_of
from avikala_app.sources.recording import SAMPLES
from findings_support import (
    answered,
    change,
    corrected,
    kept,
    looked_at,
    opened_document,
    put,
)
from opened_support import element, files, plain_pages
from webapp_support import Answer, Running, running
from xlsx_reader import external_targets, formulas, read_xlsx

_ROOT = Path(__file__).resolve().parents[3]
_RESULT_SCHEMA = _ROOT / "contracts/result.v1.schema.json"
_KINDS = ("markdown", "xlsx", "csv", "json", "corrections")
_SAMPLES = ("statement", "invoice", "delivery", "report", "report-whole")
_AT = "2027-01-05T10:12:00Z"


def download(app: Running, document: str, kind: str, rest: str = "") -> Answer:
    return app.call(f"/api/documents/{document}/downloads/{kind}{rest}")


def saved_as(answer: Answer) -> str:
    [header] = answer.headers["content-disposition"]
    assert header.startswith('attachment; filename="')
    return urllib.parse.unquote(header.rsplit("filename*=UTF-8''", 1)[1])


def offered(app: Running, document: str, rest: str = "") -> Any:
    return answered(app, f"/api/documents/{document}/downloads{rest}")


def valid_result(data: bytes) -> Result:
    schema = json.loads(_RESULT_SCHEMA.read_bytes())
    Draft202012Validator(schema).validate(json.loads(data))  # pyright: ignore[reportUnknownMemberType]
    return Result.model_validate_json(data)


@pytest.mark.parametrize("sample", _SAMPLES)
def test_every_file_of_a_sample_is_downloaded(sample: str) -> None:
    with running() as app:
        made = {kind: download(app, sample, kind) for kind in _KINDS}
        found = offered(app, sample)

    assert {kind: one.status for kind, one in made.items()} == dict.fromkeys(
        _KINDS, 200
    )
    stem = json.loads((SAMPLES / sample / "document.json").read_text("utf-8"))
    stem = stem["name"].removesuffix(".pdf")
    assert {kind: saved_as(one) for kind, one in made.items()} == {
        "markdown": f"{stem}.md",
        "xlsx": f"{stem}.xlsx",
        "csv": f"{stem} (CSV).zip",
        "json": f"{stem}.json",
        "corrections": f"{stem} corrections.json",
    }
    assert made["json"].body == (SAMPLES / sample / "result.json").read_bytes()
    valid_result(made["json"].body)
    assert formulas(made["xlsx"].body) == []
    assert external_targets(made["xlsx"].body) == []
    with zipfile.ZipFile(io.BytesIO(made["csv"].body)) as held:
        assert "notes.csv" in held.namelist()
    text = made["markdown"].body.decode()
    assert text.startswith(f"> From {stem}.pdf, read by Avikala.\n>\n")
    assert "A sample written by hand, not read by a recogniser." in text
    assert found["read"][0]["text"].startswith("A sample written by hand")
    assert found["changes"] == 0
    for one in made.values():
        assert one.headers["content-security-policy"][0].startswith(
            "default-src 'none'"
        )
        assert one.headers["cache-control"] == ["no-store"]
        assert one.headers["x-content-type-options"] == ["nosniff"]


@pytest.mark.parametrize(
    "path",
    [
        "/api/documents/delivery/downloads",
        "/api/documents/delivery/downloads/xlsx",
        "/api/documents/delivery/corrections/checked",
    ],
)
def test_nothing_is_given_to_another_page_or_without_the_key(path: str) -> None:
    with running() as app:
        statuses = [
            app.call(path, token=None).status,
            app.call(path, token="wrong").status,  # noqa: S106
            app.call(path, headers=[("Origin", "http://evil.example")]).status,
            app.call(path, headers=[("Sec-Fetch-Site", "cross-site")]).status,
            app.call(path, host="evil.example").status,
            app.call(path).status,
        ]

    assert statuses == [401, 401, 403, 403, 421, 200]


def test_what_is_not_there_is_not_given() -> None:
    with running() as app:
        statuses = [
            download(app, "delivery", "exe").status,
            download(app, "delivery", "xlsx%2F..").status,
            download(app, "nothing", "json").status,
            app.call("/api/documents/nothing/downloads").status,
            app.call("/api/documents/nothing/corrections/checked").status,
        ]

    assert statuses == [404] * 5


def _digit(app: Running) -> dict[str, Any]:
    """The correction of the delivery note's wrong figure."""
    return {
        "place": {"element": "p1-4", "block": 1, "row": 4, "column": 4},
        "read": "43",
        "now": "48",
        "at": _AT,
    }


def test_what_a_person_corrected_is_in_the_files_and_apart_from_the_json() -> None:
    with running() as app:
        status, _ = put(
            app, corrected(app, _digit(app), document="delivery"), "delivery"
        )
        made = {kind: download(app, "delivery", kind) for kind in _KINDS}
        as_read = download(app, "delivery", "markdown", "?as_read=1")
        found = offered(app, "delivery")
        checked = answered(app, "/api/documents/delivery/corrections/checked")

    assert status == 200
    assert made["json"].body == (SAMPLES / "delivery" / "result.json").read_bytes()
    fixes = json.loads(made["corrections"].body)
    assert fixes["corrections"] == [_digit(app)]
    assert fixes["result"] == f"sha256:{hashlib.sha256(made['json'].body).hexdigest()}"
    assert "<td>48</td>" in made["markdown"].body.decode()
    assert "> With your 1 change.\n" in made["markdown"].body.decode()
    assert "<td>43</td>" in as_read.body.decode()
    assert saved_as(as_read) == "delivery-note-4471 (as read).md"
    assert "> As read: your change is not in it.\n" in as_read.body.decode()
    cells = read_xlsx(made["xlsx"].body)["Table 1"]
    assert cells.value("D9") == 48
    assert found["changes"] == 1
    texts = [line["text"] for line in found["changed"]]
    assert not any("does not add up" in text for text in texts)
    assert "Each table you changed was checked again." in texts
    assert any("does not add up" in line["text"] for line in found["read"])
    assert checked["tables"] == [{"element": "p1-4", "block": 1}]
    assert [one.get("finding") for one in checked["findings"]] == [None]


def test_nothing_is_checked_where_no_cell_or_row_was_changed() -> None:
    with running(files_command=(sys.executable, "-c", "raise SystemExit(1)")) as app:
        empty = answered(app, "/api/documents/delivery/corrections/checked")
        put(app, corrected(app, looked_at("p1-f1"), document="delivery"), "delivery")
        looked = answered(app, "/api/documents/delivery/corrections/checked")

    assert empty == {"revision": 1, "tables": [], "findings": []}
    assert looked == {"revision": 2, "tables": [], "findings": []}


def test_a_row_that_was_added_stands_in_its_place_in_the_download() -> None:
    lost = {
        "row_added": {"id": "a1", "element": "p2-2", "block": 1, "before": 7},
        "now": ["18 Mar", "=Paper bags", "96.35", "", "5,528.88"],
        "at": _AT,
    }
    with running() as app:
        status, said = put(app, corrected(app, lost, document="statement"), "statement")
        markdown = download(app, "statement", "markdown").body.decode()
        xlsx = download(app, "statement", "xlsx").body

    assert status == 200, said
    pages = SAMPLES / "statement" / "pages"
    [table] = [
        one
        for one in json.loads((pages / "2.json").read_text("utf-8"))["elements"]
        if one["id"] == "p2-2"
    ]
    cells = table["blocks"][0]["table"]["cells"]
    above, below = (
        next(
            cell["text"] for cell in cells if (cell["row"], cell["column"]) == (row, 2)
        )
        for row in (6, 7)
    )
    assert markdown.index(above) < markdown.index("=Paper bags")
    assert markdown.index("=Paper bags") < markdown.index(below)
    rows = [
        row
        for row in read_xlsx(xlsx)["Table 2"].from_row(6).rows()
        if row and row[0] == "18 Mar"
    ]
    assert rows[0][1] == "=Paper bags"
    assert formulas(xlsx) == []


def _opened(tmp_path: Path, name: str) -> tuple[Path, Path]:
    pages = plain_pages(1)
    document, result = files(
        tmp_path,
        pages,
        [element(1, type="paragraph", text="A line.")],
    )
    hostile = tmp_path / name
    shutil.copy(document, hostile)
    return hostile, result


def test_a_hostile_name_makes_a_safe_file_name(tmp_path: Path) -> None:
    name = 'a\u202etxt.\nb<c>:d"e|f?g*h বাংলা.pdf'
    with running(opened=_opened(tmp_path, name)) as app:
        opening = download(app, "opened", "markdown")
        opened_document(app)
        made = download(app, "opened", "markdown")

    # While it is being opened there is nothing to take yet.
    assert opening.status in (200, 409)
    assert made.status == 200
    assert saved_as(made) == "atxt. b-c--d-e-f-g-h বাংলা.md"
    [header] = made.headers["content-disposition"]
    assert header.isascii()
    assert "\n" not in header


@pytest.mark.parametrize(
    ("name", "stem"),
    [
        ("../../etc/passwd", "passwd"),
        ("C:\\Users\\x\\scan.PDF", "scan"),
        ("..", "document"),
        (".hidden.png", "hidden"),
        ("CON.pdf", "_CON"),
        ("lpt9.tar.pdf", "_lpt9.tar"),
        ("report. ", "report"),
        ("x" * 400 + ".pdf", "x" * 150),
        ("বাংলা " * 40, ("বাংলা " * 9).strip() + " বাং"),
        ("", "document"),
        ("a\x00b\ufeffc", "abc"),
        ("क\u200dष.jpeg", "क\u200dष"),
    ],
)
def test_the_start_of_a_file_name(name: str, stem: str) -> None:
    made = stem_of(name)

    assert len(made.encode()) <= 150
    assert made == stem or (name.startswith("বাংলা") and stem.startswith(made))


@pytest.mark.parametrize("seed", range(300))
def test_no_name_makes_an_unsafe_file_name(seed: int) -> None:
    chance = random.Random(seed)  # noqa: S311 - made names, not a secret
    alphabet = 'ab .\\/:*?"<>|\x00\x07\n\r\t\u202e\u2066\ufeff\u200cবাCON1é'
    name = "".join(chance.choice(alphabet) for _ in range(chance.randint(0, 400)))

    for kind in _KINDS:
        made = file_name(name, kind, as_read=True, partly=True, unsaved=True)  # type: ignore[arg-type]

        assert 0 < len(made.encode()) <= 255
        assert not set(made) & set('\\/:*?"<>|')
        assert not any(unicodedata.category(one) == "Cc" for one in made)
        assert "\u202e" not in made
        assert "\u2066" not in made
        assert not made.startswith((".", " "))
        assert disposition(made).isascii()


def test_a_process_that_hangs_is_ended_and_the_app_goes_on(tmp_path: Path) -> None:
    hangs = (sys.executable, "-c", "import time; time.sleep(600)")
    said: list[str] = []
    with running(files_command=hangs, files_time_limit=1.0, say=said.append) as app:
        made = download(app, "delivery", "xlsx")
        plain = download(app, "delivery", "json")
        state = app.call("/api/state")

    assert made.status == 503
    assert json.loads(made.body)["error"] == "It could not be made: it took too long."
    assert plain.status == 200
    assert state.status == 200
    assert any("the files were not made" in line for line in said)


def test_files_being_made_hold_nothing_else_up() -> None:
    hangs = (sys.executable, "-c", "import time; time.sleep(600)")
    with (
        running(files_command=hangs, files_time_limit=8.0) as app,
        ThreadPoolExecutor(1) as other,
    ):
        began = time.monotonic()
        made = other.submit(download, app, "delivery", "xlsx")
        time.sleep(0.5)
        statuses = [
            app.call("/api/state").status,
            app.call("/api/documents/delivery/pages/1").status,
            download(app, "delivery", "json").status,
        ]
        answered_in = time.monotonic() - began

        assert statuses == [200, 200, 200]
        assert answered_in < 6
        assert not made.done()
        assert made.result().status == 503


def test_a_file_of_changes_that_cannot_be_read_is_said_and_not_downloaded(
    tmp_path: Path,
) -> None:
    with running(folder=tmp_path) as app:
        put(app, corrected(app, _digit(app), document="delivery"), "delivery")
        [kept_file] = tmp_path.glob("*/*/corrections.json")
        kept_file.write_bytes(b"not JSON")
        found = offered(app, "delivery")
        fixes = download(app, "delivery", "corrections")
        markdown = download(app, "delivery", "markdown").body.decode()

    assert fixes.status == 409
    assert "cannot be read" in found["changed"][0]["text"] or any(
        "cannot be read" in line["text"] for line in found["changed"]
    )
    assert "none of them is in it" in markdown
    assert kept_file.read_bytes() == b"not JSON"


def test_unsaved_changes_are_named_in_the_files() -> None:
    with running() as app:
        markdown = download(app, "delivery", "markdown", "?unsaved=1").body.decode()
        fixes = download(app, "delivery", "corrections", "?unsaved=1")
        found = offered(app, "delivery", "?unsaved=1")

    said = "Changes made on the screen that are not saved are not in it."
    assert said in markdown
    assert said in [line["text"] for line in found["changed"]]
    assert saved_as(fixes) == "delivery-note-4471 (saved changes only) corrections.json"


def _ref(row: int, column: int) -> str:
    return f"{chr(ord('A') + column - 1)}{row}"


def _as_shown(value: str | float | None, text: str) -> bool:
    """Whether a cell of a workbook holds what the screen shows: the text, or the
    number that it is."""
    if isinstance(value, float):
        return float(text.replace(",", "")) == value
    return (value or "") == text


@pytest.mark.parametrize("sample", _SAMPLES)
def test_the_workbook_of_a_sample_has_its_tables_as_the_screen_shows_them(
    sample: str,
) -> None:
    pages = sorted((SAMPLES / sample / "pages").glob("*.json"))
    tables = [
        block["table"]
        for path in pages
        for one in json.loads(path.read_text("utf-8"))["elements"]
        for block in one["blocks"]
        if block["kind"] == "table"
    ]
    with running() as app:
        workbook = read_xlsx(download(app, sample, "xlsx").body)

    assert tables
    assert [name for name in workbook if name.startswith("Table ")] == [
        f"Table {number}" for number in range(1, len(tables) + 1)
    ]
    for number, table in enumerate(tables, 1):
        sheet = workbook[f"Table {number}"].from_row(6)
        values = sheet.rows()
        assert len(values) == table["rows"]
        assert max(len(row) for row in values) == table["columns"]
        for cell in table["cells"]:
            ref = _ref(cell["row"], cell["column"])
            assert _as_shown(sheet.value(ref), cell["text"]), (number, ref, cell)
        assert sheet.merged == {
            f"{_ref(cell['row'], cell['column'])}:"
            + _ref(
                cell["row"] + cell.get("row_span", 1) - 1,
                cell["column"] + cell.get("column_span", 1) - 1,
            )
            for cell in table["cells"]
            if "row_span" in cell or "column_span" in cell
        }


def test_a_document_with_no_result_has_nothing_to_check_and_nothing_to_take(
    tmp_path: Path,
) -> None:
    shutil.copytree(SAMPLES / "delivery", tmp_path / "bare")
    (tmp_path / "bare" / "result.json").unlink()
    with running(samples=tmp_path) as app:
        statuses = [
            app.call("/api/documents/bare/corrections/checked").status,
            app.call("/api/documents/bare/downloads").status,
        ]

    assert statuses == [204, 404]


def test_a_name_that_reads_as_a_formula_or_as_markup_stays_text(
    tmp_path: Path,
) -> None:
    name = "=HYPERLINK(1)<img src=x>[a](b)\x07.pdf"
    with running(opened=_opened(tmp_path, name)) as app:
        opened_document(app)
        made = {kind: download(app, "opened", kind) for kind in _KINDS}

    assert {kind: one.status for kind, one in made.items()} == dict.fromkeys(
        _KINDS, 200
    )
    markdown = made["markdown"].body.decode()
    # Escaped, so that it is shown as it is and neither a tag nor a link.
    assert "\\<img src=x>[a\\](b)" in markdown
    assert markdown.count("<img") == markdown.count("\\<img")
    assert formulas(made["xlsx"].body) == []
    assert external_targets(made["xlsx"].body) == []
    with zipfile.ZipFile(io.BytesIO(made["csv"].body)) as held:
        notes = held.read("notes.csv").decode("utf-8-sig")
    assert not any(line.startswith("=") for line in notes.splitlines())


_TABLE = (
    "<table><tr><th>Item</th><th>Amount</th></tr>"
    "<tr><td>Pens</td><td>4</td></tr></table>"
)


def _with_findings(tmp_path: Path) -> tuple[Path, Path]:
    """A result of 1.1.0: a table that may have lost a column, one too small to
    be judged, a footnote, and a text said to be in Latin letters."""
    elements = [
        element(1, type="table", text=_TABLE, text_format="html"),
        element(2, type="footnote", layout_label="footnote", text="A note."),
        element(3, type="table", text=_TABLE, text_format="html"),
        element(4, type="paragraph", text="The last line."),
    ]
    document, result = files(tmp_path, plain_pages(1), elements)
    made = json.loads(result.read_bytes()) | {
        "schema_version": "1.1.0",
        "findings": [
            {
                "check": "language_script",
                "rule": "latin_only",
                "kind": "doubtful",
                "reason": "The text came back in Latin letters.",
            },
            {
                "check": "lost_column",
                "rule": "ruled_column",
                "kind": "doubtful",
                "page": 1,
                "element": "p1-1",
                "reason": "This table may have lost a column in reading.",
            },
            {
                "check": "lost_column",
                "rule": "small_table",
                "kind": "could_not_be_judged",
                "page": 1,
                "element": "p1-3",
                "reason": "This table is too small to be judged.",
            },
        ],
        "checks": [
            {"id": "language_script", "state": "done"},
            {
                "id": "lost_column",
                "state": "incomplete",
                "why": "Not every table was looked at.",
            },
        ],
    }
    result.write_bytes(json.dumps(made).encode())
    return document, result


def _finding_of(app: Running, check: str) -> str:
    page = answered(app, "/api/documents/opened/pages/1")
    [found] = [
        one["id"]
        for one in page["findings"]
        if one["check"] == check and one["kind"] == "doubtful" and "element" in one
    ]
    return found


def test_what_the_result_says_of_itself_is_in_every_file(tmp_path: Path) -> None:
    opened = _with_findings(tmp_path)
    with running(opened=opened) as app:
        opened_document(app)
        made = {kind: download(app, "opened", kind) for kind in _KINDS}
        said = [line["text"] for line in offered(app, "opened")["read"]]

    assert {kind: one.status for kind, one in made.items()} == dict.fromkeys(
        _KINDS, 200
    )
    assert made["json"].body == opened[1].read_bytes()
    lost = "[Table p1-1 on page 1: may have lost a column]"
    latin = "[Text of the whole document: in Latin letters, may be misread]"
    note = "[Footnote p1-2 on page 1] A note."
    markdown = made["markdown"].body.decode()
    for line in (lost, latin, note):
        assert line in markdown, markdown
    assert markdown.count(latin) == 1
    # The footnote stands after the body of its page.
    assert markdown.index("The last line.") < markdown.index(note)
    assert "1 small table was not checked for a lost column." in said
    assert (
        "Not every table could be checked for a lost column. "
        "Not every table was looked at." in said
    )
    workbook = read_xlsx(made["xlsx"].body)
    rows = workbook["Findings"].rows()
    for reason in (
        "The text came back in Latin letters.",
        "This table may have lost a column in reading.",
        "This table is too small to be judged.",
    ):
        assert any(reason in row for row in rows), (reason, rows)
    checks = {row[0]: row[1:] for row in workbook["Checks"].rows()[1:]}
    assert checks["Whether a table may have lost a column"][0] == "In part"
    listed = [row for row in workbook["Tables"].rows() if row and len(row) > 9]
    assert any("may have lost a column" in str(cell) for row in listed for cell in row)
    with zipfile.ZipFile(io.BytesIO(made["csv"].body)) as held:
        assert "extra-1-checks.csv" in held.namelist()


def test_what_a_person_answered_of_a_finding_is_said_and_not_dropped(
    tmp_path: Path,
) -> None:
    with running(opened=_with_findings(tmp_path)) as app:
        opened_document(app)
        lost = _finding_of(app, "lost_column")
        cell = {
            "place": {"element": "p1-1", "block": 1, "row": 2, "column": 2},
            "read": "4",
            "now": "5",
            "at": _AT,
        }
        status, said = put(app, corrected(app, looked_at(lost), cell))
        markdown = download(app, "opened", "markdown").body.decode()
        workbook = read_xlsx(download(app, "opened", "xlsx").body)

    assert status == 200, said
    line = "[Table p1-1 on page 1: may have lost a column]"
    # The line stays, also over the corrected table, and says what was answered.
    assert f"{line}\n\n*Left as read by you.*" in markdown, markdown
    assert "<td>5</td>" in markdown
    assert "> 1 marked place that you left as read, on page 1.\n" in markdown
    assert (
        "> Left as read by you, page 1, table p1-1: This table may have lost a "
        "column in reading.\n" in markdown
    )
    assert any("Left as read by you" in row for row in workbook["Findings"].rows())
    # The list of tables says what was found, and that it was called right.
    listed = [str(cell) for row in workbook["Tables"].rows() for cell in row if cell]
    assert "read; may have lost a column, left as read by you" in listed, listed
    assert "read; may have lost a column" not in listed


def test_text_of_a_result_is_only_text_and_its_reordering_marks_are_shown(
    tmp_path: Path,
) -> None:
    document, result = _with_findings(tmp_path)
    made = json.loads(result.read_bytes())
    said = "=1+2 <b>bold</b> [x](y) \u202egnp.exe\x1b[31m"
    made["findings"][1]["reason"] = said
    made["findings"][1]["found"] = "\u202eabc"
    made["checks"][1]["why"] = said
    result.write_bytes(json.dumps(made).encode())
    with running(opened=(document, result)) as app:
        opened_document(app)
        lost = _finding_of(app, "lost_column")
        put(app, corrected(app, looked_at(lost)))
        files_ = {kind: download(app, "opened", kind) for kind in _KINDS}

    markdown = files_["markdown"].body.decode()
    assert "\u202e" not in markdown
    assert "\x1b" not in markdown
    assert "\u27e8U+202E\u27e9gnp.exe\u27e8U+001B\u27e9" in markdown
    assert markdown.count("<b>") == markdown.count("\\<b>")
    workbook = files_["xlsx"].body
    assert formulas(workbook) == []
    assert external_targets(workbook) == []
    cells = [
        str(cell)
        for sheet in read_xlsx(workbook).values()
        for row in sheet.rows()
        for cell in row
    ]
    assert any("[RLO]gnp.exe[U+001B]" in cell for cell in cells)
    assert not any("\u202e" in cell or "\x1b" in cell for cell in cells)
    with zipfile.ZipFile(io.BytesIO(files_["csv"].body)) as held:
        for name in held.namelist():
            text = held.read(name).decode("utf-8-sig")
            assert "\u202e" not in text, name
            assert not any(line.startswith("=") for line in text.splitlines()), name
    # The result itself is as it was read.
    assert files_["json"].body == result.read_bytes()


def test_a_mark_that_reorders_what_was_read_is_written_out_and_still_corrected(
    tmp_path: Path,
) -> None:
    cell = "\u202e001"
    elements = [
        element(1, type="paragraph", text="Total \u2067due\u2069\r\nnow."),
        element(
            2,
            type="table",
            text="<table><tr><th>Item</th><th>Amount</th></tr>"
            f"<tr><td>Pens</td><td>{cell}</td></tr></table>",
            text_format="html",
        ),
    ]
    opened = files(tmp_path, plain_pages(1), elements)
    with running(opened=opened) as app:
        opened_document(app)
        read = download(app, "opened", "markdown").body.decode()
        change_ = {
            "place": {"element": "p1-2", "block": 1, "row": 2, "column": 2},
            "read": cell,
            "now": "100",
            "at": _AT,
        }
        status, said = put(app, corrected(app, change_))
        made = {kind: download(app, "opened", kind) for kind in _KINDS}

    assert status == 200, said
    assert "\u2067" not in read
    assert "\u202e" not in read
    # The Markdown is core's writer's, which shows them by their number.
    assert "Total \u27e8U+2067\u27e9due\u27e8U+2069\u27e9" in read
    assert "<td>\u27e8U+202E\u27e9001</td>" in read
    assert "<td>100</td>" in made["markdown"].body.decode()
    workbook = read_xlsx(made["xlsx"].body)
    assert workbook["Table 1"].from_row(6).value("B2") == 100
    cells = [
        str(value)
        for sheet in workbook.values()
        for row in sheet.rows()
        for value in row
    ]
    assert not any("\u202e" in value for value in cells)
    assert any("[RLO]001" in value for value in cells)
    assert made["json"].body == opened[1].read_bytes()


def test_a_finding_about_the_whole_document_names_no_page(tmp_path: Path) -> None:
    with running(opened=_with_findings(tmp_path)) as app:
        opened_document(app)
        page = answered(app, "/api/documents/opened/pages/1")
        [whole] = [one for one in page["findings"] if one.get("whole_document")]
        open_ = download(app, "opened", "markdown").body.decode()
        status, said = put(app, corrected(app, looked_at(whole["id"])))
        markdown = download(app, "opened", "markdown").body.decode()
        rows = read_xlsx(download(app, "opened", "xlsx").body)["Findings"].rows()
        listed_ = download(app, "opened", "csv").body

    assert status == 200, said
    assert "on page 1 and on the whole document" in open_
    reason = "The text came back in Latin letters."
    assert f"> Left as read by you, the whole document: {reason}" in markdown
    assert "1 marked place that you left as read, on the whole document." in markdown
    line = "[Text of the whole document: in Latin letters, may be misread]"
    assert f"{line}\n\n*Left as read by you.*" in markdown
    [row] = [row for row in rows if reason in row]
    assert "Whole document" in row
    with zipfile.ZipFile(io.BytesIO(listed_)) as held:
        findings = held.read("findings.csv").decode("utf-8-sig")
    [written] = [one for one in csv.reader(findings.splitlines()) if reason in one]
    assert written[1] == "Whole document"


def test_two_findings_that_differ_only_in_what_was_found_stay_two(
    tmp_path: Path,
) -> None:
    document, result = _with_findings(tmp_path)
    made = json.loads(result.read_bytes())
    lost = made["findings"][1]
    made["findings"] = [{**lost, "found": "4"}, {**lost, "found": "7"}]
    result.write_bytes(json.dumps(made).encode())
    with running(opened=(document, result)) as app:
        opened_document(app)
        rows = read_xlsx(download(app, "opened", "xlsx").body)["Findings"].rows()

    assert len([row for row in rows if lost["reason"] in row]) == 2


def _three_sums(tmp_path: Path) -> tuple[Path, Path]:
    """Two tables with a wrong total each, and a third that may have lost a
    column."""
    wrong = (
        "<table><tr><th>Item</th><th>Amount</th></tr><tr><td>a</td><td>10.00</td>"
        "</tr><tr><td>b</td><td>20.00</td></tr><tr><td>Total</td><td>35.00</td></tr>"
        "</table>"
    )
    elements = [
        element(n, type="table", text=wrong, text_format="html") for n in (1, 2, 3)
    ]
    document, result = files(tmp_path, plain_pages(1), elements)
    made = json.loads(result.read_bytes()) | {
        "schema_version": "1.1.0",
        "findings": [
            {
                "check": "lost_column",
                "rule": "ruled_column",
                "kind": "doubtful",
                "page": 1,
                "element": "p1-3",
                "reason": "This table may have lost a column in reading.",
            }
        ],
        "checks": [{"id": "lost_column", "state": "done"}],
    }
    result.write_bytes(json.dumps(made).encode())
    return document, result


def _cell(element_: str, row: int, read: str, now: str) -> dict[str, Any]:
    place = {"element": element_, "block": 1, "row": row, "column": 2}
    return {"place": place, "read": read, "now": now, "at": _AT}


def test_a_sum_put_right_marks_nothing_in_the_workbook_and_the_csv_files(
    tmp_path: Path,
) -> None:
    with running(opened=_three_sums(tmp_path)) as app:
        opened_document(app)
        fix = _cell("p1-1", 4, "35.00", "30.00")
        status, said = put(app, corrected(app, fix))
        written = download(app, "opened", "xlsx").body
        zipped = download(app, "opened", "csv").body
        markdown = download(app, "opened", "markdown").body.decode()
        screen = [line["text"] for line in offered(app, "opened")["changed"]]

    assert status == 200, said
    sheets = read_xlsx(written)
    # The count of open and settled is for the files: the screen says each thing
    # in the lines above, in its own units.
    settled = "Findings: 3 open, 1 settled."
    assert not [line for line in screen if line.startswith("Findings: ")]
    assert f"> {settled}\n" in markdown
    top = [str(row[0]) for row in sheets["Tables"].rows() if row and row[0]]
    assert top.count(settled) == 1
    assert "3 findings to look at:" in top
    first = sheets["Table 1"]
    assert not any("Does not add up" in note for note in first.comments.values())
    assert any(
        "Status: read. Findings: none open, 1 settled." in str(row[0])
        for row in first.rows()
        if row
    )
    rows = [
        row for row in sheets["Findings"].rows() if "Adds up with your change" in row
    ]
    assert len(rows) == 1
    with zipfile.ZipFile(io.BytesIO(zipped)) as held:
        tables = list(
            csv.reader(held.read("tables.csv").decode("utf-8-sig").splitlines())
        )
    with zipfile.ZipFile(io.BytesIO(zipped)) as held:
        assert settled in held.read("notes.csv").decode("utf-8-sig")
    column = tables[0].index("Findings")
    assert tables[1][column] == "none open, 1 settled"


def test_only_the_tables_that_were_checked_again_are_said_to_be(tmp_path: Path) -> None:
    with running(opened=_three_sums(tmp_path)) as app:
        opened_document(app)
        both = [
            _cell("p1-1", 4, "35.00", "30.00"),
            _cell("p1-3", 4, "35.00", "30.00"),
        ]
        status, said = put(app, corrected(app, *both))
        screen = [line["text"] for line in offered(app, "opened")["changed"]]

    assert status == 200, said
    # The third table may have lost a column, and nothing has looked at that again.
    assert "1 of the 2 tables you changed was checked again." in screen
    assert "Each table you changed was checked again." not in screen
    assert "1 change of yours was not checked." in screen


def test_every_open_finding_is_in_the_markdown_with_its_place_and_reason(
    tmp_path: Path,
) -> None:
    with running(opened=_three_sums(tmp_path)) as app:
        opened_document(app)
        made = download(app, "opened", "markdown").body.decode()

    for name in ("p1-1", "p1-2", "p1-3"):
        assert f"> Does not add up, page 1, table {name}, row 4, column 2: " in made
    assert (
        "> Doubtful, page 1, table p1-3: This table may have lost a column in "
        "reading." in made
    )
    # The most pressing first.
    assert made.index("> Does not add up,") < made.index("> Doubtful,")


def test_as_read_holds_nothing_that_was_typed(tmp_path: Path) -> None:
    typed = "MY-PRIVATE-NOTE"
    with running(opened=_three_sums(tmp_path)) as app:
        opened_document(app)
        entries = [
            _cell("p1-1", 2, "10.00", typed),
            {
                "row_added": {"id": "n", "element": "p1-2", "block": 1, "before": 4},
                "now": [typed, typed],
                "at": _AT,
            },
        ]
        status, said = put(app, corrected(app, *entries))
        made = {
            kind: download(app, "opened", kind, "?as_read=1").body
            for kind in ("markdown", "xlsx", "csv")
        }
        screen = [line["text"] for line in offered(app, "opened")["read"]]

    assert status == 200, said
    assert "As read: your 2 changes are not in it." in screen
    assert typed not in made["markdown"].decode()
    cells = [
        str(value)
        for sheet in read_xlsx(made["xlsx"]).values()
        for row in sheet.rows()
        for value in row
    ]
    assert not any(typed in value for value in cells)
    with zipfile.ZipFile(io.BytesIO(made["csv"])) as held:
        names = held.namelist()
        assert "corrections.csv" not in names
        for name in names:
            assert typed not in held.read(name).decode("utf-8-sig"), name


def test_a_line_stands_by_its_own_part_whatever_another_part_says(
    tmp_path: Path,
) -> None:
    lost = "[Table p1-3 on page 1: may have lost a column]"
    elements = [
        element(1, type="code", text=f"<!-- element p1-2 failed -->\n{lost}"),
        element(2, status="failed"),
        element(3, type="table", text=_TABLE, text_format="html"),
    ]
    document, result = files(tmp_path, plain_pages(1), elements)
    made = json.loads(result.read_bytes()) | {
        "schema_version": "1.1.0",
        "findings": [
            {
                "check": "lost_column",
                "rule": "ruled_column",
                "kind": "doubtful",
                "page": 1,
                "element": "p1-3",
                "reason": "This table may have lost a column in reading.",
            }
        ],
        "checks": [{"id": "lost_column", "state": "done"}],
    }
    result.write_bytes(json.dumps(made).encode())
    with running(opened=(document, result)) as app:
        opened_document(app)
        lost_id = _finding_of(app, "lost_column")
        put(app, corrected(app, looked_at(lost_id)))
        markdown = download(app, "opened", "markdown").body.decode()

    body = markdown.split("\n\n", 1)[1]
    code = body.split("```")[1]
    assert "A part of page 1 was not read." not in code
    assert "Left as read by you" not in code
    assert (
        "<!-- element p1-2 failed -->\n\n*A part of page 1 was not read.*"
        in body.split("```")[2]
    )
    assert f"{lost}\n\n*Left as read by you.*" in body.split("```")[2]


def test_no_reference_stands_for_a_character_that_reorders_the_text(
    tmp_path: Path,
) -> None:
    said = "&#x202E;abc &rlm; &#8238; &amp;#x202E; R&amp;D"
    elements = [
        element(1, text=said),
        element(
            2,
            type="table",
            text=f"<table><tr><td>{said}</td></tr></table>",
            text_format="html",
        ),
        element(3, type="code", text="&#x202E; stays in code"),
    ]
    with running(opened=files(tmp_path, plain_pages(1), elements)) as app:
        opened_document(app)
        markdown = download(app, "opened", "markdown").body.decode()

    paragraph, table, code = markdown.split("\n\n")[-3:]
    # In a paragraph the screen shows a reference as it is written.
    assert "&amp;#x202E;abc &amp;rlm; &amp;#8238; &amp;#x202E; R&amp;D" in paragraph
    # In a table too, as core writes it.
    assert "&amp;#x202E;abc &amp;rlm; &amp;#8238; &amp;#x202E; R&amp;D" in table
    assert "&#x202E; stays in code" in code


def test_the_parts_are_written_as_core_writes_them(tmp_path: Path) -> None:
    footnote = element(
        2, type="footnote", layout_label="footnote", text="A note on the page."
    )
    elements = [
        element(1, type="title", text="Title"),
        footnote,
        element(3, text="A sentence that runs on to the"),
        element(4, type="header", layout_label="header", text="Header"),
        element(1, 2, text="next page."),
        element(2, 2, type="table", text=_TABLE, text_format="html"),
        element(3, 2, type="figure", text="", layout_label="image"),
    ]
    document, result = files(tmp_path, plain_pages(2), elements)
    with running(opened=(document, result)) as app:
        opened_document(app)
        markdown = download(app, "opened", "markdown").body.decode()

    read = Result.model_validate_json(result.read_bytes())
    assert markdown.endswith("\n\n" + to_markdown(read.elements))


def test_control_characters_of_a_table_shown_as_text_are_in_every_file(
    tmp_path: Path,
) -> None:
    text = "<table><tr><td>a\x00b\x01c\x0cd</td></tr></table>"
    elements = [element(1, type="table", text=text, text_format="html")]
    with running(opened=files(tmp_path, plain_pages(1), elements)) as app:
        opened_document(app)
        workbook = read_xlsx(download(app, "opened", "xlsx").body)
        markdown = download(app, "opened", "markdown").body.decode()

    written = "a[U+0000]b[U+0001]c[U+000C]d"
    cells = [str(v) for s in workbook.values() for row in s.rows() for v in row]
    assert written in cells
    assert "a\u27e8U+0000\u27e9b\u27e8U+0001\u27e9c" in markdown


def test_no_file_is_offered_that_cannot_hold_the_tables(tmp_path: Path) -> None:
    elements = [
        element(n, type="table", text=_TABLE, text_format="html")
        for n in range(1, 2_002)
    ]
    with running(opened=files(tmp_path, plain_pages(1), elements)) as app:
        opened_document(app)
        offer = offered(app, "opened")

    assert offer["tables"] == 2_001
    assert "more than 2,000 tables" in offer["no_excel"]
    assert "no_csv" not in offer


def test_with_only_a_row_added_the_table_is_checked_and_its_marks_keep_their_row(
    tmp_path: Path,
) -> None:
    row = {
        "row_added": {"id": "n", "element": "p1-1", "block": 1, "before": 2},
        "now": ["x", ""],
        "at": _AT,
    }
    with running(opened=_three_sums(tmp_path)) as app:
        opened_document(app)
        status, said = put(app, corrected(app, row))
        checked = answered(app, "/api/documents/opened/corrections/checked")
        workbook = read_xlsx(download(app, "opened", "xlsx").body)

    assert status == 200, said
    assert [one["element"] for one in checked["tables"]] == ["p1-1"]
    listed_ = [
        row_
        for row_ in workbook["Findings"].rows()
        if "p1-1" in row_ and "Does not add up" in row_
    ]
    [found] = listed_
    # The total stands a row lower, and so does what marks it.
    assert "5" in found
    assert workbook["Table 1"].from_row(6).comments["B5"].startswith("Does not add up")


def test_what_was_left_as_read_is_said_of_the_document_as_read(
    tmp_path: Path,
) -> None:
    with running(opened=_three_sums(tmp_path)) as app:
        opened_document(app)
        page = answered(app, "/api/documents/opened/pages/1")
        [first] = [
            one["id"] for one in page["findings"] if one.get("element") == "p1-1"
        ]
        status, said = put(app, corrected(app, looked_at(first)))
        screen = [line["text"] for line in offered(app, "opened")["read"]]

    assert status == 200, said
    assert "1 marked place that you left as read, on page 1." in screen


_PAIR = "| Item | Amount |\n|---|---|\n| a | 10.00 |\n| b | 20.00 |\n| Total | 30.00 |"


@pytest.mark.parametrize("as_type", ["table", "other"])
def test_a_part_with_two_tables_is_in_every_file_with_its_changes(
    tmp_path: Path, as_type: str
) -> None:
    text = f"{_PAIR}\n\nBetween.\n\n{_PAIR.replace('30.00', '99.00')}"
    elements = [element(1, type=as_type, text=text, text_format="markdown")]

    def cell(block: int, row: int, column: int, read: str, now: str) -> dict[str, Any]:
        place = {"element": "p1-1", "block": block, "row": row, "column": column}
        return {"place": place, "read": read, "now": now, "at": _AT}

    added_row = {
        "row_added": {"id": "z", "element": "p1-1", "block": 3, "before": 2},
        "now": ["added", "1.00"],
        "at": _AT,
    }
    with running(opened=files(tmp_path, plain_pages(1), elements)) as app:
        opened_document(app)
        status, said = put(
            app,
            corrected(
                app,
                cell(1, 2, 2, "10.00", "11.00"),
                cell(3, 4, 2, "99.00", "hello"),
                added_row,
            ),
        )
        markdown = download(app, "opened", "markdown").body.decode()
        workbook = read_xlsx(download(app, "opened", "xlsx").body)
        zipped = download(app, "opened", "csv").body
        result = download(app, "opened", "json").body

    assert status == 200, said
    body = markdown.split("\n\n", 1)[1]
    first, between, second = body.partition("Between.")
    assert between
    assert "11.00" in first
    assert "hello" not in first
    assert "hello" in second
    assert "added" in second
    # What was not changed stands as it was read.
    assert "20.00" in first
    assert "20.00" in second
    cells = [str(v) for one in workbook.values() for row in one.rows() for v in row]
    assert {"hello", "added"} <= set(cells)
    with zipfile.ZipFile(io.BytesIO(zipped)) as held:
        assert "hello" in held.read("table-002.csv").decode("utf-8-sig")
    assert b"hello" not in result


@pytest.mark.parametrize(
    "reference",
    [
        "&#x202E",
        "&#8238",
        "&#X202e",
        "&#x000000000000202E;",
        "&#00000000000008238;",
        "&#x2067",
        "&#7",
    ],
)
def test_no_form_of_a_numbered_reference_reorders_a_table(
    tmp_path: Path, reference: str
) -> None:
    table = f"<table><tr><td>ab {reference} cd</td></tr></table>"
    elements = [element(1, type="table", text=table, text_format="html")]
    with running(opened=files(tmp_path, plain_pages(1), elements)) as app:
        opened_document(app)
        markdown = download(app, "opened", "markdown").body.decode()

    body = markdown.split("\n\n", 1)[1]
    # As core writes it: a renderer shows the reference as it is printed.
    assert f"ab &amp;{reference[1:]} cd" in body, body


def test_the_files_say_that_no_sums_were_checked(tmp_path: Path) -> None:
    text = "| Item | Amount |\n|---|---|\n| a | 1.00 |\n| মোট | 9.00 |"
    table = element(1, type="table", text=text, text_format="markdown")
    opened = files(tmp_path, plain_pages(1), [table])
    said = "No stated total was recognised in its tables, so no sums were checked."
    with running(opened=opened) as app:
        opened_document(app)
        workbook = read_xlsx(download(app, "opened", "xlsx").body)
        read = [line["text"] for line in offered(app, "opened")["read"]]

    assert said in read
    assert not any(one.startswith("Not checked: sums") for one in read)
    checks = {row[0]: row[1:] for row in workbook["Checks"].rows()[1:]}
    assert checks["Shape of tables"][0] == "Done"
    assert checks["Sums of stated totals"] == ["Could not run", said]

    # A change may have made a total recognisable: a file with it says what was
    # so as the document was read.
    with running(opened=opened) as app:
        opened_document(app)
        typed = change("p1-1", "মোট", "Total", row=3, column=1)
        assert put(app, corrected(app, typed))[0] == 200
        changed = [line["text"] for line in offered(app, "opened")["changed"]]

    assert said not in changed
    assert "No stated total was recognised in its tables as they were read." in changed


_UNCOUNTED = "Shape and stated totals of tables"
_HELD = "Shape of tables and their stated totals (1 adds up)"
_MARKED = "Shape of tables and their stated totals (1 is marked)"
_NO_SUMS = "No stated total was recognised in its tables, so no sums were checked."
_NONE_AS_READ = "No stated total was recognised in its tables as they were read."
_DONE = ["Done", ""]


@pytest.mark.parametrize(
    ("total", "typed", "read", "changed", "fails"),
    [
        pytest.param(
            ("Total", "3.00"),
            ("1.00", "1.50", 2, 2),
            {_HELD: _DONE},
            {_UNCOUNTED: _DONE},
            True,
            id="a sum that held and now fails",
        ),
        pytest.param(
            ("Total", "9.00"),
            ("1.00", "7.00", 2, 2),
            {_MARKED: _DONE},
            {_UNCOUNTED: _DONE},
            False,
            id="a sum that failed and now holds",
        ),
        pytest.param(
            ("कुल", "9.00"),
            ("कुल", "Total", 4, 1),
            {
                "Shape of tables": _DONE,
                "Sums of stated totals": ["Could not run", _NO_SUMS],
            },
            {
                "Shape of tables": _DONE,
                "Sums of stated totals": ["Could not run", _NONE_AS_READ],
            },
            True,
            id="a total that is recognised once it is typed",
        ),
    ],
)
def test_the_sheet_of_checks_does_not_contradict_the_findings(
    tmp_path: Path,
    total: tuple[str, str],
    typed: tuple[str, str, int, int],
    read: dict[str, list[str]],
    changed: dict[str, list[str]],
    fails: bool,
) -> None:
    text = "| Item | Amount |\n|---|---|\n| a | 1.00 |\n| b | 2.00 |\n"
    text += f"| {total[0]} | {total[1]} |"
    table = element(1, type="table", text=text, text_format="markdown")
    was, now, row, column = typed

    def sheets(app: Running, rest: str = "") -> list[tuple[dict[str, Any], str]]:
        """What the checks, and the findings, are said to be: in Excel and in CSV."""
        book = read_xlsx(download(app, "opened", "xlsx", rest).body)
        with zipfile.ZipFile(
            io.BytesIO(download(app, "opened", "csv", rest).body)
        ) as held:
            [checks, findings] = [
                list(csv.reader(io.StringIO(held.read(name).decode("utf-8-sig"))))
                for name in ("extra-1-checks.csv", "findings.csv")
            ]
        both = [(book["Checks"].rows(), book["Findings"].rows()), (checks, findings)]
        return [
            (
                {
                    str(name): [*(str(one or "") for one in more), ""][:2]
                    for name, *more in sheet[1:]
                    if name != "Every part found was read"
                },
                " ".join(
                    str(cell)
                    for one in found[1:]
                    for cell in one
                    if "add up to" in str(cell)
                ),
            )
            for sheet, found in both
        ]

    with running(opened=files(tmp_path, plain_pages(1), [table])) as app:
        opened_document(app)
        for checks, _ in sheets(app):
            assert {name: checks[name] for name in read} == read
        body = corrected(app, change("p1-1", was, now, row=row, column=column))
        assert put(app, body)[0] == 200
        for checks, _ in sheets(app, "?as_read=1"):
            assert {name: checks[name] for name in read} == read
        for checks, findings in sheets(app):
            assert {name: checks[name] for name in changed} == changed
            assert not [name for name in checks if "adds up" in name]
            assert _NO_SUMS not in str(checks)
            assert ("With your changes" in findings) is fails, findings


_WALES = "\U0001f3f4\U000e0067\U000e0062\U000e0077\U000e006c\U000e0073\U000e007f"


def test_what_is_not_seen_is_shown_in_each_file_and_in_one_form_each(
    tmp_path: Path,
) -> None:
    joined = "\u0915\u094d\u200d\u0937 \u09b0\u200c\u09cd\u09af"
    elements = [
        element(1, type="paragraph", text=f"Due\u200b on\U000e0041 {joined} {_WALES}"),
        element(
            2,
            type="table",
            text="<table><tr><th>Item</th><th>Amount</th></tr>"
            "<tr><td>Pens\u2060\ufeff</td><td>\u202e001</td></tr>"
            "<tr><td>in\u00adk 1\u180e2</td><td>\u1820\u180e\u1820\u200f</td></tr>"
            "</table>",
            text_format="html",
        ),
    ]
    with running(opened=files(tmp_path, plain_pages(1), elements)) as app:
        opened_document(app)
        made = {kind: download(app, "opened", kind) for kind in _KINDS}

    # The Markdown is the writer's own: by number, between angle brackets.
    markdown = made["markdown"].body.decode()
    for code in ("200B", "E0041", "2060", "FEFF", "202E"):
        assert f"\u27e8U+{code}\u27e9" in markdown, code
    assert "[U+" not in markdown
    assert "[RLO" not in markdown
    assert "RLO\\]" not in markdown
    assert joined in markdown
    assert _WALES in markdown
    # The tables, as the screen shows them.
    with zipfile.ZipFile(io.BytesIO(made["csv"].body)) as archive:
        written = "".join(
            archive.read(name).decode("utf-8-sig") for name in archive.namelist()
        )
    cells = [
        str(value)
        for sheet in read_xlsx(made["xlsx"].body).values()
        for row in sheet.rows()
        for value in row
    ]
    for held in (written, "\n".join(cells)):
        assert "Pens[U+2060][U+FEFF]" in held
        assert "[RLO]001" in held
        assert "in[U+00AD]k 1[U+180E]2" in held
        # Mongolian's own separator and a mark of direction are left.
        assert "\u1820\u180e\u1820\u200f" in held
        assert "\u2060" not in held
        assert "\ufeff" not in held


def test_what_is_said_of_the_files_says_of_which_moment_it_is() -> None:
    with running() as app:
        before = offered(app, "delivery")
        kept_at = kept(app, "delivery")
        status, said = put(app, corrected(app, document="delivery"), "delivery")
        after = offered(app, "delivery")

    assert status == 200, said
    assert before["result"] == kept_at["result"]
    assert before["revision"] == kept_at["revision"]
    assert after["revision"] == before["revision"] + 1
