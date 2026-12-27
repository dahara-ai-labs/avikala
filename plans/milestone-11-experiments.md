# Milestone 11: Efficiency and accuracy experiments — task breakdown

| | |
|---|---|
| Version | v1 — 2026-12-27 |
| State | Draft, not yet agreed by the owner |
| Goal | Move our point on the accuracy-versus-cost chart, and show how far: read **digital pages** from the file, measure the reference's serving claims with a before and an after, then try the training-free techniques that milestone 10's errors call for |
| Exit evidence | One short write-up per experiment with its measured effect, including experiments that did not help (11.7–11.12, and one for each technique that 11.13 chooses); the milestone's release tagged, as the next minor version in the order milestones close |
| Real GPU | Planned about $14.30, of which $9.30 is for the experiments named here and $5.00 is set aside for at most two techniques not yet chosen. Ceiling $38.71 if every session ran its full 90 minutes; the owner is asked to cap it at $30 (question 7). The estimate of $15–30 in the milestone plan holds: the planned figure is just under its lower end. Working in "What it costs" |

This milestone is track B's last (4 → 5 → 6 → 10 → 11). Six of its tasks (11.1–11.6) spend nothing and can be built now, without any result from another milestone. Six more (11.7–11.12) need a GPU, with milestone 4's **engines** and milestone 5's harness; of those only 11.11 also uses a run of milestone 10. The choice of techniques (11.13) is the one task that cannot be written further until milestone 10's error breakdown exists.

Decision IDs (D9, …) refer to [`plans/01-decisions.md`](01-decisions.md), defect IDs (P3, …) to [`plans/00-reference-analysis.md`](00-reference-analysis.md), section 5, row IDs (V4, …) to [`docs/deviations.md`](../docs/deviations.md), C16–C30 to the [milestone 3 breakdown](milestone-03-pipeline.md), C51–C66 to the [milestone 4 breakdown](milestone-04-inference-on-modal.md), C111–C130 to the [milestone 5 breakdown](milestone-05-evaluation-harness.md) and C171–C190 to the [milestone 6 breakdown](milestone-06-modal-target.md).

**How figures are marked here.** *Informal* is a figure from a throwaway script on an Apple M6 while this file was written: it settles a planning question and is never published as a result. *Assumed* is a planning number nobody has measured. Everything else has its source beside it. No figure here is a score of this project.

## Questions for the owner

1. **Build the digital-page path now, before any GPU result exists?** D9 says it is built "right after baseline numbers exist", which means after January's runs. Recommended: **yes, build it now, switched off**, and change D9's sentence to "is built before the baseline runs, off by default, and measured right after them". Nothing in its design depends on a GPU result, all of it is CPU work, and it is ready when January's engine is up, so its first measurement can share a session already planned. Milestone 10 also compares us with toolkits that read a PDF's own text, and a comparison without this path would have to be run again. What it gives up: some weeks in which code exists that no figure supports yet. Only the switch-on waits for figures (question 3).
2. **How much may be read from the file?** Recommended: **running text only, region by region**. Layout detection still runs, and tables, formulas, figures, and any text with a formula in it still go to the **recogniser**. The alternative, deciding for whole pages, is simpler and needs no GPU at all, but it would seldom apply: of 48 digital pages sampled, only 14 had nothing but plain text, while about three quarters of all their regions did (informal). What it gives up: most digital pages still need an engine for a few regions.
3. **When may it be on by default?** A PDF can hold other text than it shows, by accident or on purpose. The checks below catch hidden, covered, misplaced and unmapped text, but not a font whose map gives wrong yet valid letters. Recommended: **off until measured, then your decision** on these terms: every document of our own test set is read correctly or sent to the recogniser, apart from the limit just named; olmOCR-bench's overall score falls by no more than 1.0 and no category by more than 2.0; and at least a fifth of the requests on digital pages is saved. If you then want it on for untrusted uploads, the same task adds a spot check, which has the recogniser read one region per font and compares. What it gives up: until then users get no benefit unless they set the flag.
4. **Say in the result where a text came from?** Recommended: **yes**, one optional field on an **element**, `text_origin`, `file` or `recogniser`. By the contract's own rule that is a minor version (`result.v1` 1.1.0, HTTP interface 1.3.0). Without it a consumer cannot tell a transcription from a copy. The cost is a contract change that both **targets** and the contract suite follow.
5. **Run the batching experiment before milestone 10's throughput runs?** The plan puts milestone 11 after 10. Recommended: **yes, this one experiment (11.8, planned $2.40)**. If it changes the engine's settings after milestone 10, every cost figure of milestone 10 describes settings we no longer use. It delays milestone 10 by one or two sessions.
6. **Share January's throughput session?** Task 5.11 keeps an engine up for a planned 30 minutes in a session that may last 90. Recommended: **yes**: when 5.11's own runs are done and time is left, measure the digital-page path on the same engine. It adds about $0.50 to the planned spend and nothing to January's ceiling, which already counts the full 90 minutes. 5.11 comes first, and if time runs out, 11.7 gets a session of its own in February.
7. **The money.** Recommended: approve the plan at **$14.30, with a cap of $30** for the milestone, spread over at least two months because the guard allows $25 a month, and with this order of cuts: multi-token prediction on Qwen, then the cache and memory check, then the second technique. Each session is still approved on its day.
8. **The headline chart cannot show the digital-page path.** It is drawn from OmniDocBench, whose pages are images with no text to read. Recommended: **show the path's effect as its own before-and-after on olmOCR-bench**, in its write-up and on the benchmark page, and leave the chart's axes alone. The alternative, a second headline chart, would need every compared system run for cost on a second page set.
9. **Extras, off unless you ask.** Compressed (FP8) weights made by vLLM at start-up, about $1.57: worth taking if money is left, since it needs no new download or licence. GPU snapshots for faster cold starts, which C60 left to this milestone: still an alpha feature that Modal makes only for deployed apps, so recommended to **leave out**. The rest are in "Options not planned".

## Ordering: what can start now, and what waits

