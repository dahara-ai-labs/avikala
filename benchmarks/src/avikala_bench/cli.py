"""``avikala-bench``, the harness's one command."""

import argparse
import os
import sys
from collections.abc import Callable, Sequence
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import cast

from avikala_bench import (
    baseline_glmocr,
    charts,
    cost,
    datasets,
    glmocr_sdk,
    olmocrbench,
    omnidocbench,
    runs,
    throughput,
)
from avikala_bench.decisions import bench as decisions
from avikala_bench.decisions.engine import TIMEOUT_SECONDS
from avikala_bench.failures import command as failures
from avikala_bench.results import recorded_command

_PROGRAM = "avikala-bench"

# The repository the harness runs in, whose commit a run records.
_REPOSITORY = Path(__file__).resolve().parents[3]

# What ``fetch`` downloads besides the benchmarks' datasets.
_LAYOUT = "glmocr-layout"


def _count(value: str) -> int:
    count = int(value)
    if count < 1:
        raise argparse.ArgumentTypeError("not a whole number above 0")
    return count


def _seconds(value: str) -> float:
    seconds = float(value)
    if not 0 < seconds < float("inf"):
        raise argparse.ArgumentTypeError("not a number of seconds above 0")
    return seconds


def _dollars(value: str) -> Decimal:
    try:
        amount = Decimal(value)
    except InvalidOperation:
        raise argparse.ArgumentTypeError("not an amount of dollars") from None
    if not (amount.is_finite() and amount >= 0):
        raise argparse.ArgumentTypeError("not an amount of dollars")
    return amount


def _add_throughput(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--system",
        choices=throughput.SYSTEMS,
        default=runs.SYSTEM,
        help="what sends the pages: this project's pipeline (avikala, the "
        "default) or the GLM-OCR SDK baseline as shipped (glmocr)",
    )
    parser.add_argument(
        "--engine",
        type=Path,
        required=True,
        metavar="FILE",
        help="a JSON file describing the engine, as a result file's `engine` does",
    )
    parser.add_argument(
        "--max-num-seqs",
        type=_count,
        required=True,
        metavar="N",
        help="the most requests the engine runs at once, as it was started with, "
        "by which it counts as saturated",
    )
    parser.add_argument(
        "--concurrency",
        type=_count,
        help="the pipeline's recognition requests in flight, and its documents at "
        "once (default: AVIKALA_CONCURRENCY, or 32)",
    )
    parser.add_argument("--run-id", help="name the run")
    parser.add_argument(
        "--wait-ready",
        type=_seconds,
        metavar="SECONDS",
        help="how long to wait for the engine before the first page (default: "
        "AVIKALA_WAIT_READY, or 900)",
    )
    _add_scoring(parser)


def _add_pipeline(parser: argparse.ArgumentParser) -> None:
    """What a run of this project's pipeline takes."""
    parser.add_argument(
        "--system",
        choices=[runs.SYSTEM],
        default=runs.SYSTEM,
        help="what parses the pages: this project's pipeline, configured by the "
        "AVIKALA_* variables as `avikala parse` is",
    )
    parser.add_argument(
        "--documents-at-once",
        type=_count,
        default=8,
        help="pages parsed side by side (default: 8)",
    )


def _add_run(parser: argparse.ArgumentParser, subset: str) -> None:
    """What a run that parses takes, whatever the benchmark and whichever system
    parses."""
    parser.add_argument(
        "--engine",
        type=Path,
        required=True,
        metavar="FILE",
        help="a JSON file describing the engine, as a result file's `engine` does",
    )
    parser.add_argument("--run-id", help="resume this run, or name a new one")
    parser.add_argument(
        "--reparse",
        action="store_true",
        help="parse again the pages of the run that were parsed under another "
        "configuration, such as another commit; without it such a run is refused "
        "before anything is parsed",
    )
    parser.add_argument(
        "--page",
        action="append",
        default=[],
        metavar="NAME",
        help=f"run only this {subset}, a subset; repeat it for more",
    )
    parser.add_argument(
        "--limit", type=_count, help="run only the first N pages, a subset"
    )
    parser.add_argument(
        "--wait-ready",
        type=_seconds,
        metavar="SECONDS",
        help="how long to wait for the engine before the first page (default: "
        "AVIKALA_WAIT_READY, or 900)",
    )


