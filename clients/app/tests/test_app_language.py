"""Naming the language of a document in the app (#388), over the server's calls.
The reading is the tests' stand-in, which reads what the document says it
should; the check of the script and the count of letters are the real ones."""

import errno
import io
import json
import os
import sys
import tempfile
import threading
import time
import zipfile
from collections.abc import Callable
from pathlib import Path
from typing import Any, cast

import pytest

pytest.importorskip("termios", reason="documents are read in processes of POSIX means")

import checks_standin
from avikala_app import findings
from avikala_app.engine import EngineAddress
from document_support import STANDIN_READING, scripted
from findings_support import looked_at, put
from library_support import (
    answered,
    document,
    listed,
    page,
    read,
    take,
    taken,
    until,
)
from webapp_support import Running, nothing_listens, running

pytestmark = pytest.mark.usefixtures("layout_weights")

_COMMAND = (sys.executable, STANDIN_READING)
# A reading, or a counting, that is started ends the test: it cannot be run.
_NONE = ("/nonexistent-avikala-test",)
# A counting that never answers.
_HANGS = (sys.executable, "-c", "import time; time.sleep(600)")

BENGALI = "আমাদের দেশের প্রতিটি গ্রামে একটি করে পাঠাগার থাকা দরকার বলে মনে করি"
HINDI = "हमारे देश के हर गाँव में एक पुस्तकालय होना चाहिए ऐसा हम मानते हैं"
ENGLISH = "The committee met on Tuesday and agreed the accounts of the year."
CAUTION = "Nothing was marked"
# Two scripts, each with more letters than the question needs.
TWO = (BENGALI, BENGALI, BENGALI, HINDI, HINDI)


def a_document(*texts: str) -> bytes:
    """A document of one page that is read as a paragraph for each text."""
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
    return scripted(
        [{"open": True}, {"elements": elements}, {"done": 1}, {"finish": True}]
    )


def app(folder: Path, **given: Any) -> Any:
    given.setdefault("command", _COMMAND)
    return running(EngineAddress(nothing_listens()), folder=folder, **given)


def send(app: Running, method: str, path: str, body: Any) -> tuple[int, Any]:
    answer = app.call(
        path,
        method=method,
        headers=[("Origin", app.origin), ("Content-Type", "application/json")],
        body=body if isinstance(body, bytes) else json.dumps(body).encode(),
    )
    return answer.status, json.loads(answer.body) if answer.body else None


def choose(app: Running, id_: str, **chosen: Any) -> int:
    return send(app, "PUT", f"/api/documents/{id_}/language", chosen)[0]


def give(
    app: Running, content: bytes, language: str | None, remembered: bool = False
) -> str:
    """A document given as the page gives it, with what it says of its
    language."""
    said = [] if language is None else [("X-Document-Language", language)]
    if remembered:
        said.append(("X-Document-Language-Remembered", "1"))
    answer = app.call(
        "/api/documents",
        method="POST",
        body=content,
        headers=[
            ("Content-Type", "application/octet-stream"),
            ("X-Document-Name", "scan.pdf"),
            ("Origin", app.origin),
            *said,
        ],
    )
    assert answer.status == 201, answer.body
    return answered(answer)["id"]


def of_language(app: Running, id_: str) -> list[dict[str, Any]]:
    return [
        one
        for one in page(app, id_, 1)["findings"]
        if one["check"] == "language_script"
    ]


def checks(found: dict[str, Any]) -> dict[str, str]:
    return {one["id"]: one["state"] for one in found["checks"]}


def downloaded(app: Running, id_: str, kind: str) -> bytes:
    answer = app.call(f"/api/documents/{id_}/downloads/{kind}")
    assert answer.status == 200, answer.body
    return answer.body


