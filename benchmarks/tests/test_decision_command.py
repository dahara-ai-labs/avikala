"""Tests of ``avikala-bench decide``: choose on one part and freeze, work out
the cut-off on the second, compare on the third, once."""

import hashlib
import json
import shutil
import sys
from pathlib import Path
from typing import Any

import pytest

from avikala_bench import cli
from decision_support import (
    BUILD,
    MODEL_FILE,
    QUESTION,
    answers,
    decision_server,
    in_process,
    props,
)
from engine_server_support import Answer, Asked, EngineServer, engine_server
from runner_support import head

FIXTURES = Path(__file__).parent / "fixtures" / "decisions"
# The documents of the hand-made labels that each part holds: four lines to
# choose on, six to calibrate on and ten to test on.
PARTS = {
    "choose": {"garden-notes", "bicycle-leaflet"},
    "calibrate": {"lighthouse-story", "allotment-rules", "recipe-book"},
    "test": {
        "ferry-guide",
        "choir-minutes",
        "chess-club",
        "teapot-manual",
        "museum-map",
    },
}


def probability_of_title(request: Any) -> float:
    top = request["state"]["from_the_top"]
    return 0.5 if top == "" else 0.97 if top >= 0.1 else 0.03


def by_the_top(request: Any) -> dict[str, object]:
    """Right on every hand-made label, unsure of an empty line, and a little
    moved by the order of the options, as a model that reads it is."""
    criteria = list(request["questions"]["title-or-header"]["criteria"])
    title = probability_of_title(request)
    title += 0.001 if criteria[0] == "running header" else 0
    return {"title": title, "running header": 1 - title}


def sorts_its_options(request: Any) -> dict[str, object]:
    """As llama-server does for some models: whatever order is sent, the model
    sees the options sorted by name, and here takes the first."""
    criteria = request["questions"]["title-or-header"]["criteria"]
    first, second = sorted(criteria)
    return {first: 0.99, second: 0.01}


def sure_of_nothing(request: Any) -> dict[str, object]:
    """Right like ``by_the_top``, but no surer than 0.85."""
    title = 0.85 if probability_of_title(request) > 0.5 else 0.15
    criteria = list(request["questions"]["title-or-header"]["criteria"])
    title += 0.001 if criteria[0] == "running header" else 0
    return {"title": title, "running header": 1 - title}


def sure_without_evidence(request: Any) -> dict[str, object]:
    """Right like ``by_the_top``, and just as sure of an empty line."""
    if request["state"]["from_the_top"] == "":
        return {"title": 0.97, "running header": 0.03}
    return by_the_top(request)


def mostly_wrong(request: Any) -> dict[str, object]:
    found = by_the_top(request)
    return {"title": found["running header"], "running header": found["title"]}


def follows_the_order(request: Any) -> dict[str, object]:
    first, second = request["questions"]["title-or-header"]["criteria"]
    return {first: 0.99, second: 0.01}


@pytest.fixture(autouse=True)
def in_a_committed_tree(monkeypatch: pytest.MonkeyPatch, repository: Path) -> None:
    monkeypatch.setattr(cli, "_REPOSITORY", repository)


class Bench:
    """One directory of labels, a question and what the commands write."""

    def __init__(self, directory: Path) -> None:
        self.directory = directory
        for name in ("question.json", "labels.jsonl"):
            shutil.copy(FIXTURES / name, directory / name)
        self.path(MODEL_FILE).write_bytes(b"not a model")

    def _engine(self, server: EngineServer) -> list[str]:
        model = str(self.path(MODEL_FILE))
        return ["--engine-url", server.base_url, "--model-file", model]

    def path(self, name: str) -> Path:
        return self.directory / name

    def run(self, step: str, *options: str, labels: str = "labels.jsonl") -> int:
        files = [
            "--question",
            str(self.path("question.json")),
            "--labels",
            str(self.path(labels)),
        ]
        return cli.main(["decide", step, *files, *options])

    def choose(self, server: EngineServer, *more: str, out: str = "choose.json") -> int:
        return self.run(
            "choose",
            "--rule",
            "decision_rules:by_length",
            *self._engine(server),
            "--model",
            "made-up",
            "--out",
            str(self.path(out)),
            *more,
        )

    def freeze(
        self, *more: str, chosen: str = "choose.json", out: str = "frozen.json"
    ) -> int:
        return self.run(
            "freeze",
            "--chosen",
            str(self.path(chosen)),
            "--out",
            str(self.path(out)),
            *more,
        )

    def calibrate(
        self,
        server: EngineServer,
        *more: str,
        frozen: str = "frozen.json",
        out: str = "calibrate.json",
        labels: str = "labels.jsonl",
        trial: bool = True,
    ) -> int:
        """``trial``, as the hand-made labels are too few to be tested."""
        return self.run(
            "calibrate",
            "--frozen",
            str(self.path(frozen)),
            *self._engine(server),
            "--out",
            str(self.path(out)),
            *(["--trial"] if trial else []),
            *more,
            labels=labels,
        )

    def test(
        self,
        server: EngineServer,
        *more: str,
        frozen: str = "frozen.json",
        calibration: str = "calibrate.json",
        out: str = "test.json",
        labels: str = "labels.jsonl",
        trial: bool = True,
    ) -> int:
        return self.run(
            "test",
            "--frozen",
            str(self.path(frozen)),
            "--calibration",
            str(self.path(calibration)),
            *self._engine(server),
            "--out",
            str(self.path(out)),
            *(["--trial"] if trial else []),
            *more,
            labels=labels,
        )

    def up_to_the_test(self, server: EngineServer, *, trial: bool = True) -> None:
        assert self.choose(server) == 0
        assert self.freeze() == 0
        assert self.calibrate(server, trial=trial) == 0

    def another_frozen(self, server: EngineServer) -> None:
        """A second decider, with the options the other way round, frozen as
        ``second-frozen.json``."""
        order = ["--order", "running header,title"]
        assert self.choose(server, *order, out="second.json") == 0
        assert self.freeze(chosen="second.json", out="second-frozen.json") == 0

    def read(self, name: str) -> Any:
        return json.loads(self.path(name).read_text())


