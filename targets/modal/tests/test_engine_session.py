"""The whole session of an engine, as ``just modal-session <engine> --dry-run``
runs it: every step against the stand-ins, and how the app is left when a step
fails, is interrupted or passes its time. Nothing contacts Modal."""

import io
import json
import os
import time
from collections.abc import Callable, Sequence
from dataclasses import replace
from pathlib import Path

import pytest

from slm_ocr.pipeline import models
from slm_ocr_modal import cold_start, engine_dry_run, engine_session, engine_steps
from slm_ocr_modal.engine_probe import Engine
from slm_ocr_modal.engine_steps import Context, Report, Step
from slm_ocr_modal.engines import ENGINES

REPOSITORY = Path(__file__).resolve().parents[3]
REQUIRE_LAYOUT_MODEL_VARIABLE = "SLM_OCR_REQUIRE_LAYOUT_MODEL"
GLM = "vllm-glm-ocr"


@pytest.fixture(scope="module")
def layout_weights() -> Path:
    """The directory of the layout model's weights (``just fetch-models``)."""
    try:
        return models.check_layout_model()
    except models.MissingWeightsError as error:
        if os.environ.get(REQUIRE_LAYOUT_MODEL_VARIABLE) == "1":
            pytest.fail(f"{error} ({REQUIRE_LAYOUT_MODEL_VARIABLE}=1)", pytrace=False)
        pytest.skip(str(error))


def dry_run(run_dir: Path, engine: str, *options: str) -> tuple[int, str]:
    out = io.StringIO()
    code = engine_session.main(
        ["session", engine, "--dry-run", "--run-dir", str(run_dir), *options],
        dict(os.environ),
        out,
        repository=REPOSITORY,
    )
    return code, out.getvalue()


def statuses(run_dir: Path) -> dict[str, str]:
    summary = json.loads((run_dir / "summary.json").read_text("utf-8"))
    assert summary["still_running"] == []
    return summary["steps"]


def record(run_dir: Path, step: str) -> dict[str, object]:
    [path] = run_dir.glob(f"*-{step}.json")
    return json.loads(path.read_text("utf-8"))


