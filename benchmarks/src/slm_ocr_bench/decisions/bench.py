"""The four steps of a decision's test: ``choose``, ``freeze``, ``calibrate``
and ``test`` (C353).

``choose`` runs a rule and a model over the choosing part, with the stress
checks. ``freeze`` writes down the pair that was chosen. ``calibrate`` works out
each one's cut-off on the calibration part. ``test`` compares the two on the
test part, once. Each step is given its own part of the labels and no other.

Each writes a JSON file with everything needed to repeat it. No file holds a
path of this machine.
"""

import hashlib
import importlib
import importlib.metadata
import inspect
import json
import platform
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Literal, cast

import numpy as np
from pydantic import BaseModel, ConfigDict, JsonValue, ValidationError

from slm_ocr_bench import pages
from slm_ocr_bench.decisions import cutoffs, figures, stress
from slm_ocr_bench.decisions.answers import AnswerStore, Kept
from slm_ocr_bench.decisions.engine import SystemOneDecider
from slm_ocr_bench.decisions.frozen import (
    CutOffs,
    Frozen,
    ModelFacts,
    ModelFile,
    RuleFacts,
    check_opening,
    record,
)
from slm_ocr_bench.decisions.interface import (
    Answer,
    Decider,
    DecisionError,
    Question,
    Rule,
    decide_over,
    rule_decider,
)
from slm_ocr_bench.decisions.labels import Item, Labels, load, load_question
from slm_ocr_bench.decisions.limits import (
    BOOTSTRAP_RESAMPLES,
    FAILURE_CHANCE,
    MIN_LABELS,
    MIN_LABELS_PER_ANSWER,
    MIN_UNITS,
    MIN_UNITS_UNDER_USUAL_TARGET,
    SEED,
    USUAL_TARGET,
)
from slm_ocr_modal.published import (
    Machine,
    SecretFoundError,
    Secrets,
    client,
    refuse,
    shortened,
    write_atomically,
)

Say = Callable[[str], None]
Orders = tuple[tuple[str, ...], ...]


@dataclass(frozen=True)
class Files:
    question: Path
    labels: Path
    out: Path


@dataclass(frozen=True)
class Engine:
    url: str
    model_files: tuple[Path, ...]
    timeout: float
    answers: Path | None
    """Where the answers are kept; by default beside the output file."""


@dataclass(frozen=True)
class ChooseArguments:
    files: Files
    engine: Engine
    rule: str
    model: str
    model_revision: str | None
    wording: str | None
    other_wording: str | None
    orders: Orders


@dataclass(frozen=True)
class FreezeArguments:
    files: Files
    chosen: Path
    despite_stress: bool


@dataclass(frozen=True)
class CalibrateArguments:
    files: Files
    engine: Engine
    frozen: Path
    again: bool


@dataclass(frozen=True)
class CompareArguments:
    files: Files
    engine: Engine
    frozen: Path
    calibration: Path
    again: bool


# What a later step reads of an earlier one's output.


class _Read(BaseModel):
    model_config = ConfigDict(extra="ignore", strict=True)


class _Stress(_Read):
    stays_in: bool


class _Chosen(_Read):
    step: Literal["choose"]
    question_sha256: str
    labels_sha256: str
    pictures_sha256: str
    rule: RuleFacts
    model: ModelFacts
    model_revision: str | None
    wording: str
    orders: Orders
    target: float
    stress: _Stress


class _Calibrated(_Read):
    step: Literal["calibrate"]
    frozen_sha256: str
    cut_offs: CutOffs
    again: bool


def _read[Model: BaseModel](path: Path, model: type[Model]) -> tuple[Model, str]:
    """``path`` as a ``model``, and its SHA-256."""
    try:
        data = path.read_bytes()
        return model.model_validate_json(data), hashlib.sha256(data).hexdigest()
    except OSError as failed:
        raise DecisionError(
            f"{path.name} cannot be read: {failed.strerror}"
        ) from failed
    except ValidationError as failed:
        error = failed.errors()[0]
        where = ".".join(str(part) for part in error["loc"])
        raise DecisionError(f"{path.name}: {where}: {error['msg']}") from None


def _write(path: Path, data: Mapping[str, object]) -> None:
    """Write ``data`` as JSON, unless it would say whose machine it was."""
    machine = Machine(Path.home(), platform.node())
    # As JSON reads it, so that every string in it is looked at.
    read = cast("JsonValue", json.loads(json.dumps(data, allow_nan=False)))
    checked = shortened(read, machine)
    refuse(checked, Secrets(), machine)
    text = json.dumps(checked, indent=2, ensure_ascii=False, allow_nan=False)
    write_atomically(path, text + "\n")


