"""A **document** is read in a process of its own (C305): ``python -m
slm_ocr_app.reading``. Here is what the server gives it, what it tells, the order
it has to tell it in, and the process itself.

The process is given one request, on its standard input alone: the document's
file, the pipeline's configuration and the **engine**'s headers, which can hold a
secret. It asks the engine whether it can read with it, runs the pipeline, and
tells each thing the pipeline tells as it is told (``slm_ocr.pipeline.events``),
and at the end the result, or why there is none. ``processes.TellingProcess`` is
the server's end, which ends it where it goes wrong.

The server takes nothing on trust: every frame has to be one of the shapes here
(``TOLD``), in the order a parse tells them (``Account``).
"""

import asyncio
import contextlib
import hashlib
import os
import sys
import threading
import time
from collections.abc import Callable, Sequence
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Annotated, Any, Literal

import httpx
from pydantic import BaseModel, ConfigDict, Field, TypeAdapter

from slm_ocr.engine import EngineClient, EngineError, EngineRejectedError
from slm_ocr.pipeline.config import PipelineConfig, Shape
from slm_ocr.pipeline.report import ParseReport
from slm_ocr.result import Element, ElementStatus, Page, Result
from slm_ocr_app.processes import Say, telling

if TYPE_CHECKING:
    from slm_ocr.pipeline.events import ParseEvent
    from slm_ocr.pipeline.parsing import ParseOutcome

COMMAND = (sys.executable, "-m", "slm_ocr_app.reading")

# How long one question to the engine may take.
_ANSWERS_WITHIN = 10.0
# How long an engine on this computer that is still loading its model is waited
# for.
_LOADING = 120.0
# As much of the names an engine gives its models as is told on.
_NAMES = 200
# How long one step of the reading's own work on the document may take. The
# pictures' process has half of this for a request; a step here may be the layout
# model on a page, on a slow computer.
STEP_LIMIT = 60.0


