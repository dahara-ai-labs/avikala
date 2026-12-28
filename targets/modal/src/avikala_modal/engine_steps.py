"""The steps of the paid session of an **engine** (tasks 4.5 to 4.7), in the order
they run.

Each step takes the session's ``Context`` and a ``Report``: what it found goes in
the report's ``detail``, which it saves as it goes, and each thing it expected
and did not find in its checks. A step raises ``StopSessionError`` where going on
would waste the session, and whatever else it raises stops it too. Which steps an
engine has follows from its specification, so a new engine in ``engines`` needs
no change here.

No engine address, header or secret is put into a detail or a file: the context's
``clean`` is what every text from outside goes through.
"""

import contextlib
import hashlib
import json
import os
import statistics
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from io import BytesIO
from pathlib import Path
from typing import Any, cast

from PIL import Image
from pydantic import ValidationError

from avikala.pipeline.profiles import RecogniserProfile
from avikala.result import Result
from avikala_modal import engine_cold_start, engine_probe
from avikala_modal.engine_cloud import Cloud
from avikala_modal.engine_cold_start import (
    CROP,
    HEADERS_VARIABLE,
    URL_VARIABLE,
    ColdStartError,
    Recorder,
    containers_of,
)
from avikala_modal.engine_probe import Answer, Engine, refused_credentials
from avikala_modal.engines import EngineSpec
from avikala_modal.published import (
    Machine,
    Secrets,
    recorded_command,
    write_atomically,
)

SHAPES = ("two-stage", "single-stage")

FIXTURES = (
    Path("core/tests/documents/text-page.pdf"),
    Path("core/tests/documents/scanned-page.pdf"),
    Path("core/tests/documents/text-page.png"),
)
"""The project's own documents, whose Markdown is committed (C62)."""

PAPER_URL = "https://arxiv.org/pdf/1706.03762v7"
PAPER_SHA256 = "bdfaa68d8984f0dc02beaca527b76f207d99b666d31d1da728ee0728182df697"
PAPER_PAGES = 15

# The image that tells the two readings of GLM-OCR's processor apart, and the
# image tokens each gives it ("The context-length check" of the breakdown).
PROCESSOR_SIDE = 3024
PROCESSOR_READINGS = {
    "frames x height x width": 6084,
    "height x width": 11664,
}
# vLLM sizes its encoder cache for the first; the second is the profile's largest
# image and more than that, as vLLM's source at v0.36.0 reads.
ENCODER_IMAGES = ((2184, 2184), (2688, 1792))
ENCODER_LIMIT = 6084

PAGE_CAP = 3500
"""The longest side of a page image (C19)."""

# Waited for no container to run: the scale-down window, and then some.
_SCALE_DOWN_SECONDS = 300
SCALE_DOWN_LIMIT = 120
_POLL_SECONDS = 5.0

_DRAIN_REQUESTS = 3
# Long enough to be under way when the engine is stopped.
_DRAIN_TOKENS = 4096
_DRAIN_UNDER_WAY = 3.0
_DRAIN_ANSWER_SECONDS = 420.0

# ``avikala parse``, which ends if the session that started it has: a launcher
# that is killed would otherwise leave it sending to the engine. It is given the
# session's process ID before its own arguments.
PARSE_PROGRAM = """\
import os, sys, threading, time
session = int(sys.argv.pop(1))
def watch():
    while os.getppid() == session:
        time.sleep(1)
    os._exit(1)
threading.Thread(target=watch, daemon=True).start()
from avikala.pipeline.cli import main
sys.exit(main())
"""

# Sends SIGTERM to the engine's own process in its container. The words are
# matched as whole arguments, so that this script does not match itself.
_SIGNAL = """\
import os, signal
for pid in filter(str.isdigit, os.listdir('/proc')):
    try:
        args = open('/proc/%s/cmdline' % pid, 'rb').read().split(b'\\0')
    except OSError:
        continue
    vllm = b'serve' in args and any(a.rsplit(b'/', 1)[-1] == b'vllm' for a in args)
    if (vllm or b'sglang.launch_server' in args) and int(pid) != os.getpid():
        os.kill(int(pid), signal.SIGTERM)
        print(pid)
"""


