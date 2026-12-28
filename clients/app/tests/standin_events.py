"""A process that is given one request and tells what it does, doing what the
request says: the ways in which reading a document could go wrong. It runs the
real process's end, `processes.telling`, under the caps the server gives.

The request is a JSON object whose ``do`` is a list of steps, done one after
another; after the last one the process ends."""

import ctypes
import json
import os
import signal
import struct
import sys
import time
from pathlib import Path
from typing import Any

from slm_ocr_app.processes import telling


def _wait() -> None:
    while True:
        time.sleep(3600)


def main() -> None:
    with telling(beat=0.05) as (request, say):
        # What the server's end reads from, to send what a teller never would.
        raw = say.descriptor
        for step in json.loads(request)["do"]:
            _do(step, say, raw)


def _do(step: dict[str, Any], say: Any, raw: int) -> None:
    match step:
        case {"say": str(said)}:
            say(said.encode())
        case {"say_bytes": int(count)}:
            say(bytes(count))
        case {"sleep": seconds}:
            time.sleep(seconds)
        case {"gate": str(path)}:
            while not Path(path).exists():
                time.sleep(0.01)
        case {"hang": True}:  # Alive, and telling nothing new.
            _wait()
        case {"freeze": True}:  # As native code that keeps the interpreter's lock.
            ctypes.PyDLL(None).sleep(3600)
        case {"crash": True}:
            os.kill(os.getpid(), signal.SIGSEGV)
            _wait()
        case {"exit": int(status)}:
            os._exit(status)
        case {"raise": str(message)}:
            raise ValueError(message)
        case {"claim": int(length)}:  # A frame said to be longer than it is.
            say.flush()
            os.write(raw, struct.pack(">I", length) + b"abc")
            _wait()
        case {"flood": True}:
            while True:
                say(b"x" * 65536)
        case {"print": str(said)}:
            print(said)
            print(said, file=sys.stderr)
            os.write(1, said.encode())
        case {"report": str(path)}:
            Path(path).write_text(
                json.dumps(
                    {
                        "pid": os.getpid(),
                        "environment": dict(os.environ),
                        "arguments": sys.argv[1:],
                    }
                )
            )
        case other:
            raise LookupError(str(other))


if __name__ == "__main__":
    main()
