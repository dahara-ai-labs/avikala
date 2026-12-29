"""The **parse process**, the ``avikala-parse-job`` command: one **attempt** at
one job, in a process started for it (C72).

The worker writes the **document** to its standard input and reads one JSON
object from its standard output, the outcome with the result or the error and
the parse report (``parsing.py`` sets the forms out). Anything else printed in
the process goes to standard error. No file is written, and it
is not given the job store: it imports the pipeline and the standard library
only. The pipeline's settings are the ``AVIKALA_*`` variables, as
``avikala parse`` reads them (C83).

Before it reads, it caps itself (C73): no core file or, on Linux, dump of any
kind; a cap on its CPU time; on Linux, one on its address space, and its end
with its worker's. A refused allocation is answered as such. Any other error is
reported on standard error by its type and the module that raised it, without
its message or a traceback, which may hold what the document holds (C85).

``--check-config`` caps itself the same way, builds the ``Pipeline``, runs the
layout model once on a page made in memory and exits (C81).
"""

import argparse
import asyncio
import contextlib
import errno
import json
import logging
import os
import signal
import sys
import threading
from collections.abc import Generator, Sequence
from pathlib import Path
from types import TracebackType
from typing import TYPE_CHECKING, BinaryIO, cast

from avikala.pipeline.process_caps import cap, prctl

# The pipeline is imported where it is used: after the process has asked to end
# with its worker, as importing it takes a while.
if TYPE_CHECKING:
    from collections.abc import Sequence

    from avikala.pipeline.config import PipelineConfig
    from avikala.pipeline.parsing import ParseOutcome
    from avikala.pipeline.report import ParseReport
    from avikala.result import Check, Finding

# PR_SET_PDEATHSIG of <linux/prctl.h>.
_PR_SET_PDEATHSIG = 1

# The worker's defaults, so that a run by hand is bounded as the worker's are.
_CPU_SECONDS = 1800
_ADDRESS_SPACE = 6 * 1024**3
_MAX_RESULT_BYTES = 16 * 1024**2

# What is said beside a result is kept well within the 64 KiB the worker allows
# for it: a report longer than this goes without the pages' triage and with the
# first failures only, and every message is cut.
_MAX_REPORT = 24 * 1024
_FAILURES_KEPT = 20
_FAILURE_MESSAGE = 500
_MESSAGE = 4 * 1024

# Made before it is needed, as there may be no memory left to make it with.
_REFUSED = b'{"outcome": "memory_limit"}'

# What ONNX Runtime says of an allocation it was refused, in an exception of its
# own.
_ONNX_REFUSALS = ("bad_alloc", "Failed to allocate memory", "Cannot allocate memory")


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="avikala-parse-job",
        description="Parse the document on standard input and write the outcome "
        "as JSON. The pipeline's settings are the AVIKALA_* variables.",
    )
    parser.add_argument("--job-id", help="the job the document is of")
    parser.add_argument(
        "--check-config",
        action="store_true",
        help="load the pipeline, run its layout model once, and parse nothing",
    )
    parser.add_argument(
        "--worker-pid",
        type=int,
        metavar="PID",
        help="the worker's process, with which this one ends, on Linux",
    )
    parser.add_argument(
        "--cpu-seconds",
        type=int,
        default=_CPU_SECONDS,
        help="the CPU time it may take (default: %(default)s)",
    )
    parser.add_argument(
        "--address-space",
        type=int,
        default=_ADDRESS_SPACE,
        metavar="BYTES",
        help="the address space it may use, on Linux (default: %(default)s)",
    )
    parser.add_argument(
        "--max-result-bytes",
        type=int,
        default=_MAX_RESULT_BYTES,
        metavar="BYTES",
        help="a result over this is not written (default: %(default)s)",
    )
    return parser


def _running(pid: int) -> bool:
    """Whether the process ``pid`` is there and has not ended, on Linux."""
    try:
        stat = Path(f"/proc/{pid}/stat").read_text()
    except OSError:
        return False
    # The state follows the name, which may itself hold spaces and brackets.
    return stat.rpartition(")")[2].split()[0] not in ("Z", "X")


def _end_with(worker: int) -> bool:
    """Have the kernel kill this process when its worker ends, on Linux, and say
    whether the worker is still there: one that ended before this was asked for
    ends nothing."""
    if sys.platform != "linux":
        return True
    prctl(_PR_SET_PDEATHSIG, signal.SIGKILL)
    return _running(worker)


