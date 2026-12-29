"""The two errors of a load, and what became of a document that was not read."""

from collections.abc import Callable
from dataclasses import dataclass


@dataclass(frozen=True)
class NotRead:
    """Why a document has no result."""

    code: str
    """The contract's, such as ``unreadable_document``, or one of the loader's:
    ``cannot_open``, ``timed_out``, ``engine_stopped``, and with a server
    ``unreachable``, ``outcome_unknown``, ``job_gone`` and
    ``answer_not_understood``."""

    reason: str
    """In words, which quote nothing of the document."""

    cause: BaseException | None = None

    detail: str = ""
    """What names this computer or this run, such as the path of a log, or what
    a server wrote: for the exception, and never for the metadata."""

    job: str = ""
    """The ID of the server's job: for the exception and the log, and never for
    the metadata, where it would make each load look new."""


class DocumentNotReadError(Exception):
    """A document could not be read, and ``on_error`` is ``"raise"``."""

    def __init__(
        self, source: str, code: str, reason: str, not_read: tuple[str, ...] = ()
    ) -> None:
        message = f"{source} was not read ({code}): {reason}"
        if not_read:
            message += f". Also not read: {', '.join(not_read)}"
        super().__init__(message)
        self.source = source
        self.code = code
        self.reason = reason
        self.not_read = not_read
        """The other documents that were given and of which nothing was read."""

    def __reduce__(
        self,
    ) -> tuple[
        Callable[..., "DocumentNotReadError"], tuple[str, str, str, tuple[str, ...]]
    ]:
        # An exception's own way calls `__init__` with the message alone.
        return type(self), (self.source, self.code, self.reason, self.not_read)


class LoadStoppedError(Exception):
    """What would fail every document, met when one of them is under way through
    a server. The loader raises ``LoaderSetupError`` for it, which names that
    document and those that were not read."""

    def __init__(self, why: str, job: str = "") -> None:
        super().__init__(why)
        self.why = why
        self.job = job
        """The job that was made for the document, which is kept."""


class WithheldError(Exception):
    """Stands for a fault of the reader in a log, with the fault's traceback: its
    own message may quote the document."""


class LoaderSetupError(Exception):
    """What would fail every document, and so is raised whatever ``on_error``
    is: a computer the local engine does not run on, no engine set up, or one
    that does not start; with a server, a setting that is wrong, credentials it
    refuses, a certificate that cannot be verified, an address where its API is
    not, or one that cannot be reached at all."""
