# Recipes run under sh on Linux and macOS and under PowerShell on Windows, so
# each line is a plain command that both shells accept. Python tools run through
# `uv run --locked` and every Cargo command that resolves dependencies runs with
# `--locked` (`cargo fmt` takes no such flag and leaves Cargo.lock alone), so a
# stale uv.lock or Cargo.lock fails the recipe instead of being rewritten.

set windows-shell := ["powershell.exe", "-NoLogo", "-NoProfile", "-Command"]

# Playwright's installer removes builds that it takes to be unused, those that
# another environment pins included; the app's tests and olmOCR-bench's scorer
# pin different ones.
export PLAYWRIGHT_SKIP_BROWSER_GC := "1"

# List the recipes
default:
    @just --list

# Rewrite files: sort imports and format Python, format Rust
fmt:
    uv run --locked ruff check --select I --fix
    uv run --locked ruff format
    cargo fmt --all

# Check lint and formatting in both languages without changing tracked files
lint: lint-python lint-rust

# Lint the Python code and check its formatting
lint-python:
    uv run --locked ruff check
    uv run --locked ruff format --check

# Check the Rust formatting, then run clippy with warnings denied
lint-rust:
    cargo fmt --all --check
    cargo clippy --workspace --all-targets --locked -- -D warnings

# Type-check Python in strict mode (Rust is type-checked by clippy and test)
typecheck:
    uv run --locked pyright

# Copy LICENSE and NOTICE into each published package, after a change to one
licences:
    uv run --locked python scripts/packages.py licences

# Build the published packages into dist/, check every file in them, and install
# and run the wheels outside the workspace (docs/publishing.md). Publishes
# nothing
packages:
    uv run --locked python scripts/packages.py build dist
    uv run --locked python scripts/packages.py install dist

# Run the tests in both languages
test: test-python test-rust

# Run the Python tests with a coverage report
test-python:
    uv run --locked pytest

# Run the MCP tool's tests alone, with full coverage of its package required, as
# CI's mcp jobs do on each system
test-mcp $AVIKALA_MCP_OTHER_SYSTEM=(if os_family() == "windows" { "posix" } else { "windows" }):
    uv run --locked pytest clients/mcp/tests --cov-config=clients/mcp/coverage.toml

# Run the LangChain loader's tests alone, as CI's mcp job does on Windows, where
# those that need the local engine are skipped
test-langchain:
    uv run --locked pytest clients/langchain/tests --no-cov

# Install the vector stores that need no server in an environment of their own,
# and run the filters of docs/langchain.md in them
test-langchain-stores $AVIKALA_REQUIRE_STORES="1":
    uv sync --project clients/langchain/stores --locked
    uv run --locked pytest clients/langchain/tests/test_langchain_stores.py --no-cov

# Run the tests of how the LangChain loader's local engine ends, which CI's mcp
# job runs on macOS too, where alone the local engine runs
test-langchain-engine:
    uv run --locked pytest clients/langchain/tests/test_langchain_engine.py --no-cov

# Run the LangChain loader against three running servers, one whose jobs end
# succeeded, one partial and one failed, counting the jobs of the first by its
# metrics, as CI's contract-api job does with the Rust API and the worker
test-langchain-target $AVIKALA_TEST_SERVER_SUCCEEDED $AVIKALA_TEST_SERVER_PARTIAL $AVIKALA_TEST_SERVER_FAILED $AVIKALA_TEST_SERVER_METRICS $AVIKALA_REQUIRE_SERVERS="1":
    uv run --locked pytest clients/langchain/tests/test_langchain_target.py --no-cov

# Run the worker's tests alone, as CI's worker job does (needs Docker)
test-worker:
    uv run --locked pytest services/worker/tests

# Run the Rust tests, with the Python environment's checker on PATH
test-rust:
    uv run --locked cargo test --workspace --locked

# Run every check in both languages; changes no tracked files
check: check-python check-rust

# The Python half of check, which CI runs as four shards of test-python
check-python: lint-python typecheck test-python

# The Rust half of check, run by CI's Rust job
check-rust: lint-rust test-rust

# Run the hooks (they can rewrite files), then scan HEAD's history for secrets
hooks:
    uv run --locked pre-commit run --all-files --show-diff-on-failure
    uv run --locked pre-commit run --hook-stage manual gitleaks-history --all-files