class StopSessionError(Exception):
    """A step's finding that the rest of the session would be wasted on."""


@dataclass
class Report:
    """What one step found, saved as it goes."""

    name: str
    path: Path
    clean: Callable[[object], object]
    detail: dict[str, object] = field(default_factory=dict[str, object])
    passed: list[str] = field(default_factory=list[str])
    failed: list[str] = field(default_factory=list[str])
    status: str = "running"
    started: str = field(default_factory=lambda: datetime.now(UTC).isoformat())
    seconds: float | None = None
    error: str | None = None

    def check(self, ok: bool, what: str) -> bool:
        (self.passed if ok else self.failed).append(what)
        return ok

    def save(self) -> None:
        record = {
            "step": self.name,
            "status": self.status,
            "started": self.started,
            "seconds": self.seconds,
            "error": self.error,
            "passed": self.passed,
            "failed": self.failed,
            "detail": self.detail,
        }
        text = json.dumps(self.clean(record), indent=2, ensure_ascii=False, default=str)
        write_atomically(self.path, text + "\n")


@dataclass(frozen=True)
class Parsed:
    """One run of ``avikala parse``."""

    exit_code: int
    report: Mapping[str, object] | None
    """The parse report without its configuration."""

    result: Result | None
    """The output, where it validates against ``result.v1``."""

    markdown: str | None
    said: str
    """What it wrote to standard error besides the report."""

    command: str
    """The command as it is recorded, with no address."""


