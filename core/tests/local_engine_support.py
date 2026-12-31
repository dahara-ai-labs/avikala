"""A stand-in for the local engine's files: an archive whose ``llama-server`` is
a few lines of Python, and two small files for a recogniser, served by a server
on this machine and pinned as they are.

It imports nothing of the tests, so that ``scripts/install_smoke.py`` can use it
with an installed ``avikala``.
"""

import hashlib
import io
import json
import platform
import socketserver
import sys
import tarfile
import threading
from collections.abc import Generator, Mapping
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field, replace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from avikala.local.engine import DEFAULT_PROFILE, Local
from avikala.local.pins import DecisionModel, PinnedFile, Pins, Recogniser
from avikala.result import (
    Element,
    ElementError,
    ElementStatus,
    ElementType,
    Page,
    PageUnit,
    Result,
    TextFormat,
)

COMMIT = "0123456789abcdef0123456789abcdef01234567"
SERVER = "llama-b1/llama-server"
ENGINE_PATH = "/releases/download/b1/llama-b1-bin-stand-in.tar.gz"
WEIGHTS_PATH = f"/org/model/resolve/{COMMIT}/model.gguf"
PROJECTOR_PATH = f"/org/model/resolve/{COMMIT}/mmproj.gguf"
DECIDER_PATH = f"/org/decider/resolve/{COMMIT}/decider.gguf"

READ = "what the stand-in engine read"

# The stand-in `llama-server`. What it does is chosen by STANDIN_MODE, and it
# writes its process ID to STANDIN_PID and its command line to STANDIN_ARGS.
# Asked a typed question, it writes each question to STANDIN_ASKED and answers
# what the text says: "[invoice 0.9]" gives that option that probability and
# "[invoice 0.9/0.3]" the second one where the options do not start with
# "invoice";
# with neither it is sure of "other". "[refuse]" has the question refused.
_LLAMA_SERVER = r"""
import json, os, re, signal, socketserver, sys, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

mode = os.environ.get("STANDIN_MODE", "")
arguments = sys.argv[1:]
port = int(arguments[arguments.index("--port") + 1])
key = os.environ.get("LLAMA_API_KEY", "")
# The command line wins over the variable.
if "--alias" in arguments:
    named = arguments[arguments.index("--alias") + 1]
else:
    named = os.environ.get("LLAMA_ARG_ALIAS", "model")
names = sorted(named.split(","))
written_as = {
    "STANDIN_PID": str(os.getpid()),
    "STANDIN_ARGS": json.dumps(arguments),
    "STANDIN_FOLDER": os.getcwd(),
}
for name, value in written_as.items():
    if path := os.environ.get(name):
        with open(path, "w") as written:
            written.write(value)
print("the stand-in engine started", flush=True)
if mode == "exit":
    sys.exit("out of memory")
if mode == "slow-bind":
    time.sleep(2)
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

    def allowed(self):
        return self.headers.get("Authorization") == "Bearer " + key

    # As llama-server: only its health is told without the key.
    def do_GET(self):
        if self.path == "/health":
            return self.answer(503 if mode == "never-ready" else 200, {})
        if not self.allowed():
            return self.answer(401, {})
        self.answer(200, {"data": [{"id": names[0], "aliases": names}]})

    def decide(self, asked):
        if path := os.environ.get("STANDIN_ASKED"):
            with open(path, "a") as written:
                written.write(json.dumps([os.getpid(), asked]) + "\n")
        if mode == "die":
            os._exit(9)
        if mode == "slow":
            print("asked", flush=True)
            time.sleep(60)
        text = asked["state"]["text"]
        if "[refuse]" in text:
            return self.answer(400, {"error": {"message": text}})
        if "[fail]" in text:
            return self.answer(500, {"error": {"message": text}})
        options = list(asked["questions"]["q"]["criteria"])
        given = dict.fromkeys(options, 0.0) | {"other": 1.0}
        if said := re.search(r"\[(\w+) ([0-9.]+)(?:/([0-9.]+))?\]", text):
            name, first, second = said.groups()
            value = float(second if second and options[0] != "invoice" else first)
            rest = (1 - value) / (len(options) - 1)
            given = dict.fromkeys(options, rest) | {name: value}
        if mode == "garbled":
            del given[options[0]]
        if mode == "beyond":
            given[options[0]] = 1.5
        self.answer(200, {"answers": {"q": {"probabilities": given}}})

    def do_POST(self):
        sent = self.rfile.read(int(self.headers["Content-Length"]))
        if not self.allowed():
            return self.answer(401, {})
        if self.path == "/v1/systemone":
            return self.decide(json.loads(sent))
        asked = json.loads(sent)
        if mode == "die":
            os._exit(9)
        if mode == "slow":
            print("asked", flush=True)
            time.sleep(60)
        read = "what the stand-in engine read"
        if mode == "table":
            read = "| a | b |\n|---|---|\n| 1 | 2 |"
        message = {"role": "assistant", "content": read}
        choice = {"index": 0, "finish_reason": "stop", "message": message}
        if asked.get("logprobs"):
            # As llama-server when asked, and sure of every token.
            choice["logprobs"] = {"content": [{"token": read, "logprob": 0.0}]}
        usage = {"prompt_tokens": 1, "completion_tokens": 1}
        self.answer(200, {"choices": [choice], "usage": usage})

    def log_message(self, *args):
        pass


class Server(ThreadingHTTPServer):
    # Without the lookup of this computer's name that `HTTPServer` makes between
    # binding and listening, which takes half a minute on a macOS CI runner.
    def server_bind(self):
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]


Server(("127.0.0.1", port), Handler).serve_forever()
"""


