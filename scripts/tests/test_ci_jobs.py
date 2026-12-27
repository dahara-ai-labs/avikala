"""When CI's jobs on kind, its MCP and install jobs on macOS and the app's job run,
and what
`ci-ok` accepts: ``scripts/ci_jobs.py`` and how ``ci.yml`` uses it."""

import ast
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tomllib
from collections import Counter
from pathlib import Path
from typing import Any

import pytest
import yaml

import ci_jobs

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "ci_jobs.py"


def _skip_condition(output: str) -> str:
    """What a job that the decision can skip carries, and nothing looser: after
    a failed or unreadable decision the output is empty, and the job runs."""
    return f"${{{{ !cancelled() && needs.changes.outputs.{output} != 'false' }}}}"


def _jobs() -> dict[str, Any]:
    workflow = yaml.safe_load(
        (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")
    )
    return workflow["jobs"]


@pytest.mark.parametrize(
    "path",
    [
        ".dockerignore",
        ".github/workflows/ci.yml",
        ".python-version",
        "Cargo.lock",
        "Cargo.toml",
        "benchmarks/pyproject.toml",
        # The MCP tool, which milestone 12's exit evidence starts against the
        # cluster, as a process that no test imports (task 12.6).
        "clients/mcp/pyproject.toml",
        "clients/mcp/src/slm_ocr_mcp/server.py",
        "compose.yaml",
        "contract-suite/src/slm_ocr_contract/suite/checks.py",
        "contracts/openapi.yaml",
        "core/src/slm_ocr/result.py",
        "core/tests/valkey_support.py",
        "deploy/kubernetes/base/valkey.conf",
        "docker-bake.hcl",
        "justfile",
        "pyproject.toml",
        "scripts/ci_jobs.py",
        "scripts/images.py",
        "services/api/Dockerfile",
        "services/worker/src/slm_ocr_worker/store.py",
        "simulator/config.yaml",
        "targets/modal/pyproject.toml",
        "uv.lock",
        # Listed nowhere, so not known to be unrelated.
        "rust-toolchain.toml",
        "scripts/pages_gate.py",
        ".github/workflows/new.yml",
        "new-package/src/module.py",
        "clients/other/src/module.py",
        "new-file",
        # Only the whole name of a file, or what is inside a directory, counts.
        "docs",
        "README.md.orig",
        "deploy-notes/a.txt",
    ],
)
def test_a_path_that_can_affect_the_jobs_on_kind(path: str) -> None:
    assert ci_jobs.affecting([path]) == [path]


@pytest.mark.parametrize(
    "path",
    [
        ".editorconfig",
        ".github/ISSUE_TEMPLATE/task.yml",
        ".github/dependabot.yml",
        ".github/pull_request_template.md",
        ".github/workflows/pages.yml",
        ".github/workflows/pr-title.yml",
        ".github/workflows/release.yml",
        ".pre-commit-config.yaml",
        "CLAUDE.md",
        "CONTRIBUTING.md",
        "GLOSSARY.md",
        "LICENSE",
        "NOTICE",
        "README.md",
        "benchmarks/envs/omnidocbench/uv.lock",
        "benchmarks/src/slm_ocr_bench/cli.py",
        "cliff.toml",
        "deny.toml",
        "docs/kubernetes.md",
        "mkdocs.yml",
        "plans/02-milestones.md",
        "results/README.md",
        "scripts/tests/test_pages_gate.py",
        "targets/modal/src/slm_ocr_modal/spend.py",
        "typings/pypdfium2/__init__.pyi",
    ],
)
def test_a_path_that_cannot(path: str) -> None:
    assert ci_jobs.affecting([path]) == []


@pytest.mark.parametrize(
    "path",
    [
        ".github/workflows/ci.yml",
        ".python-version",
        "justfile",
        "pyproject.toml",
        "scripts/ci_jobs.py",
        "uv.lock",
        # `uv sync --locked` reads every member's manifest.
        "benchmarks/pyproject.toml",
        "contract-suite/pyproject.toml",
        "core/pyproject.toml",
        "services/worker/pyproject.toml",
        "targets/modal/pyproject.toml",
        # The tool, its tests and their coverage settings.
        "clients/mcp/coverage.toml",
        "clients/mcp/src/slm_ocr_mcp/_open_posix.py",
        "clients/mcp/tests/test_workspace.py",
        # pytest loads it in every run.
        "core/tests/onnx_runtime_off.py",
        # The in-memory implementation the tests run against, and its documents.
        "contract-suite/src/slm_ocr_contract/memory/app.py",
        "contracts/examples/documents/one-page.pdf",
        # Listed nowhere, so not known to be unrelated.
        ".gitattributes",
        ".github/workflows/new.yml",
        "clients/conftest.py",
        "clients/other/src/module.py",
        "new-package/src/module.py",
        "new-file",
    ],
)
def test_a_path_that_can_affect_the_mcp_job_on_macos(path: str) -> None:
    assert ci_jobs.affecting([path], "mcp") == [path]


@pytest.mark.parametrize(
    "path",
    [
        ".dockerignore",
        ".github/workflows/pages.yml",
        "Cargo.lock",
        "Cargo.toml",
        "README.md",
        "benchmarks/src/slm_ocr_bench/cli.py",
        "compose.yaml",
        "core/src/slm_ocr/result.py",
        "core/tests/valkey_support.py",
        "deploy/tests/test_kind_gateway.py",
        "docker-bake.hcl",
        "docs/mcp.md",
        "plans/02-milestones.md",
        "rust-toolchain.toml",
        "scripts/images.py",
        "scripts/tests/test_pages_gate.py",
        "services/api/src/main.rs",
        "services/worker/src/slm_ocr_worker/store.py",
        "simulator/config.yaml",
        "targets/modal/src/slm_ocr_modal/spend.py",
    ],
)
def test_a_path_that_cannot_affect_the_mcp_job_on_macos(path: str) -> None:
    assert ci_jobs.affecting([path], "mcp") == []


def test_a_change_of_the_app_alone_runs_neither_kind_nor_the_mcp_job() -> None:
    paths = [
        "clients/app/src/slm_ocr_app/server.py",
        "clients/app/src/slm_ocr_app/web/shell.js",
        "clients/app/tests/test_app_guards.py",
        "clients/app/package.json",
        "clients/app/package-lock.json",
    ]
    assert ci_jobs.affecting(paths, "kind") == []
    assert ci_jobs.affecting(paths, "mcp") == []
    assert ci_jobs.affecting(paths, "app") == paths


@pytest.mark.parametrize("job", ["kind", "mcp", "app"])
def test_a_change_of_the_app_s_manifest_runs_every_job(job: str) -> None:
    manifest = ["clients/app/pyproject.toml"]
    assert ci_jobs.affecting(manifest, job) == manifest


@pytest.mark.parametrize(
    "path",
    [
        ".github/workflows/ci.yml",
        ".python-version",
        "justfile",
        "pyproject.toml",
        "scripts/ci_jobs.py",
        "uv.lock",
        # `uv sync --locked` reads every member's manifest.
        "benchmarks/pyproject.toml",
        "clients/mcp/pyproject.toml",
        "contract-suite/pyproject.toml",
        "services/worker/pyproject.toml",
        "targets/modal/pyproject.toml",
        # A test of the app compares the versions it names with the lock.
        "NOTICE",
        # The pipeline, which the app runs, and pytest's plugin.
        "core/pyproject.toml",
        "core/src/slm_ocr/pipeline/parsing.py",
        "core/tests/onnx_runtime_off.py",
        "contracts/openapi.yaml",
        # Listed nowhere, so not known to be unrelated.
        ".gitattributes",
        ".github/workflows/new.yml",
        "clients/other/src/module.py",
        "new-file",
    ],
)
def test_a_path_that_can_affect_the_app_s_job(path: str) -> None:
    assert ci_jobs.affecting([path], "app") == [path]


@pytest.mark.parametrize(
    "path",
    [
        ".dockerignore",
        ".github/dependabot.yml",
        ".github/workflows/pages.yml",
        "Cargo.lock",
        "Cargo.toml",
        "README.md",
        "benchmarks/src/slm_ocr_bench/cli.py",
        "clients/mcp/src/slm_ocr_mcp/server.py",
        "compose.yaml",
        "contract-suite/src/slm_ocr_contract/memory/app.py",
        "deploy/tests/test_kind_gateway.py",
        "docker-bake.hcl",
        "docs/app.md",
        "plans/02-milestones.md",
        "rust-toolchain.toml",
        "scripts/images.py",
        "scripts/tests/test_pages_gate.py",
        "services/api/src/main.rs",
        "services/worker/src/slm_ocr_worker/store.py",
        "simulator/config.yaml",
        "targets/modal/src/slm_ocr_modal/spend.py",
    ],
)
def test_a_path_that_cannot_affect_the_app_s_job(path: str) -> None:
    assert ci_jobs.affecting([path], "app") == []


@pytest.mark.parametrize(
    "path",
    [
        ".github/workflows/ci.yml",
        "scripts/ci_jobs.py",
        "scripts/install_smoke.py",
        "core/pyproject.toml",
        "core/src/slm_ocr/local/engine.py",
        # The stand-in engine of the smoke test.
        "core/tests/local_engine_support.py",
        # The document it reads.
        "contracts/examples/documents/two-page-text.pdf",
        # uv reads the workspace to build a package of it.
        "pyproject.toml",
        "benchmarks/pyproject.toml",
        "clients/mcp/pyproject.toml",
        "new-file",
    ],
)
def test_a_path_that_can_affect_the_install_job_on_macos(path: str) -> None:
    assert ci_jobs.affecting([path], "install") == [path]


@pytest.mark.parametrize(
    "path",
    [
        "README.md",
        "docs/pipeline.md",
        "plans/02-milestones.md",
        "clients/mcp/src/slm_ocr_mcp/server.py",
        "services/worker/src/slm_ocr_worker/store.py",
        "targets/modal/src/slm_ocr_modal/spend.py",
        "deploy/kubernetes/base/valkey.conf",
        "benchmarks/src/slm_ocr_bench/cli.py",
        "contracts/openapi.yaml",
        "scripts/images.py",
        "Cargo.lock",
        "uv.lock",
        "justfile",
    ],
)
def test_a_path_that_cannot_affect_the_install_job_on_macos(path: str) -> None:
    assert ci_jobs.affecting([path], "install") == []


@pytest.mark.parametrize(
    "entry",
    sorted({e for lists in ci_jobs.LISTS.values() for one in lists for e in one}),
)
def test_every_listed_path_is_there(entry: str) -> None:
    path = ROOT / entry
    assert path.is_dir() if entry.endswith("/") else path.is_file()


def _copied_into_the_images() -> set[str]:
    """What the Dockerfiles copy from the repository, and what .dockerignore
    lets into the build."""
    sources: set[str] = set()
    for dockerfile in ROOT.glob("services/*/Dockerfile"):
        for line in dockerfile.read_text(encoding="utf-8").splitlines():
            words = line.split()
            if words[:1] == ["COPY"] and not words[1].startswith("--from="):
                sources.update(words[1:-1])
    ignore = (ROOT / ".dockerignore").read_text(encoding="utf-8")
    sources.update(line[1:] for line in ignore.splitlines() if line.startswith("!"))
    return sources


def test_what_the_images_are_built_from_is_a_dependency() -> None:
    sources = _copied_into_the_images()
    assert "benchmarks/pyproject.toml" in sources
    files = [f"{s}/a" if (ROOT / s).is_dir() else s for s in sorted(sources)]
    assert ci_jobs.affecting(files) == files


@pytest.mark.parametrize("job", ["kind", "mcp", "install", "app"])
def test_every_workspace_members_manifest_is_a_dependency(job: str) -> None:
    """`uv sync --locked`, which the jobs run, reads each."""
    root = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    members = root["tool"]["uv"]["workspace"]["members"]
    manifests = [f"{member}/pyproject.toml" for member in members]
    assert ci_jobs.affecting(manifests, job) == manifests


def _imported(path: Path) -> set[str]:
    names: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
            names.add(node.module)
            # Each may be a module of the package, or a name in the module.
            names.update(f"{node.module}.{alias.name}" for alias in node.names)
    return names


def _in_the_repository(name: str) -> str | None:
    """The file of the module ``name``, relative to the repository, if it is one
    of the repository's own."""
    # The package is looked up first: a module of a compiled library can be in
    # ``sys.modules`` with no spec, which ``find_spec`` refuses.
    for part in (name.partition(".")[0], name):
        try:
            spec = importlib.util.find_spec(part)
        except ModuleNotFoundError:  # a name in a module, which is no package
            return None
        if spec is None or spec.origin is None:
            return None
        origin = Path(spec.origin)
        if not origin.is_relative_to(ROOT) or ".venv" in origin.parts:
            return None
    return origin.relative_to(ROOT).as_posix()


def _files_of(name: str) -> set[str]:
    """The files of the repository that importing ``name`` runs: the module's,
    and the ``__init__.py`` of each package above it."""
    parts = name.split(".")
    prefixes = (".".join(parts[:end]) for end in range(1, len(parts) + 1))
    return {path for prefix in prefixes if (path := _in_the_repository(prefix))}


def test_what_the_tests_on_kind_import_is_a_dependency() -> None:
    deploy = ROOT / "deploy"
    sources = [*deploy.glob("tests/*.py"), *deploy.glob("slm_kube/*.py")]
    names = set[str]().union(*(_imported(path) for path in sources))
    imports = names - sys.stdlib_module_names
    found = set[str]().union(*(_files_of(name) for name in imports))
    assert "core/tests/large_documents.py" in found
    assert "deploy/slm_kube/gateway.py" in found
    assert ci_jobs.affecting(sorted(found)) == sorted(found)


def _pytest_plugins() -> list[str]:
    """The modules of the ``-p`` options that every run of pytest is given."""
    settings = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    options = settings["tool"]["pytest"]["ini_options"]["addopts"]
    return [options[i + 1] for i, option in enumerate(options) if option == "-p"]


def _imported_in_turn(files: list[Path]) -> set[str]:
    """``files`` and the files of the repository that they import, and that
    those import, relative to it."""
    found: set[str] = set()
    waiting = [path.relative_to(ROOT).as_posix() for path in files]
    while waiting:
        path = waiting.pop()
        if path in found:
            continue
        found.add(path)
        for name in _imported(ROOT / path) - sys.stdlib_module_names:
            waiting.extend(_files_of(name))
    return found


def test_what_the_mcp_tool_and_its_tests_import_is_a_dependency() -> None:
    plugins = [_in_the_repository(name) for name in _pytest_plugins()]
    roots = [
        *ROOT.glob("clients/mcp/src/**/*.py"),
        *ROOT.glob("clients/mcp/tests/*.py"),
        *(ROOT / path for path in plugins if path),
    ]
    found = _imported_in_turn(roots)
    assert {
        "clients/mcp/src/slm_ocr_mcp/server.py",
        "clients/mcp/tests/mcp_targets.py",
        "contract-suite/src/slm_ocr_contract/memory/app.py",
        # Imported by the in-memory implementation, not by the tool's tests.
        "contract-suite/src/slm_ocr_contract/memory/documents.py",
        # Run on the way to the modules above, though nothing names them.
        "contract-suite/src/slm_ocr_contract/__init__.py",
        "contract-suite/src/slm_ocr_contract/memory/__init__.py",
        "core/tests/onnx_runtime_off.py",
    } <= found
    assert ci_jobs.affecting(sorted(found), "mcp") == sorted(found)


def test_what_the_app_and_its_tests_import_is_a_dependency() -> None:
    plugins = [_in_the_repository(name) for name in _pytest_plugins()]
    roots = [
        *ROOT.glob("clients/app/src/**/*.py"),
        *ROOT.glob("clients/app/tests/**/*.py"),
        *ROOT.glob("clients/app/scripts/*.py"),
        *ROOT.glob("clients/app/design/*.py"),
        *(ROOT / path for path in plugins if path),
    ]
    found = _imported_in_turn(roots)
    assert {
        "clients/app/src/slm_ocr_app/server.py",
        "clients/app/tests/webapp_support.py",
        "core/src/slm_ocr/pipeline/process_caps.py",
        "core/tests/onnx_runtime_off.py",
    } <= found
    assert ci_jobs.affecting(sorted(found), "app") == sorted(found)


class _Repository:
    """A repository checked out at a merge of a branch into its base, as CI
    checks out a pull request."""

    def __init__(self, path: Path) -> None:
        git = shutil.which("git")
        if git is None:
            pytest.skip("needs git")
        self._git = git
        self.path = path
        self._commits = 0
        path.mkdir()
        self.git("init", "--quiet", "--initial-branch=main")

    def git(self, *arguments: str) -> None:
        subprocess.run(  # noqa: S603 - no shell
            [
                self._git,
                "-c",
                "user.name=t",
                "-c",
                "user.email=t@t",
                "-c",
                "commit.gpgsign=false",
                *arguments,
            ],
            cwd=self.path,
            check=True,
            capture_output=True,
        )

    def commit(self, *changed: str) -> None:
        """A commit that writes ``changed``, each time with other content."""
        self._commits += 1
        for name in changed:
            path = self.path / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(f"{name}\n{self._commits}\n", encoding="utf-8")
        self.git("add", "--all")
        self.git("commit", "--quiet", "--allow-empty", "--no-verify", "-m", "c")

    def merge(self) -> None:
        self.git("switch", "--quiet", "main")
        self.git("merge", "--quiet", "--no-ff", "--no-verify", "branch")


def _decide(
    directory: Path, event: str, output: Path, base: str | None = "main"
) -> dict[str, str]:
    """The script as the workflow's step runs it, and the outputs it wrote."""
    output.write_text("", encoding="utf-8")
    env = {**os.environ, "EVENT": event, "GITHUB_OUTPUT": str(output)}
    env.pop("BASE", None)
    if base is not None:
        env["BASE"] = base
    subprocess.run(  # noqa: S603 - this repository's script
        [sys.executable, str(SCRIPT), "decide"],
        cwd=directory,
        check=True,
        env=env,
    )
    lines = output.read_text(encoding="utf-8").splitlines()
    return dict(line.split("=", 1) for line in lines)


RUN_ALL = {"kind": "true", "mcp": "true", "install": "true", "app": "true"}


def _pull_request(path: Path, *changed: str) -> _Repository:
    repository = _Repository(path)
    repository.commit("deploy/a.yaml")
    repository.git("switch", "--quiet", "--create", "branch")
    repository.commit(*changed)
    repository.git("switch", "--quiet", "main")
    # The base moves on, with something the jobs depend on, which is not the
    # pull request's change.
    repository.commit("core/from-main.py")
    repository.merge()
    return repository


@pytest.mark.parametrize(
    ("event", "changed", "kind", "mcp", "install", "app"),
    [
        (
            "pull_request",
            ["docs/a.md", "README.md"],
            "false",
            "false",
            "false",
            "false",
        ),
        (
            "pull_request",
            ["docs/a.md", "deploy/a.yaml"],
            "true",
            "false",
            "false",
            "false",
        ),
        ("pull_request", ["clients/mcp/a.py"], "true", "true", "false", "false"),
        ("pull_request", ["clients/app/a.js"], "false", "false", "false", "true"),
        ("pull_request", ["contracts/a.json"], "true", "true", "false", "true"),
        ("pull_request", ["new-file"], "true", "true", "true", "true"),
        # A name that git would quote.
        ("pull_request", ["deploy/é b.yaml"], "true", "false", "false", "false"),
        ("pull_request", ["clients/mcp/é b.py"], "true", "true", "false", "false"),
        ("pull_request", ["docs/é b.md"], "false", "false", "false", "false"),
        # A pull request that changes nothing: nothing is known about it.
        ("pull_request", [], "true", "true", "true", "true"),
        ("push", ["docs/a.md"], "true", "true", "true", "true"),
        ("workflow_dispatch", ["docs/a.md"], "true", "true", "true", "true"),
        ("", ["docs/a.md"], "true", "true", "true", "true"),
    ],
)
def test_the_decision(
    tmp_path: Path,
    event: str,
    changed: list[str],
    kind: str,
    mcp: str,
    install: str,
    app: str,
) -> None:
    repository = _pull_request(tmp_path / "repository", *changed)
    output = tmp_path / "output"
    decided = _decide(repository.path, event, output)
    assert decided == {"kind": kind, "mcp": mcp, "install": install, "app": app}


@pytest.mark.parametrize("base", ["feat/1-lower-branch", "maintenance", "", None])
def test_a_pull_request_into_another_branch_runs(
    tmp_path: Path, base: str | None
) -> None:
    """A skip holds only against a base that has passed the jobs. A branch below
    this one may not have, and changing the base to main starts no new run."""
    repository = _pull_request(tmp_path / "repository", "docs/a.md")
    output = tmp_path / "output"
    assert _decide(repository.path, "pull_request", output, base) == RUN_ALL


@pytest.mark.parametrize(
    ("moved", "kind", "mcp", "install", "app"),
    [
        ("deploy/a.yaml", "true", "false", "false", "false"),
        ("clients/mcp/a.py", "true", "true", "false", "false"),
        ("core/a.py", "true", "false", "true", "true"),
    ],
)
def test_a_file_moved_out_of_a_dependency_counts(
    tmp_path: Path, moved: str, kind: str, mcp: str, install: str, app: str
) -> None:
    repository = _Repository(tmp_path / "repository")
    repository.commit(moved)
    repository.git("switch", "--quiet", "--create", "branch")
    (repository.path / "docs").mkdir()
    repository.git("mv", moved, "docs/moved")
    repository.commit()
    repository.merge()
    output = tmp_path / "output"
    decided = _decide(repository.path, "pull_request", output)
    assert decided == {"kind": kind, "mcp": mcp, "install": install, "app": app}


def test_a_checkout_that_is_not_a_merge_runs(tmp_path: Path) -> None:
    """Its first parent would be the branch's last commit but one."""
    repository = _Repository(tmp_path / "repository")
    repository.commit("deploy/a.yaml")
    repository.commit("docs/a.md")
    output = tmp_path / "output"
    assert _decide(repository.path, "pull_request", output) == RUN_ALL


def test_a_comparison_that_fails_runs(tmp_path: Path) -> None:
    empty = tmp_path / "not-a-repository"
    empty.mkdir()
    output = tmp_path / "output"
    assert _decide(empty, "pull_request", output) == RUN_ALL


def _needs(
    kind: str | None = "false",
    decision: str = "success",
    kubernetes: str = "skipped",
    mcp: str | None = "false",
    install: str | None = "false",
    app: str | None = "false",
    **others: str,
) -> dict[str, Any]:
    """``toJSON(needs)``, as ``ci-ok`` is given it."""
    given = {"kind": kind, "mcp": mcp, "install": install, "app": app}
    outputs = {name: value for name, value in given.items() if value is not None}
    return {
        "changes": {"result": decision, "outputs": outputs},
        "kubernetes": {"result": kubernetes, "outputs": {}},
        **{name: {"result": r, "outputs": {}} for name, r in others.items()},
    }


@pytest.mark.parametrize(
    ("needs", "passes"),
    [
        (_needs(python="success"), True),
        (_needs(kind="true", kubernetes="success"), True),
        (_needs(kind="false", kubernetes="success"), True),
        # Failed or cancelled, whatever the decision said.
        (_needs(kubernetes="failure"), False),
        (_needs(kubernetes="cancelled"), False),
        (_needs(kind="true", kubernetes="failure"), False),
        (_needs(kind="true", kubernetes="cancelled"), False),
        # Skipped without the decision saying so.
        (_needs(kind="true"), False),
        (_needs(kind=""), False),
        (_needs(kind=None), False),
        (_needs(decision="failure"), False),
        (_needs(decision="cancelled"), False),
        (_needs(decision="skipped"), False),
        # The decision failed and the jobs ran: the run still fails.
        (_needs(kind=None, decision="failure", kubernetes="success"), False),
        # No other job may be skipped.
        (_needs(python="skipped"), False),
        (_needs(python="failure"), False),
        (_needs(python="cancelled"), False),
        ({}, False),
        # The MCP job on macOS, by its own output.
        (_needs(**{"mcp-macos": "skipped"}), True),
        (_needs(kind="true", kubernetes="success", **{"mcp-macos": "skipped"}), True),
        (_needs(mcp="true", **{"mcp-macos": "success"}), True),
        (_needs(mcp="true", **{"mcp-macos": "skipped"}), False),
        (_needs(mcp=None, **{"mcp-macos": "skipped"}), False),
        (_needs(mcp="", **{"mcp-macos": "skipped"}), False),
        (_needs(decision="failure", **{"mcp-macos": "skipped"}), False),
        (_needs(**{"mcp-macos": "failure"}), False),
        (_needs(**{"mcp-macos": "cancelled"}), False),
        # What `needs` gives for a job that no runner took, and no result.
        (_needs(**{"mcp-macos": "abandoned"}), False),
        (_needs(**{"mcp-macos": ""}), False),
        # The install job on macOS, by its own output.
        (_needs(**{"install-macos": "skipped"}), True),
        (_needs(install="true", **{"install-macos": "success"}), True),
        (_needs(install="true", **{"install-macos": "skipped"}), False),
        (_needs(install=None, **{"install-macos": "skipped"}), False),
        (_needs(mcp="true", **{"install-macos": "skipped"}), True),
        (_needs(**{"install-macos": "failure"}), False),
        # The app's job, by its own output.
        ({**_needs(), "app": {"result": "skipped"}}, True),
        ({**_needs(app="true"), "app": {"result": "success"}}, True),
        ({**_needs(app="true"), "app": {"result": "skipped"}}, False),
        ({**_needs(app=None), "app": {"result": "skipped"}}, False),
        ({**_needs(), "app": {"result": "failure"}}, False),
    ],
)
def test_the_gate(needs: dict[str, Any], passes: bool) -> None:
    result = subprocess.run(  # noqa: S603 - this repository's script
        [sys.executable, str(SCRIPT), "gate"],
        check=False,
        capture_output=True,
        encoding="utf-8",
        env={
            **os.environ,
            "NEEDS": json.dumps(needs),
            "SKIPPABLE": "kubernetes=kind mcp-macos=mcp install-macos=install app=app",
        },
    )
    assert (result.returncode == 0) is passes, result.stdout + result.stderr


@pytest.mark.parametrize("entry", ["mcp-macos", "mcp-macos=", "mcp-macos=other"])
def test_a_job_with_no_output_of_its_own_is_never_skippable(entry: str) -> None:
    needs = _needs(**{"mcp-macos": "skipped"})
    assert ci_jobs.complaints(needs, [entry]) != []


def test_the_workflow_takes_the_decision_from_the_script() -> None:
    job = _jobs()["changes"]
    assert "if" not in job
    assert job["outputs"] == {
        "kind": "${{ steps.decide.outputs.kind }}",
        "mcp": "${{ steps.decide.outputs.mcp }}",
        "install": "${{ steps.decide.outputs.install }}",
        "app": "${{ steps.decide.outputs.app }}",
    }
    checkout, decide = job["steps"]
    # The merge commit and its parents, which the decision compares.
    assert checkout["with"]["fetch-depth"] == 2
    assert decide["id"] == "decide"
    assert decide["env"] == {
        "EVENT": "${{ github.event_name }}",
        "BASE": "${{ github.base_ref }}",
    }
    assert decide["run"] == "python3 scripts/ci_jobs.py decide"


def _skippable() -> dict[str, str]:
    """``ci-ok``'s ``SKIPPABLE``: each job it lets be skipped, and the output of
    ``changes`` that says so."""
    listed = _jobs()["ci-ok"]["steps"][-1]["env"]["SKIPPABLE"].split()
    return dict(entry.split("=") for entry in listed)


def test_the_workflows_gate_stands_for_every_job() -> None:
    jobs = _jobs()
    gate = jobs["ci-ok"]
    assert gate["if"] == "always()"
    assert set(gate["needs"]) == set(jobs) - {"ci-ok"}
    _, checkout, require = gate["steps"]
    assert "actions/checkout" in checkout["uses"]
    assert require["run"] == "python3 scripts/ci_jobs.py gate"
    assert require["env"]["NEEDS"] == "${{ toJSON(needs) }}"

    skippable = _skippable()
    conditional = {
        name
        for name, job in jobs.items()
        if "needs.changes.outputs" in str(job.get("if", ""))
    }
    assert set(skippable) == conditional
    assert {"kubernetes", "mcp-macos", "install-macos"} <= conditional
    for name in conditional:
        assert jobs[name]["if"] == _skip_condition(skippable[name]), name
        assert jobs[name]["needs"] == "changes", name
        assert skippable[name] in jobs["changes"]["outputs"], name


@pytest.mark.parametrize(
    ("results", "passes"),
    [
        ("success success", True),
        ("success skipped", True),
        ("success failure", False),
        ("cancelled success", False),
        # A job that no runner took.
        ("success abandoned skipped", False),
        ("success a-result-added-later", False),
    ],
)
def test_the_workflows_own_step_fails_any_other_result(
    results: str, passes: bool
) -> None:
    """The step's own script, as the runner runs it."""
    bash = shutil.which("bash")
    if bash is None:
        pytest.skip("needs bash")
    step = _jobs()["ci-ok"]["steps"][0]
    done = subprocess.run(  # noqa: S603 - the workflow's own script
        [bash, "-e", "-o", "pipefail", "-c", step["run"]],
        check=False,
        capture_output=True,
        env={**os.environ, "NEEDS": "{}", "RESULTS": results},
    )
    assert (done.returncode == 0) is passes


def test_a_job_that_did_not_end_well_fails_the_gate_without_the_script() -> None:
    """The script is the pull request's own copy, so the workflow fails such a
    run itself, before it checks anything out."""
    first, checkout, _ = _jobs()["ci-ok"]["steps"]
    assert "actions/checkout" in checkout["uses"]
    assert "uses" not in first
    # It runs whatever the jobs did.
    assert "if" not in first
    assert first["env"]["RESULTS"] == "${{ join(needs.*.result, ' ') }}"
    assert "scripts/" not in first["run"]


def test_no_job_or_step_may_fail_without_failing_the_run() -> None:
    """With ``continue-on-error`` a failed job reports ``success`` to ``ci-ok``,
    and a failed step leaves its job succeeded."""
    jobs = _jobs()
    lenient = [name for name, job in jobs.items() if "continue-on-error" in job]
    lenient += [
        f"{name}: {step.get('name', step.get('run', step.get('uses')))}"
        for name, job in jobs.items()
        for step in job.get("steps", [])
        if "continue-on-error" in step
    ]
    assert lenient == []


def _uses_the_cluster(job: dict[str, Any]) -> bool:
    runs = [step.get("run", "") for step in job.get("steps", [])]
    return any("just kind-" in run or "slm_kube" in run for run in runs)


def test_every_job_on_kind_waits_for_the_decision() -> None:
    """A job that puts the stack on a cluster takes many minutes, so one that is
    added without the decision, or that ``ci-ok`` would not let it skip, fails
    here. ``kubernetes-measure`` alone decides for itself, by the narrower list
    of what it measures."""
    jobs = _jobs()
    on_kind = {name for name, job in jobs.items() if _uses_the_cluster(job)}
    assert {"kubernetes", "kubernetes-gateway", "kubernetes-measure"} <= on_kind
    gate = jobs["ci-ok"]
    skippable = _skippable()
    for name in on_kind - {"kubernetes-measure"}:
        assert jobs[name].get("needs") == "changes", name
        assert jobs[name].get("if") == _skip_condition("kind"), name
        assert skippable.get(name) == "kind", name
        assert name in gate["needs"], name


def test_the_mcp_job_on_macos_is_the_others_with_the_decision() -> None:
    """A job of its own, so that ``ci-ok`` sees it skipped: a matrix without the
    leg would succeed, and say nothing of it."""
    jobs = _jobs()
    others, macos = jobs["mcp"], jobs["mcp-macos"]
    # Ubuntu and Windows run every time.
    assert others["strategy"]["matrix"] == {"os": ["ubuntu-24.04", "windows-2025"]}
    assert "if" not in others
    assert "needs" not in others
    assert macos["name"] == "mcp (macos-15)"
    assert macos["runs-on"] == "macos-15"
    assert "strategy" not in macos
    assert macos["needs"] == "changes"
    assert macos["if"] == _skip_condition("mcp")
    assert macos["steps"] == others["steps"]
    assert macos["timeout-minutes"] == others["timeout-minutes"]
    assert any(step.get("run") == "just test-mcp" for step in macos["steps"])
    assert _skippable()["mcp-macos"] == "mcp"


def _selections() -> dict[str, str]:
    """The ``-k`` of each run of ``just kind-test`` in CI, by job and shard."""
    found: dict[str, str] = {}
    for name, job in _jobs().items():
        if not any(s.get("run") == "just kind-test" for s in job.get("steps", [])):
            continue
        selected = job["env"]["PYTEST_ADDOPTS"].partition("-k ")[2].strip().strip('"')
        for shard in job.get("strategy", {}).get("matrix", {}).get("include", [{}]):
            found[f"{name} {shard.get('shard', '')}".strip()] = selected.replace(
                "${{ matrix.select }}", shard.get("select", "")
            )
    return found


def _collected(*arguments: str) -> set[str]:
    """The tests on kind that pytest would run with ``arguments``."""
    environment = {k: v for k, v in os.environ.items() if k != "PYTEST_ADDOPTS"}
    listing = subprocess.run(  # noqa: S603 - this interpreter, on the tests on kind
        [
            sys.executable,
            "-m",
            "pytest",
            "deploy/tests",
            "-m",
            "kubernetes",
            "--collect-only",
            "-q",
            "--no-cov",
            "-p",
            "no:cacheprovider",
            *arguments,
        ],
        cwd=ROOT,
        env=environment,
        capture_output=True,
        text=True,
        timeout=300,
        check=False,
    )
    # 5 is pytest's "nothing collected", which the assertions report better.
    assert listing.returncode in (0, 5), listing.stdout + listing.stderr
    return {line for line in listing.stdout.splitlines() if "::" in line}


def test_every_test_on_kind_runs_in_exactly_one_job() -> None:
    """A selection that misses a test leaves it never run, and two that share one
    run it twice. pytest itself reads each job's ``-k``."""
    every = _collected()
    assert every
    selections = _selections()
    assert len(selections) > 1, selections
    runs = Counter(
        test
        for expression in selections.values()
        for test in _collected("-k", expression)
    )
    assert {test: runs[test] for test in every if runs[test] != 1} == {}


def test_the_app_s_job_runs_the_app_s_checks_in_a_browser() -> None:
    jobs = _jobs()
    app = jobs["app"]
    assert app["needs"] == "changes"
    assert app["if"] == _skip_condition("app")
    assert _skippable()["app"] == "app"
    runs = [step.get("run", "") for step in app["steps"]]
    assert "just check-app" in runs
    assert "just test-app" in runs
    # Chromium on a pull request; WebKit and Firefox on main and by hand too.
    assert app["env"]["SLM_OCR_APP_BROWSERS"] == (
        "${{ github.event_name == 'pull_request' && 'chromium'"
        " || 'chromium webkit firefox' }}"
    )
    # A browser that is not there fails the tests rather than skipping them.
    assert app["env"]["SLM_OCR_REQUIRE_BROWSERS"] == "1"
    # The screenshots and traces are kept, also when a test fails.
    [kept] = [s for s in app["steps"] if "upload-artifact" in s.get("uses", "")]
    assert kept["if"] == "${{ !cancelled() }}"
    assert kept["with"]["path"] == "clients/app/test-results/"


def test_the_python_job_leaves_the_browser_tests_to_the_app_s() -> None:
    [check] = [
        s for s in _jobs()["python"]["steps"] if s.get("run") == "just check-python"
    ]
    assert "--deselect=clients/app/tests/browser" in check["env"]["PYTEST_ADDOPTS"]