@dataclass
class Context:
    """One session's engine and where its findings go."""

    spec: EngineSpec
    profile: RecogniserProfile
    model: str
    engine: Engine
    cloud: Cloud
    repository: Path
    run_dir: Path
    results: Path
    """``results/`` of the checkout, or of the run directory in a dry run."""

    recorder: Recorder
    secrets: Secrets
    machine: Machine
    headers: Mapping[str, str]
    environment: Mapping[str, str]
    paper: Path | None
    say: Callable[[str], None]
    parse_max_tokens: int | None = None
    sleep: Callable[[float], None] = time.sleep
    monotonic: Callable[[], float] = time.monotonic
    facts: dict[str, str] = field(default_factory=dict[str, str])
    """What the run learns of the engine: its version and GPU."""

    last_request: float | None = None
    """When the last request's answer arrived, on the monotonic clock."""

    def clean(self, value: object) -> object:
        """``value`` with every secret, home directory and machine name replaced."""
        if isinstance(value, str):
            text = self.machine.shorten(self.secrets.redact(value))
            return self.machine.redact(text)
        if isinstance(value, Mapping):
            found = cast("Mapping[object, object]", value)
            return {str(key): self.clean(child) for key, child in found.items()}
        if isinstance(value, list | tuple):
            return [self.clean(child) for child in cast("Sequence[object]", value)]
        return value

    def asked(self) -> None:
        self.last_request = self.monotonic()

    def ready(self) -> None:
        """Wait until the engine answers ``/health``, starting a container if
        none runs."""
        until = self.monotonic() + float(self.spec.container.startup_timeout or 1200)
        while True:
            try:
                status, _ = self.engine.get(
                    engine_probe.HEALTH, timeout=max(1.0, until - self.monotonic())
                )
            except Exception as error:
                status, last = 0, type(error).__name__
            else:
                last = f"status {status}"
            if status == 200:
                self.asked()
                return
            if status == 401:
                raise StopSessionError(refused_credentials())
            if status in (403, 404):
                raise StopSessionError(f"the engine's /health answered {status}")
            if self.monotonic() >= until:
                raise StopSessionError(f"the engine was not ready: {last}")
            self.sleep(_POLL_SECONDS)

    def crop(self) -> bytes:
        with Image.open(self.repository / CROP) as image:
            return engine_probe.encoded(image.convert("RGB"), self.profile)

    def request(
        self, image: bytes | None, prompt: str | None = None, **fields: object
    ) -> dict[str, object]:
        """A request as the pipeline lays it out, with its sampling and
        ``fields``."""
        return engine_probe.body(
            self.model,
            prompt or self.profile.prompts.text,
            engine_probe.sampling(self.profile, **fields),
            image,
            self.profile.image_format,
        )

    def thinks(self, text: str | None) -> bool:
        return bool(text) and str(text).lstrip().startswith("<think")

    def parse(self, document: Path, shape: str, name: str, *options: str) -> Parsed:
        """``avikala parse`` of ``document``, with its files under ``name`` in the
        run directory."""
        output = self.run_dir / "parses" / f"{name}.json"
        markdown = output.with_suffix(".md")
        output.parent.mkdir(parents=True, exist_ok=True)
        for old in (output, markdown):
            old.unlink(missing_ok=True)
        wait = str(self.spec.container.startup_timeout or 1200)
        arguments = [
            "--model",
            self.model,
            "--profile",
            self.spec.profile,
            "--shape",
            shape,
            "--wait-ready",
            wait,
            "--overall-timeout",
            "900",
            *options,
        ]
        if self.parse_max_tokens and "--max-tokens" not in options:
            arguments += ["--max-tokens", str(self.parse_max_tokens)]
        shown = (
            document.resolve().relative_to(self.repository.resolve()).as_posix()
            if document.resolve().is_relative_to(self.repository.resolve())
            else document.name
        )
        command = recorded_command(
            ["avikala", "parse", shown, "--engine-url", "<engine-url>", *arguments],
            self.repository,
        )
        # Only what is meant to configure the parse does.
        environment = {
            variable: value
            for variable, value in self.environment.items()
            if not variable.startswith("AVIKALA_") or variable == "AVIKALA_MODELS_DIR"
        }
        environment |= {
            URL_VARIABLE: self.engine.url,
            HEADERS_VARIABLE: "\n".join(
                f"{header}: {value}" for header, value in self.headers.items()
            ),
            "ORT_DISABLE_TELEMETRY": "1",
        }
        done = subprocess.run(  # noqa: S603 - this interpreter's own command
            [
                sys.executable,
                "-c",
                PARSE_PROGRAM,
                str(os.getpid()),
                "parse",
                os.fspath(document.resolve()),
                *arguments,
                "--report",
                "--output",
                os.fspath(output),
                "--markdown",
                os.fspath(markdown),
            ],
            capture_output=True,
            text=True,
            errors="replace",
            env=environment,
        )
        self.asked()
        report, said = _split_report(done.stderr)
        result = None
        if output.is_file():
            try:
                result = Result.model_validate_json(output.read_bytes())
            except ValidationError:
                result = None
        return Parsed(
            done.returncode,
            report,
            result,
            markdown.read_text("utf-8") if markdown.is_file() else None,
            str(self.clean(said))[-2000:],
            command,
        )


def _split_report(stderr: str) -> tuple[dict[str, object] | None, str]:
    """The parse report in ``stderr``, without its configuration, and the rest."""
    report: dict[str, object] | None = None
    rest: list[str] = []
    for line in stderr.splitlines():
        if report is None and line.startswith('{"package_version"'):
            report = cast("dict[str, object]", json.loads(line))
            report.pop("configuration", None)
            report.pop("triage", None)
        else:
            rest.append(line)
    return report, "\n".join(rest)


