# Milestone 15: Decisions — task breakdown

| | |
|---|---|
| Version | v1 — 2026-12-27 (draft: the choices and the questions below wait for the owner) |
| Goal | Find out by fair tests where a typed **decision**, made by a plain rule, by a small decision model or by both, makes the **pipeline** read better or do less needless work; then build those that proved themselves, and leave out the rest |
| Exit evidence | For every decision tried: how often each **decider** is right on data not used to set it up, how often it is confidently wrong, what it costs in time, and what was chosen, the plain rule included; an ablation table with every part and its interval; the winners in the pipeline, each in the parse report with who decided and how sure; with no decision switched on, requests and results byte-identical to before; the milestone's release tagged, as the next minor version in the order milestones close. If nothing beats the rules, the evidence for that closes the milestone |
| Real GPU | None. Everything is tried on a developer's machine with local models. A paid run comes only after that has worked, with the owner's agreement in that session, and is not planned here |

The owner agreed the idea on 2026-12-27; [issue #286](https://github.com/daharalabs/slm-ocr-pipeline/issues/286) states the aim. Agreed too: test first and build only the winners; decisions that need only the text already read come before those that need the picture; a hosted decision service may serve as a yardstick on public pages, and later as an add-on that is off by default. Closing a part with the evidence that it does not help is a valid result of every task here.

Decision IDs (D8, …) refer to [`plans/01-decisions.md`](01-decisions.md), and terms in **bold** are defined in [`GLOSSARY.md`](../GLOSSARY.md), which gains **decision**, **decider** and **cascade** with this file. The choices are C351 to C367, a block above those of any other breakdown, merged or open.

## Order of the tasks

```text
15.0 this breakdown
  |
  +-- 15.1 the ceiling: is there anything for a cascade to win? --+
  |                                                               |
  +-- 15.2 test bench -> 15.3 each decision, text first ----------+-> 15.5 cascade --+
                           |                                                         |
                           +-> 15.4 rules and models together -----------------------+-> 15.6 ablation
                                                                                           |
                                                                      the owner chooses <--+
                                                                           |
                                                                           +-> 15.7 build the winners -> 15.8 close
```

15.1 and 15.2 need no model engine and run beside each other. If 15.1 finds less than two points to win, 15.5 is closed with that evidence, and the other tasks go on without it.

| Task | Issue |
|---|---|
| 15.0 Write the milestone 15 task breakdown | #287 |
| 15.1 How much could a perfect choice between recognisers win? | #288 |
| 15.2 A test bench for typed decisions | #289 |
| 15.3 Each decision: models against a rule | #290 |
| 15.4 Rules and models together | #291 |
| 15.5 A cascade: read again only where the first reading is doubtful | #292 |
| 15.6 The ablation study | #293 |
| 15.7 Build in the decisions that proved themselves | #294 |
| 15.8 Close the milestone | #298 |

## The decisions to try

Each is tried against the plain rule that could do the same job. Sums, dates and counting are never asked of a model: code does them.

| Decision | Answers | The rule to beat | Labels | Serves |
|---|---|---|---|---|
| **First: from the text already read** | | | | |
| Title or running header | title, running header or footer | Place on the page, length, letter case, numbering | OmniDocBench's regions, labelled by its authors | headings lost as page furniture |
| Garbled text | sound, garbled, repeated, cut off | Repetition, length against the region's area, odd characters | Regions of our own output judged right or wrong; sound text damaged in known ways | #254 |
| Kind of table | figures with totals, other figures, list, form | Share of numeric cells, a row that says "total" | Two readers, from the picture | #251, #258 |
| Kind of document | statement; invoice or receipt; contract or legal text; paper; letter or form; other | Key words, share of tables | Two readers, from the picture | #258, #259 |
| A table that goes on from the page before | goes on, new table | Same number of columns, last on one page and first on the next, no caption between | Real tables split at a known row, with and without the header repeated; pairs of different tables with the same number of columns | #252 |
| Script and language, after reading | the script; the language within a script | Unicode ranges; common words | OmniDocBench's languages, and what two readers give for other scripts | #265 |
| Kind of page, only where counted shares leave it unclear | mostly text, mostly tables, mostly pictures, mixed | The shares themselves, counted from the boxes by code | Two readers, from the picture | #295 |
| **Second: from the picture** | | | | |
| Is this reading right | right, wrong | Repetition, length, odd characters | Regions of our own output judged right or wrong | #254, 15.5 |
| Print, handwriting, stamp, or photograph without text | one of these | The layout model's label | Two readers, from the picture | #248 |
| Script, before reading | the script | None on the picture; the script of the document's pages already read | As after reading | #265 |

**A limit to know from the start.** A decider that sees only the text cannot find a wrong word that is plausible, nor a wrong digit. That is what the decisions from the picture are for.

## Choices this breakdown assumes

| # | Choice | Reason |
|---|---|---|
| C351 | **The rule is the default and wins a draw.** A model takes a rule's place only if it is right more often on the test part by a paired 95 % interval that excludes zero (bootstrap over units, C353, 10,000 resamples), *and* C352 holds | A rule is faster, explains itself and needs no download |
| C352 | **Confidently wrong at most 2 %.** Of the answers given with more than 90 % probability on the test part, at most 2 % are wrong, out of at least 150 such answers from at least 100 units. This is the share observed: its exact upper 95 % limit, on one answer a unit, stands beside it. With fewer answers the claim is "not shown". A model that beats the rule but is seldom that sure can still go in where it acts only above a cut-off that C354 grants, with the rule below it (15.4) | The observed share alone lets a model pass by luck: one truly wrong 3 % of the time passes about one time in three. The limit beside it shows how much is known |
| C353 | **Three parts, fixed before any run.** The unit is the document, or the page where each page is a document of its own; it is the unit of the split, of every interval and of every draw. Units are dealt out **choose** (20 %), **calibrate** (30 %) and **test** (50 %), by a hash of the unit's name with a fixed seed, within each right answer so that a rare one is in every part. They are dealt once and kept beside the labels: a label put right or dropped later moves no unit to another part. Model, wording, order of the options and rule are chosen on the first part and then frozen; the cut-off is worked out on the second; **one** rule and **one** model are compared on the third, once. What the others would have done there is shown as exploratory and decides nothing | One comparison needs no correction for many. A cut-off worked out on the labels that chose the model would be too kind to it |
| C354 | **Cut-offs are chosen with a guarantee**, by Learn then Test, on the calibration part, for a decider already frozen: from a fixed list of five (0.60, 0.70, 0.80, 0.90, 0.95), those whose error among the answers above them is shown to be under the target, at a chance of failure of 10 %, by an exact binomial test corrected for the five, on one answer a unit drawn with a fixed seed. If none passes, the decider has no cut-off and never acts alone, and the report says whether the labels were too few or the errors too many. **The target is 5 %**, which takes at least 77 such units even without an error; 2 % takes 194 and is set only where the calibration part has 300 units or more. It is written down with each decision before its run | A cut-off picked by eye often breaks its promise on new data; a target that the labels are too few to show would never pass |
| C355 | **Three stress checks**, on the choosing part, before the others are opened: another wording of the question; the options in another order; the evidence taken away (an empty text, a white picture). A model stays in only if the first two each change at most 5 % of its answers, and if with nothing to go on at most 5 % of its answers stay above 90 % probability. What it answers when given another unit's evidence is reported and decides nothing, since a decider that reads that evidence rightly may well give the same answer. Where the engine puts the options in an order of its own, the order cannot change an answer in use: the check is then reported as "fixed by the engine" and neither passes nor fails. A model that takes no instructions has no other wording and is held to the checks that remain. Averaging over two orders of the options is allowed, and its time counted | A right answer that hangs on the order of the options is not a decision |
| C356 | **One interface**: a question, its options and the evidence go in; an answer, a probability for each option and the name of the decider come out. Deciders are plain rules and a local engine's `/v1/systemone`. A rule may give a score of its own as its probability, set on the first part and held to C354 like a model's; one that gives none is never unsure, and cannot come first in 15.4 | A rule that always says 100 % would never let a model help |
| C357 | **The bench lives in the measuring package**, `benchmarks/src/slm_ocr_bench/decisions/`, and nothing in `core/` imports it. When a winner is built (15.7) its rule and the interface move to `core/`, the bench imports them from there, and the test is repeated and must give the same answers. Label files stay outside the repository, as the datasets do; the repository holds their format, the code that builds them and a small set made by hand for the tests | Nothing enters the pipeline before it has won; what was measured is then what is built. Dataset pages and their text are never committed |
| C358 | **Labels we make come from the picture alone**, by two readers who see neither the other's answer nor any decider's. Where they differ, a third look decides; what stays unclear is left out and counted. Their agreement is reported (Cohen's kappa). Under 0.6 the question is worded again before any decider is asked | A decider cannot be judged more finely than its labels |
| C359 | **At least 600 labels from at least 400 units a decision, with at least 60 for each answer.** An answer rarer than that is merged or left out, and this is said. A decision with fewer is reported as "not tested" | It leaves about 300 for the test and 120 units for the calibration, and 30 of each answer in the test. That is the least: with 120 calibration units a decider wrong 1 % of the time is granted a cut-off in only about four samples of ten, with 300 in nearly all, so a decision that is to act alone aims for more |
| C360 | **Models tried:** Laya, Kev-4B, imajev-4b, Clef-Flash and MiniCPM-OCR Jev, as GGUF files at pinned revisions, checked by SHA-256. All state `apache-2.0` on their cards; the licence of a model that wins, and of the weights it was made from, is checked under [ADR 0005](../docs/adr/0005-licence-and-terms-constraints.md) before it is built in. Models under a non-commercial licence are not tried | A model that cannot ship wastes the test |
| C361 | **A hosted decision service** is a yardstick only: public benchmark pages whose terms allow it and pages of our own making, at most $1 in all, its terms on testing and publishing read first, each run agreed by the owner in that session. It never decides what is built | Documents do not leave the machine |
| C362 | **Time counts.** Every decision reports its time an item on a named machine. All decisions built in may together add at most a tenth to the time a page takes to read; the cascade has its own limit (C363) | A decision that costs more than it saves is no gain |
| C363 | **The cascade** goes on only if it beats the better of the two recognisers alone, on the official olmOCR-bench scorer, by an interval that excludes zero, at no more than 1.5 times the **first** recogniser's time a page. The first recogniser reads everything; doubtful regions go to a second, different one; what is still doubtful becomes a **finding** | The accuracy to beat is the best there is; the time to keep to is that of the reader it starts from |
| C364 | **The ceiling comes first** (15.1), for the pair of recognisers the cascade would use. Every page, and every test, is given to whichever of the two got it right. If the most generous count gains less than 2 points over the better one alone, no real choice can, and 15.5 is closed. The 2 points are before luck is taken off; if less than 2 are left once it is, closing is advised to the owner | It costs hours and no decision model; the cascade costs days |
| C365 | **Nothing changes until it is switched on.** Every decision built in that would change a request or a result, a rule as much as a model, is off until it is switched on; with none switched on, requests and results are byte-identical to before. Making one the default is a pull request of its own with the figures before and after. No model is ever needed | A measurement under way must not move |
| C366 | **Every decision that acts is in the parse report**: what was asked, the answer, who decided, how sure. The result's `confidence` is left as it is: D10 keeps it for what the recogniser gives | A client could not tell whose number it reads
| C367 | **Benchmark pages used here are listed.** Pages on which anything was chosen or calibrated are kept by name, and a benchmark score published later is given with and without them. Limits that ship are confirmed on pages of our own or under a permissive licence, not on a research-only dataset alone | A score on pages one has set oneself up on says too little |

A hosted service as an add-on for users would need a decision record of its own, "Pages leave the machine only when the user switches it on", with the next free number when it is written: off by default, the user's own key, a warning each time. It is named here and not written; it comes last, if at all, and only after the owner has asked for it.

### Questions for the owner

1. **The limits that make the bars testable.** Agreed with the idea: a model must beat the rule on unseen data by an interval that excludes zero, at most 2 % confidently wrong, the cascade within 1.5 times the first recogniser's time, a ceiling of 2 points. New here: 150 confident answers from 100 units (C352), the three parts (C353), a target of 5 % for cut-offs (C354), the stress limits of 5 % (C355), 600 labels (C359), $1 for the hosted yardstick (C361), a tenth of the reading time (C362). *Recommended: as written.*
2. **Published figures.** The bench and its method are public; figures from this machine's compressed models guide the choice and are shown to the owner only. *Recommended: publish figures only from a later run with full models.*
3. **D21 and the order of milestones.** D21 chooses techniques that need no training after the baseline results, and [`plans/01-decisions.md`](01-decisions.md) leaves which ones open until after milestone 10. This milestone tries and builds some before that, on evidence of its own. *Recommended: reword D21 so that such a technique is chosen after results that show where errors are, from local trials or from the baseline; no training stays as it is. The row changes in this pull request once agreed.*
4. **A research-only dataset for choosing.** OmniDocBench is licensed for research, and the owner agreed to score on it. Here it also helps to choose deciders. *Recommended: yes for the trials, with C367: what ships is confirmed on pages of our own or permissively licensed ones.*

## 15.0 Write the milestone 15 task breakdown

**Do**
- This file, the three terms in `GLOSSARY.md`, and the lines of `plans/02-milestones.md`.

**Accept when**
- The owner has agreed the choices, and D21 is reworded or this plan's order changed (question 3).
- `just hooks` and `just docs-build` pass.

## 15.1 How much could a perfect choice between recognisers win?

**Do**
- From the unit-test outcomes of the two recognisers a cascade would use, on the same pages, the score if every page went to the one that reads it best; the same if every test were passed that any of them passes; and the same with the first recogniser's own outcome kept for tests that speak of the whole page (text that must be absent, the baseline tests). The last stands for a second reading of only the regions the first one got wrong, since the scorer's tests name no region.
- The gain that luck alone gives: the first recogniser against itself on slightly larger crops, on the same measure. It is reported beside every ceiling and used as C364 says.
- The gain when only a tenth, a fifth, three tenths or half of the pages may be read again.

**Accept when**
- The rules of counting were written down before the outcomes existed, their SHA-256 noted on the issue before the scores are read, and two scripts written apart from them agree within 0.01 points.
- If the most generous ceiling is less than 2 points above the better recogniser alone, 15.5 is closed with this evidence.

**Notes**
- No engine needed but for the check on luck. First, as it decides whether the cascade is worth trying.

## 15.2 A test bench for typed decisions

**Do**
- The interface of C356, with adapters for plain rules and for `/v1/systemone`.
- Label files read and checked: every item has an ID, its page, the question, the evidence, the options and the right answer. The split of C353.
- The figures, each with an interval: right answers, Brier score, expected calibration error in fixed bins and time an item, by bootstrap over units; the share confidently wrong, by the exact binomial, and how many answers and units it rests on; the paired difference between two deciders. The cut-offs of C354. The stress checks of C355.
- An item that a decider cannot answer, because it is too long for the model for example, counts as wrong and is reported; it is never dropped.
- One command that runs a decider over a label file and writes a JSON file with everything needed to repeat it: revisions, checksums, engine build, seed, the label file's checksum. Answers are kept as they come, so a stopped run goes on.

**Accept when**
- Made-up deciders with known answers and probabilities give the known figures; one that is confidently wrong is found, and one that follows the order of the options fails its stress check.
- Over many made-up samples, the choice of the best of several deciders included, the cut-offs keep their promise: the error passes the target in no more than the stated share of them.
- Each step reads its own part only: choosing cannot read the calibration or the test part, by a test.
- The same command gives the same figures again from the kept answers; new timings are excepted. The engine adapter is tested against a small local stand-in, its failures (no answer, probabilities missing or not summing to one) included.

**Notes**
- No engine needed. Python only, in the measuring package; NumPy, which the lock file already holds, becomes a direct dependency.

## 15.3 Each decision: models against a rule

**Do**
- For each decision above, in that order: the label set, the rule with its limits and the models one at a time on the choosing part, with the stress checks; the cut-off on the calibration part; one comparison on the test part.
- Which models `llama-server` can serve for typed questions, with pictures and without.

**Accept when**
- Each decision has a line: the rule, the model chosen, both on the test part, the difference with its interval, the share confidently wrong, the time, and the choice by C351 and C352.
- Models that fail are listed with why. A decision whose labels do not reach C358 or C359 is reported as not tested.
- The owner has seen the figures before any of them is published.

**Notes**
- One engine at a time on a developer's machine. Text decisions first, then the picture. The label sets are made while the engine is busy.

## 15.4 Rules and models together

**Do**
- The rule first and the model only where the rule is unsure; and the model first with the rule where it is unsure. The cut-offs of both by C354.
- Which order, and which of the two alone it must beat, chosen on the choosing part; the cut-offs on the calibration part. Right answers against time for each.

**Accept when**
- For each decision one order is chosen, or the simpler part alone; together they go in only if they beat the better of the two alone by C351, on fresh labels that 15.3 has not opened, from at least 150 units. Without those the simpler part goes in alone.

**Notes**
- Builds on 15.3.

## 15.5 A cascade: read again only where the first reading is doubtful

**Do**
- The first recogniser reads everything; doubtful regions go to a second, different one; what is still doubtful becomes a finding.
- The official olmOCR-bench scorer, beside each recogniser alone and beside a second reading of as many regions drawn at random (several draws), with the time a page.
- The pages are used for no choice before: no labels, no model or wording, no cut-off, not the choice of the two recognisers, not 15.1. Their names are fixed before the result of 15.1 is read.

**Accept when**
- It goes on only by C363. It must also beat the random choice by a paired interval that excludes zero: otherwise the second recogniser helps and the decision does not.

**Notes**
- Builds on 15.1 and 15.3; serves #254.

## 15.6 The ablation study

**Do**
- The full pipeline, on a branch, then the same with one part removed at a time: each decision, the second reading, the findings. On pages used for no choice, named before the run.
- The measure of each part, named before the run: the official scorer for what changes the text, the failure set (#250) for what it is meant to catch, wrong regions caught and false ones for findings, the time a page for all.

**Accept when**
- A table with every part and the paired interval of the difference its removal makes. A part is left out when that interval includes zero on its own measure; one that the pages are too few to judge is reported as such, and left out too until it can be.
- The owner has seen the results and chosen what is built. Published figures come from a run with full models.

**Notes**
- Builds on 15.4 and 15.5.

## 15.7 Build in the decisions that proved themselves

**Do**
- `slm_ocr.pipeline.decisions`: the interface of C356 and the rules that won, moved from the bench (C357), nothing switched on (C365).
- The decisions that won, each in a pull request of its own, at its place in the pipeline: after layout detection, before and after recognition, or in assembly.
- Deviations from the reference, if any, in `docs/deviations.md`; what a user can switch on, in `docs/pipeline.md`.

**Accept when**
- C365 holds, by a test on the golden documents.
- With every built-in decision on, the median time a page over a stated set of pages is at most 1.1 times that with none, on the named machine; a cascade is measured apart, against C363.
- The failure set (#250) is no worse, and better where the decision is meant to help.
- One real document goes through the whole path on a developer's machine, and its parse report shows each decision, who made it and how sure it was.

**Notes**
- Builds on 15.6. Serves #252, #254 and #265.

## 15.8 Close the milestone

**Do**
- What was tried and what came of it, the parts that did not help included, in `docs/`, as far as question 2 allows; `docs/deviations.md` and `docs/pipeline.md` up to date; where the evidence is kept.
- `plans/02-milestones.md`, the README's figures and this file's status; the release's notes as a draft for the owner.

**Accept when**
- Each line of the exit evidence above is there and linked.
- The release is tagged after the owner has approved the draft. This holds too if 15.7 had nothing to build; then the bench and the evidence are the release.

**Notes**
- Needs all the others, done or closed with their evidence.

## What this milestone waits for, and what waits for it

| From | What | Until then |
|---|---|---|
| #244 | The choice of the default recogniser and layout model | 15.1 to 15.4 do not need it. 15.5 names its first and second recogniser itself |
| #250 | The failure set | 15.7 needs it; the rest does not |
| #251 | `read_table`, a table's grid from HTML or Markdown | The rules for tables are written against the same shape of grid, and use it once merged |
| #252, #254, #265 | They wait for this milestone's answers | They are not started elsewhere |

## What it costs

No Modal spend. The local model files take about 16 GB on disk. The hosted yardstick, if it is used, has a cap of $1.
