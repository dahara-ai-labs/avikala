# Milestone 10: Benchmark campaign — task breakdown

| | |
|---|---|
| Version | v3 — 2026-12-27 (after the second review: an earlier schedule, retries, the order of a timed run, averages by page). v2 — 2026-12-27. v1 — 2026-12-27 |
| State | Draft, not yet agreed by the owner |
| Goal | The accuracy-versus-cost chart: our **pipeline** with each Tier 1 **recogniser**, and the open-source toolkits on the same GPU, all scored, timed and priced in the same way |
| Exit evidence | A published benchmark page where every figure links to its **result file**, configuration and command (10.20); licences and terms re-read and recorded before publication (10.1, 10.20); the milestone's release tagged, as the next minor version in the order milestones close (10.21) |
| Real GPU | Planned about **$41.52**: in January and February if the free tasks are merged in time, otherwise from February to April; inside the free monthly credit either way. At half the assumed speed about $72. Every session at its limit would come to $107.34. The milestone plan says $40–60. Working in "What it costs" |
| Hosted services | Recommended: none (question 4). If the owner wants them, about $4.14, billed by the providers |

This milestone is on track B, after milestones 4, 5 and 6 and before 11. Thirteen of its tasks (10.1–10.11, with 10.7b and 10.7c) spend nothing and need no result from January, so they can start once the owner agrees this file. The runs (10.12–10.16) follow the January runs of milestones 4 to 6.

Decision IDs (D12, …) refer to [`plans/01-decisions.md`](01-decisions.md), defect IDs to [`plans/00-reference-analysis.md`](00-reference-analysis.md), row IDs (V8, …) to [`docs/deviations.md`](../docs/deviations.md), C51–C66 to the [milestone 4 breakdown](milestone-04-inference-on-modal.md), C111–C130 to the [milestone 5 breakdown](milestone-05-evaluation-harness.md) and C171–C190 to the [milestone 6 breakdown](milestone-06-modal-target.md). C231 onward belong to milestone 11's breakdown, written at the same time.

**How figures are marked.** *Published* is somebody else's figure, with its source. *Assumed* is a planning number nobody has measured. No figure here is a score or a speed of this project.

## Questions for the owner

1. **The money and the months.** Recommended: approve **$41.52** as the plan. *Its bounds:* about $72 if every system runs at half the assumed speed, and $107.34 if every session ran to its limit. Each session is still approved on its day, and a task that would pass its planned figure by half stops and asks.
   - **Start in January if we can (recommended).** January's own runs are planned at $8.95, and credit left over at the month's end is lost. With the guard's budget at $35 instead of $30 for January and February, the recognisers run in January, the toolkits and SGLang in February, and milestone 11 finishes in March. Planned: $26.94, $27.08 and $13.33 a month, all inside the $30 credit. It needs the free tasks merged and milestones 4 to 6's runs done by about 20 January.
   - *What it gives up:* the $5 cushion. The guard would let a month reach the whole credit, so a cost it learns of only later, such as building an image, could be charged to you. We expect cents.
   - **If January is missed,** the budget stays at $30 and the same runs take February, March and April. Nothing else changes.
   - **If a month runs short,** Tier 2 is not run, and olmOCR-bench is then compared on 500 of its pages for every system alike, which saves up to $2.97. Anything beyond that comes back to you.
2. **Measure the newer versions of two recognisers?** D12 names PaddleOCR-VL-1.6 and OvisOCR2. PaddleOCR-VL-1.8 came out on 3 December and OvisOCR3 in October, from the same makers, at the same size and under the same licence (Apache-2.0). Recommended: **measure the newer ones in their place**, and change D12 and D14 to say so. A chart published in spring with superseded versions would look out of date, and PaddleOCR's own toolkit now runs 1.8 by default. *What it gives up:* we could not say how much the new versions improved. Measuring all four instead adds about $9.54, with PaddleOCR-VL-1.6 on SGLang too, as D14 has it.
3. **Leave Marker out?** The licence of the model weights Marker needs forbids any use, for any purpose, by someone who makes available a product or service that competes with its maker's. It makes no exception for research. This project publishes a document parser, so the clause most likely applies, and ADR 0005 allows a measuring tool only where its licence permits the use. The reference analysis missed the clause for Marker. Recommended: **leave it out unless its maker, Datalab, agrees in writing**, for the weights and for what they produce. 10.1 drafts the request for you to send. *What it gives up:* one of D19's six toolkits. Adding it later costs about $3.98.
4. **Leave hosted services out?** D20 names four. Recommended: **yes, leave them out**, change D20, and cite their list prices with source and date.
   - Our claim is about open pipelines people host themselves (ADR 0004). It does not need them.
   - Every provider restricts what a project like this one may do. Azure, Google and AWS allow benchmarks to be published, even by a competitor. But Azure forbids using the service to improve a competing product "directly or indirectly", Google forbids using it to develop one, and AWS, the narrowest, forbids using it "to generate Content for the express purpose of" training an AI model or developing a "substantially similar" one. A benchmark may well fall outside AWS's words, but one service is not a comparison. This project builds a document parser, in public, by comparing itself with others. We could promise not to act on the results, but could not show it. Mistral counts "performance information" as confidential and forbids using its name publicly without approval.
   - You ruled for milestone 5 that no page goes to the GLM vendor's cloud and no real vendor key is used. This keeps to the same line.
   - D20's sample, 500 pages of olmOCR-bench, is not on offer in either case: its licence covers the collection, and nothing we hold allows us to send the documents inside it to a provider. So D20 changes whichever way you answer.
   - *What it gives up:* readers cannot see on our page how a paid service would have scored. *If you want them anyway:* Azure, Google and AWS, on the 120 pages of our own document set (question 6), which are openly licensed, so anyone can repeat the test. That costs about $4.14 and three accounts of yours with a payment card. The sample is small.
5. **The rules of the comparison.** Recommended, as one set:
   - **Same machine, full cost.** Milestone 5's chart prices the **engine** alone, because layout detection runs on your Mac. That would flatter us beside a toolkit whose container does everything. So every system runs wholly on Modal in the same amount of compute (one L4, 8 cores, 24 GiB), and the chart shows the full cost per 1,000 pages. Our points will look worse than on milestone 5's chart.
   - **Each toolkit as its own documentation sets it up for one GPU in production**, once. What its defaults leave out counts against it, and the page says so: Docling, for example, does not transcribe formulas unless asked.
   - **Our serving settings will have been tuned for this GPU, and theirs will not.** Two things are tuned, by milestone 11, before these runs: how much work the engine takes at once (11.8, with GLM-OCR and with Qwen 3.5 4B) and how many regions our client sends at once (11.9). Both are chosen for speed alone, on about 300 pages that no benchmark and no score here uses, and a setting that changes the text is not taken. PaddleOCR-VL's and OvisOCR's engines are not tuned; only the client's number, which all of ours share, reaches them. Recommended: allow it, freeze the settings before the first run, and say so beside the chart, with GLM-OCR's speed before the tuning in the table. *If you want no tuning,* 11.8 and 11.9 simply run after the campaign.
6. **Our own document set.** Recommended: 60 documents and 120 pages, only public domain, CC0, CC BY 4.0 or the UK's Open Government Licence, committed to the repository with their sources. One session drafts the tests, a second checks every one against the page, and you spot-check one in ten. **Your time: about two hours**, and at most one more if the first check finds too many mistakes. *A smaller set* of 50 documents saves you about a quarter of an hour.
7. **May a toolkit run in an image that Modal builds?** ADR 0005 lets a measuring tool with any licence run in an isolated environment, and lets Modal build images whose added packages are all permissive. A toolkit on Modal is both at once: MinerU comes under its own licence, and the GLM-OCR SDK uses a library under the AGPL. Recommended: **a short amendment**: a tool run only to measure may be installed from its locked environment into an image Modal builds, which is never published. Without it no toolkit can run on the GPU.
8. **Two things earlier milestones left to this one.** *Publishing the raw outputs on olmOCR-bench:* recommended **no**. Its licence covers the collection and gives no rights in the documents inside. What is lost: nobody can check our scores there without running the systems again. Outputs on our own set are published. *More than one GPU container at once:* recommended **no**. It doubles a session's ceiling and leaves the cost per page as it was. What is lost: the project then publishes no figure for how speed grows with more GPUs.

## Ordering: what can start now, and what waits

