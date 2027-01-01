# Milestone 14: App — task breakdown

| | |
|---|---|
| Version | v2 — 2026-12-27 (agreed by the owner, with the recommendations of the questions below; amended by their answers to the clickable design, which [`clients/app/DESIGN.md`](../clients/app/DESIGN.md) records) |
| Goal | A web **app** over the **pipeline**, good to look at and quick to use: a person drops in a **document**, sees its **pages** appear as they are read, compares each page with what was read, goes through every failed and doubtful part, corrects it, and takes the result away. First on their own computer, with no document leaving it; then as a public demo of documents read beforehand |
| Exit evidence | With the network off, a scripted browser drops in a document, sees it read page by page, goes through every mark by keyboard, corrects one, and downloads Excel, Markdown and JSON; the same script records that the page asked nothing of any other host; the hostile documents change nothing on the screen; a document of 500 pages keeps within its budgets (C321); no accessibility finding in light or dark, and a recorded pass by keyboard and with a screen reader; the demo built as static files and working without a server; the milestone's release tagged, as the next minor version in the order milestones close |
| Real GPU | None. Everything is built and tried on a developer's machine, against recordings, the **simulator** or the local engine of [`docs/pipeline.md`](../docs/pipeline.md#try-it-on-a-mac). No Modal spend |

