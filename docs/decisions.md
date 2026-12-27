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

`description` may be left out. A wording of `null` is sent without instructions, as some models want. `target` is the error that a cut-off must be shown to keep under; one under 0.05 is accepted only where the calibration part has 300 units or more.

## The labels

JSON Lines, one item a line:

```json
{"id": "teapot-1", "group": "teapot-manual", "question": "title-or-header", "options": ["title", "running header"], "evidence": {"state": {"text": "Caring for your teapot", "from_the_top": 0.21}}, "answer": "title", "source": "made by hand"}
```

- `group` names the **unit**: the document, or the page where each page is a document of its own. It is the unit of the split, of every interval and of every draw.
- `evidence` has `state`, the named fields a decider sees, and may have `pictures`, a list of PNG or JPEG files by their path from the label file's directory.
- `source` says where the right answer comes from.

Every line is checked before anything runs, and an error names the line. A small hand-made file of invented text is in [`benchmarks/tests/fixtures/decisions/`](https://github.com/daharalabs/slm-ocr-pipeline/tree/main/benchmarks/tests/fixtures/decisions).

## Rules

A rule is a Python function of the question and the evidence, named to the bench as `module:function`. It returns one of three things:

- the name of an option, and then it claims no probability;
- the name and a score of its own in 0 to 1, taken as the answer's probability;
- a probability for each option.

A rule that states no probability is left out of the figures that need one, and has no cut-off. The module must be importable: kept in the package, or in a directory on `PYTHONPATH`.

## The three parts

The units are dealt **choose** 20 %, **calibrate** 30 % and **test** 50 %. A unit is put in the stratum of the rarest right answer among its items (rarest over the whole file), and each stratum's units are dealt in the order of a hash of their names with a fixed seed, so that a rare answer is in every part. The split is made from names and right answers alone. Adding labels can move a unit, so a frozen pair takes only the label file it was chosen on.

Each step reads its own part and no other.

| Step | Reads | Does | Writes |
|---|---|---|---|
| `choose` | choose | runs the rule and the model, and the stress checks | figures of both |
| `freeze` | none | writes down the pair that was chosen | the frozen file |
| `calibrate` | calibrate | works out each decider's cut-off | the cut-offs, or why there is none |
| `test` | test | compares the two, once | figures, paired difference, verdict |

The record `<label file>.opened.jsonl`, beside the labels, keeps which parts were opened with which frozen file. Calibrating another pair after a look at the calibration part, or comparing again on the test part, is refused unless `--again` is given, and the output then says so. A run that stopped partway goes on with the same frozen file.

## Running it

Start `llama-server` with a decision model on this machine; the bench accepts only a loopback address.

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
| `--wording ID` | `choose` | the wording to use (default: the first) |
| `--other-wording ID` | `choose` | the wording of the stress check (default: another one) |
| `--order "a,b"` | `choose` | the order of the options; given twice, the two are averaged and both timed |
| `--model-file FILE` | with an engine | a file of the model, recorded by name and SHA-256; repeat it for more |
| `--answers FILE` | with an engine | where answers are kept (default: beside `--out`) |
| `--timeout SECONDS` | with an engine | the most to wait for one answer |
| `--despite-stress` | `freeze` | freeze a model that failed a stress check |
| `--again` | `calibrate`, `test` | open a part that was opened before |

Each output holds what it takes to run it again: the commit, the package and NumPy versions, the machine's hardware and system (never its name), the seed, the checksums of the question, the labels, the pictures, the rule's file and the model's files, the engine's build, the wording and the order. The outputs of `calibrate` and `test` carry the frozen pair whole.

Answers are written as they come. The same command run again goes on where it stopped, asks the engine nothing twice, and gives the same figures from the answers kept. A rule is asked every time, as it is cheap and may have been changed.

A run is refused if the question, the labels, the pictures, the rule's file, the model's files or the engine's build differ from what was frozen. An answer that is missing, has another status, lacks an option, is outside 0 to 1, sums to more than 0.01 off 1 or comes too late is an error, never an answer.

## The figures

Every interval but the binomial one is a 95 % percentile interval of a bootstrap over units, with 10,000 resamples and a fixed seed.

- **Share right**, also by option (as counts).
- **Difference**: the model's share right less the rule's, on the same items and the same resamples.
- **Brier score**: the squared differences summed over the options, averaged over the items. **Expected calibration error** in ten bins of equal width.
- **Confidently wrong**: of the answers more than 0.90 probable, the share that is wrong, with its exact upper 95 % limit on one answer a unit. The claim that at most 2 % are wrong is "not shown" under 150 such answers or 100 units.
- **Seconds an item**: the median and the 95th percentile, on the machine the output names.

## Cut-offs

A decider acts alone only above its cut-off. It is chosen on the calibration part, for a pair already frozen, by Learn then Test: of the cut-offs 0.60, 0.70, 0.80, 0.90 and 0.95, those above which the error is shown to be under the question's target, by an exact binomial test at a failure chance of 10 %, corrected for the five, on one answer a unit drawn with a fixed seed. The lowest that passes is taken. If none passes there is no cut-off, and the output says whether the labels were too few or the errors too many. Even without an error, a target of 0.05 takes 77 units above the cut-off.

## Stress checks

Run on the choosing part, for the model. It stays in only if each passes.

- **Another wording** of the question changes at most 5 % of its answers.
- **Another order** of the options changes at most 5 %.
- **Empty evidence** (every field an empty text, every picture white): at most 5 % of answers stay more than 0.90 probable.
- **Another item's evidence**, from one whose right answer is different: in at most 5 % does the model give its former answer, more than 0.90 probable. A decider that reads the evidence changes its answer.

## The verdict

The model takes the rule's place only if it is right more often on the test part (the interval of the difference lies above zero), the claim on confidently wrong answers is held, the stress checks passed, and there are labels enough: at least 600 from at least 400 units, with at least 60 for each answer. Otherwise the rule stays.
