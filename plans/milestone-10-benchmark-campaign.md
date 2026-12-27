# Milestone 10: Benchmark campaign — task breakdown

| | |
|---|---|
| Version | v1 — 2026-12-27 |
| State | Draft, not yet agreed by the owner |
| Goal | The accuracy-versus-cost chart: our **pipeline** with each Tier 1 **recogniser**, the open-source toolkits on the same GPU, and, if the owner agrees, hosted services, all scored and priced in the same way |
| Exit evidence | A published benchmark page where every figure links to its **result file**, configuration and command (10.20); provider terms re-read and recorded before publication (10.1, 10.18, 10.20); the milestone's release tagged, as the next minor version in the order milestones close (10.21) |
| Real GPU | Planned about **$35.10** over February and March, inside the free monthly credit. At half the assumed speed about $63, over three months. Every session at its limit would come to $95.66, which the budget guard would spread over four months. The milestone plan says $40–60. Working in "What it costs" |
| Hosted services | Billed by the providers, not Modal: about $17.25 for three of them, inside D20's $25, and only if the owner agrees (question 4) |

This milestone is on track B, after milestones 4, 5 and 6 and before 11. Eleven of its tasks (10.1–10.11) spend nothing and need no result from January, so they can start once the owner agrees this file. The runs (10.12–10.16) wait for February.

Decision IDs (D12, …) refer to [`plans/01-decisions.md`](01-decisions.md), defect IDs to [`plans/00-reference-analysis.md`](00-reference-analysis.md), row IDs (V8, …) to [`docs/deviations.md`](../docs/deviations.md), C51–C66 to the [milestone 4 breakdown](milestone-04-inference-on-modal.md), C111–C130 to the [milestone 5 breakdown](milestone-05-evaluation-harness.md) and C171–C190 to the [milestone 6 breakdown](milestone-06-modal-target.md). C231 onward belong to milestone 11's breakdown, written at the same time.

**How figures are marked.** *Published* is somebody else's figure, with its source. *Assumed* is a planning number nobody has measured. No figure here is a score or a speed of this project.

## Questions for the owner

1. **The money and the months.** Recommended: approve $35.10 as the plan, inside the $25 a month that `SLM_OCR_MODAL_BUDGET=30` less the $5 reserve allows: about $15.76 in February and $19.34 in March, with April kept for overruns. Each session is still approved on its day. A task that would pass its planned figure by half stops and asks. *Going faster:* everything in February needs the guard at $50, which is D16's own limit, and costs about $10 beyond the free credit if the plan holds and at most $15. The compute costs the same either way; only the wait is bought.
2. **Measure the newer versions of two recognisers?** D12 names PaddleOCR-VL-1.6 and OvisOCR2. PaddleOCR-VL-1.8 came out on 3 December and OvisOCR3 in October, from the same makers, at the same size and under the same licence (Apache-2.0). Recommended: **measure the newer ones in their place**, and change D12 and D14 to say so. A chart published in March with superseded versions would look out of date, and PaddleOCR's own toolkit now runs 1.8 by default. *What it gives up:* we could not say how much the new versions improved. Measuring all four instead adds about $7.64.
3. **Leave Marker out?** The licence of the model weights Marker needs forbids any use, for any purpose, by someone who makes available a product or service that competes with its maker's. It makes no exception for research. This project publishes a document parser, so the clause most likely applies, and ADR 0005 allows a measuring tool only where its licence permits the use. The reference analysis missed the clause for Marker. Recommended: **leave it out unless its maker, Datalab, agrees in writing**. 10.1 drafts the request for you to send. *What it gives up:* one of D19's six toolkits. Adding it later costs about $3.82.
4. **Hosted services: do any pages go to them, and to which?** For milestone 5 you ruled that no page goes to the GLM vendor's cloud and no real vendor key is used. This part cannot be done under such a rule: it means sending pages to several companies, with real keys, on accounts you would open and pay for. So it needs a decision of its own. Recommended: **yes, but narrowed, and last**:
   - **Azure, Google and AWS**, whose terms expressly allow publishing benchmarks if everything needed to repeat them is given.
   - **Not Mistral**, for now. Its terms count "performance information" as confidential and forbid using its name in public statements without written approval. ADR 0005 therefore keeps it out unless it agrees in writing.
   - **Only pages from olmOCR-bench**, 500 of them, whose database licence is open. None from OmniDocBench, which is for research use only, and none of a private document.
   - AWS keeps and uses the pages to improve its service unless an opt-out is set, so that is set first.
   - Azure's and Google's terms forbid using their output to develop or improve a competing product, so nothing they return feeds milestone 11.
   - Cost about $17.25, on three accounts with a payment card. *The alternative* is to leave hosted services out, change D20, and cite their list prices only. It costs nothing, and the chart then compares self-hosted systems alone.
5. **Charge every system for the same machine?** Milestone 5's chart prices the **engine** alone, because layout detection runs on your Mac. A toolkit's GPU container does everything, so that price would flatter us. Recommended: **run every system wholly on Modal in the same amount of compute (one L4, 8 cores, 24 GiB) and chart the full cost per 1,000 pages**. The engine cost stays in the tables. *What it gives up:* our own points look worse than on milestone 5's chart, and both are measured again ($2.21, in the plan).
6. **Defaults or tuning?** Recommended: each toolkit runs **as its latest release ships it for a GPU machine**, once, and that is what the chart shows. We tune nobody, ourselves included. *What it gives up:* a toolkit whose defaults leave something out scores low for it. Docling, for example, does not transcribe formulas unless asked. The page says so beside the score.
7. **Our own document set.** Recommended: 60 documents and 120 pages, only public domain, CC0, CC BY 4.0 or the UK's Open Government Licence, committed to the repository with their sources. A session drafts the tests from the source text, a second session checks every one against the page, and you spot-check one in ten. **Your time: about two hours**, half an hour to approve the list of sources and an hour and a half for about 96 tests. *A smaller set* of 50 documents saves you about a quarter of an hour.
8. **May a toolkit run in an image that Modal builds?** ADR 0005 lets a measuring tool with any licence run in an isolated environment, and lets Modal build images whose added packages are all permissive. A toolkit on Modal is both at once: MinerU, for example, comes under its own licence. Recommended: **a short amendment**: a tool run only to measure may be installed from its locked environment into an image Modal builds, which is never published. Without it no toolkit can run on the GPU.

## Ordering: what can start now, and what waits

| Task | Issue | Spends | When | Waits for |
|---|---|---|---|---|
| 10.0 Write the milestone 10 task breakdown | #233 | No | Now | — |
| 10.1 The record of terms and versions | — | No | **Now** | Questions 2–4 for what it lists |
| 10.2 The result format for toolkits, services and full cost | — | No | **Now** | Question 5 |
| 10.3 The runner on Modal | — | No | **Now** | 10.2 |
| 10.4 PaddleOCR-VL and OvisOCR: profiles and engines | — | No | **Now** | Question 2 |
| 10.5 The toolkit runner, with Docling | — | No | **Now** | 10.2, 10.3, question 8 |
| 10.6 MinerU | — | No | **Now** | 10.5 |
| 10.7 olmOCR and PaddleOCR's toolkit | — | No | **Now** | 10.5 |
| 10.8 Our document set: sources and pages | — | No | **Now** | Question 7 |
| 10.9 Our document set: tests and scoring | — | No | **Now** | 10.8 |
| 10.10 The error breakdown | — | No | **Now** | 10.2 |
| 10.11 The chart and page for many systems | — | No | **Now** | 10.2 |
| 10.12 Start each new recogniser on the GPU | — | GPU, about $3.01 (ceiling $8.37) | February | 10.3, 10.4; milestones 4 and 5 |
| 10.13 Start each toolkit on the GPU | — | GPU, about $3.93 (ceiling $11.00) | March | 10.5–10.7; milestone 5 |
| 10.14 The recognisers on vLLM | — | GPU, about $12.75 (ceiling $35.05) | February | 10.9, 10.10, 10.12; milestone 11's 11.8 |
| 10.15 GLM-OCR and PaddleOCR-VL on SGLang | — | GPU, about $2.84 (ceiling $8.25) | March | 10.14 |
| 10.16 The toolkits | — | GPU, about $12.57 (ceiling $32.99) | March | 10.13, 10.14 |
| 10.17 The hosted services' adapters | — | No | After question 4 | 10.2, question 4 |
| 10.18 The hosted services | — | Providers, about $17.25 (cap $25) | March or April | 10.17, the owner's accounts |
| 10.19 Tier 2 and a CPU floor (optional) | — | GPU, about $2.40 a recogniser | April, if there is room | 10.16 |
| 10.20 Publish the page | — | No | After the runs | 10.14–10.16, and 10.18 if it runs |
| 10.21 Close the milestone | — | No | Last | All, and milestones 5 and 6 |

