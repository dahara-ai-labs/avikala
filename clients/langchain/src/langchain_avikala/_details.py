"""What a document states, for the loader: the flat keys of each piece's
metadata, and the list for ``on_details``.

The rules and the flat facts are the pipeline's own
(``avikala.pipeline.details``), so that the command and the loader say the same
of the same result. The keys made here hold no detail's value but the edges of a
range of dates; a piece's text and its ``section`` are as the document was read.
The pieces are the same whatever personal values the list is to have.
"""

import logging
from collections.abc import Callable, Collection, Sequence

from avikala.pipeline.details import (
    DateOrder,
    Details,
    Summary,
    find_details,
    summarise_details,
)
from avikala.result import Element, Result

_log = logging.getLogger("langchain_avikala")

# The facts of the dates, which a piece has of the document too.
_OF_THE_DOCUMENT = {
    "dates",
    "dates_unsure",
    "dates_open",
    "date_first",
    "date_last",
}
# And those that it has of its own elements.
_OF_A_PIECE = _OF_THE_DOCUMENT | {
    "script",
    "scripts",
    "tables",
    "pictures",
    "charts",
    "characters",
    "personal_left_out",
}

# Where no date could be looked for: none is counted and the range is open. A
# filter by date can so count on both keys in every piece.
_NOT_LOOKED_FOR = {"dates": 0, "dates_open": 1}

# Of a document that was not read. Other counts of 0 would read as nothing found.
NOT_READ = _NOT_LOOKED_FOR | {
    f"document_{key}": value for key, value in _NOT_LOOKED_FOR.items()
}


class Stated:
    """The details of one result. Where they cannot be taken out, the reading is
    given all the same: its pieces say only that no date was counted and that
    their range is open, and one warning says why."""

    def __init__(
        self, result: Result, *, source: str, date_order: DateOrder | None = None
    ) -> None:
        self._result = result
        self._source = source
        self._date_order: DateOrder | None = date_order
        self._warned = False
        self._found = self._taken(
            lambda: find_details(result, date_order=self._date_order)
        )
        self._document = self._summary(None)

    def metadata(self, elements: Sequence[Element]) -> dict[str, str | int]:
        """The keys of the piece that holds ``elements``. A key with no value is
        absent."""
        own = self._summary(elements)
        of_the_document = (
            _NOT_LOOKED_FOR
            if self._document is None
            else self._document.model_dump(include=_OF_THE_DOCUMENT, exclude_none=True)
        )
        return (
            _NOT_LOOKED_FOR
            if own is None
            else own.model_dump(include=_OF_A_PIECE, exclude_none=True)
        ) | {f"document_{key}": value for key, value in of_the_document.items()}

    def listed(self, personal: Collection[str]) -> Details | None:
        """The list for ``on_details``, with the ``personal`` values that are
        asked for, or ``None`` where it cannot be taken out."""
        if self._found is None or not personal:
            return self._found
        return self._taken(
            lambda: find_details(
                self._result, personal=personal, date_order=self._date_order
            )
        )

    def _summary(self, elements: Sequence[Element] | None) -> Summary | None:
        found = self._found
        if found is None:
            return None
        return self._taken(lambda: summarise_details(self._result, found, elements))

    def _taken[T](self, take: Callable[[], T]) -> T | None:
        try:
            return take()
        except Exception as error:  # No reading is lost over its details.
            if not self._warned:
                self._warned = True
                # The type alone: a message could quote the document.
                _log.warning(
                    "%r: its details could not be taken out: %s",
                    self._source,
                    type(error).__name__,
                )
            return None
