"""Keep a run off the network with macOS's ``sandbox-exec``, and check that the
rule does: a rule can read as loopback only and let connections out."""

import shutil
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path

from slm_ocr_bench.blind import METHOD

RULE = METHOD / "loopback-only.sb"

# Run inside the sandbox. 192.0.2.1 is an address for documentation (RFC 5737):
# nothing answers there, and a rule that refuses it does so before any packet.
_PROBE = """
import socket, sys
out = socket.socket()
out.settimeout(3)
try:
    out.connect(("192.0.2.1", 9))
except PermissionError:
    pass
except OSError as error:
    sys.exit(f"the rule did not refuse an outside address: {error!r}")
else:
    sys.exit("the rule let a connection to an outside address through")
server = socket.socket()
server.bind(("127.0.0.1", 0))
server.listen(1)
socket.create_connection(server.getsockname(), 3).close()
"""


class OfflineError(Exception):
    """A run that cannot be shown to be off the network."""


def sandboxed(command: Sequence[str], rule: Path = RULE) -> list[str]:
    return ["sandbox-exec", "-f", str(rule), *command]


def check_blocks(rule: Path = RULE) -> None:
    """Raise unless ``rule`` refuses an outside address and leaves loopback."""
    if shutil.which("sandbox-exec") is None:
        raise OfflineError("there is no sandbox-exec here: it is macOS's")
    probe = subprocess.run(  # noqa: S603 - this interpreter and the probe above
        sandboxed([sys.executable, "-I", "-c", _PROBE], rule),
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    if probe.returncode != 0:
        raise OfflineError(f"{rule}: {probe.stderr.strip()[-300:]}")
