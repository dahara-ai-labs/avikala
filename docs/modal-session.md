# A paid engine session

This page is for the person who runs one **engine**'s paid session on Modal: tasks 4.5, 4.6 and 4.7 of the [milestone 4 breakdown](https://github.com/daharalabs/slm-ocr-pipeline/blob/main/plans/milestone-04-inference-on-modal.md). One command does the whole session and stops the app. It spends, so it runs only after the owner approves it in that working session.

`vllm-glm-ocr` has had its sessions on Modal, on 2026-12-27 (UTC): the whole session at commit `3185b18`, and `unauthorised` and `cold-starts` again at `577970f`; [what they showed](modal.md#what-vllm-with-glm-ocr-did-on-modal) says what was seen. Changes made to the command since `577970f` have not run there. The other engines' sessions are recorded by their own tasks. All of it can be tried against stand-ins, with [`--dry-run`](#try-it-first-for-nothing).

## Set up, once for each workspace

Modal's command line and client use the profile that `MODAL_PROFILE` names, so set it in the terminal that runs these.

1. In the workspace's settings: a payment method, the workspace budget and a spend limit ([settings](modal.md#settings-only-the-workspaces-owner-can-change)).
2. A proxy token, made by the owner: the dashboard's `/settings/proxy-auth-tokens`, or `uv run modal workspace proxy-tokens create`. **On a workspace with RBAC a new token is allowed into no environment**, and every request with it is answered 401: allow it into the one the app runs in, and check that it is listed there.

   ```sh
   uv run modal workspace proxy-tokens allow <token ID> main
   uv run modal workspace proxy-tokens list -e main
   ```

   Put its two header lines in a file that only you can read (`chmod 600`), outside the checkout, and keep it there:

   ```text
   Modal-Key: <the token's ID>
   Modal-Secret: <the token's secret>
   ```

   The session reads the file with `--headers-file`, or the same two lines from `SLM_OCR_ENGINE_HEADERS`. It prints neither, refuses a file that others can read or write, and leaves the option out of the command that a cold-start file records. The Secret `slm-ocr-engine-proxy` is for the [Modal target](modal.md#the-modal-target), not for this.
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

The session limit is 45 minutes, the plan's time, and `--limit` allows up to 60. A task's sessions are planned at **$0.79** an engine, with a ceiling of two sessions of an hour, **$2.24** in the plan. At the [guard's prices](modal.md#the-ceiling-of-a-session) of 2026-12-27 one session's ceiling is $0.85 for 45 minutes and $1.13 for 60, so two of an hour would be $2.25, a cent over the task's $2.24: give a second session `--limit 59` or less. Nothing in the code holds a task to its ceiling, only the month to its budget.

Before anything is paid for, it checks the headers (and their file's permissions), the budget, the commit, that the token is among those the environment takes, that the weights' marker is on the Volume, that the app does not already run, and that Modal's rates are not above the price table's. A check that fails starts nothing. Where the list of tokens cannot be read, it warns and goes on.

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

**What ends the session early:** a request without credentials that is not answered 401, an engine that never answers or refuses the token, and an engine that no longer answers after a step that failed. Another step that raises or passes its time is recorded, and the next one runs. Each step's limit is kept against the wall clock too, so a machine that slept does not lengthen it.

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
cost: ceiling $0.85; the app's in the billing report so far $0.00 (…)
still running: nothing of this session (slm-ocr-vllm-glm-ocr)
```

**The last thing to look for is `still running: nothing of this session`.** Anything else of the workspace whose name starts with `slm-ocr-` is listed apart, as not this session's: it is left as it is, and does not change the exit status, since it is not the session's to stop and says nothing of how the session went. Check that you know what it is.

A step is `passed`, `failed` (something it expected did not hold, listed under it as `not so`), `error`, `timed out`, `interrupted` or `not run`.

The exit status is 0 if every step passed, 3 if a check did not hold, 1 if the session was refused or cut short or something may still run, and 130 if interrupted.

No address, header or workspace name is printed, and no total of the month.

## The records

Each step writes its record as it goes to `~/.cache/slm-ocr/modal-sessions/<engine>/<time>/`, outside the checkout: `NN-<step>.json`, the parses, `engine.log` with `log-lines.json` (the lines about the encoder cache, the weights and a stop), `app-stopped.json`, `cost.json` and `summary.json`. The cost of one app comes from `uv run modal billing report --for today -r h`, which the session reads for its own app as it ends; billing can lag by hours, so read it again later. `metered_difference_usd` in `cost.json` is of the whole workspace, not of the app. The cold-start files and the smoke output are written under `results/` in the checkout, to be committed with the task's pull request.

## Stop by hand

Ctrl-C once, and wait: the app is stopped and the session says what runs. SIGTERM and a closed terminal do the same.

- **Keep the machine awake and on power** for the session, on macOS with `caffeinate -is just modal-session …`.
- **Do not pipe the command through a filter** such as `sed` or `grep`: Ctrl-C ends the filter too, and the closing lines, `still running` among them, are lost although the app is still being stopped. The records in the run directory remain.
- **If the launcher is killed, or the machine loses the network or sleeps,** Modal should stop the app, as it is ephemeral, but its client documents no delay and this has not been observed. With no requests the container scales down after 60 s, and a `slm-ocr parse` the session started ends with it. Check `uv run modal app list` afterwards.

If the launcher is gone:

```sh
uv run modal app list                 # find the app slm-ocr-<engine>
uv run modal app stop <app ID>
uv run modal container list           # should list none
just modal-spend --end-session <id>   # the ID the session printed
```

**To check that nothing runs:** `uv run modal app list` shows every `slm-ocr-` app of yours `stopped` with 0 tasks, and `uv run modal container list` is empty. Right after a stop the list can still show the app running for a read or two.

## One engine, or one cold start, by hand

`just modal-engine <engine>` serves an engine until its limit (30 minutes) or Ctrl-C. It writes the engine's address to a file only you can read, and prints where. With that running, `just modal-cold-start <engine> --headers-file <file>`, in another terminal, records one cold start; it refuses if a container of the app runs.

## Try it first, for nothing

```sh
just modal-session vllm-glm-ocr --dry-run
```

Every step runs, with no Modal and no spend, against a stand-in on this machine, and nothing is written into the checkout. `--engine-url http://127.0.0.1:18000` puts the [simulator](simulator.md) (`just sim`) behind the stand-in instead; the checks that need a real engine then do not hold. It was tried against the built-in stand-in; the simulator needs Docker and was not tried.
