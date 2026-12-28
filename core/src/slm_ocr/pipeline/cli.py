"""The ``slm-ocr`` command.

``parse`` turns a document into its result, a thin wrapper on ``Pipeline``
(C16), ``setup`` fetches what ``parse`` needs on this computer, ``check`` checks
the tables of a result, ``tables`` writes them as an Excel file or CSV files,
``models fetch`` downloads the layout model's weights alone, and ``app`` opens
the app of ``slm-ocr-app`` where that is installed (C309).

``parse`` is configured by flags and ``SLM_OCR_*`` variables, a flag winning
over its variable, and a variable that is empty counting as not set (C30). Given
no engine's address, it starts the local engine (``slm_ocr.local``) and ends it
when it is done. Its exit codes are 0 for a result with no failed element, 3 for
one with some, 1 for a failed parse or a command that could not run, 2 for a
wrong command line or variable, and 130 if it was stopped with Ctrl-C.
``setup`` exits with 0, 1, 2 or 130. ``check`` exits with 0 if it found nothing,
3 with findings, 1 if it could not be made and 2 for a wrong command line.
``tables`` and ``models fetch`` exit with 0, 1 or 2.
"""

import argparse
import asyncio
import importlib
import os
import re
import stat
import sys
from collections.abc import Mapping, Sequence
from contextlib import suppress
from dataclasses import replace
from pathlib import Path
from typing import TYPE_CHECKING, NoReturn, TextIO

import httpx
from pydantic import SecretStr, ValidationError

from slm_ocr.engine import EngineError, EngineTimeoutError
from slm_ocr.local import engine, setup
from slm_ocr.local.engine import Local, LocalEngineError
from slm_ocr.pipeline import export_command, models
from slm_ocr.pipeline.config import Shape
from slm_ocr.pipeline.documents import MAX_DOCUMENT_BYTES
from slm_ocr.pipeline.export import ExportError
from slm_ocr.pipeline.profiles import load_profile
from slm_ocr.pipeline.settings import (
    HEADER_FLAG,
    HEADERS_VARIABLE,
    REPORT_FLAG,
    REPORT_VARIABLE,
    SETTINGS,
    VARIABLES,
    Options,
    SettingsError,
    read_options,
)
from slm_ocr.pipeline.table_check import Answer, Report, Why, check_result
from slm_ocr.result import Result

# Imported by ``_pipeline`` when a parse is made, and here only for its types.
if TYPE_CHECKING:
    from slm_ocr.pipeline.parsing import ParseOutcome, Pipeline

__all__ = ["VARIABLES", "main"]
"""``VARIABLES`` is every variable that configures ``parse``."""

# By ``Outcome``.
_EXIT_CODES = {"succeeded": 0, "partial": 3, "failed": 1}

# A local engine takes its time, and reads two requests at once.
_LOCAL_TIMEOUT = "1800"
_LOCAL_START_SECONDS = 600.0

_GIVE_AN_ENGINE = (
    "give the address of an engine with --engine-url (or SLM_OCR_ENGINE_URL), "
    "with --model and --profile"
)

# As much of an argument as names a flag.
_FLAG_NAME = re.compile(r"--[A-Za-z][A-Za-z-]*")


def _standard_error() -> TextIO | None:
    """``sys.stderr``, which is ``None`` in a process started with it closed, as
    by ``2>&-``."""
    return sys.stderr


def _say(line: str) -> None:
    """Write ``line`` to standard error, if there is one. ``print`` would write
    it to standard output if given ``None``."""
    if (stream := _standard_error()) is not None:
        print(line, file=stream)


def _flush_standard_error() -> None:
    if (stream := _standard_error()) is not None:
        stream.flush()


def _without_typed_text(message: str) -> str:
    """``message``, a usage error, without what ``argparse`` quotes in it of the
    command line."""
    before, found, after = message.partition("invalid choice: ")
    if found:
        # The choices are argparse's own, and come last.
        choices = after.rpartition("(choose from ")[2]
        return f"{before}invalid choice (choose from {choices}"
    before, found, _ = message.partition("ignored explicit argument")
    return before + found


