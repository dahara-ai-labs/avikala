"""The four steps of a decision's test: ``choose``, ``freeze``, ``calibrate``
and ``test`` (C353).

``choose`` runs a rule and a model over the choosing part, with the stress
checks, and deals the units if they were not dealt. ``freeze`` writes down the
pair that was chosen. ``calibrate`` works out each one's cut-off on the
calibration part. ``test`` compares the two on the test part, once. Each step is
given its own part of the labels and no other.

An item the engine refuses is **no answer**: it counts as wrong, is never
confident, stays in every figure and is named. ``calibrate`` and ``test`` need
labels enough to test the decision (C359), unless it is a trial run.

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
    UnitsPerPart,
    check_opening,
    record,
    was_read,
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
    MIN_UNITS_FOR_STRICT_TARGET,
    SEED,
    STRICT_TARGET,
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
    args: str | None
    """What the engine was started with that it does not tell."""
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
    again: bool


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
    trial: bool


@dataclass(frozen=True)
class CompareArguments:
    files: Files
    engine: Engine
    frozen: Path
    calibration: Path
    again: bool
    trial: bool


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
    parts_sha256: str
    rule: RuleFacts
    model: ModelFacts
    model_revision: str | None
    wording: str
    orders: Orders
    target: float
    stress: _Stress
    chosen_on_read_units: bool


class _Calibrated(_Read):
    step: Literal["calibrate"]
    frozen_sha256: str
    cut_offs: CutOffs
    cut_offs_guaranteed: bool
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


def _not_empty(option: str, value: str | None) -> None:
    if value is not None and not value.strip():
        raise DecisionError(f"{option} is empty; give it a text or leave it out")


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
        if all(answer.answer is None for answer in model):
            # Not one item: the model or the question is not what the engine
            # can be asked.
            raise DecisionError(f"the engine refused every item: {model[0].refusal}")
        return rule, model


def _deciders(
    engine: SystemOneDecider,
    arguments: Engine,
    *,
    out: Path,
    rule: str,
    model: str,
) -> _Deciders:
    _not_empty("--engine-args", arguments.args)
    rule_side, rule_facts = _load_rule(rule)
    files = _model_files(arguments.model_files)
    told = engine.facts()
    if told.model_file not in {file.name for file in files}:
        raise DecisionError(
            f"the engine serves {told.model_file}, which is not among the "
            "--model-file files"
        )
    machine = Machine(Path.home(), platform.node())
    model_facts = ModelFacts(
        name=model,
        files=files,
        engine_build=told.build,
        engine_model=told.model_file,
        engine_settings_sha256=told.settings_sha256,
        # As it is written, so that it is the same when it is read back.
        engine_args=(
            None if arguments.args is None else machine.shorten(arguments.args)
        ),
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


def _stated(
    question: Question, answers: Sequence[Answer]
) -> tuple[list[float] | None, list[Mapping[str, float]] | None]:
    """Each answer's confidence and probabilities, or ``None`` where the decider
    gives none. An item without an answer is given those of a toss among the
    options, so that it is in every figure and is never confident."""
    share = 1 / len(question.names)
    toss = dict.fromkeys(question.names, share)
    confidences: list[float] = []
    probabilities: list[Mapping[str, float]] = []
    for answer in answers:
        if answer.answer is None:
            confidences.append(share)
            probabilities.append(toss)
            continue
        if answer.confidence is not None:
            confidences.append(answer.confidence)
        if answer.probabilities is not None:
            probabilities.append(answer.probabilities)
    return (
        confidences if len(confidences) == len(answers) else None,
        probabilities if len(probabilities) == len(answers) else None,
    )


def _figures(
    question: Question,
    items: Sequence[Item],
    answers: Sequence[Answer],
    *,
    cut_off: float | None = None,
    guaranteed: bool = True,
) -> dict[str, JsonValue]:
    """A decider's figures. Those that need a probability are ``None`` for one
    that gives none. ``guaranteed`` says whether its cut-off keeps the promise
    of C354."""
    truths = [item.answer for item in items]
    units = [item.unit for item in items]
    named = [(item.unit, item.id) for item in items]
    right = _right(items, answers)
    confidences, probabilities = _stated(question, answers)
    brier = calibration = confident = at_cut_off = None
    if probabilities is not None:
        brier = asdict(figures.brier(truths, probabilities, units))
    if confidences is not None:
        calibration = asdict(figures.calibration_error(right, confidences, units))
        confident = asdict(figures.confidently_wrong(right, confidences, named))
        if cut_off is not None:
            found = figures.above(right, confidences, named, cut_off)
            at_cut_off = {
                "cut_off": cut_off,
                "guaranteed": guaranteed,
                **asdict(found),
            }
    by_option = figures.by_option(question.names, truths, right)
    # A refusal comes back quickly and is no reading: its time is left out.
    timed = [
        (a.seconds, unit)
        for a, unit in zip(answers, units, strict=True)
        if a.answer is not None
    ]
    seconds: dict[str, object] | None = None
    if timed:
        taken = figures.seconds([s for s, _ in timed], [unit for _, unit in timed])
        seconds = {**asdict(taken), "items": len(timed)}
    unanswered = [i.id for i, a in zip(items, answers, strict=True) if a.answer is None]
    return cast(
        "dict[str, JsonValue]",
        {
            "right": asdict(figures.share_right(right, units)),
            "by_option": {name: asdict(count) for name, count in by_option.items()},
            "unanswered": {"count": len(unanswered), "ids": unanswered},
            "brier": brier,
            "calibration_error": calibration,
            "confidently_wrong": confident,
            "seconds": seconds,
            "at_cut_off": at_cut_off,
        },
    )


def _say_refused(rule: Sequence[Answer], model: Sequence[Answer], say: Say) -> None:
    refused = sum(answer.answer is None for answer in (*rule, *model))
    if refused:
        items = "item" if refused == 1 else "items"
        say(f"the engine refused {refused} {items}: each counts as a wrong answer")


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
        "parts_sha256": labels.parts_sha256,
        "units_per_part": UnitsPerPart(**labels.units_per_part()).model_dump(
            mode="json"
        ),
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
    _not_empty("--model", arguments.model)
    _not_empty("--model-revision", arguments.model_revision)
    commit = pages.clean_commit(repository)
    question, question_sha256 = load_question(files.question)
    labels = load(files.labels, question, deal_if_missing=True)
    items = labels.choose()
    read_before = was_read(files.labels, question.name, {i.unit for i in items})
    if read_before and not arguments.again:
        raise DecisionError(
            f"the choosing part holds units that were read by calibrate or test "
            f"for {question.name}; --again chooses on them all the same, and the "
            "verdict is then exploratory"
        )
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
            "chosen_on_read_units": read_before,
            "figures": {
                "rule": _figures(question, items, rule),
                "model": _figures(question, items, model),
            },
            "difference": asdict(difference),
            "stress": asdict(report),
        },
    )
    say(_summary(items, rule, model, difference))
    _say_refused(rule, model, say)
    if read_before:
        say("chosen on units that were read before: the verdict will be exploratory")
    if (note := report.another_order.note) is not None:
        say(f"the order check is {report.another_order.result}: {note}")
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
    if (chosen.labels_sha256, chosen.pictures_sha256, chosen.parts_sha256) != (
        labels.sha256,
        labels.pictures_sha256,
        labels.parts_sha256,
    ):
        raise DecisionError(f"{name} was chosen on other labels, pictures or parts")
    calibration_units = labels.units_in("calibrate")
    if (
        question.target == STRICT_TARGET
        and calibration_units < MIN_UNITS_FOR_STRICT_TARGET
    ):
        raise DecisionError(
            f"a target of {STRICT_TARGET} is set only where the calibration part "
            f"has {MIN_UNITS_FOR_STRICT_TARGET} units or more; it has "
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
        parts_sha256=labels.parts_sha256,
        units_per_part=UnitsPerPart(**labels.units_per_part()),
        chosen_on_read_units=chosen.chosen_on_read_units,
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


def _enough(opened: _Reopened, *, trial: bool) -> bool:
    """Whether the labels are enough to test the decision. Refuse to open a part
    of labels that are not, unless this is a trial run."""
    enough = cast("bool", _labelled(opened.question, opened.labels)["enough"])
    if not (enough or trial):
        raise DecisionError(
            f"not tested: too few labels. A decision needs {MIN_LABELS} from "
            f"{MIN_UNITS} units, with {MIN_LABELS_PER_ANSWER} of each answer; "
            "--trial runs it all the same, and the output says so"
        )
    return enough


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
    question: Question,
    items: Sequence[Item],
    answers: Sequence[Answer],
    frozen: Frozen,
) -> tuple[float | None, str | None]:
    """The decider's cut-off on one answer a unit, or why it has none."""
    sure, _ = _stated(question, answers)
    if sure is None:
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
    _enough(opened, trial=arguments.trial)
    items = opened.labels.calibrate(frozen)
    units = sorted({item.unit for item in items})
    opening = (question.name, "calibrate", opened.frozen_sha256, units)
    with SystemOneDecider(
        arguments.engine.url, frozen.model.name, timeout=arguments.engine.timeout
    ) as engine:
        deciders = _same_deciders(
            engine, arguments.engine, out=files.out, frozen=frozen
        )
        found_before = check_opening(files.labels, *opening, again=arguments.again)
        record(files.labels, *opening, "opened")
        rule, model = deciders.ask(question, frozen.wording, frozen.orders, items)
    guaranteed = not found_before.by_another
    cut_offs: dict[str, float] = {}
    why: dict[str, str] = {}
    for side, answers in (("rule", rule), ("model", model)):
        found, reason = _cut_off(question, items, answers, frozen)
        if found is not None:
            cut_offs[side] = found
        if reason is not None:
            why[side] = reason
    sides = {
        side: _figures(
            question,
            items,
            answers,
            cut_off=cut_offs.get(side),
            guaranteed=guaranteed,
        )
        for side, answers in (("rule", rule), ("model", model))
    }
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
            "unit_names": units,
            "frozen_sha256": opened.frozen_sha256,
            "frozen": frozen.model_dump(mode="json"),
            "again": arguments.again,
            "trial": arguments.trial,
            "cut_offs": cut_offs,
            "cut_offs_guaranteed": guaranteed,
            "why_no_cut_off": why,
            "figures": sides,
        },
    )
    record(files.labels, *opening, "done")
    _say_refused(rule, model, say)
    for side in ("rule", "model"):
        say(f"cut-off of the {side}: {cut_offs.get(side, why.get(side))}")
    if not guaranteed:
        say(
            "these cut-offs are without a guarantee: another pair opened the "
            "calibration part first"
        )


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
    enough = _enough(opened, trial=arguments.trial)
    items = opened.labels.test_part(frozen)
    units = sorted({item.unit for item in items})
    opening = (question.name, "test", opened.frozen_sha256, units)
    with SystemOneDecider(
        arguments.engine.url, frozen.model.name, timeout=arguments.engine.timeout
    ) as engine:
        deciders = _same_deciders(
            engine, arguments.engine, out=files.out, frozen=frozen
        )
        found_before = check_opening(files.labels, *opening, again=arguments.again)
        record(files.labels, *opening, "opened")
        rule, model = deciders.ask(question, frozen.wording, frozen.orders, items)
    difference = _difference(items, rule, model)
    guaranteed = calibration.cut_offs_guaranteed
    sides = {
        side: _figures(question, items, answers, cut_off=cut_off, guaranteed=guaranteed)
        for side, answers, cut_off in (
            ("rule", rule, calibration.cut_offs.rule),
            ("model", model, calibration.cut_offs.model),
        )
    }
    confident = cast("dict[str, JsonValue] | None", sides["model"]["confidently_wrong"])
    claim = "not shown" if confident is None else cast("str", confident["status"])
    status = (
        "not tested"
        if not enough
        else "exploratory"
        if found_before.by_another or frozen.chosen_on_read_units
        else "compared"
    )
    more_often = difference.low > 0
    # Only a first comparison on labels enough decides anything.
    takes_the_place = (
        more_often and claim == "held" and frozen.stress_passed
        if status == "compared"
        else None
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
            "trial": arguments.trial,
            "earlier_comparisons": found_before.compared_before,
            "calibrated_again": calibration.again,
            "cut_offs_guaranteed": guaranteed,
            "despite_stress": frozen.despite_stress,
            "figures": sides,
            "difference": asdict(difference),
            "verdict": {
                "status": status,
                "right_more_often": more_often,
                "confidently_wrong": claim,
                "stress_passed": frozen.stress_passed,
                "labels_enough": enough,
                "unanswered": {
                    "rule": sum(a.answer is None for a in rule),
                    "model": sum(a.answer is None for a in model),
                },
                "model_takes_the_rule_s_place": takes_the_place,
            },
        },
    )
    record(files.labels, *opening, "done")
    say(_summary(items, rule, model, difference))
    _say_refused(rule, model, say)
    if not guaranteed:
        say("the cut-offs are without a guarantee: another pair was calibrated first")
    if status == "not tested":
        say("not tested: too few labels")
    elif status == "exploratory":
        why = (
            "another pair read these units of the test part first"
            if found_before.by_another
            else "the pair was chosen on units that had been read"
        )
        say(f"exploratory: {why}, and this comparison decides nothing")
    else:
        say("the model takes the rule's place" if takes_the_place else "the rule stays")


# What a step cannot go on from, said in one line.
ERRORS = (
    DecisionError,
    OSError,
    SecretFoundError,
    pages.UncommittedChangesError,
)
