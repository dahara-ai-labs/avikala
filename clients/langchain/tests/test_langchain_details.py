"""What a piece says of what stands in it and, where asked for, of its dates
(#374), what ``on_details`` gets, and the loader's arguments for them.

What is counted and what the rules take out of a text is the pipeline's own, and
has its own tests: here the dates are plain ones, ``2026-03-12`` and
``03/04/2026``."""

import asyncio
import hashlib
import logging
import pickle
import threading
from collections.abc import AsyncGenerator, Callable, Generator, Sequence
from functools import partial
from pathlib import Path
from typing import Any, Literal, Never

import pytest
from langchain_core.documents import Document

from avikala.pipeline.details import (
    Contents,
    Details,
    count_contents,
    find_details,
    summarise_dates,
)
from avikala.result import Result
from langchain_avikala import AvikalaLoader, _details, _pieces, _ways
from langchain_avikala._details import Stated
from langchain_avikala._pieces import Mode, not_read, pieces
from langchain_support import (
    MODES,
    Engines,
    element,
    eventually,
    finding,
    pdf,
    result_of,
)

# The released keys, in their order.
RELEASED = [
    "source",
    "document_sha256",
    "mode",
    "schema_version",
    "pages",
    "page",
    "page_width",
    "page_height",
    "page_unit",
    "status",
    "failed_elements",
    "elements_without_text",
    "findings",
    "not_judged",
    "checks",
    "checks_named",
    "remarks",
]

# What a piece says of dates where none could be looked for.
UNKNOWN = {"dates": 0, "dates_open": 1, "document_dates": 0, "document_dates_open": 1}


def of(
    result: Result, mode: Mode = "page", *, dates: bool = True, **named: Any
) -> list[Document]:
    stated = Stated(result, source="a.pdf", dates=dates, **named)
    return pieces(result, source="a.pdf", sha="0" * 64, mode=mode, stated=stated)


def unread(mode: Mode, *, dates: bool) -> Document:
    return not_read(
        source="b.pdf",
        sha=None,
        mode=mode,
        code="cannot_open",
        reason="No file.",
        dates=dates,
    )


def dates_of(piece: Document) -> dict[str, object]:
    """The keys of ``piece`` whose name holds "date"."""
    return {key: value for key, value in piece.metadata.items() if "date" in key}


def counts_of(piece: Document) -> dict[str, object]:
    """The keys of ``piece`` that say what stands in it."""
    return {
        key: piece.metadata[key]
        for key in Contents.model_fields
        if key in piece.metadata
    }


def broken(*given: object, **named: object) -> Never:
    raise RuntimeError("SECRET: a line of the document")


def invoice() -> Result:
    """A date on the first page, and none on the second."""
    return result_of(
        [
            element(1, 1, "paragraph", "Invoice of 2026-03-12 for the work done."),
            element(2, 1, "paragraph", "Payment terms: within a month of receipt."),
        ],
        pages=2,
    )


def mixed() -> Result:
    """Three pages, the last with nothing on it, with each kind that is counted."""
    return result_of(
        [
            element(1, 1, "section_heading", "Method of the work"),
            element(1, 2, "table", "<table><tr><td>400</td></tr></table>"),
            element(1, 3, "figure", label="image"),
            element(1, 4, "figure", label="chart"),
            element(1, 5, "figure", "OPEN DAILY", label="image"),
            element(2, 1, "formula", "a = b"),
            element(2, 2, "code", "def add(a, b):\n    return a + b"),
            element(2, 3, "paragraph"),
        ],
        pages=3,
    )


# The counts, which are always there.


