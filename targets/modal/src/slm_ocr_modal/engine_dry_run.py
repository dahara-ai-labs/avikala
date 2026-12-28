"""What ``just modal-session <engine> --dry-run`` puts in Modal's place, so that
every step of the session can be run with no Modal and no spend.

A server on this machine stands where Modal's proxy does: it refuses a request
without the proxy's headers, and either answers as a small stand-in engine or
passes the request to the engine at ``--engine-url``, such as the simulator. A
stand-in for Modal counts a container while requests arrive, holds the timeline
and the compile cache, and takes the signal and the stop. The guard keeps a
ledger of its own in the run directory, so the real one is never touched.

Nothing it says of speed, memory or recognition means anything.
"""

import base64
import json
import subprocess
import threading
import time
from collections.abc import Callable, Generator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO
from pathlib import Path
from shutil import which
from typing import Any, cast

import httpx
from PIL import Image

from slm_ocr.pipeline.profiles import load_profile
from slm_ocr_modal import cold_start, weights
from slm_ocr_modal.budget import (
    BillingSpendReader,
    Budget,
    Guard,
    create_ledger,
    engine_resources,
)
from slm_ocr_modal.engine_cloud import RunningContainer
from slm_ocr_modal.engines import EngineSpec
from slm_ocr_modal.session import Admitted, AppRow

HEADERS = {"Modal-Key": "dry-run-key", "Modal-Secret": "dry-run-secret"}
SIMULATOR_MODEL = "test/recogniser"
"""The name the simulator's settings serve (``simulator/config.yaml``)."""

APP_ID = "ap-dry-run"

# The stand-in's template and text prompt, in tokens.
_TEXT_TOKENS = 7
_ENCODER_LIMIT = 6084
# A container that had no request for this long has scaled down.
_IDLE_SECONDS = 0.5
# A long request is held, for the engine to be stopped while it runs.
_HELD_SECONDS = 5.0
# The simulator answers with what it was sent, which a parse's limit would cut.
_SIMULATOR_TOKENS = 100_000


class _State:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.active = 0
        self.last = 0.0
        self.stopping = threading.Event()
        self.containers = 0
        self.app_running = False

    def running(self) -> bool:
        idle = time.monotonic() - self.last
        return self.containers > 0 and (self.active > 0 or idle < _IDLE_SECONDS)


def _handler(
    spec: EngineSpec, state: _State, upstream: str | None
) -> type[BaseHTTPRequestHandler]:
    geometry = load_profile(spec.profile).geometry

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: object) -> None:  # noqa: A002
            pass

        def _send(self, status: int, value: object) -> None:
            body = json.dumps(value).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _refused(self) -> bool:
            if all(self.headers.get(name) == value for name, value in HEADERS.items()):
                return False
            self._send(401, {"error": {"message": "missing credentials"}})
            return True

        @contextmanager
        def _served(self) -> Generator[None]:
            with state.lock:
                if not state.running():
                    state.containers += 1
                state.active += 1
                state.last = time.monotonic()
            try:
                yield
            finally:
                with state.lock:
                    state.active -= 1
                    state.last = time.monotonic()

        def _stopping(self) -> bool:
            """Whether a stopped engine turns this request away. Once it has
            nothing left to do, the next request finds a new one."""
            if not state.stopping.is_set():
                return False
            if self.path == "/health" and state.active <= 1:
                state.stopping.clear()
                return False
            self._send(503, {"error": {"message": "the engine is stopping"}})
            return True

        def do_GET(self) -> None:
            if self._refused():
                return
            with self._served():
                if self._stopping():
                    return
                if upstream is not None:
                    self._forward(None)
                elif self.path in ("/version", "/server_info"):
                    version = spec.image.version.removeprefix("v")
                    self._send(200, {"version": version})
                else:
                    self._send(200 if self.path == "/health" else 404, {})

        def do_POST(self) -> None:
            raw = self.rfile.read(int(self.headers.get("Content-Length", "0")))
            if self._refused():
                return
            with self._served():
                if self._stopping():
                    return
                asked = cast("dict[str, Any]", json.loads(raw))
                held = bool(asked.get("ignore_eos"))
                stopped = held and state.stopping.wait(_HELD_SECONDS)
                if upstream is not None:
                    self._forward(raw)
                else:
                    self._complete(asked, "abort" if stopped else None)

        def _forward(self, raw: bytes | None) -> None:
            url = f"{(upstream or '').rstrip('/')}{self.path}"
            headers = {"Content-Type": "application/json"}
            with httpx.stream(
                self.command, url, content=raw, headers=headers, timeout=600
            ) as response:
                self.send_response(response.status_code)
                kind = response.headers.get("content-type", "application/json")
                self.send_header("Content-Type", kind)
                # Passed on as it comes, so the end of the connection ends it.
                self.send_header("Connection", "close")
                self.end_headers()
                for chunk in response.iter_bytes():
                    self.wfile.write(chunk)
                    self.wfile.flush()
            self.close_connection = True

        def _image_tokens(self, content: Sequence[Mapping[str, Any]]) -> int:
            for part in content:
                if part["type"] != "image_url":
                    continue
                data = str(part["image_url"]["url"]).partition(",")[2]
                with Image.open(BytesIO(base64.b64decode(data))) as image:
                    width, height = geometry.resized(*image.size)
                return width * height // geometry.multiple**2
            return 0

        def _complete(self, asked: Mapping[str, Any], finish: str | None) -> None:
            tokens = self._image_tokens(asked["messages"][0]["content"])
            limited = spec.software == "vllm" and spec.profile == "glm-ocr"
            if limited and tokens > _ENCODER_LIMIT:
                message = (
                    f"stand-in: {tokens} embedding tokens exceed the encoder cache "
                    f"size {_ENCODER_LIMIT}"
                )
                self._send(400, {"error": {"message": message}})
                return
            text = "Stand-in text."
            if asked.get("stream"):
                self._stream(text)
                return
            choice: dict[str, object] = {
                "message": {"content": text},
                "finish_reason": finish or "stop",
            }
            if asked.get("logprobs"):
                choice["logprobs"] = {"content": [{"logprob": -0.1}]}
            usage = {"prompt_tokens": tokens + _TEXT_TOKENS, "completion_tokens": 3}
            self._send(200, {"choices": [choice], "usage": usage})

        def _stream(self, text: str) -> None:
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Connection", "close")
            self.end_headers()
            for piece in text.split():
                delta = {"choices": [{"delta": {"content": piece + " "}}]}
                self.wfile.write(f"data: {json.dumps(delta)}\n\n".encode())
            self.wfile.write(b"data: [DONE]\n\n")
            self.close_connection = True

    return Handler


