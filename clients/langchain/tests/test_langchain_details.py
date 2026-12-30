"""The details of a document (#374): the flat keys of each piece's metadata, what
``on_details`` gets, and the loader's arguments for them (C408, C446).

What the rules take out of a text is the pipeline's own, and has its own tests:
here the dates are plain ones, ``2026-03-12`` and ``03/04/2026``."""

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

from avikala.pipeline.details import Details, find_details
from avikala.result import Result
from langchain_avikala import AvikalaLoader, _details, _ways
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

# On every piece of a document that was read.
ON_EVERY_PIECE = (
    "dates",
    "dates_unsure",
    "dates_open",
    "tables",
    "pictures",
    "charts",
    "characters",
    "personal_left_out",
    "document_dates",
    "document_dates_unsure",
    "document_dates_open",
)
# Where there is one.
WHERE_THERE_IS_ONE = (
    "date_first",
    "date_last",
    "script",
    "scripts",
    "document_date_first",
    "document_date_last",
)


def of(result: Result, mode: Mode = "page", **named: Any) -> list[Document]:
    stated = Stated(result, source="a.pdf", **named)
    return pieces(result, source="a.pdf", sha="0" * 64, mode=mode, stated=stated)


def details_of(piece: Document) -> dict[str, object]:
    """The keys of ``piece`` that this file is about."""
    keys = ON_EVERY_PIECE + WHERE_THERE_IS_ONE
    return {key: piece.metadata[key] for key in keys if key in piece.metadata}


def invoice() -> Result:
    """A date on the first page, and none on the second."""
    return result_of(
        [
            element(1, 1, "paragraph", "Invoice of 2026-03-12 for the work done."),
            element(2, 1, "paragraph", "Payment terms: within a month of receipt."),
        ],
        pages=2,
    )


def test_a_piece_has_its_own_dates_and_those_of_the_document() -> None:
    first, second = of(invoice())

    assert details_of(first) == {
        "dates": 1,
        "dates_unsure": 0,
        "dates_open": 0,
        "date_first": 20260312,
        "date_last": 20260312,
        "script": "Latin",
        "scripts": "Latin",
        "tables": 0,
        "pictures": 0,
        "charts": 0,
        "characters": 40,
        "personal_left_out": 0,
        "document_dates": 1,
        "document_dates_unsure": 0,
        "document_dates_open": 0,
        "document_date_first": 20260312,
        "document_date_last": 20260312,
    }
    # A key that has no value is absent, never None.
    assert set(ON_EVERY_PIECE) <= second.metadata.keys()
    assert not {"date_first", "date_last"} & second.metadata.keys()
    assert second.metadata["dates"] == 0
    assert second.metadata["document_dates"] == 1
    assert second.metadata["document_date_first"] == 20260312


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("fails", [None, "find_details", "summarise_details"])
def test_every_piece_of_the_loader_has_both_counts_of_dates(
    mode: Mode, fails: str | None, monkeypatch: pytest.MonkeyPatch
) -> None:
    # A filter by date compares both counts, and FAISS raises at a piece without.
    if fails:
        monkeypatch.setattr(_details, fails, broken)
    unread = not_read(
        source="b.pdf", sha=None, mode=mode, code="cannot_open", reason="No file."
    )

    for piece in (*of(invoice(), mode), unread):
        assert UNKNOWN.keys() <= piece.metadata.keys()


@pytest.mark.parametrize("mode", MODES)
def test_every_mode_has_the_keys_and_no_value_that_a_store_drops(mode: Mode) -> None:
    for piece in of(invoice(), mode):
        assert set(ON_EVERY_PIECE) <= piece.metadata.keys()
        assert all(
            type(value) in (str, int, float) for value in piece.metadata.values()
        )


def test_an_element_piece_has_the_details_of_its_element_alone() -> None:
    result = result_of(
        [
            element(1, 1, "paragraph", "2026-03-12"),
            element(1, 2, "paragraph", "2026-05-01"),
            element(1, 3, "table", "<table><tr><td>400</td></tr></table>"),
        ]
    )

    first, second, third = of(result, "element")

    assert (first.metadata["date_first"], first.metadata["date_last"]) == (
        20260312,
        20260312,
    )
    assert second.metadata["date_first"] == 20260501
    assert [p.metadata["tables"] for p in (first, second, third)] == [0, 0, 1]
    assert {p.metadata["document_dates"] for p in (first, second, third)} == {2}
    # Too few letters for a script.
    assert not {"script", "scripts"} & first.metadata.keys()


def test_the_piece_of_a_page_itself_counts_nothing_of_its_elements() -> None:
    result = result_of(
        [element(1, 1, "paragraph", "2026-03-12")],
        pages=2,
    )

    empty_page = of(result, "element")[-1]

    assert empty_page.metadata["type"] == "page"
    assert empty_page.metadata["dates"] == 0
    assert empty_page.metadata["characters"] == 0
    assert empty_page.metadata["document_dates"] == 1