def _add_category(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--category",
        action="append",
        default=[],
        metavar="NAME",
        help="run only this olmOCR-bench category's PDFs and tests, a subset; "
        "repeat it for more",
    )


def _add_baseline(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--benchmark",
        choices=[omnidocbench.OmniDocBench.command, olmocrbench.COMMAND],
        default=omnidocbench.OmniDocBench.command,
        help="the benchmark the SDK parses (default: %(default)s)",
    )
    _add_category(parser)
    parser.add_argument(
        "--chunk-size",
        type=_count,
        default=baseline_glmocr.CHUNK,
        help="pages given to the SDK's batch command at a time "
        f"(default: {baseline_glmocr.CHUNK})",
    )
    _add_run(parser, "page")


def _add_scoring(parser: argparse.ArgumentParser) -> None:
    """What scoring takes, whether the pages were parsed now or before."""
    parser.add_argument(
        "--dataset",
        type=Path,
        metavar="DIR",
        help="a dataset other than the pinned one, such as the fixtures",
    )
    parser.add_argument(
        "--results", type=Path, metavar="DIR", help="where to write the result file"
    )
    parser.add_argument(
        "--runs",
        type=Path,
        metavar="DIR",
        help="where run directories are kept (default: ~/.cache/avikala/runs)",
    )


def _add_formula_metric(parser: argparse.ArgumentParser) -> None:
    """What OmniDocBench's scorer takes."""
    parser.add_argument(
        "--no-cdm",
        dest="cdm",
        action="store_false",
        help="score OmniDocBench without the formula metric, in the scorer's uv "
        "environment; the result then has no overall score",
    )
    parser.add_argument(
        "--workers", type=_count, help="OmniDocBench's scorer's worker processes"
    )


def _order(value: str) -> tuple[str, ...]:
    return tuple(value.split(","))


def _add_decision_files(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--question",
        type=Path,
        required=True,
        metavar="FILE",
        help="the decision: its options, wordings and target, as JSON",
    )
    parser.add_argument(
        "--labels",
        type=Path,
        required=True,
        metavar="FILE",
        help="the labels, as JSON Lines, kept outside the repository",
    )
    parser.add_argument(
        "--out", type=Path, required=True, metavar="FILE", help="what is written"
    )


def _add_engine(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--engine-url",
        required=True,
        metavar="URL",
        help="llama-server on this machine, such as http://127.0.0.1:8080",
    )
    parser.add_argument(
        "--model-file",
        type=Path,
        action="append",
        required=True,
        metavar="FILE",
        help="a file of the model, the one the engine serves among them, whose "
        "checksum is recorded; repeat it for more, such as a projector",
    )
    parser.add_argument(
        "--engine-args",
        metavar="TEXT",
        help="what the engine was started with that /props does not tell, to "
        "record; written as --engine-args=TEXT where TEXT starts with a dash",
    )
    parser.add_argument(
        "--timeout",
        type=_seconds,
        default=TIMEOUT_SECONDS,
        metavar="SECONDS",
        help="how long to wait for one answer (default: %(default)s)",
    )
    parser.add_argument(
        "--answers",
        type=Path,
        metavar="FILE",
        help="where answers are kept as they come (default: beside --out)",
    )


def _add_frozen(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--frozen",
        type=Path,
        required=True,
        metavar="FILE",
        help="what `decide freeze` wrote",
    )
    parser.add_argument(
        "--again",
        action="store_true",
        help="open a part of the labels that was opened before; the output says so",
    )
    parser.add_argument(
        "--trial",
        action="store_true",
        help="run on labels too few to test the decision; the output says so",
    )