def _refused(error: BaseException) -> bool:
    """Whether ``error``, or what caused it, is an allocation that was refused,
    as under the cap on the address space."""
    seen: set[int] = set()
    errors = [error]
    while errors:
        each = errors.pop()
        if id(each) in seen:
            continue
        seen.add(id(each))
        text = str(each)
        if (
            isinstance(each, MemoryError)
            or (isinstance(each, OSError) and each.errno == errno.ENOMEM)
            # A thread's stack is an allocation too, and so is a library's code.
            or (isinstance(each, RuntimeError) and "can't start new thread" in text)
            or (isinstance(each, ImportError) and "failed to map segment" in text)
            or (
                type(each).__module__.startswith("onnxruntime")
                and any(refusal in text for refusal in _ONNX_REFUSALS)
            )
        ):
            return True
        if isinstance(each, BaseExceptionGroup):
            group = cast("BaseExceptionGroup[BaseException]", each)
            errors.extend(group.exceptions)
        errors.extend(e for e in (each.__cause__, each.__context__) if e is not None)
    return False


def _say(kind: type[BaseException], traceback: TracebackType | None) -> None:
    """Report an error by its type and the module that raised it, and by nothing
    that could hold what the document holds."""
    name = kind.__qualname__
    if kind.__module__ != "builtins":
        name = f"{kind.__module__}.{name}"
    module = "an unknown module"
    while traceback is not None:
        module = traceback.tb_frame.f_globals.get("__name__", module)
        traceback = traceback.tb_next
    print(f"avikala-parse-job: {name} raised in {module}", file=sys.stderr)


@contextlib.contextmanager
def _saying_types_only() -> Generator[None]:
    """Keep what Python writes by itself about an error that nothing caught, in a
    thread or a destructor, or that a library logs, to types and modules too. The
    engine client's own warnings are let through: they are fixed text, which holds
    nothing of the document and no address."""
    threads, unraisable = threading.excepthook, sys.unraisablehook

    def in_thread(failed: threading.ExceptHookArgs) -> None:
        _say(failed.exc_type, failed.exc_traceback)

    def unraised(failed: "sys.UnraisableHookArgs") -> None:
        _say(failed.exc_type, failed.exc_traceback)

    threading.excepthook, sys.unraisablehook = in_thread, unraised
    # With a handler, however idle, Python's last resort prints no record.
    handler = logging.NullHandler()
    logging.getLogger().addHandler(handler)
    client = logging.getLogger("avikala.engine")
    said = logging.StreamHandler(sys.stderr)
    said.setFormatter(logging.Formatter("avikala-parse-job: %(message)s"))
    client.addHandler(said)
    try:
        yield
    finally:
        threading.excepthook, sys.unraisablehook = threads, unraisable
        logging.getLogger().removeHandler(handler)
        client.removeHandler(said)


def _settings() -> "PipelineConfig":
    from avikala.pipeline.settings import read_options
    from avikala_worker.config import NOT_APPLICABLE

    return read_options(os.environ, ignored=NOT_APPLICABLE).config


def _report(report: "ParseReport") -> str:
    """``report`` as JSON, cut if it is long."""
    written = report.model_dump_json()
    if len(written.encode()) <= _MAX_REPORT:
        return written
    failures = tuple(
        failure.model_copy(update={"message": failure.message[:_FAILURE_MESSAGE]})
        for failure in report.failures[:_FAILURES_KEPT]
    )
    # The findings are in the result, so the report can do without them, and
    # says so of each check that made some.
    checks = tuple(_left_out(check, report.findings) for check in report.checks)
    without = {
        "triage": (),
        "failures": failures,
        "findings": (),
        "checks": checks,
    }
    return report.model_copy(update=without).model_dump_json()


def _left_out(check: "Check", findings: "Sequence[Finding]") -> "Check":
    """``check`` as a report says it that does not list its ``findings``."""
    from avikala.result import MAX_TEXT, CheckState

    listed = sum(finding.check == check.id for finding in findings)
    if not listed:
        return check
    what = "finding" if listed == 1 else "findings"
    why = (
        f"The report was cut and lists none of its {listed} {what}; the result "
        f"holds {'it' if listed == 1 else 'them'}."
    )
    if check.why:
        why = f"{check.why} {why}"[:MAX_TEXT]
    return check.model_copy(update={"state": CheckState.INCOMPLETE, "why": why})


