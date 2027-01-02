"""The workflow that publishes the packages, ``.github/workflows/publish.yml``:
what can start it, what each job may do and in which order the uploads go."""

import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
import yaml

import packages

ROOT = Path(__file__).resolve().parents[2]
WORKFLOWS = ROOT / ".github/workflows"
ACTION = "pypa/gh-action-pypi-publish"


def _workflow() -> dict[Any, Any]:
    return yaml.safe_load((WORKFLOWS / "publish.yml").read_text(encoding="utf-8"))


def _jobs() -> dict[str, Any]:
    return _workflow()["jobs"]


def _steps(job: str) -> list[dict[str, Any]]:
    return _jobs()[job]["steps"]


def _script(job: str) -> str:
    return "\n".join(step.get("run", "") for step in _steps(job))


def test_only_a_person_starts_it() -> None:
    # YAML reads the key `on` as true.
    assert list(_workflow()[True]) == ["workflow_dispatch"]


def test_it_builds_only_from_a_release_tag() -> None:
    condition = _jobs()["build"]["if"]

    # A repository that does not publish fails, in a step, and is not skipped.
    assert "github.repository" not in condition
    assert "github.ref_type == 'tag'" in condition
    assert "startsWith(github.ref_name, 'v')" in condition
    assert "||" not in condition
    script = _script("build")
    assert 'git merge-base --is-ancestor "$GITHUB_SHA" origin/main' in script
    assert 'python3 scripts/release_check.py "$TAG"' in script


def _program(folder: Path, name: str, script: str) -> None:
    program = folder / name
    program.write_text(f"#!/bin/sh\n{script}\n", encoding="utf-8")
    program.chmod(0o755)


def _run_step(
    job: str, word: str, folder: Path, **variables: str
) -> "subprocess.CompletedProcess[str]":
    """The script of the step of ``job`` named with ``word``, run in ``folder``
    as the runner runs it, with ``folder`` ahead on ``PATH``."""
    (step,) = [s for s in _steps(job) if word in s.get("name", "")]
    return subprocess.run(  # noqa: S603 - the workflow's own script
        ["bash", "-e", "-c", step["run"]],  # noqa: S607
        cwd=folder,
        env={"PATH": f"{folder}{os.pathsep}{os.environ['PATH']}"} | variables,
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )


_BASH = pytest.mark.skipif(sys.platform == "win32", reason="the script is bash's")

_BOTH = '["required_reviewers","branch_policy"]'


@_BASH
@pytest.mark.parametrize(
    ("repository", "passes"),
    [
        ("dahara-ai-labs/avikala", True),
        ("daharalabs/avikala", False),
        ("dahara-ai-labs/avikala-renamed", False),
        ("someone/avikala", False),
        ("", False),
    ],
)
def test_another_repository_is_refused_with_an_error(
    tmp_path: Path, repository: str, passes: bool
) -> None:
    done = _run_step("build", "publishes", tmp_path, GITHUB_REPOSITORY=repository)

    assert (done.returncode == 0) == passes, done.stdout + done.stderr
    if not passes:
        assert "::error::" in done.stdout
    assert _steps("build")[0]["name"] == "Require the repository that publishes"


@_BASH
@pytest.mark.parametrize(
    ("rules", "tags", "passes"),
    [
        (_BOTH, "tag v*", True),
        ('["branch_policy"]', "tag v*", False),
        ('["required_reviewers"]', "", False),
        # A rule of another kind, or for other names, holds nothing back.
        (_BOTH, "branch v*", False),
        (_BOTH, "branch main,tag v*", False),
        (_BOTH, "tag *", False),
        (_BOTH, "", False),
        ("[]", "", False),
        # No such environment, or one that cannot be read.
        ("", "", False),
    ],
)
def test_it_goes_on_only_if_every_upload_waits_for_a_reviewer_and_a_tag(
    tmp_path: Path, rules: str, tags: str, passes: bool
) -> None:
    """GitHub makes an environment that a run names and that is not there, with
    no rules. The step's own script, with a `gh` that answers as given."""
    asked = tmp_path / "asked"
    answers = [
        f"echo '{rules}'" if rules else "exit 1",
        f"echo '{tags}'" if tags else "true",
    ]
    _program(
        tmp_path,
        "gh",
        f'echo "$2" >> "{asked}"\n'
        f'case "$2" in *branch-policies) {answers[1]} ;; *) {answers[0]} ;; esac',
    )

    done = _run_step("build", "reviewer", tmp_path, GITHUB_REPOSITORY="owner/name")

    assert (done.returncode == 0) == passes, done.stdout + done.stderr
    if passes:
        assert asked.read_text(encoding="utf-8").split() == [
            f"repos/owner/name/environments/pypi-{name}{end}"
            for name in packages.PUBLISHED
            for end in ("", "/deployment-branch-policies")
        ]