class _ArgumentParser(argparse.ArgumentParser):
    """A parser whose errors quote nothing that was typed and not recognised, as
    any of it can be a header's secret. Its subparsers are of this class too."""

    def error(self, message: str) -> NoReturn:
        if _standard_error() is None:
            sys.exit(2)  # ``argparse`` would write the usage to standard output.
        super().error(_without_typed_text(message))


def _parser(local: Local) -> argparse.ArgumentParser:
    parser = _ArgumentParser(
        prog="slm-ocr",
        description="Turn documents into Markdown and elements.",
        allow_abbrev=False,
    )
    commands = parser.add_subparsers(required=True, metavar="command")

    parse = commands.add_parser(
        "parse",
        help="turn a document into its result",
        description="Parse a PDF, PNG or JPEG and write its result as JSON. "
        "Without --engine-url it starts the local engine that `slm-ocr setup` "
        "fetched, and ends it when it is done; then --model, --profile, "
        "--concurrency and the two timeouts need not be given.",
        epilog="Each option but those naming the input and output files can be "
        "set by the variable in brackets; a flag wins over its variable. Exit "
        "status: 0 succeeded, 3 partial (at least one element failed), 1 failed, "
        "2 a wrong command line or variable, 130 stopped.",
        allow_abbrev=False,
    )
    _add_parse_arguments(parse)
    parse.set_defaults(run=_parse, parser=parse)

    command = commands.add_parser(
        "setup",
        help="fetch what parse needs on this computer",
        description="List the layout model, the engine and the recogniser's "
        "weights, with the source, size and licence of each, ask once, download "
        "what is missing and check it.",
        allow_abbrev=False,
    )
    _add_setup_arguments(command, local)
    command.set_defaults(run=_setup)

    check = commands.add_parser(
        "check",
        help="check the tables of a result",
        description="Check the shape of each table of a result and the totals it "
        "states. The findings are written to standard error, and as JSON to "
        "standard output. A total that could not be judged is counted, and listed "
        "only with --unjudged.",
        epilog="Exit status: 0 no finding, 3 at least one, 1 the check could not "
        "be made, 2 a wrong command line. A total that does not add up can be the "
        "document's own mistake.",
        allow_abbrev=False,
    )
    check.add_argument("result", type=Path, help="a result, as parse writes it")
    check.add_argument(
        "--output",
        type=Path,
        metavar="FILE",
        help="write the JSON there, not to standard output",
    )
    check.add_argument(
        "--unjudged",
        action="store_true",
        help="also list the stated totals that could not be judged",
    )
    check.set_defaults(run=_check)

    tables = commands.add_parser(
        "tables",
        help="write the tables of a result as an Excel file or CSV files",
        description="Write the tables of a result, with what the check finds in "
        "them, as an Excel file, CSV files or both.",
        epilog="Exit status: 0 written, whatever the findings, 1 it could not be "
        "written, 2 a wrong command line.",
        allow_abbrev=False,
    )
    tables.add_argument("result", type=Path, help="a result, as parse writes it")
    export_command.add_arguments(tables)
    tables.set_defaults(run=_tables, parser=tables)
    # For the help alone: `main` hands the command's arguments to the app, which
    # reads them itself.
    commands.add_parser(
        "app",
        help="open the app in a browser, to read documents on this computer",
        add_help=False,
    )

    model_commands = commands.add_parser(
        "models", help="manage model weights", allow_abbrev=False
    ).add_subparsers(required=True, metavar="subcommand")
    fetch = model_commands.add_parser(
        "fetch",
        help="download the layout model's weights and check them",
        allow_abbrev=False,
    )
    fetch.add_argument(
        "--models-dir",
        type=Path,
        help=f"where to keep them (default: ${models.MODELS_DIR_VARIABLE}, "
        "or ~/.cache/slm-ocr/models)",
    )
    fetch.set_defaults(run=_fetch)
    return parser


def _add_setup_arguments(command: argparse.ArgumentParser, local: Local) -> None:
    command.add_argument(
        "--profile",
        choices=sorted(local.pins.recognisers),
        default=engine.DEFAULT_PROFILE,
        help=f"the recogniser to fetch (default: {engine.DEFAULT_PROFILE})",
    )
    command.add_argument(
        "-y", "--yes", action="store_true", help="download without asking"
    )
    command.add_argument(
        "--models-dir",
        type=Path,
        help=f"where to keep the layout model (default: ${models.MODELS_DIR_VARIABLE}, "
        "or ~/.cache/slm-ocr/models)",
    )


