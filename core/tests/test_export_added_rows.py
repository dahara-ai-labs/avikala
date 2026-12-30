"""Rows that a person added, a caption they put right and a place of a short row
they filled, in the Excel and CSV files (issue #276), with what a caller has to
say of the whole file and of each finding."""

import csv
import io

import pytest

from avikala.pipeline.export import (
    AddedRow,
    Correction,
    ExportFinding,
    Kind,
    sheet_tables,
)
from avikala.pipeline.export_csv import to_csv
from avikala.pipeline.export_xlsx import to_xlsx
from avikala.result import Result
from export_support import element, html, of_tables, result
from test_export_xlsx import book, listed, said
from xlsx_reader import external_targets, formulas, read_xlsx

_LOST = html(
    ["Item", "Amount"],
    ["Pens", "1.00"],
    ["Glue", "4.00"],
    ["Total", "7.00"],
    head=1,
    caption="Sails",
)


def files(source: object, **given: object) -> dict[str, list[list[str]]]:
    return {
        name: list(csv.reader(io.StringIO(data.decode("utf-8-sig"), newline="")))
        for name, data in to_csv(source, **given).items()  # type: ignore[arg-type]
    }


def test_an_added_row_stands_in_its_place_and_is_checked_with_the_rest() -> None:
    row = AddedRow(
        element_id="p1-1",
        before=4,
        texts=("Paper", "2.00"),
        at="2027-01-05T10:12:00Z",
    )

    sheets = book(of_tables(_LOST), corrections=[row])

    table = sheets["Table 1"]
    assert table.rows() == [
        ["Item", "Amount"],
        ["Pens", 1],
        ["Glue", 4],
        ["Paper", 2],
        ["Total", 7],
    ]
    assert table.cells["B4"].fill
    assert table.comments["A4"] == "Added by a person."
    # With the row, the total adds up.
    assert listed(sheets["Findings"]) == []
    assert listed(sheets["Corrections"]) == [
        {
            "Table": "Table 1",
            "Page": 1.0,
            "Element": "p1-1",
            "Row": 4.0,
            "Column": None,
            "Read": None,
            "Said to be read": None,
            "Corrected to": "Paper | 2.00",
            "When": "2027-01-05T10:12:00Z",
            "In the tables": "yes: a row added",
        }
    ]
    assert "1 correction is in these tables" in said(sheets["Tables"])
    kept = {row["Cell"]: row for row in listed(sheets["As read"])}
    assert (kept["B9"]["Text as read"], kept["B9"]["Corrected to"]) == (None, "2.00")
    assert kept["B9"]["Note"] == "Added by a person."


def test_a_cell_below_an_added_row_is_still_the_one_that_was_corrected() -> None:
    given = [
        Correction(element_id="p1-1", row=4, column=2, read="7.00", now="6.00"),
        AddedRow(element_id="p1-1", before=2, texts=("Ink", "1.00")),
    ]

    sheets = book(of_tables(_LOST), corrections=given)

    assert sheets["Table 1"].rows()[1:] == [
        ["Ink", 1],
        ["Pens", 1],
        ["Glue", 4],
        ["Total", 6],
    ]
    assert sheets["Table 1"].comments["B5"] == (
        "Corrected by a person. It was read as: 7.00"
    )
    assert [(one["Row"], one["Column"]) for one in listed(sheets["Corrections"])] == [
        (5.0, 2.0),
        (2.0, None),
    ]
    assert sheets["Corrections"].links == {"A2": "'Table 1'!B10", "A3": "'Table 1'!A7"}


