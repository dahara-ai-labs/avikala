"""That the reader was not sure of what it wrote (core, #311), as the app says it:
its marks, what a named language takes from them, the headline where much is
unsure, and a reading made before the app could tell. The results are made here."""

import io
import zipfile
from pathlib import Path
from typing import Any

import pytest

from avikala.local import engine as local_engine
from avikala.pipeline import figure_lines
from avikala_app import findings
from document_support import scripted
from findings_support import looked_at, put
from library_support import answered, document, listed, page, read
from library_support import taken as given
from test_app_language import (
    BENGALI,
    ENGLISH,
    HINDI,
    app,
    checks,
    choose,
    downloaded,
    give,
)

_PART = "The reader was not sure of this part. Compare it with the page."
_PAGE = (
    "The reader was not sure of much of this page. Compare what was read with the page."
)
_DONE = {"id": "unsure_reading", "state": "done"}


def unsure(
    element: str | None = None, page_number: int | None = 1, rule: str = ""
) -> dict[str, Any]:
    """A finding of the check: of a part, of a page, or of the document."""
    made: dict[str, Any] = {
        "check": "unsure_reading",
        "rule": rule or ("unsure_part" if element else "mostly_unsure"),
        "kind": "doubtful",
        "reason": _PART if element else _PAGE,
    }
    if page_number is not None:
        made["page"] = page_number
    if element:
        made["element"] = element
    return made


def a_document(
    texts: tuple[str, ...],
    found: tuple[dict[str, Any], ...] = (),
    ran: tuple[dict[str, Any], ...] = (_DONE,),
) -> bytes:
    """One page read as a paragraph for each text, with what the reading says."""
    elements = [
        {
            "id": f"p1-{at}",
            "type": "paragraph",
            "page": 1,
            "layout_label": "text",
            "bounding_box": [0.1, 0.1 * at, 0.9, 0.1 * at + 0.05],
            "reading_order": at,
            "status": "succeeded",
            "text": text,
        }
        for at, text in enumerate(texts, 1)
    ]
    finish = {"finish": True, "findings": list(found), "checks": list(ran)}
    return scripted([{"open": True}, {"elements": elements}, {"done": 1}, finish])


def of_unsure(one: Any, id_: str) -> list[str | None]:
    """The elements that the check's marks are on; ``None`` for a page's."""
    return [
        mark.get("element")
        for mark in page(one, id_, 1)["findings"]
        if mark["check"] == "unsure_reading"
    ]


def a_read(one: Any, content: bytes) -> str:
    id_ = given(one, content)
    read(one, id_)
    return id_


def test_the_marks_of_the_check_stand_with_its_name(tmp_path: Path) -> None:
    content = a_document((ENGLISH, ENGLISH), (unsure("p1-2"),))
    with app(tmp_path / "kept", how_sure=True) as one:
        id_ = a_read(one, content)
        found = document(one, id_)
        marks = of_unsure(one, id_)
        [entry] = listed(one)

    assert marks == ["p1-2"]
    [check] = [each for each in found["checks"] if each["id"] == "unsure_reading"]
    assert check["name"] == "Parts the reader was not sure of"
    assert check["state"] == "done"
    assert "quiet" not in check
    assert "unsure" not in found
    assert "unsure" not in entry


def test_an_engine_that_gives_no_probabilities_is_a_check_that_did_not_run(
    tmp_path: Path,
) -> None:
    ran = {
        "id": "unsure_reading",
        "state": "could_not_run",
        "why": "The engine gave no token probabilities, so no part was judged.",
    }
    with app(tmp_path / "kept", how_sure=True) as one:
        found = document(one, a_read(one, a_document((ENGLISH,), ran=(ran,))))

    [check] = [each for each in found["checks"] if each["id"] == "unsure_reading"]
    assert check["state"] == "could_not_run"
    assert "no token probabilities" in check["why"]
    assert "quiet" not in check


