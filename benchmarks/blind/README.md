# The blind page comparison

A way to compare what document converters lose or change. Pages are drawn by seed, each converter's Markdown is put under a hidden letter, and a **reader** judges every output against the page picture. A second step asks whether a small picture model scores the wrong regions of our pipeline's output lowest.

A reader may be a person or a model. Either way it is **blind**: it is handed a copy of the pictures, the content lists and the lettered outputs, and nothing else, neither the rest of the run's folder nor this repository.

**Results are not in this repository.** No score, finding, content list, output or page picture is committed or published without the owner's approval of the exact draft. A run's folders hold the text of the dataset's pages, so keep them outside the repository, for example under `~/.cache/slm-ocr/blind/`.

## What is here

| File | What it is |
| --- | --- |
| [`rules.md`](rules.md) | What counts as a loss, the primary figure and what "better" means, fixed before the outputs were read |
| [`pages/`](pages) | The page list: file names of `allenai/olmOCR-bench` at revision `54a96a6fb6a2bd3b297e59869491db4d3625b711` |
| [`instructions/`](instructions) | For the content lists, the reader and the labeller of regions |
| [`loopback-only.sb`](loopback-only.sb) | The network rule the run's programs are started under |
| [`scorer-model.json`](scorer-model.json) | The picture model's weights, by commit, size and SHA-256 |

The code is `slm_ocr_bench.blind` in [`../src`](../src/slm_ocr_bench/blind), and the two tools run only to measure have locked environments of their own in [`../envs/docling`](../envs/docling) and [`../envs/jev`](../envs/jev) (ADR 0005).

## Limits

- **Hard pages.** olmOCR-bench's pages were picked because they are difficult. The figures say nothing about ordinary documents.
- **Few pages.** 25 one-page documents give wide intervals.
- **Readers differ.** One reading may be stricter than another, so compare only within a reading. Use two readers independently and report how far they agree.
- **A page lost whole counts once**, as one misread word does, because one cause on a page counts once. Read the share of faulty content units beside it.
- **Blind to names, not to style.** A converter's habits may show.
- The scorer draws text with this computer's fonts, not those its model was trained with.

## The network rule

A rule can read as loopback only and still let connections out: `(allow network* (local ip "localhost:*"))` does, since an outgoing connection's local address matches too. Check the rule before relying on it; `offline-check` asks it to refuse an outside address and to leave loopback alone. It needs macOS's `sandbox-exec`.

```sh
uv run --locked python -m slm_ocr_bench.blind offline-check
```

## Running it

From the repository's root. `RUN`, `OURS` and `OTHER` are folders outside the repository; `LIST` is `benchmarks/blind/pages/new25.txt`, or another list chosen beforehand.

**1. Pages.** Fetch the dataset and check the list against the draw.

```sh
just bench-fetch olmocrbench
uv run --locked python -m slm_ocr_bench.blind draw --check
```

**2. Our pipeline**, with the layout model fetched (`just fetch-models`) and the pinned engine of [`scripts/mac_engine.py`](../../scripts/mac_engine.py) in one terminal. Run `just mac-engine glm-ocr` once to fetch the engine and its weights, stop it, and start it under the rule. Each page is parsed under the rule too.

```sh
sandbox-exec -f benchmarks/blind/loopback-only.sb .venv/bin/python scripts/mac_engine.py glm-ocr
```

```sh
uv run --locked python -m slm_ocr_bench.blind convert --pages LIST --out OURS --engine-url http://127.0.0.1:18080
```

**3. The other converter.** Its first run downloads its models, so run the driver once without `HF_HUB_OFFLINE` and the sandbox, on a page of your own. After that, run it offline under the rule.

```sh
uv sync --project benchmarks/envs/docling --locked
HF_HUB_OFFLINE=1 sandbox-exec -f benchmarks/blind/loopback-only.sb \
  benchmarks/envs/docling/.venv/bin/python benchmarks/envs/docling/driver.py \
  --pages LIST --pdfs ~/.cache/slm-ocr/benchmarks/olmocrbench/54a96a6fb6a2bd3b297e59869491db4d3625b711/bench_data/pdfs --out OTHER
```

