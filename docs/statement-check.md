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
closing balance: 1 holds
not checked, as none was found: total of money in, total of money out
Sums do not find two faults that cancel out, nor a wrong date or description, and no finding does not mean that the statement is right. This is not accounting advice.
```

Those sentences go to standard error and the report, as JSON, to standard output unless `--output` names a file.

| Exit code | Meaning |
|---|---|
| 0 | At least one sum holds and there is no finding. Others may not have been judged. |
| 3 | At least one finding. |
| 1 | Nothing could be judged, as for a document that is not a statement, or the file cannot be read or is not a result. |
| 2 | A wrong command line. |

**No finding never means that the statement is right.** It is checked for its sums, and only for those of them that could be judged. The summary says what held, what could not be judged and why, and names a closing balance or a total that it found none of, so that nothing is taken as checked that was not. **This is not accounting advice.** Invoices are not checked yet.

## What is judged a statement

A table of dated transactions with a column of balances; or dated transactions, with no balance on their lines, between an opening and a closing balance, as on a card statement. Plain rules over the column headings and labels decide it, in [`statement_kind.py`](https://github.com/daharalabs/slm-ocr-pipeline/blob/main/core/src/slm_ocr/pipeline/financial/statement_kind.py). A loan's schedule of interest and principal, a table of quantities or shares, and anything with no date or no balance are **not judged**, and the report says why.

Headings and labels are known in English, German and French, and some in Spanish, Italian and Dutch. A statement in words that are not in the list is not judged, or only in part.

## What is read

Opening and closing balances, in the table, above or below it, in a summary box, or as *brought forward* and *carried forward*; transactions, with amounts in one signed column, in two columns, or marked `CR`, `DR`, `S`, `H`, `Af`, `Bij` or in a column of their own; lines oldest or newest first; a balance on every line or only on some; tables that go on over several pages; several accounts in one document; and totals of money in and out. Numbers are read as [the table check reads them](table-check.md#numbers), and summed as `Decimal`.

## It speaks only about what it fully understands

A heading only suggests what a column does to the balance. **The running balances prove it**: of all the ways of reading the columns (each adds, takes away or does neither, and an unmarked balance is money held or money owed), the one under which the balances add up is taken, whatever the headings say or in whatever language. It counts as proven only if nearly all balances hold under it (about nine in ten, and at least two), and no other reading holds a balance that it does not. On a long statement the readings are compared on its first 500 balances.

Where there are no balances on the lines, as on many card statements, nothing can prove a reading, so every column has to be named by a heading that is known.

## What is checked

| Rule | A finding when |
|---|---|
| `running_balance` | A balance is not the one before it and the amounts between. |
| `opening_balance` | The opening balance stated apart is not the one the table starts with. |
| `page_carry` | A page does not start with the balance the page before it ended with. |
| `closing_balance` | The stated closing balance does not follow from the lines. |
| `total_in`, `total_out` | A stated total is not the sum of the lines it may cover, **and** a balance of the account does not add up either. A total that differs while the balances hold may be of something else, and is not judged. |

Each rule at each place answers **holds**, **does not hold** or **could not be judged**, with why.

### Where the fault lies

A balance that does not follow from the line above, while the line below does not follow from it by the same amount the other way, is itself the odd one, and is named. Otherwise the line whose balance breaks is named. A hint names a kind of fault only if the figures fit exactly one: a **wrong digit**, a **sign or column**, or a **line read twice**. Else it gives the difference and says that the cause is not clear. A hint is never a correction. Where nothing before a line confirms its balance, both rows are named.

Where there is no balance between an opening and a closing one, a sum that fails cannot say which line is wrong, and the finding is at the closing balance.

### Figures stated apart from the lines

Statements print other money beside the account: rewards, a savings pot, a loan, the balance on the day of download. A balance or total written outside the transaction table is compared with the lines, and one that agrees **holds**. One that differs is a finding only if its words and its place tie it to this account:

- the document has one account with lines;
- it does not stand under a heading of something else, or of a kind the check does not know;
- where the lines carry running balances that hold, the figure for the other end, stated in the same place, does not differ as well;
- where those balances hold and its words are not certain (*statement balance*, *total due*, a balance on a single date), it is a wrong sign or digit away from what the lines give.

Else it could not be judged, as something that may be of something else. A lost mark is treated alike: where balances are marked `Cr` and `Dr`, or `H` and `S`, or amounts carry a mark, and one figure has none, no sum that needs its side is judged.

## When it does not speak

A false mark costs more than a missed fault. A sum is **not judged** when:

- an amount or a balance in it cannot be read;
- there is no balance before it, or after it;
- a table of transactions on the way was not read, or has no balances while others of the account do;
- too few balances add up, or they add up under two readings of the columns;
- a line between has a figure in a column that neither a heading nor the balances explain, and the column is named;
- a row between may be a total: it names one, has money on both sides, has no date and no words, or is the sum of the rows above it;
- what follows a heading, a closing balance or another opening balance may be of another account;
- charges or payments stated apart from the lines are the size of the difference;
- another closing balance is stated too, which may be of another account;
- a balance stated apart may be of something else, as above;
- with no running balances, the sum works without a later table and not with it, as when a list of direct debits shows the same money again;
- a figure lacks the mark of its side where others have one.

A statement is not judged at all when no amount shows whether a mark parts thousands or decimals, as when it is written without cents, or when it has more than 20,000 lines. Nor, as a rule, are sections headed *Credits* and *Debits* whose amounts carry no sign, beside a table of daily balances: nothing there shows which way an amount goes. Tables under a heading of *pending* transactions are left out. Failed elements, and the tables inside the text of a whole page from a single-stage recogniser, are not read and are named in `not_read`.

## How far to trust it

It has been tried only on made-up statements written as tables and paragraphs: **not a recogniser's output, and no real bank's documents**. They cover British, North American, European, Indian and Brazilian layouts. Real statements differ, in layout, wording and in what a recogniser makes of them. How often the check is silent on them, or wrong, has not been measured, and no rate is claimed.

The rules were written against sets of made-up statements, sound and with planted faults, and changed for what failed on them. Sets written by someone who had not read the rules have each time found sound statements marked that the earlier sets did not. Expect that of your own documents too. The tests keep what has been learnt: on those sets no sound statement is marked and most planted faults are found.

It is built to prefer silence, so a fault can go by. In particular:

- a total that differs while every balance holds is not judged;
- a closing balance or total under words or headings that are not known is not read, and the summary says that none was found, or that it may be of something else;
- a mistake in a figure that no sum uses changes nothing.

**No finding is not a sign that a statement is right.** Read what the summary says was checked, what could not be judged and what was not found.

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

`report.findings` and `report.checks` name the element, its page and box, and the rows and columns of its table, counted from 1. `report.accounts` has, for each account, its number of lines and, where they are known, its opening and closing balances as written and what was paid in and out. To check figures that a person has corrected, give `check_statement` the content, `content_of(result)`, with a `TableBlock` or `TextBlock` replaced.