def _add_decide(parser: argparse.ArgumentParser) -> None:
    steps = parser.add_subparsers(dest="step", required=True)
    purpose = "run a rule and a model on the choosing part, with the stress checks"
    chosen = steps.add_parser("choose", help=purpose, description=purpose)
    _add_decision_files(chosen)
    _add_engine(chosen)
    chosen.add_argument(
        "--again",
        action="store_true",
        help="choose on units that calibrate or test have read; the verdict is "
        "then exploratory",
    )
    chosen.add_argument(
        "--rule",
        required=True,
        metavar="MODULE:FUNCTION",
        help="the rule to beat",
    )
    chosen.add_argument("--model", required=True, help="the model's name")
    chosen.add_argument(
        "--model-revision",
        metavar="REVISION",
        help="where the model's files were taken from, such as their repository "
        "and commit, to record",
    )
    chosen.add_argument(
        "--wording", help="a wording of the question (default: its first)"
    )
    chosen.add_argument(
        "--other-wording",
        help="the wording of the stress check (default: another of the question's)",
    )
    chosen.add_argument(
        "--order",
        type=_order,
        action="append",
        default=[],
        metavar="NAMES",
        help="the options in the order to put them, separated by commas (default: "
        "the question's); given twice, the two orders are averaged",
    )
    purpose = "write down the rule and the model that were chosen"
    freezing = steps.add_parser("freeze", help=purpose, description=purpose)
    _add_decision_files(freezing)
    freezing.add_argument(
        "--chosen",
        type=Path,
        required=True,
        metavar="FILE",
        help="what `decide choose` wrote for the pair",
    )
    freezing.add_argument(
        "--despite-stress",
        action="store_true",
        help="freeze a model that did not pass the stress checks; the outputs say so",
    )
    purpose = "work out the frozen pair's cut-offs on the calibration part"
    calibrating = steps.add_parser("calibrate", help=purpose, description=purpose)
    _add_decision_files(calibrating)
    _add_engine(calibrating)
    _add_frozen(calibrating)
    purpose = "compare the frozen pair on the test part, once"
    testing = steps.add_parser("test", help=purpose, description=purpose)
    _add_decision_files(testing)
    _add_engine(testing)
    _add_frozen(testing)
    testing.add_argument(
        "--calibration",
        type=Path,
        required=True,
        metavar="FILE",
        help="what `decide calibrate` wrote for the frozen pair",
    )


def _decide(arguments: argparse.Namespace) -> int:
    step = cast(str, arguments.step)
    say = _say("decide")
    files = decisions.Files(
        question=cast(Path, arguments.question),
        labels=cast(Path, arguments.labels),
        out=cast(Path, arguments.out),
    )

    def engine() -> decisions.Engine:
        return decisions.Engine(
            url=cast(str, arguments.engine_url),
            model_files=tuple(cast("list[Path]", arguments.model_file)),
            args=cast("str | None", arguments.engine_args),
            timeout=cast(float, arguments.timeout),
            answers=cast("Path | None", arguments.answers),
        )

    try:
        if step == "choose":
            decisions.choose(
                decisions.ChooseArguments(
                    files=files,
                    engine=engine(),
                    rule=cast(str, arguments.rule),
                    model=cast(str, arguments.model),
                    model_revision=cast("str | None", arguments.model_revision),
                    wording=cast("str | None", arguments.wording),
                    other_wording=cast("str | None", arguments.other_wording),
                    orders=tuple(cast("list[tuple[str, ...]]", arguments.order)),
                    again=cast(bool, arguments.again),
                ),
                repository=_REPOSITORY,
                say=say,
            )
        elif step == "freeze":
            decisions.freeze(
                decisions.FreezeArguments(
                    files=files,
                    chosen=cast(Path, arguments.chosen),
                    despite_stress=cast(bool, arguments.despite_stress),
                ),
                say=say,
            )
        elif step == "calibrate":
            decisions.calibrate(
                decisions.CalibrateArguments(
                    files=files,
                    engine=engine(),
                    frozen=cast(Path, arguments.frozen),
                    again=cast(bool, arguments.again),
                    trial=cast(bool, arguments.trial),
                ),
                repository=_REPOSITORY,
                say=say,
            )
        else:
            decisions.compare(
                decisions.CompareArguments(
                    files=files,
                    engine=engine(),
                    frozen=cast(Path, arguments.frozen),
                    calibration=cast(Path, arguments.calibration),
                    again=cast(bool, arguments.again),
                    trial=cast(bool, arguments.trial),
                ),
                repository=_REPOSITORY,
                say=say,
            )
    except decisions.ERRORS as failed:
        say(f"error: {failed}")
        return 1
    return 0