def _parse_facts(parsed: Parsed) -> dict[str, object]:
    report = dict(parsed.report or {})
    kinds = (
        {element.id: element.type.value for element in parsed.result.elements}
        if parsed.result
        else {}
    )
    failures = [
        dict(failure) | {"kind": kinds.get(str(failure["element_id"]))}
        for failure in cast("list[dict[str, object]]", report.get("failures") or [])
    ]
    return {
        "command": parsed.command,
        "exit_code": parsed.exit_code,
        "validates_against_result_v1": parsed.result is not None,
        "pages": report.get("pages"),
        "regions": report.get("regions"),
        "recognition_requests": report.get("recognition_requests"),
        "retries": report.get("retries"),
        "cut_off": [each for each in failures if each.get("cut_off")],
        "failures": failures,
        "seconds": report.get("seconds"),
        "said": parsed.said,
    }


def _check_thinking(context: Context, report: Report, texts: Sequence[str]) -> None:
    if context.spec.thinking_off:
        report.check(
            not any(context.thinks(text) for text in texts),
            "no answer begins with a thinking block",
        )


def _texts(parsed: Parsed) -> list[str]:
    if parsed.result is None:
        return []
    return [element.text or "" for element in parsed.result.elements]


def _facts_of(answer: Answer) -> dict[str, object]:
    return {
        "status": answer.status,
        "finish_reason": answer.finish_reason,
        "prompt_tokens": answer.prompt_tokens,
        "completion_tokens": answer.completion_tokens,
        "error": answer.error,
        "connection_close": answer.closes_connection,
        "redirects": answer.redirects,
        "seconds": round(answer.seconds, 3),
    }


def unauthorised(context: Context, report: Report) -> None:
    """A request without the proxy's headers gets 401 and starts no container."""
    before = len(containers_of(context.cloud, context.spec))
    report.check(before == 0, "no container ran before the request")
    answer = context.engine.unauthenticated(
        context.request(None, max_tokens=1),
    )
    report.detail["status"] = answer.status
    report.save()
    if not report.check(answer.status == 401, "the request was answered 401"):
        raise StopSessionError(
            f"an unauthenticated request was answered {answer.status}, not 401: the "
            "engine may be open to anyone"
        )
    context.sleep(15)
    after = len(containers_of(context.cloud, context.spec))
    report.detail["containers_after"] = after
    report.check(after == 0, "the request started no container")


def _wait_for_none(context: Context) -> float:
    """Seconds until no container of the app runs, or ``StopSessionError``."""
    started = context.monotonic()
    while containers_of(context.cloud, context.spec):
        if context.monotonic() - started > _SCALE_DOWN_SECONDS:
            raise StopSessionError(
                f"a container still ran after {_SCALE_DOWN_SECONDS} s with no request"
            )
        context.sleep(_POLL_SECONDS)
    return round(context.monotonic() - started, 1)


def cold_starts(context: Context, report: Report) -> None:
    """Three cold starts after the engine's compile cache is cleared (C60)."""
    try:
        context.cloud.clear_cache(context.spec.name)
        cleared = context.cloud.cache_is_empty(context.spec.name)
    except Exception as error:
        report.detail["clearing_failed"] = type(error).__name__
        cleared = False
    report.check(cleared, "the compile cache is cleared")
    content = engine_cold_start.crop_request(
        context.spec, context.profile, context.repository
    )
    content["model"] = context.model
    runs: list[dict[str, object]] = []
    report.detail["runs"] = runs
    for number, expected in enumerate(("empty", "filled", "filled"), start=1):
        waited = _wait_for_none(context)
        context.say(f"  cold start {number} of 3")
        try:
            recording = context.recorder.record(content)
        except ColdStartError as error:
            runs.append(
                {"error": str(error), "points": error.points, "facts": error.facts}
            )
            report.check(False, f"cold start {number} was recorded")
            report.save()
            context.say(f"  cold start {number} was not recorded")
            # One that the engine never answered raises `ProbeError`, which ends
            # the session; this one is a fact that could not be read.
            continue
        context.asked()
        context.facts.update(version=recording.version, gpu=recording.gpu)
        report.check(
            recording.gpu_reported,
            f"the GPU of cold start {number} was read in its container",
        )
        _check_thinking(context, report, [recording.text])
        runs.append(
            {
                "file": recording.path.name,
                "compile_cache": recording.compile_cache,
                "seconds_from_request": recording.seconds,
                "gpu": recording.gpu,
                "gpu_read_in_the_container": recording.gpu_reported,
                **(
                    {"gpu_not_read_because": recording.gpu_unread}
                    if recording.gpu_unread
                    else {}
                ),
                "engine_version": recording.version,
                "engine_version_reported": recording.version_reported,
                "resends": recording.resends,
                "waited_for_no_container_seconds": waited,
            }
        )
        report.save()
        report.check(
            recording.compile_cache == expected,
            f"cold start {number} began with the compile cache {expected}",
        )


