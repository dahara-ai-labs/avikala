"""The ``slm-ocr`` command.

``parse`` turns a document into its result, a thin wrapper on ``Pipeline``
(C16), ``check`` checks the tables of a result, ``models fetch`` downloads the
layout model's weights, and ``app`` opens the app of ``slm-ocr-app`` where that
is installed (C309).

With ``--figures`` it also saves each figure as a picture (``figure_files``),
which the Markdown file then links. The result and the Markdown are written
before the pictures, so that nothing that goes wrong with one costs the parse.

``parse`` is configured by flags and ``SLM_OCR_*`` variables, a flag winning
over its variable, and a variable that is empty counting as not set (C30). Its
exit codes are 0 for a result with no failed element, 3 for one with some, or
one of which a picture, their list or the links to them could not be saved, 1
for a failed parse or a command that could not run, and 2 for a wrong command
line or variable. ``check`` exits with 0 if it found nothing, 3 with findings, 1 if
it could not be made and 2 for a wrong command line. ``models fetch`` exits with
0, 1 or 2.
"""

import argparse
import asyncio
import contextlib
import importlib
import os
import re
import shutil
import stat
import sys
import tempfile
import unicodedata
from collections.abc import Sequence
from pathlib import Path
from typing import TYPE_CHECKING, NoReturn, TextIO

import httpx
from pydantic import ValidationError

from slm_ocr.engine import EngineError, EngineTimeoutError
from slm_ocr.pipeline import models
from slm_ocr.pipeline.documents import MAX_DOCUMENT_BYTES, DocumentError
from slm_ocr.pipeline.figure_files import (
    FiguresError,
    FiguresListError,
    check_figures_directory,
    figure_links,
    is_in_the_way,
    save_figures,
)
from slm_ocr.pipeline.markdown import to_markdown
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
from slm_ocr.pipeline.table_check import Answer, Report, check_result
from slm_ocr.result import Result

# Imported by ``_pipeline`` when a parse is made, and here only for its types.
if TYPE_CHECKING:
    from slm_ocr.pipeline.parsing import ParseOutcome, Pipeline

__all__ = ["VARIABLES", "main"]
"""``VARIABLES`` is every variable that configures ``parse``."""

# By ``Outcome``.
_EXIT_CODES = {"succeeded": 0, "partial": 3, "failed": 1}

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


def _parser() -> argparse.ArgumentParser:
    parser = _ArgumentParser(
        prog="slm-ocr",
        description="Turn documents into Markdown and elements.",
        allow_abbrev=False,
    )
    commands = parser.add_subparsers(required=True, metavar="command")

    parse = commands.add_parser(
        "parse",
        help="turn a document into its result",
        description="Parse a PDF, PNG or JPEG and write its result as JSON.",
        epilog="Each option but those naming the input and output files can be "
        "set by the variable in brackets; a flag wins over its variable. Exit "
        "status: 0 succeeded, 3 partial (at least one element failed, or a "
        "picture asked for was not saved), 1 failed, 2 a wrong command line or "
        "variable.",
        allow_abbrev=False,
    )
    _add_parse_arguments(parse)
    parse.set_defaults(run=_parse, parser=parse)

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
    parse.add_argument(
        "--figures",
        type=Path,
        metavar="DIR",
        help="also save each figure as a picture there, which the Markdown file "
        "then links; a new folder, or one that holds no figures. The exit status "
        "is 3 if a picture or their list cannot be saved",
    )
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


def _check(arguments: argparse.Namespace, transport: httpx.BaseTransport | None) -> int:
    try:
        result = Result.model_validate_json(arguments.result.read_bytes())
    except OSError as error:
        _say(f"slm-ocr: the result cannot be read: {error.strerror or 'an error'}")
        return 1
    except ValidationError:
        # Its message would quote the file, which holds a document's text.
        _say("slm-ocr: the file is not a result of result.v1")
        return 1
    report = check_result(result)
    _say_findings(report, unjudged=arguments.unjudged)
    listed = report
    if not arguments.unjudged:
        judged = (t for t in report.totals if t.answer is not Answer.NOT_JUDGED)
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
    if unjudged:
        for total in report.totals:
            if total.answer is Answer.NOT_JUDGED:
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
        # Out of the process now: what follows can take long, or end it.
        sys.stdout.buffer.flush()


def _options(arguments: argparse.Namespace) -> Options:
    """The flags and variables, checked. A wrong one exits with status 2."""
    parser: argparse.ArgumentParser = arguments.parser
    flags = {
        setting.flag: value
        for setting in SETTINGS
        if (value := getattr(arguments, setting.name)) is not None
    }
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


def _name_one_file(first: Path, second: Path) -> bool:
    """Whether writing at ``second`` would write over what is written at
    ``first``. A device or a pipe holds nothing to write over."""
    if first.exists() and second.exists():
        return first.is_file() and first.samefile(second)
    # Neither letter case nor the form of an accented letter is relied on, as
    # some file systems ignore them.
    spelled = [
        unicodedata.normalize("NFC", os.path.realpath(path)).casefold()
        for path in (first, second)
    ]
    return spelled[0] == spelled[1]


