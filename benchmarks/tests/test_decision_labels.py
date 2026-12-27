"""Tests of the label files of the decisions bench, their split (C353) and what
opens the test part."""

import hashlib
import json
from pathlib import Path
from typing import Any

import pytest

from decision_support import QUESTION
from slm_ocr_bench.decisions import labels
from slm_ocr_bench.decisions.labels import LabelError

FIXTURES = Path(__file__).parent / "fixtures" / "decisions"
PNG = b"\x89PNG\r\n\x1a\n" + b"made up"


def item(number: int = 1, **changed: Any) -> dict[str, Any]:
    return {
        "id": f"item-{number}",
        "group": f"page-{number}",
        "question": "title-or-header",
        "options": ["running header", "title"],
        "evidence": {"state": {"text": f"line {number}"}},
        "answer": "title",
        "source": "made up",
        **changed,
    }


def written(directory: Path, *lines: object) -> Path:
    path = directory / "labels.jsonl"
    path.write_text(
        "".join(
            (line if isinstance(line, str) else json.dumps(line)) + "\n"
            for line in lines
        )
    )
    return path


def test_the_hand_made_labels_are_read_with_their_question() -> None:
    question, checksum = labels.load_question(FIXTURES / "question.json")
    found = labels.load(FIXTURES / "labels.jsonl", question)

    assert question.names == ("title", "running header")
    written_as = (FIXTURES / "question.json").read_bytes()
    assert checksum == hashlib.sha256(written_as).hexdigest()
    assert (
        found.sha256
        == hashlib.sha256((FIXTURES / "labels.jsonl").read_bytes()).hexdigest()
    )
    first = found.choose()[0]
    assert set(first.evidence.state) == {"text", "from_the_top"}
    assert first.answer in question.names


def parts(items: list[tuple[str, str]]) -> dict[str, list[str]]:
    """The units of each part, of items given as (unit, right answer)."""
    dealt = labels.deal(items)
    return {
        part: sorted(unit for unit, to in dealt.items() if to == part)
        for part in ("choose", "calibrate", "test")
    }


def test_units_are_dealt_20_30_50_in_the_order_of_a_seeded_hash() -> None:
    names = [
        "teapot-manual",
        "garden-notes",
        "ferry-guide",
        "choir-minutes",
        "bicycle-leaflet",
        "recipe-book",
        "museum-map",
        "chess-club",
        "lighthouse-story",
        "allotment-rules",
    ]

    found = parts([(name, "title") for name in names])

    # Pinned: the order of sha256("20261227\0<name>") as shasum gives it is
    # garden, bicycle, lighthouse, allotment, recipe, ferry, choir, chess,
    # teapot, museum.
    assert found == {
        "choose": ["bicycle-leaflet", "garden-notes"],
        "calibrate": ["allotment-rules", "lighthouse-story", "recipe-book"],
        "test": [
            "chess-club",
            "choir-minutes",
            "ferry-guide",
            "museum-map",
            "teapot-manual",
        ],
    }


def test_a_rare_right_answer_is_in_every_part() -> None:
    # 100 units with the common answer alone, and 10 that also hold the rare one.
    items = [(f"common-{n}", "title") for n in range(100)]
    items += [(f"rare-{n}", "title") for n in range(10)]
    items += [(f"rare-{n}", "running header") for n in range(10)]

    found = parts(items)

    sizes = {
        part: (
            sum(unit.startswith("common") for unit in units),
            sum(unit.startswith("rare") for unit in units),
        )
        for part, units in found.items()
    }
    assert sizes == {"choose": (20, 2), "calibrate": (30, 3), "test": (50, 5)}


def test_the_split_depends_on_names_and_right_answers_alone() -> None:
    items = [(f"page-{n}", "title" if n % 7 else "other") for n in range(70)]

    assert labels.deal(items) == labels.deal(list(reversed(items)))


