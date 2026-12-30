# README assets

Every figure and recording in the [README](../../README.md) is generated from source kept here (D31), and so is the chart of the [benchmark page](../benchmarks.md). Nothing is drawn by hand in an image editor, and nothing is loaded from another site: no badge services, no hotlinked images, no web fonts.

## What is here

| Path | What it is | Made by |
|---|---|---|
| `*-light.svg`, `*-dark.svg` | The README's figures, one per theme | [`readme_assets.py`](readme_assets.py) |
| [`named.json`](named.json) | The made-up result that figure 1, what was not read is named, is drawn from | written by hand |
| [`brand.py`](brand.py) | The logo, one letter in two scripts: a ring and a stem is the "a" of avikala and, hung from a line, the "व" of अविकल. Drawn from shapes of its own, with no typeface | edited by hand |
| `logo/*.svg` | Every form of the logo: on paper, on midnight ink, on white, in one colour both ways, the letter alone, and the icons at 512, 180, 32 and 16 pixels | [`brand.py`](brand.py), through `just readme-figures` |
| `accuracy-cost-light.svg`, `accuracy-cost-dark.svg`, and the block of [`docs/benchmarks.md`](../benchmarks.md) between its `gen:results` markers | The accuracy-versus-engine-cost chart and the benchmark page's tables, from the [result files](../../results/README.md) alone | [`avikala_bench.charts`](../../benchmarks/src/avikala_bench/charts.py), through `just bench-chart` or `just readme-figures` |
| Parts of the [README](../../README.md) | Each figure's alt text, and the blocks between `<!-- gen:NAME -->` markers: the status line, the sources of the numbers, the summary of the defects and the comparison table | [`readme_assets.py`](readme_assets.py) |
| [`showcase.toml`](showcase.toml) | What the figures show that the plans do not hold: the product's names (`[product]`, the one place for them), each milestone's status and track, a short title for each defect, the measured figures with their sources, the comparison with the reference, the stack | edited by hand |
| [`logos/`](logos/) | Logos from Simple Icons, byte for byte, and [`icons.toml`](logos/icons.toml), their record | copied from the Simple Icons package |
| `terminal/*.gif`, `*-still.png` | The terminal recordings and their stills | [`vhs`](https://github.com/charmbracelet/vhs), by `terminal.py` |
| [`recordings/`](recordings/) | The scripts of the recordings of the product on a made-up document: [`terminal.py`](recordings/terminal.py) with its tape templates (`setup`, `parse`, `mcp`, `langchain`), [`mcp_client.py`](recordings/mcp_client.py), the MCP client of the `mcp` recording, [`read.py`](recordings/read.py), the README's LangChain program, which the `langchain` recording shows and runs in both of GitHub's themes, [`app_reading.py`](recordings/app_reading.py) for the app in a browser, and [`make_document.py`](recordings/make_document.py), which draws `invoice.pdf` | edited by hand |
| [`tests/`](tests/) | Tests of the generator, run by `just check` | |

## Rebuilding and checking

| Recipe | What it does |
|---|---|
| `just readme-figures` | Rewrites every SVG and the README's generated text from their sources, in about a second. Needs only `uv sync`. |
| `just bench-chart` | Rewrites the accuracy-versus-engine-cost chart and the benchmark page from the result files, and nothing else. |
| `just readme-recordings <bin>` | Records `setup`, `parse` and `mcp` with the release installed in `<bin>` (`uv tool dir --bin`), and shrinks the GIFs with [`gifsicle`](https://www.lcdf.org/gifsicle/). Needs [`vhs`](https://github.com/charmbracelet/vhs) (with `ttyd` and `ffmpeg`) and `gifsicle`; `setup` downloads for real, about 2 GB. |
| `just readme-check` | Changes nothing. Fails if a figure, the README's generated text, the chart or the benchmark page differs from what its sources give, the chart's generator refuses a result file, a logo differs from the Simple Icons file recorded for it, or a link or image in the README, `CONTRIBUTING.md`, `results/README.md`, this file or a page of the [docs site](../site.md) does not resolve, anchors included. A link into this repository by its `github.com` URL, which the site's pages use to leave `docs/`, is resolved in the checkout. |

The same check runs as the `readme-check` pre-commit hook, so `just hooks` and CI's `hooks` job run it, and as a test, so `just check` and CI's `python` job run it too.

**The product's recordings.** `terminal.py` and `app_reading.py` record the installed release, in a made-up home so that no name is on screen, reading `invoice.pdf`, whose printed total is wrong on purpose. Each recording comes with a still for readers who ask for less motion. `--dry-run` puts a stand-in engine in the model's place to show that a script works, and refuses to write into the repository: what a stand-in read is never published. The terminal ones need `vhs` and `gifsicle`; the app's needs the repository's Playwright and Chromium (`just app-browsers`), `img2webp` and `cwebp`. The `langchain` recording is made apart, with `--bin` the folder of an environment that `langchain-avikala` is installed in: `uv run --locked python docs/assets/recordings/terminal.py langchain --bin .venv/bin`, run for a project of that kind.

**What the README tells a reader to type is tried** by [`scripts/tests/test_readme_commands.py`](../../scripts/tests/test_readme_commands.py), run by `just check`. Each command of its `sh` blocks is of a known kind and is tried in that kind's way: the product's own commands run on the contract's examples with a stand-in engine, installs name packages and extras that exist, recipes are in the `justfile`, and commands for a server stand word for word in `docs/`. **A command of an unknown kind fails**, so a new one gets its way of being tried. The same file runs the README's Python blocks and starts the MCP server from its client entry, holds the sizes of downloads to the code's pins, and asks every themed picture for its dark source and every new recording for its still. The tests of commands that read a document need the layout model (`just fetch-models`).

**What CI compares byte for byte, and what it does not.** The SVGs, the README's generated text and the benchmark page's generated block are a pure function of their sources, so CI rebuilds them and compares. The README's other prose is written by hand and is not checked for counts or status. The recordings are not checked byte for byte: they capture real commands with real timings, so two recordings of one script always differ. Record them again when what they show changes.

To change a figure, edit its source and run `just readme-figures`:

- **The product's names**: `[product]` in `showcase.toml`. The figures, the recording scripts and the tests of the README read them there.
- **Figure numbers**: `FIGURE_NUMBERS` in `readme_assets.py`, in the order the README shows the figures.
- **The download's size** (the first of the numbers, and the block between the `gen:sizes` markers): added up from the pins that `setup` downloads by, in [`pins.py`](../../core/src/avikala/local/pins.py) and [`models.py`](../../core/src/avikala/pipeline/models.py), for the default recogniser.
- **What was not read is named** (figure 1): `named.json`; its Markdown is what the pipeline's `to_markdown` writes for it.
- **Status** (the hero's status line, figures 4, 5 and 7 and the README's status and comparison text): the milestones' status and tracks in `showcase.toml`; a milestone's name, order and GPU use from [`plans/02-milestones.md`](../../plans/02-milestones.md); what is in place or planned in the comparison table from the Status cells of [`docs/deviations.md`](../deviations.md).
- **Defects** (figure 5 and its summary): the register in [`plans/00-reference-analysis.md`](../../plans/00-reference-analysis.md), section 5, including its `[inferred]` tags, and the `**Fixes.**` line of each milestone in the plan. A defect the plan does not list goes under `extra_fix`, with where its fix is recorded. The build fails if a defect has no short title, or a title names no defect.
- **The comparison with the reference** (section 05 of the README): `[[comparison]]` in `showcase.toml`, each row with the evidence for its claim about the reference and the deviation rows it reports. The build fails if a row names a deviation with no status, or a defect not in the register.
- **By the numbers**: `[[figure]]` in `showcase.toml`, each with its source and the line the README cites it with; the count of deviations comes from the rows of `docs/deviations.md`.
- **The output** (figure 2): [`contracts/examples/valid/two-stage-pdf.json`](../../contracts/examples/valid/two-stage-pdf.json), an example written by hand; its Markdown is rendered by the pipeline's `to_markdown`, so a change to the Markdown rules shows up here.
- **The stack** (figure 8): `[[stack]]` in `showcase.toml`. An entry with `package` is shown once `uv.lock` holds that package, as is the hero's offer of Excel.
- **The pipeline, the targets, the benchmarks** (figures 3, 4 and 6): the drawing code in `readme_assets.py`; the status they show comes from the sources above.
- **Figure 6 and the measured results**: while `from_results` under `[benchmarks_figure]` in `showcase.toml` is `false`, figure 6 says what will be measured, whatever result files exist. Set to `true`, it is drawn from the result files by the code of the benchmark page's chart.
- **The chart and the benchmark page**: the result files under `results/`, and the published figures the generator keeps with their sources, shown only as labelled reference marks. It refuses, naming the file, a result file that is not valid or not from a run on Modal, an accuracy run beside a published figure that ran on a subset or with another benchmark version or scorer commit than the figure's, two runs of one point that differ in system, engine, recogniser revision, benchmark version or dataset revision, and two points whose accuracy runs were not scored on the same version, dataset revision, page set and scorer commit. A run under a `superseded/` folder is [retired](../../results/README.md#retiring-a-run) and not read.
- **The path of a change** (figure 9): `CHANGE_PATH` in `readme_assets.py`, which follows the seven steps of [`CONTRIBUTING.md`](../../CONTRIBUTING.md); a change to the workflow updates it too.

## Figures and the numbers rule

Only measured figures are published, each with what produced it (the Numbers rule in [`CLAUDE.md`](../../CLAUDE.md)):

| Figure | Source |
|---|---|
| The size of the download | Added up by the generator from the pinned files' sizes, for the default recogniser on a Mac |
| 143 MB installed, against 902 MB | [ADR 0007](../adr/0007-layout-detection-on-onnx-runtime.md): `du -sh` of each environment in Docker, `linux/arm64` |
| 0.57–1.16 s of layout detection per page | ADR 0007: two GitHub-hosted `ubuntu-24.04` runs, AMD EPYC 9V45 and 9V74, 4 vCPUs, `onnxruntime` 1.32.0, `test_the_time_of_one_page` |
| The counts of deviations and defects | Counted from `docs/deviations.md`, the defect register and the milestone plan when the figures are built |

There are no accuracy, throughput or cost figures yet; figure 6 says what will be measured and in which milestone, and the benchmark page's chart is empty.

## Design

- **Two themes.** Each figure is drawn twice, with a light and a dark palette, and the README chooses with `<picture>` and `prefers-color-scheme`, which GitHub maps to the reader's theme. The terminal recordings are dark in both. The hero stands on the logo's paper on a light theme and on its midnight ink on a dark one, and has a narrow form of its own for a phone.
- **Colours.** Two grounds, one family: paper `#F6F4EF` with ink letters `#2A2E4C` and gold `#B6822D`, and midnight ink `#262B4A` with ivory letters `#F7F3EA` and gold `#E0B15C`. The other figures take their accent from them; on the light theme small text is in the ink, where gold is too pale to read.
- **Motion.** Animation is CSS inside the SVG, which GitHub renders in an `<img>`. Under `prefers-reduced-motion: reduce` nothing moves: every element shows in its final state, and the purely decorative moving parts are hidden.
- **Type.** System font stacks only (a serif for headlines, the system sans for text, the system monospace for code), so nothing is fetched and the figures render offline.
- **Status is never colour alone.** A tick, a half disc, a dotted ring, a ring or a dash marks done, partly done, current, planned and not scheduled, beside words that say the same.
- **Accessibility.** Every SVG has `role="img"`, a `<title>` and a `<desc>`, and every image in the README has alt text that says what the figure shows.

## Logos

The logos are from [Simple Icons](https://simpleicons.org/) 16.41.0, copied byte for byte from the npm package [`simple-icons-16.41.0.tgz`](https://registry.npmjs.org/simple-icons/-/simple-icons-16.41.0.tgz) (SHA-256 `1c3449241d3069e6cdb778f64477ac7e4ebc5fff3e315a46b06d5386eceb42c1`). [`logos/icons.toml`](logos/icons.toml) records each file's SHA-256, the brand colour, the source and, where Simple Icons gives them, the brand guidelines and a licence; `just readme-check` fails if a file differs from its record.

**Licences.** Simple Icons is released under [CC0 1.0](https://github.com/simple-icons/simple-icons/blob/develop/LICENSE.md). One icon here has a licence of its own in Simple Icons' data:

| Logo | Licence | Attribution |
|---|---|---|
| Rust (`logos/rust.svg`) | CC BY, as its owner states in the [Rust Foundation's logo policy](https://rustfoundation.org/policies/logo-policy-and-media-guide/); Simple Icons' data records [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/) | The Rust logo, owned by the Rust Foundation, taken from Simple Icons. Recoloured on the dark theme; shape unaltered |

Every other logo in `logos/` carries no licence of its own in Simple Icons' data (Docker, Envoy Proxy, GitHub Actions, Grafana, Hugging Face, just, Kubernetes, Modal, NumPy, ONNX, OpenAPI Initiative, pre-commit, Prometheus, Pydantic, pytest, Python, Redis, Ruff, Tokio, uv, vLLM). As [Simple Icons' disclaimer](https://github.com/simple-icons/simple-icons/blob/develop/DISCLAIMER.md) says, that does not mean an icon is free of other rights.

**Trademarks.** Each logo is a trademark or a mark of its owner. It is used only to name the technology it stands for, which the project uses or has settled to use (marked "planned"), and implies no endorsement. The shapes are not altered. [`NOTICE`](../../NOTICE) records the logos with their terms. Each is filled with the brand colour Simple Icons records, or with the figure's text colour where that colour would all but vanish into the background, a contrast below 1.6:1 (just, NumPy, Rust and Tokio, black or near-black, on the dark theme; Ruff, Hugging Face and Modal, pale yellow and green, on the light one). Every logo sits beside its name, so none is the only way to tell what it stands for.

**The lettered marks** (Pd, Pi, hx, {}, St, Pr, Ax, SG, Vk, K) are the project's own, drawn for technologies with no Simple Icons logo: PDFium, Pillow, HTTPX, JSON Schema, Schemathesis, Pyright, Axum, SGLang, Valkey and KEDA. They are not those projects' logos.