| Task | Issue | Spends | When | Waits for |
|---|---|---|---|---|
| 11.0 Write the milestone 11 task breakdown | #234 | No | Now | — |
| 11.1 Keep each page's result in the run directory | — | No | **Now, before 5.11 runs** | — |
| 11.2 What the file says about its text, and documents that mislead | — | No | Now | Question 1 |
| 11.3 Which regions may be read from the file | — | No | Now | 11.2, question 2 |
| 11.4 The digital-page path in the pipeline and the contract, off | — | No | Now | 11.3, question 4 |
| 11.5 Measure the path without an engine | — | No | Now; its figures in January | 11.1, 11.4; 5.11 for the figures |
| 11.6 Replaying crops, engine variants and the experiment file | — | No | Now | — |
| 11.7 The digital-page path, before and after | — | GPU, about $0.68 (ceiling $1.68) | January inside 5.11's session, or February | 11.5, 5.11 |
| 11.8 The reference's batching limits | — | GPU, about $2.40 (ceiling $5.05) | February, before milestone 10's throughput runs | 11.6, 4.5, 4.6 |
| 11.9 Concurrency | — | GPU, about $1.16 (ceiling $1.68) | February or March | 11.6, 5.11 |
| 11.10 Multi-token prediction | — | GPU, about $2.54 (ceiling $6.73) | February to April, between milestone 10's sessions | 11.6, 4.5, 4.6 |
| 11.11 The image budget | — | GPU, about $1.68 (ceiling $5.05) | After milestone 10's run of our pipeline | 11.6, milestone 10 |
| 11.12 Caches and the memory share | — | GPU, about $0.85 (ceiling $1.68) | When a month has room | 11.6, 4.5 |
| 11.13 Choose the training-free techniques | — | No; sets aside about $5.00 (ceiling $16.83) | After milestone 10 | Milestone 10's error breakdown |
| 11.14 Close the milestone | — | No | Last | All, and milestone 10 |

Each task is one GitHub issue and one pull request, opened once the owner agrees this file. 11.1 has a deadline: it saves a GPU run only if it is merged before 5.11's paid run starts. 11.2 to 11.5 follow each other; 11.1 and 11.6 can run beside them.

## Where each piece lives

- `core/src/slm_ocr/pipeline/`: `documents` gains the characters of a page with their boxes and flags; a new module `digital` holds the trust rules and turns a region's characters into text; `triage` gains the implementation that decides `READ_DIRECTLY`; `parsing`, `report`, `config` and `settings` carry it (11.2–11.4).
- `core/scripts/make_documents.py` and `core/tests/documents/`: the documents that mislead, written by the project, so their licence is ours (11.2).
- `contracts/result.v1.schema.json`, `contracts/openapi.yaml`, their examples, and `core/src/slm_ocr/result.py`: the field of C237 (11.4).
- `benchmarks/src/slm_ocr_bench/`: `pages` keeps results (11.1); `recompose` (11.5); `replay` and `experiments` (11.6).
- `targets/modal/src/slm_ocr_modal/engines.py`: a closed table of engine variants, apart from the shipped specifications (11.6).
- `results/schema/experiment.v1.schema.json` and `results/experiments/<experiment>/`: experiment files (C246).
- `docs/experiments/`: one page per experiment, in the site's navigation; `docs/pipeline.md`: the digital-page path; `docs/adr/0012-…`: C238 (the next free number on 2026-12-27).

## Choices this breakdown assumes

C231–C254, from the block C231–C270 given to this file; milestone 10's breakdown, written at the same time, has C191–C230. One settled decision would change, D9's wording (question 1). **ADR** marks a choice that is hard to reverse, surprising and a real trade-off.

### The digital-page path