@pytest.mark.parametrize("page_number", [1, None])
def test_where_much_is_unsure_the_document_says_which_marks_say_so(
    tmp_path: Path, page_number: int | None
) -> None:
    """The headline is made of those that are open, which the page knows."""
    found = (unsure(page_number=page_number),)
    with app(tmp_path / "kept") as one:
        id_ = a_read(one, a_document((ENGLISH, ENGLISH), found))
        opened = document(one, id_)
        [entry] = listed(one)
        [mark] = page(one, id_, 1)["findings"]

    said = {"id": mark["id"]} | ({} if page_number is None else {"page": 1})
    assert opened["unsure"] == entry["unsure"] == [said]


def test_the_list_says_nothing_of_much_unsure_once_it_is_answered(
    tmp_path: Path,
) -> None:
    content = a_document((ENGLISH,), (unsure(),))
    with app(tmp_path / "kept") as one:
        id_ = a_read(one, content)
        [mark] = page(one, id_, 1)["findings"]
        kept = answered(one.call(f"/api/documents/{id_}/corrections"))
        put(one, {**kept, "corrections": [looked_at(mark["id"])]}, document=id_)
        [entry] = listed(one)

    assert "unsure" not in entry
    assert entry["corrected"] == {"changed": 0, "left": 1}


def test_a_part_in_other_letters_is_not_marked_twice_and_answers_stay(
    tmp_path: Path,
) -> None:
    content = a_document((BENGALI, BENGALI, HINDI), (unsure("p1-2"), unsure("p1-3")))
    with app(tmp_path / "kept") as one:
        id_ = a_read(one, content)
        before = page(one, id_, 1)["findings"]
        second, third = [mark["id"] for mark in before]
        kept = answered(one.call(f"/api/documents/{id_}/corrections"))
        put(
            one,
            {**kept, "corrections": [looked_at(second), looked_at(third)]},
            document=id_,
        )
        assert choose(one, id_, language="bn") == 204
        named = [
            (mark["check"], mark["element"]) for mark in page(one, id_, 1)["findings"]
        ]
        [entry] = listed(one)
        held = answered(one.call(f"/api/documents/{id_}/corrections"))
        # The answer to the mark that is gone is still a good one to save.
        status, _ = put(one, held, document=id_)
        checked = answered(one.call(f"/api/documents/{id_}/corrections/checked"))
        rows = zipfile.ZipFile(io.BytesIO(downloaded(one, id_, "csv")))
        tables = "".join(rows.read(name).decode() for name in rows.namelist())
        assert choose(one, id_) == 204
        again = [mark["id"] for mark in page(one, id_, 1)["findings"]]
        [back] = listed(one)

    assert named == [("unsure_reading", "p1-2"), ("language_script", "p1-3")]
    assert status == 200
    assert "gone" not in checked
    assert entry["corrected"] == {"changed": 0, "left": 1}
    assert tables.count("was not sure of this part") == 1
    assert again == [second, third]
    assert back["corrected"] == {"changed": 0, "left": 2}


def quiet_of(found: dict[str, Any]) -> dict[str, Any] | None:
    of_it = [each for each in found["checks"] if each.get("quiet")]
    return of_it[0] if of_it else None


@pytest.mark.parametrize(("texts", "again"), [((ENGLISH,), False), ((BENGALI,), True)])
def test_a_reading_from_before_is_said_quietly_to_be_not_checked(
    tmp_path: Path, texts: tuple[str, ...], again: bool
) -> None:
    folder = tmp_path / "kept"
    with app(folder, how_sure=False) as one:
        id_ = a_read(one, a_document(texts, ran=()))
        unasked = document(one, id_)
    with app(folder, how_sure=True) as one:
        asked = document(one, id_)
        [entry] = listed(one)

    assert "unsure_reading" not in checks(unasked)
    quiet = quiet_of(asked)
    assert quiet is not None
    assert quiet["id"] == "unsure_reading"
    assert quiet["state"] == "could_not_run"
    assert quiet["why"] == "It was read before this was possible."
    assert quiet.get("again", False) is again
    assert [each for each in entry["checks"] if each.get("quiet")]