def _smoke_name(document: Path, shape: str) -> str:
    return f"{document.stem}-{document.suffix.lstrip('.')}.{shape}"


def smoke(context: Context, report: Report) -> None:
    """Each fixture, in each shape, through ``avikala parse``."""
    directory = context.results / "smoke" / context.spec.name
    parses: list[dict[str, object]] = []
    report.detail["parses"] = parses
    for document in FIXTURES:
        for shape in SHAPES:
            name = _smoke_name(document, shape)
            parsed = context.parse(context.repository / document, shape, name)
            parses.append(_parse_facts(parsed))
            report.save()
            what = f"{document.name}, {shape}"
            if parsed.exit_code not in (0, 3):
                report.check(False, f"{what}: parse exits 0")
                # One fixture that fails is a finding; an engine that no longer
                # answers ends the session.
                context.ready()
                continue
            report.check(parsed.exit_code == 0, f"{what}: parse exits 0")
            report.check(parsed.result is not None, f"{what}: the output validates")
            _check_thinking(context, report, _texts(parsed))
            if parsed.markdown is not None:
                _learn_facts(context)
                write_atomically(
                    directory / f"{name}.md", str(context.clean(parsed.markdown))
                )
                _write_smoke_record(context, directory, parses)


def _learn_facts(context: Context) -> None:
    """The engine's version and GPU, where no cold start of this session has told
    them."""
    if "version" not in context.facts:
        context.facts["version"] = engine_cold_start.engine_version(
            context.engine, context.spec
        )[0]
    if "gpu" not in context.facts:
        # A label of the output, not worth ending the session over.
        with contextlib.suppress(Exception):
            running = containers_of(context.cloud, context.spec)
            printed = context.cloud.execute(
                running[0].container_id, engine_cold_start.GPU_QUERY
            )
            context.facts["gpu"] = printed.strip().splitlines()[0]


def _write_smoke_record(
    context: Context, directory: Path, parses: Sequence[Mapping[str, object]]
) -> None:
    commands = "\n".join(str(each["command"]) for each in parses)
    weights = context.spec.weights
    text = (
        f"# Smoke output of {context.spec.name}\n\n"
        "What the engine returned for the project's own fixture documents, one "
        "file each.\n\n"
        f"- Engine: {context.spec.software} "
        f"{context.facts.get('version', context.spec.image.version)}, image "
        f"`{context.spec.image.reference}`\n"
        f"- Recogniser: `{weights.repository}` at `{weights.revision}`\n"
        f"- GPU: {context.facts.get('gpu', context.spec.container.gpu)}\n"
        f"- Commit: `{context.recorder.commit}`\n"
        f"- Run: {datetime.now(UTC):%Y-%m-%d}, `{context.recorder.command}`\n\n"
        f"```sh\n{commands}\n```\n"
    )
    write_atomically(directory / "README.md", str(context.clean(text)))