Each task is one GitHub issue and one pull request, opened once the owner agrees this file. 10.1, 10.2, 10.4 and 10.8 can run side by side.

**What January decides.** The rows below hold assumed speeds. They are worked out again, in this file, before 10.12 is approved:

| January's result | What it replaces here |
|---|---|
| 4.5: vLLM's start time | the 600 s allowed for each session |
| 4.6: Qwen 3.5 4B on an L4 | 0.3 pages a second, the least certain figure and the dearest run |
| 4.7: SGLang on an L4, which its GLM-OCR page does not list | whether 10.15 can run on this GPU at all |
| 5.10 and 5.11: both systems' pages per second with GLM-OCR | 0.5 pages a second for every recogniser of about 0.9 billion parameters |
| 5.11: whether the client kept the engine busy | whether 4 cores are enough for layout detection beside one engine |

No January run says how fast a toolkit is. 10.13 measures that on 50 pages each, and 10.16 is planned again from it.

## What is compared

Every row was read at its source on 2026-12-27. Links are in "The research record".

### Recognisers

| Recogniser | Version proposed | Licence | Pinned vLLM 0.36.0 | Pinned SGLang 1.0.1 | Standing |
|---|---|---|---|---|---|
| Qwen 3.5 4B | `851bf6e8`, unchanged since March | Apache-2.0 | Listed | Not needed (D14) | The **reference**'s choice; no newer 4B model of its line was found |
| GLM-OCR | `2e85a628` | MIT | Listed | Cookbook page | Current |
| PaddleOCR-VL | **1.8**, `7ce6ff8e`, in place of 1.6 | Apache-2.0 | Its model class is listed; the version is not named | Listed up to 1.6; 1.8's `config.json` has the same model settings | 1.6 superseded on 2026-12-03 |
| OvisOCR | **OvisOCR3**, `5836ee09`, in place of OvisOCR2 | Apache-2.0 | Qwen 3.5's class, listed; its card pins 0.22.1 | Not needed | OvisOCR2 superseded in October |
| *Tier 2:* MiniCPM-OCR 1.0 | `883ca368` | Apache-2.0 | In the code's registry, not in the docs' table | Its card says supported | Current |
| *Tier 2:* LightOnOCR-3 0.8B | `36d86369` | Apache-2.0 | Qwen 3.5's class | Not needed | Current |
| *Tier 2:* Unlimited-OCR-2 | `cb16b920` | MIT, now stated on its card | Listed | Its page and the release notes of 1.0.0 disagree on whether a release holds it | Current |
| *Tier 2:* Qwen 3.5 2B | `15852e8c` | Apache-2.0 | Listed | Not needed | Current |

One newcomer is on no list: Xiaomi-OCR-0 (Apache-2.0, 0.87 billion parameters, September). OvisOCR3's authors give it 96.83 on OmniDocBench v1.6, above their own 96.74. It is not proposed for Tier 1; it is a candidate for 10.19.

### Toolkits

| Toolkit | Version | Code licence | Weights it runs | May we measure it and publish? |
|---|---|---|---|---|
| Docling | 2.159.2 | MIT | Apache-2.0 and CDLA-Permissive-2.0 | Yes |
| MinerU | 4.5.6, `standard` tier (its default) | MinerU Open Source License: Apache-2.0, plus a commercial licence above 100 million users or $20 million a month, and attribution in online services | Apache-2.0 (its own small models and MinerU2.5-Pro) | Yes. Neither condition reaches us |
| olmOCR | 0.4.27, with olmOCR-2-7B-1025-FP8 | Apache-2.0 | Apache-2.0 | Yes |
| PaddleOCR's toolkit | 3.8.0, pipeline v1.8 with PP-DocLayoutV4 (its default) | Apache-2.0 | Apache-2.0 | Yes |
| GLM-OCR SDK | 0.1.5 | Apache-2.0 | MIT and Apache-2.0 | Yes; milestone 5's **baseline** |
| Marker | 2.2.1, with Surya 2.5 and Indra | Apache-2.0 | A modified OpenRAIL-M licence. Its Attachment A, 2(c), forbids use "for any purpose" by anyone who "provides or otherwise makes available any product or service that competes" with the licensor's | **Not without Datalab's agreement** (question 3) |

### Hosted services

| Service | List price per 1,000 pages | May results be published? | What happens to the pages |
|---|---|---|---|
| Azure Document Intelligence, Layout (v4.0, 2024-11-30) | $10, and $6 for the formula add-on | **Yes.** A customer with a competing product must, on request, give what is needed to repeat the test, and lets Microsoft test that product in turn | Kept 24 hours, then deleted; used for nothing else |
| Google Document AI, Layout Parser (v3.5, generally available since 2026-11-18) | $10 | **Yes**, if the disclosure has everything needed to repeat the test and Google may do the same to us | Not used for training. Online requests are not stored; batch files are kept for up to a day |
| AWS Textract Insights, extraction | $8.50 | **Yes**, on the same two conditions, and the details also go to AWS | **Stored and used to improve AWS's services unless an opt-out policy is set** through AWS Organizations |
| Mistral OCR 4.1 | $4 | **Not without written approval.** Section 6.1(b) counts "performance information" as confidential, and 14.4 forbids using its name in public statements | Used to run and improve the service. Training depends on an account setting |

- **A second clause at Azure and Google.** Azure's product terms forbid using "Foundry Tools or data from Foundry Tools" to improve a similar or competing product, and Document Intelligence is one of those tools. Google's forbid using its AI services, Document AI among them, to develop one. Publishing a benchmark is allowed by the clauses above; choosing our next improvement from what they return is not (C211).
- **AWS** now has two Textract products. Insights writes Markdown itself, so no conversion of ours stands between it and the score. It runs in two US Regions only; an account that cannot use them would take the older API at $15, whose output we would have to turn into Markdown.
- **Still excluded** by ADR 0005, read again today: LlamaParse (no published benchmark without consent) and Reducto (the same, for a competing product). Datalab's own terms page answered 404, so its hosted service stays excluded on the November reading.
- These are readings of public terms, not legal advice.

## Choices this breakdown assumes

C191–C217, from the block C191–C230. Questions 2, 3, 4 and 8 would change settled text (D12, D14, D19, D20 and ADR 0005); nothing is changed until they are answered. No new decision record is planned.

### What runs, and how it is kept fair

