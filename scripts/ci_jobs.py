"""Which of CI's jobs a change has to run, and whether the run passed.

    python3 scripts/ci_jobs.py decide   writes a line for each decision
    python3 scripts/ci_jobs.py gate     fails unless every job ended as it should

``decide`` is the ``changes`` job of ``ci.yml``. It says, with ``true`` or
``false``, whether the jobs on kind (``kind``), the MCP tool's job on macOS
(``mcp``), the job that installs ``avikala`` on macOS (``install``), the app's
job in a browser (``app``), ``contract-api`` (``api``), ``parse-limits``
(``limits``) and the job that builds the published packages (``packages``) have
anything to test. On ``main``, by hand, on anything but a pull
request and on a pull request into another branch than ``main`` (``BASE``) they
do. On a pull request into ``main`` each does unless every path it changes is
known to be unrelated to it, so a path its lists do not name runs it, as does a
comparison that fails. A path of ``EVERY_JOB`` runs them all.

``gate`` is ``ci-ok``: it reads ``NEEDS``, the workflow's ``toJSON(needs)``, and
passes if every job succeeded. ``SKIPPABLE`` holds ``job=output`` pairs: such a
job may also have been skipped, if ``changes`` succeeded and said ``false`` in
that output. ``ci-ok`` fails a job that neither succeeded nor was skipped by
itself before it runs this, as this file is the pull request's own copy; what is
left to it is to judge the skips.

Both run on the runner's own Python, with the standard library alone.
"""

import argparse
import json
import os
import subprocess
import sys
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any

# In each list, a name that ends in "/" is a directory and all that is in it.

# What the jobs on kind read, run or build from. Each of these runs them, though
# a directory of KIND_UNRELATED holds it.
KIND_DEPENDENCIES = (
    # The jobs themselves, and this decision.
    ".github/workflows/ci.yml",
    "scripts/ci_jobs.py",
    # The recipes they run, and the environment `uv sync --locked` installs for
    # them: the manifest of every workspace member, and the lock.
    "justfile",
    ".python-version",
    "pyproject.toml",
    "uv.lock",
    "benchmarks/pyproject.toml",
    "clients/app/pyproject.toml",
    "targets/modal/pyproject.toml",
    # The LangChain loader, which a test reads with through the gateway, its
    # manifest among it.
    "clients/langchain/",
    # The MCP tool, its manifest among it, which milestone 12's exit evidence
    # starts against the cluster: as a process, which no test need import.
    "clients/mcp/",
    # What the two images are built from: docker-bake.hcl, the Dockerfiles in
    # services/, the files .dockerignore lets in, and the script that names them.
    "docker-bake.hcl",
    ".dockerignore",
    "Cargo.toml",
    "Cargo.lock",
    "services/",
    "core/",  # also the tests' support modules, in core/tests/
    "scripts/images.py",
    # The cluster, its platform, the manifests and the tests on it.
    "deploy/",
    # The job store's image, which the tests on kind read; the simulator's
    # image and settings, which the manifests repeat.
    "compose.yaml",
    "simulator/",
    # The contract suite, which a test on kind runs, and the documents it and
    # the other tests submit.
    "contract-suite/",
    "contracts/",
)

# Documentation, plans, records and licence texts, which no job here depends on.
_DOCUMENTS = (
    "AGENTS.md",
    "CLAUDE.md",
    "CONTRIBUTING.md",
    "GLOSSARY.md",
    "LICENSE",
    "NOTICE",
    "README.md",
    "docs/",
    "plans/",
    "results/",
    "mkdocs.yml",
)

# Settings of checks that other jobs run, and the repository's other settings on
# GitHub.
_OTHER_SETTINGS = (
    "scripts/tests/",
    "typings/",
    "deny.toml",
    "cliff.toml",
    ".editorconfig",
    ".pre-commit-config.yaml",
    ".github/ISSUE_TEMPLATE/",
    ".github/dependabot.yml",
    ".github/pull_request_template.md",
    ".github/workflows/pages.yml",
    ".github/workflows/pr-title.yml",
    ".github/workflows/publish.yml",
    ".github/workflows/release.yml",
)

