"""The blind comparison's command, from hiding made-up outputs to its figures."""

import json
from pathlib import Path
from typing import Any

import pytest
from PIL import Image

from avikala_bench.blind import METHOD, offline
from avikala_bench.blind import __main__ as cli
from avikala_bench.datasets import Manifest


def _json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value))


def _made_up(tmp_path: Path) -> list[str]:
    pdfs = tmp_path / "pdfs" / "made_up"
    pdfs.mkdir(parents=True)
    for name in ("one", "two"):
        Image.new("RGB", (200, 300), "white").save(pdfs / f"{name}.pdf", "PDF")
        for converter in ("alpha", "beta"):
            output = tmp_path / converter / "made_up" / f"{name}.md"
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_text("made up")
    listed = tmp_path / "pages.txt"
    listed.write_text("made_up/one.pdf\nmade_up/two.pdf\n")
    return ["--pages", str(listed), "--pdfs", str(tmp_path / "pdfs")]


def test_the_committed_lists_pass_the_draw_s_check(
    capsys: pytest.CaptureFixture[str],
) -> None:
    cli.main(["draw", "--check"])

    assert json.loads(capsys.readouterr().out) == {"new25": 25}


def test_the_figures_come_from_the_key_content_and_findings(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    pages = _made_up(tmp_path)
    run = tmp_path / "run"
    outputs = [f"--output={name}={tmp_path / name}" for name in ("alpha", "beta")]
    cli.main(["hide", *pages, "--run", str(run), *outputs])
    key = json.loads((run / "key.json").read_text())
    readings: list[dict[str, Any]] = []
    for number, side in key["pages"].items():
        _json(run / "content" / f"{number}.json", {"page": number, "units": [{}, {}]})
        for letter, converter in side["outputs"].items():
            fault = {"kind": "missing", "cause": "c", "severity": "minor"}
            faults = [fault] if converter == "alpha" else []
            readings.append({"page": number, "output": letter, "faults": faults})
    _json(run / "findings" / "reader.json", {"reader": "made up", "settings": ""})
    _json(run / "findings" / "part1.json", readings[:2])
    _json(run / "findings" / "part2.json", readings[2:])
    capsys.readouterr()

    cli.main(["count", "--run", str(run), "--against", "beta", "--draws", "200"])

    figures = json.loads(capsys.readouterr().out)
    assert figures["losses"]["converters"]["alpha"]["per_100_pages"] == 100.0
    assert figures["losses"]["converters"]["alpha"]["content_units"] == 4
    assert figures["losses"]["differences"][0]["verdict"] == "worse"
    assert figures["reader"] == {"reader": "made up", "settings": ""}


def test_region_figures_come_from_the_scores_and_labels(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run = tmp_path / "run"
    _json(run / "index.json", {"01": "made_up/one.pdf"})
    region = {"page": "made_up/one.pdf", "type": "paragraph", "furniture": False}
    _json(run / "regions.json", [{"key": "made_up/one.pdf#1", **region}])
    _json(
        run / "scores.json",
        [{"key": "made_up/one.pdf#1", "score": 0.5, "score_seconds": 2.0}],
    )
    labels = {"page": "01", "regions": [{"i": 1, "v": "wrong"}], "outside": ["x"]}
    _json(run / "labels" / "part1.json", [labels])
    _json(run / "silent.json", [])

    cli.main(["count-regions", "--run", str(run), "--draws", "50"])

    figures = json.loads(capsys.readouterr().out)
    assert (figures["regions"], figures["wrong"]) == (1, 1)
    assert figures["outside_regions"] == {"losses": 1, "pages": 1}
    assert figures["seconds_per_region"] == {"score": 2.0}


def test_a_conversion_is_refused_if_the_network_is_not_blocked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def open_network() -> None:
        raise offline.OfflineError("open")

    monkeypatch.setattr(offline, "check_blocks", open_network)
    pages = _made_up(tmp_path)

    with pytest.raises(offline.OfflineError):
        cli.main(
            [
                "convert",
                *pages,
                f"--out={tmp_path / 'out'}",
                "--engine-url=http://127.0.0.1:1",
            ]
        )

    assert not (tmp_path / "out").exists()


def test_the_scorer_s_weights_are_pinned_by_commit_and_hash() -> None:
    held = json.loads((METHOD / "scorer-model.json").read_text())

    manifest = cli.scorer_manifest()

    assert isinstance(manifest, Manifest)
    assert (manifest.repository, manifest.revision) == (
        held["repository"],
        held["revision"],
    )
    assert len(manifest.files) == 2


def _reading(run: Path, name: str, lost: set[str]) -> str:
    """A made-up reading that finds converter ``alpha``'s unit u1 lost on the
    pages ``lost``."""
    folder = run / name
    key = json.loads((run / "key.json").read_text())["pages"]
    fault = {"units": ["u1"], "kind": "missing", "cause": "c", "severity": "minor"}
    readings = [
        {
            "page": number,
            "output": letter,
            "faults": [fault] if converter == "alpha" and number in lost else [],
        }
        for number, side in key.items()
        for letter, converter in side["outputs"].items()
    ]
    _json(folder / "reader.json", {"reader": name, "settings": ""})
    _json(folder / "all.json", readings)
    return str(folder)


def test_two_independent_readings_are_compared(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    pages = _made_up(tmp_path)
    run = tmp_path / "run"
    outputs = [f"--output={name}={tmp_path / name}" for name in ("alpha", "beta")]
    cli.main(["hide", *pages, "--run", str(run), *outputs])
    for number in ("01", "02"):
        units = [{"id": "u1"}, {"id": "u2"}]
        _json(run / "content" / f"{number}.json", {"page": number, "units": units})
    first = _reading(run, "first", {"01", "02"})
    second = _reading(run, "second", {"01"})
    capsys.readouterr()

    cli.main(
        ["agreement", "--run", str(run), "--findings", first, "--findings", second]
    )

    figures = json.loads(capsys.readouterr().out)
    assert figures["readers"] == ["first", "second"]
    # Four outputs, one judged differently: agreement 3 of 4.
    assert figures["has_a_loss"]["agreement_percent"] == 75.0
    assert figures["has_a_loss"]["kappa"] == 0.5
    assert figures["faulty_unit"]["judged"] == 8
    assert figures["faulty_unit"]["agreement_percent"] == 87.5
    assert figures["per_100_pages"] == {
        "alpha": [100.0, 50.0],
        "beta": [0.0, 0.0],
    }


def test_a_reading_that_does_not_say_who_read_is_refused(tmp_path: Path) -> None:
    _json(tmp_path / "key.json", {"seed": 1, "pages": {}})

    with pytest.raises(FileNotFoundError, match=r"reader\.json"):
        cli.main(["count", "--run", str(tmp_path)])


def test_no_region_drops_out_of_the_figures_unsaid(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    pdfs, parsed, run = tmp_path / "pdfs", tmp_path / "parsed", tmp_path / "run"
    (pdfs / "made_up").mkdir(parents=True)
    for name in ("one", "two"):
        Image.new("RGB", (200, 300), "white").save(
            pdfs / "made_up" / f"{name}.pdf", "PDF"
        )
    element: dict[str, Any] = {"type": "paragraph", "page": 1, "status": "succeeded"}
    boxes = ([0.1, 0.1, 0.9, 0.2], [0.1, 0.3, 0.9, 0.4], [0.1, 0.5, 0.9, 0.6])
    elements = [
        {**element, "id": f"e{n}", "reading_order": n, "bounding_box": box}
        for n, box in enumerate(boxes)
    ]
    elements[0]["text"] = "right"
    elements[1].update(status="failed", error={"message": "made up"})
    elements[2]["text"] = ""
    size = {"number": 1, "width": 200, "height": 300, "unit": "point"}
    result = {"schema_version": "1.0.0", "pages": [size], "markdown": "right"}
    _json(parsed / "made_up" / "one.result.json", {**result, "elements": elements})
    listed = tmp_path / "pages.txt"
    listed.write_text("made_up/one.pdf\nmade_up/two.pdf\n")
    cli.main(
        [
            "regions",
            f"--pages={listed}",
            f"--pdfs={pdfs}",
            f"--parsed={parsed}",
            f"--run={run}",
        ]
    )
    index = json.loads((run / "index.json").read_text())
    (number,) = index
    verdicts = [{"i": 1, "v": "right"}, {"i": 2, "v": "wrong"}]
    verdicts += [{"i": 3, "v": "wrong"}, {"i": 9, "v": "wrong"}]
    _json(run / "labels" / "a.json", [{"page": number, "regions": verdicts}])
    _json(run / "scores.json", [{"key": "made_up/one.pdf#1", "score": 0.9}])
    capsys.readouterr()

    cli.main(["count-regions", "--run", str(run), "--draws", "50"])

    figures = json.loads(capsys.readouterr().out)
    assert figures["regions"] == 1
    assert figures["wrong_not_scored"] == 2
    assert figures["left_out"] == {
        "not scored, labelled wrong": 2,
        "label with no region": 1,
    }
    assert figures["pages_with_no_result"] == 1