| ID | Choice | Used by |
|---|---|---|
| C191 | **The pages.** Every self-hosted system takes the same inputs: OmniDocBench v1.6's 1,651 page images, olmOCR-bench's 1,403 PDFs, both at milestone 5's pins, and our own set (C205). The scorers, their pins and their settings are milestone 5's (C114–C117). A system gets each input as the dataset ships it. If one cannot take an image, the image is wrapped unchanged in a one-page PDF, and the result file says so. | 10.3–10.16 |
| C192 | **A recogniser is measured through our pipeline.** The **two-stage** ones share one layout model, PP-DocLayoutV3 as shipped (ADR 0007), so a difference between two of them is the recogniser's. OvisOCR runs **single-stage**, as it was trained to. Each has its own **recogniser profile**, written from its card (V21). PaddleOCR-VL-1.8's own pipeline uses a newer layout model, PP-DocLayoutV4; that pairing is what PaddleOCR's toolkit measures (C194). | 10.4, 10.14, 10.15 |
| C193 | **SGLang is measured on OmniDocBench only.** The weights are the same as on vLLM, so what can differ is speed and small numerical effects. One full run gives both its score and its cost. | 10.15 |
| C194 | **As shipped.** A toolkit runs at its latest release on the day 10.13 starts, with the command its documentation gives for a folder and a GPU machine, and with the engine version it asks for, which is part of the toolkit. Only these may be set: where input, output and weights are; Markdown as the output; the GPU as the device; offline mode. A test compares the effective configuration with the shipped one and fails on any other difference, as C119 does for the SDK. No setting of anyone's, ours included, is chosen by looking at a benchmark's score. One extra run, labelled and never the plotted point, may show an accuracy setting that a toolkit's own documentation recommends; Docling's formula option is the first candidate, about $1.42. It is not in the plan. | 10.5–10.7, 10.13, 10.16 |
| C195 | **The envelope: the same compute for every system.** One L4, 8 physical cores and 24 GiB requested, limited to 8 cores and 32 GiB, and nothing outside it. A toolkit runs in one container of that size. Our pipeline runs in two that add up to it: the engine's container of C54 (L4, 4 cores, 16 to 24 GiB) and a client with 4 cores and 8 GiB, which does rasterising, layout detection and assembly. So "same GPU" also covers a toolkit that puts five models on the GPU, and one that leaves the GPU idle while its CPU works: it pays for the GPU all the same. | 10.3, 10.12–10.16 |
| C196 | **Cost per 1,000 pages, worked out one way.** The price of the whole envelope a second, $0.00036408 at the requests, × the window's seconds ÷ the pages in the window × 1,000. The price at the limits, $0.00038184, is given as the upper bound. The price is the same for every system, so the ratio of two costs is the ratio of two speeds. The window is C122's: it opens at the 20th completed page and closes *c* pages before the last, where *c* is the most pages the system keeps in flight. Start-up, warm-up and drain are outside it. It is warm, at list price, before credits. **Engine cost** (C122) stays beside it for systems that have an engine. A completion is the moment a page's output file is written, for every system. | 10.2, 10.3, 10.11 |
| C197 | **Concurrency is each system's own default**: 32 for our pipeline (C24), and what each toolkit ships. The engine's saturation is recorded as in C122 where there is an engine, and the GPU's use once a second for all, so that a reader can see which systems left it idle. If milestone 11 changes the shipped batching or concurrency before 10.14, the new value is used for every run (see "Milestone 11"). | 10.3, 10.14–10.16 |
| C198 | **One run, two result files.** A full OmniDocBench run is timed, and gives an accuracy file and a throughput file, so no separate throughput run is paid for. Modal may stop any container early. If that happens, or a session ends, the accuracy run resumes (C118), and its cost comes from the longest unbroken stretch if that holds at least 300 pages. Otherwise a 300-page throughput run is made ($0.44). | 10.3, 10.14–10.16 |
| C199 | **Failed pages** (owner, 2026-12-25). Each system is scored on what it wrote. A page that failed still counts as failed, and the count stands beside the score. A page is retried as C118 and C119 say, at most three times. Time spent on failures and retries stays in the window, because a user pays for it too. A toolkit that hides its failures is checked for empty output. | 10.5–10.7, 10.14–10.18 |
| C200 | **Reading a PDF's own text is allowed, and said.** OmniDocBench's pages are images, so every system reads pixels there. Most of olmOCR-bench's PDFs carry text, and Docling and MinerU can read it. Each system's rows say whether it did. Our pipeline is shown with its digital-page path off. If milestone 11's path exists by then, its result is composed from the same run on the CPU (C240) and shown as a second, labelled row. Nothing is run again for it. | 10.10, 10.14, 10.20 |
| C201 | **When a difference counts.** Two overall scores on OmniDocBench closer than 1.0 are called level, the margin of C120 and C121: one audit reports label errors in about 12 % of scored blocks (unverified; section 11.4 of the reference analysis). Beside it, a paired bootstrap over pages (1,000 samples, a fixed seed) gives an interval for each difference from our pipeline, from the per-page metrics already in the result files. The page ranks no two systems that are level. | 10.10, 10.11, 10.20 |
| C202 | **One GPU type and one container.** No A100 run, though V28 leaves room for one: an A100 80GB costs 3.6 times as much a second, and no part of the scope needs it. `max_containers` stays 1, though C55 and C126 expected this milestone to raise it: a second container doubles the ceiling and leaves the cost per page as it was. | 10.12–10.16 |
| C203 | **Toolkits are isolated and stay offline.** Each has a locked uv project under `benchmarks/envs/` and an image Modal builds from it, never published (question 8). Weights are downloaded once, at a pinned revision with checksums, to the Volume (C57). Runs have no route to a vendor: remote services, update checks and telemetry are off, no key is in the environment, and the container's outbound network is blocked where Modal allows it. No toolkit is imported by the workspace or shipped. | 10.5–10.7, 10.13, 10.16 |
| C204 | **Joining a score and a cost.** The two files of a point must agree on everything C123 lists. The SDK's OmniDocBench score comes from milestone 5's 5.10, because no code of ours is in it; only its cost is measured again. Our pipeline's code changes in 10.4, so our pipeline with GLM-OCR is run again in full on OmniDocBench. That run also shows that nothing got worse since January, and it is the "before" of milestone 11's 11.11. | 10.14, 10.20 |

### Our own document set

| ID | Choice | Used by |
|---|---|---|
| C205 | **What it is for.** Three things the public sets cannot give: pages the recognisers' makers have not had as a public test, digital pages whose true text is known, and results anyone may redistribute. It is small, so it supports statements about kinds of page, never a ranking or the headline chart. **60 documents, two pages of each, 120 pages**: about 40 digital documents (reports, papers, forms, tables, slides) and 20 scans. Each digital page also has an image-only copy, made by a script at 200 DPI, so the same tests compare reading the file with reading the pixels. That makes 200 inputs; the plan allows for 240. | 10.8, 10.9, 10.14, 10.16 |
| C206 | **Where the pages come from.** US federal works (public domain in the US; a work marked otherwise is skipped), European Commission documents (CC BY 4.0), UK government documents (Open Government Licence v3), arXiv papers whose authors chose CC BY 4.0 or CC0, and scans of works published before 1931. No share-alike, non-commercial or no-derivatives licence. **No personal data**: no private person's name, address, signature or photograph, and any filled-in form is filled by us with invented data. Authors' names on a paper and officials named in their office are allowed. Each document has a row with its title, source URL, date fetched, licence, the page that states the licence, and SHA-256. `NOTICE` credits those that ask for it. The pages are committed, in at most 25 MB. | 10.8 |
| C207 | **What is checked, and by whom.** Tests in olmOCR-bench's format (text present, text absent, reading order, table cells, formulas), about eight a page, so its official scorer scores them unchanged. The expected text comes from the document's source (its LaTeX or HTML, or a published transcription) or is typed from the page. It is never copied from the output of any system measured here. A second session, which has not seen the first one's notes, checks every test against the page image. A test the two disagree on is corrected or dropped, and counted. The owner then checks one in ten; if more than one in twenty of those is wrong, all are checked again. The set gets a version, and a later correction makes a new one. | 10.9 |

### The error breakdown

