"""The tables that a recogniser writes in OTSL, as PaddleOCR-VL does, in the
Excel and CSV files."""

import csv
import io

from export_support import of_tables
from slm_ocr.pipeline.export_csv import to_csv
from slm_ocr.pipeline.export_xlsx import to_xlsx
from slm_ocr.pipeline.normalisation import normalise
from slm_ocr.pipeline.otsl import otsl_to_html
from slm_ocr.pipeline.recognition import RecognitionKind
from slm_ocr.result import ElementType, TextFormat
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