def paper(context: Context, report: Report) -> None:
    """The public paper, for its cut-off and retried regions (C62). Its output
    stays in the run directory."""
    if context.paper is None:  # The session fetches it, or refuses.
        raise StopSessionError("there is no paper to parse")
    digest = hashlib.sha256(context.paper.read_bytes()).hexdigest()
    report.detail.update(sha256=digest, is_the_pinned_file=digest == PAPER_SHA256)
    report.save()
    parsed = context.parse(context.paper, "two-stage", "paper")
    report.detail.update(_parse_facts(parsed))
    report.check(parsed.exit_code in (0, 3), "the paper is parsed")
    report.check(parsed.result is not None, "its output validates")
    _check_thinking(context, report, _texts(parsed))
    if digest == PAPER_SHA256:
        pages = (parsed.report or {}).get("pages")
        report.check(pages == PAPER_PAGES, f"all {PAPER_PAGES} pages are read")


def _white(width: int, height: int) -> Image.Image:
    return Image.new("RGB", (width, height), "white")


def _png(image: Image.Image) -> bytes:
    buffer = BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def _text_tokens(context: Context, report: Report) -> int | None:
    """The prompt tokens of the text prompt and the template alone."""
    answer = context.engine.complete(context.request(None, max_tokens=1))
    context.asked()
    report.detail["text_only"] = _facts_of(answer)
    report.save()
    return answer.prompt_tokens


def _near(found: int, expected: int) -> bool:
    return abs(found - expected) <= expected / 100


def processor_probe(context: Context, report: Report) -> None:
    """A 3,024 x 3,024 image sent as it is: its prompt tokens say how the
    processor reads its pixel limit."""
    context.ready()
    text = _text_tokens(context, report)
    content = engine_probe.body(
        context.model,
        context.profile.prompts.text,
        engine_probe.sampling(context.profile, max_tokens=16),
        _png(_white(PROCESSOR_SIDE, PROCESSOR_SIDE)),
    )
    answer = context.engine.complete(content)
    context.asked()
    report.detail["image"] = _facts_of(answer)
    reading = None
    if text is not None and answer.prompt_tokens is not None:
        reading = next(
            (
                name
                for name, tokens in PROCESSOR_READINGS.items()
                if _near(answer.prompt_tokens, tokens + text)
            ),
            None,
        )
    report.detail["reading"] = reading
    report.check(
        reading is not None,
        "the prompt tokens are within 1 % of one of the two readings",
    )


def encoder_cache(context: Context, report: Report) -> None:
    """The largest image of the profile against vLLM's encoder cache: two
    single-stage parses whose images the pipeline does not resize."""
    context.ready()
    probes: list[dict[str, object]] = []
    report.detail["probes"] = probes
    for width, height in ENCODER_IMAGES:
        document = context.run_dir / f"probe-{width}x{height}.png"
        _white(width, height).save(document)
        parsed = context.parse(
            document,
            "single-stage",
            f"probe-{width}x{height}",
            "--max-tokens",
            "16",
        )
        facts = _parse_facts(parsed)
        refused = any(
            not each.get("cut_off")
            for each in cast("list[dict[str, object]]", facts["failures"])
        )
        if parsed.exit_code not in (0, 3) and not facts["cut_off"]:
            refused = True
        facts["refused"] = refused
        if refused:
            # The parse says only that it was refused; the engine says why.
            with Image.open(document) as image:
                sent = engine_probe.encoded(image, context.profile)
            answer = context.engine.complete(context.request(sent, max_tokens=16))
            context.asked()
            facts["engine_says"] = _facts_of(answer)
        probes.append(facts)
        report.save()
    report.check(not probes[0]["refused"], "the 2184x2184 image is answered")
    report.check(
        not probes[1]["refused"],
        f"the 2688x1792 image is answered (vLLM's source says more than "
        f"{ENCODER_LIMIT} tokens are refused)",
    )


