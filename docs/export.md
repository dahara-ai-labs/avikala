# Tables to Excel and CSV

The tables of a result go into a spreadsheet with merged cells kept, and beside them a list of where each table is and what the [check](table-check.md) found in it. It is made from a finished result, so it needs no engine.

```sh
slm-ocr parse document.pdf --output result.json --tables tables.xlsx
slm-ocr tables result.json --tables tables.xlsx --tables-csv tables/
```

`--tables` writes an Excel file and needs XlsxWriter, which the package's `excel` extra installs (`uv sync --package slm-ocr --extra excel` in a clone; a development environment has it). `--tables-csv` writes CSV files into a folder that is empty or not yet there, and needs nothing more. Both can be given.

`slm-ocr tables` exits with 0 when the files are written, whatever the check found, 1 when they cannot be, and 2 for a wrong command line. With `parse`, tables that cannot be written make the exit status 1 and leave the result.

## The workbook

| Sheet | Holds |
|---|---|
| `Tables` | First, notes: whether corrections are in the tables, and what the place of a cell is. Then a row for each table: its link, page, element, box, size, status, findings and caption. **A table that failed or was not read is listed with why**, never left out. |
| `Findings` | What the check found, in words: the table, rows and columns, the kind, the reason, what was found and expected. A failed element of the result is here too. |
| `Corrections` | Only if corrections were given: each one, what was read, what was put, and whether it is in the tables. |
| `As read` | For each cell made a number, its sheet, cell and text as read. |
| `Table 1`, … | A sheet for each table that was read. Cell A1 is row 1, column 1 of the table. Merged cells are merged, and header rows are bold and stay in view. |

A cell that a finding is about is filled, bordered and has a comment with the reason, so it is not marked by colour alone. A total that could not be judged is listed and counted, and marks nothing.

**Where a cell is in the document:** the page and box of its table, with the row and column. A recogniser gives no box for each cell, so there is none.

## Numbers

A cell is made a number only where [the reading of its column](pipeline.md#a-number-and-a-column) is certain. Its number format shows it as it was printed as nearly as a format can: the places after the point, grouping, a currency sign before or after, `%`, brackets or a sign. The text exactly as read is on the `As read` sheet. A spreadsheet shows the marks of its own language, so `1.265,30` can appear as `1,265.30`.

| In the table | In the workbook |
|---|---|
| Leading zeros, as `000123` | Text. An identifier keeps its zeros. |
| More than 15 digits, as a long account number | Text, as a spreadsheet would lose the last digits. |
| Dates, as `12.03.2024` or `2024-03-12`, and times | Text. No date is ever made. A month and year such as `12.2024` reads as a number with those digits. |
| Percentages, as `12 %` | A number, 0.12, shown as a percentage. |
| `CR` or `DR` amounts | Text: whether they count up or down is not certain. |
| A mark before exactly three digits, as `1.250` or `1,265`, with no number in its column that proves which mark is the decimal one | Text. Whole numbers beside it prove nothing. |
| A plus sign with digits in groups parted by spaces, as `+49 170 123 456` | Text, as a telephone number. |
| A number with a mark of a footnote, as `1,200.00*` | A number; the mark is in the text as read. |
| A heading that says `in thousands` | Numbers as printed, not multiplied. |

A whole number of up to 15 digits with nothing to say it is an identifier, such as a part number, is a number: its digits are all shown, and the column can be made text if it is not one. Excel holds only so many number formats; past 190 different ones in a workbook, further cells stay text.

## CSV

The files are `tables.csv`, `table-001.csv` and so on for the tables that were read, `findings.csv`, `corrections.csv` if corrections were given, and `guarded.csv` if anything was guarded. They are UTF-8 with a byte order mark, separated by commas, with every field quoted. **Every cell is the text as read**: nothing is made a number. A merged cell's text is in its first place.

A spreadsheet that opens a CSV file guesses types: it can drop the zeros of `000123` or make `3/4` a date. To keep the text, import the columns as text, or use the Excel file.

**Cells that start like a formula.** Opening a CSV file, a spreadsheet would run a cell that starts with `=`, `+`, `-`, `@`, a tab or a line break, or their full-width forms. Such a cell gets an apostrophe in front, which the spreadsheet shows. A number with a sign, as `-1,265.30`, and a lone dash are left alone. A spreadsheet set to another separator than the comma splits a cell at `;` or a tab, so an apostrophe also goes before such a sign that follows one. **This changes the data, so every cell changed is listed in `guarded.csv`**, by file, row and column, and the command says how many. The Excel file needs none of this.

## Safety and limits

The text of a document is untrusted. In the Excel file it is written only as the text of a cell or a comment: never as a formula, never as a link, and no sheet or file is named by it. A cell that starts like a formula also carries Excel's mark for text, so that editing it does not turn it into one. The only links are those from the lists to the sheets.

A file that a limit of Excel does not allow is not written, and the message names the place: above all a cell of more than 32,767 characters. Nothing is cut. CSV has no such limit. Halves of a character, which no file can hold, are written as `�`.

A table is read within the limits of [`table_grid.py`](https://github.com/daharalabs/slm-ocr-pipeline/blob/main/core/src/slm_ocr/pipeline/table_grid.py); one past them is listed as not read. So are the tables inside the text of a whole page, from a single-stage recogniser.

## From Python

```python
from slm_ocr.pipeline.export import Correction, ExportFinding, ExtraSheet, SheetTable, sheet_tables
from slm_ocr.pipeline.export_csv import to_csv
from slm_ocr.pipeline.export_xlsx import to_xlsx

written = to_xlsx(result)  # bytes
files = to_csv(result)     # dict of file name to bytes

fix = Correction(element_id="p1-3", row=4, column=3, read="964.50", now="874.50")
written = to_xlsx(result, corrections=[fix])
```

Both take a `Result`, or a list of `SheetTable`s of the caller's own, and:

| Argument | |
|---|---|
| `findings` | A list of `ExportFinding`, written as given. If `None`, the check runs on the tables, after the corrections, and the failed elements of a result are findings too. |
| `corrections` | A list of `Correction`, with rows and columns counted from 1. One is put into its cell only if the cell reads as `read` or `now`; otherwise it is listed as not in the tables. |
| `extra_sheets` | `ExtraSheet(name, rows)` of text, for a caller's own lists. A name that Excel does not take, or that is one of these sheets', is refused. |

`ExportError` is raised for what cannot be written. `block` on a `SheetTable`, a finding and a correction tells apart several tables of one element.
