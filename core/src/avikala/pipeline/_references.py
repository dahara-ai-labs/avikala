"""A character reference, as the Markdown writer and the search for its lines
read one."""

import re

REFERENCE = r"""
    & (?: [A-Za-z][A-Za-z0-9]* ;?
        | \#(?=[0-9]) 0*+ [0-9]{0,7}+ (?![0-9]) ;?
        | \#[xX](?=[0-9a-fA-F]) 0*+ [0-9a-fA-F]{0,6}+ (?![0-9a-fA-F]) ;?
    )
"""
"""A pattern for ``re.VERBOSE``. HTML reads a numbered or an old named reference
without its semicolon. A numbered one can have any number of leading zeros; with
more digits after them than these it stands for no character. Nothing here is
tried twice, however long it is."""

_ZEROS = re.compile(r"(?<=#)0+(?=[0-9])|(?<=#[xX])0+(?=[0-9a-fA-F])")


def without_zeros(reference: str) -> str:
    """``reference`` without the leading zeros of its number: Python reads no
    number of more than some thousands of digits."""
    return _ZEROS.sub("", reference)