def _recorded(argv: Sequence[str]) -> str:
    """The command line of this invocation, as its run records it."""
    return recorded_command([_PROGRAM, *argv], _REPOSITORY)


def _say(command: str) -> Callable[[str], None]:
    def say(line: str) -> None:
        print(f"{_PROGRAM} {command}: {line}", file=sys.stderr, flush=True)

    return say


def _omnidocbench(arguments: argparse.Namespace, argv: Sequence[str]) -> int:
    return omnidocbench.run(
        omnidocbench.Arguments(
            engine=cast(Path, arguments.engine),
            command=_recorded(argv),
            dataset=cast("Path | None", arguments.dataset),
            run_id=cast("str | None", arguments.run_id),
            page_names=tuple(cast("list[str]", arguments.page)),
            limit=cast("int | None", arguments.limit),
            documents_at_once=cast(int, arguments.documents_at_once),
            wait_ready=cast("float | None", arguments.wait_ready),
            cdm=cast(bool, arguments.cdm),
            workers=cast("int | None", arguments.workers),
            results=cast("Path | None", arguments.results),
            runs=cast("Path | None", arguments.runs),
            reparse=cast(bool, arguments.reparse),
        ),
        environ=os.environ,
        repository=_REPOSITORY,
        say=_say("omnidocbench"),
    )


def _olmocrbench(arguments: argparse.Namespace, argv: Sequence[str]) -> int:
    return olmocrbench.run(
        olmocrbench.Arguments(
            engine=cast(Path, arguments.engine),
            command=_recorded(argv),
            dataset=cast("Path | None", arguments.dataset),
            run_id=cast("str | None", arguments.run_id),
            page_names=tuple(cast("list[str]", arguments.page)),
            categories=tuple(cast("list[str]", arguments.category)),
            limit=cast("int | None", arguments.limit),
            documents_at_once=cast(int, arguments.documents_at_once),
            wait_ready=cast("float | None", arguments.wait_ready),
            results=cast("Path | None", arguments.results),
            runs=cast("Path | None", arguments.runs),
            reparse=cast(bool, arguments.reparse),
        ),
        environ=os.environ,
        repository=_REPOSITORY,
        say=_say("olmocrbench"),
    )


def _baseline(arguments: argparse.Namespace, argv: Sequence[str]) -> int:
    return baseline_glmocr.run(
        baseline_glmocr.Arguments(
            engine=cast(Path, arguments.engine),
            command=_recorded(argv),
            benchmark=cast(str, arguments.benchmark),
            dataset=cast("Path | None", arguments.dataset),
            run_id=cast("str | None", arguments.run_id),
            page_names=tuple(cast("list[str]", arguments.page)),
            categories=tuple(cast("list[str]", arguments.category)),
            limit=cast("int | None", arguments.limit),
            chunk_size=cast(int, arguments.chunk_size),
            wait_ready=cast("float | None", arguments.wait_ready),
            cdm=cast(bool, arguments.cdm),
            workers=cast("int | None", arguments.workers),
            results=cast("Path | None", arguments.results),
            runs=cast("Path | None", arguments.runs),
            reparse=cast(bool, arguments.reparse),
        ),
        environ=os.environ,
        repository=_REPOSITORY,
        say=_say("baseline-glmocr"),
    )