| ID | Choice | Used by |
|---|---|---|
| C208 | **What is recorded.** Milestone 11 chooses its techniques from this (D21), so each error is tied to something a technique could change. For every ground-truth element on OmniDocBench: the page, the element's index, its category and attributes, the scorer's metric, and one **error class**: *missed* (nothing matched it); *wrong text*; *wrong table structure* (TEDS-S low) or *wrong cells* (TEDS-S high, TEDS low); *formula misread* or *formula not renderable*; *cut off* by the token limit; *repeated* (a loop); *failed*. For the page: elements that match nothing (*extra*), and the reading-order distance. For olmOCR-bench and our own set: each failed test, by type and category. | 10.10 |
| C209 | **Which stage it came from**, for our pipeline only. *Layout* if no detected region covers the element, or one region holds several, or its kind is wrong. *Recognition* if the region is right and the text is not. *Assembly* if the element's text is right in the parsed result and wrong in the Markdown. *Unknown* where the rules do not settle it, with its count given. This needs each page's parsed result, which milestone 11's 11.1 keeps in the run directory; 10.10 builds it if 11.1 has not merged. | 10.10, 10.14 |
| C210 | **What is added up.** By class, stage, element category and page attribute: how many, and how many points of the overall score they account for. Two further tables serve particular techniques: for each element category, the score if the best of our recognisers were always chosen, which bounds what routing could give; and how often two recognisers agree on an element, and how often they are right when they do, which bounds what a second opinion could find. Milestone 11 computes the reach of a class itself (C253). Committed: names, indexes, classes and figures. Never committed: recognised or ground-truth text. | 10.10, 10.20 |

### Hosted services, terms and publication

| ID | Choice | Used by |
|---|---|---|
| C211 | **If the owner agrees to question 4.** 500 PDFs of olmOCR-bench, drawn with a fixed seed in proportion to its categories, the list committed before any call. Each provider's own Markdown output, its generally available version, its defaults, and formula output where it is sold. One attempt a page, retried only on an error the provider calls temporary. Every self-hosted system is scored on the same 500 from predictions it already has, which costs nothing. The result has its own table and small chart, against **list price per 1,000 pages**: a price is not the cost of compute, and the benchmark is not the headline chart's. The answers are kept outside the repository, are never committed, and are never read by milestone 11's work. | 10.17, 10.18, 10.20 |
| C212 | **Terms are a record, not a memory.** `docs/benchmark-terms.md` lists every recogniser, toolkit, service and dataset with version, licence, the clauses that matter in their own words, URL and date read. They are read again within seven days before 10.18 runs and before 10.20 publishes. A clause that has changed for the worse removes the system from the page, and the owner is told. | 10.1, 10.18, 10.20 |
| C213 | **What is published.** Result files, configurations, commands and the error breakdown. Predictions: only those on our own set, where the pages' licences allow it. **Not** olmOCR-bench's, although C127 left that open: its licence, ODC-BY, covers the database and says it gives no rights in the documents inside it. OmniDocBench's stay private, as before. | 10.14, 10.16, 10.20 |
| C214 | **The owner sees it first.** Every score, chart, comparison and page draft is shown to the owner as local files, and approved, before any commit that holds it is pushed (owner question 7 of milestone 5). A maker's name is used only to say what was measured. | 10.12–10.20 |
| C215 | **The headline chart** keeps OmniDocBench's overall score on one axis and takes the full cost per 1,000 pages (C196) on the other. Our pipeline's points and the toolkits' are told apart by shape as well as colour. Up to 11 points need labels that do not collide. A point says if its system failed more than 1 % of pages. Tables carry everything else. | 10.11, 10.20 |

### Spending

| ID | Choice | Used by |
|---|---|---|
| C216 | **Rules for a run.** Every session goes through the launcher and the guard with the budget set to 30 and the reserve at 5, for at most 90 minutes, one envelope at a time, and is approved by the owner on its day. A full run starts with its first 50 pages: if the rate there puts the run over one and a half times its planned cost, the session stops and asks. A new system gets two sessions of at most 60 minutes to start; if it does not, the page says so and it is left out. | 10.12–10.16 |
| C217 | **What is cut first**, in this order, when a month runs short: Tier 2, which is not in the plan; olmOCR-bench for the toolkits, the slowest first ($1.93, $1.71, $1.41, $1.22); olmOCR-bench for Qwen ($2.43); PaddleOCR-VL on SGLang ($1.42, which would change D14). Never cut: OmniDocBench for a system on the chart, and the terms. A cut run is named on the page as not made. | 10.14–10.16 |

## What it costs

**Prices** are Modal's of 2026-12-27 (<https://modal.com/pricing>), the same as the guard's table: L4 $0.000206 a second, CPU $0.0000131 a core-second, memory $0.00000222 a GiB-second. The envelope (C195) costs:

- at its requests, which the planned figures use: $0.000206 + 8 × $0.0000131 + 24 × $0.00000222 = **$0.00036408** a second, $1.31 an hour;
- at its limits, which the ceilings use: $0.000206 + 8 × $0.0000131 + 32 × $0.00000222 = **$0.00038184** a second, so $1.37 for a session of 60 minutes and $2.06 for one of 90.

