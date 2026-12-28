"""``just modal-engine`` and ``just modal-session``: a session of one engine, run
from an export of the checked-out commit (``docs/modal-session.md``).

The engine's app mounts its source from where it was loaded, so it is loaded
from a ``git archive`` of the commit, as ``modal_target.py`` does for the Modal
target: nothing that Git does not track at that commit can reach Modal. A dry run
uploads nothing, and runs from the checkout as it is.

The standard library only, until the export is loaded.
"""

import os
import subprocess
import sys
import tempfile
from pathlib import Path

from modal_target import REPOSITORY, load_export


def main() -> int:
    arguments = sys.argv[1:]
    with tempfile.TemporaryDirectory(prefix="avikala-export-") as directory:
        if "--dry-run" not in arguments:
            try:
                load_export(REPOSITORY, Path(directory) / "export")
            except (OSError, subprocess.CalledProcessError) as error:
                print(
                    f"the commit could not be exported ({type(error).__name__}): "
                    "nothing was started",
                    file=sys.stderr,
                )
                return 1

        from avikala_modal import engine_session

        return engine_session.main(
            arguments, os.environ, sys.stdout, repository=REPOSITORY
        )


if __name__ == "__main__":
    sys.exit(main())
