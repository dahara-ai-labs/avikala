# Avikala

A self-hosted service that turns documents into Markdown and structured elements using small open-weight models, built to be measured: every quality, speed and cost figure it reports is reproducible.

## Language

### The product

**Avikala**:
The product and its repository: Sanskrit अविकल, whole, with nothing missing. Prose says Avikala; code, commands and packages say `avikala` (ADR 0014).
_Avoid_: `slm-ocr`, the former name

### What flows through the system

**Document**:
A file submitted for parsing: a PDF or a single image.
_Avoid_: file, upload, input

**Job**:
One request to parse one document, identified by a job ID and carrying a status until it finishes or fails.
_Avoid_: task (the reference's word; here "task" means a unit of development work), request, ticket

**Document kind**:
What a **document** is: an invoice, a bank statement, a legal text, a letter, a form, a certificate, a report, a scientific paper, slides, a manual, or other; or not known. A **decision** answers it.
_Avoid_: document type (the file type, PDF or image), category, class

**Page**:
One page of a document.
_Avoid_: sheet, image (a page is not always handled as an image)

**Digital page**:
A page whose text can be read directly from the file.
_Avoid_: born-digital page, native page, text page

**Scanned page**:
A page whose content exists only as pixels.
_Avoid_: image page, raster page

**Region**:
An area of a page found by layout detection, with a label and a bounding box.
_Avoid_: crop, block, box, zone

**Element**:
One unit of parsed output: a typed piece of content with its page, bounding box and position in reading order.
_Avoid_: chunk, segment, result item

**Piece**:
What the LangChain loader gives: a document, a page or an element, with its text and metadata. LangChain calls it a `Document`; here a document is the file that is read.
_Avoid_: document (for a piece), chunk

**Detail**:
Something a **document** states, taken out with its place, as printed and, where it can mean only one thing, as a value: a date, a number with a check digit, an address, the script of a part. A count of what is on a page is not one. It says what the document says, not that it is true. Its mark, `proved`, `as_read` or `unsure`, says how sure it is, and is not the mark of a part that was not read. A value **known to be personal**, such as a labelled birth date, is left out unless asked for; a date with no such label can still be somebody's birth date.
_Avoid_: fact, field, entity, metadata (what LangChain calls what it files a **piece** by)

**Finding**:
What a check says about one place in a result, or about the whole document, that a person should look at: which check, where, and why. In a result it says that something is doubtful, does not add up or could not be judged, never that the rest is correct. The app shows the parts that failed as findings too.
_Avoid_: error, warning, issue, flag, alert

**Check**:
A rule or a set of rules that looks at what was read and says what a person should look at, without changing it. A result names each that ran, and whether it looked at all it is for.
_Avoid_: validation, verification, test

**Note**:
A footnote or side text. It is not of the page's body; the Markdown writes it after the body of its page, behind a **marker** that says what it is.
_Avoid_: annotation, comment

**Marker**:
The words in square brackets that the Markdown puts before a **note**. They are not words of the document.
_Avoid_: mark (a **mark** is a part that was not read), tag, label

**Table that goes on**:
A table that continues on a later page with no headings there. It is read with the headings of the page where they stand, its **carried headings**.
_Avoid_: continued table, spanning table

**Correction**:
What a person puts in place of something that was read. It is kept apart from the result, with what was read before.
_Avoid_: edit, fix, override, annotation

### What the system does

**Pipeline**:
The portable core that turns a document into elements.
_Avoid_: SDK, engine, processor

**Page triage**:
The per-page decision of whether recognition is needed at all.
_Avoid_: routing (reserved for choosing between recognisers), classification

**Layout detection**:
Finding and labelling the regions of a page.
_Avoid_: segmentation, layout analysis, layout parsing

**Recognition**:
Turning the pixels of a region or page into text or markup.
_Avoid_: OCR (names the whole field, not this step), inference, transcription

**Recognition kind**:
What a region or a whole page is to be read as: text, a table, a formula or a page. It chooses the prompt.
_Avoid_: task, mode, prompt type

**Decision**:
A typed question about a document, page, region or table with a fixed set of answers, answered with a probability for each, and what the pipeline then does about it. In `plans/`, a numbered decision (D8) is a choice about the project, and is always named with its number or its file.
_Avoid_: classification, prediction, judgement

**Decider**:
What answers a decision: a plain rule, a decision model, or one after the other.
_Avoid_: classifier, judge, agent, router

**Decision model**:
A small model that answers typed questions about text or pictures with a probability for each answer, in one pass, and writes no text.
_Avoid_: classifier, LLM judge, reward model

**Cascade**:
Recognition in two steps: one recogniser reads everything, and a second, different one reads again only the regions that a decision calls doubtful.
_Avoid_: fallback, ensemble, retry (reading again after a failure)

**Two-stage**:
A pipeline shape in which layout detection runs first and recognition runs once per region.
_Avoid_: layout-first, hybrid

**Single-stage**:
A pipeline shape in which one model performs recognition on a whole page with no separate layout detection.
_Avoid_: end-to-end, page-level

### What runs it

**Recogniser**:
A model that performs recognition.
_Avoid_: VLM, SLM, the model, OCR model

**Named language**:
The language a person says a **document** is in. A part that comes back mostly in another script is then marked. It chooses no **recogniser**, and is never guessed from the page.
_Avoid_: document language (which could be a detected one), locale

**Recogniser profile**:
What depends on which recogniser is used: its prompts, sampling fields, crop geometry, image encoding, table format and token limit. Nothing tuned for one recogniser is applied to another.
_Avoid_: preset, model config, settings

**Engine**:
An inference server that hosts a recogniser behind an OpenAI-compatible API, or a decision model behind an API for typed questions.
_Avoid_: server, backend, runtime

**Simulator**:
An engine stand-in that answers like an engine without loading a recogniser.
_Avoid_: mock, stub, fake engine

**Job store**:
Where the Kubernetes target keeps documents and jobs and hands jobs to workers: a Redis-compatible server and the layout on it (`docs/job-store.md`).
_Avoid_: Redis, database, queue, cache

**Worker**:
The Kubernetes target's service that takes jobs from the job store, runs the pipeline on each and finishes it (`docs/worker.md`).
_Avoid_: processor, consumer (the job stream's name for it)

**Parse process**:
The process of its own, started by a worker, in which one attempt at a job runs.
_Avoid_: child process, subprocess

**Attempt**:
One delivery of a job to a worker that counts against it, whether it ran the pipeline to an end or was lost. A job has a limited number.
_Avoid_: try, retry (only the attempts after the first are retries)

**Dead-letter stream**:
The stream of the job store that keeps one entry for each job a worker gave up on, for operators.
_Avoid_: dead-letter queue, DLQ

**Checker**:
The program that judges one document and exits, run in a process of its own by the Kubernetes target's API and by the Modal target's application.
_Avoid_: validator, parser, scanner

**Stand-in worker**:
A worker stand-in that moves a job through its life by the job store's layout, without parsing the document.
_Avoid_: mock worker, fake worker, stub

**Local delivery**:
A delivery on the Modal target that runs the body of the parse function in the application's own process, in place of a call of a Modal function.
_Avoid_: stand-in delivery, mock delivery, fake delivery

**App**:
The web application in which a person sees a document beside what was read of it, goes through its findings and corrects them. What Modal calls an app is always named with it: "an app on Modal".
_Avoid_: UI, frontend, viewer, dashboard

**Recording**:
A document that was read beforehand, kept as files with its page images, result and findings, which the app shows without an engine.
_Avoid_: fixture, demo data, cassette

**Session**:
One run of an app on Modal by the launcher, from when it is asked to start until it is stopped.
_Avoid_: job (one parse request), deployment

**Ceiling**:
The most a session can be billed for: every resource at its limit, for the whole session limit.
_Avoid_: estimate, cost

**Budget guard**:
The check made before a session starts, which refuses it when its ceiling does not fit in what is left of the month's budget.
_Avoid_: spend limit (Modal's own setting), quota

**Target**:
A place the whole system is deployed. There are two: the Kubernetes target and the Modal target.
_Avoid_: environment, platform, adapter, deployment

**Local mode**:
The way of reading a document on the developer's machine, with the local engine and no target, that the MCP tool and the LangChain loader have.
_Avoid_: offline mode, standalone mode

**Contract**:
The HTTP interface and output schema that every target must satisfy.
_Avoid_: API spec, interface

**Contract suite**:
The tests that hold a running target to the contract, over HTTP alone.
_Avoid_: conformance tests, acceptance tests

**In-memory implementation**:
An implementation of the contract with no engine and no storage, for the contract suite to run against.
_Avoid_: mock server, stub API, fake target

### How we judge it

**Reference**:
The public course repository this project re-implements, at its pinned commit.
_Avoid_: upstream, the original, the course

**Baseline**:
A configuration reproduced from someone else's published setup so that ours can be compared against it.
_Avoid_: control, benchmark (a benchmark is a dataset with a scorer)

**Benchmark**:
A public dataset together with its official scorer.
_Avoid_: eval, test set

**Run**:
One pass of a system over a benchmark's pages, recorded in a result file.
_Avoid_: experiment, job (one request to parse one document), session (one run of an app on Modal)

**Run directory**:
Where a **run** keeps its pages' predictions and records, outside the repository, so that it can be resumed.
_Avoid_: cache, work directory

**Failure set**:
Our own made pages, one to three for each kind of failure of a reader, with the right answer beside each (`docs/failure-set.md`). It is not a benchmark.
_Avoid_: test set, corpus

**Case**:
One document of the failure set with its answer.
_Avoid_: fixture, sample

**Expectation**:
One thing a right reading of a case does, with the place on the page it is about.
_Avoid_: assertion, check (a **checker** judges a document before it is parsed)

**Mark**:
A part that a reading says was not read: in `result.v1`, a failed element.
_Avoid_: flag (a command's option), warning

**Result file**:
The JSON file that records one run: what ran, on what, and what was measured (`results/README.md`).
_Avoid_: report (the parse report is one parse's), result (what a job returns)

**Cold start**:
The time from submitting a job while nothing is running to receiving its result.
_Avoid_: warm-up, spin-up time

**Cold-start file**:
The JSON file that records one start from zero, an engine's or a cold start end to end: what ran, on what, and when each point of it was reached (`results/README.md`).
_Avoid_: result file (a benchmark run's), timeline (the points alone)

**Cost per 1,000 pages**:
The price of the compute consumed to parse 1,000 pages at a stated hardware, concurrency and warm state.
_Avoid_: price per page, unit cost

**Engine cost**:
The price of the **engine**'s container alone, warm, to parse 1,000 pages. It leaves out the compute outside it, such as layout detection on the client, so it is not the **cost per 1,000 pages**.
_Avoid_: cost, GPU cost
