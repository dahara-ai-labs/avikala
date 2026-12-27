"""Whether a statement's lines are written newest first, as far as their dates
show it."""

import re
from collections.abc import Sequence
from itertools import pairwise

# By the first letters of the month's name; four of them part June from July.
_MONTHS = {
    name: number
    for number, names in enumerate(
        (
            "jan ene gen",
            "feb fév févr",
            "mar mär mars mrt",
            "apr avr abr",
            "may mai mei mag",
            "jun juin giu",
            "jul juil lug",
            "aug aoû ago",
            "sep set",
            "oct okt ott",
            "nov",
            "dec dez déc dic",
        ),
        start=1,
    )
    for name in names.split()
}


def _key(text: str, *, month_first: bool) -> tuple[int, int, int] | None:
    """A date as year, month and day, to be compared; the year is 0 if none is
    written."""
    lower = text.lower()
    numbers = [int(part) for part in re.findall("[0-9]+", lower)]
    word = re.search(r"[a-zéûä]{3,}", lower)
    if word:
        month = _MONTHS.get(word[0][:4]) or _MONTHS.get(word[0][:3])
        if month is None or not numbers:
            return None
        year = next((number for number in numbers if number > 31), 0)
        return year, month, numbers[0] if numbers[0] <= 31 else 0
    if len(numbers) < 2:
        return None
    if numbers[0] > 31:
        return numbers[0], numbers[1], numbers[-1]
    day, month = numbers[0], numbers[1]
    if month_first:
        day, month = month, day
    return (numbers[2] if len(numbers) > 2 else 0), month, day


def day_of(text: str) -> tuple[int, int, int] | None:
    """A date as year, month and day, its day written before its month."""
    return _key(text, month_first=False)


def newest_first(dates: Sequence[str]) -> bool:
    """Whether ``dates``, in the order written, mostly go back in time."""
    best = 0
    for month_first in (False, True):
        keys = [
            key
            for date in dates
            if date and (key := _key(date, month_first=month_first))
        ]
        if any(not 1 <= month <= 12 for _, month, _ in keys):
            continue
        falls = sum(after < before for before, after in pairwise(keys))
        rises = sum(after > before for before, after in pairwise(keys))
        if abs(falls - rises) > abs(best):
            best = falls - rises
    return best > 0
