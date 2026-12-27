# Checking the tables of a result

A lost row, or a value in the wrong column, still looks like a table. `slm-ocr check` reads each table of a result and says where it is probably wrong. It changes nothing.

```sh
slm-ocr parse document.pdf --output result.json
slm-ocr check result.json --output findings.json
```

Each finding is written to standard error as a sentence with its page and element. The JSON, on standard output unless `--output` names a file, holds `findings`, `totals`, the number of `tables` checked and the elements in `not_read`. Rows and columns are counted from 1, with spans resolved, and each entry carries its element's `page` and `bounding_box`. No sentence quotes the document's words, only its numbers.

| Exit code | Meaning |
|---|---|
| 0 | No finding. |
| 3 | At least one finding. |
| 1 | The check could not be made: the file cannot be read or is not a result. |
| 2 | A wrong command line. |

The [parse report](pipeline.md#the-parse-report) holds the same checks' counts, in `tables`. `result.v1` has no field for a finding.

## What is checked

| Reason | A finding when |
|---|---|
| `row_length` | A row has another number of columns than most rows, spans counted. |
| `header_mismatch` | That row is a header row. |
| `cut_off` | The last row is short, or is the label of a total with no value; a cell spans past the last row; or the table's markup does not end. |
| `two_numbers` | A cell holds two amounts where the rest of its column holds one. |
| `total_does_not_add_up` | A total that the table states is not the sum of its rows, or of its columns. |

A row of one cell is taken as a section or note row and is not judged.

### Totals

A total is checked only where the table states one: a row labelled, or a column headed, *Total*, *Subtotal*, *Grand total* or *Sum*, or the same in German, Dutch, French, Italian or Spanish (`Summe`, `Zwischensumme`, `Totaal`, `Sous-total`, `Totale`, `Totales`). Each has one of three answers:

- `holds`;
- `does_not_hold`. **This can be the document's own mistake**, and the sentence says so;
- `not_judged`, with why. Nothing is claimed either way.

A total is not judged where its values are percentages, in several currencies or marked `CR` and `DR`; where a heading or label says they are not for adding (a price, a rate, a year, a balance, a net or an average, among others); where a value cannot be read, or a row may be a subtotal that no label gives away; and where the difference is no more than rounding of the printed figures can explain. A total at the top of a table holds if the rows below add up to it, and is otherwise not judged. A named total, such as *Total assets*, is found wrong only if another total of the table adds up, because in a list of figures it is a figure of its own.

A column headed *Total* is compared with the columns that add up to it in most rows. If no columns do, as for a price times a quantity, none of its rows is judged.

### Numbers

`1,265.30`, `1.265,30`, `1 265,30`, `1'265.30`, `1,23,456`, `(120.00)`, `−5`, `€ 0,05`, `12 %` and `250.00 CR` are read as decimal numbers, and summed as `Decimal`. `000123` is an identifier. `1,265` alone can be either of two numbers: the other cells of the table decide which mark is the decimal one, and where they do not, a total holds if it does under either reading and is found wrong only if it does under neither.

## What it catches

Measured on our own made-up tables, each set with 40 sound tables that are awkward on purpose (sparse tables, section rows, totals at the top, averages and percentages that look like sums, several currencies, year columns, footnote marks, multi-level headers) and 40 with one planted fault. The rules were fixed on one set. The other was written apart, without sight of the checks, and was run once after that. `uv run pytest core/tests/test_table_check_sets.py --no-cov` repeats both.

| Planted fault | Held-out set | Set the rules were fixed on |
|---|---|---|
| Two rows read as one | 7 of 8 | 3 of 8 |
| A value in the wrong column | 5 of 8 | 2 of 7 |
| A table cut off | 4 of 8 | 8 of 9 |
| A dropped row | 3 of 8 | 6 of 9 |
| A wrong digit | 2 of 8 | 5 of 7 |
| **All** | **21 of 40** | **24 of 40** |
| Sound tables marked | 0 of 40 | 0 of 40 |

So on the held-out set **19 of 40 faults are missed**. Most of those are in tables that state no total, where nothing says a row or a digit is gone.

These are tables written by hand as HTML, not a recogniser's output. **How often a recogniser makes each fault, and what share of its faults is caught, has not been measured.**

## What it does not do

- **A column that goes empty part-way down is not a finding.** A budget beside what was spent so far this year has exactly that shape. A first attempt at the check marked one sound table of our 80 and caught none of the 80 faults. A value lost from a column is caught only if the column states a total.
- Two faults that cancel out leave the totals right.
- A value moved between two columns that state no total, and keeps its row's length, is not seen.
- A wrong last digit that rounding could explain is `not_judged`, not a finding.
- The tables inside the text of a whole page, from a single-stage recogniser, are not checked; their element is listed in `not_read`. So are failed elements and tables past the size limits of [`table_grid.py`](https://github.com/daharalabs/slm-ocr-pipeline/blob/main/core/src/slm_ocr/pipeline/table_grid.py).
- In one table, the totals of at most 100 total rows and 8 total columns are checked, and no total column in a table of more than 40 columns.
- It checks shape and sums. It is not accounting advice.

## From Python

```python
from slm_ocr.pipeline.table_check import check_result

report = check_result(result)  # a slm_ocr.result.Result
```

`slm_ocr.pipeline.table_grid.read_table` gives one table as a grid of cells with `rowspan` and `colspan` resolved, and `slm_ocr.pipeline.numbers.read_number` reads one cell.
