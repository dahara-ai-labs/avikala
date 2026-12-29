"""Reading on this computer: the engine that ``avikala setup`` installed,
started and supervised by ``avikala.local``, and the pipeline that reads with
it, as ``avikala parse`` does.

No ``AVIKALA_*`` setting of a parse applies here, so that no document can leave
the computer because of a setting nobody remembers (C404).
"""

import asyncio
import logging
import threading
from contextlib import AbstractContextManager

from avikala.local import engine
from avikala.local.engine import Local, LocalEngineError, RunningEngine
from avikala.pipeline import models
from avikala.pipeline.documents import DocumentConfig
from avikala.pipeline.layout import LayoutDetector
from avikala.pipeline.parsing import Pipeline
from avikala.pipeline.settings import read_options
from avikala.result import Result
from langchain_avikala._errors import LoaderSetupError, NotRead
from langchain_avikala._host import in_thread
from langchain_avikala._sources import MAX_DOCUMENT_BYTES

_SETUP = "avikala setup"

# How often a read looks whether the engine is still there.
_LOOK_SECONDS = 0.2

_log = logging.getLogger("langchain_avikala")


def installed() -> tuple[Local, LayoutDetector | None]:
    """What is read with: the installed engine, and ``None`` for the layout
    model. Tests put stand-ins in their place."""
    return Local(), None


class LocalEngine:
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
        self._ending = threading.Lock()
        self._ended = False

    def stopped(self) -> bool:
        return self._running.stopped()

    async def read(self, data: bytes, timeout: float | None) -> Result | NotRead:
        """The result of the document in ``data``, within ``timeout`` seconds.

        A read that is cancelled cancels the parse, and with it its requests.
        """
        loop = asyncio.get_running_loop()
        deadline = None if timeout is None else loop.time() + timeout
        parse = loop.create_task(self._pipeline.parse(data))
        try:
            # An engine that is gone would be asked again and again for each
            # region, so it is looked for while the document is read.
            while not (await asyncio.wait([parse], timeout=_LOOK_SECONDS))[0]:
                if self.stopped():
                    return self._stopped()
                if deadline is not None and loop.time() > deadline:
                    return NotRead(
                        "timed_out",
                        f"the document was not read within {timeout:g} seconds "
                        "(timeout=)",
                    )
        finally:
            if not parse.done():
                parse.cancel()
                await asyncio.wait([parse])
        if self.stopped():
            parse.exception()  # Seen, and of no use: the engine is gone.
            return self._stopped()
        try:
            outcome = parse.result()
        except Exception as error:
            return NotRead(
                "processing_failed",
                f"the reader failed ({type(error).__name__})",
                cause=error,
            )
        if outcome.report.failures:
            self._running.failed = True  # Keep what the engine wrote.
        if outcome.result is None:
            assert outcome.error is not None  # noqa: S101 - a failed parse has one
            return NotRead(outcome.error.code.value, outcome.error.message)
        return outcome.result

    def _stopped(self) -> NotRead:
        self._running.failed = True
        wrote = f"what the engine wrote is in {self._running.log}"
        _log.warning("the local engine stopped while it read a document; %s", wrote)
        return NotRead(
            "engine_stopped",
            "the local engine stopped while it read the document, for want of "
            "memory or another reason",
            detail=wrote,
        )

    async def close(self) -> None:
        try:
            await self._pipeline.aclose()
        finally:
            await in_thread(self.end)

    def end(self) -> None:
        with self._ending:
            if not self._ended:
                self._ended = True
                self._context.__exit__(None, None, None)


def check_this_computer() -> None:
    """Raise ``LoaderSetupError`` where the local engine does not run: anything
    but a Mac with an Apple chip, or one with too little memory."""
    local, _ = installed()
    if (reason := engine.unsupported(local, engine.DEFAULT_PROFILE)) is not None:
        raise LoaderSetupError(
            f"no document can be read on this computer: {reason}. To have them read "
            "by a server, name it with server= (and auth=)"
        )


def open_engine(given_up: threading.Event) -> LocalEngine:
    """Start the engine for the default recogniser. It blocks, and downloads
    nothing. Raises ``LoaderSetupError``.

    Setting ``given_up``, from another thread, gives the start up.
    """
    local, layout = installed()
    name = engine.DEFAULT_PROFILE
    try:
        options = read_options({}, flags=engine.parse_flags(local, name))
        engine.check_installed(local, name)
        if layout is None:  # Before the engine is loaded.
            models.check_layout_model(files=local.layout_files)
    except (LocalEngineError, models.ModelError, OSError) as error:
        raise LoaderSetupError(
            f"the reader is not set up on this computer; run `{_SETUP}` in a "
            f"terminal, which lists what it downloads and asks first: {error}"
        ) from error
    if given_up.is_set():  # The files took a while to check.
        raise engine.StartCancelledError("the local engine's start was cancelled")
    context = engine.running(
        local, name, timeout=engine.START_SECONDS, cancelled=given_up
    )
    try:
        running = context.__enter__()
        try:
            config = engine.connected(options.config, running)
            documents = DocumentConfig(max_document_bytes=MAX_DOCUMENT_BYTES)
            pipeline = Pipeline(
                config.model_copy(update={"documents": documents}), layout=layout
            )
        except BaseException as error:
            context.__exit__(type(error), error, error.__traceback__)
            raise
    except (LocalEngineError, models.ModelError, OSError) as error:
        raise LoaderSetupError(
            f"the local engine could not be started: {error}"
        ) from error
    return LocalEngine(context, running, pipeline)
