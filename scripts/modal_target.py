"""``just modal-target``: one session of the Modal target, run from an export of
the checked-out commit (``docs/modal.md``).

What a session uploads, the wheels of the images, the source Modal mounts, the
requirements and the simulator's settings, is read from where the packages were
loaded. So they are loaded from a ``git archive`` of the commit, which holds what
Git tracks at it and nothing else: no ignored, untracked or uncommitted file can
reach Modal (D17). This script itself runs from the checkout, as would a module
beside it that it imported; a deployed session's check for a clean tree covers
those.

The standard library only, until the export is loaded.
"""

import io
import os
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path
from shutil import which

REPOSITORY = Path(__file__).resolve().parents[1]
SOURCES = ("core/src", "services/worker/src", "targets/modal/src")
"""Where the packages a session loads and uploads are, in the repository."""

_PACKAGES = ("slm_ocr", "slm_ocr_worker", "slm_ocr_modal")


def _git(repository: Path, *arguments: str) -> bytes:
    git = which("git")
    if git is None:
        raise OSError("git is not on PATH")
    return subprocess.run(  # noqa: S603 - fixed arguments, no shell
        [git, "-C", str(repository), *arguments], capture_output=True, check=True
    ).stdout


def load_export(repository: Path, destination: Path) -> Path:
    """Export the commit checked out in ``repository`` to ``destination``, which
    must not exist, and put its packages first on ``sys.path``. None of them may
    have been loaded yet."""
    if loaded := [name for name in _PACKAGES if name in sys.modules]:
        raise RuntimeError(f"already loaded: {', '.join(loaded)}")
    commit = _git(repository, "rev-parse", "HEAD").decode("ascii").strip()
    destination.mkdir(parents=True)
    export = destination.resolve()
    archive = _git(repository, "archive", "--format=tar", commit)
    with tarfile.open(fileobj=io.BytesIO(archive)) as files:
        files.extractall(export, filter="data")
    # Nothing is written beside the sources that are uploaded.
    sys.dont_write_bytecode = True
    sys.path[:0] = [str(export / source) for source in SOURCES]

    from slm_ocr_modal.target_session import EXPORT_MARKER

    (export / EXPORT_MARKER).write_text(f"{commit}\n", "ascii")
    return export


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="slm-ocr-export-") as directory:
        try:
            load_export(REPOSITORY, Path(directory) / "export")
        except (OSError, subprocess.CalledProcessError) as error:
            print(
                f"the commit could not be exported ({type(error).__name__}): "
                "nothing was started",
                file=sys.stderr,
            )
            return 1

        from slm_ocr_modal import target_session

        return target_session.main(
            sys.argv[1:], os.environ, sys.stdout, repository=REPOSITORY
        )


if __name__ == "__main__":
    sys.exit(main())