def test_naming_the_language_of_a_kept_document_marks_it_without_reading_it(
    tmp_path: Path,
) -> None:
    folder = tmp_path / "kept"
    with app(folder) as first:
        id_ = taken(first, a_document(BENGALI, HINDI))
        before = read(first, id_)
        json_before = downloaded(first, id_, "json")
    # Neither a reading nor a check of tables can be started here.
    failing = findings.Checks()
    failing.register(checks_standin.crashes, identifier="tables", name="Tables")

    with app(folder, command=_NONE, checks=failing) as second:
        unnamed = document(second, id_)
        assert choose(second, id_, language="ben") == 204
        named = document(second, id_, since=unnamed["revision"])
        [mark] = of_language(second, id_)
        json_after = downloaded(second, id_, "json")
        markdown = downloaded(second, id_, "markdown").decode()
        entry = listed(second)[0]

    assert "language_script" not in checks(before)
    assert before["findings"]["doubtful"] == 0
    assert named["changed"] == [1]
    assert named["findings"]["doubtful"] == 1
    assert checks(named) == {**checks(before), "language_script": "done"}
    assert mark["element"] == "p1-2"
    assert mark["kind"] == "doubtful"
    assert "Devanagari" in mark["reason"]
    assert named["language"] == {"code": "bn", "name": "Bengali", "own": "বাংলা"}
    assert entry["findings"]["doubtful"] == 1
    assert json_after == json_before
    assert "[Print p1-2 on page 1: in another script, may be misread]" in markdown
    kept = list((folder / id_).glob("*/result.json"))
    assert len(kept) == 1
    assert b"language_script" not in kept[0].read_bytes()


def test_named_twice_it_is_marked_once_and_not_named_again_not_at_all(
    tmp_path: Path,
) -> None:
    with app(tmp_path / "kept") as one:
        id_ = taken(one, a_document(BENGALI, HINDI))
        read(one, id_)
        choose(one, id_, language="bn")
        choose(one, id_, language="Bangla")
        twice = of_language(one, id_)
        choose(one, id_, language="hi")
        other = of_language(one, id_)
        document(one, id_)
        choose(one, id_)
        none = document(one, id_)
        gone = of_language(one, id_)

    assert [mark["element"] for mark in twice] == ["p1-2"]
    assert [mark["element"] for mark in other] == ["p1-1"]
    assert gone == []
    assert none["language"] == {}
    assert "language_script" not in checks(none)


def test_the_choice_is_kept_over_a_stop_of_the_app(tmp_path: Path) -> None:
    folder = tmp_path / "kept"
    with app(folder) as first:
        id_ = taken(first, a_document(BENGALI, HINDI))
        read(first, id_)
        choose(first, id_, language="bn")
    with app(folder, command=_NONE) as second:
        found = document(second, id_)
        marks = of_language(second, id_)

    assert found["language"]["code"] == "bn"
    assert len(marks) == 1


def test_another_app_on_the_folder_sees_the_language_named(tmp_path: Path) -> None:
    folder = tmp_path / "kept"
    with app(folder) as first, app(folder) as second:
        id_ = taken(first, a_document(BENGALI, HINDI))
        read(first, id_)
        assert of_language(second, id_) == []
        choose(first, id_, language="bn")
        seen = document(second, id_)
        marks = of_language(second, id_)

    assert seen["language"]["code"] == "bn"
    assert len(marks) == 1


def test_an_answer_stays_where_its_mark_goes_and_comes(tmp_path: Path) -> None:
    with app(tmp_path / "kept") as one:
        id_ = taken(one, a_document(BENGALI, HINDI))
        read(one, id_)
        choose(one, id_, language="bn")
        [mark] = of_language(one, id_)
        before = answered(one.call(f"/api/documents/{id_}/corrections"))
        choose(one, id_)
        # As saved late, by a page that has not heard of the change.
        status, _ = put(
            one, {**before, "corrections": [looked_at(mark["id"])]}, document=id_
        )
        without = listed(one)[0]
        choose(one, id_, language="bn")
        with_ = listed(one)[0]
        [again] = of_language(one, id_)

    assert status == 200
    assert without["corrected"] == {"changed": 0, "left": 0}
    assert with_["corrected"] == {"changed": 0, "left": 1}
    assert again["id"] == mark["id"]


@pytest.mark.parametrize(
    ("texts", "language", "cautious"),
    [
        ((BENGALI,), None, True),
        ((BENGALI,), "bn", True),
        ((ENGLISH,), None, False),
        ((ENGLISH,), "en", False),
        ((ENGLISH,), "fr-not-known", False),
        # Hindi in Latin letters is not an English document.
        (
            ("Hamare gaon mein ek pustakalay hona chahiye, aisa hum mante hain.",),
            "hi",
            True,
        ),
    ],
)
def test_no_problem_found_is_not_claimed_of_what_no_check_reads(
    tmp_path: Path, texts: tuple[str, ...], language: str | None, cautious: bool
) -> None:
    with app(tmp_path / "kept") as one:
        id_ = give(one, a_document(*texts), language)
        found = read(one, id_)
        entry = listed(one)[0]

    assert (found.get("caution", {}).get("head") == CAUTION) is cautious
    assert (entry.get("caution", {}).get("head") == CAUTION) is cautious
    if cautious:
        assert "No check reads the words" in found["caution"]["text"]


