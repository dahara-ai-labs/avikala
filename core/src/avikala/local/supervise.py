"""Run the engine, and end it when the process that asked for it is gone.

    python -m avikala.local.supervise LOG RUN_DIRECTORY COMMAND...

The command runs with its output in ``LOG``. It is ended, and ``RUN_DIRECTORY``
removed, when standard input reaches its end: when the process that holds the
other end closes it, or dies in any way, being killed included. So no engine is
left behind, on systems that have no signal for a parent's death.

If this process is killed outright, the one that started it ends the engine; on
Linux the kernel does too, and on Windows the engine is in a job that the system
ends with this process. On macOS, where both are killed outright at once, the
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

# Of Windows' jobs: the information that holds a job's limits, and the limit that
# ends the job's processes once nothing holds the job.
_EXTENDED_LIMITS = 9
_KILL_ON_JOB_CLOSE = 0x2000


# Ignored by pyright, which on another system than Linux sees no use of it.
def _die_with_parent() -> None:  # pyright: ignore  # pragma: no cover
    """Have Linux kill the command when this process dies. It runs in the new
    process, before the command does."""
    ctypes.CDLL(None).prctl(_PR_SET_PDEATHSIG, signal.SIGKILL)


def _end_with_this_process() -> None:  # pragma: no cover - Windows alone
    """Put this process in a job of its own on Windows. What it starts is in the
    job too, and the system ends all of it when this process ends, however it
    ends: the job is held by a handle that nothing else has."""
    if sys.platform != "win32":
        return
    from ctypes import wintypes

    class Basic(ctypes.Structure):
        _fields_ = (
            ("process_time", ctypes.c_int64),
            ("job_time", ctypes.c_int64),
            ("limit_flags", wintypes.DWORD),
            ("least_working_set", ctypes.c_size_t),
            ("most_working_set", ctypes.c_size_t),
            ("active_processes", wintypes.DWORD),
            ("affinity", ctypes.c_size_t),
            ("priority_class", wintypes.DWORD),
            ("scheduling_class", wintypes.DWORD),
        )

    class Extended(ctypes.Structure):
        _fields_ = (
            ("basic", Basic),
            ("io", ctypes.c_uint64 * 6),
            ("process_memory", ctypes.c_size_t),
            ("job_memory", ctypes.c_size_t),
            ("peak_process_memory", ctypes.c_size_t),
            ("peak_job_memory", ctypes.c_size_t),
        )

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateJobObjectW.restype = wintypes.HANDLE
    kernel32.CreateJobObjectW.argtypes = (wintypes.LPVOID, wintypes.LPCWSTR)
    kernel32.SetInformationJobObject.argtypes = (
        wintypes.HANDLE,
        ctypes.c_int,
        wintypes.LPVOID,
        wintypes.DWORD,
    )
    kernel32.GetCurrentProcess.restype = wintypes.HANDLE
    kernel32.AssignProcessToJobObject.argtypes = (wintypes.HANDLE, wintypes.HANDLE)

    limits = Extended()
    limits.basic.limit_flags = _KILL_ON_JOB_CLOSE
    job = kernel32.CreateJobObjectW(None, None)
    done = (
        job
        and kernel32.SetInformationJobObject(
            job, _EXTENDED_LIMITS, ctypes.byref(limits), ctypes.sizeof(limits)
        )
        and kernel32.AssignProcessToJobObject(job, kernel32.GetCurrentProcess())
    )
    if not done:
        raise ctypes.WinError(ctypes.get_last_error())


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
    _end_with_this_process()
    sys.exit(main())