def _answer(outcome: "ParseOutcome", max_result_bytes: int) -> bytes:
    """The answer that says ``outcome``."""
    report = _report(outcome.report)
    if outcome.result is None:
        assert outcome.error is not None  # noqa: S101 - a failed parse has one
        failed = json.dumps(
            {
                "outcome": "failed",
                "code": outcome.error.code,
                "message": outcome.error.message[:_MESSAGE],
            }
        )
        return f'{failed[:-1]}, "report": {report}}}'.encode()
    result = outcome.result.model_dump_json().encode()
    if len(result) > max_result_bytes:
        return b'{"outcome": "result_too_large"}'
    head = f'{{"outcome": "{outcome.outcome}", "report": {report}, "result": '
    return b"".join((head.encode(), result, b"}"))


def _parse(options: argparse.Namespace) -> bytes:
    from avikala.pipeline.parsing import Pipeline

    config = _settings()
    # After the imports, which the cap on the address space would have to hold
    # anyway, and before the model is loaded and the document read.
    cap(options.cpu_seconds, options.address_space)
    document = sys.stdin.buffer.read()

    async def parsed() -> "ParseOutcome":
        async with Pipeline(config) as pipeline:
            return await pipeline.parse(document)

    return _answer(asyncio.run(parsed()), options.max_result_bytes)


def _check(options: argparse.Namespace) -> bytes:
    """Build the pipeline and run its layout model once, under the caps, as an
    attempt would."""
    from PIL import Image

    from avikala.pipeline import layout_onnx
    from avikala.pipeline.config import Shape
    from avikala.pipeline.documents import DocumentPage, PageImage, SourceKind
    from avikala.pipeline.models import ModelError
    from avikala.pipeline.parsing import Pipeline
    from avikala.pipeline.settings import SettingsError
    from avikala.result import PageUnit

    try:
        config = _settings()
        cap(options.cpu_seconds, options.address_space)

        async def checked() -> None:
            layout = None
            if config.shape is Shape.TWO_STAGE:
                layout = layout_onnx.OnnxLayoutDetector(
                    config.models_dir, threads=config.layout.threads
                )
            async with Pipeline(config, layout=layout):
                if layout is not None:
                    side = layout_onnx.INPUT_SIZE
                    page = DocumentPage(
                        number=1,
                        width=side,
                        height=side,
                        unit=PageUnit.PIXEL,
                        source=SourceKind.IMAGE,
                    )
                    blank = Image.new("RGB", (side, side), "white")
                    # In a thread, as a parse runs it: a thread has a cost too.
                    await asyncio.to_thread(layout.detect, PageImage(page, blank))

        asyncio.run(checked())
    except (ModelError, SettingsError) as error:
        # The pipeline's own, about its deployment: no document has been read.
        return json.dumps({"outcome": "unready", "message": str(error)}).encode()
    return b'{"outcome": "ready"}'


def main(argv: Sequence[str] | None = None, answers: BinaryIO | None = None) -> int:
    """Run the parse process on the command line ``argv``, or the process's own,
    and write its answer to ``answers``, or to standard output."""
    options = _parser().parse_args(argv)
    with _saying_types_only():
        try:
            if options.worker_pid is not None and not _end_with(options.worker_pid):
                return 1  # There is nothing left to answer.
            answer = _check(options) if options.check_config else _parse(options)
        except BaseException as error:  # So that none is printed by Python.
            if not _refused(error):
                _say(type(error), error.__traceback__)
                return 1
            answer = _REFUSED
        stream = sys.stdout.buffer if answers is None else answers
        stream.write(answer)
        stream.flush()
    return 0


def command() -> int:
    """The ``avikala-parse-job`` command: ``main``, with standard output kept
    for the answer alone."""
    # The answer goes to a copy of standard output, and descriptor 1 to standard
    # error, so that what a library prints, natively or not, reaches the
    # worker's log and does not spoil the answer. It is never put back: C may
    # flush what it buffered only as the process exits.
    answers = os.dup(1)
    os.dup2(2, 1)
    with os.fdopen(answers, "wb") as stream:
        return main(answers=stream)