# What every job takes as its own: a change of one runs them all.
EVERY_JOB = (
    # The workflow, and this decision.
    ".github/workflows/ci.yml",
    "scripts/ci_jobs.py",
    # The locks of the Python environments and of the API's build.
    "uv.lock",
    "Cargo.lock",
    # What tests of more than one package share: the servers they start, the
    # contract's examples, the plugin that every run of pytest loads, and these
    # modules, which a test holds this list to.
    "compose.yaml",
    "simulator/",
    "contracts/examples/",
    "core/tests/onnx_runtime_off.py",
    "core/tests/engine_server_support.py",
    "core/tests/large_documents.py",
    "core/tests/layout_model_support.py",
    "core/tests/pipeline_support.py",
    "core/tests/simulator_support.py",
    "core/tests/valkey_support.py",
    "core/tests/local_engine_support.py",
    "core/tests/xlsx_reader.py",
    "core/tests/document_export_support.py",
    "benchmarks/tests/hub_support.py",
    "clients/langchain/tests/langchain_support.py",
    "clients/langchain/tests/langchain_text_check.py",
    "clients/mcp/tests/mcp_calls.py",
    "clients/mcp/tests/mcp_perimeter.py",
    "clients/mcp/tests/mcp_targets.py",
)

# What the jobs on kind cannot depend on. A path in neither list runs them.
KIND_UNRELATED = (
    *_DOCUMENTS,
    *_OTHER_SETTINGS,
    # Packages that are in no image and that no test on kind imports.
    "benchmarks/",
    "clients/app/",
    "targets/",
)

# What the MCP tool's job reads or runs: `uv sync --locked` and `just test-mcp`,
# with no Docker, model or Rust. Each of these runs it, though a directory of
# MCP_UNRELATED holds it.
MCP_DEPENDENCIES = (
    # The job itself, and this decision.
    ".github/workflows/ci.yml",
    "scripts/ci_jobs.py",
    # The recipe, and the environment: the manifest of every workspace member,
    # and the lock. The root manifest also holds pytest's settings.
    "justfile",
    ".python-version",
    "pyproject.toml",
    "uv.lock",
    "benchmarks/pyproject.toml",
    "clients/app/pyproject.toml",
    "contract-suite/pyproject.toml",
    "core/pyproject.toml",
    "services/worker/pyproject.toml",
    "targets/modal/pyproject.toml",
    # The tool, its tests and their coverage settings.
    "clients/mcp/",
    # The LangChain loader, whose tests of how the local engine ends the job
    # runs on macOS. On Windows, where it runs the loader's other tests, the job
    # runs for every change.
    "clients/langchain/",
    # What its local mode starts and supervises an engine with, which each system
    # does its own way. The rest of the pipeline is left to the tool's job on
    # Linux and Windows, which runs on every change, so that a change to it
    # waits for no macOS runner.
    "core/src/avikala/local/",
    # The plugin that those settings load into every run of pytest.
    "core/tests/onnx_runtime_off.py",
    # The in-memory implementation that the tests run against, and the documents
    # and results of the contract that it and they read.
    "contract-suite/",
    "contracts/",
)

# What the MCP tool's job cannot depend on. A path in neither list runs it.
MCP_UNRELATED = (
    *_DOCUMENTS,
    *_OTHER_SETTINGS,
    # The services and the targets, which the tool does not import, the scripts,
    # which its recipe does not run, and the pipeline, but for what
    # MCP_DEPENDENCIES names of it.
    "benchmarks/",
    "clients/app/",
    "core/",
    "services/",
    "targets/",
    "scripts/",
    # Rust, images and the cluster.
    "Cargo.toml",
    "rust-toolchain.toml",
    "docker-bake.hcl",
    ".dockerignore",
    "deploy/",
)

