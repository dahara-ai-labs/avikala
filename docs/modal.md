# Running on Modal

Real GPUs are only on [Modal](https://modal.com), which bills by the second. What runs on or talks to Modal is in [`targets/modal/`](https://github.com/dahara-ai-labs/avikala/tree/main/targets/modal/) (`avikala_modal`), a package of its own with the only dependency on the `modal` client ([milestone 4 breakdown](https://github.com/dahara-ai-labs/avikala/blob/main/plans/milestone-04-inference-on-modal.md), C51).

So far it holds the **budget guard**, the **launcher** that every spending command goes through, [the download of the weights](#the-weights), [the engines' definitions](#the-engines), [the Modal target's app](#the-modal-target) and [its sessions](#sessions-of-the-modal-target). The commands that spend are `just modal-weights`, `just modal-target`, `just modal-engine`, `just modal-session` and `just modal-cold-start` ([running an engine](#running-an-engine)).

A **session** on this page is one run of an app by the launcher, and its **ceiling** the most that run can be billed for.

## Settings only the workspace's owner can change

Set these on Modal before the first command that spends, in each workspace that will spend:

1. The workspace budget (Modal's usage limit, which counts cost before credits): **$50**. It is the hard stop behind the guard, and the only one that also covers what the guard does not.
2. A spend limit, as the owner prefers.
3. A payment method on file, which Modal requires for GPUs.
4. Before an engine is served: a proxy token (the dashboard's `/settings/proxy-auth-tokens`, or `uv run modal workspace proxy-tokens create`), named for this project, with its secret kept outside the repository. On a workspace with RBAC, allow the new token into the environment the app runs in (`uv run modal workspace proxy-tokens allow <token ID> main`, checked with `uv run modal workspace proxy-tokens list -e main`): a scoped token that is allowed nowhere is answered 401.
5. Before the Modal target runs: a Modal Secret made from that token, `avikala-engine-proxy`, holding `AVIKALA_ENGINE_HEADERS` with the two header lines `Modal-Key: …` and `Modal-Secret: …`, made in the dashboard, or with `uv run modal secret create avikala-engine-proxy --from-dotenv <file>` from a file outside the checkout that you delete afterwards.

## Setting up

`uv sync` installs the package and the `modal` client it pins. Run Modal's command line as `uv run modal`, so that the pinned version is used; it reads the profile in `~/.modal.toml`.

Nothing here is tied to one workspace. To use another than the active profile's, name its profile with `export MODAL_PROFILE=<profile>`, which Modal's client, its command line and the guard all read. Prefer that to `modal profile activate`: a profile named by the variable has [a ledger of its own](#the-ledger), and an activated one does not. Volumes, Secrets and settings are each workspace's, so the weights are downloaded in every workspace that runs an engine.

Modal's client takes `MODAL_TOKEN_ID` and `MODAL_TOKEN_SECRET`, where set, over a profile's credentials. With either beside `MODAL_PROFILE`, the guard refuses every session: the run would be in the token's workspace and the record in the profile's ledger. Without `MODAL_PROFILE`, a token chooses the workspace and the ledger is the unnamed one, so unset both unless that is meant.

The guard needs a ledger, which only this command creates:

```sh
just modal-spend --create-ledger
```

## The budget guard

Before an app starts, the guard adds the session's ceiling to what the month has cost, and refuses the session if the sum passes the budget less a reserve. The budget has **no default**: until `AVIKALA_MODAL_BUDGET` is [set](#settings), no session starts. The reserve is $5 unless set, so a budget of $30 lets $25 be spent. It **fails closed**: no budget, a ledger that is missing or cannot be read, a billing read that fails, a clock that is behind the ledger, or a function whose cost has no bound, refuses. [ADR 0009](adr/0009-budget-guard-fails-closed.md) records why it is made this way.

### The ceiling of a session

For each function of the app, the price a second of its GPU, its CPU **limit** and its memory **limit**, times its `max_containers`, times the session limit. A function that sets no CPU limit, no memory limit or no `max_containers` is refused, as is a GPU with no price in the table.

| Resource | Dollars a second |
| --- | --- |
| GPU `L4` | 0.000206 |
| One physical CPU core | 0.00001314 |
| One GiB of memory | 0.000002223 |

These are the guard's prices of 2026-12-27, for preemptible functions with no region pinned: the GPU's from <https://modal.com/pricing>, and the core's and the gibibyte's from `modal billing rates` ($0.04730 and $0.00800 an hour), taken up to the next figure a second. The table the guard uses is in [`budget.py`](https://github.com/dahara-ai-labs/avikala/blob/main/targets/modal/src/avikala_modal/budget.py). `just modal-spend` prints it beside the rates Modal returns, where the plan offers them. With the `billing` reader, the guard reads `rates()` before every session and refuses if Modal's rate for a resource the ceiling prices (a core, a GiB, the GPU) is above the table's, or cannot be read. Rates it does not price are not looked at. With the `ledger` reader, which is for a plan that offers no billing read, nothing is compared.

For example, one L4 container limited to 4 cores and 24 GiB costs at most $1.13 in an hour ($1.1228832, rounded up to the cent as the guard rounds).

### The session

The launcher runs an engine's app as an ephemeral app, never a deployed one (C52); the Modal target's [may also be deployed](#sessions-of-the-modal-target) for a session. It:

1. refuses a session limit above 90 minutes (30 is the default), or a function with a `scaledown_window` above 300 s;
2. computes the ceiling, and asks the guard, which writes the session to the ledger;
3. starts the app and prints its URLs;
4. stops it when the limit has passed, on Ctrl-C, or when it is asked to end by SIGTERM (`kill`, a supervisor or a command's timeout) or SIGHUP (a closed terminal), and records the end.

The limit runs from when the start is asked for, so a slow start shortens the time the app serves. It is kept on the wall clock, which counts time the machine slept, and on a monotonic clock, which cannot be set back; whichever reaches it first stops the app. A start that hangs is not interrupted by the limit; stop it with Ctrl-C.

SIGTERM and SIGHUP take the same path as Ctrl-C. After the first of the three, and once the launcher has begun to stop the app, a further one is dropped, so that it does not cut the stop short; end a launcher whose stop hangs with `kill -9`. One that is ignored, as under `nohup`, stays ignored. Windows has no SIGHUP, and ending a process from outside it there runs none of this.

A session is recorded as ended only once its app is confirmed stopped: after leaving an ephemeral app, the launcher reads `uv run modal app list` until it shows nothing of the session running, and stops the app by its ID if leaving it failed. The list can lag by some seconds, so a line such as `the app list still shows it running: look 1 of 4` is a wait, not a failure. It also looks again while a stopped app still shows a task; one that shows it at the last look is said, and counts as stopped. If that cannot be confirmed, because the list cannot be read or still shows the app, the session stays open in the ledger, so that it still counts; the command prints how to stop the app and end the session, and exits non-zero. A session whose app could not be stopped by its ID stays open too, even if the list then shows it stopped.

A launcher that is killed (SIGKILL), or whose machine stops, leaves its session open in the ledger. Its app is ephemeral, which Modal ties to the launching client, so Modal should stop it; this has not been observed on Modal yet, so check with `uv run modal app list`.

### The ledger

A ledger made before the project was renamed Avikala is moved by hand, with no session running and where `~/.config/avikala` is not there: `mv ~/.config/slm-ocr ~/.config/avikala`. Do it before `--create-ledger`, as a new ledger does not know what has been spent. The Volumes of such a workspace are renamed with `modal volume rename`, and its Secret is made again, under the names on this page.

The ledger is `~/.config/avikala/modal-ledger.json`, outside the repository, so every clone and worktree of one machine reads the same one. With `MODAL_PROFILE` set it is `modal-ledger-<digest>.json` beside it, the digest being of the profile's name, so that neither the file's name nor any output names the workspace; create it with `just modal-spend --create-ledger` with the variable set. Name a workspace's profile the same way every time: a session run with the variable and one run without it are in two ledgers, and neither command sees the other's, even in one workspace. A session is written to it **before** its app starts, under a lock that every launcher takes: a killed launcher still counts, and two started side by side cannot both take the last of the budget. A month is a calendar month in UTC.

The guard refuses a clock more than five minutes behind the latest time in the ledger, as it could read an earlier month, whose spend says nothing of this one. A clock that was once ahead while a session was recorded is refused the same way until the real time passes that session's, unless its times in the ledger are corrected by hand.

### Where the month's cost comes from

One **reader** gives it, chosen by `AVIKALA_MODAL_SPEND_READER`. The guard never turns to the other one when the chosen one fails.

| Reader | The month's cost | Refuses when |
| --- | --- | --- |
| `billing` (default) | Modal's metered cost of the month, before credits, plus the ceilings of the ledger's sessions that are open or ended less than 24 hours ago, which the billing data may not hold yet. | the billing summary cannot be read |
| `ledger` | The ceilings of all the month's sessions, plus the owner's figure for the month's spend outside them. | that figure has not been recorded for the month, even if it is 0 |

`billing` is the default because the workspace's plan allows the read: `uv run modal billing summary --json`, run once with client 1.7.1 on 2026-12-23, returned the month's `metered_cost`, `billed_cost`, `adjustments` and `metered_cost_breakdown`. `ledger` is for a plan that refuses it.

### Settings

An empty variable counts as not set. A setting of the guard's that is set under the project's old name, and not under its new one, is named and refuses every session, as the default it would otherwise take can allow more.

| Variable | Default | Meaning |
| --- | --- | --- |
| `AVIKALA_MODAL_SPEND_READER` | `billing` | `billing` or `ledger` |
| `AVIKALA_MODAL_BUDGET` | none: a session needs it | the budget agreed for the month, in dollars, as `export AVIKALA_MODAL_BUDGET=<dollars>` |
| `AVIKALA_MODAL_RESERVE` | `5` | kept back from the budget, in dollars |

### What the guard does not cover

- **A `modal` command run directly** (`modal run`, `serve`, `deploy` or `shell`) does not go through it. Modal's workspace budget still stops it.
- **Sessions of another machine.** Each machine has its own ledger. With the `billing` reader they show once Modal's figure holds them; with the `ledger` reader only through the outside-spend figure.
- **Costs outside the functions' containers**, such as building an image, storing a Volume or sending data out, are not in a ceiling. The `billing` reader counts them once Modal has metered them.
- **Dearer placements.** Pinning a region, or asking not to be preempted, costs more than the table says, and the guard cannot see either.
- **What an app is really built with.** The launcher checks that the resources it is given name exactly the app's functions; their values must come from the same place the app is built from. For an engine's app, `engine_resources` in [`budget.py`](https://github.com/dahara-ai-labs/avikala/blob/main/targets/modal/src/avikala_modal/budget.py) takes them from its specification.
- **Billing later than 24 hours.** A session that Modal's figure does not hold a day after it ended is counted by neither.
- **The ceiling of a task.** The guard holds the month only. How many sessions a task may run is what the owner approves.

## The weights

`just modal-weights` downloads every **recogniser**'s files from the Hugging Face Hub onto the Volume `avikala-weights` (Volumes v2), in one session of at most 15 minutes through the launcher and [the guard](#the-budget-guard). It spends, so in a working session it runs only after the owner approves it there.

What it downloads is the list `MANIFESTS` in [`weights.py`](https://github.com/dahara-ai-labs/avikala/blob/main/targets/modal/src/avikala_modal/weights.py): now GLM-OCR (8 files, 2,657,427,420 bytes), Qwen 3.5 4B (11 files, 9,342,816,694 bytes) and PaddleOCR-VL-1.8 (11 files, 1,930,277,466 bytes), each at one commit. Another recogniser is a `Manifest` there, with its repository, its commit and each file's name, size and SHA-256, added to that list, and an entry in [`NOTICE`](https://github.com/dahara-ai-labs/avikala/blob/main/NOTICE). The session limit and the function's timeout cover every entry together.

Each file comes from `resolve/<commit>/` with the certificate verified, and a redirect is followed only to another https address. It is written under a temporary name, renamed once its size and SHA-256 match, and committed to the Volume. A file already there is hashed again, never trusted: it is kept if it matches and replaced if not. The marker, `.manifest-sha256`, is removed before anything changes and written last. A run that fails keeps what it had checked, so the next one downloads only the rest.

The function has no GPU: 2 cores and 4 GiB, limited to 2 cores and 8 GiB, one container, a `timeout` of 900 s, on Modal's own Debian slim image with Python 3.12 and the variables that turn telemetry off. The session stops the app as soon as the function answers.

### What it costs

A session's ceiling is **$0.04**: 900 s of the function at its limits, at [the guard's prices](#the-ceiling-of-a-session). The [milestone 4 breakdown](https://github.com/dahara-ai-labs/avikala/blob/main/plans/milestone-04-inference-on-modal.md) plans two sessions, one that downloads and one that confirms, at **$0.06**, with a ceiling of **$0.12** for those and one retry. These are planned figures, not measured ones. Building the image is outside the ceiling, and the breakdown read Modal's storage as free under 1 TiB.

### Running it

```sh
export MODAL_PROFILE=<profile>       # only for another workspace than the active one
export AVIKALA_MODAL_BUDGET=30       # the budget agreed for this month
uv sync --locked
just modal-spend --create-ledger     # once, if this profile has no ledger yet
just modal-spend                     # spends nothing
just modal-weights                   # spends: downloads
just modal-weights                   # spends: downloads nothing, and confirms
```

Before the first `just modal-weights`, compare the CPU and memory prices that `just modal-spend` prints with Modal's rates below them.

A first run prints this, with its own session and app IDs and times. The terminal is quiet between `the download has started` and the report, which arrives whole when the function returns; meanwhile the lines are in the app's log on Modal.

```text
Modal profile: the one MODAL_PROFILE names
session <session>: starting avikala-weights for at most 0:15:00, ceiling $0.04, recorded in <ledger>
to stop it by hand: `uv run modal app stop <app ID>`
avikala-weights is running; Ctrl-C stops it
the download has started
zai-org/GLM-OCR at 2e85a62840ccac27daa451df36c736c4636b8628
zai-org/GLM-OCR chat_template.jinja: 4606 bytes, sha256 062e7ee4cc8defa88a5938b5d456dc60366ffd80647f918946ee747bf09ddc7c, downloaded
…
zai-org/GLM-OCR: marker 94ac65f01b4fc8c60e43e5c632976f7c1c6c6be3d6a1061a64cad7403a352d8e, written
zai-org/GLM-OCR: 8 files, 2657427420 bytes, 8 downloaded, in <seconds> s
Qwen/Qwen3.5-4B at 851bf6e806efd8d0a36b00ddf55e13ccb7b8cd0a
…
Qwen/Qwen3.5-4B: marker a75c5020acfc917b8c0da8e9f15727b4ed48b0d752354e9f4944aca477113314, written
Qwen/Qwen3.5-4B: 11 files, 9342816694 bytes, 11 downloaded, in <seconds> s
the work is done: stopping
`uv run modal app list`, this project's apps:
  <app ID> avikala-weights stopped, tasks 0
session <session> ended
```

The second run says `already there and checked, kept` for every file, `already right` for each marker and `0 downloaded`.

The command exits with 0 only once the function has answered and the app list shows nothing of the session running. It exits with 1 otherwise: a refused or wrong file is named, and after the session limit it says that the download did not finish.

### Checking and undoing it

- **That it stopped:** the last lines above. Again at any time, `uv run modal app list` shows the app `stopped` with 0 tasks, and `just modal-spend` shows the session ended.
- **What is on the Volume:** `uv run modal volume ls avikala-weights zai-org/GLM-OCR/2e85a62840ccac27daa451df36c736c4636b8628`.
- **What the function did**, after a failure: `uv run modal app logs <app ID>`.
- **A launcher that was killed:** `uv run modal app stop <app ID>`, then `just modal-spend --end-session <session>`.
- **Undo:** `uv run modal volume delete avikala-weights`, which asks first and removes every file. Nothing else is left: the app is ephemeral. The ledger keeps the session, as the record of what was spent.

## Running an engine

[A paid engine session](modal-session.md) is one command for one engine: its checks, three cold starts, the smoke parses and the observations, then the stop. `just modal-engine` serves an engine alone.

## The engines

Four **engines** are defined, each in an app of its own, `avikala-<engine>`. All four have run on Modal: [vLLM with GLM-OCR](#what-vllm-with-glm-ocr-did-on-modal), [vLLM with Qwen 3.5 4B](#what-vllm-with-qwen-35-4b-did-on-modal), [SGLang with GLM-OCR](#what-sglang-with-glm-ocr-did-on-modal) and [vLLM with PaddleOCR-VL-1.8](#what-vllm-with-paddleocr-vl-18-did-on-modal). The values are in [`engines.py`](https://github.com/dahara-ai-labs/avikala/blob/main/targets/modal/src/avikala_modal/engines.py), and [`apps/engine.py`](https://github.com/dahara-ai-labs/avikala/blob/main/targets/modal/src/avikala_modal/apps/engine.py) builds the apps from them.

| Engine | Software | **Recogniser** | Context length, tokens |
| --- | --- | --- | --- |
| `vllm-glm-ocr` | vLLM 0.36.0 | `zai-org/GLM-OCR` | 16,384 |
| `vllm-qwen3.5-4b` | vLLM 0.36.0 | `Qwen/Qwen3.5-4B` | 20,480 |
| `vllm-paddleocr-vl-1.8` | vLLM 0.36.0 | `PaddlePaddle/PaddleOCR-VL-1.8` | 8,192 |
| `sglang-glm-ocr` | SGLang 1.0.1 | `zai-org/GLM-OCR` | 16,384 |

Each context length holds the largest image a page can become at the 3,500 px cap, 256 tokens of prompt and the profile's `max_tokens`, which a test recomputes from the shipped recogniser profiles. A request takes one image and no video. Prefix caching and the engine's caches of processed images are off, as every crop is different, and there is no speculative decoding or multi-token prediction. vLLM takes 0.90 of the GPU's memory; batching stays at each engine's defaults. The engine is given the weights as a local path under the repository's name, and Qwen's thinking is off in the engine too.

PaddleOCR-VL-1.8's card serves it with vLLM 0.19.0 and `--trust-remote-code`. vLLM 0.36.0 has the architecture built in and loads the configuration, tokenizer and image processor with Transformers' own classes, so the engine is given no such flag and the repository's Python files are not downloaded. Its weights are 1.92 GB, in bfloat16. Its table tokens need no field of a request: see [tables in OTSL](pipeline.md#tables-in-otsl).

### The container

Each engine has one function on one `L4`, requesting 4 cores and 16 GiB and limited to 4 cores and 24 GiB, behind Modal's proxy authentication. No container is kept warm: `min_containers` is never set, there are no buffer containers, at most one container runs, and it scales down 60 s after its last request. A container takes 64 requests at once, a request may take an hour, and the engine's port is waited for up to 20 minutes. The weights Volume, `avikala-weights`, is mounted read-only at `/weights`, and `avikala-engine-cache` at `/cache`, where each engine keeps what it compiles in a directory of its own.

### The image

Each image is the publisher's, pinned by its index digest ([`NOTICE`](https://github.com/dahara-ai-labs/avikala/blob/main/NOTICE) has the digests and what each carries). On top of it go the environment's variables, an empty entrypoint and, for vLLM, a `python` link to the image's `python3`, which Modal needs. No package is installed or changed. That holds with Modal's image builder of 2025.06 and later only, as older builders install the client's packages into an image, so building an engine's app sets `MODAL_IMAGE_BUILDER_VERSION` to `2026.10`. It stays set for the whole process, as Modal reads it when it builds an image, so any other image that process builds gets that builder too.

### Inside the container

A wrapper, [`timeline.py`](https://github.com/dahara-ai-labs/avikala/blob/main/targets/modal/src/avikala_modal/timeline.py), starts the engine as a child process and passes its output through. It refuses to start one unless the weights' marker names the manifest in [`weights.py`](https://github.com/dahara-ai-labs/avikala/blob/main/targets/modal/src/avikala_modal/weights.py), records when the container started, when the engine's process started, when its log says the weights are loaded and when `/health` first answers 200 (`container_started`, `engine_process_started`, `weights_loaded` and `engine_ready`, the points of C60), writes those times to the `modal.Dict` `avikala-cold-start` under the engine's name, and ends the container with the engine's exit status. It runs on the image's own Python, so it uses the standard library and `modal` only. [`just modal-weights`](#the-weights) writes the weights and their marker; until it has run in the workspace, no engine starts.

## Cold starts and spend

The three engines of milestone 4, and vLLM with PaddleOCR-VL-1.8 ([issue #244](https://github.com/dahara-ai-labs/avikala/issues/244)), each on one `L4` with the client on an Apple M6 with macOS 27.3.1, on 2026-12-27 (UTC). The `L4` was requested in each; for all three starts of PaddleOCR-VL-1.8 and one of Qwen's, the GPU was not read in the container. Each start began with no container running. In seconds after the request was sent:

| Engine and recogniser | Compile cache | Container started | Weights loaded | Engine ready | First token |
|---|---|---|---|---|---|
| vLLM 0.36.0, GLM-OCR | empty | 8.2 | 71.2 | 166.1 | 166.6 |
| | filled | 5.4 | 53.9 | 130.8 | 131.2 |
| | filled | 6.6 | 50.7 | 121.6 | 122.3 |
| vLLM 0.36.0, Qwen 3.5 4B | empty | 19.1 | 107.8 | 286.5 | 287.7 |
| | filled | 5.3 | 69.5 | 241.3 | 241.8 |
| | filled | 5.0 | 65.8 | 242.6 | 243.3 |
| SGLang 1.0.1, GLM-OCR | empty | 13.9 | 111.0 | 189.6 | 178.2 |
| | filled | 11.2 | 106.8 | 199.4 | 197.5 |
| | filled | 13.9 | 123.5 | 250.8 | 248.9 |
| vLLM 0.36.0, PaddleOCR-VL-1.8 | empty | 14.2 | 79.9 | 166.6 | 167.0 |
| | filled | 6.6 | 51.9 | 100.6 | 101.2 |
| | filled | 5.8 | 52.2 | 92.1 | 92.4 |

The files are in [`results/cold-start/`](https://github.com/dahara-ai-labs/avikala/tree/main/results/cold-start), with each run's image digest, GPU, engine version and command. They were run as `just modal-session <engine>`: vLLM with GLM-OCR at `577970f` with `--only unauthorised,cold-starts --limit 20`, Qwen at `3185b18` and SGLang at `577970f` with `--limit 60`, and PaddleOCR-VL-1.8 at `febcb41` with `--limit 60`, [a merge that was never pushed](#what-vllm-with-paddleocr-vl-18-did-on-modal). SGLang's first token comes before its `engine_ready`, [as it answers during its warm-up](#what-sglang-with-glm-ocr-did-on-modal).

**What the milestone spent**, by `modal billing report -r h` for each app alone, read at 22:36 UTC on 2026-12-27; billing may still settle. The plan's figures are those of the [milestone 4 breakdown](https://github.com/dahara-ai-labs/avikala/blob/main/plans/milestone-04-inference-on-modal.md#what-it-costs):

| Task | Spent | Planned | Ceiling |
|---|---|---|---|
| 4.2, the weights | $0.004 | $0.06 | $0.12 |
| 4.5, vLLM with GLM-OCR, three sessions | $0.58 | $0.79 | $2.24 |
| 4.6, vLLM with Qwen 3.5 4B | $0.67 | $0.79 | $2.24 |
| 4.7, SGLang with GLM-OCR | $0.50 | $0.79 | $2.24 |
| All | $1.75 | $2.43 | $6.84 |

The session of PaddleOCR-VL-1.8 is not part of the milestone: it cost $0.29 more.

## What vLLM with GLM-OCR did on Modal

From the [sessions](modal-session.md) of 2026-12-27 (UTC): `vllm/vllm-openai:v0.36.0` at the digest in [`NOTICE`](https://github.com/dahara-ai-labs/avikala/blob/main/NOTICE), `zai-org/GLM-OCR` at `2e85a62840ccac27daa451df36c736c4636b8628`, one `L4`, the client on an Apple M6 with macOS, at commit `3185b18`, run as `just modal-session vllm-glm-ocr --limit 45`; the cold starts were measured again at `577970f`. The Markdown it returned for the fixtures is in [`results/smoke/vllm-glm-ocr/`](https://github.com/dahara-ai-labs/avikala/tree/main/results/smoke/vllm-glm-ocr).

That Markdown is what came back, not checked against the pages: the session looks at the exit status and at the result's schema. Of the 12 identical lines of the scanned page 9 came back, in both shapes, and single-stage left out the title of the text fixture.

**The public paper.** arXiv:1706.03762v7, the file with SHA-256 `bdfaa68d8984f0dc02beaca527b76f207d99b666d31d1da728ee0728182df697`, in two-stage, one run: 15 pages, 192 regions, 81.6 s in all, no request retried, and one region cut off at 8,192 tokens, a figure on page 14, so `parse` exited 3.

**Without credentials** a request was answered 401 and no container started. With the app still served, no container ran 108 s after the last request.

**Cold starts.** Three from zero, at `577970f`, run as `just modal-session vllm-glm-ocr --only unauthorised,cold-starts --limit 20`, the client on macOS 27.3.1; their files, of kind `engine`, are in [`results/cold-start/slm-ocr-vllm-glm-ocr/`](https://github.com/dahara-ai-labs/avikala/tree/main/results/cold-start/slm-ocr-vllm-glm-ocr). In seconds after the request was sent:

| Compile cache | Container started | Weights loaded | Engine ready | First token |
|---|---|---|---|---|
| empty | 8.2 | 71.2 | 166.1 | 166.6 |
| filled | 5.4 | 53.9 | 130.8 | 131.2 |
| filled | 6.6 | 50.7 | 121.6 | 122.3 |

The session at `3185b18`, about an hour earlier, measured the same three and took 166.1 s with the cache empty, then 121.7 s and 118.2 s with it filled, to the first token. Those starts have no file: the writer refused the command they recorded.

**The processor's pixel limit counts two frames.** A 3,024 × 3,024 image sent as it is had 6,096 prompt tokens, and the text prompt alone 10, so the image had about 6,084: the reading `frames × height × width` of [the context-length check](https://github.com/dahara-ai-labs/avikala/blob/main/plans/milestone-04-inference-on-modal.md) holds, not `height × width` (11,664).

**The profile's largest image does not fit the encoder cache.** vLLM sizes it for a square image, 6,084 tokens, and refuses 6,144 with a 400: "… contains a(n) image item with 6144 embedding tokens, which exceeds the pre-allocated encoder cache size 6084 …"; its start-up log says "Raising encoder_cache_size from 2048 to 6084 tokens so one image item fits." A 2,184 × 2,184 image was answered and a 2,688 × 1,792 one refused. The region or page is then `failed`, not silent. It takes an image above 6,084 × 28 × 28 pixels, about 4.77 megapixels, to meet this. No change is made yet. `--encoder-cache-size` alone would not do: by vLLM's [source at v0.36.0](https://github.com/vllm-project/vllm/blob/v0.36.0/vllm/v1/core/encoder_cache_manager.py#L525-L541), the budget for one step of the encoder would stay at 6,084, and the larger image would be let in and never scheduled. The choices are a smaller largest image for this profile in the client, which holds on any vLLM with default flags, or `--max-num-batched-tokens` of 6,144 or more on the engine.

**A stop under load.** Three requests ran, the engine was stopped, and a fourth was sent some 5 to 6 s after the stop began:

| The stop | Requests that ran | The fourth |
|---|---|---|
| SIGTERM to vLLM's process | 500, "The server had an error while processing your request.", 4.6 s after | 200, 124 s after the stop, from a new container |
| `modal container stop` | 500, "modal-http: internal error: function was terminated by signal", 7.8 to 7.9 s after | 200, 122 s after the stop, from a new container |

No request was answered with `finish_reason: "abort"`. A stop of the container does reach vLLM: its log shows the engine core receiving SIGINT, then aborting three requests in flight, but Modal answers them itself. Each connection stayed open.

What the pipeline's client does with these, from [its code](pipeline.md#configuration), not observed through it: the first message is vLLM's for a dead engine, sent again once, and a request sent again while no engine serves is held by Modal until one does, which the default read timeout of 180 s and overall timeout of 300 s cover for the 2 minutes seen. **The second message is Modal's and is not sent again**: the region fails ([issue #314](https://github.com/dahara-ai-labs/avikala/issues/314)).

**What it cost.** By `modal billing report -r h`, for this app alone, $0.58 for the three sessions of 2026-12-27 (UTC), of which the first ended at the cold starts on a 401 and the third measured the cold starts alone; read at 22:36 UTC on 2026-12-27; billing may still settle. The task's plan has $0.79, with a ceiling of $2.24 for two sessions; the ceilings of the three add to $2.34.

## What vLLM with Qwen 3.5 4B did on Modal

From one [session](modal-session.md) on 2026-12-27 (UTC): the same `vllm/vllm-openai:v0.36.0` image, `Qwen/Qwen3.5-4B` at `851bf6e806efd8d0a36b00ddf55e13ccb7b8cd0a`, one `L4`, the client on an Apple M6 with macOS 27.3.1, at commit `3185b18`, run as `just modal-session vllm-qwen3.5-4b --limit 60`. The Markdown it returned for the fixtures is in [`results/smoke/vllm-qwen3.5-4b/`](https://github.com/dahara-ai-labs/avikala/tree/main/results/smoke/vllm-qwen3.5-4b): the six parses exited 0 with valid results, the scanned page came back with all 12 of its lines in both shapes, and the text fixtures with every word.

**Cold starts.** Their files are in [`results/cold-start/slm-ocr-vllm-qwen3.5-4b/`](https://github.com/dahara-ai-labs/avikala/tree/main/results/cold-start/slm-ocr-vllm-qwen3.5-4b). In seconds after the request was sent:

| Compile cache | Container started | Weights loaded | Engine ready | First token |
|---|---|---|---|---|
| empty | 19.1 | 107.8 | 286.5 | 287.7 |
| filled | 5.3 | 69.5 | 241.3 | 241.8 |
| filled | 5.0 | 65.8 | 242.6 | 243.3 |

The third file gives its GPU as `L4 (requested; not read in the container)`: the GPU could not be read in its container, and why was not kept. All three were asked for from the same image and GPU type, and the other two read `NVIDIA L4`.

A request that starts a cold engine waits 4 to 5 minutes, close to the client's default overall timeout of 300 s. `parse --wait-ready` waits for the engine before the first request.

**The square page at the cap**, 3,500 px, was recognised in single-stage. The engine counted 11,924 prompt tokens, and 28 for the text prompt alone, so 11,896 for the image, within 0.2 % of the 11,881 expected (C59). With `max_tokens` 8,192 that is 20,116, inside the context of 20,480, so vLLM did not lower it.

**The public paper**, the same file, in two-stage, one run: 15 pages, 192 regions, 328 s in all, no request retried, and one region cut off at 8,192 tokens, a figure on page 13, so `parse` exited 3. That is one cut-off in 192 regions, none in the fixtures or the square page; the profile is unchanged.

No answer of the session began with a thinking block. A request without credentials was answered 401 and started no container, and none ran 75 s after the last request, with the app still served. Each token came with its log probability when asked, and the answer was the same.

**A stop under load.** As above, three requests running and a fourth sent a few seconds after the stop began:

| The stop | Requests that ran | The fourth |
|---|---|---|
| SIGTERM to vLLM's process | 500, "The server had an error while processing your request.", 8.9 s after | 200, 185 s after the stop, through one 303 |
| `modal container stop` | the connection closed with no answer, 10.5 s after | no answer and no redirect within the 200 s the command waited |

In the second, the engine's log shows vLLM answering the three with a 500 and Modal cancelling the calls, so the client saw the connection close. By [its code](pipeline.md#configuration), not observed through it, the pipeline's client would send such a request again. With GLM-OCR the same stop gave Modal's own 500; why the two differ is not established. A new engine takes about 4 minutes here, so whether a request sent again would be answered within the 300 s is not established either.

**What it cost.** By `modal billing report -r h`, for this app alone, $0.67 for the session; read at 22:36 UTC on 2026-12-27; billing may still settle. The task's plan has $0.79, with a ceiling of $2.24.

## What SGLang with GLM-OCR did on Modal

From one [session](modal-session.md) on 2026-12-27 (UTC): `lmsysorg/sglang:v1.0.1` at the digest in [`NOTICE`](https://github.com/dahara-ai-labs/avikala/blob/main/NOTICE), `zai-org/GLM-OCR` at the same revision as on vLLM, one `L4`, the client on an Apple M6 with macOS 27.3.1, at commit `577970f`, run as `just modal-session sglang-glm-ocr --limit 60`.

**The same fixtures from both engines.** The Markdown is in [`results/smoke/sglang-glm-ocr/`](https://github.com/dahara-ai-labs/avikala/tree/main/results/smoke/sglang-glm-ocr), beside vLLM's in [`results/smoke/vllm-glm-ocr/`](https://github.com/dahara-ai-labs/avikala/tree/main/results/smoke/vllm-glm-ocr); the six parses exited 0 with valid results, and no request was refused for its length (C59). The differences are listed, not judged: of the six files only `text-page-pdf.single-stage.md` differs, by two blank lines and by the formula's `\left(x_i - \mu\right)`, which SGLang's gives as `(x_i - \mu)`. The other five are the same byte for byte, with 9 of the scanned page's 12 lines in both shapes ([issue #317](https://github.com/dahara-ai-labs/avikala/issues/317)), and, as on vLLM, single-stage left out the title of the text fixture.

**SGLang answers before it says it is ready.** It listens, and takes requests, while its warm-up runs, and [`/health` answers 503](https://github.com/sgl-project/sglang/blob/v1.0.1/python/sglang/srt/entrypoints/http_server.py#L799-L800) until the warm-up has ended. In each cold start the engine's log shows the client's request answered before the warm-up's own, so the first token came before `engine_ready`. The client's readiness check asks `/health`, so it waits for the warm-up. The health checks did not keep the container up: none ran 79 s after the last request.

**Cold starts.** Their files are in [`results/cold-start/slm-ocr-sglang-glm-ocr/`](https://github.com/dahara-ai-labs/avikala/tree/main/results/cold-start/slm-ocr-sglang-glm-ocr). The session's writer refused them, as the format then held `engine_ready` before the first token; they were written afterwards from the points and facts that the session saved, none of them changed, and only each file's identifier is new. In seconds after the request was sent:

| Compile cache | Container started | Weights loaded | Engine ready | First token |
|---|---|---|---|---|
| empty | 13.9 | 111.0 | 189.6 | 178.2 |
| filled | 11.2 | 106.8 | 199.4 | 197.5 |
| filled | 13.9 | 123.5 | 250.8 | 248.9 |

**The filled cache did not make a start faster, and why is not established.** The weights were loaded 111.0 s after the request with the cache empty, and 106.8 and 123.5 s after it with the cache filled. From there to the first token took 67, 91 and 125 s. In the engine's log, capturing the decoder's CUDA graphs took 30, 36 and 45 s, and from listening to the first answer some 22, 39 and 63 s.

**The processor's pixel limit** counts two frames here too: 6,096 prompt tokens for the 3,024 × 3,024 image, and 10 for the text alone.

**The public paper**, the same file, in two-stage, one run: 15 pages, 192 regions, 79.8 s in all, no request retried, and one region cut off at 8,192 tokens, a figure on page 14, so `parse` exited 3. A request without credentials was answered 401 and started no container. Each token came with its log probability when asked, and the answer was the same.

**A stop under load.** As above:

| The stop | Requests that ran | The fourth |
|---|---|---|
| SIGTERM to SGLang's process | finished, 200, 32 to 36 s after | 200, 8.6 s after the stop, from the same engine, still draining |
| `modal container stop` | 500, "modal-http: internal error: function was terminated by signal", 8.7 s after | 200, 181 s after the stop, through one 303 |

On SIGTERM SGLang drains, as [read from its source](kubernetes.md#scaling-on-the-engines-queue). The second 500 is Modal's, which the client does not send again ([issue #314](https://github.com/dahara-ai-labs/avikala/issues/314)).

**What it cost.** By `modal billing report -r h`, for this app alone, $0.50 for the session; read at 22:36 UTC on 2026-12-27; billing may still settle. The task's plan has $0.79, with a ceiling of $2.24.

## What vLLM with PaddleOCR-VL-1.8 did on Modal

From one [session](modal-session.md) on 2026-12-27 (UTC): the same `vllm/vllm-openai:v0.36.0` image, `PaddlePaddle/PaddleOCR-VL-1.8` at `7ce6ff8e4aac449e61f6086641912161b09216ae`, one `L4`, the client on an Apple M6 with macOS 27.3.1, run as `just modal-session vllm-paddleocr-vl-1.8 --limit 60`. It ran at commit `febcb41`, a merge made on the machine that ran it and never pushed, of `ebce522` ([#307](https://github.com/dahara-ai-labs/avikala/pull/307)) and `df207b0` ([#306](https://github.com/dahara-ai-labs/avikala/pull/306)). The Markdown it returned for the fixtures is in [`results/smoke/vllm-paddleocr-vl-1.8/`](https://github.com/dahara-ai-labs/avikala/tree/main/results/smoke/vllm-paddleocr-vl-1.8). The engine started with no flag for remote code. In two-stage the fixtures' table came back as HTML, so the [OTSL tokens](pipeline.md#tables-in-otsl) arrive with no field of a request. In single-stage, which this profile is not meant for, it came back as lines of spaced text, not as a table.

**The fixtures.** Four of the six parses exited 0 with valid results, the text fixtures with every word, as PDF and as PNG, in both shapes. Both parses of the scanned page, whose 12 lines are the same, failed: the answer did not end within the 4,096-token limit. A cut-off answer is not kept, so what it held was not seen; a line repeated without end is the likely reason. In two-stage the heading was read and the paragraph was marked `failed` (exit 3); in single-stage the page was (exit 1). Nothing of the 12 lines is kept, and nothing is silent. The profile sends temperature 0 and the token limit and no repetition penalty, and the model's `generation_config.json` sets none. [Issue #242](https://github.com/dahara-ai-labs/avikala/issues/242#issuecomment-8130206699) proposes what to keep of such an answer.

**Cold starts.** Their files are in [`results/cold-start/slm-ocr-vllm-paddleocr-vl-1.8/`](https://github.com/dahara-ai-labs/avikala/tree/main/results/cold-start/slm-ocr-vllm-paddleocr-vl-1.8). In seconds after the request was sent:

| Compile cache | Container started | Weights loaded | Engine ready | First token |
|---|---|---|---|---|
| empty | 14.2 | 79.9 | 166.6 | 167.0 |
| filled | 6.6 | 51.9 | 100.6 | 101.2 |
| filled | 5.8 | 52.2 | 92.1 | 92.4 |

The session's check of its cold starts failed for one thing: no file has the GPU as read in its container, and each says `L4 (requested; not read in the container)`. Why was not kept.

**The square page at the cap** was recognised in single-stage. The engine counted 1,238 prompt tokens, and 10 for the text prompt alone, so 1,228 for the image, within 0.25 % of the 1,225 expected. With `max_tokens` 4,096 that is 5,334, inside the context of 8,192.

**The public paper**, the same file, in two-stage, one run: 15 pages, 192 regions, 187 requests (five pictures are [not sent](pipeline.md#pictures-a-recogniser-is-not-sent)), 20.2 s in all, no request retried, nothing cut off, exit 0.

A request without credentials was answered 401 and started no container, and none ran 100 s after the last request, with the app still served. Each token came with its log probability when asked, and the answer was the same.

**A stop under load.** As above, three requests running and a fourth sent a few seconds after the stop began:

| The stop | Requests that ran | The fourth |
|---|---|---|
| SIGTERM to vLLM's process | 500, "The server had an error while processing your request.", 6.0 s after | 200, 91 s after the stop, with no 303 |
| `modal container stop` | 500, "modal-http: internal error: function was terminated by signal", 8.3 s after | the same 500, 8.3 s after |

The second 500 is Modal's, which the client does not send again ([issue #314](https://github.com/dahara-ai-labs/avikala/issues/314)).

**What it cost.** By `modal billing report -r h`, for this app alone, $0.29 for the session, read that day; billing can lag. The session ran under a ceiling of $1.12.

## The Modal target

The Modal **target** serves the [contract](contract.md) with one Modal app, `avikala-target`, built by [`apps/target.py`](https://github.com/dahara-ai-labs/avikala/blob/main/targets/modal/src/avikala_modal/apps/target.py) ([milestone 6 breakdown](https://github.com/dahara-ai-labs/avikala/blob/main/plans/milestone-06-modal-target.md), C172). `just modal-target` runs it there, a [session](#sessions-of-the-modal-target) at a time ([what it did there](#what-the-modal-target-did-on-modal)), and it [runs locally](contract.md#the-modal-targets-application-locally) without Modal.

| Function | What it does | Endpoint | CPU cores, memory | Containers | Dollars a second |
| --- | --- | --- | --- | --- | --- |
| `api` | Serves the contract, up to 32 requests at once, and checks each document in a process of its own, at most 2 at once | Web, proxy authentication | 1 to 2, 2 to 4 GiB | 1 | 0.000035172 |
| `parse` | Parses one **job** to its ending, in the worker's [parse process](worker.md), with a `timeout` of 7,200 s and no retries | None | 4, 8 GiB | 2 | 0.000140688 |
| `serve`, the engine | [`vllm-paddleocr-vl-1.8` or `vllm-glm-ocr`](#the-engines), as milestone 4 builds them | Web, proxy authentication | 4, 16 to 24 GiB, one `L4` | 1 | 0.000311912 |
| `serve`, the simulator | The [simulator](simulator.md), in the engine's place, for runs that need no recognition | Web, proxy authentication | 1, 1 GiB | 1 | 0.000015363 |
| `sweep` | Every hour while deployed, deletes expired jobs; past the session's deadline, stops the app | None | 0.25, 256 to 512 MiB | 1 | 0.000004397 |

Dollars a second are at the function's limits, over all the containers it may have, at [the guard's prices](#the-ceiling-of-a-session). The app costs at most **$0.000492169 a second** with the real engine and **$0.00019562** with the simulator; the guard takes its figures from what the app is built from ([`target_resources`](https://github.com/dahara-ai-labs/avikala/blob/main/targets/modal/src/avikala_modal/budget.py)). `max_containers` is set on every function, none is kept warm, and each scales down 60 s after its last input.

`api` also sweeps expired jobs when a container starts. `parse` reaches the engine at its web URL, through Modal's proxy. It sends the proxy token's headers from the Modal Secret `avikala-engine-proxy`, which holds `AVIKALA_ENGINE_HEADERS`; no other function is given it.

### What a session fixes

The app is built for one **session**, from these, which each function gets as variables:

| Variable | Given to | Meaning |
| --- | --- | --- |
| `AVIKALA_TARGET_ENGINE` | every function | `vllm-paddleocr-vl-1.8`, the default **recogniser**'s ([ADR 0013](adr/0013-paddleocr-vl-1-8-is-the-default-recogniser.md)), `vllm-glm-ocr` or `simulator` |
| `AVIKALA_TARGET_JOBS_DICT` | every function | The session's `modal.Dict`, which holds its jobs ([ADR 0011](adr/0011-the-modal-target-keeps-jobs-in-a-modal-dict.md)) and which must exist before the app runs |
| `AVIKALA_TARGET_STOP_AT` | every function | The session's deadline: from then on `api` takes no document, `parse` ends its job and `sweep` stops the app |
| `AVIKALA_TARGET_EXTRA_ENGINE_HEADERS` | `parse` | Test-only headers for the engine; refused unless the engine is the simulator |
| `AVIKALA_MAX_TOKENS` | `parse` | The most a response may have, for the suite's `partial` outcome; refused unless the engine is the simulator |

In a container, Modal imports the app's module, which builds the same functions again from these variables.

### Sessions of the Modal target

`just modal-target` runs the target for one session, through the launcher and the guard of [every session](#the-budget-guard). It spends, so in a working session it runs only after the owner approves it there.

```sh
export AVIKALA_MODAL_BUDGET=30
just modal-target simulator                          # an ephemeral session of 30 minutes
just modal-target simulator --max-tokens 2500
just modal-target simulator --engine-header 'X-Return-Error: 500'
just modal-target vllm-paddleocr-vl-1.8 --deploy --limit 60   # a deployed session
```

The breakdown's sessions run with a budget of $30 (C184), the workspace's monthly credits. The [variable](#settings) has to be set, as it has no default.

**Run sessions from one machine only.** The ledger, and the lock that stops two deployed sessions, are each machine's own: two machines would count neither other's spend, and could deploy over each other.

| Option | Meaning |
| --- | --- |
| `--limit MINUTES` | The session limit: 30 if not given, more than 3 and at most 90 |
| `--deploy` | A deployed session |
| `--engine-header 'Name: value'` | A test header for the simulator; it can be given more than once. Refused for the real engine, and `Authorization` and the proxy token's headers are refused for both |
| `--max-tokens N` | `parse`'s `AVIKALA_MAX_TOKENS`, for the simulator alone |

#### What is uploaded

`just modal-target` runs from an export of the checked-out commit ([`scripts/modal_target.py`](https://github.com/dahara-ai-labs/avikala/blob/main/scripts/modal_target.py)), made with `git archive` in a temporary directory: the launcher loads its packages from it, the wheels of the images are built from it, and the source Modal mounts, the requirements and the simulator's settings are read from it. So nothing that Git does not track at that commit is uploaded: no ignored file, such as a `.env` or an API key, no untracked file, and no uncommitted change. `scripts/modal_target.py` itself runs from the checkout, with `scripts/` on Python's import path, so an ephemeral session can run an uncommitted change to the script, or an untracked module beside it; a deployed session's check for a clean tree covers both. An ephemeral session names what is not committed, and so not in it. The command refuses to run from anything but such an export. The layout model's weights come from the local copy, each file checked against its SHA-256.

#### What is checked first

Before anything is recorded or spent, the command checks the ledger, the layout model (`just fetch-models`), which goes into the target's image, and the Secret `avikala-engine-proxy` with its key, whose value it cannot read. It makes the Dict `avikala-cold-start` if it is not there, as the [cold-start recorder](#recording-a-cold-start) reads it before it sends anything.

#### The two kinds

| | Ephemeral (the default) | Deployed (`--deploy`) |
| --- | --- | --- |
| The app | `App.run()`, which Modal ties to the launcher | `App.deploy()`, which persists until it is stopped |
| `sweep`'s hourly schedule | Not activated | Activated |
| Starts from | Any checkout | A clean checkout of a commit on `origin/main` as last fetched, or of a release tag that `origin` has (D17), with no `avikala-target` deployed and no other deployed session of this machine running |
| If the launcher is killed | Modal should stop it, as it is ephemeral; this has not been observed yet | It stays deployed, and takes no document from its deadline |
| Left behind by a session that ends | Nothing | Nothing |

In both, the session is in the ledger before the app starts. Each has a Dict of its own for its jobs, `avikala-target-jobs-<session>`, created before the app and deleted after it has stopped, so that no document or result outlives the session. The app is stopped at the limit, on Ctrl-C, SIGTERM or SIGHUP. At the start, the command deletes the Dicts of the sessions the ledger shows ended or past their limit, and says which sessions of the target are still open. A Dict of a session this machine's ledger does not hold is left, and named. At the end it reads `uv run modal app list`, and prints this project's apps.

#### The exit status

The command exits with 0 only once the app list shows nothing of the session running, and nothing is left to delete. Whenever it cannot tell that the app has stopped, it exits with 1, leaves the session open in the ledger, so that it still counts, and prints how to check, stop the app and end the session. That is so when a stop cannot be confirmed, when the list still shows the app or cannot be read, and when a deploy did not return and nothing it published was found: the command looks for 60 s and stops what appears, but a publish still on its way can land later. So does every deploy that fails before it publishes anything, such as one whose image does not build: nothing is deployed when a deployed session starts, so there is nothing to find. The command then says so: check `uv run modal app list` after a few minutes. If every `avikala-target` row is `stopped`, or there is none, end the session with `just modal-spend --end-session <session>`; otherwise first stop it with `uv run modal app stop avikala-target`, as a deployed app can still start a billed container until it is stopped.

A Dict that cannot be deleted, the session's own or an earlier one's, or Dicts that cannot be listed, also make it exit with 1; an app confirmed stopped is recorded as ended all the same.

The output holds the app's URLs, which name the workspace, and a refusal of the guard names the month's spend: keep both out of pull requests and committed files.

#### The deadline

Every function of the app is given the session's limit less 3 minutes as its deadline. From then on `api` answers every submission 503 and `parse` ends its job `failed`. `sweep` runs hourly while the app is deployed, and stops it at its first run after the deadline, which can be up to an hour after it. The deadline is what bounds a deployed session whose launcher is killed, loses its network, or runs on a machine that stops: with no new documents, its containers scale down 60 s after their last request. `sweep` may stop its own app: [called by hand past a deadline](#what-the-modal-target-did-on-modal), it did, and the call ended in `RemoteError` as the app went with it. One limit is left: until `sweep` has stopped it, a request with the proxy token can still start a container of `api` or of the engine, deadline or not.

So stop such an app by hand.

#### When a launcher dies, or a stop fails

The command prints these, with its own names, before the app starts.

1. `uv run modal app list`, to see what runs.
2. `uv run modal app stop avikala-target` for a deployed app, or `uv run modal app stop <app ID>` for an ephemeral one.
3. `uv run modal dict list`, then `uv run modal dict delete avikala-target-jobs-<session>`.
4. `just modal-spend --end-session <session>`.

A stop, a Dict's deletion and the read of the app list are each tried four times, and each attempt that fails is said; with no network, the client's own retries can make one take minutes. The Dict is deleted even when the app could not be stopped.

### The images

Two images, the project's own, built by Modal and published nowhere ([ADR 0005](adr/0005-licence-and-terms-constraints.md), amendment of 2026-12-26), both on the worker's base, `python:3.12-slim-trixie`, with the variables that turn telemetry off ([`target/images.py`](https://github.com/dahara-ai-labs/avikala/blob/main/targets/modal/src/avikala_modal/target/images.py); [`NOTICE`](https://github.com/dahara-ai-labs/avikala/blob/main/NOTICE) has what each carries):

- **The target's**, for `api`, `parse` and `sweep`: the third-party packages of [`targets/modal/requirements.txt`](https://github.com/dahara-ai-labs/avikala/blob/main/targets/modal/requirements.txt), an export of `uv.lock` installed with `--require-hashes`; the layout model's weights, added from the checked local copy and checked again; and wheels of `avikala`, `avikala-worker` and `avikala-modal`, built by a session from [an export of the commit](#what-is-uploaded), and by `just modal-images` from the checkout, and installed with `--no-deps`. Modal mounts its own client into the container.
- **The simulator's**: the simulator's program, copied out of its pinned image, which is distroless and so cannot run as a Modal function, and [`simulator/config.yaml`](https://github.com/dahara-ai-labs/avikala/blob/main/simulator/config.yaml).

After `uv.lock` changes, `just modal-target-requirements` writes the export again; `just check` fails until it matches.

### How it is tested

Without Modal, and with nothing that contacts it:

- The app is built for both engines with the client pointed at a closed port, and a test reads each function's settings and the guard's ceiling; every step of both images is generated.
- The delivery over Modal's function calls, the backstop, the sweep and the bodies of the functions run against stand-ins for the Dict, `spawn` and `FunctionCall` that behave as the pinned client does.
- `just modal-images` builds both images with Docker from the steps Modal would be given, and `just test-modal-images` runs the checker, the parse process's check and the simulator in them. CI's `modal-images` job runs both.

What only Modal can show was left to tasks 6.7 and 6.8. [Their sessions](#what-the-modal-target-did-on-modal) showed that its image builder builds the two images, that proxy authentication refuses a request without the headers, and that `sweep` may stop its own app. Not tried there: the Dict's limits, an input run again after a preemption, and the hourly schedule.

### What the Modal target did on Modal

Four sessions on 2026-12-29 (UTC), from an Apple M6 with macOS 27.3.1. In what follows, `<base-url>` is the URL the session printed, and the headers were in [`AVIKALA_CONTRACT_HEADERS`](contract.md#headers). An attempt before them failed while Modal built an image, which [#350](https://github.com/dahara-ai-labs/avikala/pull/350) repaired; it cost under $0.01.

| | Simulator, `succeeded` | Simulator, `partial` | Simulator, `failed` | Real engine, `succeeded` |
|---|---|---|---|---|
| Command, `just modal-target …` | `simulator --limit 30` | `simulator --limit 30 --max-tokens 2500` | `simulator --limit 30 --engine-header 'X-Return-Error: 500'` | `vllm-paddleocr-vl-1.8 --deploy --limit 60` |
| Commit | `6e21a38`, a commit of [#350](https://github.com/dahara-ai-labs/avikala/pull/350) | `2ca61f1`, on `main` | `2ca61f1`, on `main` | `94806b4`, on `main` |
| Ceiling | $0.36 | $0.36 | $0.36 | $1.78 |
| Cost, by `modal billing report -r h` | $0.07 | $0.06 | $0.06 | $0.63 |
| Contract suite | 58 passed | 58 passed | 58 passed | 58 passed |
| No container listed, after the last job | 72 s | 3 s | 115 s | 121 s, over the 120 allowed |

The guard allowed all four. The costs were read within a day; billing may still settle. The [breakdown](https://github.com/dahara-ai-labs/avikala/blob/main/plans/milestone-06-modal-target.md#what-it-costs) planned $0.33 for three sessions with the simulator (ceiling $1.06) and $0.85 for two with a real engine (ceiling $3.54), and [milestone 12](https://github.com/dahara-ai-labs/avikala/blob/main/plans/milestone-12-gateway.md) $0.16 (ceiling $0.89) for the MCP tool, which ran inside the session with a real engine.

**The contract suite** passed with each [outcome](contract.md#what-each-run-needs-from-a-target) on the simulator, and with `succeeded` on the real engine, run as:

```console
$ pytest contract-suite/src/avikala_contract/suite --no-cov -p no:cacheprovider \
    --base-url <base-url> --expect-outcome <outcome> --poll-timeout 1200 --page-limit 500
58 passed, 2 deselected in 117.27s    # the simulator, succeeded
58 passed, 2 deselected in 105.35s    # the simulator, partial
58 passed, 2 deselected in 132.41s    # the simulator, failed
58 passed, 2 deselected in 103.80s    # vLLM with PaddleOCR-VL-1.8, succeeded
```

The sessions of `partial` and `failed` set the target up as CI sets up [the application locally](contract.md#the-modal-targets-application-locally): `--max-tokens` gives `parse` a limit that cuts off some of the simulator's answers, and `--engine-header` has it answer every recognition request with 500. **Schemathesis** ran in the simulator's session of `succeeded`:

```console
$ schemathesis --config-file contract-suite/schemathesis.toml run contracts/openapi.yaml \
    --url <base-url> --max-examples 10
105 generated, 105 passed
No issues found in 136.09s
```

**Without credentials**, in all four sessions, `api` and the engine each answered 401, and no container was running before or after. No session's logs (694, 361, 285 and 10,603 lines) held the name or the value of a proxy header.

**After the last job.** C177 allows 120 s from the end of the last job until no container is listed; the list was read about every 6 s. With the simulator this held in each session. The last job of the `partial` and the `failed` session was the suite's PDF of 500 blank pages, which `parse` was still working on after the suite had ended: it finished about 7 and 5 minutes after the last request the session's script made of the target. From its end, no container was listed at 3 s with `partial`, where the reading 4 s before the end still listed one; why that one left before its 60 s window had passed is not in the logs. With `failed` one was still listed at 109 s, and none at 115 s. With the real engine one was still listed 115 s after the last job, and none 121 s after it, so this was **not met** there.

**The deadline.** In the deployed session, `sweep` was called by hand once, past the deadline. It stopped the app. The command that made the call ended, in `RemoteError`, about 28 s after it was started, and `modal app list` showed `avikala-target` as `stopped` 7 s after that. At the session's end the app had no task and no container was running.

**What was left.** After each session the app was stopped, its jobs' Dict deleted and no container running. The Dict `avikala-cold-start`, which holds [the points of a start](#recording-a-cold-start) and no job, stays.

**Cold starts**, end to end, from no container, with the compile cache filled. Their files are in [`results/cold-start/avikala-target/`](https://github.com/dahara-ai-labs/avikala/tree/main/results/cold-start/avikala-target), with each run's image digests, engine version and command. In seconds after the request was sent:

| File | 202 | Container started | Weights loaded | Engine ready | Job started | Job finished | Result received |
|---|---|---|---|---|---|---|---|
| `ee9b821e` | 5.6 | 124.6 | 177.6 | 220.0 | 219.7 | 224.6 | 226.0 |
| `66d2fb7e` | 6.1 | 65.7 | 112.2 | 144.9 | 145.3 | 151.5 | 152.4 |
| `07f63f5d` | 6.9 | 16.3 | 56.1 | 80.0 | 79.8 | 85.0 | 87.0 |

A time to the container's start holds any wait for a free `L4`: Modal's log said twice in the deployed session that the engine was waiting to be scheduled on a `GPU_L4` worker. In two rows `job_started` stands 0.2 to 0.3 s before `engine_ready`: the two are read on two clocks, which [may differ by up to a second](https://github.com/dahara-ai-labs/avikala/blob/main/results/README.md#cold-start-files), and the engine's container asks its `/health` only every 0.5 s.

The deployed session's script had set `ee9b821e` aside and made that start again, because the name it had passed as `--gpu` differed from what it took for the reading. The reading was the printed error, so the file is no worse than the others: it has every point of a start from no container, and is published with them.

**The GPU** was not read in a container in the deployed session: the command that read it asked a container without one, and took the printed error for a name. Each file's `gpu` was rewritten by hand to say so; its `command` is the one that ran, whose `--gpu` is therefore not a reading. `modal billing report -r h --show-resources` lists the resource `L4` for the app in that session's hours.

**One start wrote no file.** Four starts were made; the files above are of the first, the second and the fourth. The third was refused, `job_started` (99.9 s) being before `engine_ready` (192.0 s). `parse` starts a job only once the engine has answered ready, and the logs show what happened: an engine's container answered one request of the job, a second engine container started 9 s later, and the other requests waited about 90 s for it. The second one's points had replaced the first's in the Dict. The logs do not say why the first container went.

**The MCP tool** ([`avikala-mcp`](mcp.md), started by the MCP SDK's client over stdio, `AVIKALA_MCP_AUTH=modal`) read the contract suite's two-page document with no container running: `succeeded`, 2 pages, 10 elements, in 111.4 s. With a wrong token it answered that the target's perimeter refused the credentials (401) and that no job was made, and repeated neither credential. The tool was not run with no token at all.

The call with the token, in seconds from when it was made:

| Seconds | What happened |
|---|---|
| 8 | The target had accepted the job, and the tool reported it `queued` |
| 87 | Still `queued`, as the engine started |
| 99 | `running` |
| 111.4 | The answer |

`AVIKALA_MCP_TIMEOUT` stays at its default of 900 s: this call, and the cold starts above, of 87 to 226 s, are well inside it.

The deployed session also ran a step that submitted more documents, whose figures are not given here.

**The engine's `--shutdown-timeout` is not set on Modal.** With vLLM's default, [task 4.5 saw](#what-vllm-with-glm-ocr-did-on-modal) Modal answer the requests in flight with a 500 of its own when it stopped a container; the repair belongs in the client ([#314](https://github.com/dahara-ai-labs/avikala/issues/314)). Whether a longer shutdown would change that answer has not been tried.

## Commands

`just modal-spend` prints the month's metered and billed cost, the sessions the guard adds to it, and the largest ceiling it would allow. It spends nothing, and unless asked to, writes nothing. It exits with 1 if the month's spend cannot be counted, or, with a budget set, the guard would allow no session: it would refuse every one, or less than a cent of the budget is left. Without a budget it still prints the spend and makes the changes below, says that the guard would refuse every session, and exits with 0.

| Command | What it also does |
| --- | --- |
| `just modal-spend --create-ledger` | Creates an empty ledger. An existing one is left as it is. |
| `just modal-spend --outside-spend 1.50` | Records what this month has cost outside the ledger's sessions, for the `ledger` reader. |
| `just modal-spend --end-session <id>` | Records that an open session ended now, so that its ceiling counts for 24 hours more: its app may have run until now, and the billing data may not hold it yet. It does this whatever the budget settings are. Use it once `uv run modal app list` shows the session's app stopped. For a session open past its limit, check Modal's billing too, and with the `ledger` reader add what passed the ceiling to `--outside-spend`. |

An open session is counted, with the `billing` reader in every month, until it is ended.

A ledger that is lost takes its sessions with it: after creating a new one, the `billing` reader lacks those Modal has not metered yet, and the `ledger` reader all of them until they are recorded as outside spend.

## Recording a cold start

`just modal-target-cold-start <base-url>` records one **cold start** of the Modal target, end to end: from submitting a document while nothing runs to receiving its result ([milestone 6 breakdown](https://github.com/dahara-ai-labs/avikala/blob/main/plans/milestone-06-modal-target.md), C182). It is to be run against a [deployed session](#sessions-of-the-modal-target), which spends ([what a session costs](#the-budget-guard)).

It first counts the containers of every function of the app, and refuses to start if one runs, or if they cannot be counted. It then submits [`two-page-text.pdf`](https://github.com/dahara-ai-labs/avikala/blob/main/contracts/examples/documents/two-page-text.pdf), reads the job every 0.5 s until it has succeeded, reads the result, and writes a [cold-start file](https://github.com/dahara-ai-labs/avikala/blob/main/results/README.md#cold-start-files) of kind `end-to-end` under `results/cold-start/`. One command records one run: for another, wait until every container has stopped.

```console
$ just modal-target-cold-start <base-url> --engine vllm-glm-ocr --engine-version <version> \
    --image engine=sha256:<digest> --image base=sha256:<digest> --image uv=sha256:<digest> \
    "--gpu 'NVIDIA L4'" --compile-cache filled --timeline-dict avikala-cold-start
```

| Option | What it gives |
| --- | --- |
| `--engine`, `--engine-version` | The engine the app was built with, and its version |
| `--image NAME=sha256:…` | The digest of each image, all three required: `engine`, and `base` and `uv` of the project's own images |
| `--gpu` | The GPU as Modal reports it |
| `--compile-cache {empty,filled}` | The state of the engine's compile cache as the engine started |
| `--timeline-dict NAME` | The Modal Dict that the wrapper in the engine's container writes its [points](https://github.com/dahara-ai-labs/avikala/blob/main/results/README.md#cold-start-files) to, `avikala-cold-start`; the entry of `--engine` is read. Without it, the file has none of them |
| `--app NAME` | The app, `avikala-target` if not given |
| `--poll-timeout SECONDS` | How long the job may take, 1,200 if not given |

The headers that Modal's proxy asks for are read from [`AVIKALA_CONTRACT_HEADERS`](contract.md#headers). Before anything is sent, the command refuses a checkout with uncommitted changes, other than new files under `results/`, and a fact that a file cannot hold. It prints no URL and no header, and takes headers from the variable only. It also refuses an entry of the Dict that is not laid out as [the format says](https://github.com/dahara-ai-labs/avikala/blob/main/results/README.md#cold-start-files). A run that ends in a result but whose file would be refused, as with points out of order, prints its points, so that a paid run is not lost with its file.
