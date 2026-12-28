"""A document process that does what a request tells it to: the ways in which a
document could make the real one fail. It runs the real loop, `processes.serve`,
under the caps the server gives."""

import ctypes
import os
import signal
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any, NoReturn

from avikala_app.processes import serve

# The pipe to the server, before `serve` keeps standard output for itself.
_TO_SERVER = os.dup(1)


def _limits() -> dict[str, Any]:
    import resource

    return {
        "core": resource.getrlimit(resource.RLIMIT_CORE),
        "cpu": resource.getrlimit(resource.RLIMIT_CPU),
        "address_space": resource.getrlimit(resource.RLIMIT_AS),
    }


def _wait() -> NoReturn:
    while True:
        time.sleep(3600)


def _spin() -> NoReturn:
    while True:
        pass


def _flood(write: Callable[[], object]) -> NoReturn:
    while True:
        write()


def handle(request: dict[str, Any]) -> tuple[dict[str, Any], bytes]:
    match request["do"]:
        case "echo":
            said: str = request.get("said", "")
            return {"said": said, "pid": os.getpid()}, said.encode()
        case "bytes":
            return {}, bytes(request["count"])
        case "hang":
            _wait()
        case "hold_the_interpreter":
            # As native code that keeps the interpreter's lock while it works.
            ctypes.PyDLL(None).sleep(3600)
            _wait()
        case "spin":
            _spin()
        case "crash":
            os.kill(os.getpid(), signal.SIGSEGV)
            _wait()
        case "exit":
            os._exit(3)
        case "flood":
            _flood(lambda: os.write(_TO_SERVER, b"y\n" * 32768))
        case "print_flood":
            _flood(lambda: print("x" * 65536))
        case "stderr_flood":
            _flood(lambda: print("x" * 65536, file=sys.stderr))
        case "noisy":
            # As a native library that writes to standard output would.
            print("noise")
            os.write(1, b"native noise\n")
            return {"said": "after the noise"}, b""
        case "raise":
            raise ValueError("canary: a line of the document")
        case "no_memory":
            raise MemoryError
        case "burn":
            until = time.process_time() + request["seconds"]
            while time.process_time() < until:
                pass
            return {"pid": os.getpid()}, b""
        case "child":
            # A child of its own that holds its pipes and outlives it.
            child = subprocess.Popen(
                [sys.executable, "-c", "import time; time.sleep(3600)"],
                stdout=_TO_SERVER,
                pass_fds=(_TO_SERVER,),
            )
            Path(request["pid_file"]).write_text(str(child.pid))
            os._exit(3)
        case "limits":
            return _limits(), b""
        case "environment":
            return {"environment": dict(os.environ)}, b""
        case other:
            raise LookupError(other)


if __name__ == "__main__":
    serve(handle)
