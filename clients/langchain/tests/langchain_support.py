"""Made results, and what the loader's tests share."""

import contextlib
import os
import shutil
import signal
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Generator, Sequence
from pathlib import Path
from typing import Any

from avikala.local import engine
from avikala.local.engine import Local, RunningEngine
from avikala.pipeline.layout import Region
from avikala.pipeline.markdown import to_markdown
from avikala.result import SCHEMA_VERSION, Result
from langchain_avikala import _host
from langchain_avikala._pieces import Mode
from pipeline_support import StandInLayout, small_pdf

MODES: tuple[Mode, ...] = ("document", "page", "element")

_FORMATS = {"table": "html", "formula": "latex"}


def element(
    page: int,
    position: int,
    type: str,  # noqa: A002 - the result's own name for it
    text: str = "",
    *,
    label: str | None = "text",
    failed: str | None = None,
) -> dict[str, object]:
    """An element of a made result, at ``position`` on ``page``."""
    made: dict[str, Any] = {
        "id": f"p{page}-{position}",
        "type": type,
        "page": page,
        "bounding_box": [0.1, 1 / 3, 0.9, 2 / 3],
        "status": "failed" if failed else "succeeded",
    }
    if label is not None:
        made["layout_label"] = label
    if failed:
        made["error"] = {"message": failed}
    else:
        made["text"] = text
        if type in _FORMATS:
            made["text_format"] = _FORMATS[type]
        if type == "table":
            made["confidence"] = 1 / 3
    return made


def result_of(
    elements: Sequence[dict[str, object]],
    *,
    pages: int = 1,
    findings: Sequence[dict[str, object]] = (),
    checks: Sequence[dict[str, object]] = (),
    version: str = SCHEMA_VERSION,
) -> Result:
    """The result of a document of ``pages`` pages with these elements, in the
    order they are read in, and with what the checks say of it."""
    ordered = [entry | {"reading_order": order} for order, entry in enumerate(elements)]
    described = {
        "schema_version": version,
        "pages": [
            {"number": n, "width": 612, "height": 792.1234567891, "unit": "point"}
            for n in range(1, pages + 1)
        ],
        "markdown": "",
        "elements": ordered,
        "findings": list(findings),
        "checks": list(checks),
    }
    result = Result.model_validate(described, strict=False)
    # As the pipeline's assembly writes it.
    markdown = to_markdown(
        result.elements, findings=result.findings, checks=result.checks
    )
    return result.model_copy(update={"markdown": markdown})


def finding(
    page: int | None,
    position: int | None = None,
    *,
    check: str = "made_up",
    rule: str = "made_up",
    kind: str = "doubtful",
    reason: str = "A doubt.",
) -> dict[str, object]:
    """A finding of a made result, about the element at ``position`` on ``page``,
    or about the page, or with no page about the whole document."""
    made: dict[str, object] = {
        "check": check,
        "rule": rule,
        "kind": kind,
        "reason": reason,
    }
    if page is not None:
        made["page"] = page
    if position is not None:
        made["element"] = f"p{page}-{position}"
    return made


def ran(name: str, state: str = "done", why: str | None = None) -> dict[str, object]:
    """A check of a made result."""
    made: dict[str, object] = {"id": name, "state": state}
    if why is not None:
        made["why"] = why
    return made


def everywhere() -> StandInLayout:
    """Layout detection that finds one region of text over the whole of each
    page."""
    whole = Region(label="text", box=(0, 0, 4000, 4000), score=1.0, order=0)
    return StandInLayout({number: [whole] for number in range(1, 10)})


def pdf(folder: Path, name: str, pages: int = 1) -> str:
    """A PDF of ``pages`` pages at ``folder``, and its path."""
    path = folder / name
    path.write_bytes(small_pdf([f"page {n} of {name}" for n in range(1, pages + 1)]))
    return str(path)


def broken_pdf(folder: Path, name: str) -> str:
    """A file that begins as a PDF does, and cannot be read."""
    path = folder / name
    path.write_bytes(b"%PDF-1.7\nnothing that a PDF holds\n")
    return str(path)


def within[T](seconds: float, function: Callable[[], T]) -> T:
    """What ``function`` returns, from a thread of its own, and a failure if it
    has not returned after ``seconds``: a deadlock does not stop the tests."""
    done: list[T] = []
    raised: list[BaseException] = []

    def run() -> None:
        try:
            done.append(function())
        except BaseException as error:
            raised.append(error)

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    thread.join(seconds)
    assert not thread.is_alive(), f"still running after {seconds} seconds"
    if raised:
        raise raised[0]
    return done[0]


def _listed(holding: str) -> list[tuple[int, str]]:
    """The processes that name ``holding``: each one's ID and command line."""
    ps = shutil.which("ps")
    assert ps is not None
    listed = subprocess.run(  # noqa: S603 - ps, with fixed arguments
        [ps, "axww", "-o", "pid=,command="], check=True, capture_output=True, text=True
    )
    found: list[tuple[int, str]] = []
    for line in listed.stdout.splitlines():
        if holding in line:
            pid, _, command = line.strip().partition(" ")
            found.append((int(pid), command))
    return found


def processes(holding: str) -> list[str]:
    """The command lines of the processes that name ``holding``."""
    return [command for _, command in _listed(holding)]


def end_all(holding: str) -> None:
    """Kill every process that names ``holding``, a folder of one test's own:
    a program the test started, what that forked, and their engines. A test that
    failed or ran into its limit can leave any of them running for ever."""

    def none_left() -> bool:
        found = _listed(holding)
        for pid, _ in found:
            with contextlib.suppress(ProcessLookupError):
                os.kill(pid, signal.SIGKILL)
        return not found

    eventually(none_left)


def eventually(true: Callable[[], bool], seconds: float = 15) -> None:
    deadline = time.monotonic() + seconds
    while not true():
        assert time.monotonic() < deadline, "not so in time"
        time.sleep(0.05)


class Engines:
    """The engines that are started for ``local``."""

    def __init__(self, local: Local) -> None:
        self.local = local
        self.started: list[RunningEngine] = []
        self.most = 0
        """The most that ran at once, as each started."""

        self._running = engine.running

    @contextlib.contextmanager
    def running(self, *arguments: Any, **named: Any) -> Generator[RunningEngine]:
        with self._running(*arguments, **named) as started:
            self.started.append(started)
            self.most = max(self.most, sum(not e.stopped() for e in self.started))
            yield started

    def running_now(self) -> int:
        return sum(not started.stopped() for started in self.started)

    def assert_none_left(self) -> None:
        """No supervisor, no engine and no folder of an engine's is left."""
        folder = str(self.local.directory)
        if sys.platform != "win32":  # No engine starts there, and it has no `ps`.
            eventually(lambda: not processes(folder))
        assert not list(self.local.directory.glob("run-*"))


def end_the_kept_thread() -> None:
    """End the thread that the loader keeps between loads, if there is one."""
    kept = _host._host  # pyright: ignore[reportPrivateUsage]
    if kept is None:
        return
    kept.wait(kept.loop.shutdown_default_executor())
    kept.loop.call_soon_threadsafe(kept.loop.stop)
    kept.thread.join(30)
    assert not kept.thread.is_alive()
    kept.loop.close()
    _host._host = None  # pyright: ignore[reportPrivateUsage]