def test_the_piece_of_a_page_with_elements_does_not_count_them_again() -> None:
    result = result_of(
        [element(1, 1, "paragraph", "Signed 2026-03-12.")],
        findings=[finding(1)],
    )

    _, about_the_page = of(result, "element")

    assert about_the_page.metadata["type"] == "page"
    assert about_the_page.metadata["dates"] == 0
    assert about_the_page.metadata["characters"] == 0
    assert about_the_page.metadata["document_dates"] == 1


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
    assert not [v for v in details_of(under_it).values() if "ABCPD" in str(v)]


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


def test_pictures_and_charts_are_counted_apart_with_or_without_text() -> None:
    result = result_of(
        [
            element(1, 1, "figure", label="image"),
            element(1, 2, "figure", label="chart"),
            element(1, 3, "figure", "OPEN DAILY", label="image"),
        ]
    )

    (piece,) = of(result)

    assert (piece.metadata["pictures"], piece.metadata["charts"]) == (2, 1)
    assert piece.metadata["elements_without_text"] == 2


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


def test_the_released_keys_are_unchanged_and_come_first_in_their_order() -> None:
    result = result_of(
        [element(1, 1, "paragraph", failed="processing_failed")],
        checks=[{"id": "lost_column", "state": "done"}],
    )

    (piece,) = of(result)

    keys = list(piece.metadata)
    assert keys[: len(RELEASED)] == RELEASED
    assert set(keys[len(RELEASED) :]) <= set(ON_EVERY_PIECE + WHERE_THERE_IS_ONE)


@pytest.mark.parametrize("mode", MODES)
def test_the_same_reading_gives_the_same_metadata_byte_for_byte(mode: Mode) -> None:
    def written(found: Sequence[Document]) -> str:
        return repr([list(piece.metadata.items()) for piece in found])

    assert written(of(invoice(), mode)) == written(of(invoice(), mode))


@pytest.mark.parametrize("mode", MODES)
def test_the_piece_of_a_document_that_was_not_read_stays_in_a_filter_s_sight(
    mode: Mode,
) -> None:
    piece = not_read(
        source="a.pdf", sha=None, mode=mode, code="cannot_open", reason="No file."
    )

    assert piece.metadata == {
        "source": "a.pdf",
        "mode": mode,
        "status": "failed",
        "error": "cannot_open",
        "remarks": "No file.",
        "dates": 0,
        "dates_open": 1,
        "document_dates": 0,
        "document_dates_open": 1,
    }


# What a piece says of dates where none could be looked for.
UNKNOWN = {"dates": 0, "dates_open": 1, "document_dates": 0, "document_dates_open": 1}


def broken(*given: object, **named: object) -> Never:
    raise RuntimeError("SECRET: a line of the document")


@pytest.mark.parametrize("function", ["find_details", "summarise_details"])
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
        released = {k: v for k, v in other.metadata.items() if k in RELEASED}
        assert piece.metadata == released | UNKNOWN
    # Once for the document, with the type of the fault and none of its words.
    [warning] = caplog.records
    assert warning.levelno == logging.WARNING
    assert warning.getMessage() == (
        "'a.pdf': its details could not be taken out: RuntimeError"
    )
    assert "SECRET" not in caplog.text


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
    ],
)
def test_a_wrong_setting_for_the_details_is_refused_at_once(
    named: dict[str, Any], error: type[Exception], says: str
) -> None:
    named = {"on_details": print} | named

    with pytest.raises(error, match=says) as raised:
        AvikalaLoader("a.pdf", **named)

    assert "secret@namuna" not in str(raised.value)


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

    plain = AvikalaLoader(two).load()
    asked = AvikalaLoader(two, on_details=teller(told), personal=["email"]).load()

    assert [p.metadata for p in asked] == [p.metadata for p in plain]
    assert plain[0].metadata["personal_left_out"] == 3
    assert "email" in kinds(told[0][2])
    assert "email" not in left_out(told[0][2])


def test_the_order_of_dates_reaches_the_pieces_and_the_list(two: list[str]) -> None:
    told: Told = []

    found = AvikalaLoader(
        two, on_details=teller(told), date_order="dmy", personal={"email"}
    ).load()

    assert found[0].metadata["date_first"] == 20260403
    assert [d.value for d in told[0][2].details if d.kind == "date"] == ["2026-04-03"]


def test_a_loader_with_these_settings_is_pickled_and_loads_again(
    two: list[str],
) -> None:
    loader = AvikalaLoader(two, on_details=print, date_order="mdy", personal=("pan",))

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
        f"{two[0]!r}: its details could not be taken out: RuntimeError"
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
        f"{two[0]!r}: its details could not be taken out: RuntimeError"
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