class StandInCloud:
    """``Cloud`` for a dry run."""

    def __init__(self, spec: EngineSpec, state: _State) -> None:
        self._app = f"slm-ocr-{spec.name}"
        self._state = state
        self._cache_empty = True
        self._asked = datetime.now(UTC)

    def token_allowed(self, token_id: str) -> bool:
        return True

    def weights_marker(self, manifest: weights.Manifest) -> bytes:
        return manifest.marker.encode()

    def cache_is_empty(self, engine: str) -> bool:
        # The stand-in's container starts just before the next request.
        self._asked = datetime.now(UTC)
        return self._cache_empty

    def clear_cache(self, engine: str) -> None:
        self._cache_empty = True

    def create_timeline(self) -> None:
        return None

    def timeline(self, engine: str) -> Mapping[str, datetime]:
        self._cache_empty = False
        return dict.fromkeys(cold_start.CONTAINER_POINTS, self._asked)

    def containers(self) -> list[RunningContainer]:
        if not self._state.running():
            return []
        name = f"ta-dry-run-{self._state.containers}"
        return [RunningContainer(name, APP_ID, self._app)]

    def apps(self) -> list[AppRow]:
        state = "ephemeral" if self._state.app_running else "stopped"
        return [AppRow(APP_ID, self._app, state, "0")]

    def execute(self, container_id: str, command: Sequence[str]) -> str:
        if command[0] == "nvidia-smi":
            return "no GPU: a stand-in\n"
        self._state.stopping.set()
        return "1\n"

    def stop_container(self, container_id: str) -> None:
        self._state.stopping.set()

    def logs(self, app_id: str, since: datetime) -> str:
        return "stand-in log: Loading weights took 0.00 seconds\n"

    def metered(self, now: datetime) -> Decimal:
        return Decimal(0)

    def app_cost(self, app: str, since: datetime, now: datetime) -> Decimal:
        return Decimal(0)


class _StandInApp:
    def __init__(
        self,
        spec: EngineSpec,
        url: str,
        state: _State,
        listing: Callable[[], Sequence[AppRow]] | None,
    ) -> None:
        self.name = f"slm-ocr-{spec.name}"
        self.functions = (engine_resources(spec),)
        self.app_id = APP_ID
        self._url = url
        self._state = state
        self._listing = listing

    @contextmanager
    def run(self, session: Admitted) -> Generator[Sequence[str]]:
        self._state.app_running = True
        try:
            yield [self._url]
        finally:
            session.hold_interrupts()
            self._state.app_running = False
            self._state.containers = 0
            # As `ModalApp` reads the list to confirm the stop.
            if self._listing is not None:
                self._listing()


class _Summary:
    metered_cost = Decimal(0)
    billed_cost = Decimal(0)


@dataclass(frozen=True)
class DryRun:
    """What stands in Modal's place for one dry run."""

    cloud: StandInCloud
    guard: Guard
    build: Callable[[EngineSpec, Callable[[], Sequence[AppRow]] | None], _StandInApp]
    model: str
    parse_max_tokens: int | None
    headers: Mapping[str, str]
    url: str

    def sleep(self, seconds: float) -> None:
        time.sleep(min(seconds, 0.1))

    def commit(self, repository: Path) -> str:
        git = which("git") or "git"
        done = subprocess.run(  # noqa: S603 - fixed arguments, no shell
            [git, "-C", str(repository), "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            check=True,
        )
        return done.stdout.strip()


@contextmanager
def stand_ins(
    spec: EngineSpec, run_dir: Path, engine_url: str | None
) -> Generator[DryRun]:
    """The stand-ins for a dry run of ``spec``, in front of the engine at
    ``engine_url`` if there is one."""
    state = _State()
    server = ThreadingHTTPServer(("127.0.0.1", 0), _handler(spec, state, engine_url))
    server.daemon_threads = True
    server.block_on_close = False
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    url = f"http://127.0.0.1:{server.server_port}"
    ledger = run_dir / "dry-run-ledger.json"
    if not ledger.exists():
        create_ledger(ledger)
    guard = Guard(
        ledger, BillingSpendReader(lambda cycle: _Summary()), Budget(Decimal(30))
    )
    try:
        yield DryRun(
            cloud=StandInCloud(spec, state),
            guard=guard,
            build=lambda spec, listing: _StandInApp(spec, url, state, listing),
            model=SIMULATOR_MODEL if engine_url else spec.weights.repository,
            parse_max_tokens=_SIMULATOR_TOKENS if engine_url else None,
            headers=dict(HEADERS),
            url=url,
        )
    finally:
        server.shutdown()
        server.server_close()
