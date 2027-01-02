# Milestone 16: LangChain integration — task breakdown

| | |
|---|---|
| Version | v2 — 2026-12-30: brought up to what was built. v1 — 2026-12-29 (agreed by the owner, with the recommendations of the questions below) |
| Goal | An application built on LangChain reads a **document** with Avikala in one line, and can say which page an answer comes from and what was not read on it |
| Exit evidence | From the built wheel, in an empty environment: a document loaded whole, by page and by element, through the **in-memory implementation**; every failed element and **finding** is counted in the metadata of the piece it is in and named by the piece of its element or page in element mode, and every check that was not finished is named in each; the pieces go into a vector store and come back the same, and a second load adds nothing; the example names the page of its answer; the ends of the local **engine** tested on macOS with a stand-in, and one recorded load with the real one; the package released with the other three |
| Real GPU | None. No Modal, no spending |

The owner agreed the idea on 2026-12-29: [issue #349](https://github.com/dahara-ai-labs/avikala/issues/349). Agreed too: a package of its own, `langchain-avikala`, in this repository and released in step with the others; whole document, page or element; reading on one's own computer or through a server; place, type and what was not read with every piece; a small example.

Decision IDs (D8, …) refer to [`plans/01-decisions.md`](01-decisions.md), and terms in **bold** are defined in [`GLOSSARY.md`](../GLOSSARY.md). LangChain calls what a loader gives a `Document`. Here that is a **piece**, since a **document** is the file that is read; the glossary gains the word in 16.2. The choices are C401 to C418.

## Order of the tasks

| Task | Issue | Needs | Hours | Status |
|---|---|---|---|---|
| 16.1 This breakdown | #349 | — | 0.5 left | Done |
| 16.2 The package, its pieces, and reading on this computer | #352 | this file agreed | 1–1.5 | Done, in one pull request with 16.3 and 16.4 |
| 16.3 Reading through a server | #353 | 16.2 | 1 | Done, in the same pull request |
| 16.4 Findings and checks, the example, the release | #354 | 16.3, and #346 on `main` | 1–1.5 | Done; released with `v0.8.1` |

**Hours** are hours of a working session with tests, review and fixes. Together they are 3.5 to 4.5. Waiting for CI and for a turn to merge is not in them. GitHub issues are the live record of status.

**What waited for #346.** The findings and checks of `result.v1` 1.1.0 came to `main` before the package did, so the package gives them to the writer and fills `checks` and `checks_named`. The metadata has its final shape from the start: `checks` says `unknown` where a result names none, which is true of every result of 1.0.0. The pre-release does neither. **No release is published before 16.4**, so nobody gets a finished loader that is silent about a doubt. The pre-release that claims the name (owner question 3) is a build of its own from 16.2, outside `main`: version `0.8.0a1`, held to the published `avikala` 0.7.1, without the classifier that keeps an unreleased package from being uploaded. Its description says that it is a pre-release that reads on this computer only and knows no finding.

**What waits for nothing here, and changes nothing here.** #347 (footnotes in the Markdown) and #252 (headings carried over pages) change what is read or written, and the loader takes both from the **pipeline** as it is. The option that names a document's language comes after this milestone (Out of scope).

## Checked at the source, 2026-12-29

langchain-core 1.9.8, read in its wheel and run on Python 3.12.

| Fact | Where, or how |
|---|---|
| A loader is a subclass of `BaseLoader` that writes `lazy_load` as a generator. `load` collects it and is not to be overridden; `aload` collects `alazy_load`. | [`document_loaders/base.py`](https://github.com/langchain-ai/langchain/blob/langchain-core%3D%3D1.9.8/libs/core/langchain_core/document_loaders/base.py) |
| The inherited `alazy_load` runs `next` in a thread. Cancelled during a read, it returns at once and the read goes on to its end, with the engine it holds. | Same file; run with a stand-in |
| There are standard tests for chat models, embeddings, tools, retrievers, vector stores and others, and **none for document loaders**. | The wheel of langchain-tests 1.2.0 |
| LangChain takes no integration into its repositories. A listing is asked for by an issue form. **It names document loaders among the integrations it does not encourage**, for their upkeep. | [Publish](https://docs.langchain.com/oss/python/contributing/publish-langchain), [Integrations](https://docs.langchain.com/oss/python/contributing/integrations-langchain) |
| `str()` of a LangChain `Document` holds its metadata, so a prompt made that way does too. | `documents/base.py`; run |
| Chroma (chromadb 1.5.9) refuses a dict, a list of dicts, an empty list and a list that mixes whole and other numbers. It drops a `None`. It gives some numbers back with another last digit; numbers of 6 decimals came back the same. FAISS and the store in memory keep any value. PGVector (langchain-postgres 0.0.19) writes JSON. | Run; PGVector read only |
| `filter_complex_metadata`, the usual cure for such a refusal, **removes** every value that is not text, a number or a boolean, without a word. | langchain-community 0.4.2; run |
| Chroma and the store in memory replace a piece of the same `id`. FAISS refuses it. Chroma refuses one `id` twice in one call. | Run |
| A text splitter drops the `id` and copies the metadata to every part. | langchain-text-splitters 1.2.0; run |
| `index()` ignores a piece's `id` and makes its own from the text **and the metadata**. One changed value, such as a job's ID, writes the piece anew. | [`indexing/api.py`](https://github.com/langchain-ai/langchain/blob/langchain-core%3D%3D1.9.8/libs/core/langchain_core/indexing/api.py); run |
| Importing langchain-core, `load` and `aload` contact nothing, **also with tracing switched on**. | Run with every socket refused |
| With `LANGSMITH_TRACING`, `LANGSMITH_TRACING_V2`, `LANGCHAIN_TRACING` or `LANGCHAIN_TRACING_V2` set to `true`, a loader called inside a runnable, and a retriever, are traced: their text and metadata are sent to `api.smith.langchain.com`, or to the endpoint that is set. | Run: the connections were refused and recorded |
| langchain-core adds 14 packages to `uv.lock` and changes the version of none. All are under permissive licences but `meteorjson` (MPL-2.0 AND (Apache-2.0 OR MIT)), which `langsmith` needs. | A lock made in a copy; the wheels' metadata |
| The Markdown of a page can be written from its elements by `avikala.pipeline.markdown`: over the golden files, the pages one after the other are the document's Markdown. Importing it does not load ONNX Runtime. A result has no mark in its `markdown` where a page ends. | Run |
| [langchain-docling](https://github.com/docling-project/docling-langchain) 3.0.0 takes one file or several, a local converter or a remote service, and an export type: chunks or Markdown. | Its README |

## Choices this breakdown assumes

| ID | Choice | Used by |
|---|---|---|
| C401 | **One public class, `AvikalaLoader`**, and its two exceptions, `DocumentNotReadError` for a document and `LoaderSetupError` for what would fail every one: `AvikalaLoader(sources, *, mode="page", server=None, auth=None, on_error="raise", timeout=None)`. `sources` is a path, a LangChain `Blob`, or several of them. A `Blob` holds bytes that are in no file, and has to name its source. An address (`https://…`) is refused with a message: the loader downloads nothing. So is a source given twice, as its pieces would have the same IDs. *Rejected:* a blob parser (`BaseBlobParser`), which is asked for one blob at a time and would start an engine for each. | 16.2 |
| C402 | **`mode` is `"document"`, `"page"` or `"element"`**, and a page is the default, since an answer then names its page. A whole document has the result's own `markdown`. A page's text, and an element's, is written from the elements by the pipeline's own function, so it is safe in the same ways ([what the Markdown is safe against](../docs/pipeline.md#what-the-markdown-is-safe-against)). That function is given the result's findings too, so that a table which may have lost a column says so in the text of its page and its element, as in the document's. An element that the Markdown leaves out, such as a page header, is written as a paragraph would be, and its `type` lets an application leave it out. An element also names the heading it stands under, in `section`: the last heading before it in reading order, over the end of a page too. After a heading that was not read there is no `section` until the next one, as the one before would be wrong. The metadata is no Markdown: `section` holds the heading as recognised. *Rejected:* a mode with one piece for each section, which has no one place on a page, and whose length depends on how many headings were found (owner question 4). | 16.2 |
| C403 | **The package depends on `avikala`, at its own version, and on `langchain-core>=1.9.8,<2`**, and has no extra. It also declares `httpx`, which it imports to read through a server and which `avikala` brings too. *Why:* a page's Markdown needs the pipeline's rules, and a second copy of them could disagree about what is safe or was not read. One line installs both ways of reading. *Cost:* the reader's libraries come too for somebody who only uses a server: an environment with `avikala` 0.7.1 alone took 139 MB on a Mac with an Apple chip (`uv pip install avikala==0.7.1` in an empty one, then `du -sm`), ONNX Runtime 81 MB of them; the models come only with `avikala setup`. And it installs only where `avikala` does: Python 3.12, no Intel Mac, no Mac before macOS 14, no Alpine. *Rejected:* an extra for local reading, as the MCP tool has, with no page mode or a copied writer without it; a fifth package for the shared part. The lower bound is the version that is tested, as in the other packages. | 16.2 |
| C404 | **Reading here is the default, and only an argument sends a document away.** `server="https://…"` names the **target**. The local engine runs on a Mac with an Apple chip only, until #318: elsewhere a load without `server` is refused at once, with a message that says so and names the argument. No environment variable does, so that a document cannot leave the computer because of a setting nobody remembers. | 16.2, 16.3 |
| C405 | **Local reading starts one engine and always stops it.** The engine starts at the first document that needs it, reads all the documents of the load, and ends with the load: at its end, on an error, when the iterator is closed or collected half way, when an `aload` is cancelled, on Ctrl-C, and when the program ends with an iterator unfinished. It uses `avikala.local.engine` and `Pipeline` as they are, whose small supervising process ends the engine if the program is killed. If the engine stops during a document, that document was not read, and the next one starts a new engine. A background thread with a loop of its own does the work, so `load()` also works in a notebook. `alazy_load` is written for it, for the reason in the table above. All of these ends were tried with a stand-in engine: none was left. An iterator that is kept and not finished keeps the engine; the documentation shows how to close it. | 16.2 |
| C406 | **One local engine in a process.** Loads that overlap share it and take turns, document by document; it ends with the last of them. *Rejected:* a lock for a whole load, with which two half-read iterators in one thread wait for each other for ever; an engine each, which loads the model twice. Two processes have an engine each, as with the MCP tool. | 16.2 |
| C407 | **Documents are read one at a time, in the order given**, here and through a server. Each is read whole before its first piece is given. To send several to a server at once, run several loaders with `asyncio.gather`. A setting for it can be added later without breaking anything. | 16.2, 16.3 |
| C408 | **The metadata is flat: text, whole numbers and decimals, never a `None`, a list or a dict** ("The metadata", below). So no store refuses it, and `filter_complex_metadata` removes nothing. Every decimal is rounded to 6 places, as Chroma changes the last digits of others. Tried on every valid example of the contract and every golden result, in each mode, with Chroma, FAISS and the store in memory. It is the same for the same reading: it holds no time and no job ID, so `index()` finds nothing new. Within a major version of the package, and before 1.0 without a note in the release, no key is renamed, removed or given another meaning. | 16.2 |
| C409 | **`source` is the path as it was given**, never made absolute. A relative path stays so. An absolute one can hold a user's name and reaches the model where metadata is put in a prompt, which the documentation says. *Rejected:* the file's name alone, as two files of one name would be one source, and cleaning up after the first would delete the second. | 16.2 |
| C410 | **A piece's `id` is a UUID made from the source, the document's SHA-256, the mode and the place** (the page's number, or the element's ID). The same file loaded twice by the same path is not stored twice where a store replaces by `id`. A changed file has new IDs. After a splitter there is none, so the documentation gives `index()` with `source` as the key, which also removes what an earlier version of the file left. **It gives it one document's pieces at a time, all in one batch, without the pieces whose `status` is `failed`, and names the way of cleaning up: `index(own, …, source_id_key="source", cleanup="incremental", batch_size=len(own))`.** *Why one batch:* `index()` works in batches of 100 and after each removes what it has not seen yet of its sources, so a longer document would be deleted and written again at every load, and lost if the embedding failed in between. *Why one document:* a store takes only so many pieces in one call. Given the loader itself, an error at the second document leaves part of the first deleted, and a piece for a document that was not read would delete the good ones of an earlier load. Both were seen. Without `cleanup` nothing old is removed, and `"full"` deletes every document that is not in this load. | 16.2 |
| C411 | **Every page and every fault has a piece, and no piece is empty.** A page with nothing in its Markdown is `[Page 3 has nothing in its Markdown]`, and a document `[This document has nothing in its Markdown]`. If something was read there that the Markdown leaves out, `remarks` says of which types, and that element mode has it. In element mode a failed element is a piece that says it was not read, and so is one with no text; in a page or a document its place is the line that the Markdown has for it, or, for a page header and its like, which have none, `failed_elements` and `remarks` alone. In element mode, a page with no element, or with a finding about the page itself, has one more piece, of type `page`. | 16.2, 16.4 |
| C412 | **What was not read is counted in the metadata and said in words.** `status` and `failed_elements` are for what failed; `elements_without_text` for pictures and the like. `findings` counts what a check doubts, a kind it does not know included, and `not_judged` the places a check could not judge. A doubt about the whole document, which names no page, is said in `remarks` and counted in `findings` of every piece, so that no piece passes for undoubted, and one about a whole page likewise in every piece of that page; the loader's warning counts each once. **`checks` is the least that can be said of all of them: `could_not_run`, `incomplete`, `done`, or `unknown` where the result names none**, as every result of 1.0.0 does. `checks_named` lists them, so that `done` does not read as more than was looked at. So no finding never reads as "all is well". `remarks` says each in one line: first every check that was not finished, with the reason the result gives, never cut; then at most 20 lines, failures before doubts, the last of them saying how many more of each there are and that element mode has a piece for each element they are about. The loader also logs one warning for each document with a failed or empty part, an unread chart, a doubt or a check that did not do all it was to do, naming the source and the numbers, not the text. Pictures alone are logged at `INFO` (changed on 2026-12-30: in a notebook the warning read as a fault). | 16.2, 16.4 |
| C413 | **A partial document is given, marked. A document that could not be read stops the load by default** (owner question 1). The error names the document, the code, and those that were not read. With `on_error="mark"` such a document gives one piece with `status` `failed`, `error` and the reason, in its place among the others, and the load goes on. Files are looked at before anything is read. By default one that is missing, too large or of the wrong type stops the load before the first is read; with `on_error="mark"` it has its piece in its place. What would fail every document always raises: no engine set up, or one that cannot start, a wrong setting, a refused credential, a server's certificate, an address where there is no such service, a server that answered nothing in the load and could not be connected to. | 16.2, 16.3 |
| C414 | **Server mode keeps the MCP tool's rules** ([waiting, retries and repeated calls](../docs/mcp.md#waiting-retries-and-repeated-calls)): a submission is sent again only where it certainly made no job (no connection, a 429, a 503 `service_unavailable`), waiting as long as `Retry-After` asks; reads are repeated on what may pass; after a lost answer or a 500 the outcome is unknown, the document is not sent again, and the error says that a job may exist. A 429 or a 503 that lasts is `service_unavailable`, and no job was made. Trying to connect takes at most 120 s for a document: a server that no request of the load has reached is a `LoaderSetupError`, as every document would meet the same, and one that answered before is `unreachable`. An answer that the package does not understand, such as a status or a result of a newer server, is `answer_not_understood`. A job that outlasts the timeout runs on, and loading the same bytes from the same server again in the same process continues it. A job's ID is in the error and the log and never in the metadata, where it would make each load look new. Better than the tool in one point: with `on_error="mark"` the other documents go on. The [large document refused while it is being sent](https://github.com/dahara-ai-labs/avikala/issues/217) is not solved here either. `timeout` is for one document: 900 s with a server, so that a cold start fits, and none here, as with `avikala parse`. | 16.3 |
| C415 | **The client for a server is written anew in the package, about the size of the tool's.** It cannot be imported: `avikala-mcp` would bring the MCP SDK, and `core/` cannot hold it for a tool that installs without `core/`. So that the two do not drift, one test puts both before the same stand-in and the same faults, and compares when each submits again. The glue around the local engine stays apart too for now: moving the tool's into `avikala.local` would change a file that is being changed elsewhere. | 16.3 |
| C416 | **Credentials come from the environment and are kept nowhere.** `auth` is `"gateway"`, `"modal"` or `"none"`, the last for this machine only, and is required with a server. The variables are `AVIKALA_LANGCHAIN_API_KEY`, `AVIKALA_LANGCHAIN_MODAL_KEY` and `AVIKALA_LANGCHAIN_MODAL_SECRET`, or the same with `_FILE`. They are read when a load starts, so the loader object, its `repr` and a pickle never hold one, and they are taken out of errors, logs, metadata and text. A credential has at least 8 characters, as it is replaced wherever the server's answer holds it; where the result holds one, a finding of the whole document says so. `https` only, but for this machine, which is never asked through a proxy of the environment; redirects are not followed. An address with a user name, a password or a query is refused, as it would be kept in the loader. A private certificate authority goes in `AVIKALA_LANGCHAIN_CA_FILE`, for this loader alone, as the MCP tool has it. | 16.3 |
| C417 | **Documents are untrusted.** At most 100 MiB here, as in the **app**, and 10 MiB with a server, the contract's limit; a PDF, PNG or JPEG by its first bytes; a regular file. `page_content` is the document's words and nothing of ours is mixed into them but the lines the Markdown has. The documentation tells makers of agents: it is data and no instruction; put it in the prompt as a quotation; give a model that has read it no tool that can do harm; never let a model choose the path, for the loader opens whatever its program may, and the MCP tool is what confines an agent to a folder. For documents from strangers it recommends a server, whose **worker** reads each in a process of its own with limits on time and memory. | 16.2, 16.4 |
| C418 | **The documentation says what leaves the computer.** The loader reads here and sends nothing. The application's own model or embedding service gets the text. LangSmith gets it once tracing is on, by the variables above, and the page says how to switch it off. The loader sets none of them. Another library that starts ONNX Runtime first leaves its telemetry on, so the page repeats [that advice](../docs/pipeline.md#onnx-runtimes-telemetry). | 16.4 |

## The metadata

Every piece of a document that was read has the first group. Coordinates are those of `result.v1`: fractions of the page as displayed, from its top left corner. Every decimal is rounded to 6 places. Pages count from 1.

| Key | Type | Pieces | What it is |
|---|---|---|---|
| `source` | text | all | The path as given, or the blob's source |
| `document_sha256` | text | all | The document's bytes |
| `mode` | text | all | `document`, `page` or `element` |
| `schema_version` | text | all | Of the result |
| `pages` | whole number | all | How many the document has |
| `status` | text | all | `succeeded`; `partial` if an element in the piece failed; `failed` |
| `failed_elements`, `elements_without_text` | whole number | all | In the piece |
| `findings`, `not_judged` | whole number | all | In the piece |
| `checks` | text | all | Of the document: `done`, `incomplete`, `could_not_run`, `unknown` |
| `checks_named` | text | where the result names any | Their names, in its order, with a comma between |
| `remarks` | text | where there are any | One line for each |
| `page` | whole number | page, element | |
| `page_width`, `page_height` | decimal | page, element | In `page_unit` |
| `page_unit` | text | page, element | `point` or `pixel` |
| `type`, `element_id`, `reading_order` | text, text, whole number | element | |
| `section` | text | element, under a heading that was read | That heading's text, on one line, at most 200 characters |
| `x0`, `y0`, `x1`, `y1` | decimal | element | The bounding box |
| `layout_label`, `text_format`, `confidence` | text, text, decimal | element | Where the element has them |
| `error` | text | a document that was not read | The contract's code, such as `unreadable_document` or `service_unavailable`, or one of the loader's: `cannot_open`, `engine_stopped`, `timed_out`, `unreachable`, `outcome_unknown`, `job_gone`, `answer_not_understood` |

A piece for a document that was not read has `source`, `mode`, `status`, `error` and `remarks`, and `document_sha256` if the file could be opened. It has no counts, which would read as nothing found.

Since version 0.9.0 the pieces also have counts of what stands in them, and with `dates=True` keys on dates, the unread one too ([milestone 18](milestone-18-details.md), task 18.2). [The loader's page](../docs/langchain.md#the-metadata) lists every key.

A table on page 7 that may have lost a column, in element mode:

```json
{
  "source": "statements/march.pdf",
  "document_sha256": "9f2c…",
  "mode": "element",
  "schema_version": "1.1.0",
  "pages": 12,
  "page": 7,
  "page_width": 612.0,
  "page_height": 792.0,
  "page_unit": "point",
  "element_id": "p7-3",
  "type": "table",
  "layout_label": "table",
  "text_format": "html",
  "reading_order": 41,
  "section": "Account activity",
  "x0": 0.1,
  "y0": 0.25,
  "x1": 0.9,
  "y1": 0.6,
  "status": "succeeded",
  "failed_elements": 0,
  "elements_without_text": 0,
  "findings": 1,
  "not_judged": 0,
  "checks": "done",
  "checks_named": "lost_column",
  "remarks": "page 7, p7-3: This table may have lost a column in reading: compare it with the page."
}
```

## Where the code lives, and what else changes

| Task | Changes |
|---|---|
| 16.1 | This file and `plans/02-milestones.md`; `docs/assets/showcase.toml`, which holds the status of each milestone, and the README's figures made from it (`just readme-figures`), as the check of the README fails without them. |
| 16.2 | `clients/langchain/` (`langchain_avikala`), a member of the uv workspace. `pyproject.toml`: the member, and the lists for types, tests and coverage. `uv.lock`. `scripts/ci_jobs.py`: the new paths. `GLOSSARY.md`: **piece**, and **local mode** no longer the MCP tool's alone. `plans/01-decisions.md`: D36, *"Access from LangChain: a document loader in a package of its own, `langchain-avikala`, on `langchain-core` alone"*. `NOTICE` and its copies: langchain-core, `langsmith` and `meteorjson`. `docs/deviations.md`: a row, as the reference has no such package. |
| 16.4 | `clients/langchain/examples/ask_a_pdf.py`. `docs/langchain.md` and its line in `mkdocs.yml`, a row in the README and in `docs/index.md`, `docs/publishing.md`, the package's README. `scripts/packages.py`: the package, its data file, and its check from the wheel, which loads through the in-memory implementation run from the workspace. `scripts/release_check.py`, `.github/workflows/publish.yml` and `CONTRIBUTING.md`: four packages in place of three. The classifier that kept the package from being uploaded goes. |

**No amendment of [ADR 0005](../docs/adr/0005-licence-and-terms-constraints.md) is needed.** Its first amendment allows an unmodified dependency under the MPL-2.0, which `meteorjson` is; `NOTICE` records it.

**CI gets no new job.** The tests run in the `python` job's shard `rest`, on Linux, those of the engine's ends also in the MCP tool's job on macOS, where alone the local engine runs, and the wheel in the job `packages`. Added on 2026-12-30: on Windows the tests that need no local engine run in the MCP tool's job; `contract-api` reads through the API and the worker, with the simulator as the recogniser; and `kubernetes-gateway` reads through the gateway over TLS with an API key. Changes to `uv.lock` and to the workflow run every job once: they go in one push each. Not covered, as the documentation says: a server on Modal, and reading on Windows itself, which is not there yet.

## 16.2 The package, its pieces, and reading on this computer

Needs nothing but `main`.

**Do**
- The package with C401, C402 and C404 to C413 for a file that is read here, and the metadata above, with `checks` as `unknown` where the result names none.
- The tests use the stand-in engine that the pipeline's own tests have, so no model is loaded.

**Accept when**
- For every valid example of the contract and every golden result, in each mode: no piece is empty, every ID is unique, every value is text or a finite number, every page of the document is in some piece in page and element mode, and every failed element can be found from the metadata alone. A made document has a heading that goes on over a page and one that was not read, and each element names the right `section` or none.
- The metadata comes back unchanged from `dumps` and `loads` of langchain-core and from its store in memory; loading twice and calling `index()` twice adds nothing the second time.
- One engine is started and none is left: after a full load, an error, an iterator closed half way, one that is dropped, a cancelled `aload`, two loads at once, `load()` inside a running loop, Ctrl-C, and a program that ends with an iterator unfinished. These run on macOS in CI too.
- A page with only a footnote, side text or a failed page header is not said to be empty of them, and a document with nothing in its Markdown has a piece.
- With `on_error="mark"`, of three documents the second of which cannot be read, the pieces of the first and third are there and one piece says why the second is not. By default the error names the second, and the third as not read. A source given twice is refused.
- With every socket but the loopback interface's refused, importing the package and loading contact nothing.
- `just check` and `just hooks` pass.

## 16.3 Reading through a server

Needs 16.2.

**Do**
- C404, C407 and C413 to C416 for a target, against the **in-memory implementation** and the MCP tool's stand-in for a perimeter.

**Accept when**
- A document read through the in-memory implementation gives pieces of the same shape as one read here, in each mode, with `load` and `aload`.
- Each case of C414 has a test that counts the submissions: a 429 with `Retry-After`, a 503, no connection, a lost answer, a 500, the timeout and the load after it, a cancelled load, a job that has expired.
- One test holds the loader and the MCP tool to the same decision on each of these.
- With made credentials, none is found in the `repr`, a pickle, an error, a log line, the metadata or the text, a server that repeats them included.
- A server off this machine without `https`, or without `auth`, and an address with a password or a query, is refused before a document is opened. With a proxy set, a server on this machine is asked directly. A private certificate authority works, and only for the loader.
- No job ID is in any piece.

## 16.4 Findings and checks, the example, the release

Needs 16.3, and #346 on `main`.

**Do**
- C402, C411 and C412 for the findings and checks of `result.v1` 1.1.0.
- `clients/langchain/examples/ask_a_pdf.py`: ask a question about a PDF. It finds the pages by the words they share with the question, with no embedding model, and shows the passages with their pages and with what was not read on them. **The page numbers come from the metadata, never from a model's words.** It needs no key and no account. With `--ollama MODEL` a model on the same computer writes the answer from those passages; that needs `langchain-ollama`, which is no dependency of ours.
- `docs/langchain.md`: install, both ways of reading, the modes, the metadata, what a missing part looks like, storing without doubles, agents (C417), what leaves the computer (C418), and where it is tested.
- The release in step with the others, as in the table above.

**Accept when**
- Made results of 1.0.0 and 1.1.0 give the four values of `checks`; a finding of an unknown kind is counted as a doubt; one about a page is found in each mode; a document with 5,000 findings has 20 lines of `remarks` and the right count, and a check that could not run is named before them.
- For a result with findings, the texts of its pages have the same lines about them as the document's Markdown.
- The documented way of storing keeps what an earlier load stored when a later document cannot be read, with the default and with `on_error="mark"`.
- The example runs in CI on a document read by a stand-in: with no model, and with langchain-core's own stand-in for a chat model. It names the page and says what was not read there.
- `scripts/packages.py install` loads a document in each mode from the built wheel in an empty environment, through the in-memory implementation.
- One load with the real local engine on a Mac, by page and by element, is recorded in the pull request on a made document, with what was checked by eye. No figure of speed or quality is published.
- Every command and link of the new page works; `just docs-build` passes.
- After the release, `langchain-avikala` installs by name from PyPI and the example runs. **The upload is the owner's.**

## Out of scope

- LlamaIndex, a retriever, a text splitter and a blob parser.
- **A listing in LangChain's documentation.** It is asked for only after the owner has seen the exact text. The page above says that loaders are not encouraged, so it may be refused, and nothing here depends on it.
- The option that names a document's language. It is a keyword more, for reading here only, as the contract takes none; an issue of its own once it is on `main`.
- Sending several documents to a server at once from one loader, saved pictures, and another **recogniser** than the default.

## Questions for the owner

All four were answered on 2026-12-29, as recommended.

1. **A document that cannot be read at all: should the load stop, or go on?** Recommended: stop with an error that names the document, unless the program asks to go on with `on_error="mark"`. A document with only some parts missing is always given, with the parts marked.
2. **Installing always brings the reader's libraries, about 140 MB, also for people who only use a server.** Recommended: yes. It gives one install line and one set of rules for what is safe and what was not read.
3. **The name `langchain-avikala` was free on PyPI on 2026-12-29 and is not ours.** Recommended: you upload a small working pre-release once 16.2 is merged, as was done for the other three.
4. **Splitting by section: one piece for each section, or one for each paragraph, table and figure, which names its section?** Recommended: the second. Every piece then keeps its exact place on the page, and a heading that was missed does not make one piece of half a report.
