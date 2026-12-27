# Does a statement add up?

A bank or card statement carries its own proof: each balance follows from the one before it and the amounts between. `slm-ocr check --kind statement` works that through for a finished result and says which line does not add up. It changes nothing, uses no model, and is not part of a parse.

```sh
slm-ocr parse statement.pdf --output result.json
slm-ocr check result.json --kind statement --output findings.json
```

A made-up statement in which one amount was read as 273.35 and not 276.35:

```text
page 1, table p1-3, row 6: The balance does not add up: 2415.75 less 273.35 is 2142.40, but 2139.40 is stated. The balance falls by 276.35 and the amount read is 273.35: this fits a wrong digit. The document may itself be wrong, or a figure may not have been read as printed.
statement: 1 account, 8 transaction lines
running balances: 7 hold, 1 does not add up, 0 could not be judged
opening + money in - money out = closing: does not add up
closing balance: 1 holds
Sums do not find two faults that cancel out, nor a wrong date or description. This is not accounting advice.
```

Those sentences go to standard error and the report, as JSON, to standard output unless `--output` names a file.

| Exit code | Meaning |
|---|---|
| 0 | At least one sum holds and none fails. Others may not have been judged. |
| 3 | At least one finding. |
| 1 | Nothing could be judged, as for a document that is not a statement, or the file cannot be read or is not a result. |
| 2 | A wrong command line. |

**No finding never means that the statement is right.** It is checked for its sums, and only for those of them that could be judged. **This is not accounting advice.** Invoices are not checked yet.

## What is judged a statement

A table of dated transactions with a column of balances; or dated transactions, with no balance on their lines, between an opening and a closing balance, as on a card statement. Plain rules over the column headings and labels decide it, in [`statement_kind.py`](https://github.com/daharalabs/slm-ocr-pipeline/blob/main/core/src/slm_ocr/pipeline/financial/statement_kind.py). A loan's schedule of interest and principal, a table of quantities or shares, and anything with no date or no balance are **not judged**, and the report says why.

Headings and labels are known in English, German and French, and some in Spanish, Italian and Dutch. A statement in words that are not in the list is not judged, or only in part.

## What is read

Opening and closing balances, in the table, above or below it, in a summary box, or as *brought forward* and *carried forward*; transactions, with amounts in one signed column, in two columns, or marked `CR`, `DR`, `S`, `H` or in a column of their own; lines oldest or newest first; a balance on every line or only on some; tables that go on over several pages; several accounts in one document; and totals of money in and out. Numbers are read as [the table check reads them](table-check.md#numbers), and summed as `Decimal`.

Where a statement does not say which side an unsigned figure is on, as a card's balance that is money owed, the reading under which most balances add up is taken.

## What is checked

| Rule | A finding when |
|---|---|
| `running_balance` | A balance is not the one before it and the amounts between. |
| `opening_balance` | The opening balance stated apart is not the one the table starts with. |
| `page_carry` | A page does not start with the balance the page before it ended with. |
| `closing_balance` | The stated closing balance does not follow from the lines. |
| `total_in`, `total_out` | A stated total is not the sum of its lines: of its table, its page, or the account. |
| `whole_statement` | Never a finding by itself: opening + money in − money out = closing, as a summary of the above. |

Each rule at each place answers **holds**, **does not hold** or **could not be judged**, with why.

### Where the fault lies

A balance that does not follow from the line above, while the line below does not follow from it by the same amount the other way, is itself the odd one, and is named. Otherwise the line whose balance breaks is named, with what would make it hold. A hint says which kind of fault the figures fit, if exactly one does: a **wrong digit**, a **sign or column**, a **line read twice**, or a **line missing**. A hint is never a correction. Where nothing before a line confirms its balance, both rows are named.

Where there is no balance between an opening and a closing one, as on many card statements, a sum that fails cannot say which line is wrong, and the finding is at the closing balance.

## When it does not speak

A false mark costs more than a missed fault. A sum is **not judged** when:

- an amount or a balance in it cannot be read;
- there is no balance before it, or after it;
- a table of transactions on the way was not read;
- its amounts show nothing of which were money in and which money out, and it does not add up;
- no figure shows whether a mark parts thousands or decimals, as in a statement written without cents. If the running balances add up under one reading only, that one is used, and every finding says so;
- a line has a figure in a column that is not understood, such as a fee beside the amount;
- charges or payments stated apart from the lines are the size of the difference;
- another closing balance is stated too, which may be of another account;
- most of an account's balances do not add up, which more likely means that the table is not read as it is written.

A listing with no balances beside a table that has them is set aside and named in `not_read`, as are failed elements and the tables inside the text of a whole page, from a single-stage recogniser. A document of more than 20,000 lines is not judged.

## What it finds

Measured on made-up statements written as tables and paragraphs: **not a recogniser's output, and no real bank's documents**. A statement counts as marked if it has any finding; a faulty one counts as caught if it has one, and as located if a finding is at the faulty row. Faults that no sum can show are left out.

The fair figures are those of statements the rules had not met. Two sets were written separately from the rules, of British, American, German, French and Indian statements, and each was run once on the rules as they then were:

| Set, on its first run | Sound statements marked | Faults caught | Located |
|---|---|---|---|
| First | 5 of 60 | 217 of 310 | 181 |
| Second, after changes for what failed on the first | 4 of 65 | 245 of 327 | 207 |

**Expect the same of statements from your bank**: about one sound statement in fifteen marked, and about one fault in four missed, most often because a heading, a label or a layout is one the rules do not know. The rules were then changed for the failures of the second set too, and have not been run on statements unseen since.

On the sets as they are now, which the rules have met, `uv run pytest core/tests/test_statement_check_sets.py --no-cov` repeats:

| Set | Sound statements marked | Faults caught | Located | Statements not judged |
|---|---|---|---|---|
| First | 0 of 60 | 287 of 310 | 242 | 2 |
| Second | 0 of 65 | 287 of 327 | 241 | 6 |
| Drawn by rule, seeds tuned on | 0 of 200 | 960 of 986 | 891 | 0 |
| Drawn by rule, seeds held out | 0 of 200 | 956 of 977 | 884 | 0 |

The statements drawn by rule are far more alike than real ones, so their figures say little of other layouts. **What a recogniser makes of real statements, and what share of its faults sums catch, has not been measured.**

## What sums cannot find

- Two faults that cancel out, such as two amounts wrong by as much, one each way.
- A wrong date or description, or a line in the wrong order where no balance is printed between.
- A line missing where no balance, total or closing figure covers it, such as the last lines before no closing balance.
- Which line is wrong among lines with no balance between.
- A statement the bank itself printed wrong from one that was read wrong: hence *does not add up*.

## As a library

```python
from slm_ocr.pipeline.financial import check_statement_result, summary_lines

report = check_statement_result(result)
for line in summary_lines(report):
    print(line)
```

`report.findings` and `report.checks` name the element, its page and box, and the rows and columns of its table, counted from 1. To check figures that a person has corrected, give `check_statement` the content, `content_of(result)`, with a `TableBlock` or `TextBlock` replaced.