# Parse the worst documents under the worker's default bounds, against the
# simulator, and print what each takes (needs Docker and the weights; minutes)
parse-limits $AVIKALA_MEASURE_PARSE="1":
    uv run --locked pytest services/worker/tests/test_parse_job_limits.py --no-cov

# Download the layout model's weights and check them (needed by some tests)
fetch-models:
    uv run --locked avikala models fetch

# Download a benchmark's dataset (omnidocbench or olmocrbench), or the SDK
# baseline's layout model (glmocr-layout), and check it
bench-fetch benchmark:
    uv run --locked avikala-bench fetch {{benchmark}}

# Run a system on a benchmark and score it, for example
# `just bench-run omnidocbench avikala --engine engine.json` (docs/benchmarks.md)
bench-run benchmark system *options:
    uv run --locked avikala-bench {{benchmark}} --system {{system}} {{options}}

# Measure a system's throughput and engine cost (avikala or glmocr), for example
# `just bench-throughput avikala --engine engine.json --max-num-seqs 128`
bench-throughput system *options:
    uv run --locked avikala-bench throughput --system {{system}} {{options}}

# Install the scorers' isolated environments, under benchmarks/envs/
bench-envs:
    uv sync --project benchmarks/envs/omnidocbench --locked
    uv sync --project benchmarks/envs/olmocrbench --locked
    uv sync --project benchmarks/envs/glmocr --locked

# A run on olmOCR-bench's own tests needs it, as do the scorer's tests that
# add math tests to the fixture; on Linux, `playwright install-deps chromium`
# also installs its system libraries.
# Download the browser that olmOCR-bench's math tests render equations in
bench-chromium:
    uv run --project benchmarks/envs/olmocrbench --locked playwright install --only-shell chromium

# Run the fixtures through the official scorers and the SDK baseline, as CI's
# benchmarks job does (needs `just bench-envs`, and Docker and both layout
# models' weights for the runs)
test-scorers:
    uv run --locked pytest benchmarks/tests -m scorer --no-cov

# Open the app: a web app over the pipeline, served to this computer alone
# (docs/app.md)
app *options:
    @uv run --locked avikala app {{options}}

# The types, format, lint and Node's tests of the app's browser code; needs Node.
# Running the app needs none of it.
check-app:
    npm --prefix clients/app ci --ignore-scripts --no-audit --no-fund
    npm --prefix clients/app run check

# Download the browsers that the app's tests drive, at the builds of the pinned
# Playwright: of Chromium only the headless shell, as the full build carries a
# part whose licence does not allow its use (ADR 0005). On Linux, `--with-deps`
# also installs their libraries.
app-browsers *options="chromium webkit firefox":
    uv run --locked playwright install --only-shell {{options}}

# Run the app's tests, in browsers too, as CI's app job does in parts (needs
# `just app-browsers`; AVIKALA_APP_BROWSERS names fewer)
test-app $AVIKALA_REQUIRE_BROWSERS="1":
    uv run --locked pytest clients/app/tests --no-cov

# The app's tests outside a browser, one part of CI's app job
test-app-outside:
    uv run --locked pytest clients/app/tests --ignore=clients/app/tests/browser --no-cov

# The app's tests in the browsers that AVIKALA_APP_BROWSERS names, the other
# parts of that job
test-app-browsers $AVIKALA_REQUIRE_BROWSERS="1":
    uv run --locked pytest clients/app/tests/browser --no-cov

# The app's journey, with the engine and the browser, in a network namespace that
# has only a loopback interface; Linux (needs `just app-browsers chromium` and
# `just fetch-models`)
test-app-loopback $AVIKALA_APP_BROWSERS="chromium" $AVIKALA_REQUIRE_BROWSERS="1" $AVIKALA_REQUIRE_LAYOUT_MODEL="1" $AVIKALA_REQUIRE_LOOPBACK_ONLY="1":
    unshare --user --map-root-user --net sh -c 'ip link set lo up && exec uv run --locked --offline pytest clients/app/tests/browser/test_app_browser_journey.py --no-cov'