| Task | Issue | Spends | When | Waits for |
|---|---|---|---|---|
| 10.0 Write the milestone 10 task breakdown | #233 | No | Now | — |
| 10.1 The record of terms and versions | — | No | **Now** | Questions 2–4 for what it lists |
| 10.2 The result format for toolkits and full cost | — | No | **Now** | Question 5 |
| 10.3 The runner on Modal | — | No | **Now** | 10.2 |
| 10.4 PaddleOCR-VL and OvisOCR: profiles and engines | — | No | **Now**; merged after 5.11, or earlier with the proof it asks for | Question 2 |
| 10.5 The toolkit runner, with Docling | — | No | **Now** | 10.2, 10.3, question 7 |
| 10.6 MinerU | — | No | **Now** | 10.5 |
| 10.7 olmOCR | — | No | **Now** | 10.5 |
| 10.7b PaddleOCR's toolkit | — | No | **Now** | 10.5 |
| 10.7c The GLM-OCR SDK in the envelope | — | No | **Now** | 10.5 |
| 10.8 Our document set: sources and pages | — | No | **Now**, its speed-test pages first | Question 6 |
| 10.9 Our document set: tests and scoring | — | No | **Now** | 10.8 |
| 10.10 The error breakdown | — | No | **Now** | 10.2 |
| 10.11 The chart and page for many systems | — | No | **Now** | 10.2 |
| 10.12 Start each recogniser on the GPU | — | GPU, about $3.99 (ceiling $11.12) | January, else February | 10.3, 10.4; milestones 4 and 5 |
| 10.13 Start each toolkit on the GPU | — | GPU, about $4.92 (ceiling $13.75) | February, else March | 10.5–10.7c; milestone 5 |
| 10.14 The recognisers on vLLM | — | GPU, about $12.87 (ceiling $32.99) | January, Qwen's olmOCR-bench run in February; else all in February | 10.9, 10.10, 10.12; milestone 11's 11.6b, 11.8 and 11.9 |
| 10.15 GLM-OCR and PaddleOCR-VL on SGLang | — | GPU, about $3.16 (ceiling $8.25) | February, else April | 10.14; 4.7 having shown SGLang on this GPU |
| 10.16 The toolkits | — | GPU, about $16.58 (ceiling $41.24) | February, else March | 10.13, 10.14 |
| 10.17 The hosted services' adapters | — | No | Only if question 4 is answered that way | 10.2, 10.9 |
| 10.18 The hosted services | — | Providers, about $4.14 (cap $10) | Only if question 4 is answered that way | 10.17, the owner's accounts |
| 10.19 Tier 2 and a CPU floor (optional) | — | GPU, about $2.56 a recogniser | Last, if a month has room | 10.16 |
| 10.20 Publish the page | — | No | After the runs | 10.14–10.16, and 10.18 if it runs |
| 10.21 Close the milestone | — | No | Last | All, and milestones 5 and 6 |

Each task is one GitHub issue and one pull request, opened once the owner agrees this file. 10.1, 10.2, 10.4 and 10.8 can run side by side.

**What January decides.** The rows below hold assumed speeds. They are worked out again, in this file, before 10.12 is approved:

| January's result | What it replaces here |
|---|---|
| 4.5: vLLM's start time | the 600 s allowed for each session, and the 300 s for each restart of an engine |
| 4.6: Qwen 3.5 4B on an L4 | 0.3 pages a second, the least certain figure and the dearest run |
| 4.7: SGLang on an L4, which its GLM-OCR page does not list | whether 10.15 can run on this GPU at all |
| 5.10 and 5.11: both systems' pages per second with GLM-OCR | 0.5 pages a second for every recogniser of about 0.9 billion parameters |
| 5.11: whether the client kept the engine busy | whether 4 cores are enough for layout detection beside one engine |

No January run says how fast a toolkit is. 10.13 measures that on the 100 pages of C198, and 10.16 is planned again from it.

## What is compared

Every row was read at its source on 2026-12-27. Links are in "The research record".

### Recognisers

| Recogniser | Version proposed | Licence | Pinned vLLM 0.36.0 | Pinned SGLang 1.0.1 | Standing |
|---|---|---|---|---|---|
| Qwen 3.5 4B | `851bf6e8`, unchanged since March | Apache-2.0 | Listed | Not needed (D14) | The **reference**'s choice; no newer 4B model of its line was found |
| GLM-OCR | `2e85a628` | MIT | Listed | Cookbook page | Current |
| PaddleOCR-VL | **1.8**, `7ce6ff8e`, in place of 1.6 | Apache-2.0 in its card's metadata. The card still has an author's note to confirm the licence, and there is no `LICENSE` file as 1.6 has; 10.1 records it | Its model class is listed; the version is not named | Listed up to 1.6; 1.8's `config.json` has the same model settings | 1.6 superseded on 2026-12-03 |
| OvisOCR | **OvisOCR3**, `5836ee09`, in place of OvisOCR2 | Apache-2.0 | Qwen 3.5's class, listed; its card pins 0.22.1 | Not needed | OvisOCR2 superseded in October |
| *Tier 2:* MiniCPM-OCR 1.0 | `883ca368` | Apache-2.0 | In the code's registry, not in the docs' table | Its card says supported | Current |
| *Tier 2:* LightOnOCR-3 0.8B | `36d86369` | Apache-2.0 | Qwen 3.5's class | Not needed | Current |
| *Tier 2:* Unlimited-OCR-2 | `cb16b920` | MIT, now stated on its card | Listed | Its page and the release notes of 1.0.0 disagree on whether a release holds it | Current |
| *Tier 2:* Qwen 3.5 2B | `15852e8c` | Apache-2.0 | Listed | Not needed | Current |

One newcomer is on no list: Xiaomi-OCR-0 (Apache-2.0, 0.87 billion parameters, September). OvisOCR3's authors give it 96.83 on OmniDocBench v1.6, above their own 96.74. It is not proposed for Tier 1; it is a candidate for 10.19.

### Toolkits

| Toolkit | Version | Set-up measured (C194) | Code licence | Weights it runs | May we measure it and publish? |
|---|---|---|---|---|---|
| Docling | 2.159.2 | Its standard pipeline on the GPU, with the batch sizes of its GPU guide | MIT | Apache-2.0 and CDLA-Permissive-2.0 | Yes |
| MinerU | 4.5.6 | `standard`, its default tier, with the `full` extra, whose engine is vLLM. The base package would use llama.cpp | MinerU Open Source License: Apache-2.0, plus a commercial licence above 100 million users or $20 million a month, and attribution in online services | Apache-2.0 (its own small models and MinerU2.5-Pro) | Yes. Neither condition reaches us |
| olmOCR | 0.4.27, with olmOCR-2-7B-1025-FP8 | Its own command, which starts vLLM 0.11.2 itself | Apache-2.0 | Apache-2.0 | Yes |
| PaddleOCR's toolkit | 3.8.0, pipeline v1.8 with PP-DocLayoutV4 (its default) | Recognition on a vLLM server of the version its guide names (0.19.0), the rest on the same GPU. Its guide calls the all-in-one default "primarily for rapid validation" | Apache-2.0 | Apache-2.0 | Yes |
| GLM-OCR SDK | 0.1.5 | The vLLM command of its README (0.19.0, multi-token prediction on), layout detection where the SDK puts it by default, on the GPU | Apache-2.0 | MIT and Apache-2.0 | Yes |
| Marker | 2.2.1, with Surya 2.5 and Indra | Not run | Apache-2.0 | A modified OpenRAIL-M licence. Its Attachment A, 2(c), forbids use "for any purpose", the output included, by anyone who "provides or otherwise makes available any product or service that competes" with the licensor's | **Not without Datalab's agreement** (question 3) |

### Hosted services

None is recommended (question 4). This is what their terms say.

| Service | List price per 1,000 pages | May results be published? | What else the terms forbid | What happens to the pages |
|---|---|---|---|---|
| Azure Document Intelligence, Layout (v4.0, 2024-11-30) | $10, and $6 for the formula add-on | **Yes.** A customer with a competing product must, on request, give what is needed to repeat the test, and lets Microsoft test that product in turn | Using "Foundry Tools or data from Foundry Tools to create, train, or improve (directly or indirectly) a similar or competing product or service". Document Intelligence is one of those tools | Kept 24 hours, then deleted; used for nothing else |
| Google Document AI, Layout Parser (v3.5, generally available since 2026-11-18) | $10 | **Yes**, if the disclosure has everything needed to repeat the test and Google may do the same to us | Using the service "or Generated Output to develop a similar or competing product or service"; Google may suspend an account on suspicion | Not used for training. Online requests are not stored; batch files are kept for up to a day |
| AWS Textract Insights, extraction | $8.50, in two US Regions only. Elsewhere the older API, $15 with tables, whose output we would have to turn into Markdown | **Yes**, on the same two conditions, and the details also go to AWS | Section 50.5: using it "to generate Content for the express purpose of training an AI model or service or developing a substantially similar AI model or service" | **Stored and used to improve AWS's services unless an opt-out policy is set** through AWS Organizations |
| Mistral OCR 4.1 | $4 | **Not without written approval.** Section 6.1(b) counts "performance information" as confidential, and 14.4 forbids using its name in public statements | — | Used to run and improve the service. Training depends on an account setting |

- **How the two kinds of clause fit together.** The benchmark clauses of Azure and AWS name competitors and allow them, so publishing a comparison is not the difficulty. The difficulty is the other clause. Azure's and Google's reach the service itself and not only what it returns; AWS's turns on the "express purpose" and is the narrowest. It matters here because this project's work is to improve a document parser, and the comparison is one of the tools it does that with.
- **Still excluded** by ADR 0005, read again today: LlamaParse (no published benchmark without consent) and Reducto (the same, for a competing product). Datalab's own terms page answered 404, so its hosted service stays excluded on the November reading.
- These are readings of public terms, not legal advice.