def test_a_remembered_language_is_not_held_against_an_english_document(
    tmp_path: Path,
) -> None:
    english = (f"{ENGLISH} " * 3, f"{ENGLISH} " * 3)
    with app(tmp_path / "kept") as one:
        id_ = give(one, a_document(*english), "bn", remembered=True)
        found = read(one, id_)
        remembered = of_language(one, id_)
        entry = listed(one)[0]
        choose(one, id_, language="bn")
        chosen = document(one, id_)
        marks = of_language(one, id_)

    assert found["language"] == {"latin": True}
    assert remembered == []
    assert "language_script" not in checks(found)
    assert "caution" not in found
    assert "asks" not in found
    assert "caution" not in entry
    # Chosen at the document, the person means it.
    assert chosen["language"]["code"] == "bn"
    assert [mark.get("whole_document") for mark in marks] == [True]


def test_a_language_chosen_for_the_document_is_held_against_latin_letters(
    tmp_path: Path,
) -> None:
    english = (f"{ENGLISH} " * 3,)
    with app(tmp_path / "kept") as one:
        id_ = give(one, a_document(*english), "bn")
        read(one, id_)
        marks = of_language(one, id_)

    assert [mark.get("whole_document") for mark in marks] == [True]


def test_the_language_given_is_for_a_new_document_or_one_that_has_none(
    tmp_path: Path,
) -> None:
    new, plain, chosen = (
        a_document(BENGALI, HINDI),
        a_document(HINDI, BENGALI),
        a_document(BENGALI, BENGALI),
    )
    with app(tmp_path / "kept") as one:
        first = give(one, new, "bn")
        second = give(one, plain, None)
        third = give(one, chosen, None)
        for id_ in (first, second, third):
            read(one, id_)
        choose(one, third)
        give(one, new, "hi")
        give(one, plain, "hi")
        give(one, chosen, "hi")
        said = [document(one, id_)["language"] for id_ in (first, second, third)]

    # The first was named as it was given, not at the document, and is named
    # anew as it is given again; the last was named at the document.
    assert [each.get("code") for each in said] == ["hi", "hi", None]


def test_the_last_choice_is_kept_and_used_where_nothing_is_said(
    tmp_path: Path,
) -> None:
    folder = tmp_path / "kept"
    with app(folder) as one:
        assert "last" not in answered(one.call("/api/languages"))
        assert send(one, "PUT", "/api/languages", {"language": "bangla"})[0] == 204
        kept = answered(one.call("/api/languages"))
    with app(folder) as two:
        again = answered(two.call("/api/languages"))
        id_ = give(two, a_document(BENGALI, HINDI), None)
        found = read(two, id_)
        send(two, "PUT", "/api/languages", {})
        other = give(two, a_document(HINDI, BENGALI), None)
        unnamed = read(two, other)

    assert kept["last"] == again["last"] == {"language": "bn"}
    assert found["language"]["code"] == "bn"
    assert unnamed["language"] == {}


def test_what_can_be_named_is_said_with_what_cannot_be_read_well(
    tmp_path: Path,
) -> None:
    with app(tmp_path / "kept") as one:
        found = answered(one.call("/api/languages"))["languages"]

    by_code = {entry["code"]: entry for entry in found}
    assert len(by_code) == 24
    assert by_code["bn"]["own"] == ["বাংলা"]
    assert by_code["bn"]["also"] == ["Bangla"]
    assert by_code["bn"]["codes"] == ["bn", "ben"]
    assert "note" not in by_code["bn"]
    assert "note" not in by_code["trp"]
    assert by_code["gu"]["note"] == (
        "Gujarati cannot be read well yet. Much of the text will be wrong, often "
        "in other letters, and not all of it will be marked."
    )


