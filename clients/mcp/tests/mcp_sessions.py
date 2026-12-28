"""A stand-in for a reading session of the local mode, which needs no engine and
runs on every system, and the settings that point the tool at this computer."""

from collections.abc import Mapping
from dataclasses import dataclass, field

import anyio

from slm_ocr_mcp.local import NotReadError, Report


def local_environment(workspace: str, **changed: str) -> Mapping[str, str]:
    """The server's environment for the local mode; the names are without their
    prefix."""
    variables = {"WORKSPACE": workspace, **changed}
    return {f"SLM_OCR_MCP_{name}": value for name, value in variables.items() if value}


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
class Sessions:
    """Opens stand-in sessions, and keeps what became of each."""

    # What a read gives, after ``delay`` seconds; an exception is raised.
    answer: "dict[str, object] | NotReadError" = field(default_factory=result)
    delay: float = 0.0
    # Why no session can be opened.
    refused: str | None = None
    # Whether the engine ends during the next read.
    ends_in_a_read: bool = False

    opened: list["Session"] = field(default_factory=list["Session"])
    # The most reads that ran at once.
    most_at_once: int = 0
    reading: int = 0
    cancelled: int = 0

    def __call__(self) -> "Session":
        if self.refused is not None:
            raise NotReadError(self.refused)
        session = Session(self)
        self.opened.append(session)
        return session

    @property
    def open(self) -> int:
        return sum(not session.closed for session in self.opened)


@dataclass
class Session:
    sessions: Sessions
    ended: bool = False
    closed: bool = False

    def stopped(self) -> bool:
        return self.ended

    async def read(self, data: bytes, report: Report) -> dict[str, object]:
        assert not self.closed
        sessions = self.sessions
        sessions.reading += 1
        sessions.most_at_once = max(sessions.most_at_once, sessions.reading)
        try:
            await anyio.sleep(sessions.delay)
            await report(1, 2, "1 of 2 pages read")
            await report(2, 2, "2 of 2 pages read")
        except anyio.get_cancelled_exc_class():
            sessions.cancelled += 1
            raise
        finally:
            sessions.reading -= 1
        if sessions.ends_in_a_read:
            sessions.ends_in_a_read = False
            self.ended = True
            raise NotReadError("the engine stopped")
        if isinstance(sessions.answer, NotReadError):
            raise sessions.answer
        return sessions.answer

    async def close(self) -> None:
        self.closed = True
