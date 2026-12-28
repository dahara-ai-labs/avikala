"""A document process that sends what a request says, byte for byte, so that the
server's end can be given what the real loop never sends.

A request names the message as a text in which ``$id`` and ``$pid`` stand for the
request's number and this process. ``after`` is sent in the same write as the
answer, and ``later`` a moment after it.
"""

import json
import os
import struct
import sys
import time

_LENGTHS = struct.Struct(">II")

while len(head := sys.stdin.buffer.read(_LENGTHS.size)) == _LENGTHS.size:
    request = json.loads(sys.stdin.buffer.read(_LENGTHS.unpack(head)[0]))
    message = (
        request.get("message", '{"id": $id, "ok": {"pid": $pid}, "cpu": 0.1}')
        .replace("$id", str(request["id"]))
        .replace("$pid", str(os.getpid()))
        .encode()
    )
    os.write(
        1,
        _LENGTHS.pack(len(message), 0) + message + request.get("after", "").encode(),
    )
    if "later" in request:
        time.sleep(0.1)
        os.write(1, request["later"].encode())
