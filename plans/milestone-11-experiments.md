# Milestone 11: Efficiency and accuracy experiments — task breakdown

| | |
|---|---|
| Version | v3 — 2026-12-27 (the digital-page path is no longer proposed). v2 the same day, after the first review of the pull request of 11.0 |
| State | Draft, not yet agreed by the owner |
| Goal | Move our point on the accuracy-versus-cost chart, and show how far: measure the reference's serving claims with a before and an after, then try the training-free techniques that milestone 10's errors call for. Reading **digital pages** from the file was tried while planning and is not proposed |
| Exit evidence | One short write-up per experiment with its measured effect, including experiments that did not help ("The digital-page path" below, 11.8–11.12, and one for each technique that 11.13 chooses); the milestone's release tagged, as the next minor version in the order milestones close |
| Real GPU | Planned about $16.90: $10.74 for what is named here and $6.15 set aside for at most two techniques not yet chosen. Ceiling $39.88 if every session ran to its limit; the owner is asked for a cap of $30 (question 3). The milestone plan's $15–30 holds. Working in "What it costs" |

This milestone is track B's last (4 → 5 → 6 → 10 → 11). Two of its tasks spend nothing and can start now (11.1 and 11.6). Its GPU tasks start in February, two of them before milestone 10's main runs, on the schedule that [milestone 10's breakdown](https://github.com/daharalabs/slm-ocr-pipeline/pull/236) sets for both. The choice of techniques (11.13) cannot be written further until milestone 10's error breakdown exists.

Decision IDs (D9, …) refer to [`plans/01-decisions.md`](01-decisions.md), defect IDs (P3, …) to [`plans/00-reference-analysis.md`](00-reference-analysis.md), section 5, row IDs (V4, …) to [`docs/deviations.md`](../docs/deviations.md), C16–C30 to the [milestone 3 breakdown](milestone-03-pipeline.md), C51–C66 to the [milestone 4 breakdown](milestone-04-inference-on-modal.md), C111–C130 to the [milestone 5 breakdown](milestone-05-evaluation-harness.md) and C171–C190 to the [milestone 6 breakdown](milestone-06-modal-target.md). C191–C217 and tasks 10.1–10.21 are milestone 10's.

**How figures are marked here.** *Informal* is a figure from a throwaway script on an Apple M6 while this file was written: it settles a planning question and is never published as a result. *Assumed* is a planning number nobody has measured. Everything else has its source beside it. No figure here is a score of this project.

## Questions for the owner

1. **Drop the digital-page path?** The idea was to copy the text a PDF already holds instead of sending those parts to the **recogniser**. It was tried on files already at hand. Recommended: **drop it now**, for three reasons.
   - *It cannot be shown to be safe.* A PDF can hold other text than its page shows. Three rounds of trying each found a new way for wrong text to pass: words hidden under a black box, invisible or replaced words, and then the reverse, a "not" that the page shows and the file leaves out. The checks now catch all of these, but nothing says the list is complete. One case can never be fully closed: a font that draws a 1 and stores a 9.
   - *It would save little.* With the checks on, about 21 % of the text on digital pages could be copied, worth roughly 12 cents per 1,000 pages. The engine would still have to start for every document, and the headline chart would not move, because its pages are images.
   - *It would stay off by default* for the first reason, so few would use it.

   *What it gives up:* a saving that a better version might raise to about a third of the text, and a feature that Docling and MinerU have. If you agree, D9's second sentence and row V4 change to say so, and tasks 11.2 to 11.5 and 11.7 go. If you would rather keep the idea, the next step is one free test on the conditions given below, not building it. **Whatever you answer, 11.1 and 11.6 do not depend on it and should start now.**
2. **Run two of the experiments before milestone 10's main runs?** Batching (11.8) and concurrency (11.9) can change the settings the engine ships with, and milestone 10's costs should describe the settings we use. Recommended: **yes, both, as milestone 10's draft proposes**, planned $3.56 together. Multi-token prediction and the caches (11.10, 11.12) come after them, in April; if one changes a default, the change is scored ($1.42, in the plan) and our own point is timed again ($1.51, on top). *What it gives up:* a day or two before milestone 10's runs.
3. **The money.** Recommended: approve **$16.90 as the plan and $30 as the cap**, over at least three months. At the planned figures everything here fits. If every session ran to its limit, the first two cuts, multi-token prediction on Qwen and then the caches, would only bring $39.88 down to $35.77, so **keeping to $30 would also cost the second technique** ($26.22). The budget guard watches a month, not a milestone, so the running total is kept by hand in this file, and each session is still approved on its day.
4. **Two extras.** Compressed (FP8) weights, made by vLLM at start-up, about $1.84: recommended if money is left, since it needs no download and no new licence. GPU snapshots for faster cold starts, which C60 left to this milestone: recommended to **leave out**, because Modal still calls them alpha and makes them only for deployed apps.

## Ordering: what can start now, and what waits

| Task | Issue | Spends | When | Waits for |
|---|---|---|---|---|
| 11.0 Write the milestone 11 task breakdown | #234 | No | Now | — |
| 11.1 Keep each page's result in the run directory | — | No | **Now**, best before 5.11 runs, at the latest before 10.14 | — |
| 11.6 Replaying crops, engine variants and the experiment file | — | No | **Now** | — |
| 11.6b A crop-scale setting | — | No | After 5.11, **before 10.14** | 5.11, 10.3 |
| 11.8 The reference's batching limits | — | GPU, about $2.40 (ceiling $4.11) | February, **before 10.14** | 11.6, 4.5, 4.6, 10.8's speed-test pages |
| 11.9 Concurrency | — | GPU, about $1.16 (ceiling $1.68) | February, **before 10.14** | 11.6, 4.5, 10.8's speed-test pages |
| 11.10 Multi-token prediction | — | GPU, about $2.54 (ceiling $3.74) | April, after 10.16 | 11.6, 10.14 |
| 11.11 The image budget | — | GPU, about $1.95 (ceiling $4.87) | April | 11.6, 11.6b, 10.14 |
| 11.12 Caches and the memory share | — | GPU, about $1.27 (ceiling $2.24) | April, after 10.16 | 11.6, 10.14 |
| 11.13 Choose the training-free techniques | — | No; sets aside about $6.15 (ceiling $19.10) | April | 10.10 and 10.14's error breakdown |
| 11.14 Close the milestone | — | No | Last | All, and milestone 10 |

Each task is one GitHub issue and one pull request, opened once the owner agrees this file. The numbers 11.2 to 11.5 and 11.7 belonged to the digital-page path and are not used again.

**What lands before January's paid comparison (5.10, 5.11).** Only 11.1 and 11.6, which change the harness and add engine variants. Nothing changes in `core/` or `contracts/`, so the first comparison is made with the pipeline as it stands. 11.6b, the one task that changes `core/`, waits for it.

## Where each piece lives

- `benchmarks/src/slm_ocr_bench/`: `pages` keeps results (11.1); `replay` and `experiments` (11.6).
- `targets/modal/src/slm_ocr_modal/engines.py`: a closed table of engine variants, apart from the shipped specifications (11.6).
- `core/src/slm_ocr/pipeline/`: a crop-scale setting (11.6b).
- `results/schema/experiment.v1.schema.json` and `results/experiments/<experiment>/`: experiment files (C246). `docs/experiments/`: one page per experiment, in the site's navigation.

## Choices this breakdown assumes

C231 and C242–C254, from the block C231–C270 given to this file; C232–C241 described the digital-page path and are not used again. One settled decision changes if question 1 is answered as recommended: D9's second sentence. **ADR** marks a choice that is hard to reverse, surprising and a real trade-off.

### The digital-page path

| ID | Choice | Used by |
|---|---|---|
| C231 | **The path is not built** (question 1). Every page goes on being recognised from its pixels, so a result says what the page shows. **Page triage** stays as the step it is (C21), and its signals stay in the parse report. The finding and its evidence are in "The digital-page path: what was tried", below. | 11.0, 11.14 |

### The serving experiments

| ID | Choice | Used by |
|---|---|---|
| C242 | **Replay, so that the engine is measured and not the client.** The pages are the ones task 10.8 sets aside for this, which are in no benchmark and not in our own set, so that no default is tuned on a page that is scored (C197); 300 of them are wanted, and with fewer they repeat, except in 11.12. The pipeline's own code cuts and encodes their crops once; a replay sends them in a fixed shuffled order through the pipeline's engine client, with a set number outstanding. A measurement is 60 s of warm-up and 300 s counted, so its cost is known in advance. **The load is judged on the client**: the stated number has to be outstanding for the whole window, which the replay controls. The engine's own running and waiting counts, which leave out a request on its way through the network and Modal's proxy, are recorded beside it, as are the bytes sent a second. Where the engine held less than 90 % of the stated number on average, the figure is marked "the link or the client set the pace" and gives no verdict on the engine; C252 says what stops then. At 1 outstanding the round trip is a large share of each request, so the rate is not used there and the mark does not apply: the figure is the engine's own decoding time for each output token, from its metrics. Otherwise the figures are regions, output tokens and pages per second (regions per second over the mean regions of a page) and latency. Informal, on 45 of C122's OmniDocBench pages with GLM-OCR's geometry: 13 regions, 2,130 image tokens and 0.8 MB of PNG a page, with a median crop of 31 tokens; at 2 pages a second that is about 17 Mbit/s. | 11.6–11.12 |
| C243 | **One thing changed, and when a difference is believed.** Each setting is measured in two separate engine starts, in the order A B A B, or A B A C B C for three. A difference is reported as real only if both values of one setting lie on the same side of both values of the other, the means differ by at least 5 %, and the difference is more than twice the larger spread between two starts of one setting. Otherwise the write-up says "no measurable difference". Two starts are too few for a statistical test: this is a threshold, not a significance level, and the write-up says so. **Stopping in time**: the spread of A is known after the third launch, and if it is over 10 % the experiment stops there, with a quarter of a two-way experiment and half of a three-way one unspent. **Two exceptions**, where only the client changes and so one engine start serves all: 11.9 and the replay of 11.11. They compare passes within that start, and their write-ups say that the spread between starts is not in them. | 11.8–11.12 |
| C244 | **Engine variants are a closed table, and each start is a launch of its own.** A variant names the shipped specification it starts from and the flags it changes; a test fails on any other. Every start of a variant is one launch through the launcher and the guard, as an app with one function, with its session limit fitted to it: 20 minutes for one measurement, 25 for two. The guard counts a launch at limit × price ($0.37 and $0.47), so six launches of 20 minutes count $2.24, not six full sessions. One app holding every variant is not used: the guard would add up all its functions. The owner approves an experiment's launches together. Variants may take 128 requests at once where the shipped container takes 64 (C56); C54's hardware and limits hold for all. | 11.6 |
| C245 | **A faster setting must read the same.** Every answer of a replay is kept in the run directory. For each pair the write-up gives the share of regions with identical text, beside the same share between the two starts of A, which is the engine's own noise. If a setting's share is more than one percentage point below that, it needs a scored OmniDocBench run before it may become a default. *Before 10.14* there is no such run: a setting of 11.8 or 11.9 that reads differently is not taken (C197), and stays a finding. *After 10.14* it is a run on milestone 10's runner, $1.42 planned, and one is in the costs. | 11.8–11.12 |
| C246 | **Experiment files and write-ups.** An experiment writes one JSON file, `results/experiments/<experiment>/<date>-<id>.json`, under a schema of its own: the claim and its source, the settings with every flag, the order of starts, each measurement, pins, hardware, commands, cost, and the verdict by C243. The chart generator does not read that directory, so no experiment can become a point. The write-up, `docs/experiments/<experiment>.md`, is one page: the claim, what was changed, the figures from the file, what we do as a result, and what it does not show. An experiment that failed or showed nothing is written up in the same form. Files and pages are shown to the owner privately before any push (owner question 7 of milestone 5). | 11.6–11.14 |
| C247 | **Batching** (P3). A: the engine's defaults, which vLLM 0.36.0's source sets for a card with 24 GB to 2,048 batched tokens and 256 sequences. B: the reference's 262,144 and 512. C, for GLM-OCR: 16,384 and 256, because vLLM's tuning guide recommends more than 8,192 for throughput with small models on large GPUs. 64 in flight. **Expected** (inferred): little difference between A and C, because the crops are small; no gain from B, and perhaps no start at all, since vLLM also sizes its image-encoder budget and cache from this number. The reference's 512 sequences can never fill: its client sends at most 128 (P1). | 11.8 |
| C248 | **Multi-token prediction.** A: off, as shipped (C59). B: on, with one speculative token, as vLLM's GLM-OCR recipe has it. Measured with 1 and with 64 in flight. What is known: the GLM-OCR report claims about 50 % more throughput without naming hardware or engine; users measured 1.53 times faster with CUDA graphs off but 0.62 times, that is slower, with them on, which is vLLM's default (A100, vLLM 0.17.1); vLLM's Qwen 3.5 recipe says it lowers latency at the cost of throughput under load; a later paper measured GLM-OCR slower with it (0.472 against 0.571 pages a second, on different engines). vLLM 0.29.0 could not start GLM-OCR with it; the two fixes are in 0.36.0's source, but nobody here has run it. **Expected**: faster at 1 in flight, equal or slower at 64. N-gram and suffix methods, which need no draft model either, look for repeats of earlier text, which a short crop's prompt does not have, so they are not planned. | 11.10 |
| C249 | **Concurrency.** One engine start with 8, 32, 64 and 128 regions outstanding, up and then down again. It shows what our default of 32 (C24) leaves unused. In the same start, our whole **pipeline** parses olmOCR-bench's PDFs one document at a time, twice. That is the only fair neighbour of the reference's "1.86 pages/second": the GLM-OCR report measured that for whole pipelines, layout detection included, on PDFs at "single replica, single concurrency", so one document at a time with its regions read side by side, not one region at a time. Its hardware is not named, so the two are set side by side with their conditions and no verdict. **Expected**: the replay's rate flattens somewhere between 32 and 128. | 11.9 |
| C250 | **Image budget and context length** (P5). *Image budget*: crops prepared at half the pixels (sides × 0.71, by the setting of 11.6b), against the profile's own size; fewer image tokens should be faster, at a cost in accuracy that only a scored run can show. *Context length*: the reference's 16,384 for Qwen 3.5 4B against our 20,480 (C59). By arithmetic on the image sizes, 153 of OmniDocBench's 1,651 pages, sent whole, leave less than the 8,192-token answer under 16,384, and none does with GLM-OCR; vLLM then lowers the answer's limit quietly. So 20 of those 153 pages are sent whole under both, and the cut-off answers counted. The reference's claim that a shorter context "frees gigabytes" is read from the engine's start-up log, which states the size of the KV cache. **Expected**: the same cache size, and few pages actually cut off. | 11.8, 11.11 |
| C251 | **Caches and the memory share.** A: as shipped. B: prefix cache and image cache on, as in the reference. C: `--gpu-memory-utilization` left unset, as vLLM recommends since 0.34, where a value below 1.0 takes memory from the KV cache; C59 set 0.90 when that was newer. **Expected**: no difference in either. One token takes 64 KiB of KV cache in GLM-OCR (its configuration: 16 layers, 8 key-value heads of 128, two bytes), so 64 small crops need a small part of the card. It is the second to be cut, after Qwen's half of 11.10. | 11.12 |
| C252 | **Spending.** Every GPU run goes through the launcher and the guard (C52, C53) with `SLM_OCR_MODAL_BUDGET=30`, one container, each session approved by the owner on its day. An experiment ends early if a setting's engine does not start in two tries, which is then its result; if the spread of A passes 10 % at the third launch (C243); if the first launch is marked as paced by the link or the client (C242), since the launches after it would be too, and in 11.9 no higher level is measured after a marked one; or if the next measurement would not finish inside its limit. The guard watches the month. The cap on the milestone is kept by hand: each task adds its metered cost to a running total in this file, and a launch whose ceiling would take the total past $30 is not asked for. | 11.8–11.13 |

### The techniques, and closing

| ID | Choice | Used by |
|---|---|---|
| C253 | **The rule for choosing techniques** (D21). From milestone 10's errors of our pipeline, each class of error (by element type and page attribute) gets a *reach*: the points the overall score would gain if that class were read perfectly, computed by putting the ground truth in its place and scoring again, on the CPU. A technique qualifies if it needs no training; its reach is at least 1.0 point on one benchmark (the margin of C121), or it saves at least 10 % of engine cost; by estimate it adds no more than a quarter to engine cost; its licences pass [ADR 0005](../docs/adr/0005-licence-and-terms-constraints.md); and it fits two pull requests. Those that qualify are ranked by reach per added cost, and **at most two** are taken. Pages are split in two by a fixed seed: the choice and any tuning use one half, and the reported effect is that on the other half, with the full score beside it. If none qualifies, the write-up says so, and that is a valid end. | 11.13 |
| C254 | **Closing.** The release is the next minor version in the order milestones close, titled with the milestone's name. The milestone closes after milestone 10. | 11.14 |

## The digital-page path: what was tried

This is the write-up of an experiment that did not help. Everything in it is *informal*: rough scripts on one machine, no engine, no score. It is enough to decide not to build, and not to claim anything about other tools.

**The claim.** Text that a file holds needs no recogniser, which saves cost and avoids errors (V4).

**What was tried.** Layout detection as today; then each region of running text is read from the file only if every check passes, and sent to the recogniser otherwise. The checks: no table, formula or figure; with the page's text switched off (`FPDFPageObj_SetIsActive`), the region is blank; as shown, it matches a rendering of the text alone; that rendering does not change when every letter is painted black; every character has ink of its own, to its full size; **every mark belongs to a character that was read**; no `/ActualText`; no overlaps, one size and one baseline a line; only Latin letters with a known mapping; and each letter's shape fits the letter claimed.

**Three rounds, three new kinds of failure.**

| Round | Let through until then | Example |
|---|---|---|
| 1 | Text that something covers | A line under a black box, returned in full |
| 2 | Text that is invisible or replaced | An invisible "not"; a page that shows "Pay 10 to Alice" and stores "Pay 9000 to X" |
| 3 | Shown text that the file leaves out | A page that shows "Do not pay" and "-500", read as "Do pay" and "500" |

With the checks as they now stand, all 30 documents made to mislead, or to lose their meaning as 10⁶ does, are refused. What stays open are false letters: in the shape check 3 of 3,258 false digits passed, and O and 0 cannot be told apart. The first two rounds each looked complete until the next.

**What is left to read.** On 48 digital pages of olmOCR-bench (12 from each of four categories, picked among those with a usable text layer):

| | Regions accepted, of 952 | Share of the characters |
|---|---|---|
| Running text with no formula, before any check | 729 | — |
| The checks of rounds 1 and 2, without letter shapes | 537 | 39 % |
| and with round 3's | 495 | 36 % |
| **and with letter shapes: everything on** | **352** | **21 %** |

- By category, with everything on: 4 % of the characters in `arxiv_math`, 18 % in `headers_footers`, 31 % in `multi_column`, 28 % in `tables`. No page was accepted whole.
- **How sure that is.** Drawing the 48 pages again at random puts the figure between 12 % and 30 %. So 21 % does not prove that the quarter asked for in an earlier draft is out of reach, and the letter check is crude: it refused 143 regions, most of them probably honest. A perfect one could bring the share to 36 % at most.
- **Time.** About 0.12 s a page for the renderings and checks and 0.07 s for the shapes, on top of layout detection's 0.45 s (medians and mean, Apple M6).

**What it could save.** About a fifth of what the engine reads on digital pages, or $0.12 of the $0.59 that 1,000 pages cost in engine time at the assumed 0.5 pages a second. It saves no engine start, since the worker and the Modal target both wait for the engine before a job. OmniDocBench's pages are images, so the chart could not show it.

**Why that decides it.** Copying hidden words into a result, or dropping a "not", is a harm that no saving of this size is worth, and a list of checks that grew in every round gives no ground to call it finished. A further test would refine the 21 %; it would not settle the safety.

**If it is taken up again**, the review of this file left the conditions: checks and thresholds are committed before new misleading documents are written by someone who has not seen them, and before the one count that decides; the share is counted over all non-blank characters of the pages that the page gate lets in; and one document that gets through means no.

**A smaller use that stays open** never puts the file's text into a result: where the recogniser's answer and the file's text differ, the region is marked as doubtful and read again. A wrong or hostile text layer could then cost a second reading, and nothing else. It is a candidate for 11.13, without a task.

## What it costs

Prices are Modal's of 2026-12-27 (<https://modal.com/pricing>), unchanged since the guard's table: L4 $0.000206 a second, CPU $0.0000131 a core-second, memory $0.00000222 a GiB-second. The engine's container (C54) costs $0.00029392 a second at its requests, which the planned figures use, and $0.00031168 at its limits, which the ceilings use: $1.683 for 90 minutes, $0.374 for 20 and $0.468 for 25.

**Assumed**, until milestones 4 and 5 measure them: an engine start takes 300 s with a filled compile cache, and 600 s for a scored run with its tail (milestone 5's figure); recognition runs at 0.5 pages a second (milestone 5's figure). A measurement takes 360 s by design (C242), and ending a launch 60 s.

An "after" is run the way its "before" was. 10.14 runs our pipeline wholly on Modal, in milestone 10's envelope, at $0.00036408 a second planned and $0.00038184 at the limits ($2.06 for 90 minutes), so runs that are compared with it cost that; they are marked *envelope*. 5.11's olmOCR-bench run has its client on the owner's computer, so its "after" costs the engine alone.

| Task | Working | Seconds | Planned | Launches and limits | Ceiling |
|---|---|---|---|---|---|
| 11.8, GLM-OCR | 3 settings × 2 starts × (300 + 360 + 60) | 4,320 | $1.27 | 6 of 20 min | $2.24 |
| 11.8, Qwen | 2 settings × 2 starts × 720; context check 300 in one of them, and 660 with a start of its own | 3,840 | $1.13 | 5 of 20 min | $1.87 |
| 11.9 | 300 start; 4 levels and the pipeline, × 2 × 360; 60 | 3,960 | $1.16 | 1 of 90 min | $1.68 |
| 11.10, GLM-OCR | 2 settings × 2 starts × (300 + 2 × 360 + 60) | 4,320 | $1.27 | 4 of 25 min | $1.87 |
| 11.10, Qwen | the same | 4,320 | $1.27 | 4 of 25 min | $1.87 |
| 11.11 | replay 300 + 4 × 360 + 60 = 1,800; scored run, envelope, 1,651 ÷ 0.5 + 600 = 3,902 | 5,702 | $1.95 | 1 of 40 min, 2 of 90 | $4.87 |
| 11.12 | 3 settings × 2 starts × 720 | 4,320 | $1.27 | 6 of 20 min | $2.24 |
| A scored run for a changed default (C245) | envelope, once | 3,902 | $1.42 | 2 of 90 min | $4.12 |
| **Named here** | | 34,684 | **$10.74** | 31 | **$20.78** |
| Techniques, each | OmniDocBench, envelope, 3,902; olmOCR-bench 1,403 ÷ 0.5 + 600 = 3,406; throughput before and after in one start, envelope, 600 + 2 × 600 = 1,800 | 9,108 | $3.08 | 5 of 90 min | $9.55 |
| **With two techniques** | | 52,900 | **$16.90** | 41 | **$39.88** |

Totals are of the exact amounts, so a column may differ from its sum by a cent or two. Not in the totals, and at milestone 10's figures: $1.51 to time our own point again if 11.10 or 11.12 changes a default, and $0.66 for its row with the old settings if 11.8 or 11.9 does.

**What the cap means.** In the order of question 3, the ceiling goes from $39.88 to $38.01 without Qwen in 11.10, to $35.77 without 11.12 as well, and to $26.22 without the second technique. Only the last brings it under $30. At the planned figures nothing has to be cut.

**By month.** Milestone 10's breakdown (#236) holds the month table for both milestones, and this file follows its order. What this milestone puts into it:

| Month | From this milestone | Planned | Beside |
|---|---|---|---|
| January | Nothing on a GPU | — | Milestones 4 and 5 |
| February | First 11.8 and 11.9, then 10.12 and 10.14 | $3.56 | Milestone 10's 10.12 and 10.14, and what January left |
| March | Nothing | — | 10.13 and 10.16 |
| April | 11.10, 11.12, the scored run if one changes a default, 11.11, two techniques | $13.33 | 10.15 and overruns |

April's figure leaves room under the guard's $25 for milestone 10's 10.15 as planned; if sessions run long, the techniques move to May. When a month is short, milestone 10's OmniDocBench runs come first, then 11.8 and 11.9.

---

## 11.0 Write the milestone 11 task breakdown

**Do**
- This file, after the research it records.
- Once the owner has agreed it, open one issue per task under milestone 11, each with its acceptance criteria and, for a task that spends, its expected cost.
- If question 1 is answered as recommended: reword D9 to say that page triage stays a step and that digital pages are not read from the file, with the reason, and set row V4 to the same. The scope line of milestone 11 in `plans/02-milestones.md` follows, in the pull request that amends that file.

**Accept when**
- The owner has agreed this file, C231, C242–C254 and the answers to the questions.
- Every scope item, the exit evidence and P3 and P5 are covered, as "Coverage" shows.
- The schedule agrees with milestone 10's breakdown.

## 11.1 Keep each page's result in the run directory

Spends nothing. Needs nothing, and does not depend on question 1. Milestone 10's error breakdown needs it: without a page's parsed result, an error cannot be put down to layout, recognition or assembly (C209). **Best merged before 5.11's paid run starts**, whose olmOCR-bench run of our pipeline with GLM-OCR is not made again; at the latest before 10.14.

**Do**
- `pages` writes each terminal page's result (`result.v1` JSON) into the run directory beside its Markdown prediction, with its checksum in the page's record. It holds the dataset's text, so it stays outside the repository, as predictions do (C127).
- `docs/benchmarks.md`: what a run directory holds.

**Accept when**
- A run against the simulator on both fixtures leaves, for every page with a result, a file that validates against `result.v1` and whose `markdown` is byte for byte the page's prediction; a page whose parse failed has none.
- A run directory made before this change still resumes and scores.
- Nothing under `results/` gains any text, shown by the existing tests.

## 11.6 Replaying crops, engine variants and the experiment file

Spends nothing. Needs nothing. Merge before February's first launch. It changes nothing in `core/`.

**Do**
- `replay` (C242): prepare the crops of a page set once, with a manifest of their hashes; keep a stated number outstanding; record the engine's metrics and the bytes sent; keep every answer in the run directory. For 11.9, the same runner drives the whole pipeline one document at a time.
- `experiments` (C243, C245, C246): the plan of an experiment (settings, order, loads), its file and schema, the verdict, and the share of identical answers.
- The variants of C247, C248, C250 and C251 in the closed table of C244, and a command that launches one start of one variant through the launcher, with its own limit, and takes the measurements while it serves.
- A dry run that prints the order, the seconds, the planned cost, and each launch's ceiling **as the guard computes it from the app it would build**.
- `docs/experiments/`: an index page and the outline of a write-up. The index points to "The digital-page path: what was tried" here as the first experiment that did not help.

**Accept when**
- Against the simulator with a set delay, the rate and latencies equal those worked out by hand from the same run's records. With a delay added on the way to the engine, the stated load still holds on the client, and the figure is marked as C242 says.
- The verdict function gives each of its answers on made-up numbers, and says stop after the third launch when the spread of A is over 10 %.
- A test compares each variant's command line with the shipped one and finds only the flags the table names; the shipped specifications' tests are untouched and pass.
- With a stand-in for Modal, an A B A B plan makes four sessions in the ledger, each with its own limit and end, and their ceilings add up to the dry run's figure and to "What it costs".
- An experiment file from the simulator cannot be committed under `results/experiments/`, in a test; the chart generator gives the same output with and without experiment files.

## 11.6b A crop-scale setting

Spends nothing. After 5.11 and **before 10.14**, whose run is the "before" of 11.11. Needs 10.3 for its last criterion.

**Do**
- One setting of the pipeline, `recognition.crop_scale`, a factor on the sides of every crop before the profile's geometry is applied, 1 by default. For library callers and the harness only, as `max_document_bytes` is: no flag and no variable.

**Accept when**
- At 1, every prepared payload is byte for byte today's; at 0.71, a crop has about half the pixels, and never fewer than the profile's minimum.
- It is in the recorded configuration and in the configuration hash, so runs at two scales cannot mix.
- Milestone 10's runner (10.3) can set it for a run and pass it to the pipeline in its client container, in a test in its local mode, and that is merged before 10.14, so that 11.11's two runs come from one commit.
- The replay prepares its crops with it, and `just check` passes.

## 11.8 The reference's batching limits

Spends GPU: planned $2.40 (GLM-OCR $1.27, Qwen 3.5 4B $1.13); ceiling eleven launches of 20 minutes, $4.11. Needs 11.6, 4.5, 4.6 and 10.8's speed-test pages. In February, before 10.14 (question 2).

- **Claim.** `--max-num-batched-tokens 262144 --max-num-seqs 512` keeps the GPU full: the reference's README says each crop is about 6,000 tokens, so 42 images prefill at once. It is unbenchmarked, on an A100 with Qwen 3.5 4B (P3).
- **Hypothesis, before and after.** C247. Before: the reference's values. After: vLLM's defaults, and 16,384 for GLM-OCR.
- **Metric.** Pages and output tokens per second at 64 in flight, latency, the KV cache's size and pre-emptions from the engine.
- **Also, with Qwen.** The context length of C250: 20 whole pages under 16,384 and under 20,480 (P5).
- **Ends early** if the reference's values do not start in two tries: that is then the result, and the remaining settings are measured without it.

**Do**
- Dry run, approval, then the launches of each recogniser in the order of C243; write it up.

**Accept when**
- Each setting has two starts, or its failure to start is recorded with the engine's message.
- The write-up answers P3 in one sentence, says how many of the 20 pages were cut off under each context length, and gives the KV cache's size under both (P5).
- If a setting beats the default by C243, and its answers are the same by C245, a pull request changes the shipped specification before 10.14 runs. Row V27 is updated either way.
- The owner approved the files before the push; costs and the empty app list are in the pull request.

## 11.9 Concurrency

Spends GPU: planned $1.16; ceiling one session, $1.68. Needs 11.6, 4.5 and 10.8's speed-test pages. In February, before 10.14 (question 2).

- **Claim.** A client setting of 512 workers "matches" the engine (P1), and "1.86 pages/second", in the reference's README. The second is GLM-OCR's own figure for whole pipelines at one document at a time (C249).
- **Hypothesis, before and after.** Before: our default, 32 regions outstanding. After: 8, 64 and 128.
- **Metric.** Pages per second and engine cost per 1,000 pages at each level, with the latency at the 50th and 99th percentiles. For the whole pipeline at one document at a time, pages per second.
- **Ends early**: if, on the way up, 64 is less than 5 % faster than 32, then 128 is skipped in both directions.

**Do**
- One engine start, the levels up and then down, the pipeline once in each direction; write it up with the curve.

**Accept when**
- Every level has two measurements at its stated load, and each says whether the link or the client set the pace (C242).
- The write-up says whether 32 stays the default (C24). If not, the default changes before 10.14 runs, provided the answers are the same by C245.
- 1.86 stands only beside our pipeline's figure at one document at a time, each with its conditions, and the write-up says that the hardware behind 1.86 is not known.
- The owner approved the files before the push; costs and the empty app list are in the pull request.

## 11.10 Multi-token prediction

Spends GPU: planned $2.54 (each recogniser $1.27); ceiling eight launches of 25 minutes, $3.74. Needs 11.6 and 10.14. In April, after 10.16; Qwen's half is the first thing cut.

- **Claim.** "~50% throughput increase" from multi-token prediction, in the reference's README; it is GLM-OCR's figure, and the reference never turns it on.
- **Hypothesis, before and after.** C248. Before: off. After: one speculative token.
- **Metric.** At 1 in flight, the engine's decoding time for each output token (C242); at 64, output tokens and pages per second and latency; at both, the engine's counts of drafted and accepted tokens.
- **Ends early** if the engine does not start with it in two tries, or if the first pair is more than 20 % slower at both loads. Qwen is run only if GLM-OCR gains at either load, or money is left at the end.

**Do**
- Run GLM-OCR; decide on Qwen by the rule above; write it up. SGLang, whose GLM-OCR page recommends three steps and four draft tokens, is not run: it is an option below.

**Accept when**
- Both loads have two starts for each setting, with the acceptance rate, or the failure to start is recorded.
- The write-up gives the effect at each load, sets it beside the published figures with their conditions, and says what was not run and why. If the default changes, C245's scored run is made and our point is timed again, for the page of 10.20.
- The owner approved the files before the push; costs and the empty app list are in the pull request.

## 11.11 The image budget

Spends GPU: planned $1.95; ceiling $4.87. Needs 11.6 and 11.6b, and 10.14's scored OmniDocBench run of our pipeline with GLM-OCR, which is its "before". In April.

- **Claim.** The reference sizes its engine for about 6,000 tokens a crop, from a setting its SDK never reads (section 4 of the reference analysis). Ours are far smaller (C242); the open question is whether they can be smaller still.
- **Hypothesis, before and after.** C250. Before: `crop_scale` 1. After: 0.71, half the pixels.
- **Metric.** Pages per second by replay, both sizes twice in one engine start; OmniDocBench overall, and by element type.
- **Ends early** if the replay, which runs first and costs $0.53, gains less than 5 %: the scored run is then not made.

**Do**
- Replay both sizes. If it is worth it, score the smaller one from the commit of 10.14's run and on the same runner (10.3), with the setting as the only difference; write it up.

**Accept when**
- The two scored runs' recorded configurations differ in `crop_scale` alone.
- The write-up gives speed and accuracy together, and says which regions lose most.
- A smaller size becomes a default only if the overall score falls by no more than 0.5 and engine cost by at least 10 %, in a pull request of its own.
- The owner approved the files before the push; costs and the empty app list are in the pull request.

## 11.12 Caches and the memory share

Spends GPU: planned $1.27; ceiling six launches of 20 minutes, $2.24. Needs 11.6 and 10.14. In April, after 10.16; second in the order of cuts.

- **Claim.** The reference leaves the prefix and image caches on, and gives the engine 0.90 of the memory, as we do.
- **Hypothesis, before and after.** C251. Before: as shipped. After: the caches on; then the memory share unset.
- **Metric.** Pages per second at 64 in flight; the caches' hit rates and the KV cache's size from the engine.
- **Ends early** for a setting whose first start is within 2 % of A's: it is not repeated, and the write-up says that it was seen once.

**Do**
- The order of C243 for three settings, with no crop sent twice in a launch, or the caches would have something to find; write it up as one page with two answers.

**Accept when**
- The write-up says whether C59's three settings stay, and row V27 matches. If one changes, C245's scored run is made and our point is timed again.
- The owner approved the files before the push; costs and the empty app list are in the pull request.

## 11.13 Choose the training-free techniques

Spends nothing itself. In April: **it cannot start before milestone 10's error breakdown exists** (10.10, 10.14). What it chooses may spend at most two times $3.08 planned, $19.10 at the ceiling. Its throughput is measured before and after in one engine start.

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
| Use a PDF's own text to find doubtful answers, never to replace them | The smaller use named in "The digital-page path: what was tried"; no measured gain | Wrong text on digital pages in olmOCR-bench's failed tests |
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

For the owner to take or leave (question 4). None is needed for the exit evidence.

| Option | Why it might be worth it | Cost | Recommendation |
|---|---|---|---|
| FP8 weights, made by vLLM when it loads the model (`--quantization fp8_per_tensor`) | No download and no new licence; vLLM says FP8 brings up to 1.6 times the throughput and runs natively on this GPU's generation. A 0.9B model may gain less | Replay of two starts, 1,440 s, $0.42, and a scored run, $1.42 | Take it if money is left |
| Multi-token prediction on SGLang | Its GLM-OCR page turns it on, with settings of its own | $1.27 | Only if vLLM's gains |
| GPU snapshots for cold starts | Could shorten the slowest part of a first request | A deployed session and its approval (D17); not estimated | Leave out while it is alpha |
| An A100 beside the L4 | The reference's GPU, for a like-for-like P3 | $0.000747 a second for the GPU alone (80 GB), 3.6 times the L4's | No |

## Coverage

| From `plans/02-milestones.md`, section 11 | Where |
|---|---|
| The digital-page path | Tried while planning, written up here, and not built, if question 1 is agreed (C231) |
| Serving experiments from the reference's claims: speculative decoding | 11.10 |
| Token budgets | 11.8 (batched tokens, context length), 11.11 (image tokens) |
| Concurrency | 11.9 |
| Each with a before and an after | C243, and each task's "Before and after" |
| Training-free techniques chosen from milestone 10's error breakdown | 11.13, and the tasks it adds |
| Exit evidence: one write-up per experiment, including those that did not help | "The digital-page path: what was tried"; C246, 11.8–11.12, 11.14 |
| P3: batching limits unbenchmarked | 11.8 |
| P5: a full page plus its answer can pass the context length | Avoided by C59 and checked on an engine by 4.6; its before and after is in 11.8 |
| D9 and V4; D21; V27 | 11.0, after question 1; 11.13; 11.8 and 11.12 |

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

- **What is on such pages**: layout detection on 48 that pass (12 each from the first four rows, chosen by seed) gave 952 regions: 729 text without an inline formula, 106 text with one, 80 formulas, 20 tables and 17 figures.
- **What PDFium gives for text that misleads**, on small PDFs written by hand. Text under a black box, a white word and an invisible one come back in full, with no flag. An `/ActualText` comes back in place of the letters shown. Letters mapped to a space vanish, with no flag. 10⁶ comes back as `106`. A hyphen at a line's end comes back as the control character U+0002.
- **The checks and their counts** are in "The digital-page path: what was tried". The letter check looked at each character of a font once and compared it with ten standard fonts that PDFium carries. The 12 % to 30 % is a bootstrap over pages within each category (4,000 draws).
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
| The claim of 50 % | About 50 % more throughput, and 1.86 pages a second at "single replica, single concurrency"; for PDFs through whole pipelines; neither hardware nor engine is named | GLM-OCR report, [arXiv 2603.10910](https://arxiv.org/abs/2603.10910), sections 1 and 4.1 |
| Slower with CUDA graphs | 1.53 times on the eager path, 0.62 times on the default one; two images, A100 | [GLM-OCR #218](https://github.com/zai-org/GLM-OCR/issues/218), vLLM [#37551](https://github.com/vllm-project/vllm/issues/37551) (closed as stale, not as fixed) |
| Failed to start | Two defects in 0.29.0, both reported fixed on `main`; the changed code is in 0.36.0 | vLLM [#57631](https://github.com/vllm-project/vllm/issues/57631), [`glm_ocr_mtp.py`](https://github.com/vllm-project/vllm/blob/v0.36.0/vllm/model_executor/models/glm_ocr_mtp.py) |
| Independent figures | GLM-OCR scores 95.48 with and without it, at 0.472 and 0.571 pages a second; an H100, one page in flight, vLLM for the first and SGLang for the second | [arXiv 2609.26638](https://arxiv.org/abs/2609.26638), Table 1 |
| SGLang | GLM-OCR with EAGLE, three steps, four draft tokens; its hardware list does not name the L4 | SGLang, [GLM-OCR page](https://github.com/sgl-project/sglang/blob/v1.0.1/docs/cookbook/autoregressive/GLM/GLM-OCR.mdx) and its [command generator](https://github.com/sgl-project/sglang/blob/v1.0.1/docs/src/snippets/autoregressive/glm-ocr-deployment.jsx) |
| FP8 | Native on Ada, up to 1.6 times the throughput; can be made at load time | vLLM, [FP8](https://github.com/vllm-project/vllm/blob/v0.36.0/docs/features/quantization/llm_compressor/fp8.md), [online quantisation](https://github.com/vllm-project/vllm/blob/v0.36.0/docs/features/quantization/online.md) |
| Snapshots | GPU snapshots are alpha; snapshots are made "only for deployed Apps" | Modal, [memory snapshots](https://modal.com/docs/guide/memory-snapshots) |
| Reading digital pages, elsewhere | Marker scores a page's text for garbling, looks for doubled layers and repairs single blocks; pdf-inspector flags pages and fonts for recognition | Marker, [`line.py`](https://github.com/datalab-to/marker/blob/master/marker/builders/line.py) (Apache-2.0); [pdf-inspector](https://github.com/firecrawl/pdf-inspector) (MIT). Read for ideas; nothing is copied |
| What PDFium offers | Per character: Unicode, box, origin, angle, no-map flag, generated flag, hyphen flag, and its text object with its render mode and marks. Any page object can be switched off for a rendering | The names in `pypdfium2.raw` of the pinned pypdfium2 |

### Not established

- **Speeds on an L4.** Every pages-per-second figure in the costs is assumed. 5.10 and 5.11 replace them, and each task's dry run is made again with the measured ones.
- **How long an engine start takes.** 300 s is assumed. Milestone 4's cold-start files will say; a launch of 20 minutes holds one measurement with a start of up to 780 s.
- **Whether multi-token prediction works for GLM-OCR on vLLM 0.36.0**, with CUDA graphs, on an L4. It was read in the source and not run.
- **Why it was slower with CUDA graphs.** The issue was closed without an answer.
- **How much of the text on ordinary digital documents could be read safely from the file.** The 48 pages are papers, and pages picked for being hard.