def test_rows_that_are_not_put_in_are_listed_with_why() -> None:
    given = [
        AddedRow(element_id="p1-1", before=1, texts=("a", "b")),
        AddedRow(element_id="p1-1", before=9, texts=("a", "b")),
        AddedRow(element_id="p1-1", before=2, texts=("a",)),
        AddedRow(element_id="p1-2", before=2, texts=("a", "b")),
        AddedRow(element_id="nowhere", before=2, texts=("a", "b")),
    ]
    source = result(
        element(_LOST),
        element(
            "Words.",
            element_id="p1-2",
            order=1,
            kind="paragraph",
            text_format=None,
        ),
    )

    sheets = book(source, corrections=given)

    assert len(sheets["Table 1"].rows()) == 4
    assert [one["In the tables"] for one in listed(sheets["Corrections"])] == [
        "no: a row is added below the header rows",
        "no: the table has no row to add it before",
        "no: an added row has a text for each column",
        "no: it is of no table",
        "no: the result has no such element",
    ]
    assert "No corrections are in these tables." in said(sheets["Tables"])


def test_added_rows_can_be_listed_without_being_put_in() -> None:
    row = AddedRow(element_id="p1-1", before=4, texts=("Paper", "2.00"))

    sheets = book(of_tables(_LOST), corrections=[row], apply_corrections=False)

    assert len(sheets["Table 1"].rows()) == 4
    assert [f["Kind"] for f in listed(sheets["Findings"])] == ["Does not add up"]
    [listed_row] = listed(sheets["Corrections"])
    assert listed_row["In the tables"] == "no: the tables are as read"
    assert listed_row["Row"] == 4


def test_a_caption_that_was_put_right_is_the_tables() -> None:
    fix = Correction(element_id="p1-1", read="Sails", now="=Sales")

    written = to_xlsx(of_tables(_LOST), corrections=[fix])

    sheets = read_xlsx(written)
    assert sheets["Table 1"].value("A3") == "=Sales"
    assert formulas(written) == []
    assert external_targets(written) == []
    [index] = [row for row in sheets["Tables"].rows() if row and row[0] == "Table 1"]
    assert index[-1] == "=Sales"
    [listed_fix] = listed(book(of_tables(_LOST), corrections=[fix])["Corrections"])
    assert (listed_fix["Read"], listed_fix["In the tables"]) == ("Sails", "yes")
    assert files(of_tables(_LOST), corrections=[fix])["tables.csv"][1][-1] == "'=Sales"


def test_a_caption_that_does_not_read_so_is_not_changed() -> None:
    fix = Correction(element_id="p1-1", read="Sales", now="Sails!")

    sheets = book(of_tables(_LOST), corrections=[fix])

    [listed_fix] = listed(sheets["Corrections"])
    assert listed_fix["In the tables"] == (
        "no: the caption does not read as the correction says"
    )


def test_a_place_of_a_short_row_can_be_filled() -> None:
    short = html(["a", "b", "c"], ["d"])
    fix = Correction(element_id="p1-1", row=2, column=3, read="", now="=f")

    written = to_xlsx(of_tables(short), corrections=[fix])

    sheets = book(of_tables(short), corrections=[fix])
    assert sheets["Table 1"].rows() == [["a", "b", "c"], ["d", None, "=f"]]
    assert sheets["Table 1"].comments["C2"] == (
        "Typed by a person, where nothing was read."
    )
    assert formulas(written) == []
    made = files(of_tables(short), corrections=[fix])
    assert made["table-001.csv"] == [
        ["a", "b", "c"],
        ["d", "", "'=f"],
    ]
    # It stays to be seen as a correction: listed as one, and coloured.
    [one] = listed(sheets["Corrections"])
    assert (one["Row"], one["Column"], one["In the tables"]) == (2, 3, "yes")
    assert made["corrections.csv"][1][-1] == "yes"
    assert sheets["Table 1"].cells["C2"].fill
    assert not sheets["Table 1"].cells["A2"].fill


def test_an_added_row_that_starts_like_a_formula_stays_text() -> None:
    row = AddedRow(element_id="p1-1", before=3, texts=("=HYPERLINK(1)", "-2+3"))

    written = to_xlsx(of_tables(_LOST), corrections=[row])
    made = files(of_tables(_LOST), corrections=[row])

    assert formulas(written) == []
    assert made["table-001.csv"][2] == ["'=HYPERLINK(1)", "'-2+3"]
    assert made["corrections.csv"][1][7] == "'=HYPERLINK(1) | -2+3"


