"""Reading a target's answer while the document is still being sent (#217).

The gateway of the Kubernetes target refuses a call as soon as its headers are
in, and stops reading. It waits a second for the client to close and then closes
(Envoy's ``delayed_close_timeout``), which resets the connection with the body
unread. A client that has sent everything by then reads the refusal, as it does
for a small document. One that is still sending does not: its write fails, and
with it goes what had not been read. So a connection is read beside the writes
that can still be under way then, and what comes is kept for the client.

Those are the writes of more than ``_SHORT`` bytes. A shorter one is the
stream's own, with nothing done beside it. So a server that closes at once, as
the gateway does not, is met as it would be without this module: whether its
answer to a small request is read is a matter of which comes first.

This is done on the stream of each connection, which HTTPX's ``trace`` extension
gives as the connection is made: the client, its TLS, its proxy and its time
limits are as they were. The request that asks for it must not leave its
connection to be used again. ``Expect: 100-continue`` would not do instead: the
client does not wait for it, and Envoy answers it before it looks at the key or
the rate limit.
"""

import contextlib
from typing import Any

import anyio
import httpcore

# The events of ``trace`` that give a new stream: a connection, and TLS on one.
_STREAM_MADE = (".connect_tcp.complete", ".start_tls.complete")
# A write no longer than this is left to the system, which takes it at once or
# all but at once.
_SHORT = 1 << 16
# The most that is kept while writing: far above any refusal.
_KEPT = 1 << 20


def _read_while_writing(stream: httpcore.AsyncNetworkStream) -> None:
    """Have ``stream`` keep, for its reader, what comes while it is written."""
    read, write = stream.read, stream.write
    received = bytearray()

    async def keep_reading() -> None:
        # A connection that fails, as a reset one does, keeps what came.
        with contextlib.suppress(Exception):
            # At the bound, the rest stays unread and TCP holds the server back.
            while len(received) < _KEPT and (data := await read(65536)):
                received.extend(data)

    async def write_beside_reader(buffer: bytes, timeout: float | None) -> None:
        failure: Exception | None = None
        async with anyio.create_task_group() as tasks:
            tasks.start_soon(keep_reading)
            try:
                await write(buffer, timeout)
            except Exception as error:
                # Raised outside the group, which would wrap it.
                failure = error
            tasks.cancel_scope.cancel()
        if failure is not None:
            raise failure

    async def write_and_read(buffer: bytes, timeout: float | None = None) -> None:
        send = write_beside_reader if len(buffer) > _SHORT else write
        try:
            await send(buffer, timeout)
        except httpcore.WriteTimeout:
            raise
        except Exception as error:
            # A WriteError has the client read what came. Every failed send is
            # told as one: once the reader has seen the end of a TLS stream, a
            # write fails with an error that httpcore does not know.
            raise httpcore.WriteError(str(error)) from error

    async def read_what_came(max_bytes: int, timeout: float | None = None) -> bytes:
        if not received:
            return await read(max_bytes, timeout)
        data = bytes(received[:max_bytes])
        del received[:max_bytes]
        return data

    stream.write = write_and_read  # pyright: ignore[reportAttributeAccessIssue]
    stream.read = read_what_came  # pyright: ignore[reportAttributeAccessIssue]


async def read_while_sending(event: str, info: dict[str, Any]) -> None:
    """The ``trace`` extension of a request whose early answer must be read."""
    if event.endswith(_STREAM_MADE):
        _read_while_writing(info["return_value"])
