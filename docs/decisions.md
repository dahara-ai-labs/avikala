# Testing typed decisions

A **decision** is a question about a piece of what was read, with a fixed set of answers: whether a line is a title or a running header, say. A **decider** answers it with one of the options. The bench compares two deciders on labels that neither was set up with: a plain rule, and a small decision model that `llama-server` serves on this machine. [Issue #286](https://github.com/daharalabs/slm-ocr-pipeline/issues/286) states why.

The bench is a measuring tool in [`benchmarks/src/slm_ocr_bench/decisions/`](https://github.com/daharalabs/slm-ocr-pipeline/tree/main/benchmarks/src/slm_ocr_bench/decisions). The pipeline does not import it, and nothing here changes how a document is parsed. Its constants (the parts, the cut-offs and the limits) are all in [`limits.py`](https://github.com/daharalabs/slm-ocr-pipeline/blob/main/benchmarks/src/slm_ocr_bench/decisions/limits.py).

Label files, question files, answers and outputs stay **outside the repository**: labels hold text of pages, and a run refuses a tree with uncommitted files.

## The question

A JSON file, written before the first run:

```json
{
  "name": "title-or-header",
  "options": [
    {"name": "title", "description": "A heading of the text that follows"},
    {"name": "running header", "description": "A line repeated at the top of every page"}
  ],
  "wordings": {
    "plain": "Is this line a title or a running header?",
    "other": "What kind of line is this?"
  },
  "target": 0.05
}
```

`description` may be left out, and is then sent as `null`. A wording of `null` is sent as no instructions, as some models want. `target` is the error that a cut-off must be shown to keep under: 0.05, or 0.02 where the calibration part has 300 units or more. No other target is accepted.

## The labels

JSON Lines, one item a line:

```json
{"id": "teapot-1", "group": "teapot-manual", "question": "title-or-header", "options": ["title", "running header"], "evidence": {"state": {"text": "Caring for your teapot", "from_the_top": 0.21}}, "answer": "title", "source": "made by hand"}
```

- `group` names the **unit**: the document, or the page where each page is a document of its own. It is the unit of the split, of every interval and of every draw.
- `evidence` has `state`, the text or the object of named fields a decider sees, and may have `pictures`, a list of PNG or JPEG files by their path from the label file's directory. A model such as MiniCPM-OCR Jev takes a text, two pictures, options named `"0"` and `"1"` without descriptions, and no instructions.
- `source` says where the right answer comes from.

Every line is checked before anything runs, and an error names the line. A small hand-made file of invented text is in [`benchmarks/tests/fixtures/decisions/`](https://github.com/daharalabs/slm-ocr-pipeline/tree/main/benchmarks/tests/fixtures/decisions).

## Rules

A rule is a Python function of the question and the evidence, named to the bench as `module:function`. It returns one of three things:

- the name of an option, and then it claims no probability;
- the name and a score of its own in 0 to 1, taken as the answer's probability;
- a probability for each option.

A rule that states no probability is left out of the figures that need one, and has no cut-off. The module must be importable: kept in the package, or in a directory on `PYTHONPATH`.

## The three parts

The units are dealt **choose** 20 %, **calibrate** 30 % and **test** 50 %. A unit is put in the stratum of the rarest right answer among its items (rarest over the whole file), and each stratum's units are dealt in the order of a hash of their names with a fixed seed, so that a rare answer is in every part. The split is made from names and right answers alone.

The units are dealt **once** and kept beside the labels. The first `choose` writes `<label file>.parts.json`, such as `labels.jsonl.parts.json`; a file that is already there, one made by hand too, is used as it is:

```json
{"ferry-guide": "test", "garden-notes": "choose", "recipe-book": "calibrate"}
```

A label put right or dropped later moves no unit. Units added to the labels later are dealt by the next `choose`: the units the file lacks, among themselves, by the same hash and strata, and appended; no unit the file has is moved. A single unit added alone is so dealt to calibrate, so add units in batches. The other steps refuse a unit without a part. The file's checksum is part of what is frozen, and every output gives the number of units in each part.

Each step reads its own part and no other.

| Step | Reads | Does | Writes |
|---|---|---|---|
| `choose` | choose | deals the units that are not dealt, runs the rule and the model, and the stress checks | figures of both |
| `freeze` | none | writes down the pair that was chosen | the frozen file |
| `calibrate` | calibrate | works out each decider's cut-off | the cut-offs, or why there is none |
| `test` | test | compares the two | figures, paired difference, verdict |

## What was read before

The record `opened.jsonl`, in the labels' directory, keeps the names of the units each `calibrate` and `test` read, with the frozen file. A later step of the same question that would read any of them again, under whatever label file name, opens nothing new:

- A second comparison on the test part is refused. So is a step by **another** frozen pair over units already read. A pair may work its own calibration out again, and a run that stopped partway goes on.
- `choose` refuses a choosing part that holds units a `calibrate` or `test` of the question has read.
- With `--again` the step runs. A pair chosen on read units is **exploratory** when tested. A comparison by another pair than the one that first read those units is **exploratory**: its verdict has no say on who takes the rule's place. Cut-offs that another pair calibrates after the first are **without a guarantee**, and every output and message that shows them says so.

The record cannot know of labels copied to another directory.

## Labels enough

A decision needs at least 600 labels from at least 400 units, with at least 60 for each answer. With fewer it is **not tested**: `calibrate` and `test` refuse before reading their part, unless `--trial` is given. A trial run says in its outputs that it is one, its verdict is "not tested", and what it reads counts as read.

## Running it

Start `llama-server` with a decision model on this machine; the bench accepts only a loopback address. Every step with an engine needs `--model-file`, and the file the engine serves (`model_path` at `/props`) must be among those given. The files' checksums are recorded, with the engine's build and a checksum of the settings it tells at `/props` (`modalities`, `default_generation_settings`, `total_slots`, `model_ftype`, `chat_template`). Say in `--engine-args` what it does not tell.

```
slm-ocr-bench decide choose    --question q.json --labels labels.jsonl --rule MODULE:FUNCTION \
    --engine-url http://127.0.0.1:8080 --model NAME --model-file model.gguf --out choose.json
slm-ocr-bench decide freeze    --question q.json --labels labels.jsonl --chosen choose.json --out frozen.json
slm-ocr-bench decide calibrate --question q.json --labels labels.jsonl --frozen frozen.json \
    --engine-url http://127.0.0.1:8080 --model-file model.gguf --out calibrate.json
slm-ocr-bench decide test      --question q.json --labels labels.jsonl --frozen frozen.json \
    --calibration calibrate.json --engine-url http://127.0.0.1:8080 --model-file model.gguf --out test.json
```

In this repository, put `uv run --locked` before each. Other options:

| Option | Steps | Meaning |
|---|---|---|
| `--model-revision REVISION` | `choose` | where the model's files were taken from, to record |
| `--model-file FILE` | with an engine, **required** | a file of the model, recorded by name and SHA-256; repeat it for more, such as a projector |
| `--engine-args=TEXT` | with an engine | what the engine was started with that `/props` does not tell, recorded |
| `--wording ID` | `choose` | the wording to use (default: the first) |
| `--other-wording ID` | `choose` | the wording of the stress check (default: another one) |
| `--order "a,b"` | `choose` | the order of the options; given twice, the two are averaged and both timed |
| `--answers FILE` | with an engine | where answers are kept (default: beside `--out`) |
| `--timeout SECONDS` | with an engine | the most to wait for one answer |
| `--despite-stress` | `freeze` | freeze a model that failed a stress check |
| `--again` | `choose`, `calibrate`, `test` | read units that were read before |
| `--trial` | `calibrate`, `test` | run on labels too few to test the decision |

Each output holds what it takes to run it again: the commit, the package and NumPy versions, the machine's hardware and system (never its name), the seed, the checksums of the question, the labels, the pictures, the parts file, the rule's file and the model's files, the engine's build and settings, the wording and the order. The outputs of `calibrate` and `test` carry the frozen pair whole.

Answers are written as they come. The same command run again goes on where it stopped, asks the engine no answered question twice, and gives the same figures from the answers kept. A rule is asked every time, as it is cheap and may have been changed.

An empty `--engine-args`, `--model` or `--model-revision` is an error.

A run is refused if the question, the labels, the pictures, the parts, the rule's file, the model's files, the engine's build or settings or `--engine-args` differ from what was frozen.

**An item the engine refuses**, with a 4xx or 5xx while it still answers `/props` (an input too long for it, say), is **no answer**. It counts as wrong and is never confident: in the Brier score and the calibration error it stands as a toss among the options. It is dropped from no figure but the time: a refusal comes back quickly and is no reading, so `seconds` covers the answered items and says how many. Each side's figures name the refused under `unanswered`. A refusal is written down with the other answers but not reused, as an engine also answers 500 when a request merely failed: the next run asks the item again. A step whose every item is refused stops.

Everything else that is not an answer stops the step: no connection or no answer in time, status 429 or 503, a redirect, a missing option, a probability outside 0 to 1 or a sum more than 0.01 off 1.

## The figures

Every interval but the binomial one is a 95 % percentile interval of a bootstrap over units, with 10,000 resamples and a fixed seed.

- **Share right**, also by option (as counts).
- **Difference**: the model's share right less the rule's, on the same items and the same resamples.
- **Brier score**: the squared differences summed over the options, averaged over the items. **Expected calibration error** in ten bins of equal width.
- **Confidently wrong**: of the answers more than 0.90 probable, the share that is wrong, with its exact upper 95 % limit on one answer a unit. The claim that at most 2 % are wrong is "not shown" under 150 such answers or 100 units.
- **Seconds an item**: the median and the 95th percentile, on the machine the output names.

## Cut-offs

A decider acts alone only above its cut-off. The error it keeps under is that of **one answer drawn from each unit**: each unit counts once, however many items it has. Where units differ much in size, the error over all answers above the cut-off can be far higher; `at_cut_off.share` in the output is that figure. It is chosen on the calibration part, for a pair already frozen, by Learn then Test: of the cut-offs 0.60, 0.70, 0.80, 0.90 and 0.95, those above which the error is shown to be under the question's target, by an exact binomial test at a failure chance of 10 %, corrected for the five, on one answer a unit drawn with a fixed seed. The lowest that passes is taken. If none passes there is no cut-off, and the output says whether the labels were too few or the errors too many. Even without an error, a target of 0.05 takes 77 units above the cut-off.

## Stress checks

Run on the choosing part, for the model. It stays in if none of them fails. Every share is of the items **answered**, with the unanswered counted beside it: for wording and order, the items answered in either run, where a refusal in one alone is a change; for the evidence, the answered requests. A check in which nothing was answered was not run, and does not let the model stay in.

- **Another wording** of the question changes at most 5 % of its answers. A model that takes no instructions (a wording of `null`) has no other wording and is held to the other checks. One that takes them and has a single wording cannot be checked, and does not stay in.
- **Another order** of the options, each moved on by one, changes at most 5 %. Where every item has the same probabilities (to 0.000001) in both orders, the check says **fixed by the engine** and neither passes nor fails: the engine or the model ignores the order sent. llama-server sorts the options by name for some models.
- **Empty evidence** (every text empty, every picture white): at most 5 % of answers stay more than 0.90 probable.

Reported, deciding nothing: **another unit's evidence**, from an item whose right answer is different, and how often the model still gives its former answer above 0.90.

## The verdict

A verdict is `compared`, `exploratory` or `not tested`. Only a `compared` one says whether the model takes the rule's place; otherwise that is `null`. It does only if it is right more often on the test part (the interval of the difference lies above zero), the claim on confidently wrong answers is held and the stress checks passed. The verdict also counts the items each side left unanswered.
