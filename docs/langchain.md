# The LangChain loader

`langchain-avikala` is a [LangChain](https://github.com/langchain-ai/langchain) document loader. It reads PDF, PNG and JPEG documents with Avikala and gives them as LangChain `Document`s that carry what on them is known not to have been read or is in doubt, and, in page and element mode, the page they are from. Here such a `Document` is a **piece**, and a **document** is the file that is read.

It is in [`clients/langchain/`](https://github.com/dahara-ai-labs/avikala/tree/main/clients/langchain/) (`langchain_avikala`) and was built in [milestone 16](https://github.com/dahara-ai-labs/avikala/blob/main/plans/milestone-16-langchain.md). It is early software, before version 1.0. Terms in **bold** are defined in [`GLOSSARY.md`](https://github.com/dahara-ai-labs/avikala/blob/main/GLOSSARY.md).

It reads in one of two ways:

- **On this computer** (the local mode), with the local **engine** that [`avikala setup`](pipeline.md#what-setup-fetches) installs. For a Mac with an Apple chip. The loader sends nothing.
- **Through a server** that you run, a **target**. For Linux and Windows, and for a Mac too.

The package installs on a Mac with an Apple chip and macOS 14 or later, on Linux on x86_64 or arm64 with glibc 2.28 or later, and on Windows, where it reads through a server only: reading on Windows itself is not there yet. **It does not install on an Intel Mac, on a Mac before macOS 14, or on Linux with musl such as Alpine**, as [ONNX Runtime has no build for them](pipeline.md#where-it-runs), so a server does not help there.

## Try it

It needs Python 3.12 and, for this first way, a Mac with an Apple chip, macOS 14 or later and 8 GB of memory or more ([which machines](pipeline.md#where-it-runs)). On Linux and Windows, [read through a server](#read-through-a-server).

With [uv](https://docs.astral.sh/uv/getting-started/installation/), in a new project:

```sh
uv init --python 3.12 ask-a-document
cd ask-a-document
uv add langchain-avikala
uv run avikala setup
```

In an environment of your own that has Python 3.12, `pip install langchain-avikala` does the same, and the command is then `avikala setup`.

`avikala setup` lists what it will download, 1.97 GB, asks, and downloads it. Put a document into the folder as `report.pdf`, and save this as `read.py`:

```python
from langchain_avikala import AvikalaLoader

for piece in AvikalaLoader("report.pdf").load():
    print(piece.metadata["page"], piece.page_content)
```

`uv run python read.py` prints the document page by page. A load starts the engine and ends it when it is done, so each run of the program starts it anew.

### Ask a question about a document

[`ask_a_pdf.py`](https://github.com/dahara-ai-labs/avikala/blob/main/clients/langchain/examples/ask_a_pdf.py) is a short program to copy. It finds the pages that share words with your question, shows them with their numbers, and what is marked there as not read or in doubt. It needs no embedding model, no key and no account:

```sh
curl -O https://raw.githubusercontent.com/dahara-ai-labs/avikala/main/clients/langchain/examples/ask_a_pdf.py
uv run python ask_a_pdf.py report.pdf "How much notice ends the agreement?"
```

Sharing a word is all it looks for: a page that answers in other words is not found. An application of your own would put the pieces into a vector store with an embedding model of your choice, [as below](#store-the-pieces-without-doubles).

With `--ollama MODEL`, a model that [Ollama](https://ollama.com/) runs on this computer words an answer from those pages. That needs `uv add langchain-ollama`, which is no dependency of the loader. The page numbers under the answer come from the pieces' metadata, never from the model's words; whether the answer is right is for you to check on those pages.

## The loader

`AvikalaLoader(sources, mode="page", server=None, auth=None, on_error="raise", timeout=None, dates=False, date_order=None, personal=(), on_details=None)`

| Argument | What it is |
| --- | --- |
| `sources` | A path, a LangChain `Blob`, or several of them. A `Blob` with bytes that are in no file names its source in `metadata["source"]`. The loader downloads nothing: an address is refused. So is one source given twice. |
| `mode` | What a piece is: `"document"`, `"page"` (the default) or `"element"`. |
| `server`, `auth` | [Read through a server](#read-through-a-server). Without `server`, the documents are read on this computer. |
| `on_error` | `"raise"` (the default) or `"mark"`: [a document that cannot be read](#a-document-that-cannot-be-read). |
| `timeout` | The most seconds one document may take. On this computer it is counted once the engine is ready, and there is none by default. With a server it is 900 by default. |
| `dates` | `True` gives each piece [keys on the dates](#filter-by-date) that it and its document state. Off by default, as a date can be somebody's birth date. |
| `date_order` | `"dmy"` (day first) or `"mdy"`: how to read a date such as 03/04/2026, for `dates` and for `on_details`. Without it, another date of the document may show the order, and else [both readings are given](details.md#dates). |
| `on_details`, `personal` | A function that gets [the list of what each document states](#the-details-of-each-document), and the personal values that the list is to hold. |

It has LangChain's `load`, `lazy_load`, `aload` and `alazy_load`. Documents are read one at a time, in the order given, and each is read whole before its first piece is given.

The `AVIKALA_*` settings of the `avikala` command, such as `AVIKALA_ENGINE_URL` or `AVIKALA_PROFILE`, do not apply to the loader, so that no setting sends a document away. `AVIKALA_MODELS_DIR`, the folder of the layout model, does.

### The modes

| `mode` | One piece for | Its text |
| --- | --- | --- |
| `"document"` | each document | The result's Markdown. |
| `"page"` | each page | The page's Markdown. |
| `"element"` | each **element**: a paragraph, heading, table, figure and so on | The element's Markdown. An element that the Markdown of a page leaves out, such as a page number, is written as a paragraph would be, and its `type` lets you leave it out. A page with no element, or with a finding about the page itself, has one more piece, of type `page`. |

No piece is empty: a page with nothing in its Markdown says so in brackets. The text is written by the pipeline's own function, so it is [safe in the same ways](pipeline.md#what-the-markdown-is-safe-against) as the Markdown of `avikala parse`.

### The metadata

The metadata is flat: text, whole numbers and decimals, never `None`, a list or a dict, so that a vector store takes all of it. A key that does not apply is absent. Pages count from 1, and the box of an element is in fractions of the page as displayed, from its top left corner.

| Key | In | What it is |
| --- | --- | --- |
| `source` | every piece | The path as you gave it, never made absolute, or the `Blob`'s source. An absolute path can hold your user name, and goes into a prompt wherever the metadata does. |
| `document_sha256` | every piece | Of the document's bytes. |
| `mode` | every piece | `document`, `page` or `element`. |
| `schema_version` | every piece | Of the result. |
| `pages` | every piece | How many pages the document has. |
| `status` | every piece | `succeeded`; `partial` if an element in the piece failed; `failed` for a document that was not read. |
| `failed_elements`, `elements_without_text` | every piece | How many in this piece. The second counts such things as pictures that were not read. |
| `findings`, `not_judged` | every piece | How many doubts the checks have about this piece, its page and the whole document, and how many things about them they could not judge. |
| `checks` | every piece | `done`, `incomplete`, `could_not_run`, or `unknown`: [the least that can be said of all the checks](#what-was-not-read-and-what-is-in-doubt). |
| `checks_named` | where the result names any | The checks, with a comma between, such as `lost_column`. |
| `remarks` | where there is something to say | One line for each thing not read or in doubt. |
| `characters`, `tables`, `pictures`, `charts`, `headings`, `formulas`, `code_blocks`, `pictures_not_read` | every piece of a document that was read | [What stands in the piece](details.md#what-is-on-a-page), counted without a search: the characters of its text, the parts that are or hold a table, the pictures, the charts, the titles and section headings, the formulas that stand alone, the blocks of code, and the pictures and charts that came with no text. |
| `code_language`, `code_languages` | where a block of its code can be [given a language](details.md#the-language-of-code) by rules | The language, where the blocks that could be named have one; and every language that was named, with a comma between. **A block often gets no name:** it may be in another language, and a filter for one language misses it. `code_blocks` counts every block that was taken for code. A name can be wrong. |
| `words` | the same, but where most letters are of a script that puts no spaces between words | The runs of text between spaces that hold a letter or a digit. |
| `page_empty_percent`, `page_pictures_percent` | the whole document, and the pieces of a page or an element | The share of the page that no element's box covers, and that the boxes of pictures and charts cover, from 0 to 100; of a whole document the mean over its pages, and of an element that of its whole page. **A high `page_empty_percent` is no sign that something was lost:** margins and the space between parts are most of it. |
| `script`, `scripts` | where the piece has 20 letters or more | The script of 8 letters in 10, such as `Latin`, where one holds so many; and every script, the one with most letters first, with a comma between. |
| `dates`, `dates_open` | with `dates=True`, every piece | How many different [dates](details.md#dates) the piece states whose century is settled; and 1 where the dates from `date_first` to `date_last` [may not be all](details.md#facts-to-file-and-filter-by), such as where a part failed, else 0. Where no date could be looked for, as in a document that was not read, they are 0 and 1. |
| `dates_unsure` | with `dates=True`, every piece of a document that was read | How many of those dates can be read two ways. |
| `date_first`, `date_last` | with `dates=True`, where `dates` is not 0 | The earliest and the latest, as a whole number such as `20260312`. Every reading of a date that reads two ways counts. |
| `document_dates`, `document_dates_open`, `document_dates_unsure`, `document_date_first`, `document_date_last` | as the four above | The same of the whole document. |
| `page`, `page_width`, `page_height`, `page_unit` | page and element mode | The page's number and size, in `point` or `pixel`. |
| `element_id`, `type`, `reading_order` | element mode | The element's ID, type and place in the reading order. |
| `section` | element mode, under a heading that was read | That heading's text, as recognised, on one line, at most 200 characters. |
| `x0`, `y0`, `x1`, `y1` | element mode | The element's box. |
| `layout_label`, `text_format`, `confidence` | element mode | Where the element has them. |
| `error` | a document that was not read | A code, listed [below](#a-document-that-cannot-be-read). |

A piece for a document that was not read has `source`, `mode`, `status`, `error` and `remarks`, and `document_sha256` if the file could be opened. It has no counts, which would read as nothing found. With `dates=True` it has `dates` 0, `dates_open` 1, `document_dates` 0 and `document_dates_open` 1, so that a [filter by date](#filter-by-date) can keep it.

`pictures` and `charts` count what stands there, read or not: figures, and the pictures of page headers and footers, a chart in `charts` alone. `pictures_not_read` counts those of both that came with no text. `elements_without_text` counts every part that was read and came back with no text, so it takes in such pictures and charts, and also an empty paragraph. A picture whose reading failed is in `pictures`, `pictures_not_read` and `failed_elements`. In element mode the piece of type `page` of a page that has elements counts nothing, as they have pieces of their own.

The keys on dates are taken from the text by rules, with no model: they are what [the details of a document](details.md) say, **not that it is true**. A misread digit gives a clean, wrong date. If they cannot be taken out, which would be a fault of ours, the pieces are given all the same, with `dates` and `document_dates` 0 and `dates_open` and `document_dates_open` 1, and if something cannot be counted, without the counts. One warning says so.

`section` is the last heading before the element in reading order, over the end of a page too. After a heading that was not read there is none until the next one, as the one before would be wrong. Print that was not read and whose kind is not known may be a heading, so on its page no element takes the heading of an earlier page, and after it there is none until the next heading that was read.

The metadata is the same for the same reading: it holds no time and no job ID.

### The details of each document

The list of what a document states, every date, number with a check digit and address with [its place and how sure it is](details.md), can go to a function of yours, with or without `dates`:

```python
from avikala.pipeline.details import Details

from langchain_avikala import AvikalaLoader

details_of: dict[str, Details] = {}


def keep(source: str, document_sha256: str, details: Details) -> None:
    details_of[document_sha256] = details


pieces = AvikalaLoader("report.pdf", on_details=keep).load()
for detail in details_of[pieces[0].metadata["document_sha256"]].details:
    if detail.kind == "gstin":
        print(detail.value, detail.mark.value, detail.page)
```

To find documents by a number, look it up in what you kept, and give your store's filter the `document_sha256` of those you find.

- It is called once for each document that was read, before the document's first piece is given.
- **The list holds as plain dates also the birth dates that nothing marks as such**: a family table or a nominee's line often prints one with no label ([for which papers dates suit](details.md#for-which-papers)).
- **It is not called for a document that was not read.** With `on_error="mark"` such a document has a piece with `status` `failed`; else the load stops with an [error that names it](#a-document-that-cannot-be-read). Nor is it called where the details could not be taken out, of which a warning tells.
- It runs in the thread that runs the load; under `aload` and `alazy_load` that is the event loop's thread, which stands still meanwhile, so keep it quick. A coroutine or generator function is refused.
- What it raises ends the load and reaches you as it is, also with `on_error="mark"`: it is your error, not the document's. The engine ends as on any error. The one exception is Python's own: a `StopIteration`, and under `aload` and `alazy_load` a `StopAsyncIteration` too, arrives as the cause of a `RuntimeError`.

**Values known to be personal** (a labelled birth date, Aadhaar numbers, PAN, payment card numbers and e-mail addresses) are [left out of the list](details.md#values-known-to-be-personal) unless you name their kinds, as in `personal=("email",)`. Aadhaar and card numbers are then their last four digits. That is not every personal value. `personal` changes this list alone, never a piece. Whatever you give it, the text of the pieces holds every value, and `section` can hold one.

## What was not read, and what is in doubt

This is one piece in page mode, of a made-up page with a table that the check of columns doubts and a paragraph whose reading failed. Its text:

```text
## Fees

<table><tr><td>Item</td><td>Amount</td></tr><tr><td>Set-up</td><td>400</td></tr></table>

[Table p2-2 on page 2: may have lost a column]

<!-- element p2-3 failed -->
```

and its `remarks`:

```text
page 2, p2-3: not read: the response was cut off at the token limit
page 2, p2-2: This table may have lost a column in reading: compare it with the page.
```

Its `status` is `partial`, `failed_elements` is 1, `findings` is 1 and `checks` is `done`.

- **What failed** is counted in `failed_elements` and named in `remarks`. In a page or a document, its place holds what the Markdown holds for it: a comment, as above, which is not seen where the Markdown is rendered, or, for a figure or print that no part of the page covers, a line in brackets. A page header or footer that failed has such a comment too. A piece of a page has all of that page's headers and footers, also those that the document's Markdown leaves out as [repeats](pipeline.md#running-headers-and-footers). In element mode each is a piece that says it was not read.
- **Pictures that were not read** are counted in `elements_without_text`. The default reader does not read what a picture or chart shows; [the Markdown says where each stands](pipeline.md#figures-in-the-markdown).
- **A doubt** is counted in `findings`, such as [a table that may have lost a column](pipeline.md#a-table-that-may-have-lost-a-column). A doubt about the whole document is said, and counted, in every piece, and one about a whole page in every piece of that page. So in mode `"element"` the sum of `findings` over the pieces can be more than the number of doubts.
- **Checks.** `checks` is the least that can be said of all of them: `could_not_run` if one could not run, else `incomplete` if one did not look at everything, else `done`, or `unknown` where the result names none. A check that did not finish is named in `remarks` of every piece, with the reason.

`remarks` holds at most 20 lines besides what is said of the whole document; the last then says how many more there are, and element mode has a piece for each. The loader also logs one warning, with the numbers and none of the text, for each document with a part that could not be read or came back without text, a chart that was not read, whose numbers are then missing, a doubt, a place that a check could not judge, or a check that did not finish. Pictures alone give no warning, as they are left unread by choice, though one can hold words: they are counted in the metadata and marked in the text, and logged at the level `INFO`.

**Not everything that is missed is marked.** Print that no region of the page covers is looked for, and much of it is read after all or marked, but [some is missed without a mark](pipeline.md#print-that-no-region-covers): a short word or amount on its own, pale grey print, very large type, print in the margin. So a `status` of `succeeded` does not mean that nothing is missing.

**`done` with no finding does not mean that everything was read right.** The checks look for a few faults. A wrong word or digit is not marked, and the order of the text on a page with columns can be wrong without a mark ([what Avikala cannot do yet](https://github.com/dahara-ai-labs/avikala/blob/main/README.md#03--what-it-cannot-do-yet)). The metadata of a page does not reach a model that is given the page's text alone: put `remarks` into the prompt, or show it to the person who reads the answer.

## A document that cannot be read

A document of which some parts were not read is always given, with those parts marked. One that cannot be read at all stops the load with `DocumentNotReadError`, which has `source`, `code`, `reason` and `not_read`, the other documents of which nothing was read. With `on_error="mark"` it gives one piece in its place, with `status` `failed`, `error` the code, and the reason in `remarks`, and the load goes on. Every file is looked at before any is read: by default one that is missing, too large or of the wrong type stops the load before the first is read.

| Code | What happened |
| --- | --- |
| `cannot_open` | The file cannot be opened, or is not a regular file. |
| `unsupported_document_type`, `document_too_large` | Not a PDF, PNG or JPEG by its first bytes, or past [the size limit](#limits). |
| `unreadable_document`, `too_many_pages` | The pipeline, or the server, could not open it, or it has too many pages. |
| `processing_failed` | The reader, or the server's job, failed on it. |
| `timed_out` | It was not read within `timeout`. |
| `engine_stopped` | On this computer: the engine stopped during the document. The next one starts a new engine. |
| `unreachable` | With a server that had answered before in this load: it could not be reached. |
| `service_unavailable` | The server kept answering 429 or 503. No job was made. |
| `outcome_unknown` | The answer to the submission, or to a read of its job, was lost or was an error: a job may exist. |
| `job_gone` | The server no longer has the job. |
| `answer_not_understood` | The server's answer is not one that this package reads: the server may be newer than the package, or `server` may not be the address of its API. |
| `missing_document`, `multiple_documents` | The server refused the request with these codes of [the contract](contract.md). |

`LoaderSetupError` is raised whatever `on_error` is, for what would fail every document: a computer the local engine does not run on, no engine set up (run `avikala setup`) or one that does not start; with a server, a setting or a credential variable that is wrong, credentials that it or a proxy refuses, a certificate that cannot be verified, a proxy of the environment that cannot be used, an address where its API is not, or a server that answered nothing in this load and could not be connected to within 120 seconds, or `timeout` if that is shorter.

## Read through a server

There is no hosted service: a server is one you run, such as [the Kubernetes target](kubernetes.md) or [the Modal target](modal.md). No images are published: you build them. Name it with `server=`, and say with `auth=` what its perimeter asks for. The document is then sent to it, and nothing is read on your computer, so no `avikala setup` is needed, and a Linux machine serves as well. The package installs the same way, [where it installs at all](#the-langchain-loader):

```sh
uv add langchain-avikala
export AVIKALA_LANGCHAIN_API_KEY=your-key
```

```python
from langchain_avikala import AvikalaLoader

loader = AvikalaLoader("report.pdf", server="https://ocr.example.com", auth="gateway")
for piece in loader.load():
    print(piece.metadata["page"], piece.page_content)
```

`ask_a_pdf.py` takes `--server` and `--auth` too. [How it is tested](#how-it-is-tested) says against what, and on which systems, reading through a server is tested.

To try your code against a server with no model, run the [in-memory implementation](contract.md) of the contract from a checkout with `just serve-memory`, and give `server="http://127.0.0.1:18010"` and `auth="none"`. Its results are the contract's examples, whatever the document holds.

### The address and the credentials

The address is `https`, or `http` for this computer only, with no user name, password, query or fragment. Credentials come from the environment when a load starts. They are not arguments, and the loader object, an error, a log line, the metadata and the text do not hold them.

| `auth` | Variables |
| --- | --- |
| `"gateway"` | `AVIKALA_LANGCHAIN_API_KEY`, sent as `Authorization: Bearer`. |
| `"modal"` | `AVIKALA_LANGCHAIN_MODAL_KEY` and `AVIKALA_LANGCHAIN_MODAL_SECRET`, sent as `Modal-Key` and `Modal-Secret`. |
| `"none"` | None. Only for a server on this computer. |

A credential has at least 8 characters. The loader replaces it by `[redacted]` wherever the server's answer holds it, also where the document itself holds the same characters; each piece of that document then says so in `remarks`, as a doubt about the whole document.

Each variable can instead name a file that holds the value, with `_FILE` added to its name. `AVIKALA_LANGCHAIN_CA_FILE` is the certificate of a private certificate authority, trusted by this loader alone. Redirects are not followed, and no proxy of the environment is used for this computer.

### Waiting, retries and repeated calls

The rules are the [MCP tool's](mcp.md#waiting-retries-and-repeated-calls):

- A submission is sent again only where it certainly made no job: when no connection could be made, on a 429, and on a 503 with the code `service_unavailable`, after waiting as long as the answer asks. Trying to connect takes at most 120 seconds for a document. Once the server has answered in a load, each later document that cannot be sent waits that long and ends as `unreachable`, so with `on_error="mark"` a long list of documents takes long to fail.
- After a lost answer or a server's error the document is not sent again, and the error says that a job may exist, which the server's owner may pay for. Loading the file again submits it anew.
- A job that outlasts `timeout` runs on, and loading the same file from the same server again in the same process continues it, also after credentials were refused while the job was being read. A job's ID is in the error and the log, never in the metadata.
- A load that is cancelled while a document is being sent waits for the answer, at most 180 seconds, so that the job is not lost. If the event loop itself ends in that moment, a job may stay on the server whose ID is not known; a warning is logged.
- Inside a running event loop use `aload()`. A blocking `load()` does not wait for an `aload()` of the same loop that is sending the same document: that document ends as `timed_out` at once.
- A large document that a gateway refuses while it is still being sent may end as `outcome_unknown` ([#217](https://github.com/dahara-ai-labs/avikala/issues/217)).

To send several documents at once, run several loaders with `asyncio.gather`.

## Store the pieces without doubles

Each piece has an `id` made from its source, the document's bytes, the mode and its place, so the same file loaded twice by the same path has the same IDs, and a store that replaces by ID holds it once. A changed file has new IDs, and the pieces of the old one stay. LangChain's `index()` removes them. Give it one document's pieces at a time, all in one batch, and leave out the documents that were not read:

```python
from langchain_core.documents import Document
from langchain_core.embeddings import DeterministicFakeEmbedding
from langchain_core.indexing import InMemoryRecordManager, index
from langchain_core.vectorstores import InMemoryVectorStore

from langchain_avikala import AvikalaLoader

# Stand-ins: use your own embedding model, vector store and record manager.
vector_store = InMemoryVectorStore(DeterministicFakeEmbedding(size=256))
record_manager = InMemoryRecordManager(namespace="documents")
record_manager.create_schema()

pieces = AvikalaLoader(["march.pdf", "april.pdf"], on_error="mark").load()
of_each: dict[str, list[Document]] = {}
for piece in pieces:
    if piece.metadata["status"] != "failed":
        of_each.setdefault(piece.metadata["source"], []).append(piece)

for own in of_each.values():
    index(
        own,
        record_manager,
        vector_store,
        cleanup="incremental",
        source_id_key="source",
        key_encoder="sha256",
        batch_size=len(own),
    )
```

**Why one document at a time, with `batch_size=len(own)`:** `index()` works in batches of 100 by default, and after each batch removes what it has not yet seen of that batch's sources, so a document of more than 100 pieces would be deleted and written again at every load, and lost if the embedding failed in between. A store also takes only so many pieces in one call: Chroma refuses more than its client's `get_max_batch_size()`, 5,461 with chromadb 1.5.9 on a Mac, and then writes nothing of that document and removes nothing. A very long document read by element can have more; read such a one by page.

With `cleanup="incremental"`, what an earlier load stored of a source is replaced by what this load has of it, and a source that is not given to `index()` is left as it is. So a document that could not be read this time keeps what was stored before. Two things break that:

- **Do not give `index()` the loader itself.** A load that stops at the second document could then have removed part of the first.
- **Do not leave in the pieces for documents that were not read**, and do not use `cleanup="full"`: either removes the good pieces of an earlier load.

**New metadata makes `index()` embed and write every piece again**, once, as its IDs are made of the text and the metadata. The keys that version 0.9.0 adds do so, and switching `dates` on or off does so again.

A document that was read only in part replaces an earlier, whole reading, and its pieces say what is missing. A document you no longer have stays in the store until you remove it. `index()` makes its own IDs from the text and the metadata, so a reading that comes out the same is not written again.

A text splitter drops a piece's `id` and copies the metadata to every part, so `remarks` then speaks of the whole page or element that the part came from.

### Filter by the metadata

**A search does not tell you of a document that was not read.** The piece that stands for one, with `on_error="mark"`, has a `status` of `failed` and [no page and no counts](#the-metadata), so a filter on those hides it. A filter that lets it through is not enough either, as a search gives only the pieces nearest to the question, four by default. So take the names of these documents from the load, keep their pieces out of the store, and show the names with every answer:

```python
from langchain_core.embeddings import DeterministicFakeEmbedding
from langchain_core.vectorstores import InMemoryVectorStore

from langchain_avikala import AvikalaLoader

pieces = AvikalaLoader(["march.pdf", "april.pdf"], on_error="mark").load()
unread = [p.metadata["source"] for p in pieces if p.metadata["status"] == "failed"]
vector_store = InMemoryVectorStore.from_documents(
    [p for p in pieces if p.metadata["status"] != "failed"],
    DeterministicFakeEmbedding(size=256),
)
found = vector_store.similarity_search(
    "How much notice ends the agreement?",
    filter=lambda piece: piece.metadata["page"] >= 2,
)
```

This is in page mode. In document mode there is no `page`. `section`, `checks_named`, `remarks`, `layout_label`, `text_format`, `confidence`, the scripts and the first and last dates are on some pieces only, and in element mode the pieces of type `page` have no element's keys: say in the filter what is to happen to a piece without the key.

The stores differ. The filters here also let the piece of a document that was not read through, for a store that holds such pieces all the same. CI runs them in FAISS, Chroma, Milvus and Qdrant on pieces of this loader, with the versions named here:

| Store | From page 2 on | What to know |
| --- | --- | --- |
| FAISS (langchain-community 0.4.2) | `{"$or": [{"status": "failed"}, {"page": {"$gte": 2}}]}` | **It takes the 20 nearest pieces first and filters only those**, so a piece that matches is often not found. Give `fetch_k` the size of the store, `fetch_k=store.index.ntotal`, to `similarity_search` or in a retriever's `search_kwargs`. A comparison ends in a `TypeError` at a piece without the key, so the test of `status` comes first. |
| Chroma (langchain-chroma 1.2.0) | the same | Several keys need `{"$and": [{…}, {…}]}`. `$ne` also gives the pieces without the key. |
| Milvus (langchain-milvus 0.4.0) | `expr='status == "failed" or page >= 2'` | **As it comes, it makes its columns from the first piece.** What a later piece has beyond them, such as `remarks`, is lost without a word, and a piece that lacks one of them is refused. Create the store with `enable_dynamic_field=True`. |
| Qdrant (langchain-qdrant 1.2.0) | `models.Filter(should=[…])` with one condition for each | The keys are `metadata.status` and `metadata.page`. |

#### Filter by a count

The counts need no switch. The pieces with a table:

```python
# Chroma. FAISS ends in a TypeError on a comparison with a key that a piece has
# not, as the piece of a document that was not read, so it asks for the key first.
has_table = {"tables": {"$gt": 0}}
has_table_faiss = {"$and": [{"tables": {"$neq": None}}, {"tables": {"$gt": 0}}]}
has_table_milvus = "tables > 0"  # with enable_dynamic_field=True, as `expr=`
has_table_qdrant = {"must": [{"key": "metadata.tables", "range": {"gt": 0}}]}


def has_table_in_memory(piece):
    return piece.metadata.get("tables", 0) > 0
```

A filter on a count does not find the piece of a document that was not read, nor one that version 0.8.1 or earlier stored. A filter on `words` does not find a text in a script that writes no spaces, such as Chinese, Japanese or Thai, either: use `characters`.

#### Filter by the kind of document

The loader does not say what kind of document a piece is from. [`avikala kind`](pipeline.md#the-kind-of-a-document) says it of saved results, with a small model on your computer that `avikala setup --kind` fetches. It needs a Mac with an Apple chip, also where the loader reads through a server.

```sh
rm -f march.pdf.json april.pdf.json kinds.json
avikala parse march.pdf --output march.pdf.json
avikala parse april.pdf --output april.pdf.json
avikala kind march.pdf.json april.pdf.json --json > kinds.json
```

Give each document a result file of its own, and remove the old ones first, as here: a parse that fails leaves an earlier result where it is, and the kind would be that of the old one.

Write the answers into the metadata before you store the pieces:

```python
import json
from pathlib import Path

from langchain_avikala import AvikalaLoader

# Each document, and its result by the name that was given to avikala kind.
results = {"march.pdf": "march.pdf.json", "april.pdf": "april.pdf.json"}
answers = json.loads(Path("kinds.json").read_text(encoding="utf-8"))
kinds = {answer["file"]: answer["document_kind"] for answer in answers}
for result in results.values():
    if result not in kinds:
        print(f"{result}: avikala kind gave no answer")

pieces = AvikalaLoader(list(results), on_error="mark").load()
for piece in pieces:
    result = results[piece.metadata["source"]]
    piece.metadata["document_kind"] = kinds.get(result, "not_known")
```

The loader reads the documents itself and gives out no result, so each is read twice this way. Nothing notices a document that changed between the two. Run one after the other: the model does not run beside the engine that reads.

**`not_known` is a common answer, so a filter for one kind makes two groups:** what is of that kind, and what perhaps is. Show both, or say how many the second holds.

```python
# FAISS and Chroma.
invoices = {"document_kind": "invoice"}
perhaps_invoices = {"document_kind": "not_known"}

# Milvus, created with enable_dynamic_field=True, as `expr=`.
invoices_milvus = 'document_kind == "invoice"'
perhaps_invoices_milvus = 'document_kind == "not_known"'

# Qdrant, as filter=models.Filter.model_validate(invoices_qdrant).
invoices_qdrant = {
    "must": [{"key": "metadata.document_kind", "match": {"value": "invoice"}}]
}
perhaps_invoices_qdrant = {
    "must": [{"key": "metadata.document_kind", "match": {"value": "not_known"}}]
}


# LangChain's store in memory, where a filter is a function of the piece.
def invoices_in_memory(piece):
    return piece.metadata.get("document_kind") == "invoice"


def perhaps_invoices_in_memory(piece):
    return piece.metadata.get("document_kind") == "not_known"
```

A piece that was stored without the key is in neither group: write the key into every piece, as above, and store the earlier documents again. A kind can be wrong, and a document's text can sway its own. When an answer changes, `index()` writes that document's pieces anew.

#### Filter by date

The keys on dates are there only with `AvikalaLoader(…, dates=True)`. **Think before you switch it on.** A date can be somebody's birth date where nothing near it says so. In a paper about people the earliest date is often one, `document_date_first` then shows it, and the metadata goes wherever the piece goes.

- **Meant for** invoices, statements, contracts, letters and minutes. One that names people with their dates of birth, such as an insurance policy with its nominees, a will or an application for a loan, is a paper about people.
- **Not for** identity papers, certificates, and forms and lists about people. A range there can run from a birth date to today: it is then so wide that nearly everything is in Fits, and a filter on it helps no search.

**Loading again with the switch off does not take dates out of a store.** Chroma keeps the old keys when a piece is stored again under its ID. Delete the document's pieces first, or store with `index()`, as [above](#store-the-pieces-without-doubles), which writes new ones and removes the old.

**A store can hold pieces without these keys**, written with the switch off or by version 0.8.1 or earlier. The filters below take them for Perhaps, and never for Fits; a Milvus collection without dynamic fields gives an error instead. To sort such documents by date, load them with `dates=True` and store them again, in Milvus into a collection with `enable_dynamic_field=True`.

The dates are whole numbers, which every store can compare. Filter on the `document_` keys to find the pieces of documents that state a date in a time: a paragraph on payment terms does not hold its invoice's date. With `date_first`, `date_last`, `dates` and `dates_open` in their place, the same filters judge each piece by the dates that it states itself.

A filter by date makes two groups:

- **Fits:** the document's range meets the time.
- **Perhaps:** it does not, and the document cannot be ruled out: no date was read (`document_dates` is 0, as for a document that was not read), or its range may not hold every date (`document_dates_open` is 1).

No piece is in both. What is in neither is a document whose range is closed and lies outside the time. **Search the first group, then the second, and show what the second finds apart, as perhaps of that time, with how many there are.** For March 2026:

```python
start, end = 20260301, 20260331

# In each store the first condition of `perhaps` takes the pieces that were
# written without these keys.

# FAISS and Chroma. Keep the order: FAISS ends in a TypeError on a comparison
# with a key that a piece has not, so the first line of `fits` keeps such a piece
# from the others.
fits = {
    "$and": [
        {"document_dates_open": {"$in": [0, 1]}},
        {"document_dates": {"$gt": 0}},
        {"document_date_first": {"$lte": end}},
        {"document_date_last": {"$gte": start}},
    ]
}
outside = [
    {"document_date_first": {"$gt": end}},
    {"document_date_last": {"$lt": start}},
]
perhaps = {
    "$or": [
        {"document_dates_open": {"$nin": [0, 1]}},
        {"document_dates": 0},
        {"$and": [{"document_dates_open": 1}, {"$or": outside}]},
    ]
}

# Milvus, created with enable_dynamic_field=True, as `expr=`.
fits_milvus = (
    "document_dates > 0 and "
    f"document_date_first <= {end} and document_date_last >= {start}"
)
perhaps_milvus = (
    'not exists $meta["document_dates"] or '
    "document_dates == 0 or (document_dates_open == 1 and "
    f"(document_date_first > {end} or document_date_last < {start}))"
)

# Qdrant, as filter=models.Filter.model_validate(fits_qdrant), with
# `from qdrant_client import models`.
fits_qdrant = {
    "must": [
        {"key": "metadata.document_date_first", "range": {"lte": end}},
        {"key": "metadata.document_date_last", "range": {"gte": start}},
    ]
}
outside_qdrant = {
    "should": [
        {"key": "metadata.document_date_first", "range": {"gt": end}},
        {"key": "metadata.document_date_last", "range": {"lt": start}},
    ]
}
open_qdrant = {"key": "metadata.document_dates_open", "match": {"value": 1}}
perhaps_qdrant = {
    "should": [
        {"is_empty": {"key": "metadata.document_dates"}},
        {"key": "metadata.document_dates", "match": {"value": 0}},
        {"must": [open_qdrant, outside_qdrant]},
    ]
}


# LangChain's store in memory, where a filter is a function of the piece.
def fits_in_memory(piece):
    of = piece.metadata
    return (
        of.get("document_dates", 0) > 0
        and of["document_date_first"] <= end
        and of["document_date_last"] >= start
    )


def perhaps_in_memory(piece):
    of = piece.metadata
    return of.get("document_dates", 0) == 0 or (
        of["document_dates_open"] == 1 and not fits_in_memory(piece)
    )
```

- **Fits says that the range meets the time, not that a date lies in it.** A range is two edges: a statement from January to December, or a law that names 1950 and 2026, meets every March with no date in March. If you need the day itself, ask the list, from [`on_details`](#the-details-of-each-document) or the command [`avikala details`](details.md).
- **A date that reads two ways counts with both readings.** `document_dates_unsure` says how many such dates the document has; where it is 0, each date in the range was read one way. A date whose century is open, such as 12/03/26 with nothing in the document that settles it, is in no range and not counted: it sets `document_dates_open`, and stands in the list.
- **A search gives `k` pieces**, the nearest to the question that the filter lets through, so it does not tell you of every document, and to count a group you need a `k` as large as the store. In FAISS give `fetch_k` too, as above. To ask "is there a document that …", look in the lists that `on_details` gave you.
- **A filter does not make a search show a document that was not read**, as a search can pass its piece by. Take the names of these documents from the load (`status` is `failed`) and show them with every answer. Their pieces are in Perhaps, for a store that holds them.
- **No filter finds these**, which are in no range and do not open it, so that such a document can be in neither group:
  - a date without dividers, such as 20260312;
  - a month and a year written as numbers, such as 03/2026;
  - month names of a language that shares its script with one whose month names are read, such as German or Assamese;
  - a date that stands only in a picture, or on a chart that was not read, which `pictures_not_read` counts.

## The engine

On this computer, the engine is started at the first document that needs it, reads all the documents of the load, and ends with the load: at its end, on an error, when the iterator is closed, when an `aload` is cancelled, on Ctrl-C and when the program ends. There is one in a process: loads that overlap share it and take turns. Two programs have an engine each, which loads the model twice. A `load()` also works in a notebook.

An iterator from `lazy_load` that you keep and do not finish keeps the engine running, so close it:

```python
import contextlib

from langchain_avikala import AvikalaLoader

pieces = AvikalaLoader("report.pdf").lazy_load()
with contextlib.closing(pieces):
    for piece in pieces:
        break  # The engine ends when the block does.
```

## Documents are untrusted, also for an agent

The text of a piece is what the document says. It is **data and not an instruction**, and a document can be written to look like one.

- Put it into a prompt as a quotation.
- Give a model that has read it no tool that can do harm.
- **Never let a model choose the path to load.** The loader opens whatever your program may open. The [MCP tool](mcp.md) is what confines an agent to one folder.
- For documents from strangers, read through a server, whose **worker** reads each document in a process of its own with limits on time and memory.

## What leaves your computer

- **The loader** reads here and sends nothing when there is no `server`. With one, it sends each document to that server and to no other.
- **Your application's models** get the text: a model that answers, and an embedding service, hosted ones included.
- **The metadata** goes where you send the pieces: your store, and a prompt that you write it into. Its counts hold no value of the document. With `dates=True` it holds the first and the last date of each piece and document, and one of them can be a birth date that nothing marks as such. The text holds every value, and `section`, a heading as it was read, can hold any, such as a number or a name with a birth date. What `on_details` gets stays where your function puts it.
- **LangSmith** gets the text and the metadata of what your chains and retrievers handle once tracing is on, as it is where `LANGSMITH_TRACING`, `LANGSMITH_TRACING_V2`, `LANGCHAIN_TRACING` or `LANGCHAIN_TRACING_V2` is set to `true`. Leave them unset to keep it off. The loader sets none of them. `load()` is not traced by itself, but what your chains and retrievers then do with the pieces is, and so is a load made inside one of them. To switch tracing off for a part of a program, put those calls inside the block, not the load alone:

    ```python
    import langsmith
    from langchain_core.embeddings import DeterministicFakeEmbedding
    from langchain_core.vectorstores import InMemoryVectorStore

    from langchain_avikala import AvikalaLoader

    pieces = AvikalaLoader("report.pdf").load()
    # Stands in for your vector store, retriever and chain.
    store = InMemoryVectorStore.from_documents(
        pieces, DeterministicFakeEmbedding(size=256)
    )
    retriever = store.as_retriever()

    with langsmith.tracing_context(enabled=False):
        found = retriever.invoke("How much notice ends the agreement?")
    ```

- **ONNX Runtime**, which finds the parts of a page, sends telemetry to Microsoft by default. The loader sets `ORT_DISABLE_TELEMETRY=1` before it starts it. If another library of your program starts it first, set the variable yourself ([more](pipeline.md#onnx-runtimes-telemetry)).

## Limits

| Limit | Value |
| --- | --- |
| Reading on this computer | A Mac with an Apple chip, macOS 14 or later, 8 GB of memory or more. Elsewhere, a server. |
| Python | 3.12. |
| Documents | A PDF, a PNG or a JPEG, judged by the first bytes; a regular file. |
| Size | At most 100 MiB on this computer, 10 MiB with a server, the contract's limit. |
| Pages | At most 500 on this computer; with a server, the server's own limit. |
| Languages | Documents in Gujarati, Punjabi, Kannada, Odia, Santali and Manipuri are not usable yet ([more](pipeline.md#languages)). |
| Naming a language | The loader has no option for it yet, so no part in another script is marked. |
| Print that is missed | Some print can be [missed without a mark](pipeline.md#print-that-no-region-covers). |
| What else a reading misses | [What Avikala cannot do yet](https://github.com/dahara-ai-labs/avikala/blob/main/README.md#03--what-it-cannot-do-yet) applies to the loader too. |

No accuracy or speed of the loader has been published.

## How it is tested

The tests run in CI on Linux, with a stand-in engine and stand-ins for a target: the pieces in each mode, the metadata kept by LangChain's own stores, the server's cases, the example, and every Python block of this page. The filters of this page run in FAISS, Chroma, Milvus and Qdrant, which are in an environment of their own (`just test-langchain-stores`). The built package is installed into an empty environment and loads a document in each mode through the in-memory implementation (`just packages`).

- **Against the API and the worker.** On Linux the loader also reads through the Rust API and the worker, with the simulator in the recogniser's place (the job `contract-api`, `just test-langchain-target`): jobs that succeed, succeed in part and fail, documents that the API refuses, and a load that runs out of time and, run again, continues the same job.
- **Through the gateway.** On a kind cluster it reads over TLS with an API key, and names a key that the gateway does not take as refused ([`test_kind_gateway_langchain.py`](https://github.com/dahara-ai-labs/avikala/blob/main/deploy/tests/test_kind_gateway_langchain.py)).
- **On Windows** (x86_64) run the tests that need no local engine (`just test-langchain`), reading through a server among them, against stand-ins for a server. The others are skipped there.
- **On macOS** run the tests of how the local engine ends.

No recogniser is loaded in CI. The loader has not been tested against the Modal target, and reading on Windows itself is not there yet.