def _add_parse_arguments(parse: argparse.ArgumentParser) -> None:
    parse.add_argument("file", type=Path, help="the document")
    parse.add_argument(
        "--output",
        type=Path,
        metavar="FILE",
        help="write the result there, not to standard output",
    )
    parse.add_argument(
        "--markdown",
        type=Path,
        metavar="FILE",
        help="also write the result's Markdown there",
    )
    export_command.add_arguments(parse)
    for setting in SETTINGS:
        parse.add_argument(
            setting.flag,
            metavar=setting.metavar,
            help=f"{setting.help} [{setting.variable}]",
        )
    parse.add_argument(
        HEADER_FLAG,
        action="append",
        metavar="'NAME: VALUE'",
        help="a header sent to the engine with every request; repeat it for more "
        f"[{HEADERS_VARIABLE}, one header a line]",
    )
    parse.add_argument(
        REPORT_FLAG,
        action="store_true",
        help=f"write the parse report to standard error [{REPORT_VARIABLE}]",
    )


def _fetch(arguments: argparse.Namespace, transport: httpx.BaseTransport | None) -> int:
    try:
        directory = models.fetch_layout_model(arguments.models_dir, transport=transport)
    except (models.ModelError, OSError) as error:
        _say(f"slm-ocr: {error}")
        return 1
    print(directory)
    return 0


def _saved_result(path: Path) -> Result | None:
    """The result in the file at ``path``, or ``None`` with what is wrong said."""
    try:
        return Result.model_validate_json(path.read_bytes())
    except OSError as error:
        _say(f"slm-ocr: the result cannot be read: {error.strerror or 'an error'}")
    except ValidationError:
        # Its message would quote the file, which holds a document's text.
        _say("slm-ocr: the file is not a result of result.v1")
    return None


def _tables(
    arguments: argparse.Namespace, transport: httpx.BaseTransport | None
) -> int:
    parser: argparse.ArgumentParser = arguments.parser
    if arguments.tables is None and arguments.tables_csv is None:
        parser.error("give --tables FILE.xlsx, --tables-csv FOLDER or both")
    if why := export_command.cannot_write(arguments, parser):
        _say(f"slm-ocr: {why}")
        return 1
    if (result := _saved_result(arguments.result)) is None:
        return 1
    try:
        export_command.write(arguments, result, _say)
    except (ExportError, OSError) as error:
        _say(f"slm-ocr: {error}")
        return 1
    return 0


def _check(arguments: argparse.Namespace, transport: httpx.BaseTransport | None) -> int:
    if (result := _saved_result(arguments.result)) is None:
        return 1
    report = check_result(result)
    _say_findings(report, unjudged=arguments.unjudged)
    listed = report
    if not arguments.unjudged:
        judged = (
            t
            for t in report.totals
            if t.answer is not Answer.NOT_JUDGED or t.why is Why.RAISED_DIGITS
        )
        listed = report.model_copy(update={"totals": tuple(judged)})
    written = listed.model_dump_json(indent=2).encode() + b"\n"
    try:
        _write_json(written, arguments.output)
    except OSError as error:
        _say(f"slm-ocr: {error}")
        return 1
    return _EXIT_CODES["partial"] if report.findings else 0


def _place(page: int, element_id: str) -> str:
    # The ID comes from the file, and could hold a terminal's control codes.
    name = element_id if element_id.isprintable() else repr(element_id)
    return f"page {page}, element {name}"


def _say_findings(report: Report, *, unjudged: bool) -> None:
    for found in report.findings:
        _say(f"{_place(found.page, found.element_id)}: {found.message}")
    answers = [total.answer for total in report.totals]
    # What is not summed for raised digits is said whether asked for or not.
    for total in report.totals:
        said = unjudged or total.why is Why.RAISED_DIGITS
        if said and total.answer is Answer.NOT_JUDGED:
            _say(
                f"{_place(total.page, total.element_id)}: the total in row "
                f"{total.row}, column {total.column} could not be judged: "
                f"{total.why_not}."
            )
    _say(
        f"slm-ocr: tables checked: {report.tables}, not checked: "
        f"{len(report.not_read)}; findings: {len(report.findings)}; stated totals "
        f"that hold: {answers.count(Answer.HOLDS)}, do not add up: "
        f"{answers.count(Answer.DOES_NOT_HOLD)}, could not be judged: "
        f"{answers.count(Answer.NOT_JUDGED)}"
    )