@pytest.mark.parametrize(
    "body",
    [
        b"",
        b"[]",
        b'{"language": "klingon"}',
        b'{"language": "bn", "several": true}',
        b'{"other": 1}',
        b'{"language": "' + b"a" * 5000 + b'"}',
    ],
)
def test_what_names_no_language_is_refused(tmp_path: Path, body: bytes) -> None:
    with app(tmp_path / "kept") as one:
        id_ = taken(one, a_document(BENGALI))
        read(one, id_)
        status, _ = send(one, "PUT", f"/api/documents/{id_}/language", body)
        last, _ = send(one, "PUT", "/api/languages", body)

    assert (status, last) == (422, 422)


def test_the_question_is_asked_once(tmp_path: Path) -> None:
    folder = tmp_path / "kept"
    with app(folder) as one:
        id_ = taken(one, a_document(*TWO))
        asked = read(one, id_)
        assert choose(one, id_) == 204
        closed = document(one, id_)
    with app(folder) as again:
        after = document(again, id_)

    assert asked["asks"]["scripts"] == ["Bengali", "Devanagari"]
    assert asked["asks"]["likely"] == ["bn", "hi"]
    assert asked["asks"]["languages"][:5] == ["bn", "as", "trp", "mni", "hi"]
    assert "asks" not in closed
    assert "asks" not in after


@pytest.mark.parametrize(
    ("texts", "language"),
    [
        ((BENGALI, ENGLISH, ENGLISH), None),
        ((HINDI, ENGLISH), None),
        # A motto in another script is too short to ask about.
        ((BENGALI, "सत्यमेव जयते"), None),
        (TWO, "bn"),
        (TWO, "several"),
    ],
)
def test_the_question_is_not_asked(
    tmp_path: Path, texts: tuple[str, ...], language: str | None
) -> None:
    with app(tmp_path / "kept") as one:
        id_ = give(one, a_document(*texts), language)
        found = read(one, id_)

    assert "asks" not in found


def test_several_languages_is_an_answer(tmp_path: Path) -> None:
    with app(tmp_path / "kept") as one:
        id_ = taken(one, a_document(BENGALI, HINDI))
        read(one, id_)
        assert choose(one, id_, several=True) == 204
        found = document(one, id_)
        marks = of_language(one, id_)

    assert found["language"] == {"several": True}
    assert "asks" not in found
    assert marks == []
    assert found["caution"]["head"] == CAUTION


def test_a_count_that_fails_says_so_and_nothing_else_suffers(tmp_path: Path) -> None:
    with app(tmp_path / "kept", language_command=_NONE) as one:
        id_ = taken(one, a_document(BENGALI, HINDI))
        unnamed = read(one, id_)
        choose(one, id_, language="bn")
        named = document(one, id_)

    assert unnamed["state"] == "finished"
    assert checks(unnamed)["reading"] == "done"
    assert checks(named)["language_script"] == "could_not_run"
    assert checks(named)["tables"] == "done"
    assert named["caution"]["head"] == CAUTION


def test_a_deleted_document_is_not_made_again(tmp_path: Path) -> None:
    folder = tmp_path / "kept"
    with app(folder) as one:
        id_ = taken(one, a_document(BENGALI))
        read(one, id_)
        one.call(
            f"/api/documents/{id_}",
            method="DELETE",
            headers=[("Origin", one.origin)],
        )
        status = choose(one, id_, language="bn")

    assert status == 404
    assert not (folder / id_).exists()


def test_a_sample_has_no_language(tmp_path: Path) -> None:
    with app(tmp_path / "kept") as one:
        found = document(one, "invoice")
        status = choose(one, "invoice", language="bn")

    assert "language" not in found
    assert status == 404


def test_a_document_of_which_nothing_is_kept_by_a_taking_that_failed(
    tmp_path: Path,
) -> None:
    """``language.json`` alone is nothing kept of a document."""
    from avikala_app.keep import Keep

    keep = Keep(tmp_path / "kept")
    hashed = f"sha256:{'a' * 64}"
    keep.write_file(hashed, "language.json", b"{}")

    keep.withdraw(hashed)

    assert keep.hashes() == []


def test_a_broken_choice_is_taken_as_none(tmp_path: Path) -> None:
    folder = tmp_path / "kept"
    with app(folder) as first:
        id_ = taken(first, a_document(BENGALI, HINDI))
        read(first, id_)
        choose(first, id_, language="bn")
    (folder / id_ / "language.json").write_text('{"language": "klingon", "new": 1}')
    with app(folder) as second:
        found = document(second, id_)

    assert found["language"] == {}
    assert found["state"] == "finished"