@pytest.fixture
def bench(tmp_path: Path) -> Bench:
    directory = tmp_path / "labels"
    directory.mkdir()
    return Bench(directory)


def lines_asked(requests: list[Asked]) -> set[str]:
    return {asked.json()["state"]["text"] for asked in requests}


def texts_of(part: str) -> set[str]:
    rows = (FIXTURES / "labels.jsonl").read_text().splitlines()
    return {
        row["evidence"]["state"]["text"]
        for row in map(json.loads, rows)
        if row["group"] in PARTS[part]
    }


def generated(
    bench: Bench, count: int, *, answers_in_turn: list[str], a_unit: int = 1
) -> None:
    """``count`` made-up labels, ``a_unit`` of them to a unit, that
    ``by_the_top`` gets right."""
    rows = [
        {
            "id": f"i{n}",
            "group": f"page-{n // a_unit}",
            "question": QUESTION.name,
            "options": list(QUESTION.names),
            "evidence": {
                "state": {
                    "text": f"line {n}",
                    "from_the_top": 0.5 if answer == "title" else 0.05,
                }
            },
            "answer": answer,
            "source": "made up",
        }
        for n in range(count)
        for answer in [answers_in_turn[n % len(answers_in_turn)]]
    ]
    bench.path("labels.jsonl").write_text(
        "".join(json.dumps(row) + "\n" for row in rows)
    )


def test_choose_gives_the_figures_of_the_choosing_part_alone(
    bench: Bench, repository: Path, tmp_path: Path
) -> None:
    with decision_server(by_the_top) as server:
        more = ["--model-revision", "0123abc", "--engine-args=-c 4096"]
        assert bench.choose(server, *more) == 0

    # Nothing of the other parts is asked, not even as another item's evidence.
    assert lines_asked(server.completions) == texts_of("choose") | {""}
    found = bench.read("choose.json")
    assert (found["step"], found["items"], found["units"]) == ("choose", 4, 2)
    # Pages chosen on are kept by name (C367).
    assert found["unit_names"] == ["bicycle-leaflet", "garden-notes"]
    # The rule is right on one of the four, the model on all.
    assert found["figures"]["rule"]["right"]["value"] == 0.25
    assert found["figures"]["model"]["right"]["value"] == 1.0
    assert found["difference"]["value"] == 0.75
    assert found["figures"]["model"]["by_option"]["title"] == {
        "right": 2,
        "answers": 2,
    }
    # The rule gives no probability, so no figure that needs one.
    rule = found["figures"]["rule"]
    assert (rule["brier"], rule["calibration_error"], rule["confidently_wrong"]) == (
        None,
        None,
        None,
    )
    model = found["figures"]["model"]
    assert model["brier"]["value"] == pytest.approx(2 * 0.03**2)
    assert model["calibration_error"]["value"] == pytest.approx(0.03)
    assert model["confidently_wrong"]["status"] == "not shown"
    assert model["seconds"]["median"]["value"] > 0
    assert model["seconds"]["median"]["low"] <= model["seconds"]["median"]["high"]
    # No cut-off is worked out on the choosing part.
    assert model["at_cut_off"] is None
    assert found["stress"]["stays_in"] is True
    # What it takes to run it again.
    labels_file = bench.path("labels.jsonl").read_bytes()
    assert found["labels_sha256"] == hashlib.sha256(labels_file).hexdigest()
    assert found["labelled"] == {
        "labels": 20,
        "units": 10,
        "answers": {"title": 10, "running header": 10},
        "enough": False,
    }
    settings = found["model"].pop("engine_settings_sha256")
    assert len(settings) == 64
    assert found["model"] == {
        "name": "made-up",
        "files": [
            {
                "name": MODEL_FILE,
                "sha256": hashlib.sha256(b"not a model").hexdigest(),
            }
        ],
        "engine_build": BUILD,
        "engine_model": MODEL_FILE,
        "engine_args": "-c 4096",
    }
    parts = bench.path("labels.jsonl.parts.json").read_bytes()
    assert found["parts_sha256"] == hashlib.sha256(parts).hexdigest()
    assert found["model_revision"] == "0123abc"
    assert found["rule"]["name"] == "decision_rules:by_length"
    assert (found["wording"], found["instructions"]) == (
        "plain",
        "Is this line a title or a running header?",
    )
    assert found["orders"] == [["title", "running header"]]
    assert (found["seed"], found["bootstrap_resamples"]) == (20261227, 10_000)
    assert found["commit"] == head(repository)
    assert set(found["versions"]) == {"avikala-bench", "numpy"}
    # The hardware the times were taken on, and never the machine's name (C362).
    assert {"architecture", "operating_system"} <= set(found["machine"])
    for written in bench.directory.iterdir():
        text = written.read_text()
        assert str(tmp_path) not in text
        assert str(Path.home()) not in text
        assert "127.0.0.1" not in text


def test_the_same_command_gives_the_same_figures_again(bench: Bench) -> None:
    with decision_server(by_the_top) as server:
        assert bench.choose(server) == 0
        first, asked = bench.path("choose.json").read_bytes(), server.served
        assert bench.choose(server) == 0

    assert bench.path("choose.json").read_bytes() == first
    # Every answer was kept, so nothing was asked twice.
    assert server.served == asked
    # Four items: as they are, in the other wording and in the other order, and
    # one empty line. Another item's evidence is a request already made.
    assert asked == 13


