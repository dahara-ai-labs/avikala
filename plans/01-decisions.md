# Settled decisions

| | |
|---|---|
| Version | v1.7 — 2026-12-28 (the product is named Avikala: D1, ADR 0014). v1.6 — 2026-12-27 (the app: D35, and JavaScript for its pages in D11 and D30). v1.5 — 2026-12-27 (D21: techniques without training may also be chosen after local trials). v1.4 — 2026-12-26 (D17: the launcher's deployed session may deploy a commit on `main`) |
| Source | Three rounds of design review with the project owner, 2026-11-15 to 2026-11-16 |
| Status | Every row is agreed. Changing one is the owner's call: raise it, then update this file and bump the version. |

Terms in **bold** are defined in `GLOSSARY.md`. Defect IDs (R1, A2, …) refer to `plans/00-reference-analysis.md`, section 5.

## Identity and scope

| ID | Decision |
|---|---|
| D1 | A new repository, public from the first commit: `slm-ocr-pipeline` at first, `avikala` since the project was renamed Avikala on 2026-12-28 (`docs/adr/0014-the-product-is-named-avikala.md`). Created under `sourav-dhar`; the owner moved it to the `daharalabs` organisation (recorded 2026-12-23), and the old address redirects. The organisation was renamed `dahara-ai-labs` on 2027-01-01; a UUID namespace in `langchain-avikala` keeps the old address, so that the IDs of stored pieces do not change. Apache-2.0. The README and `NOTICE` credit the **reference** course. The reference clone stays read-only. |
| D2 | Follow the reference's architecture and incremental path, but build each piece correctly the first time. Each deliberate deviation is recorded. A few performance settings are reproduced first only so a before/after can be shown. |
| D3 | Headline claim and what we do not chase: see `docs/adr/0004-compete-on-accuracy-versus-cost.md`. |
| D4 | Licences and comparison terms: see `docs/adr/0005-licence-and-terms-constraints.md`. |

## Architecture

| ID | Decision |
|---|---|
| D5 | Two **targets** behind one **contract**: see `docs/adr/0001-two-targets-one-contract.md`. |
| D6 | We own the **pipeline**; the GLM-OCR SDK is a **baseline** only: see `docs/adr/0002-own-pipeline-not-glm-ocr-sdk.md`. |
| D7 | **Job** delivery on Kubernetes: see `docs/adr/0003-redis-streams-for-job-delivery.md`. Fixes R1, R2. |
| D8 | **Document** bytes sit behind a storage interface. First backend: raw binary in Redis with a 10 MB cap and an expiry on every key; reading a job's status never touches the payload. An S3-compatible backend comes later. Fixes R3, R5. |
| D9 | **Page triage** is a pipeline step from the first version. The path that reads **digital pages** directly is built right after baseline numbers exist. |
| D10 | Output is Markdown plus versioned **element**-level JSON: type, page, bounding box, reading order, text, and confidence where the **recogniser** provides it. |
| D11 | Languages: Rust for the Kubernetes target's API, Python for the pipeline, worker, Modal target and tooling, JavaScript for the app's pages, in the browser only. |

## Recognisers and engines

| ID | Decision |
|---|---|
| D12 | Tier 1, measured in full: Qwen 3.5 4B (the reference's choice, as **baseline**), GLM-OCR, PaddleOCR-VL-1.8 (in place of 1.6, agreed by the owner on 2026-12-28), OvisOCR2. The default **recogniser** is PaddleOCR-VL-1.8, chosen by the owner on 2026-12-27 and run on a GPU the same day (UTC); GLM-OCR stays a choice: see `docs/adr/0013-paddleocr-vl-1-8-is-the-default-recogniser.md`. |
| D13 | Tier 2, only if budget remains: MiniCPM-OCR 1.0, LightOnOCR-3 0.8B, Unlimited-OCR-2, Qwen 3.5 2B. Plus one classical CPU method as a floor. |
| D14 | **Engines**: vLLM for every recogniser; SGLang additionally for GLM-OCR and PaddleOCR-VL-1.8 only (1.8 in place of 1.6, agreed by the owner on 2026-12-28). |
| D15 | GPU-free development and CI use a **simulator** in place of an engine. |

## Money

| ID | Decision |
|---|---|
| D16 | Modal is the only GPU cloud. Workspace budget $50 per month. No GPU container is ever kept warm. Expected total for the project: roughly $80–130 before free credits. |
| D17 | CI runs everything GPU-free automatically. GPU **benchmarks** run only on a manual trigger behind a budget check. A Modal deployment that outlives the session that made it is made only from a release tag, with the owner's approval. The launcher's deployed session, which stops the app and deletes its stored jobs before it ends, may deploy a commit on `main`, with the owner's approval in that session. (Reworded by the owner on 2026-12-26: [milestone 6](milestone-06-modal-target.md), owner question 1.) |

## Evaluation

| ID | Decision |
|---|---|
| D18 | **Benchmarks**: OmniDocBench v1.6 and olmOCR-bench with their official scorers, plus 50–100 permissively licensed documents of our own that include **digital pages**. The harness is trusted only after it reproduces one published score. |
| D19 | Open-source comparison on the same GPU: Docling, MinerU, Marker, olmOCR, the PaddleOCR-VL pipeline, the GLM-OCR SDK. |
| D20 | Hosted comparison: Mistral OCR, Azure Document Intelligence, Google Document AI and AWS Textract on a 500-page subset, capped at $25. Each provider's terms are re-read before publishing. |
| D21 | Techniques that need no training are chosen after results that show where errors are: the baseline's, or those of trials on a developer's machine with bars fixed in advance (milestone 15). No model training in the first version. |

## Operations

| ID | Decision |
|---|---|
| D22 | Kubernetes perimeter: Envoy Gateway (Gateway API) for API keys and rate limiting, with default-deny network policies inside the cluster. Modal uses its built-in proxy authentication. Fixes S2, S4. |
| D23 | Agent access: one local (stdio) MCP tool, `parse_document`, confined to a workspace folder and able to point at either **target**. |
| D24 | Observability in the first version: Prometheus metrics per pipeline stage, Grafana dashboards kept in the repository, structured logs carrying the job ID. Fixes A1. |
| D35 | People's access: a web app, first on one's own computer over the library, then a public demo of documents read beforehand. It has a local server and an interface of its own; the contract does not change for it. |
| D36 | Access from LangChain: a document loader in a package of its own, `langchain-avikala`, on `langchain-core` alone. |

## Process

| ID | Decision |
|---|---|
| D25 | Protected `main`; short-lived branches; every change through a pull request with required CI; Conventional Commits; squash merge. |
| D26 | Review happens in a different working session from the one that wrote the code, posted as inline pull-request comments. The owner merges. |
| D27 | Commits and pull requests carry no tool-attribution lines. |
| D28 | Work is tracked as GitHub issues grouped into milestones. Plans live in `plans/`, decision records in `docs/adr/`. |
| D29 | A milestone is done when tests are green, docs are updated, every deviation from the reference is recorded, evidence is captured, and a release is tagged. |
| D30 | Tooling: Python 3.12 with uv, ruff, pyright, pytest; Rust with clippy and rustfmt; `just` as the task runner. The app's JavaScript is type-checked by TypeScript, formatted by Biome, tested by Node's own runner; needed to change the app, not to run it. |
| D31 | Every README visual is generated from source kept in the repository. A GitHub Pages site (MkDocs Material) hosts a benchmark page generated from result files. |
| D32 | Verified defects are reported to the reference repository with reproductions. Each report is drafted for the owner's approval before posting. |
| D33 | `CLAUDE.md` is committed to the public repository alongside the plans, glossary and decision records. Machine-specific notes stay in the untracked `CLAUDE.local.md`. |
| D34 | Every deliberate deviation from the **reference** is recorded in one register, `docs/deviations.md`, in the same pull request that introduces it, or that settles it as a decision. Decision records in `docs/adr/` stay for the choices that are hard to reverse, surprising and a real trade-off. |

## Deliberately left open

| Item | Decide when |
|---|---|
| A niche fine-tune (which language, script or document type, if any) | After milestone 10 shows where recognisers are weak |
| A real-GPU Kubernetes run on a hyperscaler | After milestone 10, if budget remains |
| Distributed tracing | After milestone 9 |
| When the S3-compatible storage backend lands | When a job needs more than 10 MB |
| Which training-free techniques to build beyond the digital-page path and the decisions of milestone 15 | After milestone 10 |