_BUILT = [
    f"{module}-0.7.0{end}"
    for module in ("avikala", "avikala_app", "avikala_mcp", "langchain_avikala")
    for end in ("-py3-none-any.whl", ".tar.gz")
]


def _dist(folder: Path) -> str:
    """A ``dist/`` as the build leaves it, and the list of its hashes that the
    build job hands on."""
    (folder / "dist").mkdir()
    lines: list[str] = []
    for name in _BUILT:
        (folder / "dist" / name).write_text(name, encoding="utf-8")
        lines.append(f"{hashlib.sha256(name.encode()).hexdigest()}  {name}")
    return "\n".join(lines)


@_BASH
@pytest.mark.parametrize("project", packages.PUBLISHED)
def test_an_upload_takes_its_package_s_two_files(tmp_path: Path, project: str) -> None:
    hashes = _dist(tmp_path)

    done = _run_step("publish", "Take", tmp_path, SHA256=hashes, PROJECT=project)

    assert done.returncode == 0, done.stdout + done.stderr
    assert sorted(path.name for path in (tmp_path / "upload").iterdir()) == [
        f"{packages.module(project)}-0.7.0-py3-none-any.whl",
        f"{packages.module(project)}-0.7.0.tar.gz",
    ]


@_BASH
@pytest.mark.parametrize(
    "change",
    [
        "a file that was not built",
        "another wheel of the package",
        "a changed file",
        "a missing file",
    ],
)
@pytest.mark.parametrize(
    ("job", "word"), [("publish", "Take"), ("check", "Require the files")]
)
def test_nothing_goes_on_but_exactly_what_was_built(
    tmp_path: Path, job: str, word: str, change: str
) -> None:
    hashes = _dist(tmp_path)
    dist = tmp_path / "dist"
    if change == "a file that was not built":
        (dist / ".extra").write_text("x", encoding="utf-8")
    elif change == "another wheel of the package":
        (dist / "avikala-9.9.9-py3-none-any.whl").write_text("x", encoding="utf-8")
    elif change == "a changed file":
        (dist / _BUILT[0]).write_text("x", encoding="utf-8")
    else:
        (dist / _BUILT[0]).unlink()

    done = _run_step(job, word, tmp_path, SHA256=hashes, PROJECT="avikala")

    assert done.returncode != 0, done.stdout
    assert not list(tmp_path.glob("upload/*"))


@_BASH
@pytest.mark.parametrize(
    ("there", "passes"),
    [
        ("this build's files", True),
        # Another commit's, under the same version.
        ("another build's", False),
        ("this build's wheel and another's sdist", False),
        ("nothing", False),
        ("this build's wheel alone", False),
    ],
)
def test_a_package_is_uploaded_only_beside_one_of_the_same_build(
    tmp_path: Path, there: str, passes: bool
) -> None:
    """The step's own script, with a `curl` that answers as the index does and
    a `sleep` that does not."""
    hashes = _dist(tmp_path)
    mine = {line.split()[1]: line.split()[0] for line in hashes.splitlines()}
    wheel, sdist = _BUILT[0], _BUILT[1]
    files = {
        "this build's files": {wheel: mine[wheel], sdist: mine[sdist]},
        "another build's": {wheel: "0" * 64, sdist: "1" * 64},
        "this build's wheel and another's sdist": {
            wheel: mine[wheel],
            sdist: "1" * 64,
        },
        "nothing": {},
        "this build's wheel alone": {wheel: mine[wheel]},
    }[there]
    answer = tmp_path / "answer.json"
    answer.write_text(
        json.dumps(
            {
                "urls": [
                    {"filename": name, "digests": {"sha256": digest}}
                    for name, digest in files.items()
                ]
            }
        ),
        encoding="utf-8",
    )
    fetched = f'cat "{answer}"' if files else "exit 22"
    _program(tmp_path, "curl", f'echo "$@" >> "{tmp_path}/asked"\n{fetched}')
    _program(tmp_path, "sleep", "true")

    done = _run_step(
        "publish", "Wait", tmp_path, SHA256=hashes, NEEDS="avikala", TAG="v0.7.0"
    )

    assert (done.returncode == 0) == passes, done.stdout + done.stderr
    asked = (tmp_path / "asked").read_text(encoding="utf-8")
    assert "https://pypi.org/pypi/avikala/0.7.0/json" in asked