# Run a pinned local engine for a recogniser profile on a Mac; not a benchmark
mac-engine profile:
    @uv run --locked python scripts/mac_engine.py {{profile}}

# Run the Modal target for one session, `vllm-paddleocr-vl-1.8`, `vllm-glm-ocr`
# or `simulator`, and stop it at its limit; it spends (docs/modal.md, Sessions
# of the Modal target)
modal-target engine *options:
    @uv run --locked python scripts/modal_target.py {{engine}} {{options}}

# Serve one engine for one session, such as `vllm-glm-ocr`, and stop it at its
# limit or on Ctrl-C; it spends (docs/modal-session.md)
modal-engine engine *options:
    @uv run --locked python scripts/modal_engine.py serve {{engine}} {{options}}

# The whole paid session of one engine: checks, cold starts, parses and
# observations, then the stop. It spends, but with --dry-run (docs/modal-session.md)
modal-session engine *options:
    @uv run --locked python scripts/modal_engine.py session {{engine}} {{options}}

# Record one cold start of an engine that `just modal-engine` serves, starting
# only if no container of its app runs; the run itself is paid for
modal-cold-start engine *options:
    @uv run --locked python -m avikala_modal.engine_cold_start {{engine}} {{options}}

# Download every recogniser's weights onto the Modal Volume and check them, in
# one session of at most 15 minutes; it spends (docs/modal.md, The weights)
modal-weights:
    @uv run --locked python -m avikala_modal.weights_session

# Print this month's spend on Modal and what the budget guard allows (spends nothing)
modal-spend *options:
    @uv run --locked python -m avikala_modal.spend {{options}}

# Build the API's and the worker's images for this machine from docker-bake.hcl,
# tagged with the commit; none is pushed (needs Docker with Buildx)
images *options:
    @uv run --locked python scripts/images.py build {{options}}

# Check the images `just images` built: the user, a read-only root, what they
# hold, that the API serves and the worker passes its check
test-images $AVIKALA_TEST_IMAGES="1":
    uv run --locked pytest deploy/tests/test_images.py --no-cov

# Print each image's size
image-sizes:
    @uv run --locked python scripts/images.py sizes

# Time one check of a document in the API's image, with and without compiled
# bytecode
image-check-cost:
    @uv run --locked python scripts/images.py check-cost

# The Modal target's two images are built by Modal; these build them with Docker
# from the same steps, without Modal (docs/modal.md).

# Build the Modal target's images for this machine (needs Docker and just
# fetch-models); none is pushed
modal-images:
    @uv run --locked python scripts/modal_images.py build

# Check the images `just modal-images` built: the checker, the parse process's
# check, the simulator and what it is built from
test-modal-images $AVIKALA_TEST_MODAL_IMAGES="1":
    uv run --locked pytest targets/modal/tests/test_modal_images.py --no-cov

# Write the third-party packages of the Modal target's image from uv.lock
modal-target-requirements:
    @uv run --locked python scripts/modal_images.py requirements

# Run the engine simulator in the foreground (needs Docker)
sim:
    docker compose up

# Run the job store's server, Valkey, in the foreground (needs Docker)
valkey:
    docker compose --profile valkey up valkey

# The kind cluster of deploy/ (docs/kubernetes.md); each recipe needs Docker, and
# downloads the pinned kind and kubectl once.

# Create the kind cluster, its local registry and its platform
kind-up:
    uv run --locked --directory deploy python -m avikala_kube up

# Write the job store's passwords and users, and the gateway's certificate and
# test keys, into files that git ignores
kind-secrets:
    uv run --locked --directory deploy python -m avikala_kube secrets

# Build the images, load them into the kind cluster and apply the kind overlay
# (needs just kind-up and kind-secrets)
kind-deploy:
    uv run --locked --directory deploy python -m avikala_kube deploy

# Run the tests on the kind cluster, which change its job store
kind-test $AVIKALA_REQUIRE_KIND="1":
    uv run --locked pytest deploy/tests -m kubernetes --no-cov

# Measure the job store on the kind cluster; it empties it and stops the workers
# while it runs (docs/kubernetes.md)
kind-measure:
    uv run --locked --directory deploy python -m avikala_kube measure

# Write the Grafana dashboards of deploy/dashboards/ from their source
dashboards:
    uv run --locked --directory deploy python -m avikala_kube dashboards