## Choices this breakdown assumes

C191–C217, from the block C191–C230. Questions 2, 3, 4 and 7 would change settled text (D12, D14, D19, D20 and ADR 0005); nothing is changed until they are answered. No new decision record is planned.

### What runs, and how it is kept fair

| ID | Choice | Used by |
|---|---|---|
| C191 | **The pages.** Every self-hosted system takes the same inputs: OmniDocBench v1.6's 1,651 page images, olmOCR-bench's 1,403 PDFs, both at milestone 5's pins, and our own set (C205). The scorers, their pins and their settings are milestone 5's (C114–C117). A system gets each input as the dataset ships it. If one cannot take an image, the image is wrapped unchanged in a one-page PDF, and the result file says so. | 10.3–10.16 |
| C192 | **A recogniser is measured through our pipeline.** The **two-stage** ones share one layout model, PP-DocLayoutV3 as shipped (ADR 0007), so a difference between two of them is the recogniser's. OvisOCR runs **single-stage**, as it was trained to. Each has its own **recogniser profile**, written from its card (V21). PaddleOCR-VL-1.8's own pipeline uses a newer layout model, PP-DocLayoutV4; that pairing is what PaddleOCR's toolkit measures (C194). | 10.4, 10.14, 10.15 |
| C193 | **SGLang is measured on OmniDocBench only.** The weights are the same as on vLLM, so what can differ is speed and small numerical effects. One full run gives both its score and its cost. If 4.7 shows in January that SGLang does not serve on an L4, 10.15 and SGLang's half of 10.4 fall away and the owner is told. | 10.4, 10.15 |
| C194 | **As its documentation sets it up.** A toolkit runs at its latest release on the day 10.13 starts, in the set-up its own documentation gives for production on one NVIDIA GPU. Where the documentation has a quick start and a recommended production path, the production path is taken, because that is what its maker would ask for. The table in "What is compared" names the set-up; the page quotes the passage it rests on. The engine's version is the one that passage names, and is part of the toolkit. We may set only what the passage sets, where input, output and weights are, Markdown as the output, and offline mode. A test compares the effective configuration with that and fails on any other difference, as C119 does for the SDK. A toolkit is given a whole set of files in one process, by a folder or, where it cannot take one, a list. No setting of anyone's, ours included, is chosen by looking at a score. One extra run, labelled and never the plotted point, may show an accuracy setting that a toolkit's documentation recommends; Docling's formula option is the first candidate, about $1.58. It is not in the plan. | 10.5–10.7c, 10.13, 10.16 |
| C195 | **The envelope: the same compute for every system.** One L4, 8 physical cores and 24 GiB requested, limited to 8 cores and 32 GiB, and nothing outside it. A toolkit runs in one container of that size. Our pipeline runs in two that add up to it: the engine's container of C54 (L4, 4 cores, 16 to 24 GiB) and a client with 4 cores and 8 GiB, which does rasterising, layout detection and assembly. So "same GPU" also covers a toolkit that puts five models on the GPU, and one that leaves the GPU idle while its CPU works: it pays for the GPU all the same. | 10.3, 10.12–10.16 |
| C196 | **Timing that does not look inside a system.** Some toolkits write pages one by one, others in groups of hundreds: olmOCR writes a group of 500 when its last page is done. So no rule may use when a page was finished, and C122's window is not used here. Instead OmniDocBench's 1,651 pages are divided once into **three parts** of 550, 550 and 551, by a fixed seed and in proportion to its ten kinds of source. A system is given each part as one job of its own command, and the clock runs from the command's start to its exit. **The order in every container:** the same command on one fixture page, twice, of which the first run warms the machine and the second, *T₁*, is the time a command takes to start and stop; then, in the first container only, the 100-page check of C216, less *T₁*; then the parts. A run that needs a second container warms it and takes *T₁* there again, and each part uses the *T₁* of its own container. No part is split between containers. Every command gets an empty workspace, because a tool such as olmOCR skips work it finds done. Our engine and any other that stays up between commands is kept from scaling down between them; if it did start again inside a part, that part is thrown away and run again. The system's time is the three parts, each less its *T₁*. It is taken the same way for every system, whether or not its engine stays up between commands, and it needs nobody to say when a system is "ready". Filling up at the start of a part and running dry at its end stay in, for everyone. The spread of the three parts is published beside the figure, and *T₁* too, as the start-up time that the cost leaves out. | 10.2, 10.3, 10.5, 10.12–10.16 |
| C196b | **Cost per 1,000 pages, worked out one way.** The price of the whole envelope a second, $0.00036408 at the requests, × the system's time ÷ 1,651 × 1,000. The price at the limits, $0.00038184, is given as the upper bound. The price is the same for every system, so the ratio of two costs is the ratio of two times. It is warm, at list price, before credits. **Engine cost** (C122) stays in the tables for our pipeline, from milestone 5. | 10.2, 10.3, 10.11 |
| C197 | **Our own settings, and the word tuned.** Our pipeline runs as shipped on the day 10.14 starts. Milestone 11's 11.8 (batching, with GLM-OCR and Qwen 3.5 4B) and 11.9 (regions in flight, shared by all of our recognisers) come first and may change those defaults, for this GPU. The engine settings of PaddleOCR-VL and OvisOCR are not tuned. No toolkit gets the same, so the page says beside the chart that ours alone was tuned here, on what pages, and by how much. Three limits: the pages used are the ones 10.8 sets aside, which are in no benchmark and not in our set; only speed decides, and the text must stay the same; and the settings are frozen, in a commit, before the first run of 10.14 and hold for all of our recognisers they were tested with. If a default did change, our pipeline with GLM-OCR also runs one part of C196 with the old settings ($0.66), and that figure stands in the table, as a speed on 550 pages and never as a point. The other recognisers have none, and the page says so. The engine's saturation and the GPU's use, once a second, are recorded for all. | 10.8, 10.14, 10.20 |
| C198 | **One sample for every check.** The first pages of OmniDocBench are not like the rest: its first 300 hold no newspaper, though the set has 151, and only 9 of its 193 exam papers. So every rate that decides money is taken on the same **100 pages**, drawn by a fixed seed in proportion to the kinds of source, committed before any run and the same for all systems. It is used for the check at the start of a full run (C216) and for the rates of 10.12 and 10.13. No plotted figure comes from it: a point's cost always comes from all 1,651 pages. **Interruptions.** Modal may stop any container early. A part that did not finish is run again from its beginning and its first attempt is thrown away, so nothing resumes inside a timed part. | 10.3, 10.12–10.16 |
| C199 | **Failed pages and retries, the same for all.** Each system is scored on what it wrote (owner, 2026-12-25). A page that failed still counts as failed, and the count stands beside the score. What a system retries by itself, inside its own command, is part of its time. **The plotted score is that of the timed parts alone**, so that a point's score and its cost are those of the same work. What our runner retries comes after the parts, for our pipeline as for a toolkit: the failed pages are given to the same command again, at most twice. The score after these retries stands beside the first in the table, with their time and number of pages, and is never plotted. On olmOCR-bench and our own set, where no cost is measured, the table compares scores after retries, because 5.11's scores were made that way (C118). A toolkit that hides its failures is checked for empty and missing output. | 10.3, 10.5–10.7c, 10.13–10.16 |
| C200 | **Reading a PDF's own text is allowed, and said.** OmniDocBench's pages are images, so every system reads pixels there. Most of olmOCR-bench's PDFs carry text, and Docling and MinerU can read it. Each system's rows say whether it did. Our pipeline reads pixels only, and the page says so: milestone 11 recommends dropping its digital-page path, because it could not be shown to be safe. | 10.14, 10.16, 10.20 |
| C201 | **When a difference counts.** Two overall scores on OmniDocBench closer than 1.0 are called level, the margin of C120 and C121: one audit reports label errors in about 12 % of scored blocks (unverified; section 11.4 of the reference analysis). Beside it, a paired bootstrap over pages (1,000 samples, a fixed seed) gives an interval for each difference from our pipeline, from the per-page metrics already in the result files. The page ranks no two systems that are level. | 10.10, 10.11, 10.20 |
| C202 | **One GPU type and one container** (question 8). No A100 run, though V28 leaves room for one: an A100 80GB costs 3.6 times as much a second, and no part of the scope needs it. `max_containers` stays 1, though C55 and C126 expected this milestone to raise it. | 10.12–10.16 |
| C203 | **Toolkits are isolated and stay offline.** Each has a locked uv project under `benchmarks/envs/` and an image Modal builds from it, never published (question 7). Weights are downloaded once, at a pinned revision with checksums, to the Volume (C57). Runs have no route to a vendor: remote services, update checks and telemetry are off, no key is in the environment, and the container's outbound network is blocked where Modal allows it. No toolkit is imported by the workspace or shipped. | 10.5–10.7c, 10.13, 10.16 |
| C204 | **A point's score and cost come from the same run**, here and not from January. So our pipeline with GLM-OCR and the SDK both run again in full on OmniDocBench. For our pipeline that also shows that nothing got worse, since 10.4 changes its code, and it is the "before" of milestone 11's 11.11. The SDK is on this chart as a toolkit, in the set-up of its own README. That is not milestone 5's **baseline**, which shares our engine and runs layout detection on the CPU so that only the pipelines differ; those rows stay on the page under that name. | 10.7c, 10.14, 10.16, 10.20 |