@pytest.mark.parametrize("dates", [False, True], ids=["dates-off", "dates-on"])
def test_each_piece_says_what_stands_in_it_as_the_pipeline_counts_it(
    dates: bool,
) -> None:
    result = mixed()

    def counted(**named: Any) -> dict[str, object]:
        return count_contents(result, **named).model_dump(exclude_none=True)

    (whole,) = of(result, "document", dates=dates)
    assert counts_of(whole) == counted()

    by_page = of(result, "page", dates=dates)
    assert [counts_of(p) for p in by_page] == [counted(page=n) for n in (1, 2, 3)]

    by_element = of(result, "element", dates=dates)
    assert [counts_of(p) for p in by_element] == [
        *(counted(elements=[one]) for one in result.elements),
        # A page with nothing on it is counted as page mode counts it.
        counted(page=3),
    ]


@pytest.mark.parametrize("mode", MODES)
def test_a_piece_names_the_language_of_its_code_where_it_is_certain(
    mode: Mode,
) -> None:
    program = (
        "def add(a, b):\n    return a + b\n\n"
        'if __name__ == "__main__":\n    print(add(1, 2))'
    )

    (named,) = of(result_of([element(1, 1, "code", program)]), mode)
    (nameless,) = of(result_of([element(1, 1, "code", "x = 1")]), mode)

    assert named.metadata["code_language"] == "Python"
    assert named.metadata["code_languages"] == "Python"
    assert "code_language" not in nameless.metadata
    assert "code_languages" not in nameless.metadata
    assert named.metadata["code_blocks"] == nameless.metadata["code_blocks"] == 1


def test_the_counts_are_the_figures_that_the_page_says_they_are() -> None:
    first, second, third = of(mixed(), "page", dates=False)

    assert (first.metadata["tables"], first.metadata["headings"]) == (1, 1)
    assert (first.metadata["pictures"], first.metadata["charts"]) == (2, 1)
    # A picture and a chart without text; beside them, the empty paragraph is
    # among the elements without text.
    assert first.metadata["pictures_not_read"] == 2
    assert first.metadata["elements_without_text"] == 2
    assert second.metadata["elements_without_text"] == 1
    assert second.metadata["pictures_not_read"] == 0
    assert (second.metadata["formulas"], second.metadata["code_blocks"]) == (1, 1)
    assert third.metadata["page_empty_percent"] == 100
    # A key with no value is absent, never None.
    assert not {"script", "scripts"} & third.metadata.keys()