def _load_rule(spec: str) -> tuple[Decider, RuleFacts]:
    """The rule named as ``module:function``, and the checksum of its file."""
    module, colon, name = spec.partition(":")
    if not (module and colon and name):
        raise DecisionError(f"name a rule as module:function, not {spec!r}")
    try:
        function: object = getattr(importlib.import_module(module), name)
        if not callable(function):
            raise DecisionError(f"the rule {spec} is not a function")
        source = inspect.getsourcefile(function)
        if source is None:
            raise DecisionError(f"the source of the rule {spec} cannot be read")
        checksum = hashlib.sha256(Path(source).read_bytes()).hexdigest()
    except (ImportError, AttributeError, TypeError) as failed:
        raise DecisionError(f"the rule {spec} cannot be loaded: {failed}") from failed
    facts = RuleFacts(name=spec, source_sha256=checksum)
    return rule_decider(spec, cast("Rule", function)), facts


def _model_files(paths: Sequence[Path]) -> tuple[ModelFile, ...]:
    found: list[ModelFile] = []
    for path in paths:
        with path.open("rb") as file:
            digest = hashlib.file_digest(file, "sha256").hexdigest()
        found.append(ModelFile(name=path.name, sha256=digest))
    return tuple(found)


@dataclass(frozen=True)
class _Deciders:
    """The rule and the model of one step, their answers kept."""

    rule: Kept
    rule_facts: RuleFacts
    model: Kept
    model_facts: ModelFacts

    def ask(
        self, question: Question, wording: str, orders: Orders, items: Sequence[Item]
    ) -> tuple[list[Answer], list[Answer]]:
        rule, model = (
            [
                decide_over(side, question, wording, orders, item.evidence)
                for item in items
            ]
            for side in (self.rule, self.model)
        )
        return rule, model


def _deciders(
    engine: SystemOneDecider,
    arguments: Engine,
    *,
    out: Path,
    rule: str,
    model: str,
) -> _Deciders:
    rule_side, rule_facts = _load_rule(rule)
    files = _model_files(arguments.model_files)
    told = engine.facts()
    model_facts = ModelFacts(
        name=model,
        files=files,
        engine_build=told.build,
        engine_model=told.model_file,
    )
    store = AnswerStore(arguments.answers or out.with_name(f"{out.name}.answers.jsonl"))
    return _Deciders(
        rule=Kept(rule_side, rule_facts.model_dump(), store, ask_again=True),
        rule_facts=rule_facts,
        model=Kept(engine, model_facts.model_dump(), store),
        model_facts=model_facts,
    )


def _right(items: Sequence[Item], answers: Sequence[Answer]) -> list[bool]:
    return [a.answer == i.answer for i, a in zip(items, answers, strict=True)]


def _figures(
    question: Question,
    items: Sequence[Item],
    answers: Sequence[Answer],
    *,
    cut_off: float | None = None,
) -> dict[str, JsonValue]:
    """A decider's figures. Those that need a probability are ``None`` where
    any answer comes without one."""
    truths = [item.answer for item in items]
    units = [item.unit for item in items]
    named = [(item.unit, item.id) for item in items]
    right = _right(items, answers)
    sure = [a.confidence for a in answers if a.confidence is not None]
    confidences = sure if len(sure) == len(answers) else None
    given = [a.probabilities for a in answers if a.probabilities is not None]
    brier = calibration = confident = at_cut_off = None
    if len(given) == len(answers):
        brier = asdict(figures.brier(truths, given, units))
    if confidences is not None:
        calibration = asdict(figures.calibration_error(right, confidences, units))
        confident = asdict(figures.confidently_wrong(right, confidences, named))
        if cut_off is not None:
            found = figures.above(right, confidences, named, cut_off)
            at_cut_off = {"cut_off": cut_off, **asdict(found)}
    by_option = figures.by_option(question.names, truths, right)
    return cast(
        "dict[str, JsonValue]",
        {
            "right": asdict(figures.share_right(right, units)),
            "by_option": {name: asdict(count) for name, count in by_option.items()},
            "brier": brier,
            "calibration_error": calibration,
            "confidently_wrong": confident,
            "seconds": asdict(figures.seconds([a.seconds for a in answers], units)),
            "at_cut_off": at_cut_off,
        },
    )