def _write_json(written: bytes, output: Path | None) -> None:
    """Write ``written`` to ``output``, or to standard output."""
    if output is not None:
        output.write_bytes(written)
    else:
        # As bytes, so that it is UTF-8 whatever the locale says.
        sys.stdout.flush()
        sys.stdout.buffer.write(written)


def _setup(arguments: argparse.Namespace, transport: httpx.BaseTransport | None) -> int:
    return setup.run(
        arguments.local,
        arguments.profile,
        models_dir=arguments.models_dir,
        yes=arguments.yes,
    )


def _options(
    arguments: argparse.Namespace, defaults: Mapping[str, str] | None = None
) -> Options:
    """The flags and variables, checked. A wrong one exits with status 2.

    ``defaults`` holds, by flag, what stands for a setting that neither its flag
    nor its variable gives.
    """
    parser: argparse.ArgumentParser = arguments.parser
    flags = {
        setting.flag: value
        for setting in SETTINGS
        if (value := getattr(arguments, setting.name)) is not None
    }
    for setting in SETTINGS:
        default = (defaults or {}).get(setting.flag)
        if default is not None and not os.environ.get(setting.variable):
            flags.setdefault(setting.flag, default)
    try:
        return read_options(
            os.environ,
            flags=flags,
            header_lines=arguments.engine_header,
            report=arguments.report,
        )
    except SettingsError as error:
        parser.error(str(error))


class _CannotParseError(Exception):
    """Why a parse could not be made, for the person who asked for it."""


def _pipeline() -> "type[Pipeline]":
    """``Pipeline``, imported with what is written to the standard error file
    descriptor discarded.

    Importing it imports ONNX Runtime, whose native logger can write a warning
    there as it starts, about a device of a virtual machine that it cannot make
    out. Nothing can turn that down beforehand, and the command's standard error
    holds its own output: the parse report and why it failed. An import that
    fails still raises.
    """
    _flush_standard_error()
    try:
        kept = os.dup(2)
    except OSError:  # It is closed, so there is nothing to keep clean.
        kept = None
    try:
        if kept is not None:
            with Path(os.devnull).open("wb") as nowhere:
                os.dup2(nowhere.fileno(), 2)
        from slm_ocr.pipeline.parsing import Pipeline
    finally:
        if kept is not None:
            _flush_standard_error()
            os.dup2(kept, 2)
            os.close(kept)
    return Pipeline


def _document(path: Path) -> bytes | int:
    """The bytes of the document at ``path``, or for a file over the limit only
    its size, so that it is not read. A pipe or a device has no size to go by,
    and is read."""
    status = path.stat()
    if stat.S_ISREG(status.st_mode) and status.st_size > MAX_DOCUMENT_BYTES:
        return status.st_size
    return path.read_bytes()


async def _parsed(
    pipeline_type: "type[Pipeline]", options: Options, document: bytes | int
) -> "ParseOutcome":
    async with pipeline_type(options.config) as pipeline:
        if options.wait_ready is not None:
            try:
                await pipeline.wait_until_ready(timeout=options.wait_ready)
            except EngineTimeoutError as error:
                raise _CannotParseError(str(error)) from error  # It says "not ready".
            except EngineError as error:
                raise _CannotParseError(f"the engine was not ready: {error}") from error
        if isinstance(document, int):
            return pipeline.refuse_size(document)
        return await pipeline.parse(document)


def _parse(arguments: argparse.Namespace, transport: httpx.BaseTransport | None) -> int:
    # An empty variable counts as not set.
    given = arguments.engine_url is not None or os.environ.get("SLM_OCR_ENGINE_URL")
    # Before any work: a parse whose tables cannot be written is not started.
    if why := export_command.cannot_write(arguments, arguments.parser):
        _say(f"slm-ocr: {why}")
        return 1
    try:
        if given:
            return _parse_with(arguments, _options(arguments))
        return _parse_locally(arguments)
    except KeyboardInterrupt:
        _say("slm-ocr: stopped")
        return 130


