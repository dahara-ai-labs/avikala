"""A command as it is to be typed where this app is.

The app runs from a checkout of the repository, where a command of the project is
run with ``uv run``, or from an installed package, where it is run by its name
(#339). Every command that the app tells a person to run is written by ``as_run``.
"""

from pathlib import Path

_HERE = Path(__file__).resolve()


def as_run(command: str, module: Path = _HERE) -> str:
    """``command``, which begins with ``avikala``, behind ``uv run`` where
    ``module``, a file of this package, is in a checkout of the repository: at
    ``clients/app/src/avikala_app/`` under the workspace's lock file."""
    app, root = module.parents[1:3], module.parents[4:5]
    checkout = app[0].name == "src" and bool(root) and (root[0] / "uv.lock").is_file()
    return f"uv run {command}" if checkout else command
