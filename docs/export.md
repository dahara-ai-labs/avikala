# Export to Excel, CSV, HTML and Word

The tables of a result as a spreadsheet, below, or [the whole document as an HTML file or a Word file](#the-whole-document-as-html-or-word).

The tables of a result go into a spreadsheet with merged cells kept, and beside them a list of where each table is and what the [check](table-check.md) found in it. It is made from a finished result, so it needs no engine.

**A sample workbook was opened in Excel 16 on macOS without a warning.** No file has been opened in LibreOffice. The tests read the workbook back with a reader of their own.

```sh
avikala parse document.pdf --output result.json --tables tables.xlsx
avikala tables result.json --tables tables.xlsx --tables-csv tables/
```

`--tables` writes an Excel file and needs XlsxWriter, which the package's `excel` extra installs (`uv sync --package avikala --extra excel` in a clone; a development environment has it). `--tables-csv` writes CSV files into a folder that is empty or not yet there, and needs nothing more. Both can be given.

`avikala tables` exits with 0 when the files are written, whatever the check found, 1 when one cannot be, and 2 for a wrong command line. With `parse`, tables that cannot be written make the exit status 1 and leave the result. CSV is written first, and a format that cannot be written does not stop the other.

## The workbook

In the order of the workbook:

| Sheet | Holds |
|---|---|
| `Tables` | At the top, what there is to look at: each finding with a link to its cell, the first ten by name, and the number of totals, and of other places, that could not be judged. Then notes: whether corrections are in the tables, and what the place of a cell is. Then a row for each table: its link, page, element, box (as parts of the page), size, status, findings and caption. **A table that failed or was not read is listed with why**, never left out. |
| `Table 1`, … | A sheet for each table that was read. Above the table: a link back, the table's number and page, its caption or first words, and its status and findings. **The table starts in row 6**: A6 is its row 1, column 1. Merged cells are merged, header rows are bold, and long text wraps. Header rows stay in view as far as they take no more than about a third of a screen. |
| `Findings` | What the check found, in words (a finding about the whole document stands first): the table, the cells by their names as `Table 2, D7`, linked, the rows and columns of the table, the kind, the reason, what was found and expected. A failed element of the result is here too, and so is each of the result's own [findings](https://github.com/dahara-ai-labs/avikala/blob/main/contracts/README.md#findings-and-checks). |
| `Corrections` | Only if corrections were given: each one, what was read, what the correction says was read, what was put, and whether it is in the tables. |
| `Left out` | The text of a table's element that is not in its table, and each text too long for a cell. Empty if nothing is left out. |
| `As read` | For each cell made a number, and each `CR` or `DR` amount kept as text, its sheet, cell and text as read. |

**Which rows are the head.** A table's own header rows are bold and stay in view. A table that marks none, as PaddleOCR-VL writes every table, has a head only where its values show one, and only if it has three columns or more, since two do not tell a price list from a form: a row with a word, a year or a date in every column but the first, over a column that holds mostly numbers, with the titles and joined cells above it and a row of units such as `£000` right below. Three rows at most. A table of words alone has none, and nor has one that begins in the middle of a list: no head is shown rather than a wrong one. **One case is still taken wrongly:** pairs of a field and its value set side by side in four columns can look like a head over values.

The cells that a finding is about are filled and bordered. The reason is a comment on one of them, the stated total for a sum, and the others have a comment that points to it, so a cell is not marked by colour alone. A comment holds three reasons at most and says how many more the `Findings` sheet has. A total that could not be judged is listed and counted, and marks nothing.

**One table of each element is read.** Whatever else the element's text holds, such as a second Markdown table, rows after a blank line, or a sentence above or below the table, is on the `Left out` sheet, the table's status is `read in part`, and the first sheet says so. Two HTML tables in one element are written as one grid, one below the other.

**A finding that was dealt with**, which only a caller can say (`ExportFinding.settled`), is listed on `Findings` with where it stands, `Settled` where the caller says no more. It marks no cell and is not counted among those to look at; the first sheet, or `notes.csv`, says how many are open and how many settled, and so does its table.

**A text put into a table by a person** is kept as typed in the workbook and the CSV files. Where the table is written again as HTML (`table_changes.to_html`), space at a cell's ends is lost, and a run of spaces, tabs or blank lines is one space.

**A finding about the whole document**, as of a text that came back in Latin letters, has `Whole document` where the others have a page.

**A table that [may have lost a column](pipeline.md#a-table-that-may-have-lost-a-column)** says so in its status, on the first sheet, above the table and in `tables.csv`, and is listed on `Findings`. Where a person has answered that in [the app](app.md) as right as read, the status says both. No cell is marked for it, as which column is missing is not known.

**Right-to-left tables are not mirrored:** column 1 is at the left.

**Where a cell is in the document:** the page and box of its table, with the row and column. A recogniser gives no box for each cell, so there is none.

## Numbers

**A cell is a number only where its column proves it; otherwise it is the text as read.** [The reading of the column](pipeline.md#a-number-and-a-column) has to be certain, and the number format has to show all that was printed: the places after the point, grouping, a currency sign before or after, `%`, brackets or a sign. The text exactly as read is on the `As read` sheet. A spreadsheet shows the marks of its own language, so `1.265,30` can appear as `1,265.30`.

| In the table | In the workbook |
|---|---|
| Two things in one cell: digits on two lines, as `12` over `500`, two cells of a table inside a cell, `12/500`, `12-500` | Text. They are never one number. |
| Raised, lowered or struck-out text, as `1,200^2`, `H_2O`, `~~850.00~~ 900.00` | Text, with the mark said in it, never a number: a cell of a spreadsheet is its characters, so the mark is written among them and not only drawn. A total over a raised or lowered digit is listed on `Findings` as not summed because of raised digits. |
| Digits grouped by a plain space, as `12 500`, with nothing in the column to show that it groups with spaces (`1 265,30`, or a space that does not break a line) | Text: it can be two numbers. |
| A mark before exactly three digits, as `1.250` or `1,265`, with no number in its column that proves which mark is the decimal one | Text. Whole numbers beside it prove nothing. |
| A whole number alone in brackets, as `(1)`, with no bracketed amount in the column | Text: it can be a note's mark or a year. |
| `CR` or `DR` amounts | Text, with a note on `As read`: whether they count up or down is not certain. |
| A number with a mark of a footnote, as `1,200.00*` or `1,200.00 (1)` | Text: a number would not show the mark. |
| Leading zeros, as `000123` | Text. An identifier keeps its zeros. |
| A whole number of nine digits or more with nothing grouping it, as an account, phone or reference number, or more than 15 digits | Text. |
| Two or more points, as `192.168.100.200` or `1.000.000`, with no number in its column that has a comma for its decimal mark | Text. An address, a version or a date is written so. `1.234.567,89` shows its own comma and is a number. |
| Dates, as `12.03.2024` or `2024-03-12`, and times | Text. No date is ever made. A month and year such as `12.2024` reads as a number with those digits. |
| A plus sign with digits in groups parted by spaces, as `+49 170 123 456` | Text, as a telephone number. |
| Percentages, as `12 %` | A number, 0.12, shown as a percentage. |
| A heading that says `in thousands` | Numbers as printed, not multiplied. |

What is still a convention and not a proof: in a column of mixed things, a `2.1` can prove the point for an amount; a plain space in a column that does group with spaces is taken for grouping; and **a day and month written `12.05` cannot be told from a number**, so it is one.

A whole number of up to eight digits with nothing to say it is an identifier, such as a part number, is a number: its digits are all shown, and the column can be made text if it is not one. Excel holds only so many number formats; past 190 different ones in a workbook, further cells stay text.

## CSV

The files are `tables.csv`, `table-001.csv` and so on for the tables that were read, `findings.csv`, `left_out.csv` if part of an element is not in its table, `corrections.csv` if corrections were given, and `guarded.csv` if anything was guarded. They are UTF-8 with a byte order mark, separated by commas, with every field quoted. **Every cell is the text as read**: nothing is made a number. A merged cell's text is in its first place.

A spreadsheet that opens a CSV file guesses types: it can drop the zeros of `000123` or make `3/4` a date. To keep the text, import the columns as text, or use the Excel file.

**Cells that start like a formula.** Opening a CSV file, a spreadsheet would run a cell that starts with `=`, `+`, `-`, `@`, a tab or a line break, or their full-width forms. Such a cell gets an apostrophe in front, which the spreadsheet shows, and so does one where such a sign follows only spaces or characters that show as nothing, such as a zero-width space. A number with a sign, as `-1,265.30`, and a lone dash are left alone. A spreadsheet set to another separator than the comma splits a cell at `;` or a tab, so an apostrophe also goes before such a sign that follows one. **This changes the data, so every cell changed is listed in `guarded.csv`**, by file, row and column, and the command says how many. The Excel file needs none of this.

What is known and what was not tried: the signs are those that are widely reported to start a formula when a spreadsheet opens a CSV file. No CSV file was opened in any spreadsheet, so it was not tried which of them run, whether any spreadsheet looks past spaces or unseen characters, as it might when it is told to trim them, or how a given setting of separator or import splits a file. The guard takes the careful side in each.

## Safety and limits

The text of a document is untrusted. In the Excel file it is written only as the text of a cell or a comment: never as a formula, never as a link, and no sheet or file is named by it. A cell that starts like a formula also carries Excel's mark for text, so that editing it does not turn it into one. The only links are those from the lists to the sheets.

**Nothing is cut unsaid.** A text of more than 32,767 characters does not fit a cell of Excel: its cell says that it is left out, the `Left out` sheet and the command say where, and everything else is written. CSV files (`--tables-csv`) hold it whole. Halves of a character, which no file can hold, are written as `�`.

**Long text in a cell** is whole in the cell, but a row of a spreadsheet is no higher than some 27 lines, so of a longer text only the first lines are in view until the cell is opened.

**Size.** A workbook takes at most 2,000 tables, 250,000 cells, counted as rows times columns over all tables, and 20,000 lines of left-out text; CSV at most 2,000,000 cells and 200,000 such lines. Past that the message says which, and nothing of that format is written; the limit is checked before any work is done on the tables.

A table is read within the limits of [`table_grid.py`](https://github.com/dahara-ai-labs/avikala/blob/main/core/src/avikala/pipeline/table_grid.py); one past them is listed as not read. So are the tables inside the text of a whole page, from a single-stage recogniser.

## From Python

```python
from avikala.pipeline.export import Correction, ExportFinding, ExtraSheet, SheetTable, sheet_tables
from avikala.pipeline.export_csv import to_csv
from avikala.pipeline.export_xlsx import to_xlsx

written = to_xlsx(result)  # bytes
files = to_csv(result)     # dict of file name to bytes

fix = Correction(element_id="p1-3", row=4, column=3, read="964.50", now="874.50")
written = to_xlsx(result, corrections=[fix])
as_read = to_xlsx(result, corrections=[fix], apply_corrections=False)
```

Both take a `Result`, or a list of `SheetTable`s of the caller's own, and:

| Argument | |
|---|---|
| `findings` | A list of `ExportFinding`, written as given. If `None`, the check runs on the tables, after the corrections, and the failed elements and the findings of a result are findings too, the rows of the result's own moved past added rows. |
| `corrections` | A list of `Correction` and `AddedRow`, with rows and columns counted from 1. A `Correction` is put into its cell only if the cell reads as `read`; with no row and column it is of the table's caption. A place of a short row, which has no cell, reads as `""`. An `AddedRow` names the row it stands before and gives a text for each column. Rows are counted as they were read, in both. What cannot be put in is refused and listed with why. So the result, or the `SheetTable`s, hold what was read, not corrected text. |
| `apply_corrections` | With `False`, the corrections are listed and none is put in: the tables are as read, and the file says so. |
| `extra_sheets` | `ExtraSheet(name, rows)` of text, for a caller's own lists. A name that Excel does not take, or that is one of these sheets', is refused. |
| `notes` | What the caller says of the whole file, such as that a page was not read: at the top of the first sheet, or in `notes.csv`. |

A finding counts rows as the tables are written, added ones among them, and its `status`, where any finding has one, is written in a column of its own. `ExportError` is raised for what cannot be written. `block` on a `SheetTable`, a finding and a correction tells apart several tables of one element.

## The whole document as HTML or Word

```sh
avikala parse document.pdf --output result.json --html document.html --docx document.docx
avikala export result.json --html document.html --docx document.docx
```

`parse` reads the document, so it puts the pictures of its figures into the files. A result holds no pictures, so a file made by `export` has each figure's line and no picture. Neither needs a further package.

**Both say what the Markdown says**, in its order: the headings, lists, tables, captions, footnotes and code, and what was [not read or is in doubt](pipeline.md#figures-in-the-markdown). These lines are written for a person: they name a page, never an element's ID, which stays in the Markdown, as in "The picture above was not read." and "This part of page 2 was not read." A part that failed, which the Markdown says in a comment only, is said in words. Running headers are written once and page numbers are left out, as there. A quiet line names each page where it begins. `--page-breaks` also starts each page of the document on a new page, in print for HTML.

A sign is never taken for a mark of layout where it may belong to what was read. A line such as `- 5,000`, `+ 12 %` or `* Excluding tax` keeps its first sign: a dash before a word is read as a bullet, a star or a plus only where the item beside it has one too. Runs of stars and underscores, as of a hidden number or a line to write on, stay as printed. The Markdown writes `- - 5,000` for such a list item, which a Markdown renderer shows as a list in a list, without the minus sign; these two files keep it.

| | HTML | Word |
|---|---|---|
| The file | One file, which needs no connection. It has no script and no link, and its content security policy lets it load nothing. | A `.docx` with no field, no macro and no relation to anything outside it. |
| Tables | Merged cells, header cells, the caption. On paper a row is not cut in two, and the heading rows are printed again on each page. On a narrow screen no word or figure is broken: the table scrolls in a frame of its own, with a shade at an edge where there is more. | Merged cells, the caption, heading rows repeated on each page. Columns are as wide as what is in them, and a table of four columns or more is as wide as the text. A table of more than 63 columns, which Word does not open, is given as lines of text, each value in its column. |
| Figures | A number stands to the right and a word to the left, each cell for itself. A column's heading stands to the right where more than half of what is filled below it are numbers. A number is read as for [Excel](#numbers), in the digits of any script. | The same. |
| Right-to-left tables | A table most of whose words are read from the right is mirrored: column 1 is at the right. | The same. |
| Pictures | Inside the file, each with a description, at least 240 pixels wide on a phone where the picture has them. | The same, without the least width. |
| Footnotes | After their page's text, with their markers, as in the Markdown. | The same, not as footnotes of Word's: where on the page a note was referred to is not known. |
| Fonts | Those of the reader's browser. Each block takes its direction from its first letter. | Arial, which every Word and every Mac has. Each run in a script such as Devanagari, Bengali or Arabic names a font for it, and the font table names a Mac's font where Windows's is not there. No font is in the file. |

A table is set in smaller type from eight columns on.

**Formulas.** Math between dollars in text loses them where it is surely math, so an amount of money keeps its own. What is as simple as `$L_0$`, `$10^3$` or a Greek letter is set as text with real subscripts and superscripts. A fraction, root, sum, accent or bracket of a fair size is set as MathML in HTML. **A Word file keeps those as LaTeX:** Word's own maths is dropped without a trace by Quick Look and TextEdit, and could not be tried in Word. Only a short list of LaTeX is read: a formula with anything else in it is shown as its LaTeX, as it was read, in both. LaTeX stands in a fixed-width face, and one line in the file says so. Nothing is guessed.

**What was tried, and what was not.** The HTML was looked at in one browser, Chromium, on a light screen, a dark one, a narrow one and printed to PDF, with Hindi, Bengali, Arabic and Urdu text. The Word files were opened by `python-docx` and by macOS's own `textutil` and Quick Look; **none was opened in Microsoft Word or LibreOffice.** So the fonts have not been seen as Word shows them, and Quick Look does not mirror a right-to-left table.

**Safety and limits.** The text of a document is untrusted: it is escaped, never markup, and nothing of it becomes a link or an address that is followed. A character that is not seen or that reorders the text is written by its number, as in the Markdown. A document of more than 100,000 elements or 20 million characters is refused. Tables are laid out up to 250,000 cells together, counted as rows times columns, and past that, or past the limits of one table above, a table is given as its lines of text.

From Python:

```python
from avikala.pipeline.export_docx import to_docx
from avikala.pipeline.export_html import to_html

page = to_html(result)  # bytes
word = to_docx(result, pictures={"p1-3": png_bytes}, title="Report", language="hi")
```

Both take a `Result`, or its elements, and:

| Argument | |
|---|---|
| `findings`, `checks` | Those of the result where none are given; they say which parts the file names as in doubt. |
| `pictures` | A mapping from an element's ID to a PNG or JPEG. Each shown figure is asked for once, as it is written. |
| `notes`, `after` | Plain text to say at the top of the file, and under an element, by its ID. |
| `title`, `language` | The file's title, and a language tag such as `hi`. |
| `page_breaks`, `page_labels` | Each page of the document on a new page (off), and the line that names it (on). |
| `max_bytes` | The most the file may have. |

`ExportError` is raised for more than a file takes, `ValueError` for a picture or a language that cannot be taken, and `refusal(result)` says beforehand, without reading a table, why a file cannot be made.