# Delete the kind cluster; with --all, the local registry and the network too
kind-down *options:
    uv run --locked --directory deploy python -m avikala_kube down {{options}}

# The API's limits on unfinished jobs and submissions here fit the 512 MiB of
# `just valkey` with results of up to 2 MiB (docs/job-store.md, Memory); a
# variable that is already set is kept.

# Run the API in the foreground, with the checker on PATH (its job store: just valkey)
serve-api $API_MAX_UNFINISHED=env("API_MAX_UNFINISHED", "32") $API_MAX_SUBMISSIONS=env("API_MAX_SUBMISSIONS", "8"):
    uv run --locked cargo run --locked -p avikala-api

# The worker's engine here is the simulator (just sim), and its results are kept
# to the 2 MiB that `just serve-api`'s limits on unfinished jobs are chosen for.

# Run the worker in the foreground (its job store: just valkey; its engine: just sim)
worker $AVIKALA_ENGINE_URL=env("AVIKALA_ENGINE_URL", "http://127.0.0.1:18000") $AVIKALA_MODEL=env("AVIKALA_MODEL", "test/recogniser") $AVIKALA_PROFILE=env("AVIKALA_PROFILE", "glm-ocr") $WORKER_MAX_RESULT_BYTES=env("WORKER_MAX_RESULT_BYTES", "2097152"):
    uv run --locked avikala-worker

# Run the in-memory implementation of the contract in the foreground
serve-memory *options:
    uv run --locked python -m avikala_contract.memory {{options}}

# The Modal target's application, its store in memory and its parses run in the
# same process, with the simulator as the engine (just sim; just fetch-models);
# spends nothing and uses nothing of Modal.

# Serve the Modal target's application in the foreground
serve-modal-local *options:
    @uv run --locked python -m avikala_modal.target.local {{options}}

# Record one cold start of the Modal target, end to end, starting only if no
# container of its app runs (docs/modal.md); the run itself is paid for
modal-target-cold-start base-url *options:
    @uv run --locked python -m avikala_modal.target.recorder {{base-url}} {{options}}

# Run the stand-in worker in the foreground (its job store: just valkey)
standin-worker *options:
    @uv run --locked python -m avikala_contract.standin {{options}}

# Run the contract suite against the target at base-url
contract base-url *options:
    @uv run --locked pytest contract-suite/src/avikala_contract/suite --no-cov --base-url {{base-url}} {{options}}

# Send requests generated from the OpenAPI document to the target at base-url
schemathesis base-url *options:
    @uv run --locked schemathesis --config-file contract-suite/schemathesis.toml run contracts/openapi.yaml --url {{base-url}} {{options}}

# Check an annotated release tag, as the release workflow does, and print its title
check-release tag:
    uv run --locked python scripts/release_check.py {{tag}}

# Preview the release notes for the commits since the last tag
release-notes:
    uv run --locked git-cliff --unreleased --strip all

# Rebuild the README's figures and generated text from their sources; see docs/assets/README.md
readme-figures:
    uv run --locked python docs/assets/readme_assets.py

# Record the README's terminals with the release installed in `bin` (needs vhs and gifsicle)
readme-recordings bin:
    uv run --locked python docs/assets/recordings/terminal.py setup parse mcp --bin "{{bin}}"

# Write the failure set's pages and their answers into a folder
# (docs/failure-set.md)
failures-make directory:
    uv run --locked avikala-bench failures make {{directory}}

# Score a reader's outputs of those pages; no reader is run (docs/failure-set.md)
failures-score directory *options:
    @uv run --locked avikala-bench failures score {{directory}} {{options}}

# Draw the accuracy-versus-cost chart and the benchmark page from results/
bench-chart:
    uv run --locked avikala-bench charts

# Build the docs site into site/, strictly: a broken link, a page the navigation
# leaves out or a load from another host fails it
docs-build:
    uv run --locked python scripts/docs_site.py

# Serve the docs site on http://127.0.0.1:8000, rebuilt as its sources change
docs-serve *options:
    uv run --locked mkdocs serve {{options}}

# Check the figures, the benchmark page and the README's text, logos, tapes and links
readme-check:
    uv run --locked python docs/assets/readme_assets.py --check
