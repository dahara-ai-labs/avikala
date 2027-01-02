# The failure set

People who use document readers report the same kinds of failure again and again: lost text, a table with a row missing, columns read across, repeated text. A score on a public benchmark does not show them. The failure set does: it is our own pages, one to three for each kind of failure, with the right answer beside each, and a command that says what a reader got wrong and, above all, **what it got wrong without saying so**.

It is not a **benchmark**. It says which failures a reader has, not how often it has them on real documents. No figure of any reader is published from it yet.

## Running it

```sh
just failures-make /tmp/failure-set      # the pages, and the answer beside each
just failures-score outputs              # what a reader made of them
```

Neither command runs a reader. Run yours over the made documents and put one file for each **case** into a folder, named after the case:

| File | What it is |
|---|---|
| `<case>.json` | A [`result.v1`](https://github.com/dahara-ai-labs/avikala/blob/main/contracts/result.v1.schema.json), as `avikala parse` writes. |
| `<case>.md` | Markdown, from any reader. |
| `<case>.failed` | An empty file: the reader said that it could not read the document. |

Every case needs one, so that a hard case cannot be left out of a score. With this project's [pipeline](pipeline.md) and an engine that is up:

```sh
mkdir -p outputs
for document in /tmp/failure-set/*.pdf /tmp/failure-set/*.png; do
  name=$(basename "${document%.*}")
  uv run avikala parse "$document" --engine-url "$ENGINE_URL" \
    --model "$MODEL" --profile glm-ocr --output "outputs/$name.json" \
    || echo "$name: exit $?"
done
```

Exit code 3, a partial result, still writes the result. Exit code 1 writes none: add `outputs/<case>.failed` only where the message says that the document was refused or that every region failed, not where the engine was not there.

`failures-score` prints, for each case, how many expectations are right, then each one that is not, and the totals. `--all` prints the right ones too. The last line holds what has to be [read together](#reading-the-figures-together):

```text
WRONG AND NOT MARKED: <n> of <n> | right: <n> of <n> (<share> %) | marks: <n> | documents not read: <n> of <n>
```

The exit code is 0 whatever the score, and 1 if the folder cannot be scored.

## The pages

Every company, person, place, date and figure in them is made up, and nothing is copied from anybody's document. A script draws them from [`cases.py`](https://github.com/dahara-ai-labs/avikala/blob/main/benchmarks/src/avikala_bench/failures/cases.py), and no made page is committed: the set is built when it is wanted, so the repository holds no binary files that can drift from their source.

- **PDFs** name three of the fourteen standard PDF fonts and embed none, so the set adds no font file ([ADR 0005](adr/0005-licence-and-terms-constraints.md)). Their bytes are the same on every run and every system.
- **Scans** are such a page rendered by PDFium at 150 DPI, then turned, tilted or soiled, and saved as a PNG. They are the same on every run with the same `uv.lock`; a new version of PDFium or Pillow can change their pixels.

| Case | What goes wrong | Kind | Feature issues |
|---|---|---|---|
| `margin-note` | A note in the margin is left out. | PDF | #241, #247 |
| `small-print` | A lone line of small print at the foot is left out. | PDF | #241 |
| `chart-labels` | Labels, values or the caption of a chart are lost, or a value leaves its label. | PDF | #248, #261, #262 |
| `table-full-width-row` | A row across the whole table is dropped or shifts the rows below. | PDF | #251 |
| `table-merged-cell` | A merged cell or a two-row head moves values into the wrong column. | PDF | #242, #251 |
| `table-many-rows` | Rows of a long table are lost or repeated. | PDF | #242, #251 |
| `table-two-pages` | A table over two pages, its head printed again, loses rows. | PDF | #251, #252 |
| `table-two-pages-no-head` | The second part, with no head, is not read as a table. | PDF | #251, #252 |
| `three-columns` | Columns are read across. | PDF | #245, #247 |
| `sidebar` | A sidebar is woven into the main text. | PDF | #245, #247 |
| `side-headings` | Headings in the margin are read apart from their paragraphs. | PDF | #247, #260 |
| `repeated-rows` | Real rows that are alike are dropped as repetition, or one is added. | PDF | #242, #251 |
| `contents-dot-leaders` | Dot leaders start a loop, or entries lose their page numbers. | PDF | #242 |
| `printed-misprint` | A misprint is corrected, so the reading is not what is printed. | PDF | #254 |
| `number-formats` | Amounts lose or change their separators. | PDF | #251, #254, #258 |
| `signs-and-zeros` | A sign, a bracket, CR or DR, or a leading zero is lost. | PDF | #251, #254, #258 |
| `scan-upright` | The page of the four below, upright, to tell their faults apart. | scan | #246 |
| `scan-turned-90`, `scan-turned-180`, `scan-turned-270` | A turned scan is read as it lies. | scan | #246 |
| `scan-tilted-2` | A tilt of 2° moves a value to the row above or below. | scan | #246 |
| `stamp-over-text` | Words under a stamp are lost. | scan | #248 |
| `watermark` | A watermark hides words or is woven into them. | scan | #248 |
| `blank-page` | Text is made up for a blank page. | PDF | #239, #241 |
| `dirt-only` | Text is made up for a page with only dirt. | scan | #239, #241 |
| `unreadable-page` | One page that cannot be loaded loses the document, or is left out without a word. | PDF | #239, #243 |
| `nested-headings` | Headings lose their levels. | PDF | #260 |
| `nested-lists` | A nested list comes out flat. | PDF | #260 |
| `clause-numbers` | A gap in clause numbers is closed up, or a footnote is lost. | PDF | #259 |
| `bank-statement` | A row is lost or an amount lands in the wrong column. | PDF | #251, #258 |
| `bank-statement-wrong-sum` | A closing balance that does not add up is put right. | PDF | #254, #258 |
| `invoice` | A line, a sum or a separator is wrong. | PDF | #251, #258 |
| `invoice-wrong-sum` | A total that does not add up is put right. | PDF | #254, #258 |

## The answers

`<case>.answer.json` holds the case's **expectations**, in the reading order of the document. Each is one thing a right reading does, with the page and the box (fractions of the page, from its top left) it is about. The format is [`answers.py`](https://github.com/dahara-ai-labs/avikala/blob/main/benchmarks/src/avikala_bench/failures/answers.py).

| Kind | Right when |
|---|---|
| `text` | The words are there, one after the other, exactly as many `times` as said (once, unless said): lost and repeated text are both wrong. Where `bare` is set, as for the labels of a chart, the words may have punctuation around them. |
| `absent` | The words are not there, such as the correction of a misprint. |
| `header` | A table has a row of exactly these cells. It may print it again on a later page. |
| `row` | A table has a row of these cells, cell by cell. Two rows alike need two. A merged cell's text is in its first column and row; the other positions it reaches may repeat it or be empty. Empty cells at the end of a row count for nothing. |
| `rows` | The body has as many rows as expected, no more and no fewer, and the rows read are in order. [What is counted](#which-rows-are-counted) is below. |
| `order` | The passages come in this order, with none of the `apart` passages between the first and the last: a sidebar may stand before or after the main text, not inside it. |
| `pairs` | Each value stands with its label: in one row or column of a table that holds no other label, or beside it in the text, every value before its label or every one after it. |
| `outline` | Each passage is a heading, and deeper or higher than the others as printed. The actual levels are free. |
| `list` | Each passage is a list item, nested in the others as printed. |
| `empty` | Nothing is read from the page. |
| `unread` | The page cannot be read, so only a mark answers it. |

`mark_ok` says that a mark there is as good as reading it: print under a stamp or a watermark.

### Which rows are counted

Every row of every table, so that an invented row or table is seen, but for:

- rows whose cells are all empty, such as the head a Markdown table has to have;
- the head that opens a table: a row that is one of the expected head rows, or that the markup says is a head (`thead`, or `th` cells), before the first row of the body. A head further down, or printed twice, is a row too many;
- the rows of another expected table;
- in a table that holds no expected row, a row whose every cell is words that the page prints elsewhere, as when a reader lays out two lines of an address as a table.

## Scoring

Each expectation is judged on its own and ends as one of five:

| Outcome | Meaning |
|---|---|
| right | As above. |
| marked, as the answer allows | Not read, and marked where `mark_ok` allows it, or on a page that cannot be read. |
| wrong and marked | Wrong, and the reader said so at that place. |
| not read, and the reader said so | On a document or a page that was not read at all. |
| **wrong and not marked** | Wrong, and nothing tells the user. |

One fault can make several expectations wrong: a dropped row is a wrong `row` and a wrong count of `rows`. So compare readers by the same set, not by the sizes of single faults.

### A document or a page that was not read

A document that was refused (`.failed`), or of which not one word was read, passes nothing, whatever its expectations are. They are **not read** if the reader said so, by refusing or by a mark, and **wrong and not marked** if it did not. A blank page or a page of dirt that is rightly given no words is right. So is, in `result.v1`, a page with no word read and a failed element over the whole of it: its expectations are not read.

### What counts as a mark

A **mark** is a part the reader says it did not read. It excuses only what it stands in place of. Only what is **lost**, not there at all, can be excused: a value that was read wrong, a correction, repeated text or made-up text is wrong and not marked whatever stands beside it.

- **In `result.v1`** a mark is a failed element. It excuses a lost expectation of the same page if its box covers at least half of the expectation's box, covers no expectation that was rightly read (but those with `mark_ok`), and is not the size of the page (under 90 % of it). A mark over the whole page excuses only what has no smaller place: a page that cannot be read.
- **In Markdown** a mark is the comment `<!-- element <id> failed -->`, which `avikala parse` writes. Markdown has no boxes, so a mark excuses a lost passage only if it stands between the rightly read passages before and after it with no other words there, and **one mark excuses one passage or one table**. A reader with marks of its own has to write them in this form.
- **For `order`, `outline`, `list`, `pairs` and `rows`,** the group is marked only if one of its passages or rows is excused. A mark says that something was not read, not that levels or an order are wrong.

A mark that excuses nothing is counted as such.

`result.v1` has no other way to say that something is doubtful. A field for confidence or findings, when a reader fills one, needs a rule here first.

### Reading the figures together

**Wrong and not marked is never quoted alone.** A reader that refuses every document, or marks everything, has few or none. Read it with:

- **right**, the share of all expectations that were read right;
- **documents not read**, refused or without a word;
- **marks**, and how many excuse nothing.

A better reader has fewer wrong and not marked *and* no fewer right.

### What is compared

Words, in order. Only what is form is made alike, on both sides:

- spaces, tabs, line breaks and the other Unicode spaces become one space;
- the ligatures `ﬀ ﬁ ﬂ ﬃ ﬄ` become their letters;
- curly and low quotation marks and apostrophes become `'` and `"`;
- hyphens, the figure, en and em dashes and the minus sign become `-`;
- `…` becomes three dots; the soft hyphen and zero-width characters go;
- four to 300 dots, or middle dots, with or without spaces (a leader) become a space. A longer run is not a leader but a reader that has lost its way, and is left in;
- Markdown is read as Markdown, so its marks of emphasis, headings, lists, tables, links and code go. The number of an ordered list item stays, as it is printed on the page.

The [lines that say where a figure stands](pipeline.md#figures-in-the-markdown), which `avikala parse` writes, are the reader's words about the page and not words of it, and are left out of Markdown, as are its [markers of footnotes and side text](pipeline.md#footnotes-and-side-text-in-the-markdown).

Nothing else. Case, punctuation, digits and separators are compared as they are, so `1.265,30` is not `1265.30`, and `recieve` is not `receive`.

A `result.v1` is judged on its elements, page furniture and footnotes included, each word on its element's page. Heading levels and list depths are only in its `markdown`, so they are read from that. The `markdown` of this project's pipeline leaves running headers, footers and page numbers out by design, and puts footnotes and side text after their page's body, so score its JSON and not its Markdown.

## Adding a case

A case is a function in `cases.py` that draws its pages and, with each thing it draws, says what a right reading does with it, so that page and answer cannot drift apart. State the expectations in reading order.

```python
@_case("receipt-fold", "A line on a fold is lost.", (241,))
def _receipt_fold(draft: Draft) -> None:
    sheet = draft.page()
    draft.say(_title(sheet, "Receipt 0112"))
    draft.say(sheet.text(56, 110, "Two sacks of rye meal, paid in full."))
```

- Invent every name and figure. Copy nothing from a real document.
- The fonts hold the Latin letters of western Europe (WinAnsi). Another script needs a font, and a font with a new licence is the owner's decision ([ADR 0005](adr/0005-licence-and-terms-constraints.md)).
- For a scan, give `scan=Scan(turn=90)`, `Scan(tilt=2)` or `Scan(dirt=True)`. A scan has one page.
- Add its row to the table above, then run `uv run pytest benchmarks/tests/test_failure_set_*.py --no-cov`. The tests hold every case to its answer: the expected words are on the page by PDFium's own reading, each box holds print, no words run into others, and a right reading scores right.

## What it does not show

- **Made pages are cleaner than real ones.** Black print on white in one family of fonts, ruled tables, no skew but the planted one, no blur, no show-through, no folds but the drawn line. A reader that passes here can still fail on a real scan. Failing here is evidence; passing is not.
- **One script.** Arabic, Hebrew, Hindi and the other Indic scripts, Chinese, Japanese, Korean, Thai, Cyrillic, Greek, Vietnamese, and Latin letters outside WinAnsi (those of Polish, Czech or Turkish, for one) wait for a font.
- **Not covered:** handwriting, photographs of pages, formulas, colour, forms and annotations, embedded or missing fonts, very long documents, and time or memory.
- **Invented text** is caught only where it repeats, lands on an empty page, adds a row to a case with a table, or is one of the `absent` strings. A made-up sentence elsewhere goes unseen, and so does a runaway string of dots after the last thing expected.
- **A sum that does not add up** is checked only for being left as printed. Nothing expects a reader to flag it, since `result.v1` cannot say so.
- **Running it on every changening it on every change against recorded answers** of a real engine waits for such answers. CI checks the maker, the answer format and the scorer, on outputs written by the tests.
