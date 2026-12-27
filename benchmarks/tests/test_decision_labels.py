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


def read(path: Path) -> labels.Labels:
    """The labels of ``path``, dealt if they were not."""
    return labels.load(path, QUESTION, deal_if_missing=True)


def test_the_hand_made_labels_are_read_with_their_question(tmp_path: Path) -> None:
    question, checksum = labels.load_question(FIXTURES / "question.json")
    path = tmp_path / "labels.jsonl"
    path.write_bytes((FIXTURES / "labels.jsonl").read_bytes())
    found = labels.load(path, question, deal_if_missing=True)

    assert question.names == ("title", "running header")
    written_as = (FIXTURES / "question.json").read_bytes()
    assert checksum == hashlib.sha256(written_as).hexdigest()
    assert found.sha256 == hashlib.sha256(path.read_bytes()).hexdigest()
    first = found.choose()[0]
    assert set(first.evidence.fields()) == {"text", "from_the_top"}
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

    found = read(written(tmp_path, *lines))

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

    found = read(written(tmp_path, *lines))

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
        (item(2, evidence={"state": ""}), "no evidence"),
        (item(2, evidence={"state": 3}), "evidence.state"),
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
        read(written(tmp_path, item(1), line))


def test_a_file_with_no_labels_is_refused(tmp_path: Path) -> None:
    with pytest.raises(LabelError, match="no labels"):
        read(written(tmp_path))


def test_a_file_that_cannot_be_read_is_an_error(tmp_path: Path) -> None:
    with pytest.raises(LabelError, match=r"missing\.jsonl"):
        read(tmp_path / "missing.jsonl")
    with pytest.raises(LabelError, match=r"missing\.json"):
        labels.load_question(tmp_path / "missing.json")
    (tmp_path / "bad.json").write_text('{"name": "x"}')
    with pytest.raises(LabelError, match=r"bad\.json: options"):
        labels.load_question(tmp_path / "bad.json")


def test_a_picture_is_part_of_the_labels_checksum(tmp_path: Path) -> None:
    picture = tmp_path / "a.png"
    picture.write_bytes(PNG)
    path = written(tmp_path, item(1, evidence={"state": {}, "pictures": ["a.png"]}))

    before = read(path)
    picture.write_bytes(PNG + b" changed")
    after = read(path)

    assert before.sha256 == after.sha256
    assert before.pictures_sha256 != after.pictures_sha256


def test_a_line_that_is_not_utf_8_is_named(tmp_path: Path) -> None:
    path = written(tmp_path, item(1))
    path.write_bytes(path.read_bytes() + b"\xff\n")

    with pytest.raises(LabelError, match=r"labels\.jsonl line 2: not UTF-8"):
        read(path)


def test_a_part_with_no_label_is_an_error(tmp_path: Path) -> None:
    # One unit is dealt to calibrate, and none to choose on.
    found = read(written(tmp_path, item(1)))

    with pytest.raises(LabelError, match="no label in the choose part"):
        found.choose()


def parts_of(path: Path) -> Path:
    return path.with_name(f"{path.name}.parts.json")


def test_evidence_may_be_a_text(tmp_path: Path) -> None:
    lines = [
        item(n, group=f"page-{n}", evidence={"state": "a line"}) for n in range(10)
    ]

    found = read(written(tmp_path, *lines))

    assert {str(one.evidence.state) for one in found.choose()} == {"a line"}


def test_the_parts_are_dealt_once_and_kept_beside_the_labels(tmp_path: Path) -> None:
    lines = [item(n, group=f"page-{n}") for n in range(10)]
    path = written(tmp_path, *lines)

    first = read(path)
    kept = parts_of(path).read_bytes()

    assert json.loads(kept) == labels.deal([(f"page-{n}", "title") for n in range(10)])
    assert first.parts_sha256 == hashlib.sha256(kept).hexdigest()
    # Dealt once: the file is read, not written again, whatever the labels say.
    parts_of(path).write_bytes(kept + b"\n")
    assert read(path).parts_sha256 == hashlib.sha256(kept + b"\n").hexdigest()


def test_a_label_put_right_or_dropped_moves_no_unit(tmp_path: Path) -> None:
    lines = [item(n, group=f"page-{n}") for n in range(20)]
    path = written(tmp_path, *lines)
    before = {one.unit for one in read(path).choose()}

    # Another right answer would make a rare stratum, and dropping a label would
    # move the rounding, were the units dealt again.
    corrected = [{**lines[0], "answer": "running header"}, *lines[1:-1]]
    after = read(written(tmp_path, *corrected))

    assert {one.unit for one in after.choose()} == before - {"page-19"}


def test_units_the_file_lacks_are_dealt_among_themselves_and_none_moved(
    tmp_path: Path,
) -> None:
    first = [item(n, group=f"page-{n}") for n in range(20)]
    path = written(tmp_path, *first)
    read(path)
    before = json.loads(parts_of(path).read_bytes())

    later = [item(n, group=f"page-{n}") for n in range(20, 50)]
    found = read(written(tmp_path, *first, *later))

    after = json.loads(parts_of(path).read_bytes())
    assert {unit: after[unit] for unit in before} == before
    added = labels.deal([(f"page-{n}", "title") for n in range(20, 50)])
    assert {unit: part for unit, part in after.items() if unit not in before} == added
    assert [found.units_in(part) for part in ("choose", "calibrate", "test")] == [
        10,
        15,
        25,
    ]


def test_an_added_unit_is_dealt_in_the_stratum_of_its_rarest_answer(
    tmp_path: Path,
) -> None:
    first = [item(n, group=f"page-{n}") for n in range(10)]
    path = written(tmp_path, *first)
    read(path)
    # Rare over the whole file, though not among the units added.
    rare = [item(n, group=f"rare-{n}", answer="running header") for n in range(10, 13)]

    read(written(tmp_path, *first, *rare))

    after = json.loads(parts_of(path).read_bytes())
    assert sorted(after[f"rare-{n}"] for n in range(10, 13)) == [
        "calibrate",
        "choose",
        "test",
    ]


def test_only_choosing_deals_an_added_unit(tmp_path: Path) -> None:
    path = written(tmp_path, item(1))
    read(path)
    kept = parts_of(path).read_bytes()

    with pytest.raises(LabelError, match=r"'page-2' has no part.*choose"):
        labels.load(written(tmp_path, item(1), item(2)), QUESTION)
    assert parts_of(path).read_bytes() == kept


@pytest.mark.parametrize(
    ("kept", "why"),
    [
        ('{"page-1": "held back"}', "page-1.*no part"),
        ('{"gone": "held back"}', "gone.*no part"),
        ('["page-1"]', "parts.json"),
        ("not JSON", "parts.json"),
    ],
)
def test_a_parts_file_that_is_wrong_is_an_error(
    tmp_path: Path, kept: str, why: str
) -> None:
    path = written(tmp_path, item(1), item(2))
    parts_of(path).write_text(kept)

    with pytest.raises(LabelError, match=why):
        read(path)


def test_only_dealing_makes_the_parts_file(tmp_path: Path) -> None:
    path = written(tmp_path, item(1))

    with pytest.raises(LabelError, match=r"labels\.jsonl\.parts\.json.*choose"):
        labels.load(path, QUESTION)
    assert not parts_of(path).exists()