# What the job that installs `avikala` on macOS reads or runs: `uv tool install`
# of core/ from the commit, then scripts/install_smoke.py.
INSTALL_DEPENDENCIES = (
    # The job itself, and this decision.
    ".github/workflows/ci.yml",
    "scripts/ci_jobs.py",
    # The package, and the stand-in engine of its tests, which the script uses.
    "core/",
    "scripts/install_smoke.py",
    "contracts/examples/documents/",
    # uv reads the workspace to build a package of it: each member's manifest.
    "pyproject.toml",
    "benchmarks/pyproject.toml",
    "clients/app/pyproject.toml",
    "clients/langchain/pyproject.toml",
    "clients/mcp/pyproject.toml",
    "contract-suite/pyproject.toml",
    "services/worker/pyproject.toml",
    "targets/modal/pyproject.toml",
)

# What that job cannot depend on. A path in neither list runs it.
INSTALL_UNRELATED = (
    *_DOCUMENTS,
    *_OTHER_SETTINGS,
    "benchmarks/",
    "clients/",
    "contract-suite/",
    "contracts/",
    "services/",
    "targets/",
    "scripts/",
    "deploy/",
    "docker-bake.hcl",
    ".dockerignore",
    "Cargo.toml",
    "rust-toolchain.toml",
    "justfile",
    ".python-version",
)

# What the app's job reads or runs: `uv sync --locked`, `just check-app` and
# `just test-app`, with Node, a browser and the layout model's weights, but no
# Docker or Rust. Each of these runs it, though a directory of APP_UNRELATED holds
# it.
APP_DEPENDENCIES = (
    # The job itself, and this decision.
    ".github/workflows/ci.yml",
    "scripts/ci_jobs.py",
    # The recipes, and the environment: the manifest of every workspace member,
    # and the lock. The root manifest also holds pytest's settings.
    "justfile",
    ".python-version",
    "pyproject.toml",
    "uv.lock",
    "benchmarks/pyproject.toml",
    "clients/langchain/pyproject.toml",
    "clients/mcp/pyproject.toml",
    "contract-suite/pyproject.toml",
    "services/worker/pyproject.toml",
    "targets/modal/pyproject.toml",
    # The app, the tools that check its browser code and its tests.
    "clients/app/",
    # A test of the app compares the versions it names with the lock.
    "NOTICE",
    # The pipeline, which the app runs, the plugin that pytest's settings load,
    # and the contract, whose results the app opens.
    "core/",
    "contracts/",
)

# What the app's job cannot depend on. A path in neither list runs it.
APP_UNRELATED = (
    *_DOCUMENTS,
    *_OTHER_SETTINGS,
    # Packages that the app does not import, and the scripts, which its recipes
    # do not run.
    "benchmarks/",
    "clients/langchain/",
    "clients/mcp/",
    "contract-suite/",
    "services/",
    "targets/",
    "scripts/",
    # Rust, images and the cluster.
    "Cargo.toml",
    "rust-toolchain.toml",
    "docker-bake.hcl",
    ".dockerignore",
    "deploy/",
)

# What `contract-api` reads, builds or runs: `uv sync --locked`, the API in
# release mode, the worker, the simulator and Valkey, the contract suite,
# Schemathesis and the LangChain loader's tests against them. Each of these runs
# it, though a directory of API_UNRELATED holds it.
API_DEPENDENCIES = (
    # The recipes, and the environment: the manifest of every workspace member.
    # The root manifest also holds pytest's settings.
    "justfile",
    ".python-version",
    "pyproject.toml",
    "benchmarks/pyproject.toml",
    "clients/app/pyproject.toml",
    "clients/mcp/pyproject.toml",
    "targets/modal/pyproject.toml",
    # The loader, which reads against the API and the worker here.
    "clients/langchain/",
    # The API and its toolchain, the worker, its pipeline, the suite and the
    # contract.
    "Cargo.toml",
    "rust-toolchain.toml",
    "services/",
    "core/",
    "contract-suite/",
    "contracts/",
)

# What `contract-api` cannot depend on. A path in neither list runs it.
API_UNRELATED = (
    *_DOCUMENTS,
    *_OTHER_SETTINGS,
    # Packages that it does not import, and the scripts, which its recipes do
    # not run.
    "benchmarks/",
    "clients/",
    "targets/",
    "scripts/",
    # The images and the cluster.
    "docker-bake.hcl",
    ".dockerignore",
    "deploy/",
)

