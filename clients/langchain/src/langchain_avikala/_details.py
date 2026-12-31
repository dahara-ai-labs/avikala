"""What stands in a document and, where asked for, what it states, for the
loader: the flat keys of each piece's metadata, and the list for ``on_details``.

The counts and the flat facts of the dates are the pipeline's own, and so are
their names (``avikala.pipeline.details``), so that the command and the loader
say the same of the same result. Counting searches nothing. A document is
searched only where its dates or its list are asked for, and the pieces are the
same whatever personal values the list is to have. The keys made here hold no
detail's value but the edges of a range of dates; a piece's text and its
``section`` are as the document was read.
"""

import logging
from collections.abc import Callable, Collection, Sequence
from functools import cached_property

from avikala.pipeline.details import (
    Contents,
    DateOrder,
    Details,
    find_details,
    summarise_dates,
)
from avikala.result import Element, Result

_log = logging.getLogger("langchain_avikala")

# Where no date could be looked for: none is counted and the range is open. A
# filter by date can so count on both keys in every piece.
_NOT_LOOKED_FOR = {"dates": 0, "dates_open": 1}

# The keys on dates of a document that was not read. It has no counts, as those
# of 0 would read as nothing found.
DATES_NOT_READ = _NOT_LOOKED_FOR | {
    f"document_{key}": value for key, value in _NOT_LOOKED_FOR.items()
}

# Counted by the pipeline and not given in this version.
_HELD_BACK = {"code_language", "code_languages"}

# What counts what one piece holds.
type Counting = Callable[[], Contents]


class Stated:
    """What the metadata of one result's pieces says of what stands in it, and of
    its dates where ``dates`` asks for them; and its details. Where one of these
    cannot be taken out, the reading is given all the same, and one warning says
    why."""

    def __init__(
        self,
        result: Result,
        *,
        source: str,
        dates: bool = False,
        date_order: DateOrder | None = None,
    ) -> None:
        self._result = result
        self._source = source
        self._dates = dates
        self._date_order: DateOrder | None = date_order
        self._warned = False
        self._document = self._dated(None) if dates else {}

    def metadata(
        self, elements: Sequence[Element] | None, counting: Counting
    ) -> dict[str, str | int]:
        """The keys of the piece that holds ``elements``, or with ``None`` of the
        piece that is the whole document. ``counting`` counts what it holds. A
        key with no value is absent."""
        contents = self._taken(counting)
        keys: dict[str, str | int] = {}
        if contents is not None:
            keys = contents.model_dump(exclude_none=True, exclude=_HELD_BACK)
        if self._dates:
            keys |= self._dated(elements)
            keys |= {f"document_{key}": value for key, value in self._document.items()}
        return keys

    def listed(self, personal: Collection[str]) -> Details | None:
        """The list for ``on_details``, with the ``personal`` values that are
        asked for, or ``None`` where it cannot be taken out."""
        if not personal:
            return self._found
        return self._taken(
            lambda: find_details(
                self._result, personal=personal, date_order=self._date_order
            )
        )

    @cached_property
    def _found(self) -> Details | None:
        """The details with no personal value, searched for when first needed."""
        return self._taken(
            lambda: find_details(self._result, date_order=self._date_order)
        )

    def _dated(self, elements: Sequence[Element] | None) -> dict[str, int]:
        found = self._found
        summary = None
        if found is not None:
            summary = self._taken(
                lambda: summarise_dates(self._result, found, elements)
            )
        if summary is None:
            return dict(_NOT_LOOKED_FOR)
        return summary.model_dump(exclude_none=True)

    def _taken[T](self, take: Callable[[], T]) -> T | None:
        try:
            return take()
        except Exception as error:  # No reading is lost over its metadata.
            if not self._warned:
                self._warned = True
                # The type alone: a message could quote the document.
                _log.warning(
                    "%r: some of its details or counts could not be taken out: %s",
                    self._source,
                    type(error).__name__,
                )
            return None
