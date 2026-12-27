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
| `<case>.json` | A [`result.v1`](https://github.com/daharalabs/slm-ocr-pipeline/blob/main/contracts/result.v1.schema.json), as `slm-ocr parse` writes. |
| `<case>.md` | Markdown, from any reader. |
| `<case>.failed` | An empty file: the reader said that it could not read the document. |

Every case needs one, so that a hard case cannot be left out of a score. With this project's [pipeline](pipeline.md) and an engine that is up:

```sh
mkdir -p outputs
for document in /tmp/failure-set/*.pdf /tmp/failure-set/*.png; do
  name=$(basename "${document%.*}")
  uv run slm-ocr parse "$document" --engine-url "$ENGINE_URL" \
    --model "$MODEL" --profile glm-ocr --output "outputs/$name.json" \
    || echo "$name: exit $?"
done
```

Exit code 3, a partial result, still writes the result. Exit code 1 writes none: add `outputs/<case>.failed` only where the message says that the document was refused or that every region failed, not where the engine was not there.

`failures-score` prints, for each case, how many expectations are right, then each one that is not, and the totals. `--all` prints the right ones too. The last line is the headline:

```text
WRONG AND NOT MARKED: <number> of <number> expectations, in <number> of <number> cases
```

The exit code is 0 whatever the score, and 1 if the folder cannot be scored.

## The pages

Every company, person, place, date and figure in them is made up, and nothing is copied from anybody's document. A script draws them from [`cases.py`](https://github.com/daharalabs/slm-ocr-pipeline/blob/main/benchmarks/src/slm_ocr_bench/failures/cases.py), and no made page is committed: the set is built when it is wanted, so the repository holds no binary files that can drift from their source.

- **PDFs** name three of the fourteen standard PDF fonts and embed none, so the set adds no font file ([ADR 0005](adr/0005-licence-and-terms-constraints.md)). Their bytes are the same on every run and every system.
- **Scans** are such a page rendered by PDFium at 150 DPI, then turned, tilted or soiled, and saved as a PNG. They are the same on every run with the same `uv.lock`; a new version of PDFium or Pillow can change their pixels.

| Case | What goes wrong | Kind | Feature issues |
|---|---|---|---|
| `margin-note` | A note in the margin is left out. | PDF | #241, #247 |
| `small-print` | A lone line of small print at the foot is left out. | PDF | #241 |
| `chart-labels` | Labels, printed values and the caption of a chart are left out. | PDF | #248, #261, #262 |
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
| `dirt-only` | Text is made up, or a region marked, for a page with only dirt. | scan | #239, #241 |
| `unreadable-page` | One page that cannot be loaded loses the document, or is left out without a word. | PDF | #239, #243 |
| `nested-headings` | Headings lose their levels. | PDF | #260 |
| `nested-lists` | A nested list comes out flat. | PDF | #260 |
| `clause-numbers` | A gap in clause numbers is closed up, or a footnote is lost. | PDF | #259 |
| `bank-statement` | A row is lost or an amount lands in the wrong column. | PDF | #251, #258 |
| `bank-statement-wrong-sum` | A closing balance that does not add up is put right. | PDF | #254, #258 |
| `invoice` | A line, a sum or a separator is wrong. | PDF | #251, #258 |
| `invoice-wrong-sum` | A total that does not add up is put right. | PDF | #254, #258 |

## The answers

`<case>.answer.json` holds the case's **expectations**, in the reading order of the document. Each is one thing a right reading does, with the page and the box (fractions of the page, from its top left) it is about. The format is [`answers.py`](https://github.com/daharalabs/slm-ocr-pipeline/blob/main/benchmarks/src/slm_ocr_bench/failures/answers.py).

| Kind | Right when |
|---|---|
| `text` | The words are there, one after the other, exactly as many `times` as said (once, unless said): lost and repeated text are both wrong. |
| `absent` | The words are not there, such as the correction of a misprint. |
| `header` | A table has a row of exactly these cells. It may print it again on a later page. |
| `row` | A table has a row of these cells, cell by cell. Two rows alike need two. A merged cell's text is in its first column and row; the other positions it reaches may repeat it or be empty. |
| `rows` | The tables that hold the body rows have as many rows as expected, no more and no fewer, and the rows read are in order. One table or one for each page are both right. |
| `order` | The passages come in this order. |
| `outline` | Each passage is a heading, and deeper or higher than the others as printed. The actual levels are free. |
| `list` | Each passage is a list item, nested in the others as printed. |
| `empty` | Nothing is read from the page. |
| `unread` | The page cannot be read, so only a mark answers it. |

`mark_ok` says that a mark there is as good as reading it: print under a stamp or a watermark, and a page that cannot be loaded.

## Scoring

Each expectation is judged on its own and ends as one of four:

| Outcome | Meaning |
|---|---|
| right | As above. |
| marked, as the answer allows | Not read, and marked where `mark_ok` allows it. |
| wrong and marked | Wrong, and the reader said so at that place. |
| **wrong and not marked** | Wrong, and nothing tells the user. |

One fault can make several expectations wrong: a dropped row is a wrong `row` and a wrong count of `rows`. So compare readers by the same set, not by the sizes of single faults.

### What counts as a mark

A **mark** is a part the reader says it did not read.

- **In `result.v1`** it is a failed element. It counts for an expectation on the same page if its box covers at least half of the expectation's box. For `empty` and `unread`, any failed element of the page counts.
- **In Markdown** it is the comment `<!-- element <id> failed -->`, which `slm-ocr parse` writes. Markdown has no boxes, so the mark counts if it stands between the nearest rightly read passages before and after the expectation. This is more lenient than the box rule: compare readers on the same kind of output. A reader with marks of its own has to write them in this form.
- **For `order`, `outline`, `list` and `rows`,** the group is marked only if one of its passages or rows is itself wrong and marked. A mark says that something was not read, not that levels or an order are wrong.
- **A document the reader refused** (`.failed`) is wrong and marked throughout.

A mark that explains nothing wrong is counted apart, as **marks that explain nothing wrong**, so that marking everything does not pass for reading well.

`result.v1` has no other way to say that something is doubtful. A field for confidence or findings, when a reader fills one, needs a rule here first.

### What is compared

Words, in order. Only what is form is made alike, on both sides:

- spaces, tabs, line breaks and the other Unicode spaces become one space;
- the ligatures `ﬀ ﬁ ﬂ ﬃ ﬄ` become their letters;
- curly and low quotation marks and apostrophes become `'` and `"`;
- hyphens, the figure, en and em dashes and the minus sign become `-`;
- `…` becomes three dots; the soft hyphen and zero-width characters go;
- four or more dots, or middle dots, with or without spaces (a leader) become a space;
- Markdown is read as Markdown, so its marks of emphasis, headings, lists, tables, links and code go. The number of an ordered list item stays, as it is printed on the page.

Nothing else. Case, punctuation, digits and separators are compared as they are, so `1.265,30` is not `1265.30`, and `recieve` is not `receive`.

A `result.v1` is judged on its elements, page furniture and footnotes included, each word on its element's page. Heading levels and list depths are only in its `markdown`, so they are read from that. The `markdown` of this project's pipeline leaves page furniture and footnotes out by design, so score its JSON and not its Markdown.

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
- **Invented text** is caught only where it repeats, lands on an empty page, or is one of the `absent` strings. A made-up sentence elsewhere goes unseen.
- **A sum that does not add up** is checked only for being left as printed. Nothing expects a reader to flag it, since `result.v1` cannot say so.
- **Running it on every change against recorded answers** of a real engine waits for such answers. CI checks the maker, the answer format and the scorer, on outputs written by the tests.