### Our own document set

| ID | Choice | Used by |
|---|---|---|
| C205 | **What it is for.** Three things the public sets cannot give: pages the recognisers' makers have not had as a public test, digital pages whose true text is known, and results anyone may redistribute. It is small, so it supports statements about kinds of page, never a ranking or the headline chart. **60 documents, two pages of each, 120 pages**: about 40 digital documents (reports, papers, forms, tables, slides) and 20 scans. Each digital page also has an image-only copy, made by a script at 200 DPI, so the same tests compare reading the file with reading the pixels, for the toolkits that can do both. That makes 200 inputs; the plan allows for 240. | 10.8, 10.9, 10.14, 10.16 |
| C206 | **Where the pages come from.** US federal works (public domain in the US; a work marked otherwise is skipped), European Commission documents (CC BY 4.0), UK government documents (Open Government Licence v3), arXiv papers whose authors chose CC BY 4.0 or CC0, and scans of works published before 1931. No share-alike, non-commercial or no-derivatives licence. **A document's licence does not reach everything in it.** Every chosen page is looked at for third-party material: a credited photograph or figure, a crest, a logo. A page that has any is not used. **No personal data.** A page with an e-mail address, a telephone number, a postal address, a signature or a private person's name or photograph is not used, which rules out most first pages of papers. Nothing is blacked out instead, because that would change what is tested. Names in a list of references, and officials named in their office, are allowed. A filled-in form is filled by us with invented data. Each document has a row with its title, source URL, date fetched, licence, the page that states the licence, and SHA-256. `NOTICE` credits those that ask for it and says what was changed: two pages cut out, metadata removed, an image-only copy made. The pages are committed, in at most 25 MB. | 10.8 |
| C207 | **What is checked, and by whom.** Tests in olmOCR-bench's format (text present, text absent, reading order, table cells, formulas), about eight a page, so its official scorer scores them unchanged. The expected text comes from the document's own source, such as its LaTeX or HTML; from a transcription that says a person proofread it; or is typed from the page. The text layer of an old scan is not a source: it is usually some program's output, perhaps of one measured here. No expected text is copied from any system. A second session, which has not seen the first one's notes, checks every test against the page image. A test the two disagree on is corrected or dropped, and counted. The owner then checks one in ten. If more than one in twenty of those is wrong, a third session checks all of them again and the owner checks a fresh 48. If that fails too, the set is not used. The set gets a version, and a later correction makes a new one. | 10.9 |

### The error breakdown

| ID | Choice | Used by |
|---|---|---|
| C208 | **What is recorded on OmniDocBench.** Milestone 11 chooses its techniques from this (D21). The unit is the scorer's own **match row**, because the scorer gives nothing finer: a row pairs one or more annotated blocks with one or more pieces of a prediction. For each row: the page and its attributes; the annotated blocks in it, by their identifiers in the dataset, found through their reading-order positions; the kind of element (text, table, formula) and the blocks' own attributes; the area they cover, as a share of the page and in pixels; for a table, its number of cells and whether it has merged ones; the length of the expected text; the metric; and the points the row costs. They follow the scorer's averaging, the same for text, tables and formulas: first within the page (text weighted by length), then over the pages that have that kind of element, a page where none was matched counting 0. One **error class** each: *missed* (matched to nothing); *wrong text*; *wrong table structure* (TEDS-S low) or *wrong cells* (TEDS-S high, TEDS low); *formula misread* or *not renderable*; *cut off*; *repeated*; *failed page*. **Some errors cost no points, and are only counted**: headers, footers, page numbers, captions and footnotes, which the scorer leaves out of the text score, and predicted text or tables that match nothing, which it drops. The reading-order distance is kept by page; it is not in the overall score. | 10.10 |
| C208b | **On olmOCR-bench and our own set**: each test that failed, with its type, category and page, whether the page has a text layer, and whether its answer was empty, cut off or repeated. | 10.10 |
| C209 | **Which stage it came from**, for our pipeline's **two-stage** runs only. *Layout* if no detected region covers at least half of an annotated block, if a region of one kind holds a block of another (a table read as text), or if one region covers blocks of different kinds. A region that holds several annotated paragraphs is no error. *Recognition* if the region is right and its text is not. *Assembly* if the text is right in the parsed result and wrong in the Markdown. *Unknown* where the rules do not settle it, with its count given. For each row the region's area and the size of the crop sent are kept as well, since small crops are one thing milestone 11 may act on. This needs each page's parsed result, which 11.1 of milestone 11 keeps in the run directory; 10.10 builds it if that has not merged. OvisOCR reads whole pages, so its rows have no stage. | 10.10, 10.14 |
| C210 | **What is added up, and for whom.** By class, stage, kind and attribute: how many rows, and how many points. Milestone 11 computes the reach of a class itself (C253), on its own half of the pages; for that the run directory keeps, privately, the scorer's rows with their text and each run's predictions. Two further tables serve particular techniques, and cover **only the three recognisers that read the same regions** (GLM-OCR, PaddleOCR-VL, Qwen 3.5 4B), compared region by region: by kind, the score if the best of the three were always chosen, which bounds what routing could give; and how often two of them agree on a region, and how often they are right when they do, which bounds what a second opinion could find. The engine's token probabilities are not recorded: a technique that needs them needs a run of its own. Committed: names, identifiers, classes and figures. Never committed: recognised or ground-truth text. | 10.10, 10.20 |

### Hosted services, terms and publication

| ID | Choice | Used by |
|---|---|---|
| C211 | **Only if the owner chooses hosted services in question 4.** Azure, Google and AWS, on the 120 pages of our own set, whose licences allow the pages to be sent and the outputs to be published. Each provider's generally available version, its defaults, its own Markdown, and formula output where it is sold. One attempt a page, retried only on an error the provider calls temporary. Every self-hosted system already has its score on that set. The result has its own table, against **list price per 1,000 pages**, with the interval that 120 pages allow; it is never on the headline chart. **Milestone 11 reads neither the answers nor the scores**, and no task cites them as a reason for a change. | 10.17, 10.18, 10.20 |
| C212 | **Terms are a record, not a memory.** `docs/benchmark-terms.md` lists every recogniser, toolkit, service and dataset with version, licence, the clauses that matter in their own words, URL and date read. They are read again within seven days before 10.13 and before 10.20 publishes. A clause that has changed for the worse removes the system from the page, and the owner is told. | 10.1, 10.13, 10.20 |
| C213 | **What is published** (question 8). Result files, configurations, commands and the error breakdown. Predictions: only those on our own set. **Not** olmOCR-bench's, although C127 left that open: its licence, ODC-BY, covers the database and says it gives no rights in the documents inside it. OmniDocBench's stay private, as before. | 10.14, 10.16, 10.20 |
| C214 | **The owner sees it first.** Every score, chart, comparison and page draft is shown to the owner as local files, and approved, before any commit that holds it is pushed (owner question 7 of milestone 5). A maker's name is used only to say what was measured. | 10.12–10.20 |
| C215 | **The headline chart** keeps OmniDocBench's overall score on one axis and takes the full cost per 1,000 pages (C196b) on the other. Our pipeline's points and the toolkits' are told apart by shape as well as colour. Up to 11 points need labels that do not collide. A point says if its system failed more than 1 % of pages. A line under the chart says that our settings alone were tuned for this GPU, if they were (C197). Tables carry everything else. | 10.11, 10.20 |

### Spending

| ID | Choice | Used by |
|---|---|---|
| C216 | **Rules for a run.** Every session goes through the launcher and the guard with the budget of question 1 (30, or 35 in January and February) and the reserve at 5, for at most 90 minutes, one envelope at a time, and is approved by the owner on its day. A full run has the 100 pages of C198 before its parts: if the rate there, with the start-up taken off, puts the run over one and a half times its planned cost, the session stops and asks. A new system gets two sessions of at most 60 minutes to start; if it does not, the page says so and it is left out. | 10.12–10.16 |
| C217 | **What is cut when a month runs short**, alike for every system. First, Tier 2, which is not in the plan. Second, olmOCR-bench goes from 1,403 PDFs to **500**, drawn by a fixed seed in proportion to its categories and committed before any run. Runs already made in full are scored on the same 500 from their predictions, which costs nothing, so the table compares all systems on the same pages; a full score is given beside it where there is one. If the four toolkits run on 500, that saves $2.97. There is no third step: anything more, SGLang included, would change a decision or treat systems differently, and is put to the owner. | 10.14–10.16 |