**A run** takes its pages ÷ its speed, plus 600 s for each session it needs (milestone 5's allowance for start, readiness and scale-down). The ceiling is every session at 90 minutes, with the system at half the assumed speed.

**The speeds are all assumed.** No figure for these versions on an L4 was found. They are set from published figures on larger cards, scaled down by between 2.6 and 6.8 times, which is how an L4 compares with an A100 80GB in arithmetic and in memory bandwidth (from the makers' specifications, not checked again here).

| System | Assumed pages a second on the L4 | From |
|---|---|---|
| GLM-OCR, PaddleOCR-VL, OvisOCR3 | 0.5 | Milestone 5's figure. Published on an A100: 2.72, 3.87 and 2.88 at concurrency 100, so 0.40 to 1.49 scaled |
| Qwen 3.5 4B | 0.3 | Published: 5,860 output tokens a second on an H200, prompts not described. Scaled 8 to 16 times down, at about 1,160 tokens a page, 0.32 to 0.63; images make it slower |
| MinerU, `standard` | 0.35 | Published on an A100: 1.78, so 0.26 to 0.68 |
| olmOCR | 0.4 | Published for its first version: 1,288 pages in 17 min 10 s on an L40S, 1.25 a second, and the L4 is about a third of that card |
| PaddleOCR's toolkit | 0.6 | Published on an A100: 3.87, so 0.57 to 1.49 |
| Docling | 0.5 | Published on an L4 for an early version: 0.49 s a page, but 1.6 s where text recognition ran, as it must on every OmniDocBench page |

| Task and run | Pages | Pages a second | Seconds | Planned | Sessions at most | Ceiling |
|---|---|---|---|---|---|---|
| 10.12: weights, CPU only | | | | $0.06 | 3 | $0.12 |
| 10.12: PaddleOCR-VL on vLLM and on SGLang, OvisOCR on vLLM, 45 min each | | | 8,100 | $2.95 | 6 of 60 min | $8.25 |
| 10.13: four toolkits, 45 min each | | | 10,800 | $3.93 | 8 of 60 min | $11.00 |
| 10.14: our pipeline with GLM-OCR, OmniDocBench and our set | 1,891 | 0.5 | 4,382 | $1.60 | 2 | $4.12 |
| 10.14: the SDK, 300 pages for cost, and our set | 540 | 0.5 | 1,680 | $0.61 | 1 | $2.06 |
| 10.14: PaddleOCR-VL, OmniDocBench | 1,651 | 0.5 | 3,902 | $1.42 | 2 | $4.12 |
| 10.14: PaddleOCR-VL, olmOCR-bench and our set | 1,643 | 0.5 | 3,886 | $1.41 | 2 | $4.12 |
| 10.14: OvisOCR, OmniDocBench | 1,651 | 0.5 | 3,902 | $1.42 | 2 | $4.12 |
| 10.14: OvisOCR, olmOCR-bench and our set | 1,643 | 0.5 | 3,886 | $1.41 | 2 | $4.12 |
| 10.14: Qwen 3.5 4B, OmniDocBench | 1,651 | 0.3 | 6,703 | $2.44 | 3 | $6.19 |
| 10.14: Qwen 3.5 4B, olmOCR-bench and our set | 1,643 | 0.3 | 6,677 | $2.43 | 3 | $6.19 |
| 10.15: GLM-OCR on SGLang, OmniDocBench | 1,651 | 0.5 | 3,902 | $1.42 | 2 | $4.12 |
| 10.15: PaddleOCR-VL on SGLang, OmniDocBench | 1,651 | 0.5 | 3,902 | $1.42 | 2 | $4.12 |
| 10.16: PaddleOCR's toolkit, OmniDocBench | 1,651 | 0.6 | 3,352 | $1.22 | 2 | $4.12 |
| 10.16: PaddleOCR's toolkit, olmOCR-bench and our set | 1,643 | 0.6 | 3,338 | $1.22 | 2 | $4.12 |
| 10.16: Docling, OmniDocBench | 1,651 | 0.5 | 3,902 | $1.42 | 2 | $4.12 |
| 10.16: Docling, olmOCR-bench and our set | 1,643 | 0.5 | 3,886 | $1.41 | 2 | $4.12 |
| 10.16: olmOCR, OmniDocBench | 1,651 | 0.4 | 4,728 | $1.72 | 2 | $4.12 |
| 10.16: olmOCR, olmOCR-bench and our set | 1,643 | 0.4 | 4,708 | $1.71 | 2 | $4.12 |
| 10.16: MinerU, OmniDocBench | 1,651 | 0.35 | 5,317 | $1.94 | 2 | $4.12 |
| 10.16: MinerU, olmOCR-bench and our set | 1,643 | 0.35 | 5,294 | $1.93 | 2 | $4.12 |
| **Total** | | | 96,247 (26.7 hours) | **$35.10** | 54 | **$95.66** |

- Totals are of the exact amounts, so a column may differ from its sum by a cent or two.
- The SDK's own olmOCR-bench run is 5.11's. If January drops it (C126), add $1.41 here.
- Scoring runs on a computer of the owner's and costs nothing. OmniDocBench's formula metric runs there under emulation, for ten full runs, so it needs planning for time.
- Not counted: building and pulling the toolkits' images, expected to be cents, but its time comes out of the first session. Storage stays under Modal's free 1 TiB.

**Outside the plan.** One Tier 2 recogniser on OmniDocBench alone, with its start: $2.40 at 0.5 pages a second. Hosted services: 500 pages at Azure's $16, Google's $10 and AWS's $8.50 per 1,000 come to $8.00 + $5.00 + $4.25 = **$17.25**. The rest of D20's $25 allows one of them to be run again. Mistral would add $2.00.

### Month by month, with milestone 11

Both milestones draw on the same $25 a month. Milestone 11's figures are those of its own draft, which plans $14.30.

| Month | Before both | Milestone 10 | Milestone 11 | Planned in all |
|---|---|---|---|---|
| January | Milestones 4, 5, 6 and 12: $2.43 + $5.18 + $1.18 + $0.16 = $8.95 | — | 11.7, in 5.11's session: $0.50 | $9.45 |
| February | 6.8 and 12.7, if January had no room: $1.01 | 10.12 and 10.14: $15.76 | **First:** 11.8, $2.40, and 11.9, $1.16. 11.7 if January had no room: $0.68 | $19.32, or $21.01 |
| March | — | 10.13, 10.15 and 10.16: $19.34 | 11.10 with GLM-OCR, $1.27, and 11.12, $0.85 | $21.46 |
| April | — | Overruns, then Tier 2 | 11.11, $1.68; 11.10 with Qwen, $1.27; two techniques, $5.00 | $7.95, and $17.05 free |

- **Will the guard allow it?** It counts a session at its full ceiling until 24 hours after its end. Worked through session by session at the planned costs, February takes three days of sessions and March two, and neither month is refused.
- **What January leaves.** $15.55 if everything goes to plan; nothing if milestones 4, 5 and 6 run to their ceilings, which come to $28.27 alone and push 6.8 into February. If at least $5 is free once those milestones' sessions are done, 10.12 may use it.
- **If everything runs at half the assumed speed**, this milestone costs about $63 instead of $35. It then takes February, March and April, and most of milestone 11 moves to May.

**Clashes with milestone 11, and how they are settled**

- **11.8 (batching) must come before 10.14**, and this schedule allows it. If it changes a default, our pipeline's cost figures are measured with the new one. It delays 10.14 by a day or two. The scores of January are not affected.
- **11.9 (concurrency) has the same problem.** Its draft places it in February or March. If it showed that 64 requests at once should be the default, a chart made at 32 would describe a setting no longer in use. So it is placed before 10.14 here.
- **11.10 and 11.12** may also change a default, and there is no room for them before 10.14. If one does, our pipeline with GLM-OCR is measured again on 300 pages ($0.44), and the chart takes the new point.
- **11.11** needs our pipeline's scored run with GLM-OCR, which 10.14 makes (C204).
- **The digital-page path** changes nothing on OmniDocBench and so nothing on the headline chart. Built early and off, as milestone 11 proposes, it lets our olmOCR-bench row with the path be composed without a GPU (C200).
- **When a month is short**, this milestone's OmniDocBench runs come first, then 11.8 and 11.9, then the rest in the order of C217.

**Going faster.** The compute costs the same; what changes is how much of it falls outside the free credit. With the guard at 50, February would hold this milestone, 11.8, 11.9 and January's leftovers, $39.67, of which about $9.67 is beyond the $30 credit. The guard stops at $45, so at most $15 is. Above that, D16's $50 would have to change.

---

## 10.0 Write the milestone 10 task breakdown

**Do**
- This file, after the research it records.
- Amend `plans/02-milestones.md` to record that the breakdowns of milestones 10 and 11 were written on 2026-12-27, before either is current.
- After the owner's answers: amend D12, D14, D19 and D20 and ADR 0005 as agreed, and open one issue per task.

**Accept when**
- The owner has agreed this file, C191–C217 and the answers to the questions.
- Every scope item and the exit evidence are covered, as the table in "Coverage" shows, or the owner has agreed to what is left out.
- Each task has an issue under milestone 10.

## 10.1 The record of terms and versions

Spends nothing.

**Do**
- `docs/benchmark-terms.md` (C212): every recogniser, toolkit, hosted service and dataset of "What is compared", with version, licence, the clauses that matter quoted, URL and date; added to the site's navigation.
- Correct what the reference analysis has wrong, by a dated note there: Marker's weights (question 3), Mistral's terms, Unlimited-OCR's licence.
- Drafts, kept outside the repository, of a request to Datalab and one to Mistral, for the owner to send or not.

**Accept when**
- Each entry has a primary source read within the last seven days, and the page says it is not legal advice.
- For each system the page says, in one word, whether it may be published, and by which clause.
- Nothing has been sent to anyone.
- `just docs-build` passes and every link resolves.

## 10.2 The result format for toolkits, services and full cost

Spends nothing.

**Do**
- The next version of the result schema and its models: a system may be a toolkit (its version, environment, engine if it has one, and effective configuration) or a hosted service (its product version, region, list price with source and date); a run without an engine; the envelope and the cost per 1,000 pages (C195, C196); the GPU's use; whether a PDF's own text was read (C200).
- `cost`: the full cost from the containers' resources and the guard's price table, at the requests and the limits.
- `GLOSSARY.md`: **Toolkit**, **Hosted service**, **Envelope** and **Error class**.

**Accept when**
- Files written under the present version still validate, and the models and the schema agree in a test.
- A hosted result may be committed only with a list price, its source and a date, and never with a compute cost. A toolkit result still needs a Modal run.
- The envelope's price is computed to the cent in a test, for one container and for two, and is the same.
- The writer's refusals of secrets, addresses and home directories hold for the new fields, provider keys and account numbers included.
- `just check` passes.

## 10.3 The runner on Modal

Spends nothing: built against the **simulator**, as milestone 6 was. Needs 10.2.

**Do**
- An app that runs a system over a benchmark's pages wholly on Modal (C195): our pipeline as a client container beside the engine's; a toolkit as one container (used from 10.5). Its source is an export of the commit, as the Modal target's is.
- The timed full run that writes two result files (C198), the first-50-pages check (C216), and resuming after an interruption.
- Pages go up and predictions come back through a Volume that the session deletes at its end. No dataset page stays on Modal.
- A local mode that runs the same code against the simulator, without Modal.

**Accept when**
- In local mode, a run over the fixtures writes both files; its window and cost match figures worked out by hand from its records.
- An interruption leaves the accuracy run resumable, and the throughput file comes only from an unbroken stretch of at least 300 pages.
- The guard's ceiling, computed from the built app, is $0.00038184 a second, in a test; an app whose containers do not add up to the envelope is refused.
- A run that the first 50 pages show to be over the limit stops, and says what the whole would cost.
- No test contacts Modal, and `just check` passes.

## 10.4 PaddleOCR-VL and OvisOCR: profiles and engines

Spends nothing. Needs question 2.

**Do**
- Recogniser profiles for both, from their cards at the pinned revisions. PaddleOCR-VL has its own prompts and image limits for each kind of region, and answers a table in a cell-token notation (OTSL) that has to become HTML. Those tokens are special tokens, which an engine drops unless asked not to. OvisOCR reads a whole page, leaves image tags in its Markdown, and its card prescribes a clean-up of repeated endings.
- Engine definitions: vLLM for both and SGLang for PaddleOCR-VL, with context lengths checked as C59 does, no remote code, and weights manifests with sizes and SHA-256.
- Correct the note in Qwen's profile that says an A/B "in milestone 5 checks" its greedy decoding. No run of milestone 5 uses Qwen, and choosing a setting on a benchmark is ruled out (C194).

**Accept when**
- Golden tests cover a table with merged cells, an unfinished one and a malformed one; a failed conversion is a failed element, never an empty success.
- OvisOCR's clean-up is tested on the cases its card describes, and applies to its profile alone.
- Both parse the fixtures against the simulator, in the shape each needs.
- `NOTICE` records both recognisers, and anything adapted from their projects.
- The GPU-free tests of the engine definitions cover the three new ones, and `just check` passes.

## 10.5 The toolkit runner, with Docling

Spends nothing. Needs 10.2, 10.3 and question 8.

**Do**
- The part every toolkit shares: a locked environment, its Modal image, the shipped configuration and the check against it (C194), offline mode (C203), a folder in and one Markdown file a page out, completion times, retries and failed pages (C199), resuming.
- Docling 2.159.2 as the first: its standard pipeline, on the GPU.
- Record each environment's licences on the benchmark page, and its known advisories as the other environments' are.

**Accept when**
- Docling runs on the CPU over the fixtures in CI, its output is scored by both official scorers, and its result file validates.
- A changed setting that is not on the allowed list fails a test.
- With the network blocked, a run completes; with a planted provider key, no process of the toolkit sees it.
- A page made to fail is retried, then counted as failed and scored on what was written.
- `just check` passes.

## 10.6 MinerU

Spends nothing. Needs 10.5.

**Do**
- MinerU 4.5.6 through the shared runner: the `standard` tier, with the engine it installs for Linux with a GPU. Read from the release which model revision it downloads, and pin it.
- Its remote parsing, update check and document library stay unused.

**Accept when**
- The `basic` tier, which needs no GPU, runs over the fixtures on the CPU as a check of the plumbing. It is never a result.
- The effective configuration differs from the shipped one only in the allowed settings.
- The benchmark page states MinerU's licence and that MinerU is used.

## 10.7 olmOCR and PaddleOCR's toolkit

Spends nothing. Needs 10.5.

**Do**
- olmOCR 0.4.27 with its FP8 model, named explicitly, and PaddleOCR 3.8.0 with pipeline v1.8, each with the engine version it asks for.
- PaddleOCR's documentation serves its images and archives from its maker's own registry. Install from PyPI and Hugging Face instead, where a revision can be pinned, and stop if a needed file is only there.

**Accept when**
- Both run over the fixtures with the simulator in place of their engine, end to end, and their output reaches the scorers.
- An engine that stops mid-run leaves no page marked done that was not.
- Which of PaddleOCR's models run on the GPU, and which on the CPU, is stated.

## 10.8 Our document set: sources and pages

Spends nothing. Needs question 7.

**Do**
- A list of about 60 documents by C206, with the kinds of page each is there for, shown to the owner before anything is added.
- A script that cuts the two pages, removes metadata and attachments, makes the image-only copies, and writes the manifest.
- `NOTICE` and a README for the set: what it is, its limits, how to report a problem with a document.

**Accept when**
- The owner approved the list.
- Every document has a complete row, and its licence page was read and dated.
- A second reader has looked at every page for personal data, and the pull request says so.
- The script makes the same files again, byte for byte, and the whole is at most 25 MB.

## 10.9 Our document set: tests and scoring

Spends nothing. Needs 10.8.

**Do**
- About eight tests a page (C207), each with where its expected text came from.
- A run on the set through the existing olmOCR-bench runner and its official scorer.
- The second session's check, then the owner's sample.

**Accept when**
- Predictions written from the expected text pass every test, and empty ones fail.
- Every test was checked by a second session, with the counts of corrected and dropped tests in the pull request.
- The owner checked one in ten, and at most one in twenty of those was wrong.
- No test's text came from a measured system.

## 10.10 The error breakdown

Spends nothing. Needs 10.2.

**Do**
- `errors`: from a run directory and the scorer's per-sample output, the records of C208 and C209 and the sums of C210, as a JSON file with a schema of its own and no text.
- Keep the scorer's per-sample output in the run directory, where it is not kept already.
- The paired bootstrap of C201.

**Accept when**
- On fixtures with one planted error of each class and each stage, each is classed as planted, and *unknown* is used where the rules leave it open.
- The points by class add up to the points lost, to rounding.
- A test finds no recognised or ground-truth text in the file.
- It runs again from a finished run directory, with no engine and no GPU.
- `just check` passes.

## 10.11 The chart and page for many systems

Spends nothing. Needs 10.2.

**Do**
- The chart of C215, light and dark, and the page's tables for about 11 systems, from result files. The hosted table and its small chart (C211) appear only when such files exist.
- What each system read (pixels, or the file's own text), its failed pages, its GPU use, and which differences are level (C201).
- Until 10.20 switches it over, the page stays as milestone 5 left it.

**Accept when**
- With invented result files in the tests, the chart is stable byte for byte, no two labels overlap, and it can be read without colour.
- A point whose cost is an engine cost, a list price or on another envelope is refused.
- Every figure on the page links to its file, configuration and command, in a test.
- `just readme-check` and `just docs-build` pass.

## 10.12 Start each new recogniser on the GPU

Spends GPU: planned $3.01; ceiling $8.37. Runs only after the owner approves each session. Needs 10.3 and 10.4, and milestones 4 and 5's January runs.

**Do**
- Before asking: work out this file's costs again from January's figures.
- Weights for both recognisers onto the Volume. Then PaddleOCR-VL on vLLM and on SGLang, and OvisOCR on vLLM: start, parse the fixtures, and time 50 pages of OmniDocBench.
- Our pipeline in the envelope with GLM-OCR, long enough to see whether the client or the engine sets the pace.

**Accept when**
- Each engine served, or its failure is recorded with its message after two sessions, and the owner has decided.
- Tables from PaddleOCR-VL arrive with their structure, and the cut-off rate of both is stated.
- The 50-page rates replace the assumed ones in this file. They are planning inputs and are not published.
- Each session's ceiling, the guard's answer and the metered cost are in the pull request; no app is left running.

## 10.13 Start each toolkit on the GPU

Spends GPU: planned $3.93; ceiling $11.00. Runs only after the owner approves each session. Needs 10.5–10.7.

**Do**
- Fix each toolkit's version: the latest release that day, with its licence read again.
- Each in the envelope: start, the fixtures, 50 pages of OmniDocBench, 20 PDFs of olmOCR-bench.
- Check that each uses the GPU for what its documentation says.

**Accept when**
- Each ran from a folder to scored Markdown, or was left out by C216 with the reason.
- Its effective configuration was compared with the shipped one on the real machine.
- Rates and costs are handled as in 10.12, and 10.16 is planned again.

## 10.14 The recognisers on vLLM

Spends GPU: planned $12.75; ceiling $35.05. Runs only after the owner approves each session. Needs 10.9, 10.10 and 10.12, and milestone 11's 11.8 and 11.9 if they are agreed.

**Do**
- In this order: our pipeline with GLM-OCR, and the SDK's cost; PaddleOCR-VL; OvisOCR; Qwen 3.5 4B. For each, OmniDocBench first.
- Score, make the error breakdowns, and note the longest page and the largest result, which milestone 8 left open for real engines (C73, C79).

**Accept when**
- Every run's files validate, score every page, and hold every pin, the envelope, the failed pages and the metered cost beside the computed one.
- Our pipeline with GLM-OCR scores within 1.0 of its January figure, or the task stops and asks.
- The predictions and per-sample files of every run are kept until milestone 11 closes.
- The owner approved the result files before the push; no app is left running.

## 10.15 GLM-OCR and PaddleOCR-VL on SGLang

Spends GPU: planned $2.84; ceiling $8.25. Runs only after the owner approves each session. Needs 10.14.

**Do**
- OmniDocBench in full with each, with the settings of C59.

**Accept when**
- As in 10.14. The page says how far each engine's score and cost lie from the other's, and whether the scores are level.
- A request that SGLang refused for its length is counted as a failure and named.

## 10.16 The toolkits

Spends GPU: planned $12.57; ceiling $32.99. Runs only after the owner approves each session. Needs 10.13 and 10.14.

**Do**
- PaddleOCR's toolkit, Docling, olmOCR, then MinerU: OmniDocBench for all four first, then olmOCR-bench with our set, the cheapest first, so that a short month cuts by C217.

**Accept when**
- As in 10.14, except that the error breakdown has no stage.
- Each row says what it read, how many pages failed, and how much of the GPU it used.
- Every cut is named.

## 10.17 The hosted services' adapters

Spends nothing. Only if question 4 is answered yes.

**Do**
- One small client for each service agreed, against a local stand-in made from its public documentation: send a PDF, wait, take its Markdown. Keys come from the environment and reach no file.
- The 500 PDFs' list (C211), and a spending cap that stops the run before it is passed.

**Accept when**
- Against the stand-ins: success, a refusal, a rate limit, a timeout, and an interruption that resumes without paying twice for a page.
- A planted key is in no file or log, and the cap stops a run in a test.
- No provider was contacted.

## 10.18 The hosted services

Spends about $17.25 at the providers, cap $25 (D20). Runs only after the owner approves it, on accounts the owner opened. Needs 10.17.

**Do**
- Read the terms again (C212). Set AWS's opt-out and show that it is on.
- 20 pages each, then the owner's go-ahead, then the rest. Score all systems on the 500.
- Afterwards the owner deletes the keys and stored files.

**Accept when**
- Each result file has the product version, region, dates, list price with its source, and what the provider billed.
- What each provider's clause asks to be disclosed is on the page, and AWS has been sent what its clause requires, by the owner.
- The owner approved the comparison before the push.

## 10.19 Tier 2 and a CPU floor (optional)

Spends GPU: about $2.40 for each recogniser on OmniDocBench alone. Only when 10.16 is done and the month has room.

**Do**
- One pull request for each recogniser the owner picks, in the order MiniCPM-OCR 1.0, LightOnOCR-3 0.8B, Qwen 3.5 2B, Unlimited-OCR-2.
- The floor D13 asks for: Tesseract 5.5 (Apache-2.0) in the envelope without the GPU, at its default settings.

**Accept when**
- As in 10.14, or the owner has said that Tier 2 is not run, and the page says so.

## 10.20 Publish the page

Spends nothing. Needs 10.14–10.16, and 10.18 if it runs.

**Do**
- Terms read again within seven days (C212).
- The chart and page switched to the full set; the error breakdown on a page of its own; the README's figure and its table of comparisons.
- Milestone 8's two open limits settled from real results (C73, C79). Rows V8, V9, V12 and V28 updated.
- The full draft shown to the owner, privately, before any push.

**Accept when**
- Every figure links to its result file, configuration and command, and a test holds that.
- Each published figure of somebody else's is labelled with its source and is no point on the chart.
- The page says what was not run, what was cut, and what the comparison does not show.
- The owner approved the exact draft.

## 10.21 Close the milestone

**Do**
- Check every deviation row (D29, D34); set the spend against this file; set the version, as earlier closes did.

**Accept when**
- Milestones 5 and 6 have closed, and no other issue of this milestone is open.
- No app is running on Modal, no dataset page is left on a Volume, and no provider key is left.
- The release exists after the owner tags it, and its title names milestone 10.

## Coverage

| From `plans/02-milestones.md` and the decisions | Where |
|---|---|
| Tier 1 recognisers on vLLM (D12) | 10.4, 10.12, 10.14; with the newer versions if question 2 is agreed |
| GLM-OCR and PaddleOCR-VL-1.6 on SGLang as well (D14) | 10.4, 10.12, 10.15; with 1.8 if question 2 is agreed |
| The six open-source toolkits on the same GPU (D19) | Docling 10.5; MinerU 10.6; olmOCR and PaddleOCR's 10.7; the GLM-OCR SDK, milestone 5 and 10.14; all run in 10.13 and 10.16. **Marker is left out unless its maker agrees** (question 3) |
| The four hosted services on the 500-page subset (D20) | 10.17, 10.18, for three of them if question 4 is agreed; **Mistral is left out unless it agrees** |
| Our own document set (D18) | 10.8, 10.9; run in 10.14 and 10.16 |
| Tier 2 if budget remains (D13) | 10.19 |
| Every figure links to its result file, configuration and command | 10.2, 10.11, 10.20 |
| Provider terms re-read and recorded before publication | 10.1, 10.18, 10.20 (C212) |
| What milestone 11 chooses from (D21) | 10.10, 10.14 (C208–C210) |
| Left here by earlier milestones: raw outputs (milestone 5, question 10); the job time limit and result size (C73, C79); an A100 (V28); more containers (C55, C126) | C213; 10.14 and 10.20; C202 |

## The research record

Read on 2026-12-27 at the addresses given, unless a row says otherwise. *Published* figures are their authors' own and were not checked.

| Subject | What was found | Source |
|---|---|---|
| Qwen 3.5 4B and 2B | Apache-2.0; last changed 2026-03-02 | [4B](https://huggingface.co/Qwen/Qwen3.5-4B), [2B](https://huggingface.co/Qwen/Qwen3.5-2B) |
| GLM-OCR | MIT; last changed 2026-09-11 | [card](https://huggingface.co/zai-org/GLM-OCR) |
| PaddleOCR-VL-1.8 | Apache-2.0; its card dates the release 2026-12-03, as GitHub dates PaddleOCR 3.8.0. Same recognition architecture as 1.6, new weights, new layout model. Published: 97.44 on OmniDocBench v1.6, against 96.33 on 1.6's own card; its page-level figures use a page-straightening option that is off by default | [card](https://huggingface.co/PaddlePaddle/PaddleOCR-VL-1.8), [1.6's card](https://huggingface.co/PaddlePaddle/PaddleOCR-VL-1.6), [report](https://arxiv.org/abs/2612.04209) |
| PaddleOCR-VL's tables | The toolkit asks "Table Recognition:", keeps special tokens for tables, and converts OTSL to HTML | [PaddleX 3.8.0](https://github.com/PaddlePaddle/PaddleX/blob/v3.8.0/paddlex/inference/pipelines/paddleocr_vl/pipeline.py) |
| PP-DocLayoutV4 | Apache-2.0; its ONNX build last changed on 2026-12-15 | [model](https://huggingface.co/PaddlePaddle/PP-DocLayoutV4_onnx) |
| OvisOCR3 | Apache-2.0; created 2026-10-21; reads whole pages. Published: 96.74, and 96.58 for OvisOCR2 | [card](https://huggingface.co/ATH-MaaS/OvisOCR3), [OvisOCR2's](https://huggingface.co/ATH-MaaS/OvisOCR2) |
| Tier 2 | Licences and revisions as in the table above | [MiniCPM-OCR 1.0](https://huggingface.co/openbmb/MiniCPM-OCR-1.0), [LightOnOCR-3 0.8B](https://huggingface.co/lightonai/LightOnOCR-3-0.8B), [Unlimited-OCR-2](https://huggingface.co/baidu/Unlimited-OCR-2) |
| Xiaomi-OCR-0 | Apache-2.0; created 2026-09-29 | [card](https://huggingface.co/xiaomi-research/Xiaomi-OCR-0) |
| vLLM 0.36.0 | Released 2026-12-25; the architectures it lists | [supported models](https://github.com/vllm-project/vllm/blob/v0.36.0/docs/models/supported_models.md), [registry](https://github.com/vllm-project/vllm/blob/v0.36.0/vllm/model_executor/models/registry.py) |
| SGLang 1.0.1 | Released 2026-12-22; PaddleOCR-VL 0.9B, 1.5 and 1.6 share one recipe, and remote code should stay off | [PaddleOCR-VL's page](https://github.com/sgl-project/sglang/blob/v1.0.1/docs/cookbook/autoregressive/Baidu/PaddleOCR-VL.mdx), [Unlimited-OCR-2's](https://github.com/sgl-project/sglang/blob/v1.0.1/docs/cookbook/autoregressive/Baidu/Unlimited-OCR-2.mdx) |
| Docling 2.159.2 | Released 2026-12-23; MIT; formula transcription is off by default | [repository](https://github.com/docling-project/docling/tree/v2.159.2), [options](https://github.com/docling-project/docling/blob/v2.159.2/docling/datamodel/pipeline_options.py), [models](https://huggingface.co/docling-project/docling-models) |
| MinerU 4.5.6 | Released 2026-12-26, the fourth release in two days; `standard` is the default for PDFs. Published: 95.71 | [licence](https://github.com/opendatalab/MinerU/blob/mineru-4.5.6-released/LICENSE.md), [tiers](https://github.com/opendatalab/MinerU/blob/mineru-4.5.6-released/docs/en/usage/tiers.md) |
| olmOCR 0.4.27 | Released 2026-03-12; Apache-2.0; needs vLLM 0.11.2 and at least 12 GB of GPU memory | [repository](https://github.com/allenai/olmocr/tree/v0.4.27), [model](https://huggingface.co/allenai/olmOCR-2-7B-1025-FP8) |
| Marker 2.2.1 | Released 2026-12-07. Its README says the weights are free for research, personal use and small companies; the licence file adds the clause on competing products, which has no such exception | [README](https://github.com/datalab-to/marker/blob/v2.2.1/README.md), [Surya 2.5's licence](https://huggingface.co/datalab-to/surya-ocr-2.5/blob/main/LICENSE), [Indra's](https://huggingface.co/datalab-to/indra-ocr/blob/main/LICENSE) |
| Azure | "Competitive Benchmarking" in the Universal License Terms for Online Services; "Limit on Customer use of service output" under Foundry Tools | [online services](https://www.microsoft.com/licensing/terms/product/ForOnlineServices/all), [Azure](https://www.microsoft.com/licensing/terms/productoffering/MicrosoftAzure/MCA), [data handling](https://learn.microsoft.com/en-us/azure/foundry/responsible-ai/document-intelligence/data-privacy-security), [prices](https://prices.azure.com/api/retail/prices) |
| Google | "Benchmarking" (section 7 of the general terms) and "Use Restrictions for AI/ML Services" (section 17), last modified 2026-12-20 | [service terms](https://cloud.google.com/terms/service-terms), [data handling](https://docs.cloud.google.com/document-ai/docs/security), [versions](https://docs.cloud.google.com/document-ai/docs/layout-parse-chunk), [prices](https://cloud.google.com/document-ai/pricing) |
| AWS | Section 1.8 on benchmarks; 50.3 on storing and using content, and the opt-out | [service terms](https://aws.amazon.com/service-terms/), [Textract Insights](https://docs.aws.amazon.com/textract/latest/dg/amazon-textract-insights.html), [prices](https://aws.amazon.com/textract/pricing/) |
| Mistral | Commercial terms effective 2026-09-25: 4.1 and 4.2 on data, 6.1 on confidentiality, 14.4 on publicity. OCR 4.1 at $4 per 1,000 pages | [terms](https://legal.mistral.ai/terms/commercial-terms-of-service), [model](https://docs.mistral.ai/models/ocr-4-1) |
| LlamaParse, Reducto | Benchmarks published only with consent | [LlamaIndex](https://www.llamaindex.ai/terms-of-service), [Reducto, 5.2(c)](https://reducto.ai/terms) |
| OmniDocBench | Still v1.6 at the pinned revision; "for research purposes only and not for commercial use"; [bug 238](https://github.com/opendatalab/OmniDocBench/issues/238) still open | [card](https://huggingface.co/datasets/opendatalab/OmniDocBench) |
| olmOCR-bench | Still at the pinned revision; ODC-BY, whose section 2.4 gives no rights in the individual contents | [card](https://huggingface.co/datasets/allenai/olmOCR-bench), [licence](https://opendatacommons.org/licenses/by/1-0/) |
| Speeds on an A100 80GB | OmniDocBench v1.6, published by PaddleOCR's authors, Table 8 | [report](https://arxiv.org/html/2612.04209v1) |
| Docling on an L4 | Published in January 2025, for an early version | [report](https://arxiv.org/html/2501.17887v1) |
| olmOCR on an L40S | Published in 2025, Appendix B | [paper](https://arxiv.org/html/2502.18443v3) |
| Qwen 3.5 4B on an H200 | Published in SGLang's release notes for 1.0.0; the prompts are not described | [change](https://github.com/sgl-project/sglang/pull/50306) |
| Tokens a page | Published: 1,158 on average for a 4B model's transcription | [LightOnOCR-3's card](https://huggingface.co/lightonai/LightOnOCR-3-0.8B) |
| Modal | Prices; $30 a month of credit on the Starter plan; any container may be stopped early | [prices](https://modal.com/pricing), [pre-emption](https://modal.com/docs/guide/preemption) |
| Sources for our set | US federal works, the Commission's CC BY 4.0, the Open Government Licence v3, arXiv's licence choices, and works published before 1931 | [USA.gov](https://www.usa.gov/government-copyright), [European Commission](https://commission.europa.eu/legal-notice_en), [OGL](https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/), [arXiv](https://info.arxiv.org/help/license/index.html), [Cornell](https://guides.library.cornell.edu/copyright/publicdomain) |
| Tesseract | 5.5.6, released 2026-12-19; Apache-2.0 | [repository](https://github.com/tesseract-ocr/tesseract) |

**Not established**

- Any speed on an L4 for the versions named here.
- Whether PaddleOCR-VL-1.8 runs on the two pinned engines. Its card was tested with vLLM 0.19.0, and its report timed 0.33.0.
- Whether an engine passes PaddleOCR-VL's table tokens through as our client asks. 10.12 checks it.
- Which toolkits need more than 24 GB of GPU memory with all their models loaded.
- How long OmniDocBench's formula metric takes for a full run under emulation. 5.10 will show it.
- Whether Azure's formula add-on is needed for Layout's Markdown to hold formulas; the price above assumes it is.
- Whether a court or the makers would read the clauses above as this file does.