class _Server(ThreadingHTTPServer):
    """As the stand-in engine's: no lookup of this computer's name."""

    def server_bind(self) -> None:
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = (
            str(self.server_address[0]),
            int(self.server_address[1]),
        )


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

    http = _Server(("127.0.0.1", 0), Handler)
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
    decider = pins["decider"]
    return Local(
        cache=Path(given["cache"]),
        pins=Pins(
            **pins
            | {
                "decider": decider
                and DecisionModel(
                    **decider | {"weights": PinnedFile(**decider["weights"])}
                ),
                "engine": PinnedFile(**pins["engine"]),
                "recognisers": recognisers,
                "platform": tuple(pins["platform"]),
            }
        ),
    )


@dataclass
class Stranger:
    """A server of somebody else's, which answers 200 to whatever it is asked,
    and what it was sent."""

    port: int
    asked: list[str] = field(default_factory=list[str])
    documents: list[bytes] = field(default_factory=list[bytes])


@contextmanager
def stranger() -> Generator[Stranger]:
    other = Stranger(port=0)

    class Handler(BaseHTTPRequestHandler):
        def answer(self) -> None:
            body = b'{"data": [{"id": "zai-org/GLM-OCR", "aliases": []}]}'
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:
            other.asked.append(self.path)
            self.answer()

        def do_POST(self) -> None:
            other.asked.append(self.path)
            other.documents.append(self.rfile.read(int(self.headers["Content-Length"])))
            self.answer()

        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            pass

    http = _Server(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=http.serve_forever, daemon=True)
    thread.start()
    other.port = http.server_address[1]
    try:
        yield other
    finally:
        http.shutdown()
        http.server_close()
        thread.join()


def standin_pins(served: FileServer) -> Pins:
    """The local engine made of stand-in files that ``served`` holds, for the
    computer this runs on."""
    glm = Recogniser(
        served_as="zai-org/GLM-OCR",
        directory="GLM-OCR-GGUF",
        revision=COMMIT,
        weights=served.pin(WEIGHTS_PATH, b"the weights"),
        projector=served.pin(PROJECTOR_PATH, b"the projector"),
        licence="MIT",
    )
    # The default recogniser's, made of the same two files.
    default = replace(glm, served_as="PaddlePaddle/PaddleOCR-VL-1.8")
    return Pins(
        engine=served.pin(ENGINE_PATH, engine_archive()),
        server=SERVER,
        recognisers={"glm-ocr": glm, DEFAULT_PROFILE: default},
        platform=(platform.system(), platform.machine()),
        decider=DecisionModel(
            served_as="org/decider",
            directory="decider-GGUF",
            revision=COMMIT,
            weights=served.pin(DECIDER_PATH, b"the decider"),
            licence="Apache-2.0",
        ),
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


def decider_installed(served: FileServer, cache: Path) -> Pins:
    """``stand_in_installed``, with the decision model's file too."""
    pins = stand_in_installed(served, cache)
    weights = cache / "decider-GGUF" / COMMIT
    weights.mkdir(parents=True)
    (weights / "decider.gguf").write_bytes(served.files[DECIDER_PATH])
    return pins


def result_of(
    markdown: str,
    *,
    read: tuple[str, ...] | None = None,
    failed: bool = False,
    html: bool = False,
) -> Result:
    """A result of one page with ``markdown``, of which the texts ``read`` were
    read, as tables where ``html``; ``failed`` adds an element that was not.
    Without ``read``, a few words were, wherever the Markdown holds anything."""
    if read is None:
        read = ("a few words that were read",) if markdown.strip() else ()
        if failed:
            read = ()
    box = (0.0, 0.0, 1.0, 1.0)
    elements = [
        Element(
            id=f"p1-{number}",
            type=ElementType.TABLE if html else ElementType.PARAGRAPH,
            page=1,
            bounding_box=box,
            reading_order=number,
            status=ElementStatus.SUCCEEDED,
            text=text,
            text_format=TextFormat.HTML if html else None,
        )
        for number, text in enumerate(read)
    ]
    if failed:
        elements.append(
            Element(
                id="p1-99",
                type=ElementType.PARAGRAPH,
                page=1,
                bounding_box=box,
                reading_order=99,
                status=ElementStatus.FAILED,
                error=ElementError(message="it could not be read"),
            )
        )
    page = Page(number=1, width=612, height=792, unit=PageUnit.POINT)
    return Result(
        schema_version="1.1.0",
        pages=(page,),
        markdown=markdown,
        elements=tuple(elements),
    )