def _read(path: Path) -> bytes | int | None:
    """``_document``, or ``None`` with what is wrong said."""
    try:
        return _document(path)
    except OSError as error:
        # The path is not quoted: with a header's quotes forgotten, what was
        # taken for the document can be the header's secret.
        _say(f"slm-ocr: the document cannot be read: {error.strerror or 'an error'}")
        return None


def _parse_with(arguments: argparse.Namespace, options: Options) -> int:
    """A parse against the engine at the address that was given."""
    if (document := _read(arguments.file)) is None:
        return 1
    try:
        return _finish(arguments, options, _pipeline(), document)
    except (
        _CannotParseError,
        models.ModelError,
        ExportError,
        OSError,
    ) as error:
        _say(f"slm-ocr: {error}")
        return 1


def _local_options(arguments: argparse.Namespace) -> tuple[str, Options]:
    """The recogniser profile and the settings of a parse with the local engine,
    but for its address and key, which it has once it runs."""
    parser: argparse.ArgumentParser = arguments.parser
    local: Local = arguments.local
    for flag, given in (
        ("--model", arguments.model or os.environ.get("SLM_OCR_MODEL")),
        ("--engine-header", arguments.engine_header),
    ):
        if given:
            _say(
                "slm-ocr: without an engine's address parse starts the local engine, "
                f"which takes no {flag}"
            )
            # As the worker says it, which reads the same settings (C83).
            parser.error("--engine-url (or SLM_OCR_ENGINE_URL) is required")
    named = arguments.profile or os.environ.get("SLM_OCR_PROFILE")
    name = named or engine.DEFAULT_PROFILE
    recogniser = local.pins.recognisers.get(name)
    options = _options(
        arguments,
        {
            "--engine-url": f"http://{engine.HOST}:{engine.PORT}",
            "--model": recogniser.served_as if recogniser else name,
            "--profile": name,
            "--concurrency": str(engine.SLOTS),
            "--read-timeout": _LOCAL_TIMEOUT,
            "--overall-timeout": _LOCAL_TIMEOUT,
        },
    )
    if recogniser is None:
        parser.error(
            f"the local engine reads with {', '.join(local.pins.recognisers)}; "
            "for another profile, give --engine-url"
        )
    if (
        not named
        and options.config.shape == Shape.SINGLE_STAGE
        and not load_profile(name).reads_whole_pages
    ):
        whole = " or ".join(
            f"--profile {each}"
            for each in local.pins.recognisers
            if load_profile(each).reads_whole_pages
        )
        parser.error(
            f"a single-stage parse needs {whole}: the default recogniser, {name}, "
            "has no prompt for a whole page"
        )
    return name, options


def _set_up_instead(local: Local, default: str) -> str:
    """What to say where the files of ``default`` are not there and another
    recogniser's are, as after an update from a version with another default."""
    others: list[str] = []
    for name in local.pins.recognisers:
        # A folder that cannot be read says nothing of what is in it.
        with suppress(OSError):
            if name != default and all(
                path.is_file() and path.stat().st_size == pinned.size
                for pinned, path in local.installed(name)
            ):
                others.append(name)
    if not others:
        return ""
    named = " or ".join(f"--profile {name}" for name in others)
    return f" To read with what is set up here, add {named}."


def _parse_locally(arguments: argparse.Namespace) -> int:
    """A parse with the local engine, started for it and ended after it."""
    local: Local = arguments.local
    name, options = _local_options(arguments)
    if (reason := engine.unsupported(local, name)) is not None:
        _say(f"slm-ocr: no engine was given, and {reason}: {_GIVE_AN_ENGINE}")
        return 1
    try:
        engine.check_installed(local, name)
    except (LocalEngineError, OSError) as error:
        setup_command = engine.with_options(
            "slm-ocr setup", name, options.config.models_dir
        )
        named = arguments.profile or os.environ.get("SLM_OCR_PROFILE")
        instead = "" if named else _set_up_instead(local, name)
        _say(f"slm-ocr: {error}. Run `{setup_command}`, or {_GIVE_AN_ENGINE}.{instead}")
        return 1
    try:
        if options.config.shape == Shape.TWO_STAGE:  # Before the engine is loaded.
            models.check_layout_model(
                options.config.models_dir, files=local.layout_files
            )
        if (document := _read(arguments.file)) is None:
            return 1
        pipeline = _pipeline()
        if isinstance(document, int):  # Refused without an engine.
            return _finish(arguments, options, pipeline, document)
        _say(f"slm-ocr: starting the local engine with {name}")
        return _with_local_engine(arguments, options, pipeline, document, name)
    except (
        _CannotParseError,
        LocalEngineError,
        models.ModelError,
        ExportError,
        OSError,
    ) as error:
        _say(f"slm-ocr: {error}")
        return 1


