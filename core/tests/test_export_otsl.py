"""The tables that a recogniser writes in OTSL, as PaddleOCR-VL does, in the
Excel and CSV files."""

import csv
import io

import pytest

from avikala.pipeline.export_csv import to_csv
from avikala.pipeline.export_xlsx import to_xlsx
from avikala.pipeline.normalisation import normalise
from avikala.pipeline.otsl import otsl_to_html
from avikala.pipeline.recognition import RecognitionKind
from avikala.pipeline.table_grid import read_table
from avikala.result import ElementType, TextFormat
from export_support import of_tables
from xlsx_reader import read_xlsx

# Two heading rows, a cell joined downwards and one across, a block of four
# places and two empty cells. OTSL marks no cell as a heading.
ANSWER = (
    "<fcel>Item<fcel>Amount<lcel><nl>"
    "<ucel><fcel>Net<fcel>Tax<nl>"
    "<fcel>Rent<fcel>1,000.50<fcel>12.00<nl>"
    "<fcel>Heat<ecel><fcel>3.50<nl>"
    "<fcel>Held over<lcel><ecel><nl>"
    "<ucel><xcel><fcel>7.25<nl>"
)


def converted() -> str:
    """The element's text, as the recogniser's answer becomes it."""
    text, text_format = normalise(
        otsl_to_html(ANSWER),
        element_type=ElementType.TABLE,
        kind=RecognitionKind.TABLE,
        table_format=TextFormat.HTML,
    )
    assert text_format is TextFormat.HTML
    return text


def test_a_converted_table_is_a_sheet_like_any_other() -> None:
    # The table's own rows start below the lines that say which table it is.
    sheet = read_xlsx(to_xlsx(of_tables(converted())))["Table 1"].from_row(6)

    shown = {place: cell.value for place, cell in sheet.cells.items()}
    assert {place: value for place, value in shown.items() if value is not None} == {
        "A1": "Item",
        "B1": "Amount",
        "B2": "Net",
        "C2": "Tax",
        "A3": "Rent",
        "B3": 1000.5,
        "C3": 12,
        "A4": "Heat",
        "C4": 3.5,
        "A5": "Held over",
        "C6": 7.25,
    }
    assert sheet.merged == {"A1:A2", "B1:C1", "A5:B6"}
    # The rows above the first figure head the table.
    assert [sheet.cells[place].bold for place in ("A1", "B2", "A3")] == [
        True,
        True,
        False,
    ]


def test_a_converted_table_is_a_csv_file_like_any_other() -> None:
    files = to_csv(of_tables(converted()))

    text = files["table-001.csv"].decode("utf-8-sig")
    assert list(csv.reader(io.StringIO(text, newline=""))) == [
        ["Item", "Amount", ""],
        ["", "Net", "Tax"],
        ["Rent", "1,000.50", "12.00"],
        ["Heat", "", "3.50"],
        ["Held over", "", ""],
        ["", "", "7.25"],
    ]


def test_a_raised_or_struck_figure_of_a_converted_table_is_no_number() -> None:
    answer = (
        "<fcel>Item<fcel>Amount<nl>"
        "<fcel>Rent<fcel>1,200<sup>2</sup><nl>"
        "<fcel>Heat<fcel><s>850.00</s> 900.00<nl>"
        "<fcel>Total<fcel>2,100.00<nl>"
    )
    text, _ = normalise(
        otsl_to_html(answer),
        element_type=ElementType.TABLE,
        kind=RecognitionKind.TABLE,
        table_format=TextFormat.HTML,
    )
    sheets = read_xlsx(to_xlsx(of_tables(text)))

    sheet = sheets["Table 1"].from_row(6)
    assert [sheet.value(place) for place in ("B2", "B3")] == [
        "1,200^2",
        "~~850.00~~ 900.00",
    ]
    said = [str(cell.value) for cell in sheets["Findings"].cells.values()]
    assert any("raised digits" in value for value in said)


@pytest.mark.parametrize(
    ("written", "text"),
    [
        ("10<sup>6</sup>", "10^6"),
        ("<s>850.00</s> 900.00", "~~850.00~~ 900.00"),
        ("1,200<sup>2</sup>", "1,200^2"),
    ],
)
def test_the_marked_cells_of_the_issue_keep_their_meaning_from_otsl(
    written: str, text: str
) -> None:
    element, _ = normalise(
        otsl_to_html(f"<fcel>Value<nl><fcel>{written}<nl>"),
        element_type=ElementType.TABLE,
        kind=RecognitionKind.TABLE,
        table_format=TextFormat.HTML,
    )
    table = read_table(element, TextFormat.HTML)
    assert table is not None
    cell = table.cells[-1]

    assert f"<td>{written}</td>" in element
    assert (cell.text, cell.figure) == (text, None)
