# Checking the tables of a result

A lost row, or a value in the wrong column, still looks like a table. `avikala check` reads each table of a finished result and says where it is wrong, as far as the table itself can show it. It changes nothing, and it is not part of a parse.

```sh
avikala parse document.pdf --output result.json
avikala check result.json --output findings.json
```

Each finding is written to standard error as a sentence with its page and element, or for one of the result's about the whole document with the words `the whole document`, and the JSON goes to standard output unless `--output` names a file. No sentence quotes the document's words, only its numbers. [The pipeline](pipeline.md#tables-as-a-grid-and-their-checks) describes the fields, for programs.

| Exit code | Meaning |
|---|---|
| 0 | No finding. |
| 3 | At least one finding, its own or a doubt of the result's. |
| 1 | The check could not be made: the file cannot be read or is not a result. |
| 2 | A wrong command line. |

**The check finds only a part of the faults, and no finding never means that a table is right.** It is a way to catch some mistakes for nothing, not a way to leave a table unread. [How much it finds](#what-it-catches) is below.

A result can hold findings of its own, made while it was read, as that a [table may have lost a column](pipeline.md#a-table-that-may-have-lost-a-column). The command says them beside its own, with the result's checks that did not look at everything, and the JSON holds them as `result_findings` and `result_checks`, where the result has any. What the result could not judge is listed with `--unjudged`.

## Two levels

- **A finding** says that something is wrong. For a sum it reads *does not add up*. **This can be the document's own mistake**, and the sentence says so.
- **Could not be judged** says nothing either way. These are counted, and listed only with `--unjudged`, but for those not summed because of raised digits, which are always listed.

A false mark costs more than a missed fault, so the rules mark only what the table makes plain, and leave a good deal unjudged.

## What is checked

| Reason | A finding when |
|---|---|
| `total_does_not_add_up` | A stated total is not the sum of its rows, or of its columns, and no other reading of the table explains the difference. |
| `row_length` | A row with numbers has another number of columns than most rows, spans counted. |
| `header_mismatch` | The row of headings directly over the body is one column out. |
| `cut_off` | The last row holds numbers and is short, or is the label of a total with no value; or a cell spans past the last row. |
| `span_overlap` | A cell spans columns that a cell from above covers. |
| `two_numbers` | Every number of one row is two numbers, in two columns or more, where those columns have one, and a stated total counts both. |

A row of one cell is taken as a section or note row and is not judged.

### When a total is judged

A total is checked only where the table states one: a row labelled, or a column headed, *Total*, *Subtotal*, *Grand total* or *Sum*, or the same in German, Dutch, French, Italian or Spanish. It holds if values above it, or beside it, add up to it. It *does not add up* only if it is one plain sum and everything below is ruled out; otherwise it could not be judged:

- the values or the total are percentages, in several currencies, marked `CR` or `DR`, or written to different numbers of places;
- a value cannot be read as a number;
- a cell that would be added has raised or lowered digits, which may be a note's number, a power or pence ([why](pipeline.md#a-tables-marks-and-line-breaks)). A total stated after such a cell is still judged if another total lies between and the values since then add up to it. This is said without `--unjudged`. So is a total that does not add up where the table marks no header and the row taken for one holds, in that column, a bare figure that a mark keeps from being read, as `45` with a raised digit or `c`, which may be a value;
- a heading or a label says the values are not for adding, or a row is a deduction, a tax, a count, a ratio, a unit price, an average or a memo;
- a row looks like a subtotal that no label gives away;
- the total lies among the values, as an average or a rate does, or is one value of the row times another;
- the figures add up counting in sixties, twelves, sixes or threes, or a heading names such a unit;
- rounding of the printed figures can explain the difference;
- one or two of the values left out of the sum, or taken from it in place of added, explain it.

A total at the top holds if the rows below add up to it, and is otherwise not judged. A named total, such as *Total assets*, is found wrong only if another total of the table adds up, because in a list of figures it is a figure of its own. A column is found wrong only if it is headed *Total* and no more, and the same columns add up to it in most rows.

The words are a list in a few languages and cannot be complete, which is why the last three rules look at the numbers alone. It holds no word of an Indian language yet, such as `कुल` or `মোট`, and a table whose figures are in native digits is not summed: there the check finds no stated total and says so in its count.

### A heading of years that is not marked

Some recognisers mark no header rows; PaddleOCR-VL is one. In such a table the first row is read as the header row where what stands after its first column is **plain years**, and **every figure below them has two decimals**. The table is then checked as if the row were marked, but a total still holds if it does with the years counted, and is not reported if, counted, it differs only by rounding.

**Nothing else of an unmarked heading is recognised**, and such a table is read with its first row of numbers among the values: column numbers, scales such as `1,000 EUR`, whole amounts under years, years with a note, and years below the first row, as under a title. A total of such a table is mostly left unjudged, and can be reported on a sound table where the printed total is rounded. **And the other way:** a first row of values that look like years, in a table whose other figures have two decimals, is read as a heading. A sound total can then be reported, where counted it could not be judged for another reason.

### Numbers

`1,265.30`, `1.265,30`, `1 265,30`, `1'265.30`, `1,23,456`, `(120.00)`, `−5`, `€ 0,05`, `12 %` and `250.00 CR` are read as decimal numbers, and summed as `Decimal`, where nothing about them is a guess. `000123` is an identifier. **A number is read only as far as its column proves it**: digits grouped by a plain space with no decimals, as `12 500`, are one number only if a number of the column shows that it groups with spaces, as `1 265,30` or a space that does not break a line does; a whole number alone in brackets, as `(1)`, takes away only if the column has a bracketed amount, since it can be a note's mark or a year; and digits on two lines of a cell are never one number. A number with a word after it that multiplies it, such as `12k`, `5 lakh` or `₹5 Cr`, is not read; `Cr` is a credit only after an amount with its cents, and never after a sum in rupees. A circled, superscript or subscript digit is not a digit; a raised or bracketed figure is taken as a footnote's mark only after a number written with a mark, such as `1,200.00¹`.

`1,265` alone can be either of two numbers. Only a number of its column that leaves no doubt decides which mark is the decimal one: one with both marks, with a mark before other than three digits, or with a mark written twice. Whole numbers decide nothing, and nor does a date or a position number in another column. Where nothing decides, a total holds if it does under either reading and does not add up only if it does so under neither.

## What it catches

Measured on tables of our own, as HTML: **not a recogniser's output**. A faulty table counts as caught if it has any finding. `uv run pytest core/tests/test_table_check_sets.py --no-cov` repeats these figures.

| Set | Sound tables marked | Planted faults caught |
|---|---|---|
| A review's tables, 90 of them awkward on purpose, with one fault of each kind planted in each | 0 of 155 | 175 of 860 |
| Tables with 120 awkward sound ones among them | 0 of 160 | 24 of 60 |
| Earlier sets and a first review's tables | 0 of 157 | 28 of 80 |

On the first set, by kind of fault:

| Planted fault | Caught | How well it is found |
|---|---|---|
| A table cut off inside a row | 87 of 155 | Best: the short row shows. |
| A dropped row | 31 of 155 | Only where a total shows it. |
| A value in the wrong column | 21 of 92 | Only where a total shows it. |
| A wrong digit | 27 of 148 | Only where a total shows it, and not if rounding could. |
| Two rows read as one | 9 of 155 | Hardly. |
| A table cut off between two rows | 0 of 155 | Not at all. |

In the tables of that set that state no total, nothing but a row cut short was found: 25 of 267 faults.

The first two sets were written separately from the rules and first run on the rules as they then were, which gave 0 of 155 marked and 192 of 860 caught, and 0 of 160 and 28 of 60. The rules were changed afterwards, so the figures above are not from tables the present rules have never met.

**Expect more false marks on your tables than these figures show.** A first version of the rules marked none of 40 sound tables of one set and then 29 of 67 written by a reviewer to look wrong.

**How often a recogniser makes each fault, and what share of its faults is caught, has not been measured.**

## What it does not do

- A table that states no total is checked for its shape alone, where a lost row or a wrong digit leaves no trace.
- **A table cut off between two rows is not seen**, unless it states a total that comes before the cut. A recogniser's table whose markup does not end is closed before it is stored, so the result cannot say that it stopped early. To keep that, the pipeline would have to record it for the element, which needs a field that `result.v1` does not have.
- A lost row where the total has a count, a tax or a deduction among its rows is usually not judged.
- Two rows read as one are a finding only in a table with two columns of amounts or more and a total that counts both, because a row of pairs can be how a table is written.
- Totals of hours and minutes, overs, or feet and inches are not judged.
- A column that goes empty part-way down is not a finding: a budget beside what was spent so far this year has exactly that shape.
- Two faults that cancel out leave the totals right.
- The tables inside the text of a whole page, from a single-stage recogniser, are not checked; their element is listed in `not_read`, as are failed elements and tables past the size limits of [`table_grid.py`](https://github.com/dahara-ai-labs/avikala/blob/main/core/src/avikala/pipeline/table_grid.py).
- In one table at most 200 stated totals of total rows, and 8 total columns, are judged, and none in a table of more than 10,000 rows times columns. The rest could not be judged.
- It checks shape and sums. It is not accounting advice.