def test_what_is_said_of_the_whole_file_stands_first() -> None:
    notes = ["Page 2 was not read.", "=not a formula"]

    written = to_xlsx(of_tables(_LOST), notes=notes)
    made = files(of_tables(_LOST), notes=notes)

    sheet = read_xlsx(written)["Tables"]
    assert [sheet.value("A1"), sheet.value("A2")] == notes
    assert formulas(written) == []
    said_ = [["Note"], ["Page 2 was not read."], ["'=not a formula"]]
    assert made["notes.csv"] == said_
    assert "notes.csv" not in files(of_tables(_LOST))
    # The list of tables and the links of its findings are still there.
    assert "1 finding to look at:" in [row[0] for row in sheet.rows() if row]


def test_where_a_finding_stands_now_has_a_column_of_its_own() -> None:
    tables = sheet_tables(of_tables(_LOST))
    findings = [
        ExportFinding(
            kind=Kind.DOES_NOT_ADD_UP,
            page=1,
            element_id="p1-1",
            reason="The total is 3.00.",
            status="Left as read by you",
        ),
        ExportFinding(kind=Kind.FAILED, page=1, reason="Not read."),
    ]

    sheets = read_xlsx(to_xlsx(tables, findings))
    rows = sheets["Findings"].rows()
    made = files(tables, findings=findings)["findings.csv"]

    assert rows[0][-1] == "Now" == made[0][-1]
    assert [row[-1] for row in rows[1:]] == ["Left as read by you", None]
    assert [row[-1] for row in made[1:]] == ["Left as read by you", ""]
    plain = read_xlsx(to_xlsx(tables))["Findings"].rows()
    assert "Now" not in plain[0]
    assert "Now" not in files(tables)["findings.csv"][0]


def test_a_correction_of_a_text_given_with_its_page_is_listed_there() -> None:
    fix = Correction(element_id="p7-1", read="Words.", now="Word.", block=1, page=7)

    sheets = book(of_tables(_LOST), corrections=[fix])
    of_own = read_xlsx(to_xlsx(sheet_tables(of_tables(_LOST)), [], [fix]))

    for rows in (
        listed(sheets["Corrections"]),
        listed(of_own["Corrections"]),
    ):
        assert [(one["Page"], one["In the tables"]) for one in rows] == [
            (7.0, "no: it is not of a table's cell")
        ]


def test_a_finding_about_the_whole_document_is_listed_with_no_page() -> None:
    whole = ExportFinding(
        kind=Kind.DOUBTFUL, page=None, check="language_script", reason="All Latin."
    )
    first = ExportFinding(kind=Kind.FAILED, page=1, reason="Not read.")

    sheets = book(of_tables(_LOST), findings=[whole, first])
    listed_ = files(of_tables(_LOST), findings=[whole, first])["findings.csv"]

    rows = sheets["Findings"].rows()
    [said_] = [row for row in rows if "All Latin." in row]
    assert "Whole document" in said_
    assert not any("None" in row for row in rows)
    [written] = [row for row in listed_ if "All Latin." in row]
    assert written[1] == "Whole document"
    [other] = [row for row in listed_ if "Not read." in row]
    assert other[1] == "1"


@pytest.mark.parametrize(("row", "column"), [(0, 1), (5, 1), (9, 2), (1, 9)], ids=str)
def test_a_cell_that_is_not_there_is_said_so_with_an_added_row_too(
    row: int, column: int
) -> None:
    given = [
        Correction(element_id="p1-1", row=row, column=column, read="x", now="y"),
        AddedRow(element_id="p1-1", before=2, texts=("Ink", "1.00")),
    ]

    sheets = book(of_tables(_LOST), corrections=given)
    made = files(of_tables(_LOST), corrections=given)

    [first, second] = listed(sheets["Corrections"])
    assert first["In the tables"] == "no: the table has no such cell"
    assert (first["Row"], first["Column"]) == (row, column)
    assert second["In the tables"] == "yes: a row added"
    assert made["corrections.csv"][1][3] == (str(row) if row else "")