def _parse(arguments: argparse.Namespace, transport: httpx.BaseTransport | None) -> int:
    options = _options(arguments)
    if (
        arguments.output is not None
        and arguments.markdown is not None
        and _name_one_file(arguments.output, arguments.markdown)
    ):
        arguments.parser.error("--output and --markdown name the same file")
    if arguments.figures is not None:
        if options.config.shape == "single-stage":
            arguments.parser.error(
                "--figures: a single-stage pipeline detects no layout, and so no figure"
            )
        # Before the parse, which can take minutes.
        for flag, path in (
            ("--output", arguments.output),
            ("--markdown", arguments.markdown),
        ):
            if path is not None and is_in_the_way(path, arguments.figures):
                arguments.parser.error(
                    f"{flag}: it is the folder of --figures, or a file that "
                    "--figures writes"
                )
        try:
            check_figures_directory(arguments.figures)
        except (FiguresError, OSError) as error:
            _say(f"slm-ocr: {error}")
            return 1
    try:
        document = _document(arguments.file)
    except OSError as error:
        # The path is not quoted: with a header's quotes forgotten, what was
        # taken for the document can be the header's secret.
        _say(f"slm-ocr: the document cannot be read: {error.strerror or 'an error'}")
        return 1
    try:
        outcome = asyncio.run(_parsed(_pipeline(), options, document))
        complete = _write(arguments, options, document, outcome)
    except (_CannotParseError, models.ModelError, OSError) as error:
        _say(f"slm-ocr: {error}")
        return 1
    return _EXIT_CODES[outcome.outcome if complete else "partial"]


def _write(
    arguments: argparse.Namespace,
    options: Options,
    document: bytes | int,
    outcome: "ParseOutcome",
) -> bool:
    """Write what was asked for of ``outcome``: the report, and the result, its
    Markdown and its pictures, or for a failed parse, which has no result, the
    error. Whether every picture asked for was saved."""
    if options.report:
        _say(outcome.report.model_dump_json())
    if outcome.error is not None:
        _say(f"slm-ocr: {outcome.error.code}: {outcome.error.message}")
    if outcome.result is None:
        return True
    result = outcome.result
    written = result.model_dump_json(indent=2).encode() + b"\n"
    if arguments.figures is None or not isinstance(document, bytes):
        if arguments.markdown is not None:
            arguments.markdown.write_bytes(result.markdown.encode())
        _write_json(written, arguments.output)
        return True
    # The result and the text first, so that no picture can cost them. The folder
    # before both, which may be in it; if it cannot be made, saving says why.
    with contextlib.suppress(OSError):
        arguments.figures.mkdir(parents=True, exist_ok=True)
    _write_json(written, arguments.output)
    if arguments.markdown is not None:
        arguments.markdown.write_bytes(result.markdown.encode())
    return _save_figures(arguments, options, document, result)


def _save_figures(
    arguments: argparse.Namespace, options: Options, document: bytes, result: Result
) -> bool:
    """Save the pictures, and put the links to them into the Markdown file.
    Whether all of that was done; what was not is said."""
    complete = True
    try:
        figures = save_figures(
            document, result, arguments.figures, options.config.documents
        )
    except FiguresListError as error:
        _say(f"slm-ocr: {error}")
        figures, complete = error.figures, False
    except (FiguresError, DocumentError, OSError) as error:
        _say(f"slm-ocr: the pictures were not saved: {error}")
        return False
    except (MemoryError, ValueError) as error:
        # Its message could quote the document.
        _say(f"slm-ocr: the pictures were not saved: {type(error).__name__}")
        return False
    for one in figures.not_saved:
        _say(
            f"slm-ocr: the picture of element {one.element_id} was not saved: "
            f"{one.reason}"
        )
    complete = complete and not figures.not_saved
    markdown = arguments.markdown
    if markdown is None or not figures.figures:
        return complete
    no_links = "slm-ocr: the Markdown file has no links to the pictures"
    if not _is_a_file(markdown):
        _say(f"{no_links}: it is not a file")
        return complete
    try:
        links = figure_links(figures, arguments.figures, markdown)
        _replace(markdown, to_markdown(result.elements, links).encode())
    except OSError as error:
        _say(f"{no_links}: {error.strerror or 'an error'}")
        return False
    return complete


def _is_a_file(path: Path) -> bool:
    """Whether ``path`` is a file that can be written again: not a pipe or a
    device, nor standard output by its name under ``/dev``."""
    real = os.path.realpath(path)
    named = (os.path.abspath(path), real)  # noqa: PTH100 - the name itself
    return os.path.isfile(real) and not any(  # noqa: PTH113 - of the real path
        name.startswith(("/dev/", "/proc/")) for name in named
    )


def _replace(path: Path, data: bytes) -> None:
    """``data`` in the file at ``path``, which keeps what it held if ``data``
    cannot be written whole."""
    real = Path(os.path.realpath(path))
    handle, name = tempfile.mkstemp(dir=real.parent, prefix=".slm-ocr-")
    temporary = Path(name)
    try:
        with os.fdopen(handle, "wb") as stream:
            stream.write(data)
        shutil.copymode(real, temporary)
        temporary.replace(real)
    finally:
        temporary.unlink(missing_ok=True)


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
    argv: Sequence[str] | None = None, *, transport: httpx.BaseTransport | None = None
) -> int:
    """Run the command in ``argv``, and return its exit code.

    A wrong command line exits with status 2. ``transport`` takes the place of
    the network in tests of ``models fetch``.
    """
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["app"]:
        return _app(argv[1:])
    parser = _parser()
    arguments, unknown = parser.parse_known_args(argv)
    if unknown:
        names = [
            flag.group() for argument in unknown if (flag := _FLAG_NAME.match(argument))
        ]
        parser.error(f"unrecognized arguments: {' '.join(names) or '(not shown)'}")
    return arguments.run(arguments, transport)
