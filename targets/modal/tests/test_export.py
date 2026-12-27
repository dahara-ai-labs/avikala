"""What a session uploads is what Git tracks at the commit: an export of it
(``scripts/modal_target.py``). Nothing here contacts Modal."""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from shutil import which
from typing import Any

import pytest

from slm_ocr_modal import budget

REPOSITORY = Path(__file__).resolve().parents[3]
PROBE = Path(__file__).with_name("export_probe.py")

# Where files are built into a wheel or mounted from.
PACKAGES = (
    "core/src/slm_ocr",
    "services/worker/src/slm_ocr_worker",
    "targets/modal/src/slm_ocr_modal",
)
# Git ignores these, at any depth; the last it does not know.
PLANTED = (".env", "data/planted.py", "proxy.api-key", "untracked_planted.py")
TRACKED = "targets/modal/src/slm_ocr_modal/budget.py"


def git(directory: Path, *arguments: str) -> str:
    found = which("git")
    assert found
    done = subprocess.run(  # noqa: S603 - fixed arguments, no shell
        [
            found,
            "-C",
            str(directory),
            "-c",
            "user.name=a",
            "-c",
            "user.email=a@example.invalid",
            "-c",
            "commit.gpgsign=false",
            *arguments,
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    return done.stdout


@pytest.fixture(scope="module")
def repository(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """This checkout's files as they are, committed in a repository of their
    own, with files planted that are in no commit."""
    copy = tmp_path_factory.mktemp("repository")
    listed = git(
        REPOSITORY, "ls-files", "-z", "--cached", "--others", "--exclude-standard"
    )
    for name in filter(None, listed.split("\0")):
        source = REPOSITORY / name
        if source.is_symlink() or source.is_file():
            (copy / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, copy / name, follow_symlinks=False)
    git(copy, "init", "--initial-branch=main")
    git(copy, "add", "-A")
    git(copy, "commit", "-m", "the checkout")
    for directory in (*PACKAGES, "simulator", "targets/modal"):
        for name in PLANTED:
            path = copy / directory / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("planted = 's3cret'\n")
    with (copy / TRACKED).open("a") as tracked:
        tracked.write("# not committed\n")
    return copy


@pytest.fixture(scope="module")
def uploaded(repository: Path) -> dict[str, Any]:
    done = subprocess.run(  # noqa: S603 - this interpreter, on our script
        [sys.executable, str(PROBE), str(repository)],
        capture_output=True,
        text=True,
    )
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout.splitlines()[-1])


def is_planted(path: str) -> bool:
    return path.endswith((".env", ".api-key", "planted.py"))


def test_the_planted_files_are_ones_git_would_not_show(repository: Path) -> None:
    """The check of a clean tree sees only the untracked file and the change."""
    shown = git(repository, "status", "--porcelain", "--untracked-files=all")

    assert "data/planted.py" not in shown
    assert "proxy.api-key" not in shown
    assert ".env" not in shown


def test_the_wheels_hold_only_what_is_committed(uploaded: dict[str, Any]) -> None:
    names: list[str] = uploaded["wheels"]

    assert "slm_ocr_modal/target_session.py" in names
    assert "slm_ocr/pipeline/models.py" in names
    assert "slm_ocr_worker/logs.py" in names
    assert [name for name in names if is_planted(name)] == []


@pytest.mark.parametrize("engine", ["vllm-glm-ocr", "simulator"])
def test_the_mounted_source_holds_only_what_is_committed(
    uploaded: dict[str, Any], engine: str
) -> None:
    mounted: list[str] = uploaded["mounted"][engine]

    assert TRACKED in mounted
    assert [name for name in mounted if is_planted(name)] == []


def test_what_is_uploaded_is_the_commit(
    uploaded: dict[str, Any], repository: Path
) -> None:
    assert uploaded["commit"] == git(repository, "rev-parse", "HEAD").strip()
    assert uploaded["others"] == [
        "targets/modal/requirements.txt",
        "simulator/config.yaml",
    ]
    # A change that is not committed is not uploaded either.
    assert uploaded["last_line"] != "# not committed"


def script(repository: Path, *arguments: str, home: Path) -> str:
    """``just modal-target`` in ``repository``, with no client to reach Modal."""
    done = subprocess.run(  # noqa: S603 - this interpreter, on our script
        [sys.executable, str(repository / "scripts/modal_target.py"), *arguments],
        capture_output=True,
        text=True,
        env=os.environ
        | {"HOME": str(home), "USERPROFILE": str(home)}
        | {"SLM_OCR_MODAL_BUDGET": "50"},
    )
    return done.stdout + done.stderr


def test_the_command_runs_from_its_script(repository: Path, tmp_path: Path) -> None:
    printed = script(repository, "--help", home=tmp_path)

    assert "--deploy" in printed
    assert "--engine-header" in printed


def test_the_script_s_session_knows_it_runs_from_an_export(
    repository: Path, tmp_path: Path
) -> None:
    """With no ledger it stops before it would do anything, and after it has
    taken the export for one."""
    budget.create_ledger(tmp_path / ".config/slm-ocr/modal-ledger.json")

    printed = script(repository, "simulator", "--deploy", home=tmp_path)

    commit = git(repository, "rev-parse", "HEAD").strip()
    assert f"uploads commit {commit[:12]}" in printed
    assert "not an export" not in printed
    # The planted files make the tree one that may not be deployed from.
    assert "uncommitted changes" in printed
