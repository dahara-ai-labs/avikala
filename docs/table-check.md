# Checking the tables of a result

A lost row, or a value in the wrong column, still looks like a table. `slm-ocr check` reads each table of a finished result and says where it is wrong, as far as the table itself can show it. It changes nothing, and it is not part of a parse.

```sh
slm-ocr parse document.pdf --output result.json
slm-ocr check result.json --output findings.json
```

Each finding is written to standard error as a sentence with its page and element, and the JSON goes to standard output unless `--output` names a file. No sentence quotes the document's words, only its numbers. [The pipeline](pipeline.md#tables-as-a-grid-and-their-checks) describes the fields, for programs.

| Exit code | Meaning |
|---|---|
| 0 | No finding. |
| 3 | At least one finding. |
| 1 | The check could not be made: the file cannot be read or is not a result. |
| 2 | A wrong command line. |

## Two levels

- **A finding** says that something is wrong. For a sum it reads *does not add up*. **This can be the document's own mistake**, and the sentence says so.
- **Could not be judged** says nothing either way. These are counted, and listed only with `--unjudged`.

A false mark costs more than a missed fault, so the rules mark only what the table makes plain, and leave a good deal unjudged.

## What is checked

| Reason | A finding when |
|---|---|
| `total_does_not_add_up` | A stated total is not the sum of its rows, or of its columns, and no other reading of the table explains the difference. |
| `row_length` | A row with numbers has another number of columns than most rows, spans counted. |
| `header_mismatch` | The row of headings directly over the body is one column out. |
| `cut_off` | The last row holds numbers and is short, or is the label of a total with no value; or a cell spans past the last row. |
| `span_overlap` | A cell spans columns that a cell from above covers. |
| `two_numbers` | Every number of one row is two numbers, in two columns or more, where those columns have one. |

A row of one cell is taken as a section or note row and is not judged.

### When a total is judged

A total is checked only where the table states one: a row labelled, or a column headed, *Total*, *Subtotal*, *Grand total* or *Sum*, or the same in German, Dutch, French, Italian or Spanish. It holds if values above it, or beside it, add up to it. It *does not add up* only if it is one plain sum and everything below is ruled out; otherwise it could not be judged:

- the values or the total are percentages, in several currencies, marked `CR` or `DR`, or written to different numbers of places;
- a value cannot be read as a number;
- a heading or a label says the values are not for adding, or a row is a deduction, a tax, a count, a ratio, a unit price, an average or a memo;
- a row looks like a subtotal that no label gives away;
- the total lies among the values, as an average or a rate does, or is one value of the row times another;
- rounding of the printed figures can explain the difference;
- one or two of the values left out of the sum, or taken from it in place of added, explain it.

A total at the top holds if the rows below add up to it, and is otherwise not judged. A named total, such as *Total assets*, is found wrong only if another total of the table adds up, because in a list of figures it is a figure of its own. A column is found wrong only if it is headed *Total* and no more, and the same columns add up to it in most rows.

The words are a list in a few languages and cannot be complete, which is why the last three rules look at the numbers alone.

### Numbers

`1,265.30`, `1.265,30`, `1 265,30`, `1'265.30`, `1,23,456`, `(120.00)`, `−5`, `€ 0,05`, `12 %` and `250.00 CR` are read as decimal numbers, and summed as `Decimal`. `000123` is an identifier. A circled, superscript or subscript digit is not a digit; a raised or bracketed figure is taken as a footnote's mark only after a number written with a mark, such as `1,200.00¹`.

`1,265` alone can be either of two numbers. Only the other cells of its column decide which mark is the decimal one, so a date or a position number elsewhere says nothing. Where they do not decide, a total holds if it does under either reading and does not add up only if it does so under neither.

## What it catches

Measured on tables of our own, written by hand or by a model as HTML: **not a recogniser's output**. A faulty table counts as caught if it has any finding. `uv run pytest core/tests/test_table_check_sets.py --no-cov` repeats these figures.

| Set | Sound tables marked | Planted faults caught |
|---|---|---|
| Written without sight of the checks, and run once after the rules were fixed | 0 of 160, of them 120 awkward on purpose | 28 of 60 |
| Read while the rules were being changed: two earlier sets and a review's tables | 1 of 157 | 35 of 80 |

The first row is the one that says anything about new tables, and only about tables like those. Caught in it, by fault: two rows read as one 6 of 12, a wrong digit 6 of 12, a table cut off 6 of 12, a value in the wrong column 5 of 12, a dropped row 5 of 12.

**Expect more false marks on your tables than these figures show.** A first version of these rules marked none of 40 sound tables of one set and then 29 of 67 written by a reviewer to look wrong. The present rules were changed on those 67. The earlier held-out figures published for that first version were also not clean: the set had been read, to decide that one check should not ship, before the figures were written up.

**How often a recogniser makes each fault, and what share of its faults is caught, has not been measured.**

## What it does not do

- A table that states no total is checked for its shape alone, where a lost row or a wrong digit leaves no trace.
- **A table cut off between two rows is not seen**, unless it states a total that comes before the cut. A recogniser's table whose markup does not end is closed before it is stored, so the result cannot say that it stopped early. To keep that, the pipeline would have to record it for the element, which needs a field that `result.v1` does not have.
- A lost row where the total has a count, a tax or a deduction among its rows is usually not judged.
- A column that goes empty part-way down is not a finding: a budget beside what was spent so far this year has exactly that shape.
- Two faults that cancel out leave the totals right.
- Two rows read as one in a table of one column of amounts are not seen by `two_numbers`.
- The tables inside the text of a whole page, from a single-stage recogniser, are not checked; their element is listed in `not_read`, as are failed elements and tables past the size limits of [`table_grid.py`](https://github.com/daharalabs/slm-ocr-pipeline/blob/main/core/src/slm_ocr/pipeline/table_grid.py).
- In one table at most 200 stated totals and 8 total columns are judged; the rest could not be judged.
- It checks shape and sums. It is not accounting advice.