def _with_local_engine(
    arguments: argparse.Namespace,
    options: Options,
    pipeline: "type[Pipeline]",
    document: bytes,
    name: str,
) -> int:
    with engine.running(
        arguments.local,
        name,
        timeout=options.wait_ready or _LOCAL_START_SECONDS,
        max_tokens=options.config.recognition.max_tokens,
    ) as running:
        headers = {"Authorization": SecretStr(f"Bearer {running.key}")}
        at = {"base_url": running.url, "headers": headers}
        config = options.config.model_copy(
            update={"engine": options.config.engine.model_copy(update=at)}
        )
        # It is ready, so there is nothing to wait for.
        options = replace(options, config=config, wait_ready=None)
        outcome = asyncio.run(_parsed(pipeline, options, document))
        if running.stopped():
            raise LocalEngineError(
                "the local engine stopped during the parse, for want of memory or "
                f"another reason it has written to {running.log}"
            )
        running.failed = bool(outcome.report.failures)
    # The engine has ended, so a result that cannot be written leaves no log.
    _write(arguments, options, outcome)
    if running.failed:
        _say(f"slm-ocr: what the local engine wrote is in {running.log}")
    return _EXIT_CODES[outcome.outcome]


def _finish(
    arguments: argparse.Namespace,
    options: Options,
    pipeline: "type[Pipeline]",
    document: bytes | int,
) -> int:
    outcome = asyncio.run(_parsed(pipeline, options, document))
    _write(arguments, options, outcome)
    return _EXIT_CODES[outcome.outcome]


def _write(
    arguments: argparse.Namespace, options: Options, outcome: "ParseOutcome"
) -> None:
    """Write what was asked for of ``outcome``: the report, and the result, its
    Markdown and its tables, or for a failed parse, which has no result, the
    error."""
    if options.report:
        _say(outcome.report.model_dump_json())
    if outcome.error is not None:
        _say(f"slm-ocr: {outcome.error.code}: {outcome.error.message}")
    if outcome.result is None:
        return
    if arguments.markdown is not None:
        arguments.markdown.write_bytes(outcome.result.markdown.encode())
    written = outcome.result.model_dump_json(indent=2).encode() + b"\n"
    _write_json(written, arguments.output)
    # Last, so that tables that cannot be written leave the result.
    export_command.write(arguments, outcome.result, _say)


def _app(arguments: Sequence[str]) -> int:
    """``slm-ocr app``, which is the package ``slm-ocr-app``'s: this one does not
    depend on it, and an installation without it, such as an image, has no app."""
    try:
        app = importlib.import_module("slm_ocr_app.cli")
    except ModuleNotFoundError as error:
        if error.name != "slm_ocr_app":
            raise
        _say(
            "slm-ocr: the app is not installed. It runs from a checkout of the "
            "repository: there, run `uv run slm-ocr app`."
        )
        return 1
    return app.main(arguments)


def main(
    argv: Sequence[str] | None = None,
    *,
    transport: httpx.BaseTransport | None = None,
    local: Local | None = None,
) -> int:
    """Run the command in ``argv``, and return its exit code.

    A wrong command line exits with status 2. ``transport`` takes the place of
    the network in tests of ``models fetch``, and ``local`` the place of the
    local engine in tests of it.
    """
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["app"]:
        return _app(argv[1:])
    local = local or Local()
    parser = _parser(local)
    arguments, unknown = parser.parse_known_args(argv)
    if unknown:
        names = [
            flag.group() for argument in unknown if (flag := _FLAG_NAME.match(argument))
        ]
        parser.error(f"unrecognized arguments: {' '.join(names) or '(not shown)'}")
    arguments.local = local
    return arguments.run(arguments, transport)