def test_a_page_s_elements_are_gathered_once_and_not_for_each_of_them(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Gathered anew for each element, a long page would take with the square.
    counted_on: list[Result] = []

    def counted(result: Result, *given: Any, **named: Any) -> Contents:
        counted_on.append(result)
        return count_contents(result, *given, **named)

    monkeypatch.setattr(_pieces, "count_contents", counted)
    result = result_of(
        [
            element(page, n, "paragraph", "Some words.")
            for page in (1, 2)
            for n in range(1, 6)
        ],
        pages=2,
    )

    of(result, "element")

    assert len(counted_on) == 10
    assert len({id(each) for each in counted_on}) == 2


@pytest.mark.parametrize("dates", [False, True], ids=["dates-off", "dates-on"])
def test_the_piece_of_a_page_with_elements_does_not_count_them_again(
    dates: bool,
) -> None:
    result = result_of(
        [element(1, 1, "paragraph", "Signed 2026-03-12.")],
        findings=[finding(1)],
    )

    _, about_the_page = of(result, "element", dates=dates)

    assert about_the_page.metadata["type"] == "page"
    assert about_the_page.metadata["characters"] == 0
    assert about_the_page.metadata["words"] == 0
    assert "page_empty_percent" not in about_the_page.metadata
    if dates:
        assert about_the_page.metadata["dates"] == 0
        assert about_the_page.metadata["document_dates"] == 1


@pytest.mark.parametrize("dates", [False, True], ids=["dates-off", "dates-on"])
@pytest.mark.parametrize("mode", MODES)
def test_the_piece_of_a_document_that_was_not_read_has_no_count(
    mode: Mode, dates: bool
) -> None:
    piece = unread(mode, dates=dates)

    assert piece.metadata == {
        "source": "b.pdf",
        "mode": mode,
        "status": "failed",
        "error": "cannot_open",
        "remarks": "No file.",
    } | (UNKNOWN if dates else {})


@pytest.mark.parametrize("mode", MODES)
def test_no_piece_says_that_nothing_personal_is_there(mode: Mode) -> None:
    for piece in of(invoice(), mode):
        assert not [key for key in piece.metadata if "personal" in key]


def test_no_reading_is_lost_over_its_counts(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    whole = of(invoice())
    monkeypatch.setattr(_pieces, "count_contents", broken)

    found = of(invoice())

    assert [p.id for p in found] == [p.id for p in whole]
    for piece, other in zip(found, whole, strict=True):
        kept = {k: v for k, v in other.metadata.items() if k not in counts_of(other)}
        assert piece.metadata == kept
    [warning] = caplog.records
    assert warning.getMessage() == (
        "'a.pdf': some of its details or counts could not be taken out: RuntimeError"
    )
    assert "SECRET" not in caplog.text


# The dates, where they are asked for.


def test_a_piece_has_its_own_dates_and_those_of_the_document() -> None:
    first, second = of(invoice())

    assert dates_of(first) == {
        "dates": 1,
        "dates_unsure": 0,
        "dates_open": 0,
        "date_first": 20260312,
        "date_last": 20260312,
        "document_dates": 1,
        "document_dates_unsure": 0,
        "document_dates_open": 0,
        "document_date_first": 20260312,
        "document_date_last": 20260312,
    }
    # A key that has no value is absent, never None.
    assert not {"date_first", "date_last"} & second.metadata.keys()
    assert second.metadata["dates"] == 0
    assert second.metadata["document_dates"] == 1
    assert second.metadata["document_date_first"] == 20260312


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("fails", [None, "find_details", "summarise_dates"])
def test_with_dates_every_piece_of_the_loader_has_both_counts_of_dates(
    mode: Mode, fails: str | None, monkeypatch: pytest.MonkeyPatch
) -> None:
    # A filter by date compares both counts, and FAISS raises at a piece without.
    if fails:
        monkeypatch.setattr(_details, fails, broken)

    for piece in (*of(invoice(), mode), unread(mode, dates=True)):
        assert UNKNOWN.keys() <= piece.metadata.keys()


@pytest.mark.parametrize("mode", MODES)
def test_every_mode_has_no_value_that_a_store_drops(mode: Mode) -> None:
    for piece in of(mixed(), mode):
        assert all(
            type(value) in (str, int, float) for value in piece.metadata.values()
        )


def test_an_element_piece_has_the_dates_of_its_element_alone() -> None:
    result = result_of(
        [
            element(1, 1, "paragraph", "2026-03-12"),
            element(1, 2, "paragraph", "2026-05-01"),
        ]
    )

    first, second = of(result, "element")

    assert (first.metadata["date_first"], first.metadata["date_last"]) == (
        20260312,
        20260312,
    )
    assert second.metadata["date_first"] == 20260501
    assert {p.metadata["document_dates"] for p in (first, second)} == {2}


def test_a_heading_can_hold_a_personal_value_and_no_key_of_a_date_or_count() -> None:
    heading = "PAN: ABCPD1234E"
    result = result_of(
        [
            element(1, 1, "section_heading", heading),
            element(1, 2, "paragraph", "Signed 2026-03-12."),
        ]
    )

    _, under_it = of(result, "element")

    assert under_it.metadata["section"] == heading
    ours = (dates_of(under_it) | counts_of(under_it)).values()
    assert not [value for value in ours if "ABCPD" in str(value)]


def test_a_whole_document_s_own_dates_are_the_document_s() -> None:
    (whole,) = of(invoice(), "document")

    assert whole.metadata["dates"] == whole.metadata["document_dates"] == 1
    assert whole.metadata["date_last"] == whole.metadata["document_date_last"]


@pytest.mark.parametrize(
    ("order", "unsure", "first", "last"),
    [
        (None, 1, 20260304, 20260403),
        ("dmy", 0, 20260403, 20260403),
        ("mdy", 0, 20260304, 20260304),
    ],
)
def test_a_date_that_reads_two_ways_widens_the_range_unless_the_order_is_said(
    order: str | None, unsure: int, first: int, last: int
) -> None:
    result = result_of([element(1, 1, "paragraph", "Dated 03/04/2026.")])

    (piece,) = of(result, date_order=order)

    assert piece.metadata["dates"] == 1
    assert piece.metadata["dates_unsure"] == unsure
    assert piece.metadata["document_dates_unsure"] == unsure
    assert (piece.metadata["date_first"], piece.metadata["date_last"]) == (first, last)


@pytest.mark.parametrize("dates", [False, True], ids=["dates-off", "dates-on"])
def test_the_released_keys_are_unchanged_and_come_first_in_their_order(
    dates: bool,
) -> None:
    result = result_of(
        [element(1, 1, "paragraph", failed="processing_failed")],
        checks=[{"id": "lost_column", "state": "done"}],
    )

    (piece,) = of(result, dates=dates)

    keys = list(piece.metadata)
    assert keys[: len(RELEASED)] == RELEASED
    later = set(keys[len(RELEASED) :]) - set(Contents.model_fields)
    assert all("date" in key for key in later)
    assert bool(later) == dates
    assert "characters" in keys[len(RELEASED) :]


@pytest.mark.parametrize("dates", [False, True], ids=["dates-off", "dates-on"])
@pytest.mark.parametrize("mode", MODES)
def test_the_same_reading_gives_the_same_metadata_byte_for_byte(
    mode: Mode, dates: bool
) -> None:
    def written(found: Sequence[Document]) -> str:
        return repr([list(piece.metadata.items()) for piece in found])

    assert written(of(mixed(), mode, dates=dates)) == written(
        of(mixed(), mode, dates=dates)
    )


@pytest.mark.parametrize("function", ["find_details", "summarise_dates"])
def test_no_reading_is_lost_over_its_details(
    function: str,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    whole = of(invoice())
    monkeypatch.setattr(_details, function, broken)

    found = of(invoice())

    assert [p.page_content for p in found] == [p.page_content for p in whole]
    assert [p.id for p in found] == [p.id for p in whole]
    for piece, other in zip(found, whole, strict=True):
        kept = {k: v for k, v in other.metadata.items() if k not in dates_of(other)}
        assert piece.metadata == kept | UNKNOWN
    # Once for the document, with the type of the fault and none of its words.
    [warning] = caplog.records
    assert warning.levelno == logging.WARNING
    assert warning.getMessage() == (
        "'a.pdf': some of its details or counts could not be taken out: RuntimeError"
    )
    assert "SECRET" not in caplog.text


# Without the switch, no date of the document is in the metadata.

# What a made document states of births: one with a label, which the rules know
# for personal, and two that nothing marks as births, one of them in a heading.
BIRTHS = ("1990-05-12", "1991-06-13", "1992-07-14")


def unheard(source: str, sha: str, details: Details) -> None:
    pass


def born() -> Result:
    labelled, unmarked, in_a_heading = BIRTHS
    return result_of(
        [
            element(1, 1, "section_heading", f"Family of Asha, {in_a_heading}"),
            element(1, 2, "paragraph", f"Date of birth: {labelled}"),
            element(1, 3, "paragraph", f"Asha Sen {unmarked}"),
        ]
    )


@pytest.fixture
def reads(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> list[str]:
    """A document with births, and one that is missing, read by a reader that
    needs no engine."""
    result = born()

    async def answer(self: _ways.Here, *given: object) -> Result:
        return result

    async def ready(self: _ways.Here) -> None:
        return None

    monkeypatch.setattr(_ways.Here, "read", answer)
    monkeypatch.setattr(_ways.Here, "prepare", ready)
    return [pdf(tmp_path, "a.pdf"), str(tmp_path / "missing.pdf")]


def loaded(loader: AvikalaLoader, *, awaited: bool) -> list[Document]:
    return asyncio.run(loader.aload()) if awaited else loader.load()


def births_in(piece: Document) -> list[str]:
    """The keys of ``piece``, besides those of the file itself, whose value holds
    a birth date of the made document, as text or as a number."""
    written = [*BIRTHS, *(birth.replace("-", "") for birth in BIRTHS)]
    return [
        key
        for key, value in piece.metadata.items()
        if key not in ("source", "document_sha256")
        and any(birth in str(value) for birth in written)
    ]


@pytest.mark.parametrize("awaited", [False, True], ids=["load", "aload"])
@pytest.mark.parametrize("listed", [False, True], ids=["alone", "with-on-details"])
@pytest.mark.parametrize("mode", MODES)
def test_by_default_no_date_of_a_document_is_in_any_key_of_any_piece(
    mode: Mode, listed: bool, awaited: bool, reads: list[str]
) -> None:
    on_details = unheard if listed else None
    loader = AvikalaLoader(reads, mode=mode, on_error="mark", on_details=on_details)

    found = loaded(loader, awaited=awaited)

    assert [p.metadata["status"] for p in found][-1] == "failed"
    for piece in found:
        assert not dates_of(piece)
        # A heading is given as it was read.
        assert set(births_in(piece)) <= {"section"}
    in_headings = [p for p in found if "section" in births_in(p)]
    assert bool(in_headings) == (mode == "element")


def test_by_default_a_document_whose_details_are_lost_has_no_date_key(
    reads: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(_details, "find_details", broken)

    found = AvikalaLoader(reads, on_error="mark", on_details=print).load()

    assert len(found) == 2
    assert not [key for piece in found for key in dates_of(piece)]


def test_with_dates_a_birth_date_that_nothing_marks_stands_in_the_range(
    reads: list[str],
) -> None:
    first, unread_one = AvikalaLoader(reads, on_error="mark", dates=True).load()

    # The labelled one is left out, and so the range is open.
    assert first.metadata["document_date_first"] == 19910613
    assert first.metadata["document_date_last"] == 19920714
    assert first.metadata["document_dates_open"] == 1
    assert dates_of(unread_one) == UNKNOWN


def counting(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """The names of the searching functions, as the loader calls them."""
    called: list[str] = []

    def counted(name: str, function: Callable[..., Any]) -> Callable[..., Any]:
        def call(*given: Any, **named: Any) -> Any:
            called.append(name)
            return function(*given, **named)

        return call

    for function in (find_details, summarise_dates):
        name = function.__name__
        monkeypatch.setattr(_details, name, counted(name, function))
    return called


@pytest.mark.parametrize(
    ("named", "searches", "summaries"),
    [
        ({}, 0, False),
        ({"on_details": unheard}, 1, False),
        ({"on_details": unheard, "personal": ("email",)}, 1, False),
        ({"dates": True}, 1, True),
        ({"dates": True, "on_details": unheard}, 1, True),
    ],
    ids=["defaults", "list", "list with personal", "dates", "dates and list"],
)
def test_a_document_is_searched_only_where_the_search_is_asked_for(
    named: dict[str, Any],
    searches: int,
    summaries: bool,
    reads: list[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    called = counting(monkeypatch)

    AvikalaLoader(reads, mode="element", on_error="mark", **named).load()

    assert called.count("find_details") == searches
    assert bool(called.count("summarise_dates")) == summaries


# The loader.


@pytest.mark.parametrize(
    ("named", "error", "says"),
    [
        ({"date_order": "ymd"}, ValueError, "date_order"),
        ({"date_order": "DMY"}, ValueError, "date_order"),
        ({"personal": "email"}, ValueError, "personal"),
        ({"personal": ("emails",)}, ValueError, "personal"),
        ({"personal": ("all",)}, ValueError, "personal"),
        ({"personal": ("email", "secret@namuna.example")}, ValueError, "personal"),
        ({"on_details": 7}, TypeError, "on_details"),
        ({"dates": "no"}, ValueError, "dates is True or False"),
        ({"dates": 1}, ValueError, "dates is True or False"),
        ({"dates": None}, ValueError, "dates is True or False"),
    ],
)
def test_a_wrong_setting_for_the_details_is_refused_at_once(
    named: dict[str, Any], error: type[Exception], says: str
) -> None:
    named = {"on_details": print} | named

    with pytest.raises(error, match=says) as raised:
        AvikalaLoader("a.pdf", **named)

    assert "secret@namuna" not in str(raised.value)


@pytest.mark.parametrize("order", ["dmy", "mdy"])
def test_a_date_order_that_nothing_would_use_is_refused(order: str) -> None:
    with pytest.raises(ValueError, match="date_order is for dates=True or on_details"):
        AvikalaLoader("a.pdf", date_order=order)  # pyright: ignore[reportArgumentType]


def test_the_order_of_dates_reaches_the_list_without_the_switch(
    two: list[str],
) -> None:
    told: Told = []

    found = AvikalaLoader(two, on_details=teller(told), date_order="dmy").load()

    assert not dates_of(found[0])
    assert [d.value for d in told[0][2].details if d.kind == "date"] == ["2026-04-03"]


def test_personal_without_on_details_is_refused() -> None:
    with pytest.raises(ValueError, match="personal is for on_details"):
        AvikalaLoader("a.pdf", personal=("email",))


async def told_later(source: str, sha: str, details: Details) -> None:
    pass


class ToldLater:
    async def __call__(self, source: str, sha: str, details: Details) -> None:
        pass


def told_in_turn(source: str, sha: str, details: Details) -> Generator[None]:
    yield


async def told_later_in_turn(
    source: str, sha: str, details: Details
) -> AsyncGenerator[None]:
    yield


class ToldInTurn:
    def __call__(self, source: str, sha: str, details: Details) -> Generator[None]:
        yield


@pytest.mark.parametrize(
    "function",
    [
        told_later,
        partial(told_later),
        ToldLater(),
        told_in_turn,
        partial(told_in_turn),
        ToldInTurn(),
        told_later_in_turn,
    ],
    ids=[
        "coroutine",
        "partial coroutine",
        "coroutine object",
        "generator",
        "partial generator",
        "generator object",
        "async generator",
    ],
)
def test_on_details_is_no_function_that_a_call_does_not_run(function: Any) -> None:
    with pytest.raises(TypeError, match="coroutine or generator function"):
        AvikalaLoader("a.pdf", on_details=function)


@pytest.fixture
def two(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> list[str]:
    """Two documents, which a reader that needs no engine reads: each states a
    date, and three personal values, an e-mail address, a PAN and a birth date."""
    result = result_of(
        [
            element(1, 1, "paragraph", "Sent 03/04/2026 by accounts@namuna.example"),
            element(1, 2, "paragraph", "PAN: ABCPD1234E"),
            element(1, 3, "paragraph", "Date of birth: 1990-05-12"),
        ]
    )

    async def answer(self: _ways.Here, *given: object) -> Result:
        return result

    async def ready(self: _ways.Here) -> None:
        return None

    monkeypatch.setattr(_ways.Here, "read", answer)
    monkeypatch.setattr(_ways.Here, "prepare", ready)
    return [pdf(tmp_path, "a.pdf"), pdf(tmp_path, "b.pdf")]


Told = list[tuple[str, str, Details]]


def teller(told: Told) -> Callable[[str, str, Details], None]:
    return lambda source, sha, details: told.append((source, sha, details))


def kinds(details: Details) -> list[str]:
    return [detail.kind for detail in details.details]


def test_on_details_gets_each_document_s_list_before_its_first_piece(
    two: list[str],
) -> None:
    told: Told = []
    seen: list[tuple[str, int]] = []

    for piece in AvikalaLoader(two, on_details=teller(told)).lazy_load():
        seen.append((piece.metadata["source"], len(told)))

    assert seen == [(two[0], 1), (two[1], 2)]
    assert [(source, sha) for source, sha, _ in told] == [
        (path, hashlib.sha256(Path(path).read_bytes()).hexdigest()) for path in two
    ]
    [(_, _, details), _] = told
    assert "date" in kinds(details)
    assert not {"email", "pan", "birth_date"} & set(kinds(details))
    assert left_out(details) == {"email": 1, "pan": 1, "birth_date": 1}


def left_out(details: Details) -> dict[str, int]:
    return {left.kind: left.count for left in details.left_out}


def test_on_details_gets_the_personal_kinds_that_are_named_and_no_other(
    two: list[str],
) -> None:
    told: Told = []

    AvikalaLoader(two[0], on_details=teller(told), personal=("email",)).load()

    [(_, _, details)] = told
    assert "email" in kinds(details)
    assert not {"pan", "birth_date"} & set(kinds(details))
    assert left_out(details) == {"pan": 1, "birth_date": 1}
    assert "ABCPD1234E" not in repr(details)
    assert "1990" not in repr(details)


def test_personal_changes_the_list_and_never_a_piece(two: list[str]) -> None:
    told: Told = []

    plain = AvikalaLoader(two, dates=True).load()
    asked = AvikalaLoader(
        two, dates=True, on_details=teller(told), personal=["email"]
    ).load()

    assert [p.metadata for p in asked] == [p.metadata for p in plain]
    assert "email" in kinds(told[0][2])
    assert "email" not in left_out(told[0][2])


def test_the_order_of_dates_reaches_the_pieces_and_the_list(two: list[str]) -> None:
    told: Told = []

    found = AvikalaLoader(
        two, dates=True, on_details=teller(told), date_order="dmy", personal={"email"}
    ).load()

    assert found[0].metadata["date_first"] == 20260403
    assert [d.value for d in told[0][2].details if d.kind == "date"] == ["2026-04-03"]


def test_a_loader_with_these_settings_is_pickled_and_loads_again(
    two: list[str],
) -> None:
    loader = AvikalaLoader(
        two, dates=True, on_details=print, date_order="mdy", personal=("pan",)
    )

    again = pickle.loads(pickle.dumps(loader))  # noqa: S301 - ours

    assert again.load() == loader.load()


def test_on_details_runs_in_the_thread_that_runs_the_load(two: list[str]) -> None:
    threads: list[threading.Thread] = []

    def told(*given: object) -> None:
        threads.append(threading.current_thread())

    AvikalaLoader(two, on_details=told).load()

    assert threads == [threading.current_thread()] * 2


def test_under_aload_on_details_runs_in_the_event_loop_s_thread(
    two: list[str],
) -> None:
    where: list[tuple[asyncio.AbstractEventLoop, threading.Thread]] = []

    def told(*given: object) -> None:
        where.append((asyncio.get_running_loop(), threading.current_thread()))

    async def load() -> asyncio.AbstractEventLoop:
        await AvikalaLoader(two, on_details=told).aload()
        return asyncio.get_running_loop()

    loop = asyncio.run(load())

    assert where == [(loop, threading.current_thread())] * 2


def test_on_details_is_not_called_for_a_document_that_was_not_read(
    two: list[str], tmp_path: Path
) -> None:
    told: Told = []

    found = AvikalaLoader(
        [two[0], str(tmp_path / "missing.pdf")],
        on_error="mark",
        on_details=teller(told),
    ).load()

    assert [source for source, _, _ in told] == [two[0]]
    assert [p.metadata["status"] for p in found] == ["succeeded", "failed"]


def test_on_details_is_not_called_where_the_details_cannot_be_taken_out(
    two: list[str], monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    told: Told = []
    monkeypatch.setattr(_details, "find_details", broken)

    found = AvikalaLoader(two[0], on_details=teller(told), personal=("email",)).load()

    assert (len(found), told) == (1, [])
    assert [r.getMessage() for r in caplog.records] == [
        f"{two[0]!r}: some of its details or counts could not be taken out: "
        "RuntimeError"
    ]


def test_a_list_with_personal_values_that_cannot_be_made_loses_no_piece(
    two: list[str], monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    told: Told = []
    plain = AvikalaLoader(two[0]).load()

    def only_without(result: Result, **named: Any) -> Details:
        return broken() if named.get("personal") else find_details(result, **named)

    monkeypatch.setattr(_details, "find_details", only_without)

    found = AvikalaLoader(two[0], on_details=teller(told), personal=("email",)).load()

    assert (found, told) == (plain, [])
    assert [r.getMessage() for r in caplog.records] == [
        f"{two[0]!r}: some of its details or counts could not be taken out: "
        "RuntimeError"
    ]


@pytest.mark.parametrize("on_error", ["mark", "raise"])
@pytest.mark.parametrize("awaited", [False, True], ids=["load", "aload"])
def test_what_on_details_raises_ends_the_load_as_it_is(
    on_error: Literal["mark", "raise"],
    awaited: bool,
    two: list[str],
    caplog: pytest.LogCaptureFixture,
) -> None:
    theirs = RuntimeError("the table is full")
    called: list[str] = []
    given: list[Document] = []

    def told(source: str, sha: str, details: Details) -> None:
        called.append(source)
        raise theirs

    loader = AvikalaLoader(two, on_error=on_error, on_details=told)

    async def awaiting() -> None:
        async for piece in loader.alazy_load():
            given.append(piece)

    def load() -> None:
        if awaited:
            asyncio.run(awaiting())
        else:
            given.extend(loader.lazy_load())

    with pytest.raises(RuntimeError) as raised:
        load()

    assert raised.value is theirs
    assert (called, given) == ([two[0]], [])
    assert not [r for r in caplog.records if "was not read" in r.getMessage()]


@pytest.mark.parametrize(
    ("stop", "awaited"),
    [(StopIteration, False), (StopIteration, True), (StopAsyncIteration, True)],
    ids=["load", "aload", "aload-async"],
)
def test_a_stop_that_on_details_raises_arrives_as_the_cause_of_a_runtime_error(
    stop: type[Exception], awaited: bool, two: list[str]
) -> None:
    # Python makes it one in a generator: the page says so.
    theirs = stop()

    def told(*given: object) -> None:
        raise theirs

    loader = AvikalaLoader(two, on_details=told)

    def load() -> None:
        if awaited:
            asyncio.run(loader.aload())
        else:
            loader.load()

    with pytest.raises(RuntimeError) as raised:
        load()

    assert raised.value.__cause__ is theirs


@pytest.mark.parametrize("awaited", [False, True], ids=["load", "aload"])
def test_what_on_details_raises_ends_the_engine(
    awaited: bool, engines: Engines, tmp_path: Path
) -> None:
    def told(*given: object) -> None:
        raise KeyError("theirs")

    loader = AvikalaLoader(
        [pdf(tmp_path, "a.pdf"), pdf(tmp_path, "b.pdf")], on_details=told
    )

    with pytest.raises(KeyError, match="theirs"):
        asyncio.run(loader.aload()) if awaited else loader.load()

    assert len(engines.started) == 1
    eventually(lambda: not engines.running_now())


def test_on_details_gets_a_server_s_documents_too(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    result = result_of([element(1, 1, "paragraph", "2026-03-12")])

    async def answer(self: _ways.Through, *given: object) -> Result:
        return result

    async def ready(self: _ways.Through) -> None:
        return None

    monkeypatch.setattr(_ways.Through, "read", answer)
    monkeypatch.setattr(_ways.Through, "prepare", ready)
    told: Told = []

    AvikalaLoader(
        pdf(tmp_path, "a.pdf"),
        server="http://127.0.0.1:9",
        auth="none",
        on_details=teller(told),
    ).load()

    assert len(told) == 1