def _score(arguments: argparse.Namespace, argv: Sequence[str]) -> int:
    say = _say("score")
    run_id = cast(str, arguments.run_id)
    directory = cast("Path | None", arguments.runs)
    command = _recorded(argv)
    dataset = cast("Path | None", arguments.dataset)
    results = cast("Path | None", arguments.results)
    cdm = cast(bool, arguments.cdm)
    workers = cast("int | None", arguments.workers)
    unmerged = cast(bool, arguments.unmerged_formula_numbers)
    # The run says which benchmark it parsed, and so which scorer it takes.
    if (
        not unmerged
        and runs.benchmark_of(run_id, directory, _REPOSITORY) == olmocrbench.NAME
    ):
        if not cdm or workers is not None:
            say("error: --no-cdm and --workers are OmniDocBench's")
            return 1
        return olmocrbench.score(
            olmocrbench.ScoreArguments(
                run_id=run_id,
                command=command,
                dataset=dataset,
                results=results,
                runs=directory,
            ),
            environ=os.environ,
            repository=_REPOSITORY,
            say=say,
        )
    scored = baseline_glmocr.diagnose if unmerged else omnidocbench.score
    return scored(
        omnidocbench.ScoreArguments(
            run_id=run_id,
            command=command,
            dataset=dataset,
            cdm=cdm,
            workers=workers,
            results=results,
            runs=directory,
        ),
        environ=os.environ,
        repository=_REPOSITORY,
        say=say,
    )


def _throughput(arguments: argparse.Namespace, argv: Sequence[str]) -> int:
    return throughput.run(
        throughput.Arguments(
            engine=cast(Path, arguments.engine),
            command=_recorded(argv),
            max_num_seqs=cast(int, arguments.max_num_seqs),
            system=cast(str, arguments.system),
            concurrency=cast("int | None", arguments.concurrency),
            dataset=cast("Path | None", arguments.dataset),
            run_id=cast("str | None", arguments.run_id),
            wait_ready=cast("float | None", arguments.wait_ready),
            results=cast("Path | None", arguments.results),
            runs=cast("Path | None", arguments.runs),
        ),
        environ=os.environ,
        repository=_REPOSITORY,
        say=_say("throughput"),
    )


def _cost(arguments: argparse.Namespace) -> int:
    return cost.record_session(
        cast(Path, arguments.result),
        repository=_REPOSITORY,
        runs_directory=cast("Path | None", arguments.runs),
        metered_before=cast("Decimal | None", arguments.metered_before),
        say=_say("cost"),
    )


def _add_failures(parser: argparse.ArgumentParser) -> None:
    actions = parser.add_subparsers(dest="action", required=True)
    purpose = "write each case's document and its answer into a folder"
    made = actions.add_parser("make", help=purpose, description=purpose)
    made.add_argument("directory", type=Path, metavar="DIR")
    purpose = "score a folder of a reader's outputs: <case>.json, .md or .failed"
    scored = actions.add_parser("score", help=purpose, description=purpose)
    scored.add_argument("directory", type=Path, metavar="DIR")
    scored.add_argument(
        "--all",
        dest="everything",
        action="store_true",
        help="print the expectations that are right too",
    )


def _failures(arguments: argparse.Namespace) -> int:
    say = _say("failures")
    directory = cast(Path, arguments.directory)
    if arguments.action == "make":
        return failures.make(directory, say)
    return failures.score_command(
        directory, say, everything=cast(bool, arguments.everything)
    )