def _difference(
    items: Sequence[Item], rule: Sequence[Answer], model: Sequence[Answer]
) -> figures.Interval:
    """The share right of the model less that of the rule."""
    units = [item.unit for item in items]
    return figures.difference(_right(items, model), _right(items, rule), units)


def _labelled(question: Question, labels: Labels) -> dict[str, JsonValue]:
    """What the whole label file holds, and whether it is enough (C359)."""
    fewest = min(labels.answers.get(name, 0) for name in question.names)
    return {
        "labels": labels.labels,
        "units": labels.units,
        "answers": {name: labels.answers.get(name, 0) for name in question.names},
        "enough": labels.labels >= MIN_LABELS
        and labels.units >= MIN_UNITS
        and fewest >= MIN_LABELS_PER_ANSWER,
    }


def _header(
    step: str,
    commit: str,
    question: Question,
    question_sha256: str,
    labels: Labels,
    items: Sequence[Item],
) -> dict[str, JsonValue]:
    return {
        "step": step,
        "commit": commit,
        "versions": {
            "slm-ocr-bench": importlib.metadata.version("slm-ocr-bench"),
            "numpy": np.__version__,
        },
        "machine": client().model_dump(mode="json"),
        "seed": SEED,
        "bootstrap_resamples": BOOTSTRAP_RESAMPLES,
        "question": question.name,
        "question_sha256": question_sha256,
        "labels_sha256": labels.sha256,
        "pictures_sha256": labels.pictures_sha256,
        "labelled": _labelled(question, labels),
        "items": len(items),
        "units": len({item.unit for item in items}),
    }


def _orders(question: Question, given: Orders) -> Orders:
    orders = given or (question.names,)
    for order in orders:
        if sorted(order) != sorted(question.names):
            raise DecisionError(
                f"an order names every option once: {', '.join(question.names)}"
            )
    return orders


def _wordings(
    question: Question, wording: str | None, other: str | None
) -> tuple[str, str | None]:
    chosen = wording or next(iter(question.wordings))
    if chosen not in question.wordings:
        raise DecisionError(f"the question has no wording {chosen!r}")
    if other is None:
        other = next((w for w in question.wordings if w != chosen), None)
    elif other == chosen or other not in question.wordings:
        raise DecisionError(
            f"the question has no wording but {chosen!r} named {other!r}"
        )
    return chosen, other


def choose(arguments: ChooseArguments, *, repository: Path, say: Say) -> None:
    files = arguments.files
    commit = pages.clean_commit(repository)
    question, question_sha256 = load_question(files.question)
    labels = load(files.labels, question)
    items = labels.choose()
    orders = _orders(question, arguments.orders)
    wording, other = _wordings(question, arguments.wording, arguments.other_wording)
    with SystemOneDecider(
        arguments.engine.url, arguments.model, timeout=arguments.engine.timeout
    ) as engine:
        deciders = _deciders(
            engine,
            arguments.engine,
            out=files.out,
            rule=arguments.rule,
            model=arguments.model,
        )
        rule, model = deciders.ask(question, wording, orders, items)
        report = stress.run(
            deciders.model,
            question,
            wording=wording,
            other_wording=other,
            orders=orders,
            items=items,
            base=model,
        )
    difference = _difference(items, rule, model)
    _write(
        files.out,
        {
            **_header("choose", commit, question, question_sha256, labels, items),
            "unit_names": sorted({item.unit for item in items}),
            "rule": deciders.rule_facts.model_dump(mode="json"),
            "model": deciders.model_facts.model_dump(mode="json"),
            "model_revision": arguments.model_revision,
            "wording": wording,
            "instructions": question.wordings[wording],
            "orders": [list(order) for order in orders],
            "target": question.target,
            "failure_chance": FAILURE_CHANCE,
            "figures": {
                "rule": _figures(question, items, rule),
                "model": _figures(question, items, model),
            },
            "difference": asdict(difference),
            "stress": asdict(report),
        },
    )
    say(_summary(items, rule, model, difference))
    say(
        "the model passed the stress checks"
        if report.stays_in
        else "the model did not pass the stress checks"
    )


def _summary(
    items: Sequence[Item],
    rule: Sequence[Answer],
    model: Sequence[Answer],
    difference: figures.Interval,
) -> str:
    share = {
        name: sum(_right(items, answers)) / len(items)
        for name, answers in (("rule", rule), ("model", model))
    }
    return (
        f"right: rule {share['rule']:.3f}, model {share['model']:.3f}, model less "
        f"rule {difference.value:+.3f} ({difference.low:+.3f} to "
        f"{difference.high:+.3f}) over {len(items)} items"
    )


