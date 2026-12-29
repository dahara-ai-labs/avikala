"""The local mode's reader: the engine that ``avikala setup`` installed, started and
supervised by ``avikala.local``, and the pipeline that reads with it, as
``avikala parse`` does.

It is imported only where the reader is installed, and not on Windows, where
there is no local engine.
"""

import json
import logging
import threading
from contextlib import AbstractContextManager

import anyio

from avikala.local import engine
from avikala.local.engine import Local, LocalEngineError, RunningEngine
from avikala.pipeline import models
from avikala.pipeline.events import DocumentOpened, PageDone, ParseEvent
from avikala.pipeline.layout import LayoutDetector
from avikala.pipeline.parsing import ParseOutcome, Pipeline
from avikala.pipeline.settings import read_options
from avikala_mcp.local import NotReadError, Report

_SETUP = "avikala setup"
_log = logging.getLogger("avikala_mcp")


class EngineReader:
    """An engine that answers, and the pipeline that reads with it."""

    def __init__(
        self,
        context: AbstractContextManager[RunningEngine],
        running: RunningEngine,
        pipeline: Pipeline,
    ) -> None:
        self._context = context
        self._running = running
        self._pipeline = pipeline

    def stopped(self) -> bool:
        return self._running.stopped()

    async def read(
        self, data: bytes, report: Report, language: str | None
    ) -> dict[str, object]:
        outcome = await self._parse(data, report, language)
        if outcome.report.failures:
            self._running.failed = True  # Keep what the engine wrote.
        if self.stopped():
            self._running.failed = True
            _log.warning(
                "the local engine stopped; what it wrote is in %s", self._running.log
            )
            raise NotReadError(
                "The local engine stopped while it read the document, for want of "
                "memory or another reason that its log gives, which the server's "
                "log names. Call again to start a new one."
            )
        if outcome.result is None:
            error = outcome.error
            assert error is not None  # noqa: S101 - a failed parse has one
            raise NotReadError(
                f"The document could not be read: {error.code}: {error.message}"
            )
        return json.loads(outcome.result.model_dump_json())

    async def _parse(
        self, data: bytes, report: Report, language: str | None
    ) -> ParseOutcome:
        """The parse of ``data``, with each page that is read told to ``report``."""
        pages = done = 0
        outcome: ParseOutcome | None = None

        async def tell(read: int, of: int) -> None:
            await report(read, of, f"{read} of {of} pages read")

        async with anyio.create_task_group() as told:

            def observe(event: ParseEvent) -> None:
                nonlocal pages, done
                if isinstance(event, DocumentOpened):
                    pages = len(event.pages)
                elif isinstance(event, PageDone):
                    done += 1
                    # In the order they are started in.
                    told.start_soon(tell, done, pages)

            outcome = await self._pipeline.parse(
                data, observer=observe, language=language
            )
        assert outcome is not None  # noqa: S101 - or the parse raised
        return outcome

    async def close(self) -> None:
        try:
            await self._pipeline.aclose()
        finally:
            await anyio.to_thread.run_sync(self._context.__exit__, None, None, None)


def open_engine_reader(
    local: Local | None = None,
    layout: LayoutDetector | None = None,
    cancelled: threading.Event | None = None,
) -> EngineReader:
    """Start the engine for the default recogniser. ``local`` takes the place of
    the installed engine and ``layout`` of the layout model, in tests. Setting
    ``cancelled``, from another thread, gives the start up.

    It blocks, and downloads nothing. Raises ``NotReadError``.
    """
    cancelled = cancelled or threading.Event()
    local = local or Local()
    name = engine.DEFAULT_PROFILE
    if (reason := engine.unsupported(local, name)) is not None:
        raise NotReadError(
            f"No document can be read on this computer: {reason}. Set "
            "AVIKALA_MCP_URL to a target."
        )
    # The settings of `avikala parse` given nothing: no AVIKALA_* variable of
    # the parse applies here.
    options = read_options({}, flags=engine.parse_flags(local, name))
    try:
        engine.check_installed(local, name)
        if layout is None:  # Before the engine is loaded.
            models.check_layout_model(files=local.layout_files)
    except (LocalEngineError, models.ModelError, OSError) as error:
        _log.warning("%s", error)
        raise NotReadError(
            f"The reader is not set up on this computer. Run `{_SETUP}` in a "
            "terminal, which lists what it downloads and asks first, then call "
            "again."
        ) from None
    if cancelled.is_set():  # The files took a while to check.
        raise NotReadError("The start of the local engine was given up.")
    context = engine.running(
        local, name, timeout=engine.START_SECONDS, cancelled=cancelled
    )
    try:
        running = context.__enter__()
        try:
            pipeline = Pipeline(
                engine.connected(options.config, running), layout=layout
            )
        except BaseException as error:
            context.__exit__(type(error), error, error.__traceback__)
            raise
    except (LocalEngineError, models.ModelError, OSError) as error:
        # Its message names files of this computer: for the log, not the answer.
        _log.warning("%s", error)
        raise NotReadError(
            "The local engine could not be started, for want of memory or another "
            "reason that the server's log gives."
        ) from None
    return EngineReader(context, running, pipeline)