def test_a_step_is_given_its_own_part_alone(tmp_path: Path) -> None:
    lines = [item(n, group=f"page-{n % 10}") for n in range(30)]

    found = labels.load(written(tmp_path, *lines), QUESTION)

    dealt = labels.deal([(f"page-{n}", "title") for n in range(10)])
    given = found.choose()
    assert {one.unit for one in given} == {
        unit for unit, part in dealt.items() if part == "choose"
    }
    # Every item of a unit goes where the unit goes.
    assert len(given) == 3 * len({one.unit for one in given}) == 6
    assert (found.units_in("calibrate"), found.units_in("test")) == (3, 5)


def test_what_the_labels_hold_is_counted(tmp_path: Path) -> None:
    lines = [
        item(1, group="a"),
        item(2, group="a", answer="running header"),
        item(3, group="b"),
    ]

    found = labels.load(written(tmp_path, *lines), QUESTION)

    assert (found.labels, found.units) == (3, 2)
    assert found.answers == {"title": 2, "running header": 1}


@pytest.mark.parametrize(
    ("line", "why"),
    [
        ("{", "not JSON|Invalid JSON"),
        ("", "Invalid JSON"),
        ({**item(2), "note": "x"}, "note"),
        ({k: v for k, v in item(2).items() if k != "source"}, "source"),
        (item(2, id=""), "id"),
        (item(2, group=" "), "group"),
        (item(1, group="page-2"), "item-1.*twice"),
        (item(2, question="other"), "question"),
        (item(2, options=["title"]), "options"),
        (item(2, answer="caption"), "'caption'"),
        (item(2, evidence={"state": {}}), "no evidence"),
        (item(2, evidence={"state": "a line"}), "evidence.state"),
        (item(2, evidence={"state": {"size": float("nan")}}), "evidence.state"),
        (item(2, evidence={"state": {}, "pictures": ["no.png"]}), "no.png"),
        (item(2, evidence={"state": {}, "pictures": ["../a.png"]}), "within"),
        (item(2, evidence={"state": {}, "pictures": ["/a.png"]}), "within"),
        (item(2, evidence={"state": {}, "pictures": ["a.gif"]}), "PNG or JPEG"),
    ],
)
def test_a_line_that_is_wrong_is_named(tmp_path: Path, line: object, why: str) -> None:
    (tmp_path / "a.gif").write_bytes(b"GIF89a")
    (tmp_path / "a.png").write_bytes(PNG)

    with pytest.raises(LabelError, match=rf"labels\.jsonl line 2: .*({why})"):
        labels.load(written(tmp_path, item(1), line), QUESTION)


def test_a_file_with_no_labels_is_refused(tmp_path: Path) -> None:
    with pytest.raises(LabelError, match="no labels"):
        labels.load(written(tmp_path), QUESTION)


def test_a_file_that_cannot_be_read_is_an_error(tmp_path: Path) -> None:
    with pytest.raises(LabelError, match=r"missing\.jsonl"):
        labels.load(tmp_path / "missing.jsonl", QUESTION)
    with pytest.raises(LabelError, match=r"missing\.json"):
        labels.load_question(tmp_path / "missing.json")
    (tmp_path / "bad.json").write_text('{"name": "x"}')
    with pytest.raises(LabelError, match=r"bad\.json: options"):
        labels.load_question(tmp_path / "bad.json")


def test_a_picture_is_part_of_the_labels_checksum(tmp_path: Path) -> None:
    picture = tmp_path / "a.png"
    picture.write_bytes(PNG)
    path = written(tmp_path, item(1, evidence={"state": {}, "pictures": ["a.png"]}))

    before = labels.load(path, QUESTION)
    picture.write_bytes(PNG + b" changed")
    after = labels.load(path, QUESTION)

    assert before.sha256 == after.sha256
    assert before.pictures_sha256 != after.pictures_sha256


def test_a_line_that_is_not_utf_8_is_named(tmp_path: Path) -> None:
    path = written(tmp_path, item(1))
    path.write_bytes(path.read_bytes() + b"\xff\n")

    with pytest.raises(LabelError, match=r"labels\.jsonl line 2: not UTF-8"):
        labels.load(path, QUESTION)


def test_a_part_with_no_label_is_an_error(tmp_path: Path) -> None:
    # One unit is dealt to calibrate, and none to choose on.
    found = labels.load(written(tmp_path, item(1)), QUESTION)

    with pytest.raises(LabelError, match="no label in the choose part"):
        found.choose()
