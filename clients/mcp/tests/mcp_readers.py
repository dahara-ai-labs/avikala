"""A stand-in for a reader of the local mode, which needs no engine and
runs on every system, and the settings that point the tool at this computer."""

import threading
from collections.abc import Mapping
from dataclasses import dataclass, field

import anyio

from avikala_mcp.local import NotReadError, Report


def local_environment(workspace: str, **changed: str) -> Mapping[str, str]:
    """The server's environment for the local mode; the names are without their
    prefix."""
    variables = {"WORKSPACE": workspace, **changed}
    return {f"AVIKALA_MCP_{name}": value for name, value in variables.items() if value}


def element(number: int, page: object, **changed: object) -> dict[str, object]:
    """An element of a result, a paragraph that was read unless ``changed``."""
    return {
        "id": f"p{page}-e{number}",
        "type": "paragraph",
        "page": page,
        "status": "succeeded",
        "text": "words",
        **changed,
    }


def result(*elements: dict[str, object], pages: int = 1) -> dict[str, object]:
    return {
        "markdown": "read here",
        "elements": list(elements) or [element(1, 1)],
        "pages": [{"number": number} for number in range(1, pages + 1)],
    }


@dataclass
class Readers:
    """Opens stand-in readers, and keeps what became of each."""

    # What a read gives, after ``delay`` seconds; an exception is raised.
    answer: "dict[str, object] | BaseException" = field(default_factory=result)
    delay: float = 0.0
    # Why no reader can be opened.
    refused: BaseException | None = None
    # An engine that is not ready until this is set.
    ready: threading.Event | None = None
    # Whether the start goes on to open its reader, although it is given up.
    deaf: bool = False
    # Whether the engine ends during the next read.
    ends_in_a_read: bool = False
    # Whether it ends as a read begins, which then goes on for ``delay``.
    ends_as_a_read_begins: bool = False

    opened: list["Reader"] = field(default_factory=list["Reader"])
    # The language each read was told of.
    languages: list[str | None] = field(default_factory=list[str | None])
    # The most reads that ran at once.
    most_at_once: int = 0
    reading: int = 0
    cancelled: int = 0
    # The starts that were asked for, and those given up before they were ready.
    started: int = 0
    abandoned: int = 0

    def __call__(self, cancelled: threading.Event) -> "Reader":
        self.started += 1
        if self.ready is not None:
            while not self.ready.wait(0.02):
                if cancelled.is_set() and not self.deaf:
                    self.abandoned += 1
                    raise NotReadError("given up")
        if self.refused is not None:
            raise self.refused
        reader = Reader(self)
        self.opened.append(reader)
        return reader

    @property
    def open(self) -> int:
        return sum(not reader.closed for reader in self.opened)


@dataclass
class Reader:
    readers: Readers
    ended: bool = False
    closed: bool = False

    def stopped(self) -> bool:
        return self.ended

    async def read(
        self, data: bytes, report: Report, language: str | None
    ) -> dict[str, object]:
        assert not self.closed
        readers = self.readers
        readers.languages.append(language)
        readers.reading += 1
        readers.most_at_once = max(readers.most_at_once, readers.reading)
        self.ended = self.ended or readers.ends_as_a_read_begins
        try:
            await anyio.sleep(readers.delay)
            await report(1, 2, "1 of 2 pages read")
            await report(2, 2, "2 of 2 pages read")
        except anyio.get_cancelled_exc_class():
            readers.cancelled += 1
            raise
        finally:
            readers.reading -= 1
        if readers.ends_in_a_read:
            readers.ends_in_a_read = False
            self.ended = True
            raise NotReadError("the engine stopped")
        if isinstance(readers.answer, BaseException):
            raise readers.answer
        return readers.answer

    async def close(self) -> None:
        self.closed = True
