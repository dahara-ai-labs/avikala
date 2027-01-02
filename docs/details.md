# Details of a document

A **detail** is something a **document** states, taken out of a finished result with its place: a date, a number with a check digit, a web or e-mail address. It says what the document says, **not that it is true**, and it is only as good as the reading: a misread digit looks like any other digit. Only a check digit can show one, and only for the numbers that have it.

Values **known to be personal** are left out unless you ask for them: a labelled birth date, an Aadhaar or payment card number, a PAN and an e-mail address. That is not every personal value. **A date can be somebody's birth date where nothing near it says so**, and it is then listed like any other date.

## For which papers

- **Meant for** invoices, statements, contracts, letters and minutes. One that names people with their dates of birth, such as an insurance policy with its nominees, a will or an application for a loan, is a paper about people.
- **Not for** identity papers, certificates, and forms and lists about people. A birth date with no label is a date like the others there: in a family table the oldest birth date becomes `date_first`, and a range from 1961 to 2026 meets every time that is asked for, so it neither helps a search nor hides anything from it.

```sh
avikala parse document.pdf --output result.json
avikala details result.json --output details.json
```

The command works on any result of `result.v1`, from any server. It needs no **engine** and not the file, changes nothing, and gives the same for the same result. It writes the details, and [what is on each page](#what-is-on-a-page) and in the document. From Python these are `find_details(result)` and `count_contents(result)` of `avikala.pipeline.details`.

## An example

A made-up invoice of one paragraph:

```text
Namuna Traders
GSTIN: 19AAAAA0000A1ZZ
Invoice date: 12/03/2026
Payment due: 28/03/2026
Questions to accounts@namuna.example
```

Three of the details `avikala details` gives for it:

```json
[
  {"kind": "gstin", "mark": "proved", "text": "19AAAAA0000A1ZZ",
   "value": "19AAAAA0000A1ZZ", "label": "GSTIN", "personal": false,
   "page": 1, "element": "p1-1"},
  {"kind": "date", "mark": "as_read", "text": "12/03/2026", "value": "2026-03-12",
   "label": "Invoice date", "why": "order shown by 28/03/2026 on page 1",
   "personal": false, "page": 1, "element": "p1-1"},
  {"kind": "date", "mark": "as_read", "text": "28/03/2026", "value": "2026-03-28",
   "personal": false, "page": 1, "element": "p1-1"}
]
```

The e-mail address is not among them. It is known to be personal, so it is only counted:

```json
"left_out": [{"kind": "email", "page": 1, "element": "p1-1", "count": 1}]
```

## Marks

| `mark` | Means |
|---|---|
| `proved` | The number has the shape of its kind and its check digit fits |
| `as_read` | It can mean only one thing. Nobody has proved its digits |
| `unsure` | It can mean two things, or its check digit does not fit, or it cannot be turned into a value. `why` says which; a date of two ways has every one in `readings` |

A check digit also fits by luck, about once in 36 for a GSTIN and once in 97 for an IBAN.

## What is taken out

| `kind` | What it is | Best mark |
|---|---|---|
| `date` | A day: `2026-03-12`, `12 March 2026`, `12/03/2026`, also with the digits of the scripts of India | `as_read` |
| `gstin`, `iban` | With their check digits | `proved` |
| `isbn` | 13 digits after 978 or 979, or 10 after its label | `proved` with its label or hyphens; 10 digits `as_read` |
| `issn` | After its label | `proved` |
| `web_address` | From `http`, `https` or `www.`. [A long number cuts it](#addresses) | `as_read` |
| `script` | The script of the document and of each part of 20 letters or more: the one of 8 letters in 10, else every one | `as_read` |
| `birth_date`, `aadhaar`, `pan`, `card`, `email` | [Values known to be personal](#values-known-to-be-personal) | `as_read` |

**Aadhaar and payment card numbers are only ever given by their last four digits:** `value` holds the four, and `text` is `XXXX 1234`. The full number stays in the result's text and nowhere in the details.

One entry has `kind`, `mark`, `text` as printed (spaces and dashes made plain), `value`, `readings`, `label`, `why`, `personal`, `page`, `element`, and in a table `table`, `row` and `column`, counted from 1. A field that does not apply is absent. An entry about the whole document has no `page` and no `element`. More kinds can come.

A number is looked for by its shape, and after its label: `GSTIN`, `IBAN`, `ISBN`, `ISSN` and the like, on the same line, on the line before, or in the cell to the left or above. A number that stands after its label and does not fit is given as `unsure`, so that a misread character can be looked at. It is given whole only where it has the length of its kind (GSTIN 15, IBAN by its country, ISBN 10 or 13, ISSN 8) and no 12 or more of its digits, wherever they start, pass as an Aadhaar or card number. Else its last four characters are all that is given: a PAN written after `GSTIN` is `XXXX 281M`. A line's end inside a number divides it as a space does. After its label a number is also read written one character at a time, as in a form's boxes, and every number of a list (`4111…; 3714…`); a table's heading such as `Aadhaar No. / Card No.` labels both.

### Addresses

Numbers are not looked for inside a web or e-mail address. A web address with 8 digits or more after its host, `%` signs read, is given as its scheme and host alone (`https://example.com`), and `why` says that the rest is left out; so is one that holds a PAN you did not ask for. An e-mail address with 8 digits or more in its name has the whole name masked: `XXXX@example.com`.

## Dates

A `date` can be somebody's birth date where nothing near it says so: see [for which papers](#for-which-papers).

- **The order of `03/04/2026` is never guessed.** It is taken from you (`--date-order dmy` or `mdy`, `date_order=` from Python), or from another date of the same document, written with the same separator, with a day over 12 and a four-digit year, where no date of the document shows the other order. Otherwise the entry is `unsure` with both readings.
- **A year of two digits** takes a century only where the same year is written in full by another date of the document: `25/03/26` is 2026 beside `01/01/2026`, and not beside `01/01/2025`. Otherwise every reading is listed, `dates_open` is 1 and the date does not stand in the range: it is not counted in `dates` and moves neither `date_first` nor `date_last`.
- **A list or a range of days** gives each day named: `10, 12 and 22 December 2025`, `2–14 August 2026`, `1 August to 15 October 2025`, `7, 9 और 21 मार्च 2024`, and between numbers `12-14/07/2026`, `14.07 - 18.07.2026`. A day takes the month and year it shares. Where a number may be no day, as in `Room 3 and 12 March 2026`, or the order does not fit, as in `28 December to 5 January 2026`, only the whole dates are entries and `dates_open` is 1. A day alone before a dash with spaces, as in `Sl 2 - 25/12/2026`, is taken for a number unless a word such as `from` stands before it.
- **A date in words may run over a line break:** `14th` and `July, 2026` on two lines of one text are one date.
- **Said in an entry and not turned into a value:** a day that does not exist (31/02), a day and month with no year written with a month's name (`12 March`), a date of the Bengali, Saka or Vikram calendar, separators that differ.
- **Taken for no date:** a month alone, a time, a version (also with a year in full, after a word such as `Version`), a section or a part number, numbers with points or dashes right after a word that numbers things, such as `paragraph`, `section`, `clause`, `rule`, `figure`, `table`, `chapter`, `page`, `version`, `no.`, `§`, `अनुच्छेद`, `धारा`, `অনুচ্ছেদ` or `ধারা` (`12/12/2026` after one stays a date), a number joined to a longer code (`INV-12-03-2026`), and a date inside a web address. Else a number with a year of four digits in its third place is not taken for a section number: `5.3.2026 Minutes` is a date. Struck-out text is not looked at.
- **Never both gone:** a whole date, three numbers with a year of four digits or a day and a year beside a month's name, is either listed or passed over, whatever stands beside it, so that `dates_open` is 1. A word that numbers things does not reach a whole date through bare numbers: in `clause 2 to 2026-06-10` the date is listed.
- **Said, with no entry** (`dates_open` is 1 and `looked_for` says so): what may be a date and is not safe to read.
    - A day and month written as numbers with no year, such as `13/03`, where a word such as `on` or `due` says that a date follows, or each has two digits and one a nought in front. `3/4 of an inch` is a fraction.
    - A month and a year with no day: `March 2026`.
    - A year of four digits in a part that is mostly in a script whose month names are not read, such as Tamil or Gujarati, and that is of no date that was found.
    - A short year with a dash or a point where nothing says that a date follows: `from 9.11.26` is taken for a version. With two digits each for day and month, a four-digit date of the document that has the year is enough.
    - A year before 1800 or after 2100, or one with more digits than a year has, such as a note's number stuck to it.
    - A date written as numbers and broken over two or three lines of a text, or cells of a row, among them a form's boxes for day, month and year with two, two and four digits.

Month names are read in English. No other language's month names or labels are claimed yet. A date whose month is written in a language of the Latin, Devanagari or Bengali script with no word list, Assamese or German among them, is not seen: it makes no entry and leaves `dates_open` at 0. A date written as eight digits, `20260312`, is not read and leaves it at 0 too: long numbers are everywhere. So is a month and a year written as numbers, `03/2026`.

## Values known to be personal

A labelled birth date, an Aadhaar number, a PAN, a payment card number and an e-mail address are left out, and `left_out` says how many of each kind, known to be personal, stand in each element. A kind is given when you name it, and every kind when `--personal` stands with no name after it:

```sh
avikala details result.json --personal email,pan
avikala details result.json --personal
```

An Aadhaar number and a card number are only ever given by their last four digits. A PAN is given whole, only when you ask for it.

**A labelled birth date** is one that a label of a birth is beside, however its letters are divided (`D.O.B`, `D/O/B`). The label also covers the dates listed with its date (`Born 3-5 March 1990`, `12/03/1990 or 13/03/1990`), and, where no date stands beside it, the next date without a label of its own within three lines, cells or parts. Where it is in doubt, such a date is taken for one of a birth, left out and counted.

In a table such a label rules its whole column and its whole row, as far as the table goes: under a title, over two or three rows of headings, and after or under its values where nothing before them says otherwise. A heading of another kind of date, such as `Date of Joining`, takes a column or a row over. A label of an Aadhaar, card or PAN number reaches as far. A table without headings that comes right after one with such a column, with as many columns, carries the column on. Under a label such as `Dates of birth` the whole list is of births, up to the next heading or paragraph. A label is a few words of its own: a sentence that says `born` labels nothing.

**This does not make a document safe to share.**

- The text of the result still holds every value. They are only not lifted into a list that is easy to file, log and pass on.
- A value is known to be personal by its shape or by the words beside it. A birth date with no label, with a label more than three lines away, or with a label in a language that is not read, **is listed like any date**. A nominee's line or a family table often prints a birth date with no label at all.
- Without a label, an Aadhaar number is found only where it is printed as three groups of four, a card number only as printed in groups or shortly after a word such as `card`, and both and a PAN only in a document that speaks of them somewhere. An Aadhaar number printed with no groups inside a transaction's reference is not found.
- Telephone numbers, names and postal addresses are not looked for at all.
- A GSTIN holds the PAN of its holder by its nature, an IBAN names a bank account, and a web address can carry anything with fewer than 8 digits. These are given.

## What was looked for

`looked_for` names each kind with a `state`, so that "none found" does not look like "nobody looked". It is `incomplete`, with `why`, where a part was not read or was read as empty, a chart or a picture was not read, a [check](pipeline.md#a-table-that-may-have-lost-a-column) doubts a part, a text was too long to be searched in full, or, for dates, something that may be a date was not taken for one.

`done` says that all the text of the result was searched. It does not say that every value was found.

Two lists name the elements behind such a reason, and are absent when empty: `unsearched`, those too long to be searched in full, and `passed_over`, those with something that may be a date and was not taken for one. Look there to check by eye.

## Facts to file and filter by

`summarise_dates(result, found, elements)` gives the flat facts of the dates of some elements of a result, such as those of one page, or of the whole document without `elements`:

| Field | What it is |
|---|---|
| `dates`, `dates_unsure` | How many different dates stand in the range, and how many of those can be read two ways. `dates` is 0 exactly where `date_first` and `date_last` are `None` |
| `date_first`, `date_last` | The earliest and latest reading of any of them, as `20260312`; `None` with no date |
| `dates_open` | 1 where the range may not hold every date: a part failed, came without text or is doubted by a check, something written as a date could not be turned into one, a short year was left open, a labelled birth date was left out, or something that may be a date was not taken for one. Else 0 |

A date among these can be somebody's birth date where nothing near it says so: use them [for the papers they suit](#for-which-papers).

**To find the documents of a time**, search in two groups and show them as such. **Fits:** the document's range meets the time asked for, whatever `dates_open` says. **Perhaps:** it does not, and the document cannot be ruled out: no date stands in a range (`dates` is 0), or `dates_open` is 1. Search the first group, then the second. A range is two edges: one that runs from January to December meets March without holding a date in March, so who needs the day itself looks in the list of details. A filter lets a document through, but a search gives only the nearest pieces, so "is there a document that …" needs the list, or a `k` as large as the store. The [LangChain loader's page](langchain.md) shows how to filter.

**Pictures and charts that were not read do not count.** A date that stands only in a picture, or on a chart's axis, is in no range and leaves `dates_open` at 0. `looked_for` says that they were not read, and `pictures_not_read` [counts them](#what-is-on-a-page): if that matters to you, add the documents with `charts` over 0 to the second group. Labelled birth dates are never in the range, even when you asked for them. A birth date with no label is.

**A document that could not be read** has no result, so there is nothing to ask. Give for it `dates` 0 and `dates_open` 1, and no counts: counts of 0 would read as nothing found.

## What is on a page

`count_contents(result)` counts what is in the whole document, `count_contents(result, page=2)` what is on one page, and `count_contents(result, elements)` what some elements hold. It searches nothing and needs no `find_details`, and none of these is a date or another value of the document.

| Field | What it counts |
|---|---|
| `words` | Runs of text between spaces that hold a letter or a digit, so the vowel signs and joiners of the scripts of India are inside their word; absent where most letters are Chinese characters, Japanese kana, Thai, Lao, Khmer or Burmese, which write no spaces between words |
| `characters` | The characters of the text as read, without line breaks, characters that are not seen and the markup of a table or of a page read as Markdown; code is counted as it stands |
| `tables` | The parts that are a table or hold one |
| `pictures` | Figures, and pictures in a header or footer, charts apart |
| `charts` | The figures that the layout calls a chart |
| `headings` | Titles and section headings, and the headings of a page read as Markdown |
| `formulas` | Formulas that stand alone, not those inside a sentence |
| `code_blocks` | The parts that are code, and the fenced blocks of code in a page read as Markdown |
| `code_language` | The programming language of its code, where the blocks that could be [named](#the-language-of-code) have one language; a name can be wrong |
| `code_languages` | Every language of the blocks that could be named, with commas, in the order of the alphabet; both are absent where none could be named |
| `pictures_not_read` | The pictures and charts that came with no text |
| `page_empty_percent` | The share of the page that no element's box covers, from 0 to 100; margins and the space between parts are most of it |
| `page_pictures_percent` | The share of the page that the boxes of pictures and charts cover, from 0 to 100 |
| `script`, `scripts` | The main script, and every script with commas; absent under 20 letters |

The two shares are of the union of the boxes, so that boxes over one another count once. They are 0 only where there is nothing and 100 only where there is all. Of several pages each is the mean over the pages, a page with no element among them; of some elements it is that of the whole pages they are on, and absent with no element. In a page read as Markdown, its images count as pictures that were not read, and a `$$` formula as a formula; a chart there cannot be told from a picture. A fence in the middle of a part that was not read as Markdown is not looked for.

## The language of code

The language of each code block is told by rules of our own, from the words and signs that only one language has: Python, JavaScript, TypeScript, Java, C, C++, C#, Go, Rust, PHP, Ruby, SQL, HTML, CSS, Shell, JSON, YAML, R, Kotlin or Swift. A wrong name weighs more than none, so there is none where two would read the code alike (`x = x + 1`, a loop that C, C++ and Java share), for a language that is not on the list, and for pseudo-code, formulas, logs and tables. C that has nothing of C++ is called C, and JavaScript with no types JavaScript. The name after a fence, such as `python`, is not taken on trust. Code read from a picture may have lost its indents, which the rules do not need. Printed line numbers are looked past, and so are some slips of a reader: a `1` among letters for an `l`, a letter `O` among figures for a `0`, curly quotes. Other misread signs can cost it its name.

Where it is not sure it gives no name, and that is often so: a filter for one language misses code; `code_blocks` counts every block.

`language_of(text)` of `avikala.pipeline.code_language` gives the name of one piece of code, or `None`.

## A piece of a long table

Where a long table is cut into pieces of whole rows, each piece is to carry the figures of its rows, not of the whole table. Both functions take `rows`, for a table's element ID the numbers of the rows that count, from 1, as an entry's `row`:

```python
count_contents(result, [table], rows={table.id: range(17, 25)})
summarise_dates(result, found, [table], rows={table.id: range(17, 25)})
```

A cell over several rows counts with its first, and a caption or other text outside the rows with row 1, so that the rows of a table add up to it. `dates_open` is 1 for what stands in those rows, or concerns the whole table, such as a lost column. `tables` is 1 for each piece, and the shares are those of the page. The left-out list and `passed_over_rows` say in which rows of a table their values stand.

## Limits

- Rules, with no model. They find what is written in the forms above, and miss what is written otherwise.
- A misread digit gives a clean, wrong date, and `as_read` says nothing against it.
- The order of the dates can be taken from a date that another writer wrote, such as one in a quoted letter.
- A version or section number written like a date, with no word that says what it is, can be given as an `unsure` date.
- No amounts, names, invoice numbers or other labelled fields.

## What a document holds is a stranger's data

Each text is cut to 1,000 characters and holds no control or direction character. Nothing is opened, looked up or followed. The command prints counts to standard error, never a value. Show values as text, not as links or markup, and guard them against formulas before they go into a spreadsheet.

Exit status: 0 written, whether or not anything was found; 1 it could not be; 2 a wrong command line.
