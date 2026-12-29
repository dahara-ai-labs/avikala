"""Run the engine, and end it when the process that asked for it is gone.

    python -m avikala.local.supervise LOG RUN_DIRECTORY COMMAND...

The command runs with its output in ``LOG``. It is ended, and ``RUN_DIRECTORY``
removed, when standard input reaches its end: when the process that holds the
other end closes it, or dies in any way, being killed included. So no engine is
left behind, on systems that have no signal for a parent's death.

If this process is killed outright, the one that started it ends the engine; on
Linux the kernel does too. On macOS, where both are killed outright at once, the
engine stays.
"""

import ctypes
import os
import shutil
import signal
import subprocess
import sys
import threading
from collections.abc import Sequence
from pathlib import Path

# How long an engine has to end once it is asked to, before it is killed.
GRACE_SECONDS = 10.0

_SIGNALS = ("SIGTERM", "SIGINT", "SIGHUP")

_PR_SET_PDEATHSIG = 1


# Ignored by pyright, which on another system than Linux sees no use of it.
def _die_with_parent() -> None:  # pyright: ignore  # pragma: no cover
    """Have Linux kill the command when this process dies. It runs in the new
    process, before the command does."""
    ctypes.CDLL(None).prctl(_PR_SET_PDEATHSIG, signal.SIGKILL)


def main(argv: Sequence[str] | None = None, *, watched: int = 0) -> int:
    """Run the command, and return its exit status. ``watched`` is the file
    descriptor whose end stops it."""
    log, run_directory, *command = sys.argv[1:] if argv is None else argv
    stop = threading.Event()

    def watch() -> None:
        # Not `sys.stdin`, whose lock a thread cannot hold as the process ends.
        while os.read(watched, 1024):
            pass
        stop.set()

    def asked(number: int, frame: object) -> None:
        stop.set()

    numbers = [getattr(signal, name) for name in _SIGNALS if hasattr(signal, name)]
    handlers = {number: signal.signal(number, asked) for number in numbers}
    try:
        with Path(log).open("wb") as written:
            engine = subprocess.Popen(  # noqa: S603 - a checked file
                command,
                # The engine runs in its own folder, whatever folder it is
                # asked from.
                cwd=Path(command[0]).parent,
                stdin=subprocess.DEVNULL,
                stdout=written,
                stderr=written,
                preexec_fn=_die_with_parent if sys.platform == "linux" else None,
            )
            threading.Thread(target=watch, daemon=True).start()
            while engine.poll() is None and not stop.wait(0.1):
                pass
            _end(engine)
    finally:
        for number, handler in handlers.items():
            signal.signal(number, handler)
        shutil.rmtree(run_directory, ignore_errors=True)
    return engine.returncode


def _end(engine: "subprocess.Popen[bytes]") -> None:
    if engine.poll() is None:
        engine.terminate()
        try:
            engine.wait(timeout=GRACE_SECONDS)
        except subprocess.TimeoutExpired:
            engine.kill()
            engine.wait()


if __name__ == "__main__":  # pragma: no cover - run as a process of its own
    sys.exit(main())