# What `parse-limits` reads or runs: `uv sync --locked` and `just parse-limits`,
# the worker's parse process against the simulator. No API and no Rust. Each of
# these runs it, though a directory of LIMITS_UNRELATED holds it.
LIMITS_DEPENDENCIES = (
    "justfile",
    ".python-version",
    "pyproject.toml",
    "benchmarks/pyproject.toml",
    "clients/app/pyproject.toml",
    "clients/langchain/pyproject.toml",
    "clients/mcp/pyproject.toml",
    "targets/modal/pyproject.toml",
    # The worker and its tests, its pipeline, and the documents of the suite
    # and the contract.
    "services/worker/",
    "core/",
    "contract-suite/",
    "contracts/",
)

# What `parse-limits` cannot depend on. A path in neither list runs it.
LIMITS_UNRELATED = (
    *_DOCUMENTS,
    *_OTHER_SETTINGS,
    "benchmarks/",
    "clients/",
    "targets/",
    "scripts/",
    # The API, which it does not start, the images and the cluster.
    "services/api/",
    "Cargo.toml",
    "rust-toolchain.toml",
    "docker-bake.hcl",
    ".dockerignore",
    "deploy/",
)

# What `packages` reads or runs: `scripts/packages.py`, which builds the
# published packages, installs their wheels and reads a page with them, and the
# files that decide what a package holds and says. A change to a package's
# sources alone does not run it: the check of every file in the packages runs
# with the Python tests.
PACKAGES_DEPENDENCIES = (
    # The job itself, this decision, and the workflow that publishes.
    ".github/workflows/ci.yml",
    ".github/workflows/publish.yml",
    "scripts/ci_jobs.py",
    "scripts/packages.py",
    "scripts/install_smoke.py",
    "contracts/examples/documents/",
    # What that script imports: the stand-in engine of the tests, and the local
    # engine that it stands in for.
    "core/tests/local_engine_support.py",
    "core/src/avikala/local/",
    # The licence files, and each package's copies of them and its readme.
    "LICENSE",
    "NOTICE",
    "core/LICENSE",
    "core/NOTICE",
    "core/README.md",
    "clients/app/LICENSE",
    "clients/app/NOTICE",
    "clients/app/README.md",
    "clients/langchain/LICENSE",
    "clients/langchain/NOTICE",
    "clients/langchain/README.md",
    "clients/mcp/LICENSE",
    "clients/mcp/NOTICE",
    "clients/mcp/README.md",
    # uv reads the workspace to build a package of it: each member's manifest.
    "pyproject.toml",
    "benchmarks/pyproject.toml",
    "clients/app/pyproject.toml",
    "clients/langchain/pyproject.toml",
    "clients/mcp/pyproject.toml",
    "contract-suite/pyproject.toml",
    "core/pyproject.toml",
    "services/worker/pyproject.toml",
    "targets/modal/pyproject.toml",
)

# What that job cannot depend on. A path in neither list runs it.
PACKAGES_UNRELATED = (
    *_DOCUMENTS,
    *_OTHER_SETTINGS,
    "benchmarks/",
    "clients/",
    "contract-suite/",
    "contracts/",
    "core/",
    "services/",
    "targets/",
    "scripts/",
    "deploy/",
    "docker-bake.hcl",
    ".dockerignore",
    "Cargo.toml",
    "rust-toolchain.toml",
    "justfile",
    ".python-version",
)

# The decisions, each by the name of its output.
LISTS = {
    "kind": (KIND_DEPENDENCIES, KIND_UNRELATED),
    "mcp": (MCP_DEPENDENCIES, MCP_UNRELATED),
    "install": (INSTALL_DEPENDENCIES, INSTALL_UNRELATED),
    "app": (APP_DEPENDENCIES, APP_UNRELATED),
    "api": (API_DEPENDENCIES, API_UNRELATED),
    "limits": (LIMITS_DEPENDENCIES, LIMITS_UNRELATED),
    "packages": (PACKAGES_DEPENDENCIES, PACKAGES_UNRELATED),
}