**4. Hide.** This writes `RUN/reader/` and `RUN/key.json`. The key holds a seed drawn for this run, so the letters cannot be worked out from the repository; the reader is never given it. A key already drawn is not drawn again.

```sh
uv run --locked python -m slm_ocr_bench.blind hide --pages LIST --run RUN --output ours=OURS --output other=OTHER
```

**5. Read.** First the content lists, from the pictures alone, into `RUN/content/NN.json` ([instructions](instructions/content-list.md)). Then the outputs ([instructions](instructions/reader.md)). Hand the reader a copy of `RUN/reader/` and `RUN/content/` only. Keep each reading's JSON files, with its `reader.json` saying who or what read, in a folder of its own, such as `RUN/findings-a/`. To spread the work, split the pages between readers, never the outputs of a page.

**6. Count.** `--against NAME` gives every other converter's difference from `NAME`; give it more than once for more than one reference. With several differences each also has an interval adjusted for their number, and the verdict goes by that one.

```sh
uv run --locked python -m slm_ocr_bench.blind count --run RUN --findings RUN/findings-a --against other
uv run --locked python -m slm_ocr_bench.blind agreement --run RUN --findings RUN/findings-a --findings RUN/findings-b
```

### Scoring regions with the picture model

The model is MiniCPM-OCR Jev at 8 bits with its picture encoder at 16, served by the llama.cpp build the project pins for its own engine, b13681:

- <https://github.com/ggml-org/llama.cpp/releases/download/b13681/llama-b13681-bin-macos-arm64.tar.gz>
- SHA-256 `7394369cf68fb72757fe7308c6a0546b1f764e6f152010f68e0888e8ee02f1fd`

```sh
curl -sSfL -o llama.tar.gz https://github.com/ggml-org/llama.cpp/releases/download/b13681/llama-b13681-bin-macos-arm64.tar.gz
echo "7394369cf68fb72757fe7308c6a0546b1f764e6f152010f68e0888e8ee02f1fd  llama.tar.gz" | shasum -a 256 -c -
mkdir -p ENGINE && tar -xzf llama.tar.gz -C ENGINE

uv run --locked python -m slm_ocr_bench.blind scorer-model --dir MODEL
sandbox-exec -f benchmarks/blind/loopback-only.sb ENGINE/llama-b13681/llama-server --offline \
  --model MODEL/MiniCPM-OCR-Jev-Q8_0.gguf --mmproj MODEL/mmproj-model-f16.gguf \
  --host 127.0.0.1 --port 18499 -ngl 99 -c 32768 --threads 6

uv sync --project benchmarks/envs/jev --locked
uv run --project benchmarks/envs/jev --locked playwright install --only-shell chromium
uv run --project benchmarks/envs/jev --locked python benchmarks/envs/jev/driver.py fetch --dir FILES
```

`check` scores the makers' three example cases and fails if a score is more than 0.02 from theirs. Do not go on if it fails.

```sh
uv run --locked python -m slm_ocr_bench.blind regions --pages LIST --parsed OURS --run RUN
sandbox-exec -f benchmarks/blind/loopback-only.sb benchmarks/envs/jev/.venv/bin/python \
  benchmarks/envs/jev/driver.py check --dir FILES --engine-url http://127.0.0.1:18499
sandbox-exec -f benchmarks/blind/loopback-only.sb benchmarks/envs/jev/.venv/bin/python \
  benchmarks/envs/jev/driver.py score --dir FILES --engine-url http://127.0.0.1:18499 --run RUN
```

A reader who sees no score labels the regions of `RUN/boxed/` into `RUN/labels/*.json` ([instructions](instructions/region-labels.md)). Every region the pipeline gave is listed; one it failed, or gave no text, has no score and is reported by its label. Then:

```sh
uv run --locked python -m slm_ocr_bench.blind count-regions --run RUN
```

## Where this differs from the first run

- The letters are drawn for any number of converters from a seed of the run's own, so they are not the first run's.
- Escaped underscores are written plain for every converter; the first run did so for one.
- The network rule here is checked to block. The first run's did not.
- The first run served the picture model with another llama.cpp build (12977); the pinned build gave the same scores on the makers' three cases.
- The first run's region scoring also took further pages chosen beforehand; that list is not kept.
