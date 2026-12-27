# A paid engine session

This page is for the person who runs one **engine**'s paid session on Modal: tasks 4.5, 4.6 and 4.7 of the [milestone 4 breakdown](https://github.com/daharalabs/slm-ocr-pipeline/blob/main/plans/milestone-04-inference-on-modal.md). One command does the whole session and stops the app. It spends, so it runs only after the owner approves it in that working session.

Nothing on this page has run on Modal yet. What the command does was tried against stand-ins, with [`--dry-run`](#try-it-first-for-nothing).

## Set up, once for each workspace

Modal's command line and client use the profile that `MODAL_PROFILE` names, so set it in the terminal that runs these.

1. In the workspace's settings: a payment method, the workspace budget and a spend limit ([settings](modal.md#settings-only-the-workspaces-owner-can-change)).
2. A proxy token, made by the owner: the dashboard's `/settings/proxy-auth-tokens`, or `uv run modal workspace proxy-tokens create`. Put its two header lines in a file that only you can read, outside the checkout, and keep it there:

   ```text
   Modal-Key: <the token's ID>
   Modal-Secret: <the token's secret>
   ```

   The session reads the file with `--headers-file`, or the same two lines from `SLM_OCR_ENGINE_HEADERS`. It prints neither. The Secret `slm-ocr-engine-proxy` is for the [Modal target](modal.md#the-modal-target), not for this.
3. The guard's ledger for the profile: `just modal-spend --create-ledger`.
4. The weights on the Volume, checked: `just modal-weights`.

And on the machine that runs it: `uv sync`, `just fetch-models` (the layout model), and a checkout with no uncommitted change. The engine's app is loaded from an export of the commit, so nothing Git does not track can be uploaded.

## The one command

```sh
export MODAL_PROFILE=<the profile>
SLM_OCR_MODAL_BUDGET=30 just modal-session vllm-glm-ocr \
  --headers-file ~/.cache/slm-ocr/modal/engine-headers
```

The engines are those of [`engines.py`](modal.md#the-engines): `vllm-glm-ocr`, `vllm-qwen3.5-4b` and `sglang-glm-ocr`.

The session limit is 45 minutes, the plan's time, and `--limit` allows up to 60. A task's sessions are planned at **$0.79** an engine, with a ceiling of two sessions of an hour, **$2.24** in the plan. At the [guard's prices](modal.md#the-ceiling-of-a-session) of 2026-12-27 one session's ceiling is $0.85 for 45 minutes and $1.13 for 60, so two of an hour are $2.25.

Before anything is paid for, it checks the commit, the headers, the budget, that the weights' marker is on the Volume, that the app does not already run, and that Modal's rates are not above the price table's. A check that fails starts nothing.

Then it starts the app and runs these steps, each with a time limit of its own:

| Step | What it does | Engines |
| --- | --- | --- |
| `unauthorised` | A request without the headers gets 401 and starts no container. Anything else ends the session. | all |
| `cold-starts` | Clears the compile cache and records three [cold starts](https://github.com/daharalabs/slm-ocr-pipeline/blob/main/results/README.md#cold-start-files). Writes `results/cold-start/`. | all |
| `smoke` | `slm-ocr parse` of each fixture in both shapes. Writes `results/smoke/<engine>/`. | all |
| `paper` | Parses arXiv:1706.03762v7, fetched before the app starts, for cut-off and retried regions. | all |
| `processor-probe` | A 3,024 × 3,024 image sent as it is: which reading of the processor holds. | GLM-OCR |
| `encoder-cache` | Single-stage parses of a 2184 × 2184 and a 2688 × 1792 image. vLLM's source says the second is refused, which shows as a check that did not hold. | vLLM with GLM-OCR |
| `square-page` | A square page at the 3,500 px cap, read whole. | not GLM-OCR |
| `logprobs` | The same request with and without token probabilities. | all |
| `scale-down` | No container runs 120 s after the last request. | all |
| `drain` | SIGTERM to the engine's process while requests run: what each is answered. | all |
| `container-stop` | `modal container stop` while requests run: the same. | all |

Then it stops the app, records how soon the app list shows it stopped, keeps the engine's log, and says what still runs.

`--only smoke,paper` runs those steps and `--skip drain,container-stop` leaves some out. Each run is a session of its own, with its own cold start.

## What it prints

Lines like these, from a dry run, shortened:

```text
vllm-glm-ocr: unauthorised, cold-starts, …; at most 45 min, ceiling $0.85; records in …
session 1a2b3c4d: starting slm-ocr-vllm-glm-ocr for at most 0:45:00, …
unauthorised: passed (0.3 s)
cold-starts: running, for at most 30 min
  cold start 1 of 3
…
encoder-cache: failed (2.0 s)
  not so: the 2688x1792 image is answered (…)
…
the work is done: stopping
session 1a2b3c4d ended
the app list showed the app stopped after 0.0 s
cost: ceiling $0.85; metered during the session so far $0 (…)
still running: nothing
```

**The last thing to look for is `still running: nothing`.** A step is `passed`, `failed` (something it expected did not hold, listed under it as `not so`), `error`, `timed out`, `interrupted` or `not run`. A step that raises, passes its time or is interrupted ends the session, and the app is stopped.

The exit status is 0 if every step passed, 3 if a check did not hold, 1 if the session was refused or cut short or something may still run, and 130 if interrupted.

No address, header or workspace name is printed, and of the month's cost only the session's difference.

## The records

Each step writes its record as it goes to `~/.cache/slm-ocr/modal-sessions/<engine>/<time>/`, outside the checkout: `NN-<step>.json`, the parses, `engine.log` with `log-lines.json` (the lines about the encoder cache, the weights and a stop), `app-stopped.json`, `cost.json` and `summary.json`. Modal's billing can lag by hours: read the app's cost on the dashboard later. The cold-start files and the smoke output are written under `results/` in the checkout, to be committed with the task's pull request.

## Stop by hand

Ctrl-C once, and wait: the app is stopped and the session says what runs. SIGTERM and a closed terminal do the same. If the launcher is gone:

```sh
uv run modal app list                 # find the app slm-ocr-<engine>
uv run modal app stop <app ID>
uv run modal container list           # should list none
just modal-spend --end-session <id>   # the ID the session printed
```

**To check that nothing runs:** `uv run modal app list` shows every `slm-ocr-` app `stopped` with 0 tasks, and `uv run modal container list` is empty. Right after a stop the list can still show the app running for a read or two.

## One engine, or one cold start, by hand

`just modal-engine <engine>` serves an engine until its limit (30 minutes) or Ctrl-C. It writes the engine's address to a file only you can read, and prints where. With that running, `just modal-cold-start <engine> --headers-file <file>`, in another terminal, records one cold start; it refuses if a container of the app runs.

## Try it first, for nothing

```sh
just modal-session vllm-glm-ocr --dry-run
```

Every step runs, with no Modal and no spend, against a stand-in on this machine, and nothing is written into the checkout. `--engine-url http://127.0.0.1:18000` puts the [simulator](simulator.md) (`just sim`) behind the stand-in instead; the checks that need a real engine then do not hold. It was tried against the built-in stand-in; the simulator needs Docker and was not tried.
