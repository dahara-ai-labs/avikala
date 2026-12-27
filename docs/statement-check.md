# Does a statement add up? (experimental)

A bank or card statement that prints a balance on its lines carries its own proof: each balance follows from the one before it and the amount of its line. `slm-ocr check --kind statement` works that through for a finished result and says which line does not. It changes nothing, uses no model, and is not part of a parse. **It is experimental**: it has been tried on made-up statements only, and it may change or be removed.

```sh
slm-ocr parse statement.pdf --output result.json
slm-ocr check result.json --kind statement --output findings.json
```

A made-up statement in which one amount was read as 273.35 and not 276.35, and whose closing balance is printed wrong:

```text
page 1, table p1-3, row 6: The balance does not add up: 2,415.75 less 273.35 is 2,142.40, but 2,139.40 is stated. The balance moves by 276.35 and the amount read is 273.35: this fits a wrong digit. The document may itself be wrong, a figure may not have been read as printed, or rows that do not belong together may stand in one table.
note: page 1: By the last line, they end at 1,687.10; 'Closing balance' on page 1 says 1,777.10. They may belong to different things: compare them.
statement: 8 lines, each against the line before it: 6 follow, 1 does not, 1 could not be judged
could not be judged: page 1, row 3: the row before it is not a line read in full
Sums do not find two faults that cancel out, nor a wrong date or description, and no finding does not mean that the statement is right. This is not accounting advice.
```

Those sentences go to standard error and the report, as JSON, to standard output unless `--output` names a file. Figures in the sentences are written with the document's decimal mark; in the JSON they are plain decimals.

| Exit code | Meaning |
|---|---|
| 0 | At least one line follows and there is no finding. Others may not have been judged. |
| 3 | At least one finding. A note alone is not one. |
| 1 | No line could be judged, as for a document with no running balance, or the file cannot be read or is not a result. |
| 2 | A wrong command line, such as `--unjudged`, which is for the table check. |

**No finding does not mean that a statement is right. This is not accounting advice.** Invoices are not checked.

## The rules

**A line is judged only against the row directly above or below it** in its table, and only if both are read in full: a balance and exactly one amount, and a date where the table's lines have dates. Any other row between them, whatever it is (a heading, a total, a blank, a row that could not be read, a date or two merged into one), ends the chain, and what follows starts anew. Nothing is ever joined across it, so no word of a row has to be understood. The same holds from one table or page to the next.

**The balances prove how the columns are read**: of all the ways (each column adds or takes away, and an unmarked balance is money held or money owed), the one under which most lines follow is taken. For each run of lines they also say whether the oldest or the newest is first; where they do not, the run is not judged.

**A line is marked only if two lines follow on each side of it.** A wrong balance, which breaks its own line and the next by the same amount, is one finding at that line. A hint names a kind of fault only if the figures fit it: a **wrong digit**, or a **wrong sign or column**. A hint is never a correction.

So these are **not judged**, each with its reason:

- the first line of each run, and any line after a row that is not a line;
- a break at either of the first two or last two lines of a run, or near another break;
- a row whose balance does not move, as at a total or a row printed twice; two rows alike, balance and all, give a **note** that one may be printed twice;
- a difference of one unit in the last place, as a bank's rounding leaves;
- money in and money out: where the balances follow only with the two exchanged, against the column headings, nothing in the table is judged;
- an amount that would follow the other way round, where its column is not headed money in or out and none of its amounts is written below zero: its side may stand somewhere that was not read;
- a figure with no `CR` or `DR`, where others have one;
- anything in a cell with raised or struck text, as a footnote's mark or a cancelled figure, or written finer than the money beside it.

## Opening and closing balances

A balance stated under a label such as *opening balance* or *closing balance*, in the text, in a box of its own or in a row of the table, is compared with the two ends of the lines. A difference is a **note**, never a finding, and one figure that agrees is enough:

```text
note: page 3: By the last line, they end at 1,204.50; 'Closing balance' on page 3 says 1,240.50. They may belong to different things: compare them.
```

It is compared only where the document has one table of lines and all of them are one run. Else the summary says it was **not looked at**. Totals of money in and out are not compared, nor is one page's balance with the next page's.

## What it does not do

- A statement with **no balance on its lines**, as many card statements, is not judged, even where it states an opening and a closing balance.
- **Short statements are often silent**: a fault can be marked only with two following lines on each side. Many faults go by: those on the first or last lines of a table or beside a row that is not a line, and all of them where balances are printed once a day or once every few lines.
- Two faults that cancel out, a wrong date or description, and a page or line missing where no balance after it shows it, are not found.
- A statement the bank itself printed wrong cannot be told from one that was read wrong: hence *does not add up*.

## What it reads

A table with a column of dates, a column of balances and one or more columns of amounts, headed in English, German, French, Spanish, Italian or Dutch; some tables headed in other words are understood by what they hold. Numbers are read as [the table check reads them](table-check.md#numbers), and summed as `Decimal`. A document in which no amount shows whether a mark parts thousands or decimals is not judged. One table of more than 2,000 rows is not read and is named in `not_read`; a document of more than 20,000 rows is not judged. Failed elements, and the tables inside the text of a whole page from a single-stage recogniser, are not read.

It has been tried on made-up statements, nearly all written as tables and paragraphs and not as a recogniser's output, and on **no real bank's documents**. How often it is silent, or wrong, on real statements has not been measured, and no rate is claimed.

## As a library

```python
from slm_ocr.pipeline.financial import check_statement_result, summary_lines

report = check_statement_result(result)
for line in summary_lines(report):
    print(line)
```

`report.findings`, `report.notes` and `report.checks` name the element, its page and box, and the row and columns of its table, counted from 1. To check figures that a person has corrected, give `check_statement` the content, `content_of(result)`, with a `TableBlock` or `TextBlock` replaced.