def freeze(arguments: FreezeArguments, *, say: Say) -> None:
    files = arguments.files
    chosen, _ = _read(arguments.chosen, _Chosen)
    question, question_sha256 = load_question(files.question)
    labels = load(files.labels, question)
    name = arguments.chosen.name
    if chosen.question_sha256 != question_sha256:
        raise DecisionError(f"{name} was chosen with another question")
    if (chosen.labels_sha256, chosen.pictures_sha256) != (
        labels.sha256,
        labels.pictures_sha256,
    ):
        raise DecisionError(f"{name} was chosen on other labels or pictures")
    calibration_units = labels.units_in("calibrate")
    if (
        question.target < USUAL_TARGET
        and calibration_units < MIN_UNITS_UNDER_USUAL_TARGET
    ):
        raise DecisionError(
            f"a target under {USUAL_TARGET} is set only where the calibration part "
            f"has {MIN_UNITS_UNDER_USUAL_TARGET} units or more; it has "
            f"{calibration_units}"
        )
    if not (chosen.stress.stays_in or arguments.despite_stress):
        raise DecisionError(
            "the model did not pass the stress checks; --despite-stress freezes "
            "it all the same, and every later output says so"
        )
    frozen = Frozen(
        question=question.name,
        question_sha256=question_sha256,
        labels_sha256=labels.sha256,
        pictures_sha256=labels.pictures_sha256,
        rule=chosen.rule,
        model=chosen.model,
        model_revision=chosen.model_revision,
        wording=chosen.wording,
        orders=chosen.orders,
        target=question.target,
        failure_chance=FAILURE_CHANCE,
        stress_passed=chosen.stress.stays_in,
        despite_stress=arguments.despite_stress,
    )
    _write(files.out, frozen.model_dump(mode="json"))
    say(f"frozen: {frozen.rule.name} and {frozen.model.name}")


@dataclass(frozen=True)
class _Reopened:
    """What ``calibrate`` and ``test`` check before they read their part."""

    commit: str
    frozen: Frozen
    frozen_sha256: str
    question: Question
    question_sha256: str
    labels: Labels


def _reopen(files: Files, frozen_path: Path, repository: Path) -> _Reopened:
    frozen, frozen_sha256 = _read(frozen_path, Frozen)
    commit = pages.clean_commit(repository)
    question, question_sha256 = load_question(files.question)
    if question_sha256 != frozen.question_sha256:
        raise DecisionError("the decider was frozen with another question")
    labels = load(files.labels, question)
    return _Reopened(commit, frozen, frozen_sha256, question, question_sha256, labels)


def _same_deciders(
    engine: SystemOneDecider, arguments: Engine, *, out: Path, frozen: Frozen
) -> _Deciders:
    deciders = _deciders(
        engine,
        arguments,
        out=out,
        rule=frozen.rule.name,
        model=frozen.model.name,
    )
    if deciders.rule_facts != frozen.rule:
        raise DecisionError("the rule was changed after it was frozen")
    if deciders.model_facts != frozen.model:
        raise DecisionError(
            "this is not the model or engine build that was frozen: the files, "
            "the build or the file the engine serves differ"
        )
    return deciders


def _cut_off(
    items: Sequence[Item], answers: Sequence[Answer], frozen: Frozen
) -> tuple[float | None, str | None]:
    """The decider's cut-off on one answer a unit, or why it has none."""
    sure = [a.confidence for a in answers if a.confidence is not None]
    if len(sure) < len(answers):
        return None, "no score"
    drawn = cutoffs.one_a_unit([(item.unit, item.id) for item in items])
    right = _right(items, answers)
    tested = [(sure[i], right[i]) for i in drawn]
    found = cutoffs.choose(tested, target=frozen.target, failure=frozen.failure_chance)
    if found is not None:
        return found, None
    why = cutoffs.why_none(tested, target=frozen.target, failure=frozen.failure_chance)
    return None, why