| ID | Choice | Used by |
|---|---|---|
| C231 | **Two decisions, page then region.** Page triage decides `READ_DIRECTLY` for a page whose file text looks usable (C232). On such a page, each region that layout detection finds is then read from the file or sent to the recogniser by the rules of C233. A page is never read from the file as a whole, because most digital pages hold something the text layer cannot give. Informal, on 48 digital pages of olmOCR-bench (12 from each of four categories): 77 % of regions, and 59 % of the area of all regions, could be read from the file; on 14 pages, every region. | 11.3, 11.4 |
| C232 | **The page gate**, from the file alone and before anything is rendered. A page goes wholly to the recogniser if it is an image document's; if it has fewer than 50 visible characters; or if it looks like a scan with recognised text underneath, that is, pictures cover more than half of it, or more than 1 % of its characters are drawn invisibly (text render mode 3 or 7). C21's three signals cover the first two cases and part of the third. The numbers are starting values, fixed in 11.3 (C239). Informal, over olmOCR-bench's 1,403 single-page PDFs: 1,220 have at least 50 visible characters, but 99 of those lie under a picture over more than 80 % of the page, so a character count alone would trust old scans. | 11.2, 11.3 |
| C233 | **The region gate.** A region is read from the file only if all of these hold; otherwise it is sent as today, and the parse report counts why. (1) Its recognition kind is text, and it is not a figure, chart, seal, code or vertical text: tables, formulas and lettering in pictures are not read from the file. (2) The layout model found no inline formula inside it, looked for before post-processing drops those boxes. (3) At most 1 % of its characters are marked by PDFium as having no Unicode mapping, or are U+FFFD, private-use or control characters. (4) Its characters are upright as displayed, page rotation included. (5) None is in a right-to-left script, whose order PDFium's text page does not promise; a later task may lift this. (6) Characters do not lie on top of each other, as in a doubled text layer, and none straddles the region's edge. (7) **Ink and characters agree** on the page image, which exists anyway for layout detection: each line of characters covers visible marks, which refuses hidden, white, covered and off-page text; and the region has no marks outside its characters beyond rules and underlines, which sends text drawn as a picture or as outlines to the recogniser. | 11.3 |
| C234 | **What the text becomes.** The element's type, box, label and place in the reading order come from layout detection, exactly as for a recognised region, so order across columns does not rest on the order in the file. Inside a region, characters are grouped into lines by position, lines are joined with a space, a hyphen that PDFium marks as a line-break hyphen is removed, and only the Latin ligatures are decomposed. The text is plain, with no markup, as the schema asks, and carries no confidence. It goes through the same normalisation and the same Markdown escaping as recognised text (C27, C28), so text in a file gains no way to add HTML or a link. Raised and lowered characters become ordinary ones; 11.5 measures what that costs. | 11.3, 11.4 |
| C235 | **What still runs.** Rasterising and layout detection run on every page. The path saves recognition requests, not client CPU: layout took about 0.45 s a page and the file's signals about 8 ms (informal, medians or means on an M6). A **single-stage** pipeline has no regions, so it refuses the setting, as it refuses others without effect (P2). | 11.4 |
| C236 | **Off by default** until the owner decides (question 3). One setting, `read_digital_pages`, with the flag `--read-digital-pages` and the variable `SLM_OCR_READ_DIGITAL_PAGES`, which the worker reads as well. With it off, the requests sent and the Markdown are byte for byte those of today, which a test holds. | 11.4 |
| C237 | **`text_origin` on an element**: `file` or `recogniser`, optional, present on every succeeded element whose text was read, absent where nothing was read. A new optional field is a minor version ([`contracts/README.md`](../contracts/README.md#versioning)): `result.v1` becomes 1.1.0 and the HTTP interface 1.3.0. Why a region was not trusted stays in the parse report, as C21 keeps the signals. | 11.4 |
| C238 | **ADR. A file's text is untrusted input that can differ from what a reader sees.** With the pixels read by a recogniser, a result says what the page shows; with the file read, it says what the file claims. The checks of C233 bound the difference; one gap stays, a font that maps its glyphs to wrong but valid characters, and it is documented and has a test that states it. Work on hostile files is bounded: reading happens inside the same calls, lock and process caps as today ([the worker's bounds](../docs/worker.md#its-bounds)); a page with more than 100,000 characters goes to the recogniser without being read; and any PDFium error while reading text sends the page to the recogniser instead of failing the parse. | 11.2–11.4 |
| C239 | **Thresholds are set on our own documents.** The numbers of C232 and C233 are fixed on documents written by the project, where the right text is known. olmOCR-bench is used to report, not to tune: a rule changed after its scores were seen is a new experiment, and its write-up says so. The informal counts above looked at that benchmark's PDFs, not at any score. | 11.2, 11.3, 11.7 |
| C240 | **Accuracy is measured without a second GPU run.** The "before" is a run of our pipeline that recognised everything (5.11's on olmOCR-bench). If its run directory holds each page's result (11.1), the "after" is composed on the CPU: the same elements, with the text of every region that C233 accepts replaced by the file's, and the Markdown written again by the same code. All else is identical by construction, so the difference is the path's alone. The official scorer scores both. The result says it was composed, and 11.7 compares it with a real run. | 11.1, 11.5, 11.7 |
| C241 | **Which data can show it.** OmniDocBench at the pinned revision is 1,651 PNG and JPEG images and no PDF, so the path never applies there. olmOCR-bench is 1,403 single-page PDFs, most with a text layer, scored with tests of text, order, tables and formulas: it is the measuring set. Its limits: English only, and single pages chosen to be hard. Our own document set (D18), which milestone 10 builds, adds digital pages whose source is known, and is scored when it exists. Figures given: the score overall and by category, the share of regions and requests saved, pages per second and engine cost per 1,000 pages. | 11.5, 11.7 |

### The serving experiments

| ID | Choice | Used by |
|---|---|---|
| C242 | **Replay, so that the engine alone is measured.** The pipeline's own code cuts and encodes the crops of C122's 300 pages once, for one recogniser profile; a replay sends them in a fixed shuffled order through the pipeline's engine client with a set number in flight. Layout detection on the client then limits nothing. A measurement is 60 s of warm-up and 300 s counted, so its cost is known in advance. It gives regions per second, output tokens per second, latency, and pages per second as regions per second over the mean regions of a page. Informal, on 45 of those pages with GLM-OCR's geometry: 13 regions, 2,130 image tokens and 0.8 MB of PNG a page, with a median crop of only 31 tokens. The runner reads the engine's metrics as C122 does; a measurement in which the stated number was not in flight in at least 90 % of samples is refused. The order never repeats within a measurement of the caches (11.12). | 11.6, 11.8–11.12 |
| C243 | **One thing changed, and when a difference is believed.** Each setting is measured in at least two separate engine starts, in mirrored order (A B B A, or A B C C B A) in one session, so that a drift over the session falls on both. A difference is reported as real only if every value of one setting lies on the same side of every value of the other, the means differ by at least 5 %, and the difference is more than twice the larger spread between two starts of one setting. Otherwise the write-up says "no measurable difference". 11.7 and 11.9 change nothing in the engine, so they compare passes within one start. Two starts are too few for a statistical test, and the write-up says that too: this is a threshold, not a significance level. If the two starts of A differ by more than 10 %, the experiment stops, because nothing smaller could be seen. | 11.7–11.12 |
| C244 | **Engine variants are a closed table.** Each variant names the shipped specification it starts from and the flags it changes, and a test fails on any other. The shipped specifications and their tests do not change. A variant may also set the scale of the crops, for C250. Variants may take 128 requests at once where the shipped container takes 64 (C56); C54's hardware and limits hold for all. A default changes only in a pull request of its own that cites the experiment. | 11.6 |
| C245 | **A faster setting must read the same.** Every answer of a replay is kept in the run directory. For each pair the write-up gives the share of regions with identical text, beside the same share between the two starts of A, which is the engine's own noise. If a setting's share is more than one percentage point below that, it may not become a default until it has been scored on a benchmark. | 11.8–11.12 |
| C246 | **Experiment files and write-ups.** An experiment writes one JSON file, `results/experiments/<experiment>/<date>-<id>.json`, under a schema of its own: the claim and its source, the settings with every flag, the order of starts, each measurement, pins, hardware, commands, cost, and the verdict by C243. The chart generator does not read that directory, so no experiment can become a point. The write-up, `docs/experiments/<experiment>.md`, is one page: the claim, what was changed, the figures from the file, what we do as a result, and what it does not show. An experiment that failed or showed nothing is written up in the same form. Files and pages are shown to the owner privately before any push (owner question 7 of milestone 5). | 11.6–11.14 |
| C247 | **Batching** (P3). A: the engine's defaults, which vLLM 0.36.0's source sets for a card with 24 GB to 2,048 batched tokens and 256 sequences. B: the reference's 262,144 and 512. C, for GLM-OCR: 16,384 and 256, because vLLM's tuning guide recommends more than 8,192 for throughput with small models on large GPUs. 64 in flight. **Expected** (inferred): little difference between A and C, because the crops are small; no gain from B, and perhaps no start at all, since vLLM also sizes its image-encoder budget and cache from this number. The reference's 512 sequences can never fill: its client sends at most 128 (P1). | 11.8 |
| C248 | **Multi-token prediction.** A: off, as shipped (C59). B: on, with one speculative token, as vLLM's GLM-OCR recipe has it. Measured with 1 and with 64 in flight. What is known: the GLM-OCR report claims about 50 % more throughput without naming hardware or engine; users measured 1.53 times faster with CUDA graphs off but 0.62 times, that is slower, with them on, which is vLLM's default (A100, vLLM 0.17.1); vLLM's Qwen 3.5 recipe says it lowers latency at the cost of throughput under load; a later paper measured GLM-OCR slower with it (0.472 against 0.571 pages a second, on different engines). vLLM 0.29.0 could not start GLM-OCR with it; the two fixes are in 0.36.0's source, but nobody here has run it. **Expected**: faster at 1 in flight, equal or slower at 64. N-gram and suffix methods, which need no draft model either, look for repeats of earlier text, which a short crop's prompt does not have, so they are not planned. | 11.10 |
| C249 | **Concurrency.** One engine start with 1, 8, 32, 64 and 128 in flight, up and then down again. It tests the reference's "1.86 pages/second", which is GLM-OCR's published figure at one request at a time, and shows what our default of 32 (C24) leaves unused. **Expected**: the rate flattens somewhere between 32 and 128. | 11.9 |
| C250 | **Image budget and context length** (P5). *Image budget*: crops prepared at half the pixels (sides × 0.71), against the profile's own size; fewer image tokens should be faster, at a cost in accuracy that only a scored run can show. *Context length*: the reference's 16,384 for Qwen 3.5 4B against our 20,480 (C59). By arithmetic on the image sizes, 153 of OmniDocBench's 1,651 pages, sent whole, leave less than the 8,192-token answer under 16,384, and none does with GLM-OCR; vLLM then lowers the answer's limit quietly. So 20 of those 153 pages are sent whole under both, and the cut-off answers counted. The reference's claim that a shorter context "frees gigabytes" is read from the engine's start-up log, which states the size of the KV cache. **Expected**: the same cache size, and few pages actually cut off. | 11.8, 11.11 |
| C251 | **Caches and the memory share.** A: as shipped. B: prefix cache and image cache on, as in the reference. C: `--gpu-memory-utilization` left unset, as vLLM recommends since 0.34, where a value below 1.0 takes memory from the KV cache; C59 set 0.90 when that was newer. **Expected**: no difference in either. One token takes 64 KiB of KV cache in GLM-OCR (its configuration: 16 layers, 8 key-value heads of 128, two bytes), so 64 small crops need a small part of the card. It is cheap, and the first to be skipped after Qwen's half of 11.10. | 11.12 |
| C252 | **Spending.** Every GPU run goes through the launcher and the guard (C52, C53) with `SLM_OCR_MODAL_BUDGET=30`, one container, sessions of at most 90 minutes, each approved by the owner in its session. An experiment ends early on any of these: a setting's engine does not start in two tries, which is then its result; the spread of A is over 10 % (C243); or the next measurement would not finish inside the session. Milestones 4, 5, 6 and 10 come first when a month has no room for both. | 11.7–11.13 |

### The techniques, and closing

| ID | Choice | Used by |
|---|---|---|
| C253 | **The rule for choosing techniques** (D21). From milestone 10's errors of our pipeline, each class of error (by element type and page attribute) gets a *reach*: the points the overall score would gain if that class were read perfectly, computed by putting the ground truth in its place and scoring again, on the CPU. A technique qualifies if it needs no training; its reach is at least 1.0 point on one benchmark (the margin of C121), or it saves at least 10 % of engine cost; by estimate it adds no more than a quarter to engine cost; its licences pass [ADR 0005](../docs/adr/0005-licence-and-terms-constraints.md); and it fits two pull requests. Those that qualify are ranked by reach per added cost, and **at most two** are taken. Pages are split in two by a fixed seed: the choice and any tuning use one half, and the reported effect is that on the other half, with the full score beside it. If none qualifies, the write-up says so, and that is a valid end. | 11.13 |
| C254 | **Closing.** The release is the next minor version in the order milestones close, titled with the milestone's name. The milestone closes after milestone 10. | 11.14 |

## What it costs

Prices are Modal's of 2026-12-27 (<https://modal.com/pricing>), unchanged since the guard's table: L4 $0.000206 a second, CPU $0.0000131 a core-second, memory $0.00000222 a GiB-second. The engine's container (C54) costs $0.00029392 a second at its requests, which the planned figures use, and $0.00031168 at its limits, so a session of 90 minutes costs at most $1.683, which is what the guard counts.

**Assumed**, until milestones 4 and 5 measure them: an engine start takes 300 s inside a session, and 600 s for a run on its own with its scale-down tail (milestone 5's figure); recognition runs at 0.5 pages a second (milestone 5's figure). A measurement takes 360 s by design (C242), and stopping an engine 60 s (its scale-down window).

| Task | Working | Seconds | Planned | Sessions at most | Ceiling |
|---|---|---|---|---|---|
| 11.7 | 600 start; 300 pages before (600) and after (250, assumed), each twice | 2,300 | $0.68 | 1 | $1.68 |
| 11.8, GLM-OCR | 3 settings × 2 starts × (300 + 360 + 60) | 4,320 | $1.27 | 2 | $3.37 |
| 11.8, Qwen | 2 settings × 2 starts × 720; context check 300 on a running engine, and 660 with a start | 3,840 | $1.13 | 1 | $1.68 |
| 11.9 | 300 start; 5 levels × 2 × 360; 60 | 3,960 | $1.16 | 1 | $1.68 |
| 11.10, GLM-OCR | 2 settings × 2 starts × (300 + 2 × 360 + 60) | 4,320 | $1.27 | 2 | $3.37 |
| 11.10, Qwen | the same | 4,320 | $1.27 | 2 | $3.37 |
| 11.11 | scored run, 1,651 ÷ 0.5 + 600 = 3,902; replay 300 + 4 × 360 + 60 = 1,800 | 5,702 | $1.68 | 3 | $5.05 |
| 11.12 | A B C A: 4 starts × 720 | 2,880 | $0.85 | 1 | $1.68 |
| **Named experiments** | | 31,642 | **$9.30** | 13 | **$21.88** |
| Techniques, each | OmniDocBench 3,902; olmOCR-bench 1,403 ÷ 0.5 + 600 = 3,406; throughput 1,200 | 8,508 | $2.50 | 5 | $8.42 |
| **With two techniques** | | 48,658 | **$14.30** | 23 | **$38.71** |

**Against the estimate of $15–30.** The planned figure is just below it, and every session at its limit would pass it. With the recommended cap of $30 and the cuts of question 7 (Qwen in 11.10, $3.37; 11.12, $1.68; the second technique, $8.42), the ceiling is $25.24.

**By month.** The guard allows $25 a month and counts sessions of the last 24 hours at their full ceiling, so a day holds only a few. Milestone 10's own schedule was not available when this was written; at the plan's $40–60 it needs at least two months, which is why this milestone's sessions are placed around it.

| Month | From this milestone | Planned | Ceiling | Beside |
|---|---|---|---|---|
| January | 11.7, inside 5.11's throughput session (question 6) | $0.50 | nothing new | Milestones 4 and 5, whose ceiling of $23.67 fills the month |
| February | 11.8, before milestone 10's throughput runs (question 5); 11.7 if January had no time | $2.40, or $3.08 | $5.05, or $6.73 | 6.8 (ceiling $3.54); milestone 10 begins |
| While milestone 10 runs | 11.9, 11.10 with GLM-OCR and 11.12, one at a time where a month has room | $3.28 | $6.73 | Milestone 10, which comes first |
| After milestone 10 | 11.11, 11.10 with Qwen, and the techniques | $7.95 | $25.25 | Nothing else planned on track B |

The last row's ceiling passes a month's $25 by $0.25, so Qwen's half of 11.10 is dropped or waits a month unless earlier sessions ran short.

**What can share a session.** 11.7 changes nothing in the engine, so it can follow any session with vLLM and GLM-OCR at the shipped settings: 5.11's, or one of milestone 10's. The levels of 11.9 up to 64 can too. 11.8, 11.10 and 11.12 restart the engine with other flags and cannot. A run of milestone 10 at the shipped settings never replaces setting A of an experiment, which has to be measured in the same session as B (C243).

---

## 11.0 Write the milestone 11 task breakdown

**Do**
- This file, after the research it records.
- Once the owner has agreed it, open one issue per task under milestone 11, each with its acceptance criteria and, for a task that spends, its expected cost.

**Accept when**
- The owner has agreed this file, C231–C254 and the answers to the questions, and D9 is reworded if question 1 is answered as recommended.
- Every scope item, the exit evidence and P3 and P5 are covered, as "Coverage" shows.
- Each task has an issue under milestone 11.

## 11.1 Keep each page's result in the run directory

Spends nothing. Needs nothing. **Merge before 5.11's paid run starts**, which has to be made from a commit that holds it.

**Do**
- `pages` writes each terminal page's result (`result.v1` JSON) into the run directory beside its Markdown prediction, with its checksum in the page's record. It holds the dataset's text, so it stays outside the repository, as predictions do (C127).
- `docs/benchmarks.md`: what a run directory holds.

**Accept when**
- A run against the simulator on both fixtures leaves, for every page with a result, a file that validates against `result.v1` and whose `markdown` is byte for byte the page's prediction; a page whose parse failed has none.
- A run directory made before this change still resumes and scores.
- Nothing under `results/` gains any text, shown by the existing tests.

## 11.2 What the file says about its text, and documents that mislead

Spends nothing. Needs question 1.

**Do**
- `documents`: the characters of a PDF page as displayed, each with its box, and flags for no Unicode mapping, invisible drawing, generated by PDFium, line-break hyphen and angle; bounded as C238 says.
- The new signals of C232 in `TriageSignals` and the parse report: the shares of invisible, unmapped and turned characters. Every page still goes to be recognised.
- Documents written by `make_documents.py`, each with its true text beside it: recognised text under a scan, once right and once wrong; a font with no Unicode map; a font whose map gives wrong letters; white text; text covered by a picture; text off the page or clipped; a doubled text layer; text drawn as outlines; a caption inside a picture; two columns written line by line across both; a rotated page and turned text; a right-to-left paragraph; a formula in a sentence; a table; more than 100,000 characters.

**Accept when**
- For each document, a test shows the signals it should raise, and that the wrong-letters font raises none, which is the known limit of C238.
- The signals of a page keep to the existing time test's bound for 16 pages, or the pull request gives the new time and why it is acceptable.
- A PDFium error while characters are read becomes "not readable from the file", in a test, never a failed parse.
- With no setting changed, golden files and requests are unchanged; `just check` passes.

## 11.3 Which regions may be read from the file

Spends nothing. Needs 11.2 and question 2.

**Do**
- `digital`: the page gate of C232 and the region gate of C233 as pure functions of the characters, regions and page image, each refusal with a reason from a closed list; and the text of an accepted region (C234).
- Fix the thresholds on the project's documents (C239), and record each value and its reason beside it in the code.
- ADR 0012 for C238.

**Accept when**
- Every document of 11.2 is either read with exactly its true text or refused with the expected reason; the wrong-letters font is the only one read wrongly, and its test says so.
- On the existing digital fixtures (`text-page.pdf`, `sixteen-pages.pdf`, `two-sizes.pdf`), accepted text equals the text they were written from.
- Two-column text comes out column by column whatever its order in the file.
- Each threshold has a test on both sides of it, and `just check` passes.

## 11.4 The digital-page path in the pipeline and the contract, off

Spends nothing. Needs 11.3 and question 4.

**Do**
- Page triage that decides `READ_DIRECTLY`; the pipeline reads accepted regions from the file and sends the rest; no engine request for an accepted region (C231, C235).
- The setting of C236, for the command, the library and the worker.
- `text_origin` (C237): the schema, its examples, the Python types, `openapi.yaml`, the in-memory implementation, the contract suite, and both targets wherever a version is checked or written.
- The parse report: regions read from the file, and refusals by reason.
- `docs/pipeline.md`: what the path does, what it leaves to the recogniser, and what it is not safe against (C238). `GLOSSARY.md`: **Page triage** says that a digital page may still have regions recognised. Row V4 to "in place, off by default".

**Accept when**
- With the setting off, golden files hold the same Markdown, elements and requests as before, `text_origin` and the version aside.
- With it on, against the scripted recogniser, a page of text sends no request; a page with a table, a formula and a figure sends exactly those; and a document mixing scanned and digital pages gives one result in order.
- A digital document with every region read from the file succeeds while the engine is unreachable, because nothing asks it.
- A single-stage configuration with the setting is refused; an image document gives the same result with it on or off.
- The contract suite passes against the in-memory implementation, the Rust API and the local Modal target; a 1.0.0 result still validates; `just check` and `just hooks` pass.

## 11.5 Measure the path without an engine

Spends nothing. Needs 11.1 and 11.4 to build; 5.11's olmOCR-bench run for its figures.

**Do**
- `recompose` (C240): from a run directory with results, and the documents, write the predictions the pipeline would have given with the path on, into a run directory of their own, for the official scorer.
- A count over a page set, with no engine: pages by gate, regions by reason, and the share of requests and image tokens saved.
- Once 5.11's run exists: score before and after, overall, by category, and page by page; list every test that passed before and fails after, by cause.

**Accept when**
- Against the simulator on the olmOCR-bench fixture, recomposing a run with the path off gives its predictions exactly, and with the path on gives exactly what a real parse with it on gives.
- A recomposed run is marked as composed, and cannot be written under `results/<benchmark>/`.
- After 5.11, the scores and the list of new failures are with the owner privately, before any push; a rule changed because of them is recorded as C239 asks.

## 11.6 Replaying crops, engine variants and the experiment file

Spends nothing. Needs nothing. May run beside 11.2–11.5.

**Do**
- `replay` (C242): prepare the crops of a page set once, with a manifest of their hashes; send them at a stated number in flight; sample the engine's metrics; keep every answer in the run directory.
- `experiments` (C243, C245, C246): the plan of an experiment (settings, order, loads), its file and schema, the verdict, and the share of identical answers. A dry run prints the order, the seconds and the cost, and refuses a plan that does not fit its session.
- The variants of C247, C248, C250 and C251 in the closed table of C244, each with the command line it gives.
- `docs/experiments/`: an index page and the outline of a write-up.

**Accept when**
- Against the simulator with a set delay, the rate and latencies equal those worked out by hand from the same run's records, and a measurement whose stated load was not reached is refused.
- The verdict function gives each of its three answers on made-up numbers, and stops on a spread of A over 10 %.
- A test compares each variant's command line with the shipped one and finds only the flags the table names; the shipped specifications' tests are untouched and pass.
- An experiment file from the simulator cannot be committed under `results/experiments/`, in a test; the chart generator gives the same output with and without experiment files.
- The dry run of each experiment prints the seconds of "What it costs".

## 11.7 The digital-page path, before and after

Spends GPU: planned $0.68, or $0.50 inside 5.11's session; ceiling one session, $1.68. Needs 11.5 and 5.11, and the owner's approval in its session.

- **Claim.** Text that a file holds needs no recogniser, which saves cost and avoids errors (V4). Published elsewhere: Marker reports 16.9 pages a second for its mode that reads the file where it can, against 4.5 with every page recognised, for 80.5 against 85.9 on its own benchmark (self-reported; section 11.5 of the reference analysis).
- **Hypothesis.** On digital pages the engine does less than half the work, and accuracy stays within 1.0.
- **Before and after.** The setting off, then on; same engine, same commit, 300 olmOCR-bench PDFs that pass the page gate, chosen by seed, 32 in flight, off, on, on, off.
- **Metric.** Pages per second and engine cost per 1,000 pages (C122's window), requests saved, and whether layout detection became the limit; accuracy from 11.5, overall and by category.
- **Ends early** if the first pair shows less than 5 % difference in rate, or an answer differs from what 11.5 composed for a reason other than the engine's noise.

**Do**
- Let the throughput runner take a chosen page set of olmOCR-bench; run as above; write it up, with the documents the path cannot read safely.
- Put question 3 to the owner with the figures.

**Accept when**
- The experiment file and the write-up are approved by the owner and committed, and they say that OmniDocBench cannot show this effect.
- The share of regions on which the real run and the composed one agree is stated.
- The owner's answer on the default is recorded, and row V4 and `docs/pipeline.md` match it. Turning it on is a pull request of its own.
- The session's ceiling, the guard's answer and the metered cost are in the pull request; no app is left running.

## 11.8 The reference's batching limits

Spends GPU: planned $2.40 (GLM-OCR $1.27, Qwen 3.5 4B $1.13); ceiling three sessions, $5.05. Needs 11.6, 4.5 and 4.6. Before milestone 10's throughput runs (question 5).

- **Claim.** `--max-num-batched-tokens 262144 --max-num-seqs 512` keeps the GPU full: the reference's README says each crop is about 6,000 tokens, so 42 images prefill at once. It is unbenchmarked, on an A100 with Qwen 3.5 4B (P3).
- **Hypothesis, before and after.** C247. Before: the reference's values. After: vLLM's defaults, and 16,384 for GLM-OCR.
- **Metric.** Pages and output tokens per second at 64 in flight, latency, the KV cache's size and pre-emptions from the engine.
- **Also, with Qwen.** The context length of C250: 20 whole pages under 16,384 and under 20,480 (P5).
- **Ends early** if the reference's values do not start in two tries: that is then the result, and the remaining settings are measured without it.

**Do**
- Run the dry run, get the approval, run both recognisers, each in its own session; write it up.

**Accept when**
- Each setting has two starts, or its failure to start is recorded with the engine's message.
- The write-up answers P3 in one sentence, says how many of the 20 pages were cut off under each context length, and gives the KV cache's size under both (P5).
- If a setting beats the default by C243 and C245, a pull request that changes the shipped specification is opened, and row V27 is updated either way.
- The owner approved the files before the push; costs and the empty app list are in the pull request.

## 11.9 Concurrency

Spends GPU: planned $1.16; ceiling one session, $1.68. Needs 11.6 and 5.11.

- **Claim.** "1.86 pages/second", in the reference's README, is GLM-OCR's own figure at one request at a time on hardware its report does not name; and a client setting of 512 workers "matches" the engine (P1).
- **Hypothesis, before and after.** C249. Before: 1 in flight, and our default, 32. After: 8, 64 and 128.
- **Metric.** Pages per second and engine cost per 1,000 pages at each level, with the latency at the 50th and 99th percentiles.
- **Ends early** if 5.11 already showed 64 no better than 32 by C243: then 128 is dropped.

**Do**
- One start, the levels up and then down; write it up with the curve. One start serves every level, so the spread is between the two passes, and the write-up says so.

**Accept when**
- Every level has two measurements in which the stated load was reached, or the write-up says at which level the client or the link gave out.
- The write-up says whether 32 stays the default (C24), and sets 1.86 beside our figure at one in flight with the difference in conditions.
- The owner approved the files before the push; costs and the empty app list are in the pull request.

## 11.10 Multi-token prediction

Spends GPU: planned $2.54 (each recogniser $1.27); ceiling four sessions, $6.73. Needs 11.6, 4.5 and 4.6. Qwen's half is the first thing cut.

- **Claim.** "~50% throughput increase" from multi-token prediction, in the reference's README; it is GLM-OCR's figure, and the reference never turns it on.
- **Hypothesis, before and after.** C248. Before: off. After: one speculative token.
- **Metric.** Output tokens and pages per second at 1 and at 64 in flight, latency, and the engine's counts of drafted and accepted tokens.
- **Ends early** if the engine does not start with it in two tries, or if the first pair is more than 20 % slower at both loads. Qwen is run only if GLM-OCR gains at either load, or money is left at the end.

**Do**
- Run GLM-OCR; decide on Qwen by the rule above; write it up. SGLang, whose GLM-OCR page recommends three steps and four draft tokens, is not run: it is an option below.

**Accept when**
- Both loads have two starts for each setting, with the acceptance rate, or the failure to start is recorded.
- The write-up gives the effect at each load, sets it beside the published figures with their conditions, and says what was not run and why.
- The owner approved the files before the push; costs and the empty app list are in the pull request.

## 11.11 The image budget

Spends GPU: planned $1.68; ceiling three sessions, $5.05. Needs 11.6 and milestone 10's scored OmniDocBench run of our pipeline with GLM-OCR, which is its "before". The "after" is made from that run's commit with the one change, in a checkout of its own.

- **Claim.** The reference sizes its engine for about 6,000 tokens a crop, from a setting its SDK never reads (section 4 of the reference analysis). Ours are far smaller (C242); the open question is whether they can be smaller still.
- **Hypothesis, before and after.** C250. Before: the profile's own size. After: half the pixels.
- **Metric.** Pages per second by replay; OmniDocBench overall, and by element type.
- **Ends early** if the replay, which runs first and costs $0.53, gains less than 5 %: the scored run is then not made.

**Do**
- Replay both sizes, then score the smaller one if it is worth it; write it up.

**Accept when**
- The write-up gives speed and accuracy together, and says which regions lose most.
- A smaller size becomes a profile's default only if the overall score falls by no more than 0.5 and engine cost by at least 10 %, in a pull request of its own.
- The owner approved the files before the push; costs and the empty app list are in the pull request.

## 11.12 Caches and the memory share

Spends GPU: planned $0.85; ceiling one session, $1.68. Needs 11.6 and 4.5. Second in the order of cuts.

- **Claim.** The reference leaves the prefix and image caches on, and gives the engine 0.90 of the memory, as we do.
- **Hypothesis, before and after.** C251. Before: as shipped. After: the caches on; then the memory share unset.
- **Metric.** Pages per second at 64 in flight; the caches' hit rates and the KV cache's size from the engine.
- **Ends early** if the first start with caches on shows a hit rate under 1 % and a rate within 5 % of A's: it is not repeated.

**Do**
- Order A, caches, memory, A; write it up as one page with two answers. One start of each change is not enough for C243's rule, so a difference of 5 % or more is repeated before it is reported.

**Accept when**
- The write-up says whether C59's three settings stay, and row V27 matches.
- The owner approved the files before the push; costs and the empty app list are in the pull request.

## 11.13 Choose the training-free techniques

Spends nothing itself. **Cannot start before milestone 10's error breakdown exists.** What it chooses may spend at most two times $2.50 planned, $16.83 at the ceiling.

**Do**
- Compute the reach of each error class (C253) from milestone 10's runs of our pipeline, on the choosing half of the pages.
- Go through the candidates below, and any that the errors suggest or that appeared since; read each source again.
- Put at most two to the owner, with reach, cost, licence and what would end each early. For each one agreed, add a task to this file with the same headings as 11.8 to 11.12, and open its issue.

**Accept when**
- The table of reaches is shown to the owner privately, and every candidate has a line saying why it was taken or not.
- Each chosen technique has a task here with its claim, before and after, metric, cost and early end; or the file says that none qualified.
- "Which training-free techniques to build" leaves the open list of `plans/01-decisions.md`.

**Candidates known on 2026-12-27.** Listed so they are not lost; none is recommended yet.

| Candidate | What is claimed, and by whom | What would call for it |
|---|---|---|
| Read a cut-off or looping answer again with a repetition penalty | The GLM-OCR SDK ships a penalty of 1.1 for every request ([`docs/benchmarks.md`](../docs/benchmarks.md#its-configuration)); no measured gain found | Failed or runaway regions in the parse reports |
| Send tables or formulas to a second recogniser | An option of [ADR 0004](../docs/adr/0004-compete-on-accuracy-versus-cost.md); no published result found (section 11.5 of the reference analysis) | One recogniser clearly ahead on one element type in milestone 10 |
| Check and correct large tables | +1.57 TEDS on average and +5.66 on large tables, with three frozen parsers ([arXiv 2608.09842](https://arxiv.org/abs/2608.09842)); uses a second, general model, whose cost its abstract does not state | Large tables losing the most |
| Compare two recognisers and look again where they differ | F1 for finding bad output up 42.1 % over asking a model to judge ([arXiv 2504.11101](https://arxiv.org/abs/2504.11101)) | Errors spread over all types, with the recognisers failing on different pages |
| Use the engine's token probabilities to pick regions to read again | Calibration varies by model, and no gain was published (section 11.5 of the reference analysis) | Failures that carry low probabilities, which costs nothing to check first |
| Enlarge small crops, or add a margin | Our own settings: a margin of 0, and a median crop of 31 image tokens (informal); no published figure | Errors concentrated in small regions |
| A newer layout model | PaddleOCR-VL-1.8's authors report 97.44 on OmniDocBench v1.6 with PP-DocLayoutV4, a new recogniser included ([arXiv 2612.04209](https://arxiv.org/abs/2612.04209)); its licence and an ONNX export are unchecked | Missed or wrongly ordered regions |
| Fix what our own output format costs | Milestone 5's owner question 11 sends any cost of escaping here | Points lost in formatting and not in reading |
| Draft the text cheaply and let the recogniser verify it | 2.42 times faster end to end with one single-stage recogniser, on Transformers and A100s ([arXiv 2602.12957](https://arxiv.org/abs/2602.12957)); no engine we use offers it as published | Engine cost, not accuracy, being the gap |

## 11.14 Close the milestone

**Do**
- Check every row the milestone touched (D29, D34): V4, V27 and any new one.
- `docs/experiments/` index: every experiment with its verdict in one line, those that did not help and those not run included; the README's status; the actual spend against this file.
- Set the version and tag, following `CONTRIBUTING.md`'s release steps, with the milestone named in the tag's subject.

**Accept when**
- Every experiment that ran has its write-up and file, and every one that did not run says why.
- Milestone 10 has closed, and milestone 11 has no open issue but this one.
- No app of this project is running on Modal, shown by `uv run modal app list`.
- After the owner merges and tags, the release exists with generated notes, and its title names milestone 11.

## Options not planned

For the owner to take or leave (question 9). None is needed for the exit evidence.

| Option | Why it might be worth it | Cost | Recommendation |
|---|---|---|---|
| FP8 weights, made by vLLM when it loads the model (`--quantization fp8_per_tensor`) | No download and no new licence; vLLM says FP8 brings up to 1.6 times the throughput and runs natively on this GPU's generation. A 0.9B model may gain less | Replay of two starts, 1,440 s, $0.42, and a scored run, $1.15 | Take it if money is left |
| Multi-token prediction on SGLang | Its GLM-OCR page turns it on, with settings of its own | $1.27 | Only if vLLM's gains |
| GPU snapshots for cold starts | Could shorten the slowest part of a first request | A deployed session and its approval (D17); not estimated | Leave out while it is alpha |
| Reading tables from the file | Would save the dearest regions of a digital page | Free to build, but a large task with its own accuracy risk | After 11.7, if tables dominate what is left |
| An A100 beside the L4 | The reference's GPU, for a like-for-like P3 | $0.000694 a second for the GPU alone, 3.4 times the L4's | No |

## Coverage

| From `plans/02-milestones.md`, section 11 | Where |
|---|---|
| The digital-page path | 11.2–11.5, 11.7 |
| Serving experiments from the reference's claims: speculative decoding | 11.10 |
| Token budgets | 11.8 (batched tokens, context length), 11.11 (image tokens) |
| Concurrency | 11.9 |
| Each with a before and an after | C243, and each task's "Before and after" |
| Training-free techniques chosen from milestone 10's error breakdown | 11.13, and the tasks it adds |
| Exit evidence: one write-up per experiment, including those that did not help | C246, 11.7–11.12, 11.14 |
| P3: batching limits unbenchmarked | 11.8 |
| P5: a full page plus its answer can pass the context length | Avoided by C59 and checked on an engine by 4.6; its before and after is in 11.8 |
| D9, D21, V4, V27 | 11.4 and 11.7; 11.13; 11.4 and 11.7; 11.8 and 11.12 |

## The research record

Read on 2026-12-27 unless dated otherwise. vLLM is at v0.36.0 (released 2026-12-25) and SGLang at v1.0.1 (2026-12-22), the versions the engines pin.

### Informal checks on a Mac

An Apple M6 with the repository's own environment (pypdfium2 5.16.0, PDFium 8216) and the layout model already installed. Scripts were thrown away, nothing was downloaded, no engine ran and nothing was scored. The benchmark PDFs and images were those the harness had already fetched at its pinned revisions.

- **The project's fixtures**: `text-page.pdf` has 1,527 characters and no image; `scanned-page.pdf` none and full coverage; `rotated-page.pdf` has all its characters turned in the file and upright as displayed, so angles have to be judged after rotation.
- **olmOCR-bench's 1,403 PDFs**, one page each. "Passes" means at least 50 visible characters, at most 1 % each unmapped, private-use, control or invisible, at most 5 % turned, and pictures over at most half the page:

| Category | Pages | Under 50 characters | 50 or more under a picture over 80 % of the page | More than 1 % unmapped | Passes |
|---|---|---|---|---|---|
| `arxiv_math` | 522 | 0 | 0 | 76 | 428 |
| `headers_footers` | 266 | 16 | 22 | 9 | 199 |
| `multi_column` | 231 | 11 | 28 | 13 | 173 |
| `tables` | 188 | 14 | 11 | 3 | 143 |
| `long_tiny_text` | 62 | 23 | 23 | 0 | 16 |
| `old_scans` | 98 | 98 | 0 | 0 | 0 |
| `old_scans_math` | 36 | 21 | 15 | 4 | 0 |
| All | 1,403 | 183 | 99 | 105 | 959 |

- **What is on such pages**: layout detection on 48 that pass (12 each from the first four rows, chosen by seed) gave 952 regions: 729 text without an inline formula, 106 text with one, 80 formulas, 20 tables and 17 figures. No page of `arxiv_math` or `tables` could be read wholly from the file. Rules (3) to (7) of C233 were not applied, so the real share is lower.
- **Not tried**: the ink check, and the quality of the text itself.
- **Context length**: from the sizes of OmniDocBench's 1,651 images, the 3,500 px cap and each profile's geometry, a whole page is at most 9,701 image tokens for Qwen and 6,111 for GLM-OCR.

### Sources

| Subject | What it says | Source |
|---|---|---|
| Batching defaults | Under 70 GB of GPU memory, or on an A100: 2,048 tokens and 256 sequences for the server | vLLM, [`arg_utils.py`](https://github.com/vllm-project/vllm/blob/v0.36.0/vllm/engine/arg_utils.py), `get_batch_defaults` |
| Batching advice | More than 8,192 for throughput, "especially for smaller models on large GPUs"; since 0.34 a memory share under 1.0 takes memory from the KV cache | vLLM, [optimisation guide](https://github.com/vllm-project/vllm/blob/v0.36.0/docs/configuration/optimization.md), [0.34.0 release notes](https://github.com/vllm-project/vllm/releases/tag/v0.34.0) |
| Large batch limits on an A100 | A larger default had lowered throughput there; undoing it gave +36 % with a 70B model on two GPUs | vLLM [#17885](https://github.com/vllm-project/vllm/pull/17885) |
| Encoder budget | The image encoder's budget and cache follow `max_num_batched_tokens`, raised to the largest single image | vLLM, [`scheduler.py`](https://github.com/vllm-project/vllm/blob/v0.36.0/vllm/config/scheduler.py), [`encoder_cache_manager.py`](https://github.com/vllm-project/vllm/blob/v0.36.0/vllm/v1/core/encoder_cache_manager.py) |
| Multi-token prediction, GLM-OCR | One speculative token | vLLM, [recipe](https://github.com/vllm-project/vllm/blob/v0.36.0/recipes/models/zai-org/GLM-OCR.yaml) |
| The same, Qwen 3.5 | "at the cost of lower throughput under load"; opt-in for the 4B | vLLM, [recipe page](https://docs.vllm.ai/projects/recipes/en/latest/Qwen/Qwen3.5.html), [4B recipe](https://github.com/vllm-project/vllm/blob/v0.36.0/recipes/models/Qwen/Qwen3.5-4B.yaml) |
| The same, in general | vLLM's documentation rates it "medium to high gain" even at high load, and also says speculation suits "medium-to-low QPS" | vLLM, [speculative decoding](https://github.com/vllm-project/vllm/blob/v0.36.0/docs/features/speculative_decoding/README.md) |
| The claim of 50 % | About 50 % more throughput, and 1.86 pages a second at "single replica, single concurrency"; neither hardware nor engine is named | GLM-OCR report, [arXiv 2603.10910](https://arxiv.org/abs/2603.10910), sections 1 and 4.1 |
| Slower with CUDA graphs | 1.53 times on the eager path, 0.62 times on the default one; two images, A100 | [GLM-OCR #218](https://github.com/zai-org/GLM-OCR/issues/218), vLLM [#37551](https://github.com/vllm-project/vllm/issues/37551) (closed as stale, not as fixed) |
| Failed to start | Two defects in 0.29.0, both reported fixed on `main`; the changed code is in 0.36.0 | vLLM [#57631](https://github.com/vllm-project/vllm/issues/57631), [`glm_ocr_mtp.py`](https://github.com/vllm-project/vllm/blob/v0.36.0/vllm/model_executor/models/glm_ocr_mtp.py) |
| Independent figures | GLM-OCR scores 95.48 with and without it, at 0.472 and 0.571 pages a second; an H100, one page in flight, vLLM for the first and SGLang for the second | [arXiv 2609.26638](https://arxiv.org/abs/2609.26638), Table 1 |
| SGLang | GLM-OCR with EAGLE, three steps, four draft tokens; its hardware list does not name the L4 | SGLang, [GLM-OCR page](https://github.com/sgl-project/sglang/blob/v1.0.1/docs/cookbook/autoregressive/GLM/GLM-OCR.mdx) and its [command generator](https://github.com/sgl-project/sglang/blob/v1.0.1/docs/src/snippets/autoregressive/glm-ocr-deployment.jsx) |
| FP8 | Native on Ada, up to 1.6 times the throughput; can be made at load time | vLLM, [FP8](https://github.com/vllm-project/vllm/blob/v0.36.0/docs/features/quantization/llm_compressor/fp8.md), [online quantisation](https://github.com/vllm-project/vllm/blob/v0.36.0/docs/features/quantization/online.md) |
| Snapshots | GPU snapshots are alpha; snapshots are made "only for deployed Apps" | Modal, [memory snapshots](https://modal.com/docs/guide/memory-snapshots) |
| Reading digital pages, elsewhere | Marker scores a page's text for garbling, looks for doubled layers and repairs single blocks; pdf-inspector flags pages and fonts for recognition | Marker, [`line.py`](https://github.com/datalab-to/marker/blob/master/marker/builders/line.py) (Apache-2.0); [pdf-inspector](https://github.com/firecrawl/pdf-inspector) (MIT). Read for ideas; nothing is copied |
| What PDFium offers | Per character: Unicode, box, angle, no-map flag, generated flag, hyphen flag, and its text object's render mode | The names in `pypdfium2.raw` of the pinned pypdfium2 |

### Not established

- **Speeds on an L4.** Every pages-per-second figure in the costs is assumed. 5.10 and 5.11 replace them, and each task's dry run is made again with the measured ones.
- **How long an engine restart takes** inside a session, and so whether six starts fit in 90 minutes. Milestone 4's cold-start files will say; at 480 s a start, the GLM-OCR half of 11.8 fills a session.
- **Whether multi-token prediction works for GLM-OCR on vLLM 0.36.0**, with CUDA graphs, on an L4. It was read in the source and not run.
- **Why it was slower with CUDA graphs.** The issue was closed without an answer.
- **Whether PDFium's no-map flag is set in every case that matters.** 11.2's documents test it for the cases listed.
- **Milestone 10's schedule and its own document set.** Its breakdown did not exist when this was written; the month table and C241 are to be checked against it.