@pytest.mark.parametrize(("row", "column"), [(2, None), (None, 1)])
def test_a_row_without_a_column_names_no_cell_and_no_caption(
    row: int | None, column: int | None
) -> None:
    fix = Correction(element_id="p1-1", row=row, column=column, read="", now="CAP")

    sheets = book(of_tables(_LOST), corrections=[fix])

    [one] = listed(sheets["Corrections"])
    assert one["In the tables"] == "no: a cell is named by its row and its column"
    assert sheets["Table 1"].value("A3") != "CAP"


def test_of_two_corrections_of_one_place_the_later_stands_and_the_first_is_said() -> (
    None
):
    def cell(now: str) -> Correction:
        return Correction(element_id="p1-1", row=2, column=2, read="1.00", now=now)

    def caption(now: str) -> Correction:
        return Correction(element_id="p1-1", read="Sails", now=now)

    given = [cell("2.00"), caption("Sales"), cell("3.00"), caption("Sheets")]

    sheets = book(of_tables(_LOST), corrections=given)

    replaced = "no: a later correction of this place stands in its place"
    assert [one["In the tables"] for one in listed(sheets["Corrections"])] == [
        replaced,
        replaced,
        "yes",
        "yes",
    ]
    assert sheets["Table 1"].value("B2") == 3


@pytest.mark.parametrize(
    ("before", "why"),
    [
        (1, "no: a row is added below the header rows"),
        (0, "no: the table has no row to add it before"),
        (9, "no: the table has no row to add it before"),
    ],
)
def test_a_row_that_does_not_fit_is_said_why(before: int, why: str) -> None:
    two_headings = html(["a", "b"], ["c", "d"], ["1", "2"], head=2)
    row = AddedRow(element_id="p1-1", before=before, texts=("x", "y"))

    sheets = book(of_tables(two_headings), corrections=[row])

    assert [one["In the tables"] for one in listed(sheets["Corrections"])] == [why]


def _with_finding(row: int) -> Result:
    made = result(element(_LOST)).model_dump(mode="json", exclude_none=True)
    made |= {
        "schema_version": "1.1.0",
        "findings": [
            {
                "check": "another",
                "rule": "r",
                "kind": "doubtful",
                "page": 1,
                "element": "p1-1",
                "rows": [row],
                "columns": [2],
                "reason": "Look at this.",
            }
        ],
        "checks": [{"id": "another", "state": "done"}],
    }
    return Result.model_validate(made)


@pytest.mark.parametrize("row", [2, 3, 4])
def test_a_result_s_own_finding_stays_on_its_row_when_rows_are_added(row: int) -> None:
    added = [
        AddedRow(element_id="p1-1", before=2, texts=("Ink", "1.00")),
        AddedRow(element_id="p1-1", before=4, texts=("Tar", "1.00")),
    ]
    # Where the row read as ``row`` stands with the two added.
    now = row + sum(one.before <= row for one in added)
    source = _with_finding(row)

    sheets = book(source, corrections=added)
    written = files(source, corrections=added)["findings.csv"]

    [listed_] = [one for one in listed(sheets["Findings"]) if one["Check"] == "another"]
    assert listed_["Rows"] == str(now)
    [line] = [one for one in written if "Look at this." in one]
    assert line[3] == str(now)
    # The row it marks is the one it was of.
    assert sheets["Table 1"].cells[f"B{now}"].fill
    assert sheets["Table 1"].rows()[now - 1][0] == ["Pens", "Glue", "Total"][row - 2]


def test_findings_that_are_given_are_not_moved_again() -> None:
    added = [AddedRow(element_id="p1-1", before=2, texts=("Ink", "1.00"))]
    given = ExportFinding(
        kind=Kind.DOUBTFUL,
        page=1,
        element_id="p1-1",
        rows=(3,),
        columns=(2,),
        reason="As written.",
    )

    sheets = book(of_tables(_LOST), corrections=added, findings=[given])

    [one] = listed(sheets["Findings"])
    assert one["Rows"] == "3"
    assert sheets["Table 1"].cells["B3"].fill
    assert not sheets["Table 1"].cells["B4"].fill