def test_the_list_of_findings_in_the_files(tmp_path: Path) -> None:
    with app(tmp_path / "kept") as one:
        id_ = give(one, a_document(BENGALI, HINDI), "bn")
        read(one, id_)
        offered = answered(one.call(f"/api/documents/{id_}/downloads"))
        workbook = downloaded(one, id_, "csv")

    assert any("still marked" in line["text"] for line in offered["changed"])
    assert workbook[:2] == b"PK"


def test_a_document_given_again_takes_no_other(tmp_path: Path) -> None:
    content = a_document(BENGALI)
    with app(tmp_path / "kept") as one:
        id_ = give(one, content, "bn")
        read(one, id_)
        assert take(one, content).status == 201
        found = document(one, id_)

    assert found["language"]["code"] == "bn"


def test_a_full_disk_refuses_a_choice_in_words_and_harms_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = tmp_path / "kept"
    made = cast("Callable[..., tuple[int, str]]", tempfile.mkstemp)

    def full(*args: Any, **given: Any) -> tuple[int, str]:
        if str(given.get("prefix", "")).startswith((".language.", ".choices.")):
            raise OSError(errno.ENOSPC, os.strerror(errno.ENOSPC))
        return made(*args, **given)

    with app(folder) as one:
        id_ = taken(one, a_document(BENGALI, HINDI))
        read(one, id_)
        choose(one, id_, language="bn")
        send(one, "PUT", "/api/languages", {"language": "bn"})
        document(one, id_)  # Its marks are made as it is looked at.
        kept = {path: path.read_bytes() for path in folder.rglob("*") if path.is_file()}
        monkeypatch.setattr(tempfile, "mkstemp", full)

        status, said = send(
            one, "PUT", f"/api/documents/{id_}/language", {"language": "hi"}
        )
        last, _ = send(one, "PUT", "/api/languages", {"language": "hi"})
        found = document(one, id_)
        [mark] = of_language(one, id_)
        # A document is still taken in: that its language is not kept refuses
        # nothing.
        other = give(one, a_document(HINDI, BENGALI), "bn")
        unnamed = read(one, other)
        monkeypatch.undo()

    assert (status, last) == (507, 507)
    assert "there is no room left on the disk" in said["error"]
    assert found["language"]["code"] == "bn"
    assert mark["element"] == "p1-2"
    assert {path: path.read_bytes() for path in kept} == kept
    assert not list(folder.rglob(".*.new"))
    assert unnamed["state"] == "finished"
    assert unnamed["language"] == {}


