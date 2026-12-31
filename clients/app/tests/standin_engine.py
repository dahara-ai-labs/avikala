"""An engine for the tests: a small server on the loopback interface that speaks
the engine's API and answers by the prompt, which differs for each kind of
reading. It loads no recogniser.

To a table it answers with the statement sample's first table, wrong digit
included. To the first text it is asked it answers with an answer cut off at the
token limit, so that one element of a document fails, the same one each time when
one region is read after another. To any other it answers with a fixed sentence.

A test steers it over ``/test``: what it was asked, how many requests it holds
back, how many it lets go, and when it stops.
"""

import argparse
import base64
import html
import json
import os
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from avikala.local import engine as local_engine
from avikala.local.pins import PINS
from avikala.pipeline.profiles import load_profile

APP = Path(__file__).resolve().parents[1]
SAMPLE = APP / "src/avikala_app/samples/statement/pages/1.json"

# It stands in for the engine of the default profile: it serves that model, is
# asked in that profile's words and answers a table in its form.
_DEFAULT = load_profile(local_engine.DEFAULT_PROFILE)
MODEL = PINS.recognisers[local_engine.DEFAULT_PROFILE].served_as
SENTENCE = "Read by the stand-in engine of the tests."


def statement_table() -> str:
    """The statement sample's first table, as the default recogniser would answer
    it."""
    page = json.loads(SAMPLE.read_text(encoding="utf-8"))
    [table] = [
        block["table"]
        for element in page["elements"]
        for block in element["blocks"]
        if block["kind"] == "table"
    ]
    if _DEFAULT.table_format == "otsl":
        return _otsl(table)
    rows: list[str] = []
    for number in range(1, table["rows"] + 1):
        cells = "".join(
            f"<td>{html.escape(cell['text'])}</td>"
            for cell in table["cells"]
            if cell["row"] == number
        )
        rows.append(f"<tr>{cells}</tr>")
    return f"<table>{''.join(rows)}</table>"


def _otsl(table: dict[str, Any]) -> str:
    """The table in the cell tokens that ``avikala.pipeline.otsl`` reads."""
    grid = [["<ecel>"] * table["columns"] for _ in range(table["rows"])]
    for cell in table["cells"]:
        row, column = cell["row"] - 1, cell["column"] - 1
        for down in range(cell.get("row_span", 1)):
            for right in range(cell.get("column_span", 1)):
                token = "<xcel>" if down and right else "<ucel>" if down else "<lcel>"
                grid[row + down][column + right] = token
        text = cell["text"]
        grid[row][column] = f"<fcel>{text}" if text else "<ecel>"
    return "".join("".join(row) + "<nl>" for row in grid)


class Engine:
    def __init__(self, options: argparse.Namespace) -> None:
        self.options = options
        self.changed = threading.Condition()
        self.completions: list[dict[str, Any]] = []
        self.answered = 0
        self.held = 0
        self.allowed: int | None = 0 if options.gate else None
        self.texts = 0

    def answer(self, prompt: str) -> tuple[str, str]:
        if prompt == _DEFAULT.prompts.table:
            return statement_table(), "stop"
        if prompt == _DEFAULT.prompts.text:
            with self.changed:
                self.texts += 1
                first = self.texts == 1
            if first and not self.options.nothing_cut_off:
                return "Read by the stand-in, cut", "length"
        return SENTENCE, "stop"

    def wait_for_a_turn(self) -> None:
        """Hold the request until it is let go; ``None`` lets every one."""
        with self.changed:
            self.held += 1
            self.changed.wait_for(lambda: self.allowed != 0)
            if self.allowed is not None:
                self.allowed -= 1
            self.held -= 1

    def release(self, count: int | None) -> None:
        with self.changed:
            if count is None:
                self.allowed = None
            elif self.allowed is not None:
                self.allowed += count
            self.changed.notify_all()

    def answered_one(self) -> None:
        with self.changed:
            self.answered += 1
            last = self.answered == self.options.die_after
            self.changed.notify_all()
        if last:
            # As an engine that crashes, once the answer has left: what it is
            # asked next is refused.
            os._exit(0)


def serve(options: argparse.Namespace) -> None:
    engine = Engine(options)

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, format: str, *args: object) -> None:  # noqa: A002
            pass

        def send(self, status: int, body: object | None = None) -> None:
            content = b"" if body is None else json.dumps(body).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(content)))
            self.end_headers()
            self.wfile.write(content)

        def do_GET(self) -> None:
            if self.path == "/health":
                self.send(200)
            elif self.path == "/v1/models":
                listed = [] if options.lists_no_model else [{"id": options.served}]
                self.send(200, {"object": "list", "data": listed})
            elif self.path == "/test/asked":
                with engine.changed:
                    asked = {
                        "completions": engine.completions,
                        "answered": engine.answered,
                        "held": engine.held,
                    }
                self.send(200, asked)
            else:
                self.send(404)

        def do_POST(self) -> None:
            body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
            if self.path == "/test/release":
                engine.release(json.loads(body or b"{}").get("count"))
                self.send(200)
            elif self.path == "/test/stop":
                self.send(200)
                self.wfile.flush()
                threading.Timer(0.05, os._exit, (0,)).start()
            elif self.path == "/v1/chat/completions":
                self.complete(json.loads(body))
            else:
                self.send(404)

        def complete(self, asked: dict[str, Any]) -> None:
            image, prompt = asked["messages"][0]["content"]
            data = image["image_url"]["url"].partition(",")[2]
            with engine.changed:
                engine.completions.append(
                    {
                        "prompt": prompt["text"],
                        "model": asked["model"],
                        "image_bytes": len(base64.b64decode(data)),
                        "headers": {k.lower(): v for k, v in self.headers.items()},
                    }
                )
            content, finish = engine.answer(prompt["text"])
            engine.wait_for_a_turn()
            time.sleep(options.delay)
            choice: dict[str, Any] = {
                "message": {"content": content},
                "finish_reason": finish,
            }
            if asked.get("logprobs") and not options.no_probabilities:
                # As the real engine when asked, and sure of every token.
                tokens = [{"token": content, "logprob": 0.0}]
                choice["logprobs"] = {"content": tokens}
            self.send(
                200,
                {
                    "choices": [choice],
                    "usage": {"prompt_tokens": 1, "completion_tokens": 1},
                },
            )
            self.wfile.flush()
            engine.answered_one()

    server = ThreadingHTTPServer(("127.0.0.1", options.port), Handler)
    server.daemon_threads = True
    print(f"listening on {server.server_port}", flush=True)
    # It ends with the test that started it, which holds its input open.
    threading.Thread(target=_until_closed, daemon=True).start()
    server.serve_forever(poll_interval=0.05)


def _until_closed() -> None:
    while os.read(sys.stdin.fileno(), 4096):
        pass
    os._exit(0)


def parser() -> argparse.ArgumentParser:
    made = argparse.ArgumentParser()
    made.add_argument("--port", type=int, default=0)
    made.add_argument("--served", default=MODEL, help="the model it says it serves")
    made.add_argument("--lists-no-model", action="store_true")
    made.add_argument("--gate", action="store_true", help="answer only as released")
    made.add_argument("--delay", type=float, default=0.0, help="seconds per answer")
    made.add_argument("--die-after", type=int, help="stop after this many answers")
    made.add_argument("--nothing-cut-off", action="store_true")
    made.add_argument(
        "--no-probabilities", action="store_true", help="answer with none when asked"
    )
    return made


if __name__ == "__main__":
    serve(parser().parse_args())