class _Frame(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Asked(_Frame):
    """What the server gives the process."""

    path: str
    sha256: str
    config: dict[str, Any]
    """``PipelineConfig``, its headers masked."""
    headers: dict[str, str]
    wait_ready: float | None
    named: bool
    """Whether the person named the engine, or it is the local one's address."""
    local: bool
    """Whether the engine is on this computer."""
    step_limit: float = STEP_LIMIT


def asked(
    path: Path,
    sha256: str,
    config: PipelineConfig,
    *,
    wait_ready: float | None,
    named: bool,
    local: bool,
    step_limit: float = STEP_LIMIT,
) -> bytes:
    """The request to read the document at ``path``, whose content has the hash
    ``sha256``, as ``config`` says."""
    return (
        Asked(
            path=str(path),
            sha256=sha256,
            config=config.model_dump(mode="json"),
            headers={
                name: value.get_secret_value()
                for name, value in config.engine.headers.items()
            },
            wait_ready=wait_ready,
            named=named,
            local=local,
            step_limit=step_limit,
        )
        .model_dump_json()
        .encode()
    )


# --- What it tells ---


class Opened(_Frame):
    """The document passed its checks: its pages."""

    kind: Literal["opened"] = "opened"
    pages: list[Page]


class Found(_Frame):
    """An element as far as it is known before it is read."""

    id: str
    type: str
    layout_label: str | None = None
    box: tuple[float, float, float, float]


class LaidOut(_Frame):
    """A page's regions are found: every element it will have, in order."""

    kind: Literal["laid_out"] = "laid_out"
    page: int
    elements: list[Found]


class ElementRead(_Frame):
    """An element is read, has failed, or is one that is not sent. Its
    ``reading_order`` counts nothing: the result has it."""

    kind: Literal["element"] = "element"
    element: Element


class PageRead(_Frame):
    """Every element of the page is done."""

    kind: Literal["page"] = "page"
    page: int


class Problem(_Frame):
    """Why the pipeline says a parse failed."""

    code: str
    message: str


class Finished(_Frame):
    """The parse ran to its end."""

    kind: Literal["finished"] = "finished"
    result: Result | None = None
    error: Problem | None = None
    report: ParseReport


type Why = Literal[
    "no_engine",
    "engine_not_answering",
    "engine_stopped",
    "engine_wrong_model",
    "layout_model_missing",
    "no_memory",
    "too_long",
    "fault",
]


class Failed(_Frame):
    """The parse could not be run to its end."""

    kind: Literal["failed"] = "failed"
    why: Why
    detail: str = ""
    """For ``engine_wrong_model``, the names the engine serves; for ``fault``, the
    type of the error. Nothing of the document."""


type Told = Opened | LaidOut | ElementRead | PageRead | Finished | Failed

TOLD: TypeAdapter[Told] = TypeAdapter(Annotated[Told, Field(discriminator="kind")])


class OutOfOrderError(Exception):
    """Something told that a parse would not tell at this point."""


class Account:
    """What has been told of one reading, which is all that is known of it until
    its result. ``apply`` takes each thing in turn, and refuses what a parse of
    this document would not tell."""

    def __init__(self, pages: Sequence[Page], *, opened: bool = False) -> None:
        """``pages`` are the document's, as it was opened when it was taken in.
        With ``opened`` it has been told so already, as when it is read again from
        what was kept."""
        self.pages = list(pages)
        self._opened = opened
        self._over = False
        self.found: dict[int, list[Found]] = {}
        """What each page that is laid out will have."""
        self.read: dict[int, dict[str, Element]] = {}
        self.done: set[int] = set()

    @property
    def outstanding(self) -> bool:
        """Whether an element that was found is not yet read."""
        return any(
            len(self.read[page]) < len(found) for page, found in self.found.items()
        )

    def read_whole(self, page: int) -> bool:
        """Whether everything found on the page was read."""
        return page in self.done or (
            page in self.found and len(self.read[page]) == len(self.found[page])
        )

    @property
    def pages_whole(self) -> int:
        return sum(self.read_whole(page) for page in self.found)

    @property
    def pages_in_part(self) -> set[int]:
        """The pages of which something was read, but not everything found."""
        return {
            page
            for page, elements in self.read.items()
            if not self.read_whole(page)
            and any(one.status is not ElementStatus.FAILED for one in elements.values())
        }

    @property
    def parts_not_read(self) -> int:
        """The elements found and not read."""
        return sum(
            len(found) - len(self.read[page]) for page, found in self.found.items()
        )

    @property
    def failed(self) -> int:
        """How many of the elements read were not read."""
        return sum(
            element.status is ElementStatus.FAILED
            for page in self.read.values()
            for element in page.values()
        )

    def apply(self, told: Told) -> int | None:
        """The page that changed, if one did; ``OutOfOrderError``."""
        if self._over:
            raise OutOfOrderError("more after the end")
        match told:
            case Opened():
                if self._opened or not _same_pages(told.pages, self.pages):
                    raise OutOfOrderError("not the pages of the document")
                self._opened = True
                return None
            case Failed():
                self._over = True
                return None
            case _ if not self._opened:
                raise OutOfOrderError("before the document was opened")
            case LaidOut():
                return self._laid_out(told)
            case ElementRead():
                return self._element(told.element)
            case PageRead():
                return self._page(told.page)
            case Finished():
                self._finished(told)
                return None

    def _laid_out(self, told: LaidOut) -> int:
        ids = {one.id for one in told.elements}
        if (
            not 1 <= told.page <= len(self.pages)
            or told.page in self.found
            or len(ids) != len(told.elements)
        ):
            raise OutOfOrderError("a page laid out twice, or not one of the pages")
        self.found[told.page] = told.elements
        self.read[told.page] = {}
        return told.page

    def _element(self, element: Element) -> int:
        page = element.page
        if (
            page not in self.found
            or element.id in self.read[page]
            or element.id not in {one.id for one in self.found[page]}
        ):
            raise OutOfOrderError("an element that was not found, or read twice")
        self.read[page][element.id] = element
        return page

    def _page(self, page: int) -> int:
        if (
            page not in self.found
            or page in self.done
            or len(self.read[page]) < len(self.found[page])
        ):
            raise OutOfOrderError("a page done before its elements, or twice")
        self.done.add(page)
        return page

    def _finished(self, told: Finished) -> None:
        if (told.result is None) == (told.error is None):
            raise OutOfOrderError("an end with neither a result nor an error, or both")
        if told.result is not None and (
            len(self.done) < len(self.pages)
            or not _same_pages(told.result.pages, self.pages)
        ):
            raise OutOfOrderError("a result of what was not all read")
        self._over = True


def _same_pages(one: Sequence[Page], other: Sequence[Page]) -> bool:
    return len(one) == len(other) and all(
        a.number == b.number
        and a.unit is b.unit
        # Another build of PDFium may round otherwise.
        and abs(a.width - b.width) <= 0.5
        and abs(a.height - b.height) <= 0.5
        for a, b in zip(one, other, strict=True)
    )


# --- The process's end ---


class _StopError(Exception):
    """The reading ends without a parse having run to its end."""

    def __init__(self, why: Why, detail: str = "") -> None:
        super().__init__(why)
        self.told = Failed(why=why, detail=detail)


def _config(request: Asked) -> PipelineConfig:
    config = dict(request.config)
    config["engine"] = config["engine"] | {"headers": request.headers}
    return PipelineConfig.model_validate(config)


def _client(config: PipelineConfig) -> EngineClient:
    return EngineClient(
        config.engine.base_url,
        config.engine.model,
        headers={
            name: value.get_secret_value()
            for name, value in config.engine.headers.items()
        },
    )


async def _answers(client: EngineClient) -> bool:
    """Whether the engine says it is ready, asked twice, a second apart. One
    whose answer cannot be told either way is taken to be there."""
    for again in (False, True):
        if again:
            await asyncio.sleep(1)
        try:
            async with asyncio.timeout(_ANSWERS_WITHIN):
                if await client.ask_ready() is None:
                    return True
        except EngineRejectedError:
            return True  # It answers, though not to this question.
        except (EngineError, TimeoutError):
            pass
    return False


async def _served(config: PipelineConfig) -> httpx.Response:
    """What the engine says it serves. To the engine alone, with no proxy of the
    environment and no redirect."""
    async with httpx.AsyncClient(
        base_url=config.engine.base_url,
        headers={
            name: value.get_secret_value()
            for name, value in config.engine.headers.items()
        },
        timeout=_ANSWERS_WITHIN,
        trust_env=False,
        follow_redirects=False,
    ) as client:
        return await client.get("/v1/models")


def _names(answer: httpx.Response) -> list[str]:
    """The names an engine gives the models in its list of them, each with its
    other names, as llama-server gives them; none where the answer is no such
    list."""
    with contextlib.suppress(ValueError, KeyError, TypeError, AttributeError):
        return [
            str(name)
            for one in answer.json()["data"]
            for name in (one["id"], *one.get("aliases", []))
        ]
    return []


async def _ready(config: PipelineConfig, request: Asked) -> None:
    """Return if the engine can be read with; ``_StopError`` where it cannot.

    Where it says nothing either way, the parse finds out."""
    missing: Why = "engine_not_answering" if request.named else "no_engine"
    if request.wait_ready is not None:
        async with _client(config) as client:
            try:
                await client.wait_until_ready(timeout=request.wait_ready)
            except EngineError as error:
                raise _StopError("engine_not_answering") from error
    try:
        served = await _served(config)
        if served.status_code == 503 and request.local:
            # A local engine that is still loading its model.
            async with _client(config) as client:
                await client.wait_until_ready(timeout=_LOADING)
            served = await _served(config)
    except httpx.ConnectError as error:
        raise _StopError(missing) from error
    except EngineError as error:
        raise _StopError("engine_not_answering") from error
    except httpx.HTTPError:
        return  # Slow to answer, as one that is starting a machine is.
    names = _names(served) if served.is_success else []
    if names and config.engine.model not in names:
        raise _StopError("engine_wrong_model", ", ".join(names)[:_NAMES])


@dataclass
class _Watch:
    """The parse's observer: it tells each event on, and where a part fails has
    the engine asked whether it is still there. What it does returns at once.

    A part that fails is held until the engine has answered: where it has stopped,
    the parts that were on their way did not fail of their own, and are told as
    never read, as is the end of a page that holds one."""

    say: Say

    def __post_init__(self) -> None:
        self.look = asyncio.Event()
        self._held: list[ElementRead | PageRead] = []

    def __call__(self, event: "ParseEvent") -> None:
        told = _told(event)
        if (
            isinstance(told, ElementRead)
            and told.element.status is ElementStatus.FAILED
        ):
            self._held.append(told)
            self.look.set()
        elif isinstance(told, PageRead) and self._holds(told.page):
            self._held.append(told)
        else:
            self._say(told)

    def _holds(self, page: int) -> bool:
        return any(
            isinstance(one, ElementRead) and one.element.page == page
            for one in self._held
        )

    def _say(self, told: "Told") -> None:
        self.say(told.model_dump_json().encode())

    def release(self, count: int | None = None) -> None:
        """Tell the first ``count`` of what is held, or all of it, and the ends of
        pages that then wait for nothing."""
        count = len(self._held) if count is None else count
        going, self._held = self._held[:count], self._held[count:]
        while self._held and isinstance(first := self._held[0], PageRead):
            if self._holds(first.page):
                break
            going.append(self._held.pop(0))
        for told in going:
            self._say(told)

    async def engine_gone(self, client: EngineClient) -> None:
        """Return once a part has failed and the engine does not answer. Without
        this every part after it would be tried, and tried again."""
        while True:
            await self.look.wait()
            self.look.clear()
            asked_about = len(self._held)
            if not await _answers(client):
                return
            self.release(asked_about)


def _told(event: "ParseEvent") -> "Opened | LaidOut | ElementRead | PageRead":
    from slm_ocr.pipeline import events

    match event:
        case events.DocumentOpened():
            return Opened(pages=list(event.pages))
        case events.PageLaidOut():
            return LaidOut(
                page=event.page,
                elements=[
                    Found(
                        id=one.id,
                        type=one.type.value,
                        layout_label=one.layout_label,
                        box=one.bounding_box,
                    )
                    for one in event.elements
                ],
            )
        case events.ElementDone():
            return ElementRead(
                element=Element(
                    id=event.id,
                    type=event.type,
                    layout_label=event.layout_label,
                    page=event.page,
                    bounding_box=event.bounding_box,
                    reading_order=0,
                    status=event.status,
                    text=event.text,
                    text_format=event.text_format,
                    error=event.error,
                )
            )
        case events.PageDone():
            return PageRead(page=event.page)


async def _parsed(
    config: PipelineConfig, data: bytes, say: Say
) -> "ParseOutcome | None":
    """The outcome of the parse, or ``None`` where the engine stopped answering
    part-way."""
    from slm_ocr.pipeline.models import MissingWeightsError
    from slm_ocr.pipeline.parsing import Pipeline

    try:
        pipeline = Pipeline(config)
    except MissingWeightsError:
        raise _StopError("layout_model_missing") from None
    async with pipeline, _client(config) as client:
        watch = _Watch(say)
        parse = asyncio.create_task(pipeline.parse(data, observer=watch))
        gone = asyncio.create_task(watch.engine_gone(client))
        try:
            await asyncio.wait({parse, gone}, return_when=asyncio.FIRST_COMPLETED)
            if not parse.done():
                return None
            outcome = await parse
            # The engine may have stopped with too little left to notice.
            if outcome.report.failures and not await _answers(client):
                return None
            watch.release()
            return outcome
        finally:
            for task in (parse, gone):
                task.cancel()
            await asyncio.gather(parse, gone, return_exceptions=True)


class _OwnWork(ThreadPoolExecutor):
    """The threads that the work on the document runs in, so that each piece of
    it is timed. What waits for the engine does not run in them."""

    def __init__(self) -> None:
        super().__init__()
        self.began: dict[int, float] = {}
        """When each thread that is at work began what it does."""

    def submit[**P, T](
        self, fn: Callable[P, T], /, *args: P.args, **kwargs: P.kwargs
    ) -> "Future[T]":
        def timed() -> T:
            thread = threading.get_ident()
            self.began[thread] = time.monotonic()
            try:
                return fn(*args, **kwargs)
            finally:
                del self.began[thread]

        return super().submit(timed)


async def _within(limit: float, say: Say) -> None:
    """Hold the reading's own work to ``limit`` seconds a step, in the threads it
    runs in and on the event loop: past it the process says so and ends. The
    waits for the engine are no part of it."""
    work = _OwnWork()
    loop = asyncio.get_running_loop()
    loop.set_default_executor(work)
    turned = time.monotonic()
    every = min(limit / 4, 1.0)

    def turn() -> None:
        nonlocal turned
        turned = time.monotonic()
        loop.call_later(every, turn)

    def watch() -> None:
        # Once the loop is closed what is left is to say how the reading ended.
        while not loop.is_closed():
            time.sleep(every)
            since = min([turned + every, *list(work.began.values())])
            if time.monotonic() - since > limit:
                say(Failed(why="too_long").model_dump_json().encode())
                say.flush()
                os._exit(0)

    turn()
    threading.Thread(target=watch, daemon=True).start()


async def _read(request: Asked, say: Say) -> Finished:
    await _within(request.step_limit, say)
    config = _config(request)
    data = await asyncio.to_thread(Path(request.path).read_bytes)
    if hashlib.sha256(data).hexdigest() != request.sha256:
        raise _StopError("fault", "the kept document is not the one that was taken in")
    if config.shape is Shape.TWO_STAGE:
        from slm_ocr.pipeline import models

        # Before the engine is asked, as it is quick and needs nothing.
        try:
            await asyncio.to_thread(models.check_layout_model, config.models_dir)
        except models.MissingWeightsError:
            raise _StopError("layout_model_missing") from None
    await _ready(config, request)
    outcome = await _parsed(config, data, say)
    if outcome is None:
        raise _StopError("engine_stopped")
    error = None
    if outcome.error is not None:
        error = Problem(code=outcome.error.code.value, message=outcome.error.message)
    return Finished(result=outcome.result, error=error, report=outcome.report)


def main() -> None:
    with telling() as (request, say):
        try:
            told: Finished | Failed = asyncio.run(
                _read(Asked.model_validate_json(request), say)
            )
        except _StopError as stopped:
            told = stopped.told
        except MemoryError:
            told = Failed(why="no_memory")
        except Exception as error:
            # By its type alone: a message may hold what the document holds.
            told = Failed(why="fault", detail=type(error).__name__)
        say(told.model_dump_json().encode())


if __name__ == "__main__":
    main()
