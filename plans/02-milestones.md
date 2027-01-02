# Milestone plan

| | |
|---|---|
| Version | v1.12 — 2026-12-30 (milestone 18, Details, added at the end of track A). v1.11 — 2026-12-29 (milestone 16, LangChain integration, added at the end of track A). v1.10 — 2026-12-28 (the work of milestone 4 done). v1.9 — 2026-12-27 (milestone 15, Decisions, added at the end of track A). v1.8 — 2026-12-27 (milestone 14, App, added at the end of track A). v1.7 — 2026-12-26 (milestone 9 complete). v1.6 — 2026-12-25 (milestone 12's breakdown written while milestone 9 closes) |
| Order agreed | 2026-11-16 (decision D29 defines "done"); two tracks agreed 2026-12-23 |

The order keeps GPU spend late and produces measured results early. Each milestone is a shippable increment and ends with a tagged release.

**How milestones are broken down.** A milestone's task breakdown, `plans/milestone-NN-<slug>.md`, is written when the milestone becomes current, and not before. The first task of every milestone is to write that breakdown and get the owner's sign-off, so that it reflects what the previous milestones actually taught us. Each task is one GitHub issue and one pull request, sized for a single working session.

**Two tracks.** After milestone 3 the work runs as two tracks that do not depend on each other until milestone 12, whose exit evidence also needs milestone 6, as the owner agreed on 2026-12-23: track A, milestones 7 → 8 → 9 → 12 → 14 → 15 → 16 → 18, with no GPU, and track B, milestones 4 → 5 → 6 → 10 → 11, on Modal. Each track takes its milestones in that order, so two milestones may be current at once, one on each track, each with its own breakdown signed off by the owner. Milestone 13 comes after both tracks. One exception, decided by the owner on 2026-12-25: milestone 5 became current beside milestone 4, whose GPU tasks wait for January, when the Modal workspace's monthly credit renews. Milestone 5 is built GPU-free first, against the simulator, and its GPU runs follow milestone 4's engines; it still closes after milestone 4. Three milestones were then current: 4 and 5 on track B, 9 on track A. A second exception, decided by the owner the same day: GPU work waits for January and everything else goes ahead now, so milestone 6 also became current, built GPU-free first against the simulator, with its spending tasks after milestones 4 and 5's January runs (in February if the guard has no room). It closes after milestones 4 and 5. Four milestones were then current: 4, 5 and 6 on track B, 9 on track A. A third exception, decided by the owner on 2026-12-25 too: milestone 12's breakdown was written while milestone 9 closed, so that track A does not wait, which made milestone 12 current beside milestone 9. Its tasks start once milestone 9 closes, except those that need nothing from milestone 9's tasks 9.5–9.8, and its exit evidence against the Modal target waits for milestone 6 ([the milestone 12 breakdown](milestone-12-gateway.md)). Five milestones were then current: 4, 5 and 6 on track B, 9 and 12 on track A. Milestone 9 is complete as of 2026-12-26, which leaves four current: 4, 5 and 6 on track B, 12 on track A. On 2026-12-27 the owner added milestone 14, an app, whose [breakdown](milestone-14-app.md) puts it after milestone 12 on track A, before milestone 13. It needs no GPU and nothing from milestone 12, whose last tasks wait for January, so it becomes current beside it once the owner has agreed that breakdown: a fourth exception. The same day the owner added milestone 15, a study of typed decisions, whose [breakdown](milestone-15-decisions.md) puts it after milestone 14 on track A, before milestone 13. It needs neither a GPU nor anything from the milestones still open, so it became current beside them the same day, once the owner had agreed that breakdown: a fifth exception. On 2026-12-28 the work of milestone 4 was done; it closes, as D29 has it, once `v0.7.0` is tagged. On 2026-12-29 the owner added milestone 16, a LangChain integration, whose [breakdown](milestone-16-langchain.md) puts it after milestone 15 on track A, before milestone 13. It needs no GPU and nothing from the milestones still open but the findings of #346, so it becomes current beside them once the owner has agreed that breakdown: a sixth exception. Milestone 16 is complete as of 2026-12-30, with `v0.8.0`. The same day the owner added milestone 18, the details of a document, whose [breakdown](milestone-18-details.md) puts it after milestone 16 on track A, before milestone 13. It needs no GPU and nothing from the milestones still open, so it became current beside them: a seventh exception. The number 17 is kept for a milestone whose breakdown is not written yet.

Terms in **bold** are defined in `GLOSSARY.md`. "Ref. week" is the reference course week a milestone corresponds to. Defect IDs refer to `plans/00-reference-analysis.md`, section 5.

| # | Milestone | Ref. week | Real GPU |
|---|---|---|---|
| 1 | Foundation | — | No |
| 2 | Contracts | — | No |
| 3 | Pipeline | 2 | No |
| 4 | Inference on Modal | 3 | Yes, about $5–10 |
| 5 | Evaluation harness | — | Yes, about $10–20 |
| 6 | Modal target | 5 | About $2 |
| 7 | Rust API | 4 | No |
| 8 | Worker | 5 | No |
| 9 | Kubernetes target and autoscaling | 1, 5 | No |
| 10 | Benchmark campaign | — | Yes, about $40–60 |
| 11 | Efficiency and accuracy experiments | 3 | Yes, about $15–30 |
| 12 | Gateway and MCP tool | 6 | No |
| 13 | Showcase | — | No |
| 14 | App | — | No |
| 15 | Decisions | — | No |
| 16 | LangChain integration | — | No |
| 18 | Details | — | No |

---

## 1. Foundation

**Goal.** A repository where nothing can reach `main` without passing checks.

**Scope.** Licence and credits; directory layout; Python and Rust workspaces with one trivial tested unit each; `just` recipes; CI for lint, type-check and tests in both languages; pre-commit, secret scanning, dependency updates; pull-request and issue templates; branch protection; release automation.

**Exit evidence.** CI green on `main`; a pull request with a failing check cannot merge; `just check` passes locally; `v0.1.0` tagged.

**Fixes.** Q1, Q2 (the reference has no tests, CI or lint).

## 2. Contracts

**Goal.** The interfaces everything else is built against, fixed and tested before any implementation exists.

**Scope.** The HTTP **contract** as an OpenAPI document (submit a **document**, read a **job**); the output schema for **elements** as JSON Schema, versioned; a typed client for an OpenAI-compatible **engine**; the **simulator** wired into tests; a contract test suite that can be pointed at any base URL.

**Exit evidence.** The contract test suite runs in CI against a minimal in-memory implementation; the engine client is tested against the simulator, including error and timeout paths.

**To verify first.** Whether `llm-d-inference-sim` exposes the vLLM queue metrics autoscaling needs and accepts image inputs. If not, write a small simulator of our own.

## 3. Pipeline

**Goal.** A document becomes Markdown and elements, with no GPU involved.

**Scope.** Rasterising; **page triage** as a step (initially sending every page onward); **layout detection** with PP-DocLayoutV3 running on CPU; cropping **regions**; concurrent **recognition** through the engine client; assembly into elements and Markdown; per-region failure reporting; a command-line entry point. Both **two-stage** and **single-stage** shapes are supported by the same interface.

**Exit evidence.** `parse <file>` produces schema-valid output against the simulator; a failed region is reported as failed, never as empty success; golden-file tests cover assembly.

**Fixes.** R7, R8, R9, P1, P2, P4, S3.

## 4. Inference on Modal

**Goal.** Real recognisers behind real engines, at zero cost when idle.

**Scope.** vLLM serving GLM-OCR and Qwen 3.5 4B on Modal; SGLang serving GLM-OCR; weights on a Modal Volume, downloaded once at pinned revisions with checksums; scale to zero; proxy authentication; a budget guard that refuses to start when the month's spend is near the cap. Optional, and spending nothing: a smoke test of the pipeline on an Apple-silicon Mac through a local engine, which is never a measurement and not part of the exit evidence.

**Exit evidence.** The pipeline's command line returns real Markdown through Modal; a recorded cold-start timeline (container start, weights load, first token) for each engine.

**Fixes.** S1, S6, P5.

**Work done** (2026-12-28); the milestone closes with `v0.7.0`. `avikala parse` returns Markdown through Modal from all three engines, and each engine has three [recorded cold starts](../docs/modal.md#cold-starts-and-spend); [the breakdown](milestone-04-inference-on-modal.md) gives each task's pull request.

## 5. Evaluation harness

**Goal.** Numbers we can defend.

**Scope.** Runners for OmniDocBench and olmOCR-bench that call their official scorers; a throughput and cost runner (pages per second, latency percentiles, **cost per 1,000 pages**); result files in a stable format; chart generation from result files; the docs site skeleton with a benchmark page.

**Exit evidence.** The harness reproduces one published score for the GLM-OCR SDK **baseline** within a stated tolerance; our pipeline with the same recogniser matches that baseline's quality; the first accuracy-versus-cost chart is generated from committed result files.

**Fixes.** Q5.

## 6. Modal target

**Goal.** The whole submit-and-poll service, deployable with one command.

**Scope.** A small Python application exposing the contract on Modal, using Modal's function calls for job delivery (spawn a call, then poll its result) and Modal's autoscaler; result storage with expiry; proxy authentication.

**Exit evidence.** The contract test suite passes against the deployed Modal target; cold start measured end to end.

## 7. Rust API

**Goal.** The Kubernetes target's front door.

**Scope.** An Axum service implementing the contract; Redis Streams for **job** delivery; the storage interface with its Redis backend; pooled connections; input validation by file signature, size and page count; health checks that reflect Redis.

**Exit evidence.** The contract test suite passes locally against the API with a stand-in worker; a status read is shown not to touch the payload.

**Fixes.** R3, R4 (in part), R5, R6, R7.

## 8. Worker

**Goal.** No job is ever lost.

**Scope.** A Python service that consumes the stream through a consumer group, runs the pipeline, acknowledges on completion, reclaims jobs from dead workers, dead-letters after repeated failure, isolates failures per job, and shuts down gracefully.

**Exit evidence.** A test that kills a worker mid-job and shows the job completing on another worker; a poisoned job reaches the dead-letter stream without blocking others.

**Fixes.** R1, R2, R10.

## 9. Kubernetes target and autoscaling

**Goal.** Scale from zero and back, proven without a GPU.

**Scope.** Kustomize base and overlays; KEDA scaling the worker on the jobs unfinished (the job stream's length) and the engine on a signal that exists at zero replicas; metrics scraping configured; fake GPUs on kind so scheduling, taints and tolerations are exercised; the simulator as engine; non-root containers, probes, pinned images, Redis with persistence and authentication; default-deny network policies.

**Exit evidence.** A CI job on kind that submits jobs to an idle cluster and asserts replicas go 0 → N → 0 with every job completed; dashboards committed.

**Complete** (2026-12-26). The engine on kind is the simulator and the GPUs are fake; no real engine or GPU ran. The evidence is [from zero and back](../docs/kubernetes.md#from-zero-and-back) and the [dashboards](../docs/kubernetes.md#dashboards); [the breakdown](milestone-09-kubernetes.md) gives each task's pull request.

**Fixes.** A1–A5, R4, S2 (in part), S6.

## 10. Benchmark campaign

**Goal.** The accuracy-versus-cost chart.

**Scope.** Tier-1 recognisers on vLLM; GLM-OCR and PaddleOCR-VL-1.8 (in place of 1.6 since 2026-12-28) on SGLang as well; the six open-source toolkits on the same GPU; the four hosted services on the 500-page subset; our own document set. Tier 2 if budget remains.

**Exit evidence.** A published benchmark page where every figure links to its result file, configuration and command; provider terms re-read and recorded before publication.

## 11. Efficiency and accuracy experiments

**Goal.** Move our point on the chart, and show how far.

**Scope.** The digital-page path; serving experiments reproduced from the reference's claims (speculative decoding, token budgets, concurrency), each with a before and after; then the training-free techniques chosen from milestone 10's error breakdown.

**Exit evidence.** One short write-up per experiment with its measured effect, including experiments that did not help.

**Fixes.** P3, P5.

## 12. Gateway and MCP tool

**Goal.** A safe perimeter and an agent-facing interface.

**Scope.** Envoy Gateway with API keys and rate limiting; the gateway's own network-policy rules, which narrow the API's ingress to the gateway; the stdio MCP tool `parse_document`, confined to a workspace folder, with size and type checks and a timeout that tolerates a cold start.

**Exit evidence.** CI shows unauthenticated and over-limit calls rejected; an agent parses a local file through the tool against each target.

**Fixes.** S2, S4, S5.

## 13. Showcase

**Goal.** A front page that earns a second look.

**Scope.** The README with animated diagrams and charts generated from source; the docs site completed; defect reports to the reference repository; `v1.0.0`.

**Exit evidence.** Every figure in the README traces to a result file; every visual rebuilds from a command.

## 14. App

**Goal.** Anybody can try the reader on a document of their own, see where it may be wrong, and put it right.

**Scope.** A web **app** on one's own computer, where no document leaves the machine: a document's pages appear as they are read; the page beside what was read, each showing the place of the other; failed and doubtful parts marked with the reason, stepped through and corrected, with the corrections kept apart from the result; the numbers that do not add up; download as Excel, Markdown or JSON. Then a public demo of sample documents read beforehand, as static files. A clickable design comes first, and nothing else is built until the owner has answered it. The number does not give the order: milestone 14 comes before milestone 13.

**Exit evidence.** With the network off, a browser test drops in a document, sees it read, goes through every mark by keyboard, corrects one and downloads the result, and records that nothing was asked of another host; a document of 500 pages stays smooth; WCAG 2.2 AA in light and dark. The demo is built; publishing it is the owner's decision, after #239, #240 and the choice of the default **recogniser** (#244).

## 15. Decisions

**Goal.** Know, by fair tests, where a small **decision** makes the reader better, and build only those that do.

**Scope.** Typed questions about a page, a region or a table, each answered by a plain rule, by a small decision model on one's own machine, or by both: the kind of document and table, a table that goes on over the page, a title or a running header, text that is garbled, the script, whether a reading is right. A test bench that chooses, calibrates and tests on separate parts, cut-offs chosen with a guarantee, and bars fixed in advance. A **cascade** that reads again only what is doubtful, if a perfect choice between recognisers would win enough to be worth trying. An ablation study. Then the winners, in the pipeline. The number does not give the order: milestone 15 comes before milestone 13.

**Exit evidence.** For every decision tried, the rule and the best model on data not used to set them up, with intervals, the share confidently wrong and the time; the ablation table; with no decision switched on, requests and results byte-identical to before. Evidence that a part does not help closes that part.

## 16. LangChain integration

**Goal.** An application built on LangChain reads a document in one line, names the page an answer comes from, and can say what was not read on it.

**Scope.** A package of its own, `langchain-avikala`, with one document loader: the whole **document**, a piece for each **page** or one for each **element**; read on one's own computer or through a **target**; each piece with its source, page, place and type, and with what failed, what a check doubts and whether the checks ran. An example that answers questions about a PDF with the page, and needs no key. Released in step with the other packages. The number does not give the order: milestone 16 comes before milestone 13.

**Exit evidence.** From the built package, in an empty environment, a document is loaded in each mode; every failed element and **finding** is counted in the metadata and named by a piece in element mode, every unfinished check is named, and a vector store keeps all of it as it is; a second load adds nothing; the example names its page; no engine is left running however a load ends.

**Complete** (2026-12-30), released as `v0.8.1`; `v0.8.0` was tagged and not published to PyPI. The package's tests are the evidence, with `just packages` on the built wheel and one load with the real engine, recorded in [pull request #364](https://github.com/dahara-ai-labs/avikala/pull/364).

## 18. Details

**Goal.** A program can ask what a document states, and filter by it without hiding the document it needs.

**Scope.** Dates, numbers that carry a check digit, web and e-mail addresses, the script of each part and counts, taken out of a finished result with their places and how sure each is; a command; flat facts for filtering; the same as metadata of the LangChain loader. Values known to be personal, such as a labelled birth date, are left out unless asked for; a date can be somebody's birth date where nothing near says so. No model. The number does not give the order: milestone 18 comes before milestone 13.

**Exit evidence.** A judgement on documents made by somebody who has not seen the rules, with bars fixed beforehand; a kind that gives false values is dropped.

**So far** (2027-01-02): tasks 18.1 to 18.3 are done; [the breakdown](milestone-18-details.md) lists them. The kind of a document is there as a command; that the LangChain loader gives it by itself ([#396](https://github.com/dahara-ai-labs/avikala/issues/396)) is open, and so is reading QR codes and barcodes ([#380](https://github.com/dahara-ai-labs/avikala/issues/380)).

---

## Optional work

Decided after milestone 10: a niche fine-tune, and a real-GPU run of the Kubernetes target on a hyperscaler.
