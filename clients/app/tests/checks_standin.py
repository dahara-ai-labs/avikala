"""Checks of the tests' own, each registered as any check is: one that finds
something, and ones that fail in each way a check can."""

import os
import re
import time
from collections.abc import Callable
from pathlib import Path

from avikala_app.findings import Answer, Found, Subject


def long_names(subject: Subject) -> Answer:
    """A finding for each table, at its first cell."""
    return Answer(
        [
            Found(
                kind="doubtful",
                rule="long_name",
                reason="The first cell of this table is long.",
                page=grid.page,
                element=grid.element,
                block=grid.block,
                rows=(1,),
                columns=(1,),
            )
            for grid in subject.tables
        ]
    )


def raises(subject: Subject) -> Answer:
    raise ValueError("canary: a line of the document")


def takes_a_while(subject: Subject) -> Answer:
    """Says that it is at work by making a file in the temporary folder, of which
    a check's process is told."""
    (Path(os.environ["TMPDIR"]) / "check-started").touch()
    time.sleep(3)
    return Answer()


def waits_to_be_let(subject: Subject) -> Answer:
    """At work until there is a file ``check-go`` in the temporary folder."""
    folder = Path(os.environ["TMPDIR"])
    (folder / "check-started").touch()
    while not (folder / "check-go").exists():
        time.sleep(0.01)
    return Answer()


def hangs(subject: Subject) -> Answer:
    time.sleep(3600)
    return Answer()


def holds_the_lock(subject: Subject) -> Answer:
    """Matches a pattern for hours in one call that lets no other thread run."""
    re.match(r"(a+)+b", "a" * 60)
    return Answer()


def crashes(subject: Subject) -> Answer:
    os._exit(3)


def floods(subject: Subject) -> Answer:
    text = "x" * 1_000_000
    one = Found(kind="doubtful", rule="x", reason=text, page=1)
    return Answer([one] * 100)


def answers_nonsense(subject: Subject) -> Answer:
    return "no problem"  # pyright: ignore[reportReturnType]


def everywhere(subject: Subject) -> Answer:
    """A finding at each kind of place, and at places that are not there."""

    def one(rule: str, page: int = 1, **place: object) -> Found:
        return Found(
            kind="doubtful",
            rule=rule,
            reason=f"At {rule}.",
            page=page,
            **place,  # pyright: ignore[reportArgumentType]
        )

    return Answer(
        [
            one("page"),
            one("element", element="p1-1"),
            one("cell", element="p1-2", block=1, rows=(2,), columns=(1,)),
            one("no element", element="p9-9", block=1, rows=(2,), columns=(1,)),
            one("no block", element="p1-2", block=7, rows=(2,)),
            one("no row", element="p1-2", block=1, rows=(9,), columns=(1,)),
            one("no column", element="p1-2", block=1, rows=(2,), columns=(0,)),
            one("no added row", element="p1-2", block=1, rows_added=("a1",)),
            one("no page", page=4),
        ]
    )


def missing_rows(subject: Subject) -> Answer:
    """A row that may be missing above a row that is there, and above one that is
    not."""
    return Answer(
        [
            Found(
                kind="does_not_add_up",
                rule=f"{row}",
                reason=f"Above row {row}.",
                page=1,
                element="p1-1",
                block=1,
                rows=(row,),
                missing_above=True,
            )
            for row in (2, 9)
        ]
    )


def too_many(subject: Subject) -> Answer:
    return Answer(
        [
            Found(kind="doubtful", rule=f"{at}", reason="One of many.", page=1)
            for at in range(5_100)
        ]
    )


def made() -> Callable[[Subject], Answer]:
    """A function that is not at the top of a module."""

    def inner(subject: Subject) -> Answer:
        return Answer()

    return inner


def process(subject: Subject) -> Answer:
    """The process it ran in."""
    return Answer(
        [Found(kind="doubtful", rule="process", reason=f"{os.getpid()}", page=1)]
    )