def test_counts_that_cannot_be_kept_are_shown_all_the_same(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = tmp_path / "kept"
    made = cast("Callable[..., tuple[int, str]]", tempfile.mkstemp)

    def full(*args: Any, **given: Any) -> tuple[int, str]:
        if str(given.get("prefix", "")).startswith(".facts."):
            raise OSError(errno.ENOSPC, os.strerror(errno.ENOSPC))
        return made(*args, **given)

    monkeypatch.setattr(tempfile, "mkstemp", full)
    with app(folder) as one:
        id_ = taken(one, a_document(BENGALI, HINDI))
        read(one, id_)
        choose(one, id_, language="bn")
        marks = of_language(one, id_)

    assert [mark["element"] for mark in marks] == ["p1-2"]
    assert not list(folder.rglob("facts.json"))


def test_a_language_chosen_as_it_is_given_again_replaces_a_remembered_one(
    tmp_path: Path,
) -> None:
    content, other = a_document(HINDI, HINDI), a_document(HINDI, BENGALI)
    unnamed = a_document(BENGALI, HINDI)
    with app(tmp_path / "kept") as one:
        send(one, "PUT", "/api/languages", {"language": "bn"})
        id_, second, third = (
            give(one, content, "bn", remembered=True),
            give(one, other, None),
            give(one, unnamed, "bn", remembered=True),
        )
        for each in (id_, second, third):
            read(one, each)
        before = [document(one, each)["language"] for each in (id_, second, third)]
        # A remembered one never replaces anything.
        give(one, content, "ta", remembered=True)
        kept_ = document(one, id_)["language"]
        give(one, content, "hi")
        give(one, other, "several")
        give(one, unnamed, "none")
        after = [document(one, each)["language"] for each in (id_, second, third)]
        choose(one, id_, language="ta")
        give(one, content, "hi")
        chosen_there = document(one, id_)["language"]

    assert [each.get("code") for each in before] == ["bn", "bn", "bn"]
    assert kept_["code"] == "bn"
    assert after[0]["code"] == "hi"
    assert after[1] == {"several": True}
    assert after[2] == {}
    assert chosen_there["code"] == "ta"


def test_an_answer_counts_again_after_the_tables_were_checked_without_its_mark(
    tmp_path: Path,
) -> None:
    with app(tmp_path / "kept") as one:
        id_ = taken(one, a_document(BENGALI, BENGALI, HINDI))
        read(one, id_)
        choose(one, id_, language="bn")
        [mark] = of_language(one, id_)
        before = answered(one.call(f"/api/documents/{id_}/corrections"))
        put(one, {**before, "corrections": [looked_at(mark["id"])]}, document=id_)
        choose(one, id_)
        document(one, id_)
        checked = answered(one.call(f"/api/documents/{id_}/corrections/checked"))
        choose(one, id_, language="bn")
        document(one, id_)
        entry = listed(one)[0]
        answered(one.call(f"/api/documents/{id_}/corrections/checked"))
        again = listed(one)[0]

    assert "gone" not in checked
    assert entry["corrected"] == again["corrected"] == {"changed": 0, "left": 1}


@pytest.mark.parametrize("command", [_NONE, None], ids=["could not run", "ran"])
def test_the_files_say_what_the_screen_says_of_the_check(
    tmp_path: Path, command: tuple[str, ...] | None
) -> None:
    ran = command is None
    given: dict[str, Any] = {} if ran else {"language_command": command}
    with app(tmp_path / "kept", **given) as one:
        id_ = give(one, a_document(BENGALI, HINDI), "bn")
        read(one, id_)
        screen = document(one, id_)
        markdown = downloaded(one, id_, "markdown").decode()
        zipped = zipfile.ZipFile(io.BytesIO(downloaded(one, id_, "csv")))
        tables = "".join(zipped.read(name).decode() for name in zipped.namelist())

    not_checked = "Not checked: whether the text is in the script of the named"
    assert screen["findings"]["doubtful"] == (1 if ran else 0)
    assert ("in another script, may be misread" in markdown) is ran
    assert (not_checked in markdown) is not ran
    assert ("Devanagari" in tables) is ran
    assert ("Could not run" in tables) is not ran


@pytest.mark.parametrize("texts", [(ENGLISH,), (BENGALI,)])
def test_several_languages_named_is_always_said_with_the_cautious_words(
    tmp_path: Path, texts: tuple[str, ...]
) -> None:
    with app(tmp_path / "kept") as one:
        id_ = give(one, a_document(*texts), "several")
        found = read(one, id_)

    assert found["caution"]["head"] == CAUTION


@pytest.mark.parametrize("code", ["kok", "sat", "trp"])
def test_a_remembered_language_written_in_latin_letters_too_claims_nothing_more(
    tmp_path: Path, code: str
) -> None:
    """Nobody can tell an English document from one in it, so it is left so."""
    with app(tmp_path / "kept") as one:
        id_ = give(one, a_document(f"{ENGLISH} " * 3), code, remembered=True)
        found = read(one, id_)
        marks = of_language(one, id_)

    assert marks == []
    assert found["language"]["code"] == code
    assert found["caution"]["head"] == CAUTION


def test_a_check_that_hangs_holds_neither_the_document_nor_its_other_marks(
    tmp_path: Path,
) -> None:
    with app(
        tmp_path / "kept",
        language_command=_HANGS,
        language_time_limit=6,
        language_wait=1,
    ) as one:
        first = give(one, a_document(BENGALI, HINDI), "bn")
        second = give(one, a_document(HINDI, HINDI), None)
        for id_ in (first, second):
            until(one, id_, lambda found: found["state"] == "finished")
        started = time.monotonic()
        counting = document(one, first)
        behind = document(one, second)
        entries = {each["id"]: each for each in listed(one)}
        waited = time.monotonic() - started
        after = until(one, first, lambda found: "counting" not in found["caution"], 30)
        other = until(
            one, second, lambda found: "counting" not in found.get("caution", {}), 30
        )

    assert waited < 5
    assert counting["caution"] == {
        "head": "Checking the letters…",
        "text": "",
        "counting": True,
    }
    assert behind["caution"]["counting"]
    assert entries[first]["caution"]["counting"]
    assert checks(counting)["tables"] == "done"
    assert checks(counting)["language_script"] == "could_not_run"
    assert checks(behind)["tables"] == "done"
    assert after["revision"] > counting["revision"]
    assert after["caution"]["head"] == CAUTION
    assert checks(after)["language_script"] == "could_not_run"
    assert other["caution"]["head"] == CAUTION


def test_counts_that_come_late_are_shown_with_their_marks(tmp_path: Path) -> None:
    slow = tmp_path / "slow.py"
    slow.write_text(
        "import runpy, time\ntime.sleep(2.5)\n"
        "runpy.run_module('avikala_app.language', run_name='__main__')\n"
    )
    command = (sys.executable, str(slow))
    with app(tmp_path / "kept", language_command=command, language_wait=1) as one:
        id_ = give(one, a_document(BENGALI, HINDI), "bn")
        counting = until(one, id_, lambda found: found["state"] == "finished")
        after = until(one, id_, lambda found: "counting" not in found["caution"], 30)
        changed = document(one, id_, since=counting["revision"])["changed"]
        marks = of_language(one, id_)

    assert counting["caution"]["counting"]
    assert counting["findings"]["doubtful"] == 0
    assert after["findings"]["doubtful"] == 1
    assert changed == [1]
    assert [mark["element"] for mark in marks] == ["p1-2"]


def test_a_file_asked_for_while_the_letters_are_counted_waits_for_them(
    tmp_path: Path,
) -> None:
    slow = tmp_path / "slow.py"
    slow.write_text(
        "import runpy, time\ntime.sleep(2.5)\n"
        "runpy.run_module('avikala_app.language', run_name='__main__')\n"
    )
    command = (sys.executable, str(slow))
    with app(tmp_path / "kept", language_command=command, language_wait=0.1) as one:
        id_ = give(one, a_document(BENGALI, HINDI), "bn")
        until(one, id_, lambda found: found["state"] == "finished")
        markdown = downloaded(one, id_, "markdown").decode()

    assert "in another script, may be misread" in markdown
    assert "Checking the letters" not in markdown


def test_a_file_waits_also_for_the_count_of_a_language_named_meanwhile(
    tmp_path: Path,
) -> None:
    delay = tmp_path / "delay"
    delay.write_text("0")
    slow = tmp_path / "slow.py"
    slow.write_text(
        "import runpy, sys, time\nfrom pathlib import Path\n"
        f"time.sleep(float(Path({str(delay)!r}).read_text()))\n"
        "runpy.run_module('avikala_app.language', run_name='__main__')\n"
    )
    command = (sys.executable, str(slow))
    said: dict[str, str] = {}
    with app(tmp_path / "kept", language_command=command, language_wait=0.5) as one:
        id_ = taken(one, a_document(BENGALI, HINDI))
        read(one, id_)
        delay.write_text("3")
        choose(one, id_, language="bn")
        fetch = threading.Thread(
            target=lambda: said.update(md=downloaded(one, id_, "markdown").decode())
        )
        fetch.start()
        time.sleep(1)
        choose(one, id_, language="hi")
        fetch.join()

    assert "Checking the letters" not in said["md"]
    assert "Not checked: whether the text is in the script" not in said["md"]
    assert "[Print p1-1 on page 1: in another script, may be misread]" in said["md"]


def test_word_and_the_web_page_say_which_language_was_named(tmp_path: Path) -> None:
    def said(one: Any, id_: str) -> tuple[bytes, str]:
        with zipfile.ZipFile(io.BytesIO(downloaded(one, id_, "docx"))) as held:
            styles = held.read("word/styles.xml")
            written = held.read("word/document.xml")
        return downloaded(one, id_, "html"), (styles + written).decode()

    with app(tmp_path / "kept") as one:
        id_ = give(one, a_document(BENGALI), "bn")
        read(one, id_)
        page, word = said(one, id_)
        assert choose(one, id_, language="hi") == 204
        other, other_word = said(one, id_)

    assert b'<html lang="bn">' in page
    assert '<w:lang w:val="bn"/>' in word
    assert 'w:bidi="bn-IN"' in word
    assert b'<html lang="hi">' in other
    assert '<w:lang w:val="hi"/>' in other_word