The owner agreed the idea on 2026-12-27; [issue #256](https://github.com/dahara-ai-labs/avikala/issues/256) states the aim. Agreed too: the order (one's own computer first, then a public demo; uploads by strangers are not in this milestone), that the first task is a **clickable design on sample data and nothing else is built until the owner has answered it**, and that the app is opened to the public only after #239, #240 and the choice of the default **recogniser** (#244). Building does not wait for those three.

This file is meant to be enough on its own for somebody who starts here. Decision IDs (D8, …) refer to [`plans/01-decisions.md`](01-decisions.md), and terms in **bold** are defined in [`GLOSSARY.md`](../GLOSSARY.md), which gains **app**, **finding**, **correction** and **recording** with this file. The choices are C301 to C325, a block well above those of any other breakdown, merged or open.

## Order of the tasks

```text
14.1 clickable design -> the owner answers
  |
  +-- 14.2 server and its guards -> 14.3 page beside text      <- FIRST USABLE VERSION
  |                                   |
  +-- 14.4 the pipeline tells         +-- 14.6 tables, formulas, hostile text
      what it reads --+               |      -> 14.7 marks -> 14.8 corrections --+
                      +-- 14.5 drop in and watch                                |
                                 |                                              |
                                 +-- 14.10 long documents, every person <-------+
                                                                                |
                                     14.9 downloads (first part) <--------------+
                                       |      second part: with #253 and #258
                                       +-- 14.11 public demo
all of them -> 14.12 close
```

| Task | Issue | Needs | Can run beside | Hours | Status |
|---|---|---|---|---|---|
| 14.0 Write the milestone 14 task breakdown | — | — | — | — | Done |
| 14.1 A clickable design on sample data | #268 | this file | — | 3–4 | In review |
| 14.2 The app's package, its local server and its guards | #269 | 14.1 answered | 14.4 | 4–5 | Open |
| 14.3 A page beside what was read on it (first usable version) | #270 | 14.2 | 14.4 | 3–4 | Open |
| 14.4 The pipeline tells what it has read as it goes | #271 | 14.1 answered, #239 merged | 14.2, 14.3 | 2–3 | Open |
| 14.5 Drop in a document and watch it being read | #272 | 14.3, 14.4 | 14.6, 14.7, 14.8 | 3–4 | Open |
| 14.6 Tables, formulas and hostile text | #273 | 14.3, #251's `read_table` | 14.5 | 3–4 | Open |
| 14.7 Marks, stepping through them, and the second view | #274 | 14.6 | 14.5 | 3–4 | Open |
| 14.8 Corrections | #275 | 14.7 | 14.5 | 3–4 | Open |
| 14.9 Downloads and the financial check | #276 | 14.8; its second part also #253 and #258 | 14.10 | 3–4 | Open |
| 14.10 Long documents, every person, every screen | #277 | 14.5, 14.8 | 14.9, 14.11 | 3–4 | Open |
| 14.11 The public demo, as static files | #278 | the first part of 14.9 | 14.10 | 2–3 | Open |
| 14.12 Close the milestone | #279 | all | — | 1–2 | Open |

**Hours** are hours of a working session, from start to ready to merge, with its tests, its review, its fixes and CI. They are estimates, not promises: most pull requests of 1,000 to 5,000 lines merged on 25 and 26 December took from one to six hours from opening to merging, building not counted and waiting included. Added up they are 33 to 45 hours; along the longest chain (14.1, 14.2, 14.3, 14.6, 14.7, 14.8, 14.9, 14.11, 14.12) 25 to 34. The first usable version comes 10 to 13 hours after the start. Waiting for the owner, and for #251, #253 and #258, is not in them. GitHub issues are the live record of status; the table may lag.

**Tasks that run side by side do not share files.** 14.3 lays the ground: the shapes of the whole interface, those of findings and corrections included, and a page with a named place for each later part. After it each task adds its own modules, routes and style file ("Where each piece lives") and touches the shared ones only to register them. Whichever of two such tasks merges second brings itself up to date with `main`.

## Choices this breakdown assumes

**ADR** marks a choice whose record goes in the named task's pull request.

| ID | Choice | Used by |
|---|---|---|
| C301 | **The app talks to a small local server of its own, `avikala app`, which runs the pipeline as a library** (owner question 1; **ADR 0012**, in 14.2). The server gives the browser an interface made for the app ("The app's interface", below), and the **contract** does not change. *Why:* through the job API a job is `queued`, then `running`, then all there at once, so pages could not appear as they are read; the API also has no page pictures, and a browser would have to hold the target's credential. *Rejected:* **the browser calling a target directly**, for those reasons and because each target's perimeter would have to admit calls from a web page; **widening the contract first**, which changes the Rust API, the worker, the job store and the Modal target before anybody has used the app. | all |
| C302 | **One app, wherever the reading happens.** The browser code knows only the app's interface. Behind it is a *source*, of which this milestone builds three: the **library** (reads a document here, with any **engine** by its address, local, on Kubernetes or on Modal); an **opened result** (a document and a `result.v1` file that any **target** or `avikala parse` produced); and a **recording** (files, for samples, tests and the demo). A fourth source that submits to a target's job API can be added later without touching the browser code; it is out of this milestone (question 1). | 14.3, 14.5, 14.11 |
| C303 | **The pipeline tells what it reads as it goes.** `Pipeline.parse` takes an optional observer, called with: the document opened (its pages and sizes), a page laid out (its **regions**, with the IDs their **elements** will have), an element read or failed, a page done. IDs are already fixed by page and position. What the events hold is what the final result holds, but for the type of an element: the one told when its page is laid out is provisional, and the one told when the element is done holds. Without an observer nothing changes. *Rejected:* calling the pipeline once for each page, which would lose the shared limits on requests and page images, and split a document's checks. | 14.4, 14.5 |
| C304 | **The browser asks, the server does not push.** While a document is being read, the page asks every 500 ms for what changed since the revision it has, and stops when reading ends. *Rejected:* server-sent events and WebSockets: `EventSource` cannot send the token's header (C313), and a stream needs its own reconnecting. Half a second is little beside the time a page takes. | 14.5 |
| C305 | **Documents are opened only in processes of their own.** The server process never decodes a document. One process renders pages for the screen; another runs the parse. Both cap themselves as the checker and the **parse process** do (`process_caps`), have a time limit for each page, and for each step of a parse on the document itself, the wait for the engine apart, and are ended and replaced when they pass it, so that a document can fail but cannot stop the app. macOS refuses the cap on address space, as `process_caps` records, so there the time limits are what holds; the documents say so. One document is read at a time and the others wait, since the local engine is the bottleneck. | 14.2, 14.3, 14.5 |
| C306 | **Page pictures come from our own renderer**, `Document.render`: the code that made the image layout detection saw, with PDF rotation, crop boxes and image orientation applied. So a box fits exactly, for turned pages as well, and PDF and image documents take one path. The picture is asked for at the width the screen needs, up to the 200 DPI and the long side the pipeline uses. JPEG at quality 90 without colour subsampling to begin with; 14.3 compares it with PNG at 200 % zoom on a scan and on small print, and keeps the better. *Rejected:* **rendering the PDF in the browser** (PDF.js, Apache-2.0): a second PDF engine that can place or draw a page differently, about 37 MB unpacked from npm, a hostile file parsed inside the web page, and nothing gained for image documents. | 14.3 |
| C307 | **Boxes are an SVG laid over the picture**, whose coordinates are the fractions `result.v1` gives (`viewBox="0 0 1 1"`), with outlines that keep their width at every zoom. No box is computed in pixels, so none can drift, and no inline style is needed (C312). | 14.3 |
| C308 | **The browser code: plain JavaScript modules, plain CSS, two small vendored libraries, no build step** (question 2). *lit-html* 3.3.3 (BSD-3-Clause; about 12 KB with the parts used, no dependency) keeps the page in step with its state and writes document text as text. *Temml* 0.14.1 (MIT; 169 KB) draws formulas (C311) and is loaded at the first one. Types are written as JSDoc and checked in strict mode by TypeScript 7.1.2 (Apache-2.0); Biome 2.6.12 (MIT or Apache-2.0) formats and lints; both only when developing. *Why:* the files in the repository are the files the browser runs, so a checkout works without Node, there is no bundle to rebuild or to trust, and the browser's own modules, CSS nesting and custom properties will still work in ten years. *Rejected:* **React, Svelte or Preact with a bundler**, sound tools that would put a compiler, a lock of many packages and a built copy between the source and what runs; **htm**, which gives Preact templates without a build, last released in 2022; **no library**, which leaves hand-written updating of a large page, where mistakes hide; **Gradio or Streamlit**, whose ready-made look and page model cannot give the linking and the speed asked for. If the app outgrows this, the interface stays and the browser code can be rewritten alone. | all |
| C309 | **It ships as a Python package of its own**, `clients/app/`, distribution `avikala-app`, package `avikala_app`, a member of the uv workspace beside the MCP tool, with the browser's files as package data. It depends on `avikala`, Starlette (1.11.2) and uvicorn (0.58.0), both BSD-3-Clause and already in `uv.lock`, so it adds no Python package to what the project ships. `avikala app` in the pipeline's command starts it, and says how to install it where it is missing. *Rejected:* putting it into `core/`, which every image installs. The owner agreed on 28 December 2026 to publish the packages (#249), this one as the extra `app` of `avikala` ([Publishing to PyPI](../docs/publishing.md)); until the first upload it is installed from the repository, or run from a checkout. | 14.2 |
| C310 | **Text from a document is data, never markup.** The server sends an element as *blocks* ("The shapes", below): text as runs of text and of math (the pipeline's own rule for [which text is math](../docs/pipeline.md#which-text-is-math)), a table as a grid of cells with their spans and text, a formula as its LaTeX. The browser builds its own elements around them. **Tables, HTML and Markdown alike, are read by one function**, `read_table` of #251 (pull request #281), which resolves spans, is bounded in size and gives `None` for what it cannot read; such a table is shown as its text, saying so. No HTML, Markdown or SVG from a document is ever parsed by the browser, so there is nothing to sanitise and no sanitiser to keep current. The Markdown view shows the source as text. **Every string of a result is treated so**, in a result opened from a file above all: an element's ID, its layout label and its error message too. None becomes the ID, name, class or address of something in the web page, or part of a path: the browser code numbers what it builds by page and position. Text is set apart by direction (`dir="auto"`, isolated), and invisible control characters that reverse the order of text are shown as marks, since they can make a number look like another. *Rejected:* rendering the Markdown to HTML and cleaning it; `_table_html`, which gives a cleaned string of HTML and no cells. | 14.3, 14.6 |
| C311 | **Formulas as MathML**, made by Temml with `trust: false`, a limit on expansion (`maxExpand`) and on size (`maxSize`), and an error shown as the LaTeX source beside a word that it could not be drawn. MathML is read by screen readers. Temml sets its styles through the element's `style` object, which the policy of C312 allows, but for two commands, `\pmb` and `\sideset`, which write a `style` attribute that it blocks. Both are taken out through Temml's own `macros` option: `\pmb` becomes `\boldsymbol`, which draws the same symbols in bold, and `\sideset` is refused, so that such a formula shows its source. The policy stays as it is. *Rejected:* allowing the two styles by hash, which needs `'unsafe-hashes'`; changing Temml's tree before it is drawn, which uses calls its author says may change; patching the vendored file. *Rejected for now:* KaTeX 0.19.4 (MIT; 273 KB, and 296 KB of fonts), which looks the same in every browser. Temml's README says that Chromium draws some symbols badly with system math fonts, so 14.1 showed both on real formulas; the owner chose Temml on 2026-12-27. | 14.1, 14.6 |
| C312 | **A strict content security policy**, sent with every answer: `default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' blob:; font-src 'self'; connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'; require-trusted-types-for 'script'; trusted-types lit-html`. No inline script or style, no `eval`. The last two make the browser itself refuse a string where markup is expected, in every current browser since February 2026; lit-html's policy is the only one named, and a test fails if our code uses `unsafeHTML`, `innerHTML` or their like. With it go `nosniff`, `no-referrer`, and same-origin opener and resource policies. | 14.2 |
| C313 | **Other web sites and other users cannot reach the server.** It listens on `127.0.0.1` only, with no option for another address. It answers only when `Host` is its own address and port, which defeats a web site that points its name at this computer; refuses a call to `/api` that has an `Origin` other than its own or a `Sec-Fetch-Site` other than `same-origin`, so that a page on another port of this computer, which a browser counts as the same *site*, is refused too; and sends no CORS header. The page's own files can be asked for by anybody on the machine, and hold nothing. Every call but the page's own files needs a random 256-bit token, made at each start and sent as a header. The browser gets it in the fragment of the address, which is never sent to a server or in a referrer, takes it out of the address bar and keeps it for the tab. It is opened through a file only the user can read, so that the token is in no process list. *Rejected:* a cookie, which every other server on the same machine would receive, as cookies do not tell ports apart. Page pictures are therefore fetched with the header and shown from memory. | 14.2 |
| C314 | **Nothing is sent out, and a test proves it.** The one host the app may contact is the engine. An engine that is not on this computer is refused unless the command is given `--remote-engine`, and the app then says all the time, beside the document, that pictures of its regions go to that host: the engine of this start wherever the document is being read or can be read again, and the one it was sent to where that is another. No update check, no usage figures, no font, no link that opens by itself. The exit test runs the whole journey on Linux in a network namespace that has only a loopback interface, and again with a browser that records every request; `ORT_DISABLE_TELEMETRY=1` is set as everywhere. Where no engine was named, what listens at the default address is read with only if its `/v1/models` names the model of the profile, by its name or another of its names; no page goes to it before that, and it is asked again as each reading begins. Anything else there is sent none: the app starts the engine installed on this computer, or, with none, says that something else listens there. Where a document is read by an engine of this computer that the app did not start, the page says so once. | 14.2, 14.5, 14.12 |
| C315 | **What is kept, and where** (question 3). Each document has a folder of its own, named by its content's hash, under one the user can set (`AVIKALA_APP_DIR`; `~/.local/share/avikala/app` otherwise), readable by the user alone: the document, the result, its parse report, its findings, its **corrections**. They stay until the user deletes them, one or all, in the app; `--forget` keeps everything in a temporary folder that is removed at the end. The document's file name is only ever shown, never used as a path. What was read before a stop or a crash is kept and shown as unfinished. A document that is read again shows what was read before until the new reading has laid out a page. Two apps may use one folder: a document that one is reading, or has waiting, the other only shows. Before it changes anything of a document an app looks at the folder again, writes nothing of one that another holds, and answers 409. | 14.5, 14.8 |
| C316 | **Findings have one shape, whoever makes them.** A **finding** names its check, its page unless it is about the whole document, the element, rows and columns if it has them, a reason in words, what was found and expected where that means something, and its kind, one of four: *failed*, *doubtful*, *does not add up*, *could not be judged*. The last is a check's answer about one place, such as a total whose cell cannot be read. It claims nothing, so it is drawn more quietly, is counted in the overview, and is left out of stepping through the marks unless the person asks for it. It is another thing than a check that could not run at all, which the overview names. Where one check could not judge many places for ordinary reasons, as a lost column in small tables, those places are said once for the document under what was checked, with no mark at each: none is stepped to, a place that a person would expect to have been judged, or whose rule is not known, is named there, and the rest open from the line. With such places, "no problem found" is said only of what was checked. Checks plug in behind one small interface, and the app is built and tested with made-up findings, so nothing but the second part of 14.9 waits for a check ("What waits for other issues", below). It never says "correct", only "no problem found". The app makes the findings of the kind *failed* itself, from the failed elements: a result's `findings` have the other three kinds. | 14.1, 14.7, 14.9 |
| C317 | **Corrections are a file of their own**, `corrections.json`, with a schema in the app's package: the document's and the result's hashes, and for each correction of what was read its place (the element, the block, and the row and column for a cell), what was read, what the person put, and when. Marking a finding as looked at and right is one too. The result is never written again. A document read again keeps its old corrections beside the old result; none is carried over silently, and the document lists them, with their pages, until the person closes the list. What can be corrected is text, a table's cell, a table's caption (it holds what was written ahead of the table, so it can hold figures) and a formula's LaTeX, and **a row that was lost can be added** (the owner, 2026-12-27: without it a lost row can be found and not put right); boxes, order and types cannot. | 14.8 |
| C318 | **Downloads.** *JSON* is the result as read, valid `result.v1`, with the corrections as a second file, so that what a machine read and what a person wrote are never mixed. *Markdown* and *Excel* have the corrections in them if there are any, or are as read on request, and say which; as read holds nothing a person typed; Excel has a sheet that lists every finding and every correction with its page. Excel is made by the export of #253 and offered once that is merged, Markdown by the pipeline's own writer. File names are cleaned of control characters and path parts. | 14.9 |
| C319 | **The design's direction and bar** are in the section "Design". The drawing itself is 14.1's. | 14.1 |
| C320 | **Accessible to WCAG 2.2 AA.** Every action works by keyboard, by pointer without dragging, and with a screen reader. The list of what was read is what a keyboard and a screen reader go through; the boxes on the picture are its mirror, not forty more stops on the way. Single-letter shortcuts can be turned off (criterion 2.1.4). | all, 14.10 |
| C321 | **A document of 500 pages stays smooth.** The web page keeps a frame of the right height for every page of the document, as sizes are known from the start, and fills in only those near the screen. *Counts, held by CI*, which do not depend on the machine: wherever one is in the document, at most 12 page pictures and 8,000 DOM nodes in the web page; a picture let go of is released, so that pictures made less pictures released never passes 12. *Times, measured on a developer's machine and recorded with it*, in a visible Chromium window of 1280 × 800 on a 60 Hz screen, as targets chosen now and not measured: from opening a document already read to its first picture decoded, 1 s; from the key press that jumps to page 400 to its text in the web page 300 ms and to its picture decoded 1 s, each the median of ten; while a script scrolls from page 200 to page 300 at three pages a second, 95 % of the intervals between animation frames at most 20 ms. As pages off the screen are not in the web page, the browser's own search cannot find them, so the app has a search over the whole document. | 14.3, 14.10 |
| C322 | **Tests need no model and no network.** Python tests as everywhere, with coverage. Pure browser code with Node's own test runner. A browser through Playwright for Python 1.66.1 (Apache-2.0): Chromium on every change that can affect the app, WebKit and Firefox on `main`. axe-core 4.14.1 (MPL-2.0, unmodified, in tests only) for accessibility. Recordings feed them, and where a document has to be read, the real layout model, whose weights CI keeps, with a stand-in engine of the tests' own (14.5). Screenshots of every state, in both themes and at three widths, are kept with each CI run for the reviewer to look at; they are not compared pixel by pixel, which fails on font changes and teaches people to accept new ones. That boxes fit is asserted by geometry instead (14.3). A CI job `app`, required by `ci-ok`, skipped when the change cannot affect it (`scripts/ci_jobs.py`). *Rejected:* the `pytest-playwright` plugin, which brings `text-unidecode` (Artistic License or GPL); its fixtures are a few lines of ours. | 14.2 onward |
| C323 | **The public demo is the same browser code with recordings instead of a server** (question 6): static files under `demo/` of the docs site, on GitHub Pages, which needs no new account and already has a deployment that waits for the owner's approval. The page finds recordings beside it, offers no upload, and keeps corrections in the tab only, saying so. GitHub Pages lets nobody set headers, so the policy of C312 goes into the page; `frame-ancestors` is not supported there, and the page holds nothing that a frame could steal. The docs site's own check reads HTML and CSS only, so that the demo asks nothing of another host is held by a browser test of its own. Every sample is a document of our own making, and what is shown was really read, with the recogniser, its revision and the engine named. Building it is 14.11; publishing it is the owner's separate decision. | 14.11 |
| C324 | **Records.** ADR 0012 for C301. `NOTICE` for each vendored library, whose files are kept byte for byte beside their licence, with a test that compares them with the versions in the lock file of the browser code's development tools, so that Dependabot sees them. The reference has no interface for people, so the app gets a row in `docs/deviations.md`. | 14.2, 14.12 |
| C325 | **A whole page read at once is shown simply, and not left out.** A **single-stage** recogniser gives one element for each page, of type `other`, with the page's Markdown and no boxes. The server splits it into blocks, tables by `read_table` and the rest by blank lines, a line that starts as a Markdown heading being a text with its `heading` level and without its marks, and marks the element `whole_page`. The text side shows the blocks as it shows any; choosing one chooses the page, and a line says that this reading gives no places on the page. A block or a table's cell can be corrected. The table checks do not look into such text, and the overview says so. *Rejected:* leaving such results out, as `--shape single-stage` is a setting of the same command and recognisers of that kind are candidates; guessing places on the page. | 14.1, 14.3, 14.6 |

### Questions for the owner

None blocks 14.1, whose own end is the owner's answer to the design. Each says when its answer is needed.

1. **Where the app gets its data** (C301, C302; before 14.2). Recommended: a small local server of its own around the library, with the contract unchanged in this milestone, and results of any target opened as files. Submitting to a target's job API waits until somebody runs a target for people who would use the app with it. If agreed, `plans/01-decisions.md` gains a row, in 14.2: *"People's access: a web app, first on one's own computer over the library, then a public demo of documents read beforehand. It has a local server and an interface of its own; the contract does not change for it."* The alternative: add the job API as a source now, about 3 to 4 hours more, with no pages appearing as they are read.
2. **JavaScript as a third language** (C308; before 14.2). D11 names Rust and Python, D30 their tools. Recommended: add to D11 "JavaScript for the app's pages, in the browser only", and to D30 "type-checked by TypeScript, formatted by Biome, tested by Node's own runner; needed to change the app, not to run it".
3. **Keep documents until they are deleted** (C315; before 14.5). Recommended: yes, on this computer, readable by its user alone, with a clear way to delete one or all, because reading fifty pages on a laptop takes long and corrections are work nobody wants to do twice. The alternative: forget everything when the app closes, with keeping as a choice.
4. **The size of a document in the app** (before 14.5). The contract's limit is 10 MiB (D8, for the job store). The library allows its caller another limit, but the breakdown of milestone 5 allows no command to set one (C117). Recommended: 100 MiB for documents read on one's own computer, since a scanned report is often over 10 MiB, with the page limit of 500 unchanged. The command `avikala parse`, the worker and the API keep theirs.
5. **ADR 0005: browsers that run only in tests** (C322; before 14.2). The browser builds that Playwright downloads carry parts under the LGPL. The amendment on tools run only to measure covers Playwright's Chromium for a benchmark's tests, not this use. Recommended: a short amendment in 14.2, on the same terms: a tool run only to test is allowed when its licence permits the use, its version is pinned, and it is neither shipped nor redistributed. Fonts are a separate matter: the app uses the reader's system fonts unless 14.1 shows that one is worth adding, and then 14.1 asks, with its licence (most open fonts are under the OFL-1.1, which ADR 0005 does not name). *Answered on 2026-12-27:* two typefaces, both under the OFL-1.1, with an amendment in 14.1.
6. **Where the demo will live** (C323; before 14.11). Recommended: `demo/` on the docs site. The alternative is a host that lets us set headers, with an account to look after.
7. **What the milestone waits for** (before 14.12). #251, #253 and #258 are features of the plan in #266, built there and in no milestone on purpose. Recommended: the milestone closes with all three in the app, since the financial check and the Excel file were agreed, and agreeing this means that #253 and #258 are built by then. Every other task, and the app without those two, goes ahead whatever happens to them. If they are late or do not prove themselves, the owner can let the milestone close without them, and the second part of 14.9 becomes an issue of its own. #254 (comparing with the picture) is a trial that may fail, so the milestone does not wait for it: its marks have their place, and appear if it proves its worth. The public launch waits for #239, #240 and #244 in any case.
8. **Its place in the plan** (this pull request). Recommended: the end of track A, which uses no GPU, current now beside milestone 12, whose last tasks wait for January; milestone 13, the showcase, comes after it.

## What the contract lacks, and what is needed when

The contract (`openapi.yaml` 1.2.0, `result.v1` 1.0.0) changes in **nothing** for this milestone. For the record, what an app over a target's job API would miss:

| The app wants | In the contract today | How this milestone does it | A change of the contract |
|---|---|---|---|
| Progress by page | `queued`, `running`, finished | The library's observer (C303) | Useful once the job API is a source: optional `pages_total` and `pages_done` on a job, additive, 1.3.0 |
| Results of a page before the end | None: the result comes whole | The same | Not needed, unless progress alone proves too little |
| The page's picture | None | Our renderer, from the document the person has (C306) | Not needed: whoever submits a document has it |
| Findings | Only a failed element's `error` | Made beside the result (C316) | Wanted by #251 for every client: a new optional field, `result.v1` 1.1.0. **Settled on 2026-12-28:** two optional lists, `findings` and `checks`, `openapi.yaml` 1.3.0 ([ADR 0015](../docs/adr/0015-a-doubt-is-a-finding-not-a-failed-element.md)); #346's check is the first to write them, and the totals' checks of #251 do not yet |
| Corrections | None | A file of its own (C317) | Not needed: they are a person's, not a job's |
| A list of jobs | None, on purpose: a job ID is what gives access | The app's own folder (C315) | Not needed |
| Why a document is refused | `code` and `detail` | The same codes from the library | None |

## What waits for other issues, and what does not

#251, #253 and #258 are built as features of #266, in no milestone on purpose, by another line of work. What the app asks of each is named here, and is used in one module only (`content.py`, `downloads.py`, `findings.py`), so that a change of theirs is a change of one file.

| From | What it brings | Until then |
|---|---|---|
| #239 | An empty answer over ink becomes a failed element | 14.4 changes the same file, so it starts after it. The app shows failed elements from 14.3 |
| #251, in pull request #281 (open, not yet reviewed, so names may change) | `read_table(text, text_format)` gives a table's grid, from HTML or Markdown. `check_result(result)` and `check_table(table)` give findings (a row's length, a header, a table cut off, two numbers in one cell, a total that does not add up) and, for each stated total, `holds`, `does_not_hold` or `not_judged` with why | 14.3 shows a table as its text. 14.6 needs `read_table` alone: if #281 is still open then, its `table_grid.py`, which uses none of the checks, goes to `main` first in a pull request of its own. 14.7 takes the checks when they are merged and has the made-up findings until then. The first four reasons are *doubtful*, the fifth *does not add up*, `not_judged` is *could not be judged*, and `holds` is no finding |
| #253 | The Excel export. **The app needs a library function**, not only an option of the command: it takes tables as #251's `Table` values, each with its element, page and box, and rows for further sheets, and writes to a binary stream; whatever starts like a formula is written as text on every sheet. Tables and not a result, so that corrected ones can be given | The button is not shown. There is no dummy file. The second part of 14.9 adds it |
| #258 | The financial check. **The app needs a library function** that takes a document's tables in the same form and gives, for each rule, the answer (`holds`, `does_not_hold`, `not_judged`), the element, row and column, the figures stated and worked out, and the reason in words; and for a statement its opening and closing balances with the sums paid in and out, which the design shows | Made-up findings in the samples, and #251's stated totals, which show real sums that do not add up without it. The second part of 14.9 adds it |
| #254 | Doubt from the picture, and perhaps `confidence` | Marks of the kind *doubtful* come from #251's structure checks. The app shows no confidence figure until #254 says that one means something |
| #255 | A short report for each document | The app's own overview of findings; it takes over #255's wording if that is there first |
| #250 | Our own pages of known failures | The app's samples are made in the same way and can join them |

**A limit to know from the start.** Recognisers give a box for a table, not for each cell. So a sum that does not add up is shown by the table's box on the page, the row and column named in words, and the cell itself marked in the table beside it. A box for a cell is an open question of #253 and not in this milestone.

## Design

The direction as the owner answered it on 2026-12-27. [`clients/app/DESIGN.md`](../clients/app/DESIGN.md) is the record of it, with the tokens and the parts; this section is what it was drawn from, brought in line.

**Who uses it, and in what state of mind.**
- *Somebody who needs the figures*: a bookkeeper, an analyst, a person with a stack of statements. Careful, a little tired, distrustful of machines for good reason. The question is always the same: "can I use this number?" They are here to finish.
- *Somebody who judges the reader*: a developer with five minutes and their worst scan. They look for where it breaks, and respect being shown.
- *We, testing*: many documents, quick comparisons, the element's ID and the exact reason at hand.

**The idea: the page is the evidence.** The page picture and the text beside it are the interface; everything else steps back. The one memorable thing is the link between the two: point at a figure on either side and its other half answers at once, however far away. Spend the care there.

**Two views of one document.** *Side by side*, which opens first: the page left, what was read right, and a ribbon that ties a part to its place. *One at a time*: only the places that need a look, each with the page's picture right above what was read. A switch leads from one to the other, and the place and the corrections go along.

**Tone.** Calm, exact and candid, like a good proofreader. Plain words, sentence case. It says what happened and what to do: "Row 7 and the total differ by 90.00", not "Validation error". It never celebrates and never claims that something is correct.

**The look: an editor's desk.** A magazine's voice, large and sure, on white paper: a red pencil for what does not add up, a highlighter for doubt, what was not read blacked out, a blue pencil for corrections. **Not this:** the README's warm paper, as a tinted ground would change how a scan looks; a dashboard of equal cards, a purple gradient, a chat box, or a badge with a percentage nobody can explain.

| Part | Direction | The bar |
|---|---|---|
| Colour | Neutral greys without a tint, so that the page is the only thing with a colour of its own. Colour is kept for meaning: *selected*, *failed*, *doubtful*, *does not add up*, *could not be judged* (the quietest), *corrected*. Green is not used to say "right" | Each meaning has also a shape of outline, a sign and a word, and is told apart in greyscale and with the common colour-vision deficiencies. Text 4.5:1, outlines and signs 3:1, on white paper and on a dark scan |
| Light and dark | Both designed, following the system, with a switch. The page picture is never inverted | Every state looked at in both |
| Type | Atkinson Hyperlegible Next for what was read and for every control, as its 0 and O, 1 and l cannot be mistaken; Redaction for names, headlines and page numbers, never for a sentence with a figure, as its 1 looks like an I. Figures of equal width in columns. What was read is set for reading, not to imitate the page | 16 px for reading, tables included, but 13 px for a table on a phone, where its figures must fit side by side; lines under 80 characters, a scale of few steps |
| Layout | The page left, what was read right, a divider that moves by pointer, keyboard and button; pages in a strip; the marks in a list that can be put away | At 1280 px both sides are readable without zooming |
| Motion | One moment: regions appear on the page as they are found and fill with text as they are read. Otherwise only what answers an action | Under 200 ms, nothing that loops while one reads, and none of it with `prefers-reduced-motion` |
| Small screens | Below about 900 px one side at a time, with a switch that keeps the place | Works at 320 CSS px without sideways scrolling, but for wide tables, which scroll in their own frame |
| Keyboard | Next and previous mark, page and element; show on the page; correct; accept; undo; search; a list of the keys | A document is worked through without a pointer; the focus is always visible and never covered; targets at least 24 px |
| Speed | It answers at once and never jumps: every page has its place before it is there | C321 |

**States to design**, each with its words: nothing opened yet (a place to drop a file, the samples, whether an engine is there); no engine, with the command that starts one; waiting for its turn; opening; being read, with pages done, under way and to come; a page that failed; stopped by the person; a blank page; read with nothing found; read with marks; every mark dealt with; a document refused (too large, too many pages, needs a password, not a PDF or image); a file no longer there; an engine on another computer; a corrected element, before and after; a total that could not be judged; a page read whole, with no places on it (C325); a very wide table; a turned page; 500 pages; text that runs from right to left.

There are no charts. A figure such as "3 of 50 pages need a look" is a sentence.

## The app's interface

Between the browser and the local server; internal, versioned with the package, and free to change with it. Defined once as Pydantic models in `avikala_app`, against which the sample data is validated and the browser's types are checked. Every call carries the token (C313). A recording is the same answers as files.

| Call | What it is for |
|---|---|
| `GET /api/state` | The version, the limits, whether the engine answers and whether it is on this computer |
| `GET /api/engine` | Where the engine is and whether that is this computer, said without asking it: what a document that is looked at needs |
| `GET /api/documents` | The documents kept here, with their state, and for one a person has changed or answered, how many places of each (`corrected`) |
| `POST /api/documents` | Take a document, as the request's body; its name in a header. One that was stopped or failed and has changes is not read again by this: the answer says how many there are, for the page to ask |
| `GET /api/documents/{id}?since={revision}` | State, pages with their sizes and states, the count of findings by kind, and which pages changed |
| `GET /api/documents/{id}/pages/{n}` | The page's elements as data (C310), and its findings |
| `GET /api/documents/{id}/pages/{n}/image?width={px}` | The page's picture |
| `GET /api/documents/{id}/search?q={text}` | Where a text is in the document |
| `GET /api/documents/{id}/corrections` | The corrections as they are kept, an empty file where there are none |
| `PUT /api/documents/{id}/corrections` | The corrections; refused if another tab saved in between |
| `GET /api/documents/{id}/corrections/earlier`, `POST .../earlier/close` | The changes of earlier readings that the one shown does not have, each with its page and the element's type; close that list |
| `POST /api/documents/{id}/stop`, `DELETE /api/documents/{id}` | Stop reading; delete everything kept of it |
| `POST /api/documents/{id}/read`, `DELETE /api/documents` | Read it again from the start; delete every document and all that is kept of any |
| `GET /api/documents/{id}/downloads`, `.../downloads/{kind}` | What there is to take, and what the files say of it; `markdown`, `json`, `corrections`, `xlsx`, `csv` |
| `GET /api/documents/{id}/corrections/checked` | The tables that were changed, checked again |

## The shapes

What the calls above carry, field by field. 14.1 writes its samples in them, 14.3 defines them as the Pydantic models, and from then on the models are the record. As in the contract, a field that does not apply is absent, never null; and the browser ignores a field it does not know. Pages, blocks, rows and columns are counted from 1. A box is `[x0, y0, x1, y1]` in fractions of the page, as in `result.v1`.

**A document**, `GET /api/documents/{id}`, and `document.json` in a recording:

```json
{
  "id": "9f2c6b1e",
  "name": "statement-march.pdf",
  "source": "recording",
  "made_up": true,
  "state": "reading",
  "revision": 41,
  "changed": [2],
  "read_by": {"recogniser": "none: written by hand", "shape": "two-stage"},
  "pages": [
    {"number": 1, "width": 595, "height": 842, "unit": "point", "state": "done"},
    {"number": 2, "width": 595, "height": 842, "unit": "point", "state": "reading"},
    {"number": 3, "width": 842, "height": 595, "unit": "point", "state": "waiting"}
  ],
  "findings": {"failed": 1, "doubtful": 1, "does_not_add_up": 1, "could_not_be_judged": 1},
  "checks": [
    {"id": "tables", "name": "Shape and stated totals of tables", "state": "done"},
    {"id": "statement", "name": "Balances of a statement", "state": "could_not_run", "why": "No opening balance was found."}
  ]
}
```

- `source`: `library`, `opened` or `recording`. `state`: `waiting`, `opening`, `reading`, `finished`, `stopped`, `failed`; a failed one has `error`, with the contract's `code` and a `message`. A page's `state`: `waiting`, `reading`, `done`, `failed`.
- Beside the contract's codes the app has its own: for a result opened with its document (`result_too_large`, `result_invalid`, `result_mismatch`), and for a reading that cannot run on this computer (`no_engine`, `engine_not_answering`, `engine_stopped`, `engine_wrong_model`, `engine_not_started`, `layout_model_missing`). An `error` may also have `command`, what to run in a terminal to put it right.
- A page is `failed` when it was not read and no reading is going to read it: every page not done once a reading has stopped or failed. No event tells of one page failing, as a page that cannot be drawn fails the parse, and an element that fails has a status of its own.
- What was found and not read because a reading ended is no failure of its own: it keeps the status `waiting`, is not counted among the `failed`, and is counted as `parts_not_read` in the document; a `failed` page of which something was read has `in_part`, and the list counts those as `pages_in_part`. So a part that was on its way as the engine stopped is not read, and not failed: a failed one is told once the engine has answered.
- A stopped document has `stopped_by`: `person`, or `app` where the app was ended or killed. One being read while the app starts its own engine has `engine_starting`. The `read_by` of one read by an engine of this computer that the app did not start has `engine_at`, its host. One read, or being read, by an engine on another computer has `sent_to`, the host that pictures of its parts go to. In the list, a document read here also has `pages_read`, and `stopped_by`. Once its reading has ended, to the end or not, the checks run on what was read, and its findings and checks arrive with its end; while it is read it has no checks, and its `findings` count only the parts that failed. Of one not read to its end no check is `done`.
- `changed`: the pages that changed after the revision asked for; all of them when none was given.
- `made_up` is there and true only for samples written by hand.

**A page**, `GET /api/documents/{id}/pages/{n}`, and `pages/{n}.json` with its picture `pages/{n}.png` or `.webp` in a recording:

```json
{
  "number": 1,
  "elements": [
    {
      "id": "p1-1", "type": "section_heading", "label": "paragraph_title",
      "box": [0.08, 0.06, 0.52, 0.09], "status": "succeeded",
      "blocks": [{"kind": "text", "runs": [{"text": "Account statement, March"}]}]
    },
    {
      "id": "p1-2", "type": "paragraph", "label": "text",
      "box": [0.08, 0.11, 0.92, 0.16], "status": "succeeded",
      "blocks": [{"kind": "text", "runs": [{"text": "Interest is worked out as "}, {"math": "r = p/12"}, {"text": " each month."}]}]
    },
    {
      "id": "p1-3", "type": "table", "label": "table",
      "box": [0.08, 0.20, 0.92, 0.61], "status": "succeeded",
      "blocks": [
        {
          "kind": "table",
          "table": {
            "rows": 4, "columns": 3, "header_rows": 1, "caption": "March",
            "cells": [
              {"row": 1, "column": 1, "text": "Date", "header": true},
              {"row": 1, "column": 2, "text": "Entry", "header": true},
              {"row": 1, "column": 3, "text": "Amount", "header": true},
              {"row": 2, "column": 1, "text": "3 March"},
              {"row": 2, "column": 2, "text": "Rent"},
              {"row": 2, "column": 3, "text": "850.00"},
              {"row": 3, "column": 1, "text": "9 March"},
              {"row": 3, "column": 2, "text": "Paper"},
              {"row": 3, "column": 3, "text": "24.50"},
              {"row": 4, "column": 1, "text": "Total", "column_span": 2},
              {"row": 4, "column": 3, "text": "964.50"}
            ]
          }
        }
      ]
    },
    {
      "id": "p1-4", "type": "paragraph", "label": "text",
      "box": [0.08, 0.66, 0.92, 0.72], "status": "failed",
      "error": "the answer was cut off at the token limit", "blocks": []
    }
  ],
  "findings": []
}
```

- An element's `status`: `waiting` (its region is found and not yet read, so `blocks` is empty), `succeeded`, `failed`. `type` is that of `result.v1`; `label` is its `layout_label`.
- A block's `kind`: `text` (`runs`, each with `text` or `math`; in a page read whole also `heading`, from 1 to 6, for a heading, whose `#` marks are then not in the runs; and `source`, the text as read, where the runs with `$` around their math are not it, since a correction is made in the source form), `code` (`text`), `formula` (`latex`), `table` (`table`), or `source` (`text` as read, and `why` it is shown so, such as a table that cannot be read as a grid). An element with nothing to read, such as a figure, has no block. An element read by itself has one.
- In a cell `row_span` and `column_span` are left out when 1, and `header` when false.
- A page read whole (C325) has one element with `"whole_page": true`, `"type": "other"`, the box `[0, 0, 1, 1]` and a block for each of its parts, in order.

**Findings**, in the page's answer; the page's is the full list, the document's the counts:

```json
[
  {
    "id": "f1", "check": "tables", "kind": "does_not_add_up",
    "page": 1, "element": "p1-3", "block": 1, "rows": [4], "columns": [3],
    "reason": "The total in row 4 is 964.50, and the rows above add up to 874.50. The document may itself be wrong, or a figure may have been misread.",
    "found": "964.50", "expected": "874.50"
  },
  {
    "id": "f2", "check": "reading", "kind": "failed",
    "page": 1, "element": "p1-4",
    "reason": "This part could not be read: the answer was cut off."
  },
  {
    "id": "f3", "check": "statement", "kind": "could_not_be_judged",
    "page": 1, "element": "p1-3", "block": 1, "rows": [4],
    "reason": "The closing balance is not on this page, so it was not compared."
  }
]
```

- `kind`: `failed`, `doubtful`, `does_not_add_up`, `could_not_be_judged`. `id` stays the same when the check runs again and finds the same thing. A finding with no `element` is about the page. `missing_above: true`, set by whoever makes the finding and left out otherwise, says that a row may be missing above the first of its `rows`.

**Corrections**, `corrections.json`, and the body of the `PUT`:

```json
{
  "schema_version": "1.0.0",
  "document": "sha256:9f2c6b1e…",
  "result": "sha256:41d0c7aa…",
  "revision": 3,
  "corrections": [
    {
      "place": {"element": "p1-3", "block": 1, "row": 4, "column": 3},
      "read": "964.50", "now": "874.50", "at": "2027-01-05T10:12:00Z"
    },
    {
      "row_added": {"id": "a1", "element": "p1-3", "block": 1, "before": 4},
      "now": ["12 March", "Ink", "18.20"], "at": "2027-01-05T10:12:40Z"
    },
    {"finding": "f2", "looked_at": true, "at": "2027-01-05T10:13:10Z"}
  ]
}
```

- A correction has a `place`, a `row_added` or a `finding`. An added row stands before the row `before` of the table as it was read, or after its last if that is one more than there are; `now` then has a text for each column, and rows added before the same one stand in the order of the file. `before` is never a header row. The rows that were read keep their numbers, always: in a place, in a finding, and when a check runs again. An added row has an `id` instead, unique in the file and made by chance, so that two windows cannot give the same one, and a finding about it names it in `rows_added`, a list of such ids beside `rows`. A cell is named by the row and column where it starts, whatever of the table is shown. In a place, `row` and `column` go together and are left out for a text or a formula, and for a table's caption, whose place is the table's block as a whole. `read` and `now` are plain text: a text with math in it is corrected in its source form, as `result.v1` has it.
- The file says how things stand, and is no history. A cell corrected twice has one entry. An added row is changed by giving its entry another `now`, and removed by leaving the entry out; it has no `read`, as nothing was read there. Undo and redo are the browser's, and end with the session.
- The server answers the `PUT` with the new `revision`. From 14.9 on the browser then asks for the changed tables to be checked again (`.../corrections/checked`), so that a save does not wait for a check. The findings of the result as read are kept as they were.
- `revision` is the one the browser last saw; the server refuses an older one, so that a second tab cannot overwrite a newer file unseen.
- `sends`, absent in a file never saved, holds the IDs of the last saves (at most 32), which the browser adds to and the server keeps as it is: where an answer is lost, the browser asks for the file and knows by it whether its save was written, and so what another window saved since.
- A save of a document that is deleted while it is under way is refused, and nothing is made anew for it. A call about the corrections of a document deleted since the app started answers 410, and `GET /api/documents` names such IDs in `deleted`; one that is merely not there answers 404.
- Beside `corrections.json` the app keeps `places.json`, the page of each element and finding that the file names, by which the changes of an earlier reading can be listed, and `closed.json`, the revision at which that list was closed. Closing deletes nothing, and a reading that is shown again is listed again once it is left.
- While a document is being read there is nothing to correct: `GET` answers 404 and `PUT` 409. `GET` of one that stopped or failed with nothing read answers 204; where something was changed of the document and what was read cannot be had, it answers 503.
- A call about corrections that is refused answers `error`, why in words, and with a 409 `current`, the file as it is kept, where there is one to give. A save that is answered with a refusal left the file as it was.

**The server's state**, `GET /api/state`: `version`; `limits` (`document_bytes`, `pages`, `result_bytes`); `engine` (`state`: `ready`, `starting` (it answers 503, as while it loads its model), `not_answering`, `none` or `other`, where no engine was named and what listens does not name the model; `host`; `on_this_computer`; `command`, what sets up the local engine where there is none yet; `command_download_bytes`, what that downloads; `starts_itself`, where no engine listens and the app starts the one that is set up for the first document); `keeps`, how long what is taken in is kept (`until_deleted`, or `until_stopped` with `--forget`).

## Where each piece lives

- `clients/app/`: the package `avikala-app`, with `package.json` and its lock for the development tools of the browser code, and `tests/`, those in a browser and the stand-in engine among them.
- `clients/app/src/avikala_app/`: one module for each concern, each with its own routes. `server.py`, `guards.py`, `processes.py` (14.2); `shapes.py`, `content.py`, `pictures.py`, `sources/opened.py`, `sources/recording.py` (14.3); `sources/library.py`, `keep.py` (14.5); `findings.py` (14.7); `corrections.py` (14.8); `downloads.py` (14.9); `search.py` (14.10). 14.6 extends `content.py`, which no task beside it touches.
- `clients/app/src/avikala_app/web/`: `vendor/`, `tokens.css`, `shell.js`, `state.js`, `api.js` (14.2, 14.3), `fonts/` with their licences (14.2), and a folder for each part with its modules and its style file: `page/` and `text/` (14.3), `reading/` (14.5), `table/` and `formula/` (14.6), `marks/` (14.7), `corrections/` (14.8), `downloads/` (14.9), `search/` (14.10). The shell has a named place for each from 14.3 on.
- `clients/app/PRODUCT.md` and `clients/app/DESIGN.md`: who the app is for, and the design as the owner answered it.
- `clients/app/src/avikala_app/samples/` and `clients/app/scripts/make_samples.py`: our own documents and their recordings.
- `core/src/avikala/pipeline/`: the observer (14.4), and the subcommand `app`. Nothing else changes there.
- `docs/app.md`, new and in `mkdocs.yml`'s nav; `docs/adr/0012-the-app-has-a-local-server-of-its-own.md`.
- `justfile`: `app-design` (14.1, gone in 14.3), `app`, `check-app`, `app-browsers`, `app-demo`. `.github/workflows/ci.yml`: the job `app`.
- `services/api/Dockerfile`, `services/worker/Dockerfile`, `.dockerignore`, `scripts/ci_jobs.py`: the new member's manifest (14.2), which `uv sync --locked` reads in both images. Neither image gains the app.
- No change to `contracts/`, or to the code of the API, the worker, the job store, the Modal target or the MCP tool.

## Checked at the source (2026-12-27)

- **Versions, licences and sizes**, from the npm registry's record of each version and the unpacked package: lit-html 3.3.3 (BSD-3-Clause; `lit-html.js` 7,309 bytes, the directive modules used about 5 KB, relative imports only, so no import map; it creates a Trusted Types policy named `lit-html`), Temml 0.14.1 (MIT; `temml.min.js` 169,123 bytes), KaTeX 0.19.4 (MIT; 273,267 bytes, and 296 KB of WOFF2 fonts), Preact 11.3.0 (MIT), htm 3.1.1 (Apache-2.0; April 2022), Svelte 5.63.0 (MIT; 14 dependencies), React 19.3.1 (MIT), PDF.js 6.5.438 (Apache-2.0; 37.6 MB unpacked), TypeScript 7.1.2 (Apache-2.0), Biome 2.6.12 (MIT or Apache-2.0), axe-core 4.14.1 (MPL-2.0). From PyPI: Playwright 1.66.1 (Apache-2.0), Starlette 1.11.2 and uvicorn 0.58.0 (BSD-3-Clause), `python-slugify` 10.0.1, which requires `text-unidecode` 1.3 (Artistic License or GPL).
- **TypeScript 7.1.2 checks JSDoc types in plain JavaScript**: run on a small module with `--checkJs --strict --noEmit`, it reported both planted errors.
- **Temml under the policy of C312**, tried with 0.14.1's `temml.min.js` in Chrome 159 on 24 formulas, each inline and displayed. `trust` is off unless set; `\class` was refused, `\href` is unknown to it, and an endless macro ended at `maxExpand` (1,000 unless set). Styles set through the element's `style` object are applied. In three places it writes a `style` attribute instead, twice for `\sideset` and once for `\pmb`, and the browser blocked each with a `style-src-attr` violation. With `macros: {"\\pmb": "\\boldsymbol{#1}", …}` and `\sideset` sent to a name that does not exist, no formula caused a violation: `\pmb{x}` gave a bold *x*, and `\sideset` ended as an error, for which the app shows the source. Its README names Chromium's trouble with system math fonts.
- **#251's functions**, read in pull request #281 at `01c4cfa`: `table_grid.read_table` reads HTML and pipe tables, resolves spans and counts rows and columns from 0, where its checks count from 1; it is limited to 200,000 characters, 2,000 rows, 200 columns and 20,000 places. `table_check.check_result` does not check the tables inside a whole page's text and lists such elements in `not_read`.
- **The docs site's check** (`scripts/docs_site.py`) reads `.html` and `.css` files, and no JavaScript.
- **Trusted Types** are "Baseline 2026", in the current versions of all major browsers since February 2026 ([MDN](https://developer.mozilla.org/en-US/docs/Web/HTTP/Reference/Headers/Content-Security-Policy/require-trusted-types-for)).
- **WCAG 2.2, criterion 2.1.4** (level A): a shortcut of a single character must be possible to turn off or remap, or work only on the focused component ([W3C](https://www.w3.org/WAI/WCAG22/Understanding/character-key-shortcuts.html)).
- **Rendering a page for the screen** with `Document.render`, once each, on an Apple M6 with macOS 27.3.1 and Python 3.12.16 that was busy with other work, so the times are an order of magnitude and no more: page 250 of a 500-page PDF, made by repeating `core/tests/documents/text-page.pdf`, took 9 to 25 ms at 100 to 200 DPI. Encoding it took 3 to 11 ms as JPEG at quality 88 (125 to 342 KB), 16 to 92 ms as PNG (135 to 306 KB) and 34 to 210 ms as lossless WebP (32 to 71 KB). So nothing has to be rendered ahead or kept on disk, and lossless WebP suits the demo, where size counts and time does not. A page of scanned noise was not measured; 14.3 does.
- **The typefaces of 14.1**, from the npm packages `@fontsource/redaction` 6.0.0 and its cuts 35, 50 and 70, and `@fontsource/atkinson-hyperlegible-next` 6.0.0: both under the SIL Open Font License 1.1, whose text each package holds. The design has their Latin subset only.
- **Not checked, and left to a task:** the licences inside each browser build Playwright downloads (14.2), and that of Temml's own small font file (14.6).

## What it costs

No money. No GPU, no Modal, no new account. On CI one job more, for changes that can affect the app; 14.2 records its time, and the aim is under 6 minutes. Reading a document of one's own on a Mac uses the local engine of milestone 4, a download of about 2.3 GB that the design, the tests and the samples do not need.

## Coverage

| Agreed on 2026-12-27 | Task |
|---|---|
| Drop in a PDF or an image, see pages appear as they are read | 14.4, 14.5 |
| Page left, text right; choosing one shows the other | 14.3, 14.6 |
| Failed and doubtful parts marked with the reason; step through; correct with a click, kept apart | 14.7, 14.8 |
| The financial check, shown on the page | 14.7 and 14.9 for stated totals, with #251; the second part of 14.9, with #258 |
| Download as Excel, Markdown or JSON | 14.9; Excel in its second part, with #253 |
| Runs on one's own computer, nothing leaves it | 14.2, 14.5, exit evidence in 14.12 |
| A public demo with samples read beforehand | 14.11; published on the owner's word |
| A clickable design first, answered by the owner | 14.1 |

**Out of this milestone**, and said so in `docs/app.md`: uploads by strangers, accounts, several people on one document; submitting to a target's job API (question 1); office formats; adding a region that was missed, or changing a box, a type or the reading order; a box for each cell; an interface in other languages than English, though documents may be in any; an installer or a desktop application (#249 is about installing); testing on Windows, where it may work.

---

## 14.0 Write the milestone 14 task breakdown

**Do**
- This file; section 14, the table and the track paragraph of `plans/02-milestones.md`; the four glossary terms; the milestone in `docs/assets/showcase.toml`, then `just readme-figures`.
- Whatever the owner does not agree changes the choices and tasks that depend on it, in this pull request.

**Accept when**
- The owner has agreed this file, C301 to C325 and the questions, or has said which answers may wait until the task that needs them.
- Everything agreed for the app is covered by a task's criteria, or named as out.

## 14.1 A clickable design on sample data

**Do**
- Five sample documents of our own, made by `clients/app/scripts/make_samples.py` with invented names: a bank statement of three pages with a wrong digit and a lost row; a sound invoice; a report page in two columns with formulas, a footnote and a wide table; a turned scan with a part that cannot be read; and the report page again, read whole (C325). Their page pictures, and their pages, findings and corrections written by hand **in the shapes of "The shapes"**, as the files of a recording, with `made_up` set. A small test holds each file to those shapes, so that 14.3 takes them over as they are.
- The design as pages one can click through in a browser, in plain HTML, CSS and JavaScript with no server logic, opened by `just app-design`, which serves the folder on `127.0.0.1` only (`python -m http.server` listens everywhere unless told not to): choosing on both sides, stepping through marks by keyboard, correcting a cell, the financial check, the downloads (their buttons only), and reading simulated by a timer.
- The main screen in two directions that really differ, side by side on one start page, each in light and dark; every other state of "Design" in the one that is recommended.
- The same formulas drawn by Temml and by KaTeX, as pictures side by side, for the owner to compare (C311). Neither library is committed yet.
- `clients/app/PRODUCT.md` (who, in what state of mind, what the app promises and never claims). A short list of questions for the owner: which direction, the colours and signs of the six meanings, the wording of the marks, how correcting feels, the type (and a font, if one is proposed, with its licence), Temml or KaTeX, and what is missing.
- After the answer: `clients/app/DESIGN.md` with the direction, the tokens (colour, type, spacing, motion), the parts and their states, and the answers with their date; the design brought in line with it. `docs/assets/showcase.toml`: milestone 14 current, then `just readme-figures`.

**Accept when**
- `just app-design` opens it with one command from a fresh checkout after `uv sync`, with nothing downloaded and no request to another host, and it cannot be reached at this computer's other addresses.
- Every state listed under "Design" can be reached from the start page, in light and dark, and at 1440, 1024 and 390 px; the pull request shows a screenshot of each main one.
- A mark can be reached, understood and corrected by keyboard alone; axe-core, run by hand, reports nothing on the main screens; the six meanings are told apart in a greyscale screenshot.
- The boxes lie on their regions on every sample, the turned one included; the page read whole has none, and says why.
- Every sample file has the fields of "The shapes" and no other, by a test, and all four kinds of finding are among them.
- **The owner has looked at it in a browser and answered**, and `clients/app/DESIGN.md` records each answer.

**Notes**
- Needs only the agreed breakdown. No other task of the milestone starts before the owner's answer.
- The bar is the section "Design" of the breakdown. The sample files, the tokens and the styles live on; the scripts that fake the behaviour are removed in 14.3.
- Fonts: the owner agreed to two on 2026-12-27; the amendment of ADR 0005 is in this task.

## 14.2 The app's package, its local server and its guards

**Do**
- `clients/app/` as C309 sets out, in the uv workspace, with coverage, `pyright` and `ruff` as the other packages; the subcommand `avikala app`, which says how to install the app where it is missing.
- The server with C313's checks on every request, C312's headers on every answer, the shell of the page with the tokens of `DESIGN.md`, the two typefaces with the letters of all Latin languages (the design has the smaller set), and `GET /api/state`. Opening the browser through a private file; the address printed for whoever wants to open it by hand; a port of its own choosing or `--port`; a clean end on Ctrl-C.
- The process for documents of C305, with its caps, its time limit and its replacement, tested with a stand-in that hangs, crashes and floods.
- The browser code's tools: `package.json` with exact versions and its lock, `vendor/` with lit-html byte for byte and its licence, `just check-app` (types, format, lint, Node's tests) and `just app-browsers`; Dependabot for npm.
- The CI job `app` with a browser, `scripts/ci_jobs.py` deciding when it may be skipped, its screenshots and traces kept with the run.
- The new member everywhere the workspace's members are listed: `COPY clients/app/pyproject.toml clients/app/` in `services/api/Dockerfile` and `services/worker/Dockerfile`, `!clients/app/pyproject.toml` in `.dockerignore`; in `scripts/ci_jobs.py` the manifest in `KIND_DEPENDENCIES` and `MCP_DEPENDENCIES`, and `clients/app/` in `KIND_UNRELATED` and `MCP_UNRELATED`; the lists of `pyproject.toml`; the job `python` leaves the browser tests to the job `app`.
- ADR 0012 (C301); the ADR 0005 amendment (question 5); the rows of `plans/01-decisions.md` the owner agreed (questions 1 and 2); the app's row in `docs/deviations.md`; `NOTICE`; `docs/app.md`; `CONTRIBUTING.md`: the package, the job, and that changing the app needs Node and running it does not.

**Accept when**
- From a fresh checkout without Node, `uv run avikala app` opens the shell in a browser.
- Refused, each by a test: no token, a wrong token, a foreign `Host` (by name and by port), a call to `/api` with a foreign `Origin`, or with a `Sec-Fetch-Site` of `cross-site`, `same-site` or `none`, and a call made in a real browser by a page on another local port. The server is not reachable by the machine's other addresses. The token is in no log, no address bar, no referrer and no process list.
- A test page under the policy that tries an inline script, an inline style, `eval`, an `innerHTML` of a string, a picture and a request to another host is stopped at each, in Chromium, WebKit and Firefox.
- A document process that hangs, crashes or floods its output is ended within its limit and the next request is served.
- Both images build and hold nothing of the app; a change in `clients/app/` alone runs neither the jobs on kind nor the MCP tool's job on macOS, and a change of its manifest runs both, by the tests of `ci_jobs.py`.
- A vendored file that differs from its package fails a test; the job's time is in the pull request; `just check`, `just check-app`, `just hooks` and `just docs-build` pass.

**Notes**
- Needs 14.1 answered, and the owner's answers to questions 1, 2 and 5. Can run beside 14.4.
- `services/worker/` and `clients/mcp/` show the project's ways with a capped process and with canary credentials.

## 14.3 A page beside what was read on it (first usable version)

**Do**
- `avikala app DOCUMENT --result RESULT.json` opens a document with the `result.v1` that `avikala parse` or a target produced, and the samples open as recordings (C302).
- `shapes.py`: the whole of "The shapes", findings and corrections included, with the samples of 14.1 held to it, and the browser's types checked against the same samples; the shell with its named places ("Where each piece lives"), so that the tasks after this one do not share files.
- Page pictures (C306), the boxes (C307), the elements as text (C310; a table for now as its source, a formula too; a page read whole as one block, C325), choosing on either side with the other scrolled to and marked, the page strip, zoom, the divider, light and dark. Failed elements shown with their reason.
- Frames for every page with pictures and text only near the screen (C321), from the start and not added later.
- A result that does not belong to the document (another number of pages or other sizes), is not valid `result.v1` or is over 64 MiB is refused with the reason, the size before it is read.
- The fit of boxes, tested: documents of our own with rectangles printed at known places, on pages turned by 0, 90, 180 and 270 degrees, with a crop box away from the origin, and as images in each of the eight orientations; the overlay's outline is compared with the rectangle found in a screenshot.
- The design's fake scripts removed; what is left of 14.1 is its samples, styles and documents.

**Accept when**
- A person who has a document and its result sees them side by side with one command; so does one who only opens a sample, with no engine and no model.
- On every page of the fitting test the outline is within 1 CSS pixel of the printed rectangle, at 50, 100 and 200 % zoom, and a script draws the failure if not.
- Choosing an element on either side marks and brings into view the other, by pointer and by keyboard, also when it is on a page not yet filled in. On a developer's machine the time from the key press to the frame that shows the mark is at most 100 ms, the median of twenty, recorded in the pull request.
- JPEG and PNG are compared at 200 % on a scan and on small print, and the choice with its reason is in `docs/app.md`.
- The states "read with nothing found", "failed element", "blank page", "turned page" and "document refused" look as designed, in both themes; axe-core reports nothing.

**Notes**
- Needs 14.2. This is the first version to put into the owner's hands; note in the pull request what they say.

## 14.4 The pipeline tells what it has read as it goes

**Do**
- The observer of C303 in `Pipeline.parse`, with its events as frozen types; `docs/pipeline.md` describes it for users of the library.
- What an observer does cannot change a parse: it is called on the event loop with finished values, and an error it raises ends the parse as any other fault does.

**Accept when**
- For every golden document, two-stage and single-stage: the events put together give the final result's elements, IDs, boxes, texts and errors, in whatever order pages finished; each page is laid out once and done once; a failed element and a page with no region are told as such.
- Without an observer the results, the parse report and the number of requests are the same as before; with one, the limits on requests and on page images still hold.
- A document that is refused, and a parse that is cancelled, tell nothing after their end.
- `just check` and `just hooks` pass; nothing outside `core/` and `docs/pipeline.md` changes.

**Notes**
- Needs 14.1 answered, and #239 merged, which changes the same file. Can run beside 14.2 and 14.3.
- The worker and the targets do not use it in this milestone.

## 14.5 Drop in a document and watch it being read

**Do**
- Taking a document by dropping it, by a button and from the command line; the library's own checks and codes for a refusal, in the app's words; the size limit as the owner answered question 4.
- The parse in its process (C305), its events kept as they come (C315) and shown as designed: regions as they are found, text as it is read, pages in their places though they finish in any order. Waiting documents, stopping, reading again, deleting one and all, `--forget`.
- The engine's settings as `avikala parse` takes them. No engine, one that stops half-way and one without the layout model's weights each say what to do. An engine elsewhere only with `--remote-engine`, and then always named (C314).
- **The stand-in engine**, `clients/app/tests/standin_engine.py`: a small process of the tests' own on the loopback interface that speaks the engine's API and answers by the prompt, which differs for each kind of reading. To a table it answers with the statement sample's table, wrong digit included; to the first text of a document with an answer cut off at the token limit, so that one element fails, the same one each time when a test reads one region after another; to any other text with a fixed sentence. Not the simulator, which runs in Docker and answers with the picture it was sent.
- Tests with the real layout model, its weights from CI's cache, and that stand-in, and with a recording replayed; one pass by hand on a Mac with the local engine, noted in the pull request with the engine and recogniser.

**Accept when**
- A PDF of several pages dropped in shows its first pages read before the document is finished; a PNG and a JPEG, which have one page, show regions before the page is done. Each ends as the same result that `avikala parse` gives.
- Closing the tab, reloading, and ending the app during a parse lose no page already read; a stopped or crashed one is shown as unfinished and can be read again.
- Refused with the right words: too large, too many pages, a password, not a PDF or image, an empty file. A file name with markup, a path, a control character or 300 characters is shown as text and changes nothing.
- An engine on another host is refused without the flag; with it, the host is named on the screen all the time.
- The kept files can be read by the user alone; deleting leaves nothing of the document; `--forget` leaves nothing at the end.
- Dropping in, watching, stopping and deleting pass in a network namespace with only a loopback interface, the stand-in engine and the browser inside it.

**Notes**
- Needs 14.3 and 14.4, and the owner's answers to questions 3 and 4. Can run beside 14.6, 14.7 and 14.8: it has modules of its own (`sources/library.py`, `keep.py`, `web/reading/`).

## 14.6 Tables, formulas and hostile text

**Do**
- Tables, written as HTML or as Markdown, through #251's `read_table` (C310), as real tables with their spans and header cells, wide ones scrolling in their frame, a cell that can be chosen; a table it cannot read shown as its text, saying so.
- A page read whole split into blocks (C325): tables where they stand, code kept together, the rest by blank lines.
- Formulas and math in text as answered in 14.1 (C311, with its two macros), loaded at the first one. Code, lists, captions, footnotes, headers and footers as designed.
- **Graphs, pictures and seals are shown** (asked for by the owner on 2026-12-28). A figure's picture, cut from the page's picture by its box, stands in the text at its place in the reading order, with what was not read of it (all of what it shows, or all but its lettering, which follows as text) and its caption as the reading order has it. It is cut in the browser from the picture that is already there; the server decodes nothing.
- A set of hostile documents and results: script and event handlers in text, in a table's HTML, in Markdown and in a file name; links and bare addresses; LaTeX with `\href`, `\includegraphics`, `\class`, endless macros and huge sizes; a table with a million spans; reversing control characters; a text of a million characters; every one through each kind of element, through a page read whole, and through the free strings of an opened result (`id`, `layout_label`, `error.message`), with a result of a hundred thousand elements.

**Accept when**
- For every hostile case the page holds no element, attribute, link or request that did not come from our own code, no policy violation is recorded, and the text is readable as text. `\pmb` is drawn in bold and `\sideset` shows its source, neither with a violation.
- No case stops the web page answering: each is shown, and the next key press answered, within 5 s, and within 10 s on CI, whose shared runners are slower; the times on a developer's machine are in the pull request. What is cut for its size says so and stays whole in the download.
- The tables of the golden documents and of the samples, HTML and Markdown, show the right rows, columns and spans, and read well with a screen reader, headers included.
- Put together again, with a heading's marks written from its level, the blocks of a page read whole give its text but for blank lines and spaces at the ends of lines, by a test on the single-stage golden document and the samples.
- A formula that cannot be drawn shows its source and says why; the licence of every file added is in `NOTICE`.
- Every figure of the samples and the golden documents shows the part of the page inside its box and nothing else, at no more than its size on the page, sharp on a screen of two pixels to one, with a text alternative that claims nothing about its content; its room is kept before the picture arrives; it counts among C321's pictures; in the dark theme it is as the page has it; and a figure that was not sent to be read is not shown as a failure or counted as a mark (asked for by the owner on 2026-12-28).

**Notes**
- Needs 14.3 and #251's `read_table` (pull request #281). If that is still open, its `table_grid.py`, which uses none of the checks, goes to `main` first in a pull request of its own. Can run beside 14.5.
- As built: #281 was merged, so `read_table` came from `main`. Temml is vendored as `dist/temml.mjs` (484 KB), an ES module, as a classic script such as `temml.min.js` cannot be loaded late under Trusted Types. Its font file `Temml.woff2` is left out: its name table says it may not be used commercially.

## 14.7 Marks, stepping through them, and the second view

**Do**
- The interface behind which checks plug in (C316); failed elements as the first check, #251's `check_result` as the second once it is merged, with its answers put into the four kinds as "What waits for other issues" says; made-up findings of all four kinds in the samples.
- The marks on the page and in the text, the list by page and kind with its filter, next and previous by key, button and touch, the reason in words with what was expected, and the overview: how many pages, what was found, which pages to look at first, how many places could not be judged, and which checks could not run or did not look at a page read whole.
- The view *One at a time* and the switch, as designed: the list of the places, the mark as a headline, the page's picture right above the rows that were read.
- Shortcuts that can be turned off, and the list of them.

**Accept when**
- By keyboard alone, every mark of the statement sample is reached in order, with the page, the element and the row brought into view and its reason read out by a screen reader; so also from a page not yet filled in.
- Filtering, dealing with a mark, moving on and switching the view never lose the place or the focus.
- The view *One at a time* says what was not checked as plainly as the other does, on a document with no marks too.
- On the statement sample the picture above a marked row shows that row, on all three pages, and nothing on the screen says that its place is known.
- A finding for a whole page, for an element, for a cell, for a page read whole, and one that names an element that does not exist, are each shown sensibly. What could not be judged is counted and can be listed, and is stepped through only when asked for.
- With nothing found the app says "No problem found" and what was checked; the word "correct" is nowhere in the interface, by a test over its texts.
- A new check is added in a test by registering one function, with no change to the browser code.

**Notes**
- Needs 14.6, whose tables carry the marks of rows and cells. Can run beside 14.5.

## 14.8 Corrections

**Do**
- The file of C317 with its JSON Schema and an example; correcting a text, a cell and a formula in place, a block of a page read whole among them; adding a row that was lost; "this is right" for a finding; undo and redo; back to what was read; what was read always one step away.
- Saving at once, without a button, with a clear word if it fails; two tabs on one document; a document read again.
- A changed place is told as "Changed by you", with "Not checked since you changed it." beside it, in both views, in the list and to a screen reader, for as long as that is true. A check that ran is listed as not run on what was changed, so that neither "No problem found" nor "Every mark is dealt with" heads a changed document.

**Accept when**
- Correcting a cell takes a click or a key, typing and Enter. It then waits, with what was read beside what was put, and one more Enter leads to the next mark (the owner, 2026-12-27). Until 14.9 it says that the change is kept, once it is, and was not checked.
- The lost row of the statement sample can be added in both views, changed, and taken out again.
- After any series of corrections and undos the result file is unchanged, byte for byte, and the corrections file is valid and holds what was read before each.
- Ending the app right after a correction loses nothing; a full disk or a folder that cannot be written is said, and what was typed is kept on the screen. Leaving the document keeps what is not saved, and the list of documents says so.
- A second tab that saves over newer corrections is told, and neither side is lost silently.
- A correction that holds markup, a formula or a reversing character is treated as document text is (C310), on the screen and in the file.

**Notes**
- Needs 14.7. Can run beside 14.5.

## 14.9 Downloads and the financial check

**Do**
*First part, which waits for no other issue:*
- The downloads of C318: JSON and corrections, Markdown with and without the corrections.
- Sums shown as designed, in the table, on the page by the table's box, and in the list: the stated totals of #251, and the made-up findings of a financial check in the samples; what could not be judged. The checks run again on corrected figures and say when they add up, and that takes away "Not checked since you changed it" from what they looked at.

*Second part, once #253 and #258 are merged, in a pull request of its own that closes the issue:*
- Excel through #253's function, with the findings and the corrections on a sheet of their own.
- The financial check of #258 is parked (2026-12-28, in #304): it is not in the app, and no button is shown for it. The made-up findings of the samples stay.
- `docs/app.md`: that it checks sums and is not accounting advice, that two mistakes can cancel each other out, and that a sum that fails can be the document's own.

**Accept when**
- First part: a download with corrections has an added row in its place.
- First part: no sums are shown over a document of which a page was not read; the app says which.
- First part: the JSON is the result as read and valid `result.v1`; the Markdown (and in the second part the Excel file) holds the corrections or not, as chosen, and says which.
- First part: with #251's checks merged, correcting the wrong figure in the delivery note's table clears the mark on its total without a reload, the app says that the figures hold, and nothing is marked on the sound invoice (otherwise this line goes with the second part). No button is shown for what is not there yet.
- Second part: the Excel file of each sample opens with the right rows, columns and merged cells, its findings and corrections on a sheet of their own; a cell or a correction that starts like a formula is text.
- ~~Second part: on the statement sample both planted faults are marked by the real check.~~ Waits for #258, which is parked.
- Downloaded names are safe for a hostile file name, and nothing of the download asks another host.

**Notes**
- The first part needs 14.8 and is all that 14.11 needs. The second needs #253 and #258 merged, which are built as features of #266 and in no milestone; what the app asks of each is in "What waits for other issues" of the breakdown. If they are late, question 7 says what the owner can decide. Can run beside 14.10.

## 14.10 Long documents, every person, every screen

**Do**
- A generated document of 500 pages with text, tables and marks, not committed; the budgets of C321 measured and met; memory given back as one moves on; the search over the whole document.
- The app gone through against WCAG 2.2 A and AA, criterion by criterion, with the result in `docs/app.md`; a pass by keyboard and one with VoiceOver, both written down; 200 % and 400 % zoom, forced colours, reduced motion, larger text.
- Small screens as designed; a last look at every state against `DESIGN.md`, and the differences put right.

**Accept when**
- CI holds the counts of C321 on the 500-page document while it jumps, scrolls and steps through its marks; the times, measured as C321 says, with machine and versions, are in the pull request, and any budget not met is named with its reason.
- After going from the first page to the last and back twice, the pictures held and the DOM nodes are within the same counts, and the JavaScript heap after a forced collection is at most a tenth above what it was after the first time. Decoded pictures are not in that heap, and are bounded by their count.
- The search finds a word on page 400 and goes there.
- axe-core reports nothing on any state in either theme; every criterion is met, does not apply, or is an open issue the owner has seen.
- At 390 px a person can open a sample, go through its marks and correct one; at 320 px nothing but a table scrolls sideways.

**Notes**
- Needs 14.5 and 14.8. Can run beside 14.9 and 14.11.

## 14.11 The public demo, as static files

**Do**
- Recordings of the samples really read by the pipeline with a real recogniser on a developer's machine, each saying what read it; planted faults said to be planted. `just app-demo` builds the demo from the package's own browser files and the recordings.
- The policy in the page (C323); a line that says these are samples, that nothing can be uploaded and that corrections stay in the tab; how to run the app on one's own documents.
- The demo in the docs site's build behind a switch that is off, so that nothing is published by merging. The site's check reads its HTML and CSS only, so a browser test of the built demo records every request it makes.

**Accept when**
- The built folder works from any static server under a path of its own, with every feature but reading and saving, in Chromium, WebKit and Firefox.
- **The demo asks nothing of another host**, held in CI by a test that opens the built folder in a browser, goes through every sample and view, and fails on any request that is not to its own address.
- The same browser files serve the app and the demo, by a test that compares them.
- What the browser has received until the first sample's first picture is shown is at most 1 MB, and the built folder is under 15 MB, both by a test.
- No recording holds a path, a host, a user name or text that is not ours; each names its recogniser, revision and engine.
- The deployed site is unchanged until the owner turns the switch on, which waits for #239, #240, #244 and their approval of the exact text.

**Notes**
- Needs the first part of 14.9, and the owner's answer to question 6. An Excel file is offered only if the second part is in. Can run beside 14.10. If the default recogniser changes with #244, the recordings are made again before the launch.

## 14.12 Close the milestone

**Do**
- The exit test in CI: the app, the browser and 14.5's stand-in engine in one network namespace with only a loopback interface, and the real layout model from CI's cache. Drop in the statement sample, whose reading then has one failed element and one table with a wrong digit, watch it read, go through every mark by keyboard, correct the digit, download every kind there is; every request of the browser recorded.
- `docs/app.md` complete, with what the app does not do; the README's status and figures, and a picture of the app made by a script; the app's row in `docs/deviations.md`; #256 closed with a link to the evidence for each of its points.
- This file's tasks marked done. The version of `clients/app/pyproject.toml` and of the other released packages set to the next minor version, and `uv.lock` and `Cargo.lock` updated.
- An annotated tag whose subject names the milestone, `vX.Y.0: milestone 14, App`, which waits for the owner's approval.

**Accept when**
- The exit test passes in CI, and the owner has used the app on documents of their own and said so.
- Milestone 14 has no open issue but this one, which the pull request closes; what was put off has an issue of its own.
- `just release-notes` lists the milestone's changes; after the owner merges and tags, the release exists and its title names milestone 14.

**Notes**
- Needs every other task, both parts of 14.9 included unless the owner decides otherwise (question 7). The release is of the app for one's own computer; opening the demo to the public is a decision of its own.