def square_page(context: Context, report: Report) -> None:
    """A square page at the cap, read whole: its prompt tokens, and that the
    profile's ``max_tokens`` still fits in the context length (C59)."""
    context.ready()
    document = context.run_dir / "square-page.png"
    with Image.open(context.repository / CROP) as page:
        cast("Any", page.convert("RGB")).resize((PAGE_CAP, PAGE_CAP)).save(document)
    parsed = context.parse(document, "single-stage", "square-page")
    report.detail["parse"] = _parse_facts(parsed)
    report.check(parsed.exit_code == 0, "the square page is recognised")
    _check_thinking(context, report, _texts(parsed))
    text = _text_tokens(context, report)
    geometry = context.profile.geometry
    width, height = geometry.resized(PAGE_CAP, PAGE_CAP)
    expected = width * height // geometry.multiple**2
    with Image.open(document) as image:
        sent = engine_probe.encoded(image, context.profile)
    answer = context.engine.complete(
        context.request(sent, context.profile.prompts.page)
    )
    context.asked()
    report.detail.update(answer=_facts_of(answer), image_tokens_expected=expected)
    found = answer.prompt_tokens
    report.check(
        found is not None and text is not None and _near(found, expected + text),
        f"the prompt tokens are within 1 % of {expected} and the text prompt's",
    )
    report.check(
        found is not None
        and found + context.profile.max_tokens <= context.spec.context_length,
        "the prompt and max_tokens are within the context length",
    )
    _check_thinking(context, report, [answer.content or ""])


def logprobs(context: Context, report: Report) -> None:
    """Whether the tokens' probabilities can be had without changing the
    answer."""
    context.ready()
    content = context.request(context.crop())
    plain = context.engine.complete(content)
    asked = context.engine.complete(content | {"logprobs": True, "top_logprobs": 1})
    context.asked()
    report.detail.update(plain=_facts_of(plain), asked=_facts_of(asked))
    report.detail["tokens_with_a_logprob"] = len(asked.logprobs)
    if asked.logprobs:
        report.detail.update(
            lowest_logprob=min(asked.logprobs),
            mean_logprob=statistics.fmean(asked.logprobs),
        )
    report.check(bool(asked.logprobs), "the engine gives each token's probability")
    report.check(
        plain.content is not None and plain.content == asked.content,
        "the answer is the same with and without them",
    )
    _check_thinking(context, report, [plain.content or "", asked.content or ""])


def scale_down(context: Context, report: Report) -> None:
    """The container stops within 120 s of the last request, the app still
    served."""
    if context.last_request is None:
        context.ready()
    last = cast("float", context.last_request)
    while containers_of(context.cloud, context.spec):
        if context.monotonic() - last > _SCALE_DOWN_SECONDS:
            break
        context.sleep(_POLL_SECONDS)
    seconds = round(context.monotonic() - last, 1)
    running = len(containers_of(context.cloud, context.spec))
    report.detail.update(seconds_after_the_last_request=seconds, containers=running)
    report.check(
        running == 0 and seconds <= SCALE_DOWN_LIMIT,
        f"no container ran {SCALE_DOWN_LIMIT} s after the last request",
    )


class _InFlight:
    """One request sent from a thread of its own."""

    def __init__(self, context: Context, content: Mapping[str, object]) -> None:
        self.answer: Answer | None = None
        self.sent_at = context.monotonic()
        self.answered_at: float | None = None

        def send() -> None:
            self.answer = context.engine.complete(content)
            self.answered_at = context.monotonic()

        # A daemon, so that a request with no answer does not hold up the exit.
        self.thread = threading.Thread(target=send, daemon=True)
        self.thread.start()

    def facts(self, stopped_at: float) -> dict[str, object]:
        if self.answer is None or self.answered_at is None:
            return {"answered": False}
        return _facts_of(self.answer) | {
            "answered": True,
            "seconds_after_the_stop": round(self.answered_at - stopped_at, 3),
        }


def _keep(
    report: Report,
    stopped_at: float,
    in_flight: Sequence[_InFlight],
    new: _InFlight | None,
) -> None:
    """Write what has been answered so far."""
    report.detail["running"] = [each.facts(stopped_at) for each in in_flight]
    report.detail["new"] = new.facts(stopped_at) if new else {"answered": False}
    report.save()