def test_a_stopped_run_goes_on_where_it_was(
    bench: Bench, capsys: pytest.CaptureFixture[str]
) -> None:
    failing = True
    answer = answers(by_the_top)

    def stops_after_four(number: int, asked: Asked) -> Answer:
        if failing and number >= 4:
            return (503, {}, "shutting down")
        return answer(number, asked)

    with engine_server(stops_after_four, get=props()) as server:
        assert bench.choose(server) == 1
        assert "status 503" in capsys.readouterr().err
        assert not bench.path("choose.json").exists()
        failing, before = False, server.served
        assert bench.choose(server) == 0

    # Of the 13, the 4 answered are not asked again.
    assert server.served - before == 9


def test_a_torn_last_answer_is_asked_again(bench: Bench) -> None:
    with decision_server(by_the_top) as server:
        assert bench.choose(server) == 0
        kept = bench.path("choose.json.answers.jsonl")
        kept.write_bytes(kept.read_bytes()[:-20])
        before = server.served
        assert bench.choose(server) == 0
        assert bench.choose(server) == 0

    assert server.served - before == 1


def test_an_answers_file_that_is_damaged_is_refused(
    bench: Bench, capsys: pytest.CaptureFixture[str]
) -> None:
    bench.path("kept.jsonl").write_text("{}\n")

    with decision_server(by_the_top) as server:
        assert bench.choose(server, "--answers", str(bench.path("kept.jsonl"))) == 1

    assert "kept.jsonl line 1" in capsys.readouterr().err


def test_calibrate_reads_the_calibration_part_alone(bench: Bench) -> None:
    with decision_server(by_the_top) as server:
        assert bench.choose(server) == 0
        assert bench.freeze() == 0
        before = server.served
        assert bench.calibrate(server) == 0
        asked = server.completions[before:]

    assert lines_asked(asked) == texts_of("calibrate")
    assert len(asked) == 6
    found = bench.read("calibrate.json")
    assert (found["step"], found["items"], found["units"]) == ("calibrate", 6, 3)
    assert found["unit_names"] == sorted(PARTS["calibrate"])
    frozen = bench.path("frozen.json").read_bytes()
    assert found["frozen_sha256"] == hashlib.sha256(frozen).hexdigest()
    # Three pages cannot show an error under 5 %, and the rule states no score.
    assert found["cut_offs"] == {}
    assert found["why_no_cut_off"] == {
        "rule": "no score",
        "model": "too few labels",
    }
    assert (found["again"], found["trial"]) == (False, True)
    assert found["cut_offs_guaranteed"] is True


def test_the_frozen_decider_is_compared_on_the_test_part_once(
    bench: Bench, capsys: pytest.CaptureFixture[str]
) -> None:
    with decision_server(by_the_top) as server:
        bench.up_to_the_test(server)
        before = server.served
        assert bench.test(server) == 0
        asked = server.completions[before:]
        said = capsys.readouterr().err
        assert bench.test(server, out="again.json") == 1
        refused = capsys.readouterr().err
        assert bench.test(server, "--again") == 0

    assert lines_asked(asked) == texts_of("test")
    assert len(asked) == 10
    frozen = bench.read("frozen.json")
    assert (frozen["stress_passed"], frozen["despite_stress"]) == (True, False)
    found = bench.read("test.json")
    # What it takes to run it again stands in the output itself.
    assert found["frozen"] == frozen
    assert bench.read("calibrate.json")["frozen"] == frozen
    assert (found["step"], found["items"], found["units"]) == ("test", 10, 5)
    # The rule is right on 5 of the 10 lines of the test part.
    assert found["figures"]["rule"]["right"]["value"] == 0.5
    assert found["difference"]["value"] == 0.5
    assert found["difference"]["low"] > 0
    # Right more often, but a trial on too few labels tests nothing.
    assert found["verdict"] == {
        "status": "not tested",
        "right_more_often": True,
        "confidently_wrong": "not shown",
        "stress_passed": True,
        "labels_enough": False,
        "unanswered": {"rule": 0, "model": 0},
        "model_takes_the_rule_s_place": None,
    }
    assert "not tested: too few labels" in said
    assert "already compared" in refused
    assert not bench.path("again.json").exists()
    # The second look says what it is, from the answers already kept.
    assert (found["again"], found["earlier_comparisons"]) == (True, 1)
    assert server.served == before + 10


def test_the_first_comparison_says_that_it_is_the_first(bench: Bench) -> None:
    with decision_server(by_the_top) as server:
        bench.up_to_the_test(server)
        assert bench.test(server) == 0

    found = bench.read("test.json")
    assert (found["again"], found["earlier_comparisons"]) == (False, 0)


def test_another_decider_does_not_open_a_part_again(
    bench: Bench, capsys: pytest.CaptureFixture[str]
) -> None:
    with decision_server(by_the_top) as server:
        bench.up_to_the_test(server)
        bench.another_frozen(server)

        def calibrate_the_second(*more: str) -> int:
            return bench.calibrate(
                server, *more, frozen="second-frozen.json", out="b.json"
            )

        capsys.readouterr()
        # Choosing again after a look at the calibration part voids the
        # guarantee of its cut-off.
        assert calibrate_the_second() == 1
        assert "calibrate part" in capsys.readouterr().err
        assert calibrate_the_second("--again") == 0
        assert "without a guarantee" in capsys.readouterr().err
        # The first pair again stays as it was.
        assert bench.calibrate(server) == 0
        assert "without a guarantee" not in capsys.readouterr().err
        assert bench.test(server) == 0
        capsys.readouterr()
        assert (
            bench.test(
                server,
                frozen="second-frozen.json",
                calibration="b.json",
                out="c.json",
            )
            == 1
        )

    assert "already compared" in capsys.readouterr().err
    assert bench.read("calibrate.json")["cut_offs_guaranteed"] is True
    assert bench.read("b.json")["cut_offs_guaranteed"] is False


