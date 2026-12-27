# Does a statement add up?

A bank or card statement carries its own proof: each balance follows from the one before it and the amounts between. `slm-ocr check --kind statement` works that through for a finished result and says which line does not add up. It changes nothing, uses no model, and is not part of a parse.

```sh
slm-ocr parse statement.pdf --output result.json
slm-ocr check result.json --kind statement --output findings.json
```

A made-up statement in which one amount was read as 273.35 and not 276.35, and whose closing balance is printed wrong:

```text
page 1, table p1-3, row 6: The balance does not add up: 2415.75 less 273.35 is 2142.40, but 2139.40 is stated. The balance moves by 276.35 and the amount read is 273.35: this fits a wrong digit. The document may itself be wrong, a figure may not have been read as printed, or rows that do not belong together may stand in one table.
note: page 1: The last balance of the lines is 1687.10; 'Closing balance' on page 1 says 1777.10. They may belong to different things: compare them.
statement: 8 lines checked, each against the balance before it and its amount: 7 follow, 1 does not, 0 could not be judged
Sums do not find two faults that cancel out, nor a wrong date or description, and no finding does not mean that the statement is right. This is not accounting advice.
```

Those sentences go to standard error and the report, as JSON, to standard output unless `--output` names a file.

| Exit code | Meaning |
|---|---|
| 0 | At least one line follows from the balance before it and there is no finding. Others may not have been judged. |
| 3 | At least one finding. A note alone is not one. |
| 1 | No line could be judged, as for a document that is not a statement or has no running balance, or the file cannot be read or is not a result. |
| 2 | A wrong command line. |

**This is not accounting advice.** Invoices are not checked yet.

## The one rule: only the lines can be marked

| | What it is | Where it comes from |
|---|---|---|
| **Finding** | *does not add up* | A balance of a table of transactions, proven on that table, that does not follow from the row before it and its amount. Nothing else is ever a finding. |
| **Note** | *compare them* | Any other figure that differs from the lines: an opening or closing balance in a paragraph or a box, a row or a table of totals, the balance carried to another page. It is not a fault, is not counted as one, and has its own type in the report. |

A note says both figures and where they stand, and that they may belong to different things:

```text
note: page 3: The last balance of the lines is 1204.50; 'Closing balance' on page 3 says 1240.50. They may belong to different things: compare them.
```

The reason is that what stands around the lines cannot be told from the figures alone. Statements print rewards, savings, loans, limits, the balance on the day of download and yesterday's totals beside the account, and a difference from one of those is no fault. The cost is real: a closing balance that is printed wrong apart from the lines is shown to you, not marked.

## What is checked

A table of dated transactions with a column of balances. **The running balances prove how its columns are read**: of all the ways (each column adds, takes away or does neither, and an unmarked balance is money held or money owed; oldest line first or newest first), the one under which the balances of that table follow is taken, whatever the headings say or in whatever language. It counts as proven only if nearly all of them follow (about nine in ten, and at least two), and no other reading has one follow that it does not. Each table is proven by itself. On a long one the readings are compared on its first 500 balances.

Each line's balance then **follows**, **does not**, or **could not be judged**, with why. A balance that does not follow, while the next does not follow from it by the same amount the other way, is itself the odd one and is named; otherwise the line whose balance breaks. A hint names a kind of fault only if the figures fit it: a **wrong digit**, a **sign or column**, or a **line read twice**. Else it gives the difference and says that the cause is not clear. A hint is never a correction. Where nothing before a line confirms its balance, both rows are named.

## When it does not speak

A false mark costs more than a missed fault. A line is **not judged** when:

- an amount or a balance it needs cannot be read, among them a figure written finer than the money beside it, as a footnote mark joined to an amount makes it;
- there is no balance before it in its table, so the first line of a table that opens with no balance is never checked, or none after it;
- too few balances of its table follow, or they follow under two readings of its columns;
- a figure between stands in a column that neither a heading nor the balances explain, and the column is named;
- a row between may be a total: it names one, has money on both sides, or has no date and no balance;
- a figure lacks the mark of its side where others have one.

A row with a figure and no amount marks nothing: a limit, an available balance or a rate under the lines is passed over.

## What is compared

A figure outside the lines is compared only where that is reasonable, and else the summary says it was **not looked at**:

- its label says which figure it is: an opening or closing balance, or a total of money in or out. *Statement balance*, *total due*, *current balance* and a balance on a date do not;
- the document has one run of tables whose balances follow one another, and names one account number at most;
- it does not stand under a heading that is of something else, or of no known kind;
- for a total, every line was judged and follows.

A table's own rows of totals are compared with its column, and its closing or carried row with its last balance. A table that starts where the one before did not end, on a later page and laid out alike, gives a note. The summary also says which figures were compared and agree.

Where lines carry **no running balance**, as on many card statements, no line can be checked by itself. Only where the opening balance, the lines and the closing balance stand in **one table**, with their labels in its rows, is the opening balance plus the lines compared with the closing one; a difference is a note. Figures in a box apart from such lines are not compared at all.

## What is judged a statement

A table of dated transactions with a column of balances, or dated transactions between an opening and a closing row of one table. A loan's schedule of interest and principal, a table of quantities or shares, and anything with no date or no balance are **not judged**, and the report says why. So is a document in which no amount shows whether a mark parts thousands or decimals, as when it is written without cents, or one of more than 20,000 rows. Tables under a heading of *pending* transactions are left out. Failed elements, and the tables inside the text of a whole page from a single-stage recogniser, are not read and are named in `not_read`.

Column headings and labels are known in English, German and French, and some in Spanish, Italian and Dutch. Numbers are read as [the table check reads them](table-check.md#numbers), and summed as `Decimal`.

## How far to trust it

It has been tried on made-up statements, nearly all written as tables and paragraphs and not as a recogniser's output, and on **no real bank's documents**. Real statements differ, in layout, wording and in what a recogniser makes of them. How often the check is silent on them, or wrong, has not been measured, and no rate is claimed.

**No finding is not a sign that a statement is right.** Read what the summary says was checked, what was only compared and what was not looked at.

## What sums cannot find

- Two faults that cancel out, such as two amounts wrong by as much, one each way.
- A wrong date or description, or a line in the wrong order where no balance is printed between.
- A line missing where no balance after it covers it, as the last lines of a statement whose end is printed apart.
- Which line is wrong among lines with no balance between.
- A statement the bank itself printed wrong from one that was read wrong: hence *does not add up*.

## As a library

```python
from slm_ocr.pipeline.financial import check_statement_result, summary_lines

report = check_statement_result(result)
for line in summary_lines(report):
    print(line)
```

`report.findings`, `report.notes` and `report.checks` name the element, its page and box, and the rows and columns of its table, counted from 1. `report.accounts` has, for each run of tables whose balances follow one another, its number of lines and, where they are known, its first and last balances as written and what was paid in and out. To check figures that a person has corrected, give `check_statement` the content, `content_of(result)`, with a `TableBlock` or `TextBlock` replaced.