def _listed(path: str, entries: Iterable[str]) -> bool:
    return any(
        path.startswith(entry) if entry.endswith("/") else path == entry
        for entry in entries
    )


def affecting(paths: Iterable[str], job: str = "kind") -> list[str]:
    """Those of ``paths`` that can change what the jobs of ``job`` do."""
    dependencies, unrelated = LISTS[job]
    return [
        path
        for path in paths
        if _listed(path, EVERY_JOB)
        or _listed(path, dependencies)
        or not _listed(path, unrelated)
    ]


def _git(*arguments: str) -> str:
    return subprocess.run(  # noqa: S603 - git, on arguments from this file
        ["git", *arguments],  # noqa: S607 - whichever git is installed
        check=True,
        capture_output=True,
        encoding="utf-8",
    ).stdout


def changed_paths() -> list[str]:
    """What the pull request changes against its base: the commit checked out is
    its merge into the base, so the first parent is the base. Both names of a
    moved file are given."""
    # Fails on a commit that is no merge, whose first parent is not the base.
    _git("rev-parse", "--verify", "--quiet", "HEAD^2")
    names = _git("diff", "--no-renames", "--name-only", "-z", "HEAD^1", "HEAD")
    return [name for name in names.split("\0") if name]


def _compared(event: str, base: str) -> list[str] | None:
    """The paths that decide which jobs run, or nothing if they all do."""
    if event != "pull_request":
        print(f"the event is {event!r}, not a pull request: every job runs")
        return None
    # A skip holds only against a base that has passed the jobs, as main has.
    # Another branch may not have, and a change of base to main starts no new run.
    if base != "main":
        print(f"the base is {base!r}, not main: every job runs")
        return None
    try:
        paths = changed_paths()
    except (OSError, UnicodeError, subprocess.CalledProcessError) as error:
        print(f"::warning::the change could not be compared, so all run: {error}")
        return None
    if not paths:
        print("no changed path was found: every job runs")
        return None
    return paths


def _runs(job: str, paths: list[str] | None) -> bool:
    if paths is None:
        return True
    found = affecting(paths, job)
    print(f"{job}: {len(found)} of {len(paths)} changed paths can affect its jobs")
    for path in found:
        print(f"  {path!r}")
    return bool(found)


def decide() -> None:
    event, base = os.environ.get("EVENT", ""), os.environ.get("BASE", "")
    paths = _compared(event, base)
    outputs = [f"{job}={'true' if _runs(job, paths) else 'false'}" for job in LISTS]
    print(*outputs)
    with Path(os.environ["GITHUB_OUTPUT"]).open("a", encoding="utf-8") as output:
        output.writelines(f"{line}\n" for line in outputs)


def complaints(needs: Mapping[str, Any], skippable: Sequence[str]) -> list[str]:
    """Why the run whose jobs ended as ``needs`` says does not pass."""
    if not needs:
        return ["no job's result was given"]
    changes = needs.get("changes", {})
    decided = changes.get("result") == "success"
    outputs = changes.get("outputs", {})
    # A job may be skipped only on the word of the output named for it.
    unaffected = {
        job
        for job, _, output in (entry.partition("=") for entry in skippable)
        if decided and outputs.get(output) == "false"
    }
    found: list[str] = []
    for name, job in needs.items():
        result = job.get("result")
        if result == "success" or (result == "skipped" and name in unaffected):
            continue
        found.append(f"the job {name} finished with {result!r}")
    return found


def gate() -> None:
    needs = json.loads(os.environ["NEEDS"])
    for name, job in needs.items():
        print(f"{name}: {job.get('result')}")
    found = complaints(needs, os.environ.get("SKIPPABLE", "").split())
    for complaint in found:
        print(f"::error::{complaint}")
    if found:
        sys.exit(1)


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Decide CI's jobs, and judge them.")
    parser.add_argument("command", choices=("decide", "gate"))
    command = parser.parse_args(argv).command
    {"decide": decide, "gate": gate}[command]()


if __name__ == "__main__":
    main()
