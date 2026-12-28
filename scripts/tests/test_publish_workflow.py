"""The workflow that publishes the packages, ``.github/workflows/publish.yml``:
what can start it, what each job may do and in which order the uploads go."""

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


def test_it_builds_only_from_a_release_tag_of_this_repository() -> None:
    condition = _jobs()["build"]["if"]

    assert "github.repository == 'daharalabs/slm-ocr-pipeline'" in condition
    assert "github.ref_type == 'tag'" in condition
    assert "startsWith(github.ref_name, 'v')" in condition
    assert "||" not in condition
    script = _script("build")
    assert 'git merge-base --is-ancestor "$GITHUB_SHA" origin/main' in script
    assert 'python3 scripts/release_check.py "$TAG"' in script


@pytest.mark.skipif(sys.platform == "win32", reason="the script is bash's")
@pytest.mark.parametrize(
    ("rules", "passes"),
    [
        ('["required_reviewers","branch_policy"]', True),
        ('["branch_policy"]', False),
        ("[]", False),
        # No such environment, or one that cannot be read.
        ("", False),
    ],
)
def test_it_goes_on_only_if_every_upload_waits_for_a_reviewer(
    tmp_path: Path, rules: str, passes: bool
) -> None:
    """GitHub makes an environment that a run names and that is not there, with
    no reviewer. The step's own script, with a `gh` that answers ``rules``."""
    (step,) = [s for s in _steps("build") if "reviewer" in s.get("name", "")]
    gh = tmp_path / "gh"
    asked = tmp_path / "asked"
    answer = f"echo '{rules}'" if rules else "exit 1"
    gh.write_text(f'#!/bin/sh\necho "$2" >> "{asked}"\n{answer}\n', encoding="utf-8")
    gh.chmod(0o755)

    done = subprocess.run(  # noqa: S603 - the workflow's own script
        ["bash", "-e", "-o", "pipefail", "-c", step["run"]],  # noqa: S607
        env={
            "PATH": f"{tmp_path}{os.pathsep}{os.environ['PATH']}",
            "GITHUB_REPOSITORY": "owner/name",
        },
        capture_output=True,
        text=True,
        check=False,
    )

    assert (done.returncode == 0) == passes, done.stdout + done.stderr
    if passes:
        assert asked.read_text(encoding="utf-8").split() == [
            f"repos/owner/name/environments/pypi-{name}" for name in packages.PUBLISHED
        ]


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

    # `slm-ocr[app]` and the app need each other; the app is the one that cannot
    # do without.
    assert needs == {
        "slm-ocr": [],
        "slm-ocr-app": ["slm-ocr"],
        "slm-ocr-mcp": ["slm-ocr"],
    }
    wait = next(s for s in _steps("publish") if s.get("name", "").startswith("Wait"))
    upload = next(s for s in _steps("publish") if ACTION in s.get("uses", ""))
    assert _steps("publish").index(wait) < _steps("publish").index(upload)
    assert "https://pypi.org/pypi/$need/$version/json" in wait["run"]
    assert "exit 1" in wait["run"]


def test_what_is_uploaded_is_what_was_built_and_checked() -> None:
    build, check, publish = (_script(job) for job in ("build", "check", "publish"))

    assert "python3 scripts/packages.py build dist" in build
    assert "sha256sum" in build
    assert "python3 scripts/packages.py install dist" in check
    assert "sha256sum --check" in publish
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