def test_the_build_stops_if_the_index_holds_another_build_of_the_version() -> None:
    script = _script("build")

    assert "python3 scripts/packages.py unpublished dist" in script
    assert script.index("packages.py build dist") < script.index("unpublished dist")


def test_every_other_job_waits_for_the_build() -> None:
    for name, job in _jobs().items():
        if name != "build":
            assert "build" in job["needs"], name
            # No condition of its own, which could run it after a skipped build.
            assert "if" not in job, name


def test_only_the_upload_may_ask_for_the_index_s_token() -> None:
    assert _workflow()["permissions"] == {}
    permissions = {name: job["permissions"] for name, job in _jobs().items()}

    assert permissions == {
        # `actions` to read the environments, below.
        "build": {"actions": "read", "contents": "read"},
        "check": {"contents": "read"},
        "publish": {"id-token": "write"},
    }


def test_the_upload_runs_nothing_of_the_repository() -> None:
    uses = [step["uses"].split("@")[0] for step in _steps("publish") if "uses" in step]

    assert uses == ["actions/download-artifact", ACTION]
    assert "scripts/" not in _script("publish")
    assert "uv " not in _script("publish")


def test_each_package_has_an_environment_of_its_own() -> None:
    publish = _jobs()["publish"]
    rows = publish["strategy"]["matrix"]["include"]

    assert [row["project"] for row in rows] == list(packages.PUBLISHED)
    assert publish["environment"]["name"] == "pypi-${{ matrix.project }}"
    assert publish["strategy"]["fail-fast"] is False
    # All wait for approval at once, so that one approval covers them.
    assert "max-parallel" not in publish["strategy"]


def test_a_package_is_uploaded_after_those_of_ours_that_it_needs() -> None:
    needs = {
        row["project"]: row["needs"].split()
        for row in _jobs()["publish"]["strategy"]["matrix"]["include"]
    }

    # `avikala[app]` and the app need each other; the app is the one that cannot
    # do without.
    assert needs == {
        "avikala": [],
        "avikala-app": ["avikala"],
        "avikala-mcp": ["avikala"],
        "langchain-avikala": ["avikala"],
    }
    wait = next(s for s in _steps("publish") if s.get("name", "").startswith("Wait"))
    upload = next(s for s in _steps("publish") if ACTION in s.get("uses", ""))
    assert _steps("publish").index(wait) < _steps("publish").index(upload)


def test_what_is_uploaded_is_what_was_built_and_checked() -> None:
    build, check, publish = (_script(job) for job in ("build", "check", "publish"))

    assert "python3 scripts/packages.py build dist" in build
    assert "shasum -a 256" in build
    assert "python3 scripts/packages.py install dist" in check
    for script in (check, publish):
        assert "shasum -a 256 --check --strict" in script
    # What was built is checked before anything of it is run.
    assert check.index("--check --strict") < check.index("packages.py")
    for job in ("check", "publish"):
        assert "packages.py build" not in _script(job), job
        assert "uv build" not in _script(job), job
    upload = next(s for s in _steps("publish") if ACTION in s.get("uses", ""))
    assert upload["with"]["packages-dir"] == "upload"
    assert upload["with"]["attestations"] is True
    # Another repository, or TestPyPI, is not this workflow's to choose.
    assert set(upload["with"]) == {"packages-dir", "attestations"}


def test_ci_takes_the_same_path_without_publishing() -> None:
    ci = yaml.safe_load((WORKFLOWS / "ci.yml").read_text(encoding="utf-8"))
    dry = ci["jobs"]["packages"]
    ran = [step["run"].strip() for step in dry["steps"] if "run" in step]
    published = _script("build") + "\n" + _script("check")

    for command in (
        "python3 scripts/packages.py build dist",
        "python3 scripts/packages.py install dist",
        "uv tool run --from twine==7.0.0 twine check --strict dist/*",
    ):
        assert command in "\n".join(ran), command
        assert command in published, command
    assert dry.get("permissions") is None
    assert "environment" not in dry
    assert ACTION not in str(dry)


def test_every_action_is_pinned_to_a_commit() -> None:
    for job in _jobs().values():
        for step in job["steps"]:
            if "uses" in step:
                assert re.fullmatch(r"[\w./-]+@[0-9a-f]{40}", step["uses"]), step


@pytest.mark.parametrize("workflow", [path.name for path in WORKFLOWS.glob("*.yml")])
def test_no_other_workflow_uploads(workflow: str) -> None:
    text = (WORKFLOWS / workflow).read_text(encoding="utf-8")
    uploads = [word for word in (ACTION, "uv publish", "twine upload") if word in text]

    assert uploads == ([ACTION] if workflow == "publish.yml" else [])