## What it costs

**Prices** are Modal's of 2026-12-27 (<https://modal.com/pricing>), the same as the guard's table: L4 $0.000206 a second, CPU $0.0000131 a core-second, memory $0.00000222 a GiB-second. The envelope (C195) costs:

- at its requests, which the planned figures use: $0.000206 + 8 × $0.0000131 + 24 × $0.00000222 = **$0.00036408** a second, $1.31 an hour;
- at its limits, which the ceilings use: $0.000206 + 8 × $0.0000131 + 32 × $0.00000222 = **$0.00038184** a second, so $1.37 for a session of 60 minutes and $2.06 for one of 90.

**A run** takes its pages ÷ its speed, plus 600 s for each session it needs (milestone 5's allowance for start, readiness and scale-down). A timed run on OmniDocBench adds the 100 pages of the check and four more starts of the command (C196), and two more for each further container: 60 s each, or 300 s where the command starts its own engine, as olmOCR's and MinerU's do. The ceiling is every session at 90 minutes, with the system at half the assumed speed.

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
| 10.12: our pipeline with GLM-OCR, PaddleOCR-VL on vLLM and on SGLang, OvisOCR on vLLM, 45 min each | | | 10,800 | $3.93 | 8 of 60 min | $11.00 |
| 10.13: five toolkits, 45 min each | | | 13,500 | $4.92 | 10 of 60 min | $13.75 |
| 10.14: our pipeline with GLM-OCR, OmniDocBench and our set | 1,991 | 0.5 | 4,822 | $1.76 | 2 | $4.12 |
| 10.14: PaddleOCR-VL, OmniDocBench | 1,751 | 0.5 | 4,342 | $1.58 | 2 | $4.12 |
| 10.14: PaddleOCR-VL, olmOCR-bench and our set | 1,643 | 0.5 | 3,886 | $1.41 | 2 | $4.12 |
| 10.14: OvisOCR, OmniDocBench | 1,751 | 0.5 | 4,342 | $1.58 | 2 | $4.12 |
| 10.14: OvisOCR, olmOCR-bench and our set | 1,643 | 0.5 | 3,886 | $1.41 | 2 | $4.12 |
| 10.14: Qwen 3.5 4B, OmniDocBench | 1,751 | 0.3 | 7,397 | $2.69 | 3 | $6.19 |
| 10.14: Qwen 3.5 4B, olmOCR-bench and our set | 1,643 | 0.3 | 6,677 | $2.43 | 3 | $6.19 |
| 10.15: GLM-OCR on SGLang, OmniDocBench | 1,751 | 0.5 | 4,342 | $1.58 | 2 | $4.12 |
| 10.15: PaddleOCR-VL on SGLang, OmniDocBench | 1,751 | 0.5 | 4,342 | $1.58 | 2 | $4.12 |
| 10.16: the GLM-OCR SDK, OmniDocBench and our set | 1,991 | 0.5 | 4,822 | $1.76 | 2 | $4.12 |
| 10.16: PaddleOCR's toolkit, OmniDocBench | 1,751 | 0.6 | 3,758 | $1.37 | 2 | $4.12 |
| 10.16: PaddleOCR's toolkit, olmOCR-bench and our set | 1,643 | 0.6 | 3,338 | $1.22 | 2 | $4.12 |
| 10.16: Docling, OmniDocBench | 1,751 | 0.5 | 4,342 | $1.58 | 2 | $4.12 |
| 10.16: Docling, olmOCR-bench and our set | 1,643 | 0.5 | 3,886 | $1.41 | 2 | $4.12 |
| 10.16: olmOCR, OmniDocBench | 1,751 | 0.4 | 7,378 | $2.69 | 3 | $6.19 |
| 10.16: olmOCR, olmOCR-bench and our set | 1,643 | 0.4 | 4,708 | $1.71 | 2 | $4.12 |
| 10.16: MinerU, OmniDocBench | 1,751 | 0.35 | 8,003 | $2.91 | 3 | $6.19 |
| 10.16: MinerU, olmOCR-bench and our set | 1,643 | 0.35 | 5,294 | $1.93 | 2 | $4.12 |
| **Total** | | | 113,864 (31.6 hours) | **$41.52** | 61 | **$107.34** |

- Totals are of the exact amounts, so a column may differ from its sum by a cent or two.
- On olmOCR-bench, our pipeline with GLM-OCR and the SDK keep 5.11's January scores, shown with the commit and set-up that made them. If January drops the SDK's run (C126), add $1.41 here.
- Scoring runs on a computer of the owner's and costs nothing. OmniDocBench's formula metric runs there under emulation, for eleven full runs, so it needs planning for time.
- Not counted: our runner's retries (C199), $0.66 for the old settings if a default changes (C197), and building and pulling the toolkits' images, expected to be cents; the time for that comes out of the first session. Storage stays under Modal's free 1 TiB.

**Outside the plan.** One Tier 2 recogniser on OmniDocBench alone, with its start: $2.56 at 0.5 pages a second. Our pipeline with GLM-OCR timed again on all 1,651 pages: $1.51. Hosted services, if chosen: 120 pages at Azure's $16, Google's $10 and AWS's $8.50 per 1,000 come to $1.92 + $1.20 + $1.02 = **$4.14**, or $4.92 with AWS's older API at $15. A cap of $10 lets every one of them be run a second time.

### Month by month, with milestone 11

Both milestones draw on the same monthly credit of $30. Milestone 11's figures are those of its own [breakdown](https://github.com/daharalabs/slm-ocr-pipeline/pull/235), which plans $16.90 and recommends dropping its digital-page path.

**Preferred: start in January.** `SLM_OCR_MODAL_BUDGET=35` in January and February, so that the guard lets $30 through.

| Month | In this order | Planned |
|---|---|---|
| January | Milestones 4, 5, 6 and 12: $2.43 + $5.18 + $1.18 + $0.16 = $8.95. Then 11.8 and 11.9, $3.56; 10.12, $3.99; 10.14 without Qwen 3.5 4B on olmOCR-bench, $10.44 | $26.94 |
| February | That run of Qwen's, $2.43; 10.13, $4.92; 10.16, $16.58; 10.15, $3.16 | $27.08 |
| March | Milestone 11: 11.10, $2.54; 11.12, $1.27; a scored run if one of them changes a default, $1.42; 11.11, $1.95; two techniques, $6.15 | $13.33 |

- **What has to be true.** Merged: 10.2, 10.3, 10.4, 10.8, 10.9 and 10.10 here, and 11.1, 11.6 and 11.6b there. Run: milestone 4's and 5's GPU tasks, and 6.7, 6.8 and 12.7 or room kept for them. By about 20 January: the guard needs five separate days of sessions for the month, and results have to be read between them. If only part of this holds, the runs that are ready go ahead in the order of the table and the rest follows the fallback.
- **Why Qwen's run waits.** With it January would plan $29.38, inside the credit, but the guard counts the next session at its full ceiling of $2.06. With $27.97 or more already metered, the last session would be refused, by between 3 and 23 cents.
- **Without the higher budget** this does not work: at $25 the guard refuses the later sessions of 10.14 in January.

**Fallback: start in February.** `SLM_OCR_MODAL_BUDGET=30`, so $25 a month.

| Month | In this order | Planned |
|---|---|---|
| January | Milestones 4, 5, 6 and 12 | $8.95 |
| February | 6.8 and 12.7, if January had no room, $1.01; 11.8 and 11.9, $3.56; 10.12 and 10.14, $16.86 | $20.42; with January's leftovers $21.44 |
| March | 10.13 and 10.16, $21.49 | $21.49 |
| April | 10.15, $3.16; then milestone 11's $13.33 as above; overruns and Tier 2 | $16.49 |

- **Will the guard allow it?** Before each session it adds up what the month has metered, the full ceiling of every session that is open or ended less than 24 hours ago, and the ceiling of the new one. Both schedules were worked through session by session at the planned costs, on the strict reading that a session of the last 24 hours counts both as metered and at its ceiling. No session is refused. January then takes five days of sessions (six with the $0.66 of C197), February four and March three; in the fallback, no month takes more than four.
- **If milestones 4 to 6 run to their ceilings,** which come to $28.27, January has no room, 6.8 moves to February and the fallback applies.
- **If everything runs at half the assumed speed,** this milestone costs about $72. The preferred schedule then ends in March at the earliest, the fallback in May, and milestone 11's later runs follow.

**Clashes with milestone 11, and how they are settled**

- **11.8 (batching) and 11.9 (concurrency) come before 10.14**, so that our figures describe the settings we ship. They need pages to test with that are not scored anywhere: 10.8 finds those first, about 300 (C197).
- **11.10 (multi-token prediction) and 11.12 (caches) come after 10.16.** The months before have no safe room for them. If one of them changes a default, our pipeline with GLM-OCR is timed again on all 1,651 pages ($1.51), and the chart takes the new point.
- **11.11** needs our pipeline's scored run with GLM-OCR, which 10.14 makes (C204). Its crop-scale setting, 11.6b, spends nothing and is merged after 5.11 and before 10.14, so that both runs come from the same code.
- **If the owner keeps the digital-page path** (milestone 11's question 1), a free test comes first. Only if it passed would there be a GPU run, last put at $0.68, which March has room for (April in the fallback), and a labelled extra row for our pipeline on olmOCR-bench. Nothing else here would change. Milestone 11's scope line in `plans/02-milestones.md` still names the path and changes with that answer.
- **When a month is short**, 11.8 and 11.9 still come before 10.14, and 10.14's olmOCR-bench runs are the first to move to the next month. If 10.14's OmniDocBench runs would not fit even then, 11.8 and 11.9 are put off until the campaign's runs are over, and 10.14 runs with the settings as shipped. They never change between its runs. What is cut here follows C217.

**Going faster still** costs money beyond the credit. If January is missed, the guard at 50, D16's own limit, would let February hold 10.12–10.14, 10.16, 11.8, 11.9 and January's leftovers: $42.93, of which about $13 is beyond the $30 credit. SGLang would wait for March. It is not recommended.

---

## 10.0 Write the milestone 10 task breakdown

**Do**
- This file, after the research it records.
- Amend `plans/02-milestones.md` to record that the breakdowns of milestones 10 and 11 were written on 2026-12-27, before either is current.
- After the owner's answers: amend D12, D14, D19 and D20, ADR 0005, and the scope in `plans/02-milestones.md` as agreed, and open one issue per task.

**Accept when**
- The owner has agreed this file, C191–C217 with C196b and C208b, and the answers to the questions.
- Every scope item and the exit evidence are covered, as the table in "Coverage" shows, or the owner has agreed to what is left out.
- Each task has an issue under milestone 10.

## 10.1 The record of terms and versions

Spends nothing.

**Do**
- `docs/benchmark-terms.md` (C212): every recogniser, toolkit, hosted service and dataset of "What is compared", with version, licence, the clauses that matter quoted, URL and date; added to the site's navigation.
- State for PaddleOCR-VL-1.8 that its card's metadata says Apache-2.0, that its author's note on the licence is open, and that it has no `LICENSE` file; look again before 10.14, and tell the owner if the makers have not settled it.
- The hosted services' clauses in full, both kinds, AWS's 50.5 among them, as the grounds for leaving them out.
- Correct what the reference analysis has wrong, by a dated note there: Marker's weights (question 3), Mistral's terms, Unlimited-OCR's licence.
- Drafts, kept outside the repository, of a request to Datalab and one to Mistral, for the owner to send or not.

**Accept when**
- Each entry has a primary source read within the last seven days, and the page says it is not legal advice.
- For each system the page says, in one word, whether it may be published, and by which clause.
- Nothing has been sent to anyone.
- `just docs-build` passes and every link resolves.

## 10.2 The result format for toolkits and full cost

Spends nothing.

**Do**
- The next version of the result schema and its models: a system may be a toolkit: its version, environment, engine if it has one, effective configuration, and the passage of its documentation the set-up comes from; a run without an engine; the envelope, the times of C196 (*T₁* and the three parts) and the cost per 1,000 pages (C195, C196b); the score of the timed parts, the score after our runner's retries, and the time and pages of those retries (C199); the GPU's use; whether a PDF's own text was read (C200).
- `cost`: the full cost from the containers' resources and the guard's price table, at the requests and the limits.
- `GLOSSARY.md`: **Toolkit**, **Envelope** and **Error class**.

**Accept when**
- Files written under the present version still validate, and the models and the schema agree in a test.
- A cost is refused if a part is missing, was interrupted, or is not the committed one. A toolkit's result needs a Modal run, as ours does.
- The cost of three made-up parts and a start-up time matches the figure worked out by hand.
- The envelope's price is computed to the cent in a test, for one container and for two, and is the same.
- The writer's refusals of secrets, addresses and home directories hold for the new fields.
- `just check` passes.

## 10.3 The runner on Modal

Spends nothing: built against the **simulator**, as milestone 6 was. Needs 10.2.

**Do**
- An app that runs a system over a benchmark's pages wholly on Modal (C195): our pipeline as a client container beside the engine's; a toolkit as one container (used from 10.5, and by the SDK in 10.7c). Its source is an export of the commit, as the Modal target's is.
- For our pipeline the runner takes the pipeline's settings, `recognition.crop_scale` of milestone 11's 11.6b among them once it exists, and records the full effective configuration in both result files. 11.11 uses this to score one setting against 10.14's run.
- The committed lists, drawn by seed: the 100-page sample, the three parts (C196, C198) and the 500 PDFs of C217.
- The timed run in the order of C196: two runs on a fixture page in each container, the 100-page check, the three parts, then our runner's retries, untimed (C199), each command in an empty workspace. It writes an accuracy file and a throughput file. An unfinished part starts again from its beginning.
- Pages go up and predictions come back through a Volume that the session deletes at its end. No dataset page stays on Modal.
- A local mode that runs the same code against the simulator, without Modal.

**Accept when**
- In local mode, a run over the fixtures writes both files, and its cost matches the figure worked out by hand from the commands' start and exit.
- A stand-in system that writes every page only at its end, and one that writes them one by one at the same speed, get the same cost.
- Interrupted parts are thrown away whole, and finished ones are kept.
- Retried pages change the score after retries and the retry figures, and leave the plotted score and the cost as they were, for our pipeline and for a toolkit.
- The run that gives *T₁* parsed its page, for a stand-in that skips finished work too. A second container is warmed and gives a *T₁* of its own. An engine that starts again inside a part voids that part.
- A setting of the pipeline given to the runner reaches the pipeline and is in both files, and two runs that differ in one setting show that difference and no other.
- The lists come out the same when drawn again, and hold each kind of source in proportion.
- The guard's ceiling, computed from the built app, is $0.00038184 a second, in a test; an app whose containers do not add up to the envelope is refused.
- A run that the check shows to be over the limit stops, and says what the whole would cost.
- No test contacts Modal, and `just check` passes.

## 10.4 PaddleOCR-VL and OvisOCR: profiles and engines

Spends nothing. Needs question 2. It changes `core/`, so it is merged after 5.11 has run. It may be merged earlier only if its tests show that GLM-OCR's requests to the engine and its output over the fixtures are the same, byte for byte, as before.

**Do**
- Recogniser profiles for both, from their cards at the pinned revisions. PaddleOCR-VL has its own prompts and image limits for each kind of region, and answers a table in a cell-token notation (OTSL) that has to become HTML. Those tokens are special tokens, which an engine drops unless asked not to. OvisOCR reads a whole page, leaves image tags in its Markdown, and its card prescribes a clean-up of repeated endings.
- Engine definitions: vLLM for both, then SGLang for PaddleOCR-VL, last because 4.7 may show that SGLang does not serve on this GPU (C193), with context lengths checked as C59 does, no remote code, and weights manifests with sizes and SHA-256.
- Correct the note in Qwen's profile that says an A/B "in milestone 5 checks" its greedy decoding. No run of milestone 5 uses Qwen, and choosing a setting on a benchmark is ruled out (C194).

**Accept when**
- Golden tests cover a table with merged cells, an unfinished one and a malformed one; a failed conversion is a failed element, never an empty success.
- OvisOCR's clean-up is tested on the cases its card describes, and applies to its profile alone.
- Both parse the fixtures against the simulator, in the shape each needs.
- `NOTICE` records both recognisers, and anything adapted from their projects.
- The GPU-free tests of the engine definitions cover the new ones, and `just check` passes.

## 10.5 The toolkit runner, with Docling

Spends nothing. Needs 10.2, 10.3 and question 7.

**Do**
- The part every toolkit shares: a locked environment, its Modal image, the documented set-up and the check against it (C194), offline mode (C203), a set of files in and one Markdown file a page out, failed pages and our runner's retries (C199).
- *T₁* and the parts, timed from outside the command (C196).
- Docling 2.159.2 as the first: its standard pipeline on the GPU, with the batch sizes of its GPU guide.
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
- MinerU 4.5.6 through the shared runner: the `standard` tier, installed with the `full` extra, so that vLLM serves it and not the base package's llama.cpp. Read from the release which model revision it downloads, and pin it.
- Its remote parsing, update check and document library stay unused.

**Accept when**
- The `basic` tier, which needs no GPU, runs over the fixtures on the CPU as a check of the plumbing. It is never a result.
- The effective configuration is the documented one, and names vLLM as the engine.
- The benchmark page states MinerU's licence and that MinerU is used.

## 10.7 olmOCR

Spends nothing. Needs 10.5.

**Do**
- olmOCR 0.4.27 with its FP8 model, named explicitly, through its own command, which starts vLLM 0.11.2 itself.
- Its groups of 500 pages, 20 workers and retries stay as shipped. After its retries it would fall back on the PDF's own text, but it discards a document when more than 0.4 % of its pages did so. Every input here is one page, so such a page gives no output and counts as failed (C199); the tool's log says which they were.

**Accept when**
- It runs over the fixtures with the simulator in place of its engine, end to end, and its output reaches the scorers.
- An engine that stops mid-run leaves no page marked done that was not.
- A page that falls back is reported as failed, with that reason.

## 10.7b PaddleOCR's toolkit

Spends nothing. Needs 10.5.

**Do**
- PaddleOCR 3.8.0 with pipeline v1.8 in the set-up its guide gives for production: a vLLM server of the version it names, and a program that hands the whole list of files to its Python interface in one process. Its guide recommends a folder or a list, and says a folder of PDFs is not supported, so a list is used for both benchmarks.
- Its documentation serves its images and archives from its maker's own registry. Install from PyPI and Hugging Face instead, where a revision can be pinned, and stop if a needed file is only there.

**Accept when**
- It runs over the fixtures, images and PDFs, with the simulator in place of its engine, and loads its models once.
- The page quotes the passages the set-up rests on, and which of its models run on the GPU is stated.

## 10.7c The GLM-OCR SDK in the envelope

Spends nothing. Needs 10.5.

**Do**
- The SDK as a toolkit in one container (C204): the vLLM command and version of its own README, multi-token prediction included, beside the SDK in its locked environment, with layout detection on the GPU, which is where the SDK puts it when it finds one. Its README also describes layout on the CPU for a single GPU; that is the fallback if both do not fit on the card.
- No path to the vendor's cloud, by the same means as C119.

**Accept when**
- It runs over the fixtures with the simulator in place of the engine, and the tests of C119 about the cloud hold here too.
- Its results carry another name than milestone 5's baseline, and a test shows that the two never join into one point.

## 10.8 Our document set: sources and pages

Spends nothing. Needs question 6.

**Do**
- **First, and needed by milestone 11's 11.8 and 11.9:** about 300 other pages for speed tests (C197), under the same licence and personal-data rules, listed with their sources and SHA-256 and not committed. They have no tests, and none comes from a document of the set or from a benchmark.
- A list of about 60 documents by C206, with the kinds of page each is there for, shown to the owner before anything is added.
- A script that cuts the two pages, removes metadata and attachments, makes the image-only copies, and writes the manifest.
- `NOTICE` and a README for the set: what it is, its limits, how to report a problem with a document.

**Accept when**
- The owner approved the list.
- Every document has a complete row, and its licence page was read and dated.
- A second reader has looked at every page for personal data and for third-party material (C206), and the pull request says so.
- `NOTICE` says what was changed in the documents whose licence asks for it.
- The script makes the same files again, byte for byte, and the whole is at most 25 MB.

## 10.9 Our document set: tests and scoring

Spends nothing. Needs 10.8.

**Do**
- About eight tests a page (C207), each with where its expected text came from.
- A run on the set through the existing olmOCR-bench runner and its official scorer.
- The second session's check, then the owner's sample.

**Accept when**
- Predictions written from the expected text pass every test, and empty ones fail every test but those for absent text.
- Every test was checked by a second session, with the counts of corrected and dropped tests in the pull request.
- The owner checked one in ten, and at most one in twenty of those was wrong; or the third session's check of C207 was made and the owner's second sample passed.
- No test's text came from a measured system.

## 10.10 The error breakdown

Spends nothing. Needs 10.2.

**Do**
- `errors`: from a run directory and the scorer's match rows, the records of C208, C208b and C209 and the tables of C210, as a JSON file with a schema of its own and no text.
- Keep the scorer's match rows in the run directory, where they are not kept already, and find the dataset's annotations behind each one.
- The paired bootstrap of C201.

**Accept when**
- On fixtures with one planted error of each class and each stage, each is classed as planted, and *unknown* is used where the rules leave it open.
- For each sub-metric, the points of the rows add up to what the scorer took off, to rounding. Rows that cost nothing by C208 are counted and carry no points.
- A row that joins several annotated blocks names them all, and a region that rightly holds several paragraphs is not called a layout error.
- A whole-page recogniser's run gives rows without a stage, and is refused by the two region tables.
- A test finds no recognised or ground-truth text in the file.
- It runs again from a finished run directory, with no engine and no GPU.
- `just check` passes.

## 10.11 The chart and page for many systems

Spends nothing. Needs 10.2.

**Do**
- The chart of C215, light and dark, and the page's tables for about 11 systems, from result files. A table of list prices of hosted services, each with source and date, and no score.
- What each system read (pixels, or the file's own text), its failed pages, its GPU use, and which differences are level (C201).
- Until 10.20 switches it over, the page stays as milestone 5 left it.

**Accept when**
- With invented result files in the tests, the chart is stable byte for byte, no two labels overlap, and it can be read without colour.
- A point whose cost is an engine cost, or on another envelope, or not from all 1,651 pages, or not from the run that gave its score, is refused.
- The line about our tuned settings (C215) appears when the result files show that a default was changed.
- Every figure on the page links to its file, configuration and command, in a test.
- `just readme-check` and `just docs-build` pass.

## 10.12 Start each recogniser on the GPU

Spends GPU: planned $3.99; ceiling $11.12. Runs only after the owner approves each session. Needs 10.3 and 10.4, and milestones 4 and 5's January runs.

**Do**
- Before asking: work out this file's costs again from January's figures.
- Weights for both recognisers onto the Volume. Then PaddleOCR-VL on vLLM and on SGLang, and OvisOCR on vLLM: start, parse the fixtures, and time the 100 pages of C198.
- Our pipeline with GLM-OCR in the envelope, the same way, and whether the client or the engine sets the pace.

**Accept when**
- Each engine served, or its failure is recorded with its message after two sessions, and the owner has decided.
- Tables from PaddleOCR-VL arrive with their structure, and the cut-off rate of both is stated.
- The rates on the 100 pages replace the assumed ones in this file. They are planning inputs and are not published.
- Each session's ceiling, the guard's answer and the metered cost are in the pull request; no app is left running.

## 10.13 Start each toolkit on the GPU

Spends GPU: planned $4.92; ceiling $13.75. Runs only after the owner approves each session. Needs 10.5–10.7c.

**Do**
- Fix each toolkit's version: the latest release that day (its environment is locked again if that is newer than the one of 10.5 to 10.7c), with its licence and the passage its set-up rests on read again.
- Each in the envelope: start, the fixtures, *T₁*, the 100 pages of C198, 20 PDFs of olmOCR-bench.
- Check that each uses the GPU for what its documentation says.

**Accept when**
- Each ran from a folder to scored Markdown, or was left out by C216 with the reason.
- Its effective configuration was compared with the documented one on the real machine.
- Rates and costs are handled as in 10.12, and 10.16 is planned again.

## 10.14 The recognisers on vLLM

Spends GPU: planned $12.87; ceiling $32.99. Runs only after the owner approves each session. Needs 10.9, 10.10 and 10.12, and milestone 11's 11.6b, 11.8 and 11.9 if they are agreed.

**Do**
- Freeze our settings in a commit (C197). If 11.8 or 11.9 changed a default, also time one part with the old settings.
- In this order: our pipeline with GLM-OCR; PaddleOCR-VL; OvisOCR; Qwen 3.5 4B. For each, OmniDocBench first.
- Score, make the error breakdowns, and note the longest page and the largest result, which milestone 8 left open for real engines (C73, C79).

**Accept when**
- Every run's files validate, score every page, and hold every pin, the envelope, *T₁*, the three parts, the failed pages, the retries and the metered cost beside the computed one.
- What was tuned, on which pages and by how much, is written down, or that nothing was.
- Our pipeline with GLM-OCR scores within 1.0 of its January figure, or the task stops and asks.
- The predictions and per-sample files of every run are kept until milestone 11 closes.
- The owner approved the result files before the push; no app is left running.

## 10.15 GLM-OCR and PaddleOCR-VL on SGLang

Spends GPU: planned $3.16; ceiling $8.25. Runs only after the owner approves each session. Needs 10.14.

**Do**
- OmniDocBench in full with each, with the settings of C59.

**Accept when**
- As in 10.14. The page says how far each engine's score and cost lie from the other's, and whether the scores are level.
- A request that SGLang refused for its length is counted as a failure and named.

## 10.16 The toolkits

Spends GPU: planned $16.58; ceiling $41.24. Runs only after the owner approves each session. Needs 10.13 and 10.14.

**Do**
- OmniDocBench for all five first: the SDK, with our set; PaddleOCR's toolkit; Docling; olmOCR; MinerU. Then decide with the owner, from what the month has left, whether olmOCR-bench is run on all its PDFs or on the 500 of C217, for all four alike. Then olmOCR-bench with our set.

**Accept when**
- As in 10.14, except that the error breakdown has no stage.
- Each row says what it read, how many pages failed, and how much of the GPU it used.
- Every system on the olmOCR-bench table is compared on the same PDFs.

## 10.17 The hosted services' adapters

Only if the owner chooses hosted services in question 4. Spends nothing. Needs 10.2 and 10.9.

**Do**
- One small client for each service agreed, against a local stand-in made from its public documentation: send a page, wait, take its Markdown. Keys come from the environment and reach no file.
- A result kind of its own: product version, region, list price with source and date, and no compute cost.
- A cap that stops the run before $10 is passed.
- The results table of C211 for the page, separate from 10.11's list prices.

**Accept when**
- Against the stand-ins: success, a refusal, a rate limit, a timeout, and an interruption that resumes without paying twice for a page.
- A planted key is in no file or log, and the cap stops a run in a test.
- No provider was contacted.

## 10.18 The hosted services

Only if the owner chooses hosted services in question 4. Spends about $4.14 at the providers, cap $10. Runs only after the owner approves it, on accounts the owner opened. Needs 10.17.

**Do**
- Read the terms again (C212). Set AWS's opt-out and show that it is on.
- 10 pages each, then the owner's go-ahead, then the rest of the 120.
- Afterwards the owner deletes the keys and stored files.

**Accept when**
- What each provider's clause asks to be disclosed is on the page, and AWS has been sent what its clause requires, by the owner.
- Nothing milestone 11 reads holds an answer or a score of a hosted service (C211).
- The owner approved the comparison before the push.

## 10.19 Tier 2 and a CPU floor (optional)

Spends GPU: about $2.56 for each recogniser on OmniDocBench alone. Only when 10.16 is done and the month has room.

**Do**
- One pull request for each recogniser the owner picks, in the order MiniCPM-OCR 1.0, LightOnOCR-3 0.8B, Qwen 3.5 2B, Unlimited-OCR-2.
- The floor D13 asks for: Tesseract 5.5 (Apache-2.0) in the envelope without the GPU, at its default settings.

**Accept when**
- As in 10.14, or the owner has said that Tier 2 is not run, and the page says so.

## 10.20 Publish the page

Spends nothing. Needs 10.14–10.16, and 10.18 if it runs. 10.15 may follow in an update of its own if its month has no room.

**Do**
- Terms read again within seven days (C212).
- The chart and page switched to the full set; the error breakdown on a page of its own; the README's figure and its table of comparisons.
- Milestone 8's two open limits settled from real results (C73, C79). Rows V8, V9, V12 and V28 updated.
- The full draft shown to the owner, privately, before any push.

**Accept when**
- Every figure links to its result file, configuration and command, and a test holds that.
- Each published figure of somebody else's is labelled with its source and is no point on the chart.
- The page says what was not run, what was cut, whose settings were tuned, what the cost leaves out (start-up), and what the comparison does not show. It says why no hosted service is on it.
- The owner approved the exact draft.

## 10.21 Close the milestone

**Do**
- Check every deviation row (D29, D34); set the spend against this file; set the version, as earlier closes did.

**Accept when**
- Milestones 5 and 6 have closed, and no other issue of this milestone is open.
- No app is running on Modal, and no dataset page is left on a Volume.
- The release exists after the owner tags it, and its title names milestone 10.

## Coverage

| From `plans/02-milestones.md` and the decisions | Where |
|---|---|
| Tier 1 recognisers on vLLM (D12) | 10.4, 10.12, 10.14; with the newer versions if question 2 is agreed |
| GLM-OCR and PaddleOCR-VL-1.6 on SGLang as well (D14) | 10.4, 10.12, 10.15; with 1.8 if question 2 is agreed |
| The six open-source toolkits on the same GPU (D19) | Docling 10.5; MinerU 10.6; olmOCR 10.7; PaddleOCR's 10.7b; the GLM-OCR SDK 10.7c; all run in 10.13 and 10.16. **Marker is left out unless its maker agrees** (question 3) |
| The four hosted services on the 500-page subset (D20) | **Left out**, with their list prices cited (10.1, 10.11), if question 4 is agreed. Otherwise 10.17 and 10.18, for three of them, on our own set |
| Our own document set (D18) | 10.8, 10.9; run in 10.14 and 10.16 |
| Tier 2 if budget remains (D13) | 10.19 |
| Every figure links to its result file, configuration and command | 10.2, 10.11, 10.20 |
| Provider terms re-read and recorded before publication | 10.1, 10.13, 10.20 (C212) |
| What milestone 11 chooses from (D21) | 10.10, 10.14 (C208–C210) |
| Left here by earlier milestones: raw outputs (milestone 5, question 10); the job time limit and result size (C73, C79); an A100 (V28); more containers (C55, C126) | C213 and question 8; 10.14 and 10.20; C202; C202 and question 8 |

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
| olmOCR 0.4.27 | Released 2026-03-12; Apache-2.0; needs vLLM 0.11.2 and at least 12 GB of GPU memory; groups 500 pages, 20 workers, up to 1,600 requests at once, and writes a group's files when the group is done | [repository](https://github.com/allenai/olmocr/tree/v0.4.27), [`pipeline.py`](https://github.com/allenai/olmocr/blob/v0.4.27/olmocr/pipeline.py), [model](https://huggingface.co/allenai/olmOCR-2-7B-1025-FP8) |
| PaddleOCR 3.8.0 | The guide calls the all-in-one method "primarily for rapid validation" and recommends "a dedicated VLM inference service" for production; for many files, a folder or a list, though "prediction for directories containing PDF files is not supported" | [guide](https://github.com/PaddlePaddle/PaddleOCR/blob/v3.8.0/docs/version3.x/pipeline_usage/PaddleOCR-VL.en.md) |
| GLM-OCR SDK 0.1.5 | The README's vLLM command turns multi-token prediction on; the layout model's device is chosen by itself, a GPU if there is one | [README](https://github.com/zai-org/GLM-OCR/blob/v0.1.5/README.md), [`config.yaml`](https://github.com/zai-org/GLM-OCR/blob/v0.1.5/glmocr/config.yaml) |
| Docling's and MinerU's GPU set-ups | Batch sizes of 64 for text recognition and layout; the `full` extra adds vLLM 0.35 on Linux | [Docling](https://github.com/docling-project/docling/blob/v2.159.2/docs/usage/gpu.md), [MinerU](https://github.com/opendatalab/MinerU/blob/mineru-4.5.6-released/docs/en/quick_start/extension_modules.md) |
| OmniDocBench's scorer | Samples are match rows that may join several blocks; captions, headers, footers, page numbers and footnotes are filtered from the text score; text, tables and formulas are each averaged within a page and then over pages | [`end2end_dataset.py`](https://github.com/opendatalab/OmniDocBench/blob/66489b1cba746369d3312e8238248143e086d130/src/dataset/end2end_dataset.py), [`cal_metric.py`](https://github.com/opendatalab/OmniDocBench/blob/66489b1cba746369d3312e8238248143e086d130/src/metrics/cal_metric.py), [`metrics.py`](https://github.com/opendatalab/OmniDocBench/blob/66489b1cba746369d3312e8238248143e086d130/src/core/metrics.py) |
| Marker 2.2.1 | Released 2026-12-07. Its README says the weights are free for research, personal use and small companies; the licence file adds the clause on competing products, which has no such exception | [README](https://github.com/datalab-to/marker/blob/v2.2.1/README.md), [Surya 2.5's licence](https://huggingface.co/datalab-to/surya-ocr-2.5/blob/main/LICENSE), [Indra's](https://huggingface.co/datalab-to/indra-ocr/blob/main/LICENSE) |
| Azure | "Competitive Benchmarking" in the Universal License Terms for Online Services; "Limit on Customer use of service output" under Foundry Tools | [online services](https://www.microsoft.com/licensing/terms/product/ForOnlineServices/all), [Azure](https://www.microsoft.com/licensing/terms/productoffering/MicrosoftAzure/MCA), [data handling](https://learn.microsoft.com/en-us/azure/foundry/responsible-ai/document-intelligence/data-privacy-security), [prices](https://prices.azure.com/api/retail/prices) |
| Google | "Benchmarking" (section 7 of the general terms) and "Use Restrictions for AI/ML Services" (section 17), last modified 2026-12-20 | [service terms](https://cloud.google.com/terms/service-terms), [data handling](https://docs.cloud.google.com/document-ai/docs/security), [versions](https://docs.cloud.google.com/document-ai/docs/layout-parse-chunk), [prices](https://cloud.google.com/document-ai/pricing) |
| AWS | Section 1.8 on benchmarks; 50.3 on storing and using content, and the opt-out; 50.5 on developing similar services; 1.4 on content that infringes others' rights | [service terms](https://aws.amazon.com/service-terms/), [Textract Insights](https://docs.aws.amazon.com/textract/latest/dg/amazon-textract-insights.html), [prices](https://aws.amazon.com/textract/pricing/) |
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
- Whether the SDK's layout model and its engine fit on the card together at the README's settings. 10.13 shows it.
- Whether *T₁* on one page stands for the start-up of a full part, for systems that compile on first use. The three parts cannot show it, since a wrong *T₁* shifts all of them alike. The 100-page check can: the same error weighs over five times as much on it, so a check much slower or faster a page than the parts points to *T₁*. Both rates are recorded.
- Whether a court or the makers would read the clauses above as this file does.