@pytest.mark.parametrize("texts", [(ENGLISH,), (BENGALI,)])
def test_an_older_result_is_said_quietly_and_nothing_else_of_it_changes(
    tmp_path: Path, texts: tuple[str, ...]
) -> None:
    """The reader that ships asks how sure it was. Of a result that holds none,
    the check is there and says no more than that it was not done: it counts for
    nothing, and leaves the marks and what stands for "No problem found" or
    "Nothing was marked" as they were."""
    folder = tmp_path / "kept"
    with app(folder, how_sure=False) as one:
        id_ = a_read(one, a_document(texts, ran=()))
        before = document(one, id_)
        [listed_before] = listed(one)
    with app(folder, how_sure=True) as one:
        after = document(one, id_)
        [listed_after] = listed(one)

    *asked, quiet = after["checks"]
    assert asked == before["checks"]
    assert (quiet["id"], quiet["state"], quiet["quiet"]) == (
        "unsure_reading",
        "could_not_run",
        True,
    )
    assert quiet.get("why") in (None, "It was read before this was possible.")
    for said in ("findings", "caution", "unsure", "asks"):
        assert after.get(said) == before.get(said), said
        assert listed_after.get(said) == listed_before.get(said), said


def test_one_named_in_another_language_is_told_what_would_help(
    tmp_path: Path,
) -> None:
    with app(tmp_path / "kept", how_sure=True) as one:
        id_ = give(one, a_document((ENGLISH,), ran=()), "mr")
        found = read(one, id_)

    assert found["caution"]["head"] == "Nothing was marked"
    quiet = quiet_of(found)
    assert quiet is not None
    assert quiet["again"] is True


def test_the_words_say_what_was_looked_at(tmp_path: Path) -> None:
    with app(tmp_path / "kept", how_sure=True) as one:
        with_it = a_read(one, a_document((BENGALI,)))
        without = a_read(one, a_document((BENGALI, BENGALI), ran=()))
        sure = document(one, with_it)["caution"]["text"]
        not_sure = document(one, without)["caution"]["text"]

    assert "what the reader was not sure of" in sure
    assert "No check reads the words" in sure
    assert "not sure of" not in not_sure


def test_the_reader_that_ships_asks_how_sure_it_was() -> None:
    assert findings.asks_how_sure(local_engine.DEFAULT_PROFILE)
    assert not findings.asks_how_sure("glm-ocr")
    assert not findings.asks_how_sure("no-such-profile")


# --- The files ---


def _markdown(
    folder: Path, content: dict[str, Any], language: str | None = None
) -> str:
    from test_app_language_files import held, markdown

    more: dict[str, Any] = {} if language is None else {"language": language}
    found, _ = held(folder, content, **more)
    return markdown(found)


@pytest.mark.skipif(
    not hasattr(figure_lines, "UNSURE_CHECK"),
    reason="core's writer has no lines for this check yet",
)
def test_the_markdown_has_core_s_lines_for_a_page_and_the_document(
    tmp_path: Path,
) -> None:
    from test_app_language_files import result

    for_page = result(ENGLISH, ENGLISH, findings=[unsure()], checks=[_DONE]) | {
        "schema_version": "1.1.0"
    }
    for_all = result(ENGLISH, findings=[unsure(page_number=None)], checks=[_DONE])
    of_part = result(ENGLISH, findings=[unsure("p1-1")], checks=[_DONE])

    page_said = _markdown(tmp_path, for_page)
    all_said = _markdown(tmp_path, for_all)
    part_said = _markdown(tmp_path, of_part)

    line = "[Page 1: much of its text may be read wrongly]"
    assert page_said.count(line) == 1
    assert page_said.index(line) < page_said.index(f"\n\n{ENGLISH}")
    whole = "[Text of the whole document: much of it may be read wrongly]"
    assert all_said.count(whole) == 1
    assert "[Print p1-1 on page 1: may be read wrongly]" in part_said


def test_a_page_with_many_unsure_parts_is_marked_and_not_said_to_be_mostly_so(
    tmp_path: Path,
) -> None:
    content = a_document((ENGLISH,), (unsure(rule="several_unsure"),))
    with app(tmp_path / "kept") as one:
        id_ = a_read(one, content)
        found = document(one, id_)
        [mark] = page(one, id_, 1)["findings"]

    assert "element" not in mark
    assert mark["reason"] == _PAGE
    assert "unsure" not in found