def _while_requests_run(
    context: Context, report: Report, stop: Callable[[], None]
) -> None:
    """Stop the engine while requests run, send one more, and record what each is
    answered, as each is: neither a command that fails nor a request that hangs
    loses the answers there are."""
    context.ready()
    running = containers_of(context.cloud, context.spec)
    if not report.check(bool(running), "a container runs"):
        return
    long = context.request(context.crop(), max_tokens=_DRAIN_TOKENS, ignore_eos=True)
    in_flight = [_InFlight(context, long) for _ in range(_DRAIN_REQUESTS)]
    context.sleep(_DRAIN_UNDER_WAY)
    report.check(
        all(each.answer is None for each in in_flight),
        "the requests were still running when the engine was stopped",
    )
    stopped_at = context.monotonic()
    new: _InFlight | None = None
    try:
        try:
            stop()
        # The command runs in the container it stops, and can end with it.
        except Exception as error:
            report.detail["stop_failed"] = type(error).__name__
            report.check(False, "the command that stops the engine ended well")
        context.sleep(1)
        new = _InFlight(context, context.request(context.crop(), max_tokens=16))
        until = stopped_at + _DRAIN_ANSWER_SECONDS
        sent = [*in_flight, new]
        while context.monotonic() < until and any(each.answer is None for each in sent):
            _keep(report, stopped_at, in_flight, new)
            context.sleep(0.5)
    finally:
        _keep(report, stopped_at, in_flight, new)
    report.detail["containers_after"] = len(containers_of(context.cloud, context.spec))
    answers = [each.answer for each in (*in_flight, new) if each and each.answer]
    _check_thinking(context, report, [each.content or "" for each in answers])
    context.asked()


def drain(context: Context, report: Report) -> None:
    """SIGTERM to the engine's process while requests run."""

    def signal_engine() -> None:
        running = containers_of(context.cloud, context.spec)
        printed = context.cloud.execute(
            running[0].container_id, ("python", "-c", _SIGNAL)
        )
        report.detail["processes_signalled"] = len(printed.split())
        report.check(bool(printed.split()), "the engine's process was signalled")

    _while_requests_run(context, report, signal_engine)


def container_stop(context: Context, report: Report) -> None:
    """Modal stops the container while requests run. Whether that signals the
    engine's process is read from its log afterwards."""

    def stop() -> None:
        running = containers_of(context.cloud, context.spec)
        report.detail["stopped_container"] = running[0].container_id
        context.cloud.stop_container(running[0].container_id)

    _while_requests_run(context, report, stop)


def _always(spec: EngineSpec) -> bool:
    return True


def _is_glm(spec: EngineSpec) -> bool:
    return spec.profile == "glm-ocr"


@dataclass(frozen=True)
class Step:
    name: str
    minutes: float
    """The longest it may take."""

    run: Callable[[Context, Report], None]
    applies: Callable[[EngineSpec], bool] = _always
    gate: bool = False
    """Whether a session that could not get through it goes no further. Another
    step's error is recorded and the next step runs, if the engine answers."""


STEPS = (
    Step("unauthorised", 3, unauthorised, gate=True),
    Step("cold-starts", 30, cold_starts),
    Step("smoke", 15, smoke),
    Step("paper", 15, paper),
    Step("processor-probe", 8, processor_probe, _is_glm),
    Step(
        "encoder-cache",
        8,
        encoder_cache,
        lambda spec: _is_glm(spec) and spec.software == "vllm",
    ),
    Step("square-page", 10, square_page, lambda spec: not _is_glm(spec)),
    Step("logprobs", 8, logprobs),
    Step("scale-down", 6, scale_down),
    # The last two stop the engine, so they come after everything that needs it,
    # and after all that the task's acceptance asks for.
    Step("drain", 12, drain),
    Step("container-stop", 12, container_stop),
)


def steps_of(spec: EngineSpec) -> list[Step]:
    return [step for step in STEPS if step.applies(spec)]