def test_a_second_comparison_by_another_pair_is_exploratory(
    bench: Bench,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    generated(bench, 600, answers_in_turn=["title", "running header"])
    wrong = in_process(monkeypatch, mostly_wrong)
    bench.up_to_the_test(wrong, trial=False)
    assert bench.test(wrong, trial=False) == 0

    server = in_process(monkeypatch, by_the_top)
    bench.another_frozen(server)
    assert (
        bench.calibrate(
            server, "--again", frozen="second-frozen.json", out="b.json", trial=False
        )
        == 0
    )
    capsys.readouterr()
    assert (
        bench.test(
            server,
            "--again",
            frozen="second-frozen.json",
            calibration="b.json",
            out="c.json",
            trial=False,
        )
        == 0
    )

    assert bench.read("test.json")["verdict"]["status"] == "compared"
    found = bench.read("c.json")
    assert found["verdict"]["status"] == "exploratory"
    assert found["verdict"]["right_more_often"] is True
    assert found["verdict"]["model_takes_the_rule_s_place"] is None
    assert found["cut_offs_guaranteed"] is False
    assert found["figures"]["model"]["at_cut_off"]["guaranteed"] is False
    said = capsys.readouterr().err
    assert "exploratory" in said
    assert "without a guarantee" in said
    assert "takes the rule's place" not in said


@pytest.mark.parametrize("step", ["calibrate", "test"])
def test_a_copy_of_the_labels_is_no_fresh_part(
    bench: Bench, step: str, capsys: pytest.CaptureFixture[str]
) -> None:
    with decision_server(by_the_top) as server:
        bench.up_to_the_test(server)
        assert bench.test(server) == 0
        for name in ("labels.jsonl", "labels.jsonl.parts.json"):
            copy = name.replace("labels", "labels-v2")
            shutil.copy(bench.path(name), bench.path(copy))
        capsys.readouterr()
        outcome = getattr(bench, step)(server, labels="labels-v2.jsonl")

    # A calibration worked out again by the same pair is no new look; a second
    # comparison is.
    assert outcome == (0 if step == "calibrate" else 1)
    if step == "test":
        assert "already compared" in capsys.readouterr().err


def test_corrected_labels_do_not_give_a_fresh_calibration(
    bench: Bench, capsys: pytest.CaptureFixture[str]
) -> None:
    with decision_server(by_the_top) as server:
        bench.up_to_the_test(server)
        path = bench.path("labels.jsonl")
        path.write_text(path.read_text().replace("Plum jam", "Plum jelly"))
        assert bench.choose(server, out="second.json") == 0
        assert bench.freeze(chosen="second.json", out="second-frozen.json") == 0
        capsys.readouterr()
        assert bench.calibrate(server, frozen="second-frozen.json", out="b.json") == 1

    assert "another frozen file" in capsys.readouterr().err


def test_the_same_decider_may_be_calibrated_again(bench: Bench) -> None:
    with decision_server(by_the_top) as server:
        bench.up_to_the_test(server)
        first = bench.path("calibrate.json").read_bytes()
        assert bench.calibrate(server) == 0

    assert bench.path("calibrate.json").read_bytes() == first


def test_a_comparison_that_stopped_goes_on_with_the_same_decider_only(
    bench: Bench, capsys: pytest.CaptureFixture[str]
) -> None:
    failing = False
    answer = answers(by_the_top)

    def may_fail(number: int, asked: Asked) -> Answer:
        return (503, {}, "") if failing else answer(number, asked)

    with engine_server(may_fail, get=props()) as server:
        bench.up_to_the_test(server)
        bench.another_frozen(server)
        assert (
            bench.calibrate(
                server, "--again", frozen="second-frozen.json", out="b.json"
            )
            == 0
        )
        failing = True
        assert bench.test(server) == 1
        failing = False
        capsys.readouterr()
        assert (
            bench.test(server, frozen="second-frozen.json", calibration="b.json") == 1
        )
        assert "opened" in capsys.readouterr().err
        assert bench.test(server) == 0


def test_a_record_of_openings_that_cannot_be_read_gives_no_leave(
    bench: Bench, capsys: pytest.CaptureFixture[str]
) -> None:
    with decision_server(by_the_top) as server:
        assert bench.choose(server) == 0
        assert bench.freeze() == 0
        bench.path("opened.jsonl").write_text("torn")
        before = server.served
        for step in (bench.calibrate, bench.choose):
            capsys.readouterr()
            assert step(server) == 1
            assert "cannot be read" in capsys.readouterr().err

    assert server.served == before


def test_the_test_takes_the_calibration_of_the_same_decider(
    bench: Bench, capsys: pytest.CaptureFixture[str]
) -> None:
    with decision_server(by_the_top) as server:
        bench.up_to_the_test(server)
        bench.another_frozen(server)
        capsys.readouterr()
        assert bench.test(server, frozen="second-frozen.json") == 1
        assert "calibration of another" in capsys.readouterr().err
        assert bench.test(server, calibration="choose.json") == 1

    assert "choose.json" in capsys.readouterr().err


def test_a_model_that_follows_the_order_is_not_frozen_without_saying_so(
    bench: Bench, capsys: pytest.CaptureFixture[str]
) -> None:
    with decision_server(follows_the_order) as server:
        assert bench.choose(server) == 0

    stress = bench.read("choose.json")["stress"]
    assert (stress["another_order"]["result"], stress["stays_in"]) == ("failed", False)
    assert bench.freeze() == 1
    assert "stress" in capsys.readouterr().err
    assert not bench.path("frozen.json").exists()
    assert bench.freeze("--despite-stress") == 0
    frozen = bench.read("frozen.json")
    assert (frozen["stress_passed"], frozen["despite_stress"]) == (False, True)


def test_a_target_under_5_percent_needs_300_units_to_calibrate_on(
    bench: Bench, capsys: pytest.CaptureFixture[str]
) -> None:
    path = bench.path("question.json")
    path.write_text(path.read_text().replace("0.05", "0.02"))

    with decision_server(by_the_top) as server:
        assert bench.choose(server) == 0

    assert bench.freeze() == 1
    assert "300" in capsys.readouterr().err


@pytest.mark.parametrize("step", ["calibrate", "test"])
def test_other_labels_open_no_part(
    bench: Bench, step: str, capsys: pytest.CaptureFixture[str]
) -> None:
    with decision_server(by_the_top) as server:
        bench.up_to_the_test(server)
        path = bench.path("labels.jsonl")
        path.write_text(path.read_text().replace("Plum jam", "Plum jelly"))
        before = server.served
        assert getattr(bench, step)(server) == 1

    assert "other labels" in capsys.readouterr().err
    assert server.served == before
    # Freezing again does not take what was chosen on the old labels either.
    assert bench.freeze() == 1
    assert "labels" in capsys.readouterr().err


def test_another_question_opens_no_part(
    bench: Bench, capsys: pytest.CaptureFixture[str]
) -> None:
    with decision_server(by_the_top) as server:
        assert bench.choose(server) == 0
        assert bench.freeze() == 0
        path = bench.path("question.json")
        path.write_text(path.read_text().replace("Is this line", "Is that line"))
        assert bench.calibrate(server) == 1

    assert "question" in capsys.readouterr().err
    assert bench.freeze() == 1


@pytest.mark.parametrize(
    ("changed", "more"),
    [
        ({"build": "b9999-9999999"}, []),
        ({"default_generation_settings": {"n_ctx": 512}}, []),
        ({}, ["--engine-args=-c 8192"]),
    ],
)
def test_another_engine_or_set_up_opens_no_part(
    bench: Bench,
    changed: dict[str, Any],
    more: list[str],
    capsys: pytest.CaptureFixture[str],
) -> None:
    with decision_server(by_the_top) as server:
        assert bench.choose(server) == 0
        assert bench.freeze() == 0

    with decision_server(by_the_top, **changed) as server:
        assert bench.calibrate(server, *more) == 1

    assert "model or engine" in capsys.readouterr().err
    assert server.served == 0


def test_the_model_file_must_be_the_one_the_engine_serves(
    bench: Bench, capsys: pytest.CaptureFixture[str]
) -> None:
    with decision_server(by_the_top, build=BUILD) as server:
        bench.path(MODEL_FILE).rename(bench.path("another.gguf"))
        assert (
            bench.run(
                "choose",
                "--rule",
                "decision_rules:by_length",
                "--model",
                "made-up",
                "--engine-url",
                server.base_url,
                "--model-file",
                str(bench.path("another.gguf")),
                "--out",
                str(bench.path("choose.json")),
            )
            == 1
        )

    assert f"serves {MODEL_FILE}" in capsys.readouterr().err
    assert server.served == 0


@pytest.mark.parametrize("step", ["choose", "calibrate", "test"])
def test_a_step_with_an_engine_needs_a_model_file(
    step: str, capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(SystemExit):
        cli.main(["decide", step])

    assert "--model-file" in capsys.readouterr().err


def test_a_rule_changed_after_the_freeze_opens_no_part(
    bench: Bench,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    rule = tmp_path / "changing_rule.py"
    rule.write_text("def rule(question, evidence):\n    return 'title'\n")
    monkeypatch.syspath_prepend(str(tmp_path))  # pyright: ignore[reportUnknownMemberType]
    monkeypatch.delitem(sys.modules, "changing_rule", raising=False)

    with decision_server(by_the_top) as server:
        assert bench.choose(server, "--rule", "changing_rule:rule") == 0
        assert bench.freeze() == 0
        rule.write_text(rule.read_text() + "# another limit\n")
        assert bench.calibrate(server) == 1

    assert "rule" in capsys.readouterr().err


@pytest.mark.parametrize("step", ["choose", "calibrate", "test"])
def test_a_tree_with_uncommitted_changes_is_refused(
    bench: Bench, repository: Path, step: str, capsys: pytest.CaptureFixture[str]
) -> None:
    with decision_server(by_the_top) as server:
        bench.up_to_the_test(server)
        (repository / "code.py").write_text("changed\n")
        assert getattr(bench, step)(server) == 1

    assert "uncommitted" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("more", "why"),
    [
        (["--rule", "decision_rules"], "module:function"),
        (["--rule", "no_such_module:rule"], "no_such_module"),
        (["--rule", "decision_rules:missing"], "missing"),
        (["--rule", "decision_rules:__doc__"], "not a function"),
        (["--rule", "math:floor"], "cannot be loaded"),
        (["--wording", "missing"], "no wording"),
        (["--other-wording", "plain"], "no wording but"),
        (["--order", "title"], "every option once"),
        (["--engine-url", "http://example.test"], "on this machine"),
        (["--model-file", "missing.gguf"], "missing.gguf"),
    ],
)
def test_a_command_that_cannot_run_says_why(
    bench: Bench,
    more: list[str],
    why: str,
    capsys: pytest.CaptureFixture[str],
) -> None:
    with decision_server(by_the_top) as server:
        assert bench.choose(server, *more) == 1

    said = capsys.readouterr().err
    assert why in said
    assert "avikala-bench decide: error:" in said
    assert server.served == 0


def test_a_label_that_is_wrong_is_named(
    bench: Bench, capsys: pytest.CaptureFixture[str]
) -> None:
    with bench.path("labels.jsonl").open("a") as file:
        file.write("{}\n")

    with decision_server(by_the_top) as server:
        assert bench.choose(server) == 1

    assert "labels.jsonl line 21:" in capsys.readouterr().err


def test_the_model_s_revision_is_carried_to_every_later_output(bench: Bench) -> None:
    with decision_server(by_the_top) as server:
        assert bench.choose(server, "--model-revision", "0123abc") == 0
        assert bench.freeze() == 0
        assert bench.calibrate(server) == 0
        assert bench.test(server) == 0

    assert bench.read("test.json")["frozen"]["model_revision"] == "0123abc"


def refuses(line: str) -> Any:
    """A stand-in that refuses the request whose text is ``line``."""
    answer = answers(by_the_top)

    def one(number: int, asked: Asked) -> Answer:
        if asked.json()["state"]["text"] == line:
            return (400, {}, "the request exceeds the context size")
        return answer(number, asked)

    return one


def test_an_item_the_engine_refuses_counts_as_wrong_and_is_named(
    bench: Bench, capsys: pytest.CaptureFixture[str]
) -> None:
    with engine_server(refuses("Plum jam"), get=props()) as server:
        bench.up_to_the_test(server)
        capsys.readouterr()
        assert bench.test(server) == 0

    calibrated = bench.read("calibrate.json")["figures"]["model"]
    assert calibrated["unanswered"] == {"count": 1, "ids": ["recipe-book-1"]}
    assert calibrated["right"]["value"] == pytest.approx(5 / 6)
    # "Plum jam" is in the calibration part; the test part has none refused.
    assert bench.read("test.json")["verdict"]["unanswered"] == {
        "rule": 0,
        "model": 0,
    }


def test_a_refused_item_of_the_test_part_is_in_the_verdict(
    bench: Bench, capsys: pytest.CaptureFixture[str]
) -> None:
    with engine_server(refuses("Summer crossings"), get=props()) as server:
        bench.up_to_the_test(server)
        capsys.readouterr()
        assert bench.test(server) == 0

    found = bench.read("test.json")
    assert found["items"] == 10
    model = found["figures"]["model"]
    assert model["unanswered"] == {"count": 1, "ids": ["ferry-guide-1"]}
    assert model["right"]["value"] == 0.9
    # Never confident, and in every figure: its Brier score is that of a toss
    # that lost.
    assert model["confidently_wrong"]["answers"] == 9
    assert model["brier"]["value"] == pytest.approx((9 * 2 * 0.03**2 + 0.5) / 10)
    assert found["figures"]["rule"]["unanswered"] == {"count": 0, "ids": []}
    assert found["verdict"]["unanswered"] == {"rule": 0, "model": 1}
    assert "the engine refused 1 item" in capsys.readouterr().err


def test_an_engine_that_refuses_every_item_stops_the_step(
    bench: Bench, capsys: pytest.CaptureFixture[str]
) -> None:
    def refuse_all(number: int, asked: Asked) -> Answer:
        return (400, {}, "criteria must be 0 and 1")

    with engine_server(refuse_all, get=props()) as server:
        assert bench.choose(server) == 1

    said = capsys.readouterr().err
    assert "refused every item: status 400: criteria must be 0 and 1" in said
    assert not bench.path("choose.json").exists()


@pytest.mark.parametrize("step", ["calibrate", "test"])
def test_too_few_labels_open_no_part_without_a_trial(
    bench: Bench, step: str, capsys: pytest.CaptureFixture[str]
) -> None:
    with decision_server(by_the_top) as server:
        assert bench.choose(server) == 0
        assert bench.freeze() == 0
        if step == "test":
            assert bench.calibrate(server) == 0
        record = bench.path("opened.jsonl")
        before = record.read_bytes() if record.exists() else None
        asked = server.served
        assert getattr(bench, step)(server, trial=False) == 1

    assert "not tested: too few labels" in capsys.readouterr().err
    assert server.served == asked
    assert (record.read_bytes() if record.exists() else None) == before


def test_a_calibration_takes_one_answer_a_unit(
    bench: Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    # 150 units of five items: the calibration part has 225 answers, enough to
    # show 5 %, from 45 units, too few to.
    generated(bench, 750, answers_in_turn=["title"], a_unit=5)
    server = in_process(monkeypatch, by_the_top)

    assert bench.choose(server) == 0
    assert bench.freeze("--despite-stress") == 0
    assert bench.calibrate(server) == 0

    found = bench.read("calibrate.json")
    assert (found["items"], found["units"]) == (225, 45)
    assert found["cut_offs"] == {}
    assert found["why_no_cut_off"]["model"] == "too few labels"


def compared(
    bench: Bench, server: EngineServer, *more: str, trial: bool = False
) -> Any:
    """The verdict on the stand-in's model, through every step."""
    assert bench.choose(server) == 0
    assert bench.freeze(*more) == 0
    assert bench.calibrate(server, trial=trial) == 0
    assert bench.test(server, trial=trial) == 0
    return bench.read("test.json")["verdict"]


# Each of the next three lacks one condition and has all the others.


def test_a_model_that_failed_a_stress_check_does_not_take_the_place(
    bench: Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    generated(bench, 600, answers_in_turn=["title", "running header"])
    server = in_process(monkeypatch, sure_without_evidence)

    verdict = compared(bench, server, "--despite-stress")

    assert (verdict["status"], verdict["stress_passed"]) == ("compared", False)
    assert (verdict["right_more_often"], verdict["confidently_wrong"]) == (True, "held")
    assert verdict["model_takes_the_rule_s_place"] is False


def test_a_claim_that_is_not_shown_does_not_take_the_place(
    bench: Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    generated(bench, 600, answers_in_turn=["title", "running header"])

    verdict = compared(bench, in_process(monkeypatch, sure_of_nothing))

    assert (verdict["status"], verdict["stress_passed"]) == ("compared", True)
    assert verdict["right_more_often"] is True
    assert verdict["confidently_wrong"] == "not shown"
    assert verdict["model_takes_the_rule_s_place"] is False


@pytest.mark.parametrize(
    ("count", "answers_in_turn", "a_unit"),
    [
        # Each lacks one minimum: 600 labels, 400 units, or 60 of each answer.
        (599, ["title", "running header"], 1),
        (600, ["title", "running header"], 2),
        (600, ["title"] * 541 + ["running header"] * 59, 1),
    ],
    ids=["labels", "units", "of-an-answer"],
)
def test_too_few_labels_are_not_tested(
    bench: Bench,
    monkeypatch: pytest.MonkeyPatch,
    count: int,
    answers_in_turn: list[str],
    a_unit: int,
) -> None:
    generated(bench, count, answers_in_turn=answers_in_turn, a_unit=a_unit)

    verdict = compared(bench, in_process(monkeypatch, by_the_top), trial=True)

    assert (verdict["status"], verdict["labels_enough"]) == ("not tested", False)
    assert verdict["model_takes_the_rule_s_place"] is None


def test_a_model_whose_engine_sorts_the_options_is_not_checked_for_order(
    bench: Bench, capsys: pytest.CaptureFixture[str]
) -> None:
    with decision_server(sorts_its_options) as server:
        assert bench.choose(server) == 0

    order = bench.read("choose.json")["stress"]["another_order"]
    assert order["result"] == "fixed by the engine"
    assert "ignores the order" in order["note"]
    assert "fixed by the engine" in capsys.readouterr().err


def test_a_model_without_instructions_is_frozen_without_saying_more(
    bench: Bench,
) -> None:
    path = bench.path("question.json")
    question = json.loads(path.read_text())
    question["wordings"] = {"bare": None}
    path.write_text(json.dumps(question))

    with decision_server(by_the_top) as server:
        assert bench.choose(server) == 0

    stress = bench.read("choose.json")["stress"]
    assert stress["another_wording"]["result"] == "takes no instructions"
    assert bench.freeze() == 0


def test_a_sound_model_on_enough_labels_takes_the_rule_s_place(
    bench: Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The fewest labels and units a decision can be tested on.
    generated(bench, 600, answers_in_turn=["title", "running header"])
    server = in_process(monkeypatch, by_the_top)

    bench.up_to_the_test(server, trial=False)
    assert bench.test(server, trial=False) == 0

    calibrated = bench.read("calibrate.json")
    assert calibrated["cut_offs"] == {"model": 0.6}
    assert calibrated["why_no_cut_off"] == {"rule": "no score"}
    found = bench.read("test.json")
    assert (found["items"], found["units"]) == (300, 300)
    held = found["figures"]["model"]["at_cut_off"]
    assert (held["cut_off"], held["answers"], held["wrong"]) == (0.6, 300, 0)
    assert held["guaranteed"] is True
    assert held["upper_95"] == pytest.approx(1 - 0.05 ** (1 / 300))
    assert found["figures"]["rule"]["at_cut_off"] is None
    assert found["verdict"] == {
        "status": "compared",
        "right_more_often": True,
        "confidently_wrong": "held",
        "stress_passed": True,
        "labels_enough": True,
        "unanswered": {"rule": 0, "model": 0},
        "model_takes_the_rule_s_place": True,
    }


def test_a_rule_that_states_a_score_gets_a_cut_off_of_its_own(
    bench: Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    generated(bench, 300, answers_in_turn=["title"])
    rule = ["--rule", "decision_rules:always_a_title"]
    server = in_process(monkeypatch, by_the_top)

    assert bench.choose(server, *rule) == 0
    # Every item has the same right answer, so none has another's evidence.
    assert bench.freeze("--despite-stress") == 0
    assert bench.calibrate(server) == 0

    found = bench.read("calibrate.json")
    # The lowest cut-off under both the score and the model's probability.
    assert found["cut_offs"] == {"rule": 0.6, "model": 0.6}
    assert found["figures"]["rule"]["calibration_error"]["value"] == 0.25
    # A score is no probability for each option.
    assert found["figures"]["rule"]["brier"] is None


@pytest.mark.parametrize("step", ["choose", "freeze", "calibrate", "test"])
def test_each_step_has_its_help(step: str, capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as stopped:
        cli.main(["decide", step, "--help"])

    assert stopped.value.code == 0
    assert "--labels" in capsys.readouterr().out


def swap_two_units(bench: Bench) -> None:
    """Move one unit from the calibration part to the test part, and one back."""
    path = bench.path("labels.jsonl.parts.json")
    parts = json.loads(path.read_text())
    calibrate = min(unit for unit, part in parts.items() if part == "calibrate")
    test = min(unit for unit, part in parts.items() if part == "test")
    parts[calibrate], parts[test] = "test", "calibrate"
    path.write_text(json.dumps(parts))


def test_parts_changed_after_the_choice_cannot_be_frozen(
    bench: Bench, capsys: pytest.CaptureFixture[str]
) -> None:
    with decision_server(by_the_top) as server:
        assert bench.choose(server) == 0

    swap_two_units(bench)

    assert bench.freeze() == 1
    assert "parts" in capsys.readouterr().err
    assert not bench.path("frozen.json").exists()


@pytest.mark.parametrize("step", ["calibrate", "test"])
def test_parts_changed_after_the_freeze_open_nothing(
    bench: Bench, step: str, capsys: pytest.CaptureFixture[str]
) -> None:
    with decision_server(by_the_top) as server:
        assert bench.choose(server) == 0
        assert bench.freeze() == 0
        if step == "test":
            assert bench.calibrate(server) == 0
        record = bench.path("opened.jsonl")
        before = record.read_bytes() if record.exists() else None
        asked = server.served
        swap_two_units(bench)
        assert getattr(bench, step)(server) == 1

    assert "parts" in capsys.readouterr().err
    assert server.served == asked
    assert (record.read_bytes() if record.exists() else None) == before


def test_every_output_says_how_many_units_each_part_has(bench: Bench) -> None:
    with decision_server(by_the_top) as server:
        bench.up_to_the_test(server)
        assert bench.test(server) == 0

    counts = {"choose": 2, "calibrate": 3, "test": 5}
    for name in ("choose.json", "frozen.json", "calibrate.json", "test.json"):
        assert bench.read(name)["units_per_part"] == counts


def test_choosing_on_units_that_were_read_is_refused_or_exploratory(
    bench: Bench,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    generated(bench, 600, answers_in_turn=["title", "running header"])
    server = in_process(monkeypatch, by_the_top)
    bench.up_to_the_test(server, trial=False)
    assert bench.test(server, trial=False) == 0
    # The choosing and the test part change places, as an edit of the file may.
    path = bench.path("labels.jsonl.parts.json")
    other = {"choose": "test", "test": "choose", "calibrate": "calibrate"}
    kept = json.loads(path.read_text())
    path.write_text(json.dumps({unit: other[part] for unit, part in kept.items()}))
    capsys.readouterr()

    assert bench.choose(server, out="second.json") == 1
    assert "were read by calibrate or test" in capsys.readouterr().err
    assert not bench.path("second.json").exists()

    assert bench.choose(server, "--again", out="second.json") == 0
    assert "exploratory" in capsys.readouterr().err
    assert bench.freeze(chosen="second.json", out="second-frozen.json") == 0
    second = {"frozen": "second-frozen.json", "out": "b.json", "trial": False}
    assert bench.calibrate(server, "--again", **second) == 0  # pyright: ignore[reportArgumentType]
    more = {"calibration": "b.json", "out": "c.json", "frozen": "second-frozen.json"}
    assert bench.test(server, "--again", trial=False, **more) == 0  # pyright: ignore[reportArgumentType]

    assert bench.read("second.json")["chosen_on_read_units"] is True
    assert bench.read("second-frozen.json")["chosen_on_read_units"] is True
    verdict = bench.read("c.json")["verdict"]
    assert verdict["status"] == "exploratory"
    assert verdict["model_takes_the_rule_s_place"] is None


def test_a_choice_made_on_read_units_is_exploratory_even_on_fresh_test_units(
    bench: Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    generated(bench, 600, answers_in_turn=["title", "running header"])
    server = in_process(monkeypatch, by_the_top)
    assert bench.choose(server) == 0
    assert bench.freeze() == 0
    assert bench.calibrate(server, trial=False) == 0
    # One calibration unit is moved to choose on; no test unit was ever read.
    path = bench.path("labels.jsonl.parts.json")
    kept = json.loads(path.read_text())
    moved = min(unit for unit, part in kept.items() if part == "calibrate")
    path.write_text(json.dumps({**kept, moved: "choose"}))

    assert bench.choose(server, "--again", out="second.json") == 0
    assert bench.freeze(chosen="second.json", out="second-frozen.json") == 0
    assert (
        bench.calibrate(
            server, "--again", frozen="second-frozen.json", out="b.json", trial=False
        )
        == 0
    )
    assert (
        bench.test(
            server, frozen="second-frozen.json", calibration="b.json", trial=False
        )
        == 0
    )

    assert bench.read("test.json")["verdict"]["status"] == "exploratory"


def test_units_added_after_a_comparison_are_dealt_and_the_read_ones_stay(
    bench: Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    generated(bench, 600, answers_in_turn=["title", "running header"])
    server = in_process(monkeypatch, by_the_top)
    bench.up_to_the_test(server, trial=False)
    assert bench.test(server, trial=False) == 0

    generated(bench, 800, answers_in_turn=["title", "running header"])

    # The new units are dealt, the old ones stay: nothing read is chosen on.
    assert bench.choose(server, out="second.json") == 0
    counts = bench.read("second.json")["units_per_part"]
    assert counts == {"choose": 160, "calibrate": 240, "test": 400}


def test_a_refused_item_is_left_out_of_the_time_figures(
    bench: Bench,
) -> None:
    with engine_server(refuses("Summer crossings"), get=props()) as server:
        bench.up_to_the_test(server)
        assert bench.test(server) == 0

    figures = bench.read("test.json")["figures"]
    assert figures["model"]["seconds"]["items"] == 9
    assert figures["rule"]["seconds"]["items"] == 10


@pytest.mark.parametrize("option", ["--engine-args=", "--model-revision=", "--model="])
def test_an_empty_text_is_an_error_with_a_message(
    bench: Bench, option: str, capsys: pytest.CaptureFixture[str]
) -> None:
    with decision_server(by_the_top) as server:
        assert bench.choose(server, option) == 1

    said = capsys.readouterr().err
    assert f"{option.removesuffix('=')} is empty" in said
    assert server.served == 0
