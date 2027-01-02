# Contracts

The files both **targets** are held to. They are language-neutral, and none is generated from an implementation: the interface and the schema are written by hand.

- [`openapi.yaml`](openapi.yaml): the HTTP interface, as an OpenAPI 3.1 document. See [the HTTP contract](#the-http-contract).
- [`result.v1.schema.json`](result.v1.schema.json): the result of one **job**, as JSON Schema draft 2020-12.
- [`examples/valid/`](examples/valid/): results that satisfy version 1.
- [`examples/invalid/`](examples/invalid/): results that each break one rule. [`core/tests/test_result.py`](../core/tests/test_result.py) names the rule each one breaks.
- [`examples/http/`](examples/http/): the other bodies of the HTTP interface, one for each job state and each error code in use. `openapi.yaml` points at each as an example of the response it illustrates, and [`core/tests/test_openapi.py`](../core/tests/test_openapi.py) checks it against that response's schema.
- [`examples/documents/`](examples/documents/): small **documents** that the contract suite submits, some to be accepted and some to be refused, written by [`contract-suite/scripts/make_documents.py`](../contract-suite/scripts/make_documents.py).

`valid/` and `invalid/` hold results only.

Python code reads and writes a result with the types in [`avikala.result`](../core/src/avikala/result.py). Terms in **bold** are defined in [`GLOSSARY.md`](../GLOSSARY.md).

## The HTTP contract

[`openapi.yaml`](openapi.yaml) describes submitting a **document**, reading its job and reading its result: the job states and the transitions between them, the limits on a document, and every status and error code each operation can return. The result it returns is `result.v1.schema.json`, referenced by relative path, so a validator has to resolve that reference against this directory. The contract has no authentication, which is the job of each target's perimeter. A request for a path or a method this document does not describe is outside the contract, and so is its answer.

The document is written by hand and implementations are tested against it ([ADR 0006](../docs/adr/0006-contracts-are-written-first.md)). Its `info.version` is the version of the HTTP interface, which has [its own versioning policy](#the-http-interface).

- **One document.** A submission has exactly one part named `document`. More than one is 400 `multiple_documents`.
- **Part headers.** A target may answer 400 `missing_document` to a request with a part header that HTTP does not allow, such as one holding a control character (U+0000 to U+001F, other than the tab, or U+007F), which [RFC 9110](https://www.rfc-editor.org/rfc/rfc9110#section-5.6.4) does not let a sender put there, or with a part whose headers are more or longer than it accepts. It need not: the in-memory implementation accepts a control character. A sender can percent-encode such a character in a file name ([RFC 7578](https://www.rfc-editor.org/rfc/rfc7578#section-2), section 2).
- **Signature.** The type is judged by the first bytes of the document, at offset 0: `%PDF-`, the 8-byte PNG signature, or `FF D8 FF`. A PDF has no wider window.
- **Encrypted PDFs.** A PDF that needs a password to open is 422 `unreadable_document`. One encrypted with only an owner password, which restricts printing or copying, is accepted like any other PDF.
- **Pixels.** An image of more than 89,478,485 pixels, its width times its height, is 422 `unreadable_document`, however small it is as a file. A target may also answer it for an image within that limit that has a side too long to decode: a PNG more than 33,554,424 pixels wide, or a JPEG more than 65,500 pixels wide or high.
- **Pages.** A target may have a page limit, and then refuses a PDF with more pages as 422 `too_many_pages`. The value of the limit is the target's configuration; the contract does not fix it. Both this limit and the one on pixels are judged after the signature, where the check that the document can be opened stands in the order.
- **Location.** It is a URI reference resolved against the request's URL, so a target served under a path prefix includes the prefix in it, or sends a relative reference.
- **Size.** The 10 MiB limit is on the document. A target accepts a request body of at least 10 MiB + 64 KiB (10,551,296 bytes); above that it may answer 413 `document_too_large` before reading the fields.
- **Timestamps** are RFC 3339 date-times in UTC, ending in `Z`. In JSON Schema `format` is only an annotation unless the validator is told to check it, so a validator must enable format checking for `date-time`, as the contract suite does. In JSON Schema the `$` of a pattern means the very end of the string; a validator whose `$` also matches before a final newline, as Python's does, has to anchor it.

The contract suite, in [`contract-suite/`](../contract-suite/), checks a running target over HTTP: `just contract <base-url>`. It covers submitting a document and reading its job; [running the contract suite](../docs/contract.md) says how.

## The result

A result holds `schema_version`, the **document**'s `pages` (each with its `number`, counted from 1, its `width` and `height`, and their `unit`: `point`, 1/72 inch, for a PDF, or `pixel` for an image), the whole document's `markdown`, and its `elements`. `pages` holds every page of the document, numbered 1 to n, in order.

A page's `width` and `height`, and every bounding box on it, refer to the page as displayed, after PDF rotation and image orientation are applied.

Each **element** has:

- `id`, unique within the result;
- `type`, one of the [element types](#element-types);
- `layout_label`, optional: the layout model's own label for the **region**, when layout detection ran;
- `page`, the number of its page;
- `bounding_box`, `[x0, y0, x1, y1]` as fractions of the page, origin top left, so that a box does not depend on the resolution a page was rasterised at. An element from a **single-stage** recogniser that gives no box carries the whole page, `[0, 0, 1, 1]`;
- `reading_order`, its position in the reading order of the whole document, lower first. Positions are unique but need not be consecutive;
- `status`, `succeeded` or `failed`.

A succeeded element has `text`, which is empty when there is nothing to read, as in a figure with no lettering. A table also has `text_format`, `html` or `markdown`, and a formula has `text_format` `latex`. An `other` element may have a `text_format`, as when a single-stage recogniser returns a whole page as Markdown. No other type has one.

A formula's `text` is LaTeX without math delimiters: no `$$…$$`, `\[…\]` or `$…$`. The `text` of an element without a `text_format` is plain text with no markup: no heading markers, list markers or emphasis. Markup lives in the document-level `markdown`, in tables, in formulas, and in `other` elements that declare a `text_format`.

A succeeded element has `confidence`, in [0, 1], only when the **recogniser** provides it; an absent confidence means unknown, not low.

A failed element has an `error` with a `message`, and no `text`, `text_format` or `confidence`, so a failure cannot pass for empty content.

A field that does not apply is absent. The schema accepts no nulls.

Some rules are beyond JSON Schema. The semantic check, which the Python types run when they parse a result, requires that pages are numbered 1 to n in order, that element IDs and reading-order positions are unique, that every element is on a page of the document, and that `x0 < x1` and `y0 < y1`.

### Findings and checks

Since 1.1.0 a result may hold two more lists, beside the elements ([why](../docs/adr/0015-a-doubt-is-a-finding-not-a-failed-element.md)). Both are about the document as read, and both are absent where they would be empty.

A **finding** in `findings` is what a check says of one place:

- `check` and `rule`, required: the check, and which of its rules. Open words of `a-z`, `0-9`, `_` and `-`. **A consumer that does not know a `check` or a `rule` shows the finding's `reason`.**
- `kind`, required: `doubtful`, `does_not_add_up` or `could_not_be_judged`. An open list, as the element types are: **a consumer that does not know a kind reads it as `doubtful`** and shows the reason. The last claims nothing: the check looked at the place and could not judge it.
- `page`: the page's number. **Absent for a finding about the whole document**, which then names no element and no place in one. Such findings are listed first.
- `element`: the ID of an element on that page; absent for a finding about a page or about the whole document. With a `page` and no `element`, a finding is about that page.
- `table`: which table of an element that holds several, from 1.
- `rows` and `columns`: of that table's grid, after its spans are laid out, from 1.
- `missing_after`: for a lost column, the column it stood after, 0 for before the first. Absent where that is not known; `columns` never names a neighbour in its place.
- `found` and `expected`: as they stand, or would stand, in the document.
- `reason`, required: in words. It may be worded anew at any time, so it is no part of a finding's identity.

`table`, `rows`, `columns` and `missing_after` are places inside an element, so a finding that has one has `element`, and one that has `element` has `page`.

A part that was not read is **no finding**: it is a `failed` element, which says so by its `status` and `error`, and a second place could only disagree. A finding changes no element, no status of a job and no exit code of a parse; `avikala check`, which checks a finished result, lists its doubts beside its own findings and counts them for its exit code.

`checks` lists the checks that ran, or were to, each with its `id`, which is the `check` of its findings, and its `state`, one of a closed list:

- `done`: the check looked at everything in the result that it is for. A place it looked at and could not judge is **named in a finding** of the kind `could_not_be_judged`.
- `incomplete`, with `why`: it ran, but did not look at all of it, or does not list all it found. A check that stops at a bound on its findings is one, and lists what it had; `why` is the only account of what was left out.
- `could_not_run`, with `why`: it looked at nothing, and has no finding.

A part that failed was not read: it is a `failed` element, and no check looks at it. **So no finding beside a check that is `done` means that it found nothing; a result with neither list says nothing either way.** No finding is ever proof that a part is right.

**Bounds**, which the schema holds, and a producer cuts or counts rather than pass: at most 5,000 findings and 100 checks; `check`, `rule` and `id` at most 40 characters; `reason`, `why`, `found` and `expected` at most 1,000; `rows` and `columns` at most 1,000 numbers each. To tighten one later is a new major version.

The checks there are now:

- `lost_column`: whether [a table may have lost a column](../docs/pipeline.md#a-table-that-may-have-lost-a-column) in reading. None of its findings has `columns` or `missing_after`, as it cannot tell which column is missing. It is about every element that is or holds a table and was read, and `done` means that each of those was looked at or has a finding that says why not:

  | `rule` | `kind` | |
  |---|---|---|
  | `one_column_more` | `doubtful` | The table's picture shows one column more than its text has. |
  | `sideways`, `grainy`, `little_writing` | `could_not_be_judged` | The picture lies on its side, is too grainy, or has too little writing to go by. |
  | `small_table` | `could_not_be_judged` | It was read with fewer than three rows or two columns. |
  | `no_grid` | `could_not_be_judged` | It was not read as rows and columns. |
  | `no_picture` | `could_not_be_judged` | The part was not found as a table, such as a table of contents or the text of a page read as a picture. |
  | `further_table` | `could_not_be_judged` | The element holds more than one table. A picture would show them together, so none of them is compared with it, whatever its picture shows. |

  It is `incomplete` where nothing was read of a page, and past 1,000 findings. It `could_not_run` where nothing at all was read, and where each page is read whole (a single-stage recogniser).

- `language_script`: whether what was read is in a script of [the language that was named](../docs/pipeline.md#naming-the-language-of-a-document) for the document. It runs, and is listed in `checks`, only where a language was named. Its findings are all `doubtful`:

  | `rule` | |
  |---|---|
  | `other_script` | The element is mostly in a script that is neither the language's nor Latin. |
  | `latin_only` | Nearly all of a document of a language not written in Latin letters is in Latin letters. The finding is about the whole document: it names no page and no element. |

  `done` means that every part that was read with 20 letters or more was looked at. A shorter part is not judged, and no finding says so; nor are formulas and pictures looked at, and a part with no more than half of its letters in such a script has no finding. It is `incomplete` past 1,000 findings.

- `unsure_reading`: whether [the recogniser was unsure of what it wrote](../docs/pipeline.md#a-reading-the-recogniser-was-unsure-of). It runs, and is listed in `checks`, with the default recogniser. Its rules are `unsure_part`, of an element, `several_unsure`, of a page with more such parts than are marked one by one, whose `reason` counts them, and `mostly_unsure`, of a page or the whole document; its findings are all `doubtful`.

## Versioning

`schema_version` is a semantic version, `MAJOR.MINOR.PATCH`. Each major version has its own file, `result.v<MAJOR>.schema.json`. Producers write the schema file's version as `MAJOR.MINOR.0`, and consumers accept any patch.

- A patch changes only descriptions and documentation, never what a result may hold.
- A **new element type**, a **new kind of finding** or a **new optional field** is a minor version. It is made in the same file, and the new version is added to the `schema_version` list there, so earlier results stay valid.
- **Any other change to what a result may hold** is a new major version in a new file: removing or renaming something, requiring what was optional, changing what a value means, or adding a value to a closed list (`status`, `unit`, `text_format`, the `state` of a check). Old files stay.

Version 1.1.0 added `findings` and `checks`. A result of 1.0.0 is valid under this schema as it is.

**Producers are strict.** The schema of a version closes the lists of element types and of kinds of finding with an `enum` and sets `additionalProperties: false` on every object, so a producer cannot send what its version does not define.

**Consumers are lenient.** A consumer reads an element type it does not know as `other`, a kind of finding it does not know as `doubtful`, and ignores a field it does not know, so that a newer minor version does not break it. The Python types do both, for any version 1. The schema file is the producer's rule: validating a newer result against an older copy of it rejects the new parts. **So a reader that validates against its own copy of the 1.0.0 schema refuses every 1.1.0 result**, with or without findings, for its `schema_version`: it takes the new schema, or it reads by the consumer's rule.

### The HTTP interface

The `info.version` of [`openapi.yaml`](openapi.yaml) is a semantic version too, and its major version is the `/v1` path prefix.

- **Additive**, raising the minor version: a new optional response member, a new optional request field or header, a new operation, and a new error `code`. A client treats a `code` it does not know by its HTTP status, and ignores a member it does not know.
- **Breaking**, needing a new `/vN` prefix: removing or renaming anything, a new job `status`, or a new major version of the result (`result.v2`).
- A new minor version of `result.v1` raises the minor `info.version`, as 1.3.0 did with `result.v1` 1.1.0.
- **A new limit** on documents or on the number and length of a part's headers, or **a new permission to refuse a request that is not well formed**, raises the minor `info.version`, as 1.1.0 did with its limits on pixels and pages, and 1.2.0 with part headers that HTTP does not allow or that pass the target's limits on them.

## Element types

The list is kept small: a type earns its place when a consumer would treat the content differently, whether to build an outline, to render markup, or to set page furniture aside before indexing. Everything else is `other`, and `layout_label` keeps the finer label where there is one.

| Type | What it holds |
| --- | --- |
| `title` | The title of the document. |
| `section_heading` | The heading of a section or subsection. |
| `paragraph` | Running text. |
| `list_item` | One item of a bulleted or numbered list. |
| `table` | A table, as HTML or Markdown. |
| `formula` | A displayed formula, as LaTeX. |
| `figure` | A picture, chart or diagram; its text is whatever can be read in it. |
| `caption` | The caption of a table or figure. |
| `page_header` | A running header at the top of a page. |
| `page_footer` | A running footer at the bottom of a page. |
| `page_number` | A printed page number. |
| `footnote` | A footnote. |
| `code` | Source code or other preformatted text, where line breaks and spaces matter. |
| `other` | Anything else, and a whole page read by a single-stage recogniser that does not say what it found. It may say its `text_format`. |