def calibrate(arguments: CalibrateArguments, *, repository: Path, say: Say) -> None:
    files = arguments.files
    opened = _reopen(files, arguments.frozen, repository)
    frozen, question = opened.frozen, opened.question
    items = opened.labels.calibrate(frozen)
    with SystemOneDecider(
        arguments.engine.url, frozen.model.name, timeout=arguments.engine.timeout
    ) as engine:
        deciders = _same_deciders(
            engine, arguments.engine, out=files.out, frozen=frozen
        )
        check_opening(
            files.labels,
            question.name,
            "calibrate",
            opened.frozen_sha256,
            again=arguments.again,
        )
        record(files.labels, question.name, "calibrate", opened.frozen_sha256, "opened")
        rule, model = deciders.ask(question, frozen.wording, frozen.orders, items)
    cut_offs: dict[str, float] = {}
    why: dict[str, str] = {}
    for side, answers in (("rule", rule), ("model", model)):
        found, reason = _cut_off(items, answers, frozen)
        if found is not None:
            cut_offs[side] = found
        if reason is not None:
            why[side] = reason
    _write(
        files.out,
        {
            **_header(
                "calibrate",
                opened.commit,
                question,
                opened.question_sha256,
                opened.labels,
                items,
            ),
            "unit_names": sorted({item.unit for item in items}),
            "frozen_sha256": opened.frozen_sha256,
            "frozen": frozen.model_dump(mode="json"),
            "again": arguments.again,
            "cut_offs": dict(cut_offs),
            "why_no_cut_off": dict(why),
            "figures": {
                "rule": _figures(question, items, rule, cut_off=cut_offs.get("rule")),
                "model": _figures(
                    question, items, model, cut_off=cut_offs.get("model")
                ),
            },
        },
    )
    record(files.labels, question.name, "calibrate", opened.frozen_sha256, "done")
    for side in ("rule", "model"):
        say(f"cut-off of the {side}: {cut_offs.get(side, why.get(side))}")


def compare(arguments: CompareArguments, *, repository: Path, say: Say) -> None:
    """The ``test`` step."""
    files = arguments.files
    opened = _reopen(files, arguments.frozen, repository)
    frozen, question = opened.frozen, opened.question
    calibration, calibration_sha256 = _read(arguments.calibration, _Calibrated)
    if calibration.frozen_sha256 != opened.frozen_sha256:
        raise DecisionError(
            f"{arguments.calibration.name} is the calibration of another frozen decider"
        )
    items = opened.labels.test_part(frozen)
    with SystemOneDecider(
        arguments.engine.url, frozen.model.name, timeout=arguments.engine.timeout
    ) as engine:
        deciders = _same_deciders(
            engine, arguments.engine, out=files.out, frozen=frozen
        )
        comparisons = check_opening(
            files.labels,
            question.name,
            "test",
            opened.frozen_sha256,
            again=arguments.again,
        )
        record(files.labels, question.name, "test", opened.frozen_sha256, "opened")
        rule, model = deciders.ask(question, frozen.wording, frozen.orders, items)
    difference = _difference(items, rule, model)
    cut_offs = calibration.cut_offs
    model_figures = _figures(question, items, model, cut_off=cut_offs.model)
    confident = cast("dict[str, JsonValue] | None", model_figures["confidently_wrong"])
    status = "not shown" if confident is None else cast("str", confident["status"])
    enough = cast("bool", _labelled(question, opened.labels)["enough"])
    more_often = difference.low > 0
    takes_the_place = (
        more_often and status == "held" and frozen.stress_passed and enough
    )
    _write(
        files.out,
        {
            **_header(
                "test",
                opened.commit,
                question,
                opened.question_sha256,
                opened.labels,
                items,
            ),
            "frozen_sha256": opened.frozen_sha256,
            "frozen": frozen.model_dump(mode="json"),
            "calibration_sha256": calibration_sha256,
            "again": arguments.again,
            "earlier_comparisons": comparisons,
            "calibrated_again": calibration.again,
            "despite_stress": frozen.despite_stress,
            "figures": {
                "rule": _figures(question, items, rule, cut_off=cut_offs.rule),
                "model": model_figures,
            },
            "difference": asdict(difference),
            "verdict": {
                "right_more_often": more_often,
                "confidently_wrong": status,
                "stress_passed": frozen.stress_passed,
                "labels_enough": enough,
                "model_takes_the_rule_s_place": takes_the_place,
            },
        },
    )
    record(files.labels, question.name, "test", opened.frozen_sha256, "done")
    say(_summary(items, rule, model, difference))
    say("the model takes the rule's place" if takes_the_place else "the rule stays")


# What a step cannot go on from, said in one line.
ERRORS = (
    DecisionError,
    OSError,
    SecretFoundError,
    pages.UncommittedChangesError,
)