def test_a_finding_that_is_settled_is_listed_and_marked_and_counted_nowhere() -> None:
    given = [
        ExportFinding(
            kind=Kind.DOES_NOT_ADD_UP,
            page=1,
            element_id="p1-1",
            rows=(2,),
            columns=(2,),
            check="table",
            reason="Was wrong.",
            status="Adds up now",
            settled=True,
        ),
        ExportFinding(
            kind=Kind.COULD_NOT_BE_JUDGED,
            page=1,
            check="table",
            reason="Not judged.",
            status="Judged since",
            settled=True,
        ),
    ]

    sheets = book(of_tables(_LOST), findings=given)
    made = files(of_tables(_LOST), findings=given)

    listed_ = listed(sheets["Findings"])
    assert [(one["Reason"], one["Now"]) for one in listed_] == [
        ("Was wrong.", "Adds up now"),
        ("Not judged.", "Judged since"),
    ]
    table = sheets["Table 1"]
    assert not table.comments
    assert not table.cells["B2"].fill
    top = said(sheets["Tables"])
    assert "to look at" not in top
    assert "could not be judged" not in top
    whole = read_xlsx(to_xlsx(of_tables(_LOST), findings=given))["Table 1"]
    assert "Findings: none open, 1 settled." in said(whole)
    [index] = [row for row in sheets["Tables"].rows() if row and row[0] == "Table 1"]
    assert "none open, 1 settled" in index
    column = made["tables.csv"][0].index("Findings")
    assert made["tables.csv"][1][column] == "none open, 1 settled"


@pytest.mark.parametrize("open_", [0, 1])
def test_a_settled_finding_is_said_to_be_and_counted_as_settled(open_: int) -> None:
    def finding(row: int, *, settled: bool) -> ExportFinding:
        return ExportFinding(
            kind=Kind.DOUBTFUL,
            page=1,
            element_id="p1-1",
            rows=(row,),
            columns=(2,),
            check="table",
            reason=f"Row {row}.",
            settled=settled,
        )

    given = [finding(2, settled=True), finding(3, settled=True)]
    given += [finding(4, settled=False)] * open_
    line = f"Findings: {'1' if open_ else 'none'} open, 2 settled."

    written = to_xlsx(of_tables(_LOST), findings=given)
    made = files(of_tables(_LOST), findings=given)

    sheets = book(of_tables(_LOST), findings=given)
    assert [one["Now"] for one in listed(sheets["Findings"])][:2] == [
        "Settled",
        "Settled",
    ]
    assert line in said(sheets["Tables"])
    status = made["findings.csv"][0].index("Now")
    assert [one[status] for one in made["findings.csv"][1:3]] == ["Settled", "Settled"]
    assert made["notes.csv"] == [["Note"], [line]]
    counted = f"{'1 doubtful' if open_ else 'none open'}, 2 settled"
    assert made["tables.csv"][1][made["tables.csv"][0].index("Findings")] == counted
    assert f"Findings: {counted}." in said(read_xlsx(written)["Table 1"])


def test_nothing_is_said_of_settled_findings_where_there_are_none() -> None:
    made = files(of_tables(_LOST))

    assert "notes.csv" not in made
    assert "settled" not in said(book(of_tables(_LOST))["Tables"])


def test_a_result_s_finding_past_the_last_row_is_not_put_on_an_added_one() -> None:
    added = [AddedRow(element_id="p1-1", before=5, texts=("Tar", "1.00"))]
    source = _with_finding(5)  # The table was read with four rows.

    sheets = book(source, corrections=added)

    [one] = [one for one in listed(sheets["Findings"]) if one["Check"] == "another"]
    assert one["Cell"] is None
    assert not any("Look at this." in c for c in sheets["Table 1"].comments.values())