def _draw_charts(root: Path) -> int:
    try:
        written = charts.write(root)
    except charts.ChartError as refused:
        print(f"{_PROGRAM} charts: error: {refused}", file=sys.stderr)
        return 1
    for path in written:
        print(f"wrote {path.relative_to(root).as_posix()}")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog=_PROGRAM, description="The evaluation harness."
    )
    commands = parser.add_subparsers(dest="command", required=True)
    purpose = "download a benchmark's dataset, or the baseline's layout model"
    fetch = commands.add_parser("fetch", help=purpose, description=purpose)
    fetch.add_argument("benchmark", choices=[*datasets.DATASETS, _LAYOUT])
    purpose = "run a system on OmniDocBench and score it"
    omni = commands.add_parser("omnidocbench", help=purpose, description=purpose)
    _add_pipeline(omni)
    _add_run(omni, "page")
    _add_scoring(omni)
    _add_formula_metric(omni)
    purpose = "run a system on olmOCR-bench and score it"
    olmocr = commands.add_parser(olmocrbench.COMMAND, help=purpose, description=purpose)
    _add_pipeline(olmocr)
    _add_run(olmocr, "PDF (such as tables/a.pdf)")
    _add_category(olmocr)
    _add_scoring(olmocr)
    purpose = "run the GLM-OCR SDK baseline on a benchmark and score it"
    baseline = commands.add_parser("baseline-glmocr", help=purpose, description=purpose)
    _add_baseline(baseline)
    _add_scoring(baseline)
    _add_formula_metric(baseline)
    purpose = "score a benchmark run's predictions again, parsing nothing"
    score = commands.add_parser("score", help=purpose, description=purpose)
    score.add_argument("--run-id", required=True, help="the run to score")
    score.add_argument(
        "--unmerged-formula-numbers",
        action="store_true",
        help="of a baseline run: format its raw JSON again with formula-number "
        "merging off and score that, as a diagnostic",
    )
    _add_scoring(score)
    _add_formula_metric(score)
    purpose = "measure a system's pages per second and engine cost on OmniDocBench"
    measure = commands.add_parser("throughput", help=purpose, description=purpose)
    _add_throughput(measure)
    purpose = "record beside a throughput run's engine cost what the session cost"
    priced = commands.add_parser("cost", help=purpose, description=purpose)
    priced.add_argument("result", type=Path, help="the throughput run's result file")
    priced.add_argument(
        "--metered-before",
        type=_dollars,
        metavar="DOLLARS",
        help="the month's metered cost before the session, as `just modal-spend` "
        "shows it (default: what was read when the run started). Give it if "
        "anything ran in the 24 hours before the run",
    )
    priced.add_argument(
        "--runs",
        type=Path,
        metavar="DIR",
        help="where run directories are kept (default: ~/.cache/avikala/runs)",
    )
    purpose = "the failure set: our own pages, and what a reader gets wrong on them"
    failing = commands.add_parser("failures", help=purpose, description=purpose)
    _add_failures(failing)
    purpose = "draw the charts and the benchmark page"
    charted = commands.add_parser("charts", help=purpose, description=purpose)
    charted.add_argument(
        "--root",
        type=Path,
        default=Path(),
        help="the repository whose results/ are drawn (default: the current directory)",
    )
    purpose = "test a typed decision: a plain rule against a decision model"
    decide = commands.add_parser("decide", help=purpose, description=purpose)
    _add_decide(decide)
    argv = sys.argv[1:] if argv is None else argv
    arguments = parser.parse_args(argv)
    command = cast(str, arguments.command)
    if command == "omnidocbench":
        return _omnidocbench(arguments, argv)
    if command == olmocrbench.COMMAND:
        return _olmocrbench(arguments, argv)
    if command == "baseline-glmocr":
        return _baseline(arguments, argv)
    if command == "score":
        return _score(arguments, argv)
    if command == "fetch":
        return _fetch(cast(str, arguments.benchmark))
    if command == "throughput":
        return _throughput(arguments, argv)
    if command == "cost":
        return _cost(arguments)
    if command == "failures":
        return _failures(arguments)
    if command == "decide":
        return _decide(arguments)
    return _draw_charts(cast(Path, arguments.root))


def _fetch(benchmark: str) -> int:
    try:
        if benchmark == _LAYOUT:
            manifest = glmocr_sdk.LAYOUT
            directory, under = glmocr_sdk.layout_dir(), ""
        else:
            manifest = datasets.load_manifest(benchmark)
            directory, under = datasets.dataset_dir(benchmark), "datasets/"
        print(
            f"{benchmark}: {len(manifest.files)} files, {manifest.total_bytes} "
            f"bytes, into {directory}",
            flush=True,
        )
        report = datasets.fetch(
            manifest, directory, endpoint=datasets.HUB_ENDPOINT, under=under
        )
    except (datasets.FetchError, OSError) as error:
        print(
            f"{_PROGRAM} fetch: {error}\nOnce that is put right, run it again: "
            "the files already checked are kept.",
            file=sys.stderr,
        )
        return 1
    print(
        f"{benchmark}: every file is there and checked: "
        f"{len(report.downloaded)} downloaded, {len(report.kept)} already there"
    )
    return 0
