"""The process that reads a document (C305): what it tells, and why it says it
cannot read one. The engine is the tests' stand-in, and the layout model is the
real one."""

import asyncio
import hashlib
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest
from pydantic import SecretStr

pytest.importorskip("termios", reason="processes are started and ended by POSIX means")

from avikala.result import ElementStatus
from avikala_app import reading
from avikala_app.engine import EngineAddress, read_settings
from avikala_app.processes import TellingProcess
from document_support import TEXT_PAGE, text_pages
from engine_support import standin_engine
from standin_engine import MODEL
from webapp_support import nothing_listens


def _read(
    folder: Path,
    document: bytes,
    url: str,
    *,
    flags: dict[str, str] | None = None,
    named: bool = True,
    headers: dict[str, str] | None = None,
    sha256: str | None = None,
) -> list[reading.Told]:
    """What a reading of ``document`` tells, with the engine at ``url``."""
    path = folder / "document"
    path.write_bytes(document)
    address = EngineAddress(
        url,
        named=named,
        headers={name: SecretStr(value) for name, value in (headers or {}).items()},
    )
    settings = read_settings(address, {}, {"--concurrency": "1", **(flags or {})})
    request = reading.asked(
        path,
        sha256 or hashlib.sha256(document).hexdigest(),
        settings.config,
        wait_ready=settings.wait_ready,
        named=named,
        local=address.on_this_computer,
    )

    async def run() -> list[reading.Told]:
        told: list[reading.Told] = []
        async with TellingProcess(reading.COMMAND, silence=60) as process:
            await process.start(request)
            while (frame := await process.next(120)) is not None:
                told.append(reading.TOLD.validate_json(frame))
        return told

    return asyncio.run(run())


def _kinds(told: Sequence[reading.Told]) -> list[str]:
    return [one.kind for one in told]


def _failed(told: Sequence[reading.Told]) -> reading.Failed:
    assert isinstance(told[-1], reading.Failed), _kinds(told)
    return told[-1]


@pytest.mark.usefixtures("layout_weights")
def test_it_tells_the_parse_as_it_goes_and_then_the_result(tmp_path: Path) -> None:
    with standin_engine() as engine:
        told = _read(tmp_path, text_pages(2), engine.url)

    account = reading.Account(
        [page for one in told if one.kind == "opened" for page in one.pages]
    )
    # Every frame is one a parse tells, in the order it tells them.
    for one in told:
        account.apply(one)
    assert _kinds(told)[0] == "opened"
    end = told[-1]
    assert isinstance(end, reading.Finished)
    assert end.result is not None
    assert [page.number for page in end.result.pages] == [1, 2]
    assert account.done == {1, 2}
    read = {one.id: one for page in account.read.values() for one in page.values()}
    assert {
        element.id: (element.status, element.text) for element in end.result.elements
    } == {id_: (one.status, one.text) for id_, one in read.items()}
    # The stand-in cuts off the first text it is asked for.
    assert account.failed == 1
    assert end.report.retries == 0


def test_a_single_stage_reading_is_told_to_its_result(tmp_path: Path) -> None:
    """A page read whole, with no layout model: its report names none."""
    with standin_engine() as engine:
        told = _read(
            tmp_path,
            TEXT_PAGE.read_bytes(),
            engine.url,
            flags={"--shape": "single-stage"},
        )

    end = told[-1]
    assert isinstance(end, reading.Finished), end
    assert end.result is None  # Its one part is the one that is cut off.
    assert end.report.layout_model_revision is None
    assert _kinds(told) == ["opened", "laid_out", "element", "page", "finished"]


@pytest.mark.usefixtures("layout_weights")
def test_the_engine_is_sent_its_headers_and_the_profile_s_model(
    tmp_path: Path,
) -> None:
    with standin_engine() as engine:
        _read(tmp_path, TEXT_PAGE.read_bytes(), engine.url, headers={"Key": "s3cret"})
        completions = engine.completions()

    assert completions
    assert {one["headers"]["key"] for one in completions} == {"s3cret"}
    assert {one["model"] for one in completions} == {MODEL}


@pytest.mark.usefixtures("layout_weights")
@pytest.mark.parametrize(
    ("named", "why"),
    [(False, "no_engine"), (True, "engine_not_answering")],
    ids=["none running", "the one named"],
)
def test_no_engine_is_said_before_anything_is_read(
    tmp_path: Path, named: bool, why: str
) -> None:
    told = _read(tmp_path, TEXT_PAGE.read_bytes(), nothing_listens(), named=named)

    assert _kinds(told) == ["failed"]
    assert _failed(told).why == why


@pytest.mark.usefixtures("layout_weights")
def test_an_engine_that_serves_another_model_is_said(tmp_path: Path) -> None:
    with standin_engine("--served", "another/model") as engine:
        told = _read(tmp_path, TEXT_PAGE.read_bytes(), engine.url)
        completions = engine.completions()

    assert _failed(told).why == "engine_wrong_model"
    assert _failed(told).detail == "another/model"
    assert completions == []


