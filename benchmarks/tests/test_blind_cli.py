"""The blind comparison's command, from hiding made-up outputs to its figures."""

import json
from pathlib import Path
from typing import Any

import pytest
from PIL import Image

from slm_ocr_bench.blind import METHOD, offline
from slm_ocr_bench.blind import __main__ as cli
from slm_ocr_bench.datasets import Manifest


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

    assert json.loads(capsys.readouterr().out) == {
        "build50": 50,
        "test150": 150,
        "read25": 25,
        "new25": 25,
    }


def test_the_figures_come_from_the_key_content_and_findings(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    pages = _made_up(tmp_path)
    run = tmp_path / "run"
    outputs = [f"--output={name}={tmp_path / name}" for name in ("alpha", "beta")]
    cli.main(["hide", *pages, "--run", str(run), *outputs])
    key = json.loads((run / "key.json").read_text())
    readings: list[dict[str, Any]] = []
    for number, side in key.items():
        _json(run / "content" / f"{number}.json", {"page": number, "units": [{}, {}]})
        for letter, converter in side["outputs"].items():
            fault = {"kind": "missing", "cause": "c", "severity": "minor"}
            faults = [fault] if converter == "alpha" else []
            readings.append({"page": number, "output": letter, "faults": faults})
    _json(run / "findings" / "part1.json", readings[:2])
    _json(run / "findings" / "part2.json", readings[2:])
    capsys.readouterr()

    cli.main(["count", "--run", str(run), "--against", "beta", "--draws", "200"])

    figures = json.loads(capsys.readouterr().out)
    assert figures["losses"]["converters"]["alpha"]["per_100_pages"] == 100.0
    assert figures["losses"]["converters"]["alpha"]["content_units"] == 4
    assert figures["losses"]["differences"][0]["verdict"] == "worse"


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
