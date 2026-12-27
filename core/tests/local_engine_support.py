"""A stand-in for the local engine's files: an archive whose ``llama-server`` is
a few lines of Python, and two small files for a recogniser, served by a server
on this machine and pinned as they are.

It imports nothing of the tests, so that ``scripts/install_smoke.py`` can use it
with an installed ``slm-ocr``.
"""

import hashlib
import io
import json
import platform
import sys
import tarfile
import threading
from collections.abc import Generator, Mapping
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field, replace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from slm_ocr.local.engine import Local
from slm_ocr.local.pins import PinnedFile, Pins, Recogniser

COMMIT = "0123456789abcdef0123456789abcdef01234567"
SERVER = "llama-b1/llama-server"
ENGINE_PATH = "/releases/download/b1/llama-b1-bin-stand-in.tar.gz"
WEIGHTS_PATH = f"/org/model/resolve/{COMMIT}/model.gguf"
PROJECTOR_PATH = f"/org/model/resolve/{COMMIT}/mmproj.gguf"

READ = "what the stand-in engine read"

# The stand-in `llama-server`. What it does is chosen by STANDIN_MODE, and it
# writes its process ID to STANDIN_PID and its command line to STANDIN_ARGS.
_LLAMA_SERVER = r"""
import json, os, signal, sys, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

mode = os.environ.get("STANDIN_MODE", "")
arguments = sys.argv[1:]
port = int(arguments[arguments.index("--port") + 1])
key = os.environ.get("LLAMA_API_KEY", "")
written_as = {"STANDIN_PID": str(os.getpid()), "STANDIN_ARGS": json.dumps(arguments)}
for name, value in written_as.items():
    if path := os.environ.get(name):
        with open(path, "w") as written:
            written.write(value)
print("the stand-in engine started", flush=True)
if mode == "exit":
    sys.exit("out of memory")
if mode == "ignore-term":
    signal.signal(signal.SIGTERM, signal.SIG_IGN)


class Handler(BaseHTTPRequestHandler):
    def answer(self, status, body):
        sent = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(sent)))
        self.end_headers()
        self.wfile.write(sent)

    def do_GET(self):
        self.answer(503 if mode == "never-ready" else 200, {})

    def do_POST(self):
        self.rfile.read(int(self.headers["Content-Length"]))
        if self.headers.get("Authorization") != "Bearer " + key:
            return self.answer(401, {})
        if mode == "die":
            os._exit(9)
        if mode == "slow":
            time.sleep(60)
        message = {"role": "assistant", "content": "what the stand-in engine read"}
        choice = {"index": 0, "finish_reason": "stop", "message": message}
        usage = {"prompt_tokens": 1, "completion_tokens": 1}
        self.answer(200, {"choices": [choice], "usage": usage})

    def log_message(self, *args):
        pass


ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()
"""


def archive(files: Mapping[str, bytes]) -> bytes:
    packed = io.BytesIO()
    with tarfile.open(fileobj=packed, mode="w:gz") as tar:
        for name, content in files.items():
            member = tarfile.TarInfo(name)
            member.size = len(content)
            member.mode = 0o755
            tar.addfile(member, io.BytesIO(content))
    return packed.getvalue()


def engine_archive() -> bytes:
    program = f"#!{sys.executable}\n{_LLAMA_SERVER}"
    return archive({SERVER: program.encode()})


@dataclass
class FileServer:
    """What a local server holds, by path, and what it was asked for."""

    base_url: str = ""
    files: dict[str, bytes] = field(default_factory=dict[str, bytes])
    asked: list[str] = field(default_factory=list[str])

    def pin(self, path: str, content: bytes) -> PinnedFile:
        """``content`` served at ``path``, and pinned as it is now."""
        self.files[path] = content
        return PinnedFile(
            name=path.rsplit("/", 1)[-1],
            url=f"{self.base_url}{path}",
            size=len(content),
            sha256=hashlib.sha256(content).hexdigest(),
        )


@contextmanager
def file_server() -> Generator[FileServer]:
    served = FileServer()

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            served.asked.append(self.path)
            content = served.files.get(self.path)
            if content is None:
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header("Content-Length", str(len(content)))
            self.end_headers()
            self.wfile.write(content)

        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            pass

    http = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=http.serve_forever, daemon=True)
    thread.start()
    served.base_url = f"http://127.0.0.1:{http.server_address[1]}"
    try:
        yield served
    finally:
        http.shutdown()
        http.server_close()
        thread.join()


def dumped(local: Local) -> str:
    """``local``, for a process of its own to ``load``."""
    described = asdict(replace(local, cache=None, layout_files=()))
    return json.dumps({"pins": described["pins"], "cache": str(local.cache)})


def load(text: str) -> Local:
    given = json.loads(text)
    pins = given["pins"]
    recognisers = {
        name: Recogniser(
            **recogniser
            | {
                "weights": PinnedFile(**recogniser["weights"]),
                "projector": PinnedFile(**recogniser["projector"]),
            }
        )
        for name, recogniser in pins["recognisers"].items()
    }
    return Local(
        cache=Path(given["cache"]),
        pins=Pins(
            **pins
            | {
                "engine": PinnedFile(**pins["engine"]),
                "recognisers": recognisers,
                "platform": tuple(pins["platform"]),
            }
        ),
    )


def standin_pins(served: FileServer) -> Pins:
    """The local engine made of stand-in files that ``served`` holds, for the
    computer this runs on."""
    return Pins(
        engine=served.pin(ENGINE_PATH, engine_archive()),
        server=SERVER,
        recognisers={
            "glm-ocr": Recogniser(
                served_as="zai-org/GLM-OCR",
                directory="GLM-OCR-GGUF",
                revision=COMMIT,
                weights=served.pin(WEIGHTS_PATH, b"the weights"),
                projector=served.pin(PROJECTOR_PATH, b"the projector"),
                licence="MIT",
            )
        },
        platform=(platform.system(), platform.machine()),
    )


def stand_in_installed(served: FileServer, cache: Path) -> Pins:
    """``standin_pins``, with their files already in ``cache``."""
    pins = standin_pins(served)
    weights = cache / "GLM-OCR-GGUF" / COMMIT
    weights.mkdir(parents=True)
    (cache / pins.engine.name).write_bytes(served.files[ENGINE_PATH])
    (weights / "model.gguf").write_bytes(served.files[WEIGHTS_PATH])
    (weights / "mmproj.gguf").write_bytes(served.files[PROJECTOR_PATH])
    return pins