@pytest.mark.parametrize("named", [False, True])
@pytest.mark.usefixtures("layout_weights")
def test_an_engine_that_lists_no_model_reads_only_if_it_was_named(
    named: bool, tmp_path: Path
) -> None:
    with standin_engine("--lists-no-model") as engine:
        told = _read(tmp_path, TEXT_PAGE.read_bytes(), engine.url, named=named)
        sent = engine.completions()

    if named:
        assert isinstance(told[-1], reading.Finished)
        assert sent
    else:
        assert _failed(told).why == "engine_wrong_model"
        assert sent == []


def test_missing_weights_of_the_layout_model_are_said(tmp_path: Path) -> None:
    with standin_engine() as engine:
        told = _read(
            tmp_path,
            TEXT_PAGE.read_bytes(),
            engine.url,
            flags={"--models-dir": str(tmp_path / "no-models")},
        )
        completions = engine.completions()

    assert _failed(told).why == "layout_model_missing"
    assert completions == []


@pytest.mark.usefixtures("layout_weights")
@pytest.mark.parametrize("answers", [2, 7], ids=["early", "late"])
def test_an_engine_that_stops_part_way_ends_the_reading(
    tmp_path: Path, answers: int
) -> None:
    with standin_engine("--die-after", str(answers)) as engine:
        told = _read(tmp_path, text_pages(3), engine.url)

    assert _failed(told).why == "engine_stopped"
    # What was read before is told.
    read = [one for one in told if isinstance(one, reading.ElementRead)]
    assert any(one.element.status is ElementStatus.SUCCEEDED for one in read)
    # What was on its way as the engine stopped did not fail of its own, and is
    # not told as if it had. (The stand-in cuts one answer off before that.)
    failures = [
        one.element.error.message
        for one in read
        if one.element.status is ElementStatus.FAILED and one.element.error
    ]
    assert len(failures) <= 1
    assert all("token limit" in why or "length" in why for why in failures), failures


def test_a_document_that_is_not_the_one_taken_in_is_not_read(tmp_path: Path) -> None:
    told = _read(tmp_path, TEXT_PAGE.read_bytes(), nothing_listens(), sha256="0" * 64)

    assert _failed(told).why == "fault"


# --- The order in which a reading is told ---

_PAGES = [{"number": 1, "width": 595, "height": 842, "unit": "point"}]


def _told(**fields: Any) -> reading.Told:
    return reading.TOLD.validate_python(fields, strict=False)


_OPENED = _told(kind="opened", pages=_PAGES)
_FOUND = {"id": "p1-1", "type": "paragraph", "box": [0.1, 0.1, 0.9, 0.2]}
_LAID = _told(kind="laid_out", page=1, elements=[_FOUND])
_ELEMENT = {
    "id": "p1-1",
    "type": "paragraph",
    "page": 1,
    "bounding_box": [0.1, 0.1, 0.9, 0.2],
    "reading_order": 0,
    "status": "succeeded",
    "text": "read",
}
_READ = _told(kind="element", element=_ELEMENT)
_DONE = _told(kind="page", page=1)


def _account(*told: reading.Told) -> reading.Account:
    account = reading.Account(reading.Opened.model_validate({"pages": _PAGES}).pages)
    for one in told:
        account.apply(one)
    return account


def test_an_account_keeps_what_was_told() -> None:
    account = _account(_OPENED, _LAID)
    assert account.outstanding
    assert account.failed == 0

    account.apply(_READ)
    account.apply(_DONE)

    assert not account.outstanding
    assert account.done == {1}


@pytest.mark.parametrize(
    "told",
    [
        [_LAID],
        [_OPENED, _OPENED],
        [_told(kind="opened", pages=_PAGES * 2)],
        [_told(kind="opened", pages=[_PAGES[0] | {"width": 842}])],
        [_OPENED, _READ],
        [_OPENED, _LAID, _LAID],
        [_OPENED, _told(kind="laid_out", page=2, elements=[_FOUND])],
        [_OPENED, _told(kind="laid_out", page=1, elements=[_FOUND, _FOUND])],
        [_OPENED, _LAID, _READ, _READ],
        [_OPENED, _LAID, _told(kind="element", element=_ELEMENT | {"id": "p1-2"})],
        [_OPENED, _LAID, _DONE],
        [_OPENED, _LAID, _READ, _DONE, _DONE],
        [_OPENED, _told(kind="failed", why="fault"), _LAID],
    ],
    ids=[
        "before it was opened",
        "opened twice",
        "more pages",
        "another size",
        "an element of no page",
        "a page laid out twice",
        "a page that is not there",
        "two elements with one ID",
        "an element twice",
        "an element that was not found",
        "a page done too soon",
        "a page done twice",
        "more after the end",
    ],
)
def test_what_a_parse_would_not_tell_is_refused(told: list[reading.Told]) -> None:
    with pytest.raises(reading.OutOfOrderError):
        _account(*told)


@pytest.mark.parametrize(
    "frame",
    [
        b"{}",
        b'{"kind": "opened"}',
        b'{"kind": "surprise"}',
        b'{"kind": "page", "page": 1, "more": 2}',
        b"[1]",
        b"not json",
    ],
)
def test_what_is_not_a_frame_is_refused(frame: bytes) -> None:
    with pytest.raises(ValueError, match="validation error"):
        reading.TOLD.validate_json(frame)