def test_every_step_of_a_dry_run_is_run(
    tmp_path: Path, layout_weights: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SLM_OCR_MODELS_DIR", str(layout_weights.parents[1]))

    code, printed = dry_run(tmp_path, GLM)

    # The stand-in, as vLLM's source says, refuses the second image.
    assert statuses(tmp_path) == {
        "unauthorised": "passed",
        "cold-starts": "passed",
        "smoke": "passed",
        "paper": "passed",
        "processor-probe": "passed",
        "encoder-cache": "failed",
        "logprobs": "passed",
        "scale-down": "passed",
        "drain": "passed",
        "container-stop": "passed",
    }, printed
    assert code == 3
    assert "still running: nothing" in printed
    # Cold-start files and smoke output, in the run directory, not the checkout.
    files = list((tmp_path / "results/cold-start").rglob("*.json"))
    assert len(files) == 3
    states = sorted(cold_start.parse(f.read_text("utf-8")).compile_cache for f in files)
    assert states == ["empty", "filled", "filled"]
    smoke = tmp_path / "results/smoke" / GLM
    assert len(list(smoke.glob("*-*.md"))) == 6
    assert "<engine-url>" in (smoke / "README.md").read_text("utf-8")
    # No address and no header in anything written.
    written = [
        path
        for path in tmp_path.rglob("*")
        if path.suffix in (".json", ".md", ".log", ".txt")
    ]
    for path in written:
        text = path.read_text("utf-8")
        assert "dry-run-key" not in text, path
        assert "127.0.0.1:" not in text, path
    assert "127.0.0.1:" not in printed


@pytest.mark.parametrize(
    ("engine", "steps"),
    [
        ("vllm-qwen3.5-4b", "cold-starts,square-page,logprobs"),
        ("sglang-glm-ocr", "processor-probe,drain,container-stop"),
    ],
)
def test_the_steps_of_the_other_engines(
    tmp_path: Path, engine: str, steps: str
) -> None:
    code, printed = dry_run(tmp_path, engine, "--only", steps)

    assert code == 0, printed
    assert set(statuses(tmp_path)) == set(steps.split(","))


def test_an_engine_added_to_the_specifications_needs_no_change(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    spec = replace(ENGINES["vllm-qwen3.5-4b"], name="vllm-another")
    monkeypatch.setattr(engine_session, "ENGINES", {spec.name: spec})

    code, printed = dry_run(tmp_path, spec.name, "--only", "unauthorised,square-page")

    assert code == 0, printed
    assert statuses(tmp_path) == {"unauthorised": "passed", "square-page": "passed"}


def test_a_step_the_engine_does_not_have_is_refused(tmp_path: Path) -> None:
    code, printed = dry_run(tmp_path, GLM, "--only", "square-page")

    assert code == 1
    assert "has no step square-page" in printed


def test_a_session_longer_than_a_task_s_is_refused(tmp_path: Path) -> None:
    code, printed = dry_run(tmp_path, GLM, "--limit", "61")

    assert code == 1
    assert "at most 60 minutes" in printed


def _raising(error: BaseException) -> Callable[[Context, Report], None]:
    def run(context: Context, report: Report) -> None:
        raise error

    return run


def with_steps(monkeypatch: pytest.MonkeyPatch, *steps: Step) -> None:
    monkeypatch.setattr(engine_steps, "STEPS", steps)
    monkeypatch.setattr(engine_session, "SHORTEST_STEP", 0.0)


def step(name: str, run: Callable[[Context, Report], None], minutes: float = 1) -> Step:
    return Step(name, minutes, run)


def _hang(context: Context, report: Report) -> None:
    time.sleep(30)


def nothing(context: Context, report: Report) -> None:
    report.check(True, "it ran")


@pytest.mark.parametrize(
    ("raised", "gate", "code", "status", "second"),
    [
        (RuntimeError("https://someone--x.modal.run"), False, 1, "error", "passed"),
        (RuntimeError("https://someone--x.modal.run"), True, 1, "error", "not run"),
        (engine_steps.StopSessionError("open"), False, 1, "failed", "not run"),
        (KeyboardInterrupt(), False, 130, "interrupted", None),
    ],
    ids=["error", "gate-error", "stop", "interrupt"],
)
def test_a_step_that_raises_and_what_runs_after_it(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    raised: BaseException,
    gate: bool,
    code: int,
    status: str,
    second: str | None,
) -> None:
    with_steps(
        monkeypatch,
        replace(step("first", _raising(raised)), gate=gate),
        step("second", nothing),
    )

    ended, printed = dry_run(tmp_path, GLM)

    assert ended == code, printed
    assert record(tmp_path, "first")["status"] == status
    assert "still running: nothing" in printed
    assert "modal.run" not in printed
    ledger = json.loads((tmp_path / "dry-run-ledger.json").read_text("utf-8"))
    assert [session["ended"] is not None for session in ledger["sessions"]] == [True]
    if second is not None:
        assert statuses(tmp_path)["second"] == second


def test_a_step_that_hangs_is_stopped_at_its_time_limit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with_steps(
        monkeypatch,
        step("hangs", _hang, minutes=0.005),
        step("second", nothing),
    )
    started = time.monotonic()

    code, printed = dry_run(tmp_path, GLM)

    assert code == 1, printed
    assert time.monotonic() - started < 10
    # The engine still answers, so the next step runs.
    assert statuses(tmp_path) == {"hangs": "timed out", "second": "passed"}


def test_no_step_is_begun_at_the_session_limit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with_steps(monkeypatch, step("late", nothing))
    monkeypatch.setattr(engine_session, "STOP_MARGIN", 3600.0)

    code, printed = dry_run(tmp_path, GLM)

    assert code == 1, printed
    assert statuses(tmp_path) == {"late": "not run: the session limit"}


def test_the_stand_ins_ask_for_the_proxy_s_headers(tmp_path: Path) -> None:
    with engine_dry_run.stand_ins(ENGINES[GLM], tmp_path, None) as parts:
        engine = Engine(parts.url, {})
        answers: Sequence[int | None] = [engine.unauthenticated({}).status]

    assert answers == [401]
