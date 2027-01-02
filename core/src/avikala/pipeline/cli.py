"""The ``avikala`` command.

``parse`` turns a document into its result, a thin wrapper on ``Pipeline``
(C16), ``setup`` fetches what ``parse`` needs on this computer, ``check`` checks
the tables of a result, ``details`` takes out what its document states,
``tables`` writes the tables as an Excel file or CSV files, ``export`` writes a
result's document as an HTML file or a Word file, ``kind`` says what kind of
document results are of, ``models fetch`` downloads the layout model's weights
alone, and ``app`` opens the app of ``avikala-app`` where that is installed
(C309); where it is not, the help does not list it.

With ``--figures`` it also saves each figure as a picture (``figure_files``),
which the Markdown file then links. The result and the Markdown are written
before the pictures, so that nothing that goes wrong with one costs the parse.
With ``--html`` and ``--docx`` it writes the document as such a file, with the
pictures in it (``document_command``).

``parse`` is configured by flags and ``AVIKALA_*`` variables, a flag winning
over its variable, and a variable that is empty counting as not set (C30). Given
no engine's address, it starts the local engine (``avikala.local``) and ends it
when it is done. Its exit codes are 0 for a result with no failed element, 3 for
one with some, or one of which a picture, their list or the links to them could
not be saved, 1 for a failed parse or a command that could not run, 2 for a
wrong command line or variable, and 130 if it was stopped with Ctrl-C.
``setup`` exits with 0, 1, 2 or 130. ``kind`` exits with 0 if each result got an
answer, ``not known`` among them, and with 1, 2 or 130. ``check`` exits with 0
if it found nothing, 3 with findings, 1 if it could not be made and 2 for a
wrong command line. ``details``, ``tables``, ``export`` and ``models fetch``
exit with 0, 1 or 2.
"""

import argparse
import asyncio
import importlib
import importlib.util
import json
import os
import re
import shutil
import stat
import sys
import tempfile
import unicodedata
from collections.abc import Iterator, Mapping, Sequence
from contextlib import suppress
from dataclasses import replace
from importlib.metadata import version
from pathlib import Path
from typing import TYPE_CHECKING, NoReturn, TextIO

import httpx
from pydantic import ValidationError

from avikala import document_kind
from avikala.document_kind import DocumentKind
from avikala.engine import EngineError, EngineTimeoutError
from avikala.local import engine, setup
from avikala.local.engine import Local, LocalEngineError
from avikala.old_settings import old_settings_line
from avikala.pipeline import document_command, export_command, models
from avikala.pipeline.config import Shape
from avikala.pipeline.details import (
    PERSONAL_KINDS,
    Contents,
    Details,
    count_contents,
    find_details,
)
from avikala.pipeline.documents import MAX_DOCUMENT_BYTES, DocumentError
from avikala.pipeline.export import ExportError
from avikala.pipeline.figure_files import (
    FiguresError,
    FiguresListError,
    check_figures_directory,
    figure_links,
    is_in_the_way,
    save_figures,
)
from avikala.pipeline.languages import (
    Language,
    language_of,
    names_of_languages,
    not_usable_note,
)
from avikala.pipeline.markdown import to_markdown
from avikala.pipeline.profiles import load_profile
from avikala.pipeline.settings import (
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
from avikala.pipeline.table_check import Answer, Report, Why, check_result
from avikala.result import CheckState, Finding, FindingKind, Result

# Imported by ``_pipeline`` when a parse is made, and here only for its types.
if TYPE_CHECKING:
    from avikala.pipeline.parsing import ParseOutcome, Pipeline

__all__ = ["VARIABLES", "main"]
"""``VARIABLES`` is every variable that configures ``parse``."""

# By ``Outcome``.
_EXIT_CODES = {"succeeded": 0, "partial": 3, "failed": 1}

_GIVE_AN_ENGINE = (
    "give the address of an engine with --engine-url (or AVIKALA_ENGINE_URL), "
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
        prog="avikala",
        description="Turn documents into Markdown and elements.",
        allow_abbrev=False,
    )
    commands = parser.add_subparsers(required=True, metavar="command")

    parse = commands.add_parser(
        "parse",
        help="turn a document into its result",
        description="Parse a PDF, PNG or JPEG and write its result as JSON. "
        "Without --engine-url it starts the local engine that `avikala setup` "
        "fetched, and ends it when it is done; then --model, --profile, "
        "--concurrency and the two timeouts need not be given.",
        epilog="Each option but those naming the input and output files can be "
        "set by the variable in brackets; a flag wins over its variable. Exit "
        "status: 0 succeeded, 3 partial (at least one element failed, or a "
        "picture asked for was not saved), 1 failed, 2 a wrong command line or "
        "variable, 130 stopped.",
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
    command.set_defaults(run=_setup, parser=command)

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

    details = commands.add_parser(
        "details",
        help="take out what a result's document states",
        description="List what the document of a result states, as JSON: dates, "
        "numbers with a check digit, web and e-mail addresses, each with its place "
        "and a mark, proved, as_read or unsure, and counts of what is on each page "
        "and in the document. A detail says what the document says, not that it is "
        "true. "
        "Values known to be personal (a labelled birth date, Aadhaar, card, PAN, "
        "e-mail) are left out and counted. A date can be somebody's birth date "
        "where nothing near it says so.",
        epilog="Exit status: 0 written, whether or not anything was found, 1 it "
        "could not be, 2 a wrong command line.",
        allow_abbrev=False,
    )
    details.add_argument("result", type=Path, help="a result, as parse writes it")
    details.add_argument(
        "--personal",
        type=_personal,
        action="append",
        nargs="?",
        const=list(PERSONAL_KINDS),
        metavar="KIND",
        help="also give values known to be personal: of this kind, one of "
        f"{', '.join(PERSONAL_KINDS)}; repeat it, or part the kinds with commas. "
        "With no kind after it, of every kind. Of an Aadhaar or card number, only "
        "the last four digits are given",
    )
    details.add_argument(
        "--date-order",
        choices=("dmy", "mdy"),
        help="how to read a date that can be read both ways, such as 03/04/2026: "
        "dmy with the day first, mdy with the month first",
    )
    details.add_argument(
        "--output",
        type=Path,
        metavar="FILE",
        help="write the JSON there, not to standard output",
    )
    details.set_defaults(run=_details)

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

    export = commands.add_parser(
        "export",
        help="write a result as an HTML file or a Word file",
        description="Write the document of a result as one HTML file, a Word file "
        "or both. A figure's picture is not in a result, so it has its line alone; "
        "parse, which reads the document, puts the pictures in.",
        epilog="Exit status: 0 written, 1 it could not be written, 2 a wrong "
        "command line.",
        allow_abbrev=False,
    )
    export.add_argument("result", type=Path, help="a result, as parse writes it")
    document_command.add_arguments(export)
    export.set_defaults(run=_export, parser=export)
    kind = commands.add_parser(
        "kind",
        help="say what kind of document results are of",
        description="Ask a small model on this computer what kind of document "
        "each result is of, from the start of its Markdown: an invoice, a bank "
        "statement, a legal text, a letter, a form, a certificate, a report, a "
        "scientific paper, slides, a manual, or other. It says not known where "
        "it is not sure. The answer helps to sort documents and proves nothing. "
        "`avikala setup --kind` fetches the model.",
        epilog="Exit status: 0 each result got an answer, not known among them, 1 "
        "they could not be asked about, 2 a wrong command line, 130 stopped.",
        allow_abbrev=False,
    )
    # Kept as typed, so that an answer names its file as the caller does.
    kind.add_argument(
        "results",
        nargs="+",
        metavar="RESULT.json",
        help="results, as parse writes them",
    )
    kind.add_argument(
        "--json",
        action="store_true",
        help="write the answers as a JSON list, not a line each",
    )
    kind.set_defaults(run=_kind)
    # For the help alone: `main` hands the command's arguments to the app, which
    # reads them itself. An installation without the app, which runs from a
    # checkout, does not list it.
    if importlib.util.find_spec("avikala_app") is not None:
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
        "or ~/.cache/avikala/models)",
    )
    fetch.set_defaults(run=_fetch)
    return parser


def _add_setup_arguments(command: argparse.ArgumentParser, local: Local) -> None:
    what = command.add_mutually_exclusive_group()
    what.add_argument(
        "--kind",
        action="store_true",
        help="fetch instead what kind needs: the engine and the model that says "
        "what kind a document is (about 3 GB)",
    )
    what.add_argument(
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
        "or ~/.cache/avikala/models)",
    )


def _personal(value: str) -> list[str]:
    """``--personal``, checked. The message quotes nothing typed."""
    kinds = [kind.strip() for kind in value.split(",")]
    if not set(kinds) <= set(PERSONAL_KINDS):
        raise argparse.ArgumentTypeError(
            f"a kind is one of {', '.join(PERSONAL_KINDS)}"
        )
    return kinds


def _language(value: str) -> Language:
    """``--language``, checked. The message quotes nothing typed."""
    try:
        return language_of(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError(str(error)) from None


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
    export_command.add_arguments(parse)
    document_command.add_arguments(parse)
    # Of the document, as the files are: no variable stands for it.
    parse.add_argument(
        "--language",
        type=_language,
        metavar="NAME",
        help="the language of the document, by its English name, own name or ISO "
        "639 code: a part of 20 letters or more that is mostly in a script neither "
        "the language's nor Latin is then marked; a shorter one, or one with as "
        f"much English in it, is not. One of {names_of_languages()}",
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
        _say(f"avikala: {error}")
        return 1
    print(directory)
    return 0


def _saved_result(path: Path, named: str = "") -> Result | None:
    """The result in the file at ``path``, or ``None`` with what is wrong said,
    after ``named``."""
    try:
        return Result.model_validate_json(path.read_bytes())
    except OSError as error:
        why = error.strerror or "an error"
        _say(f"avikala: {named}the result cannot be read: {why}")
    except ValidationError:
        # Its message would quote the file, which holds a document's text.
        _say(f"avikala: {named}the file is not a result of result.v1")
    return None


class _UnreadableError(Exception):
    """A result file that cannot be read, which has been said."""


def _kind(arguments: argparse.Namespace, transport: httpx.BaseTransport | None) -> int:
    given: list[str] = arguments.results
    names = [_shown(each) for each in given]
    answers: list[DocumentKind] = []

    def results() -> Iterator[Result]:
        for each, name in zip(given, names, strict=True):
            if (result := _saved_result(Path(each), f"{name}: ")) is None:
                raise _UnreadableError
            yield result

    def starting() -> None:
        _say(
            "avikala: starting the local engine with Kev-4B; it takes "
            f"{document_kind.ENGINE_MEMORY} of memory"
        )

    def told(answer: DocumentKind) -> None:
        answers.append(answer)
        if arguments.json:
            return
        said = answer.document_kind.replace("_", " ")
        if answer.probability is not None:
            # Cut, not rounded: one under the limit is not shown as the limit.
            said += f" ({int(answer.probability * 100 + 1e-9) / 100:.2f})"
        print(f"{names[len(answers) - 1]}: {said}", flush=True)

    def write_list() -> None:
        listed = [
            {"file": each} | answer.model_dump(mode="json")
            for each, answer in zip(given, answers, strict=False)
        ]
        written = json.dumps(listed, indent=2, ensure_ascii=False) + "\n"
        _write_json(written.encode("utf-8", "replace"), None)

    try:
        # Every file is read before the engine is started.
        document_kind.document_kinds(
            results(), local=arguments.local, starting=starting, told=told
        )
        if arguments.json:
            write_list()
    except _UnreadableError:
        return 1
    except LocalEngineError as error:
        if arguments.json and answers:
            write_list()
        _say(f"avikala: {error}")
        if answers:
            _say(f"avikala: {len(answers)} of {len(given)} results got an answer")
        return 1
    except OSError as error:
        _say(f"avikala: {error}")
        return 1
    except KeyboardInterrupt:
        _say("avikala: stopped")
        return 130
    return 0


def _tables(
    arguments: argparse.Namespace, transport: httpx.BaseTransport | None
) -> int:
    parser: argparse.ArgumentParser = arguments.parser
    if arguments.tables is None and arguments.tables_csv is None:
        parser.error("give --tables FILE.xlsx, --tables-csv FOLDER or both")
    if why := export_command.cannot_write(arguments, parser):
        _say(f"avikala: {why}")
        return 1
    if (result := _saved_result(arguments.result)) is None:
        return 1
    try:
        export_command.write(arguments, result, _say)
    except (ExportError, OSError) as error:
        _say(f"avikala: {error}")
        return 1
    return 0


def _export(
    arguments: argparse.Namespace, transport: httpx.BaseTransport | None
) -> int:
    parser: argparse.ArgumentParser = arguments.parser
    if arguments.html is None and arguments.docx is None:
        parser.error("give --html FILE.html, --docx FILE.docx or both")
    document_command.check_arguments(arguments, parser)
    if (result := _saved_result(arguments.result)) is None:
        return 1
    try:
        document_command.write(
            document_command.asked(arguments), result, title=arguments.result.stem
        )
    except ExportError as error:
        _say(f"avikala: {error}")
        return 1
    return 0


def _check(arguments: argparse.Namespace, transport: httpx.BaseTransport | None) -> int:
    if (result := _saved_result(arguments.result)) is None:
        return 1
    report = check_result(result)
    said = [
        finding
        for finding in result.findings
        if arguments.unjudged or finding.kind is not FindingKind.COULD_NOT_BE_JUDGED
    ]
    _say_findings(report, result, said, unjudged=arguments.unjudged)
    listed = report
    if not arguments.unjudged:
        judged = (
            t
            for t in report.totals
            if t.answer is not Answer.NOT_JUDGED or t.why is Why.RAISED_DIGITS
        )
        listed = report.model_copy(update={"totals": tuple(judged)})
    written = listed.model_dump_json(indent=2).encode()
    # What the result's own checks say stands beside what this one found.
    if result.findings or result.checks:
        beside = {
            "result_findings": [finding.model_dump(mode="json") for finding in said],
            "result_checks": [check.model_dump(mode="json") for check in result.checks],
        }
        both = listed.model_dump(mode="json") | beside
        written = json.dumps(both, indent=2, ensure_ascii=False).encode()
    written += b"\n"
    try:
        _write_json(written, arguments.output)
    except OSError as error:
        _say(f"avikala: {error}")
        return 1
    doubted = any(f.kind is not FindingKind.COULD_NOT_BE_JUDGED for f in said)
    return _EXIT_CODES["partial"] if report.findings or doubted else 0


class _PageContents(Contents):
    page: int


class _Report(Details):
    """What ``details`` writes: what the document states, and what is on it."""

    counts: Contents
    pages: tuple[_PageContents, ...]


def _details(
    arguments: argparse.Namespace, transport: httpx.BaseTransport | None
) -> int:
    if (result := _saved_result(arguments.result)) is None:
        return 1
    asked = [kind for kinds in arguments.personal or () for kind in kinds]
    found = find_details(result, personal=asked, date_order=arguments.date_order)
    report = _Report(
        **dict(found),
        counts=count_contents(result),
        pages=tuple(
            _PageContents(
                page=one.number, **dict(count_contents(result, page=one.number))
            )
            for one in result.pages
        ),
    )
    written = report.model_dump_json(indent=2).encode() + b"\n"
    try:
        _write_json(written, arguments.output)
    except OSError as error:
        _say(f"avikala: {error}")
        return 1
    # Counts alone: what was found is the document's, and is only in the JSON.
    left = sum(one.count for one in found.left_out)
    said = f"avikala: details: {len(found.details)}"
    _say(f"{said}; left out as known to be personal: {left}")
    reasons = {one.why for one in found.looked_for if one.why}
    for why in sorted(reasons):
        _say(f"avikala: not all of the result could be looked at: {why}")
    return 0


def _place(page: int, element_id: str) -> str:
    # The ID comes from the file, and could hold a terminal's control codes.
    name = element_id if element_id.isprintable() else repr(element_id)
    return f"page {page}, element {name}"


def _shown(text: str) -> str:
    """``text`` of a result file, which could hold a terminal's control codes."""
    return text if text.isprintable() else repr(text)


# What is said of a check of the result's own that was not done.
_NOT_DONE = {
    CheckState.INCOMPLETE: "did not look at all of the result",
    CheckState.COULD_NOT_RUN: "could not run",
}


def _say_findings(
    report: Report,
    result: Result,
    said_by_result: Sequence[Finding],
    *,
    unjudged: bool,
) -> None:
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
    for finding in said_by_result:
        if finding.page is None:
            place = "the whole document"
        elif finding.element is None:
            place = f"page {finding.page}"
        else:
            place = _place(finding.page, finding.element)
        _say(f"{place}: {_shown(finding.reason)}")
    for check in result.checks:
        if check.state is not CheckState.DONE:
            _say(
                f"avikala: the result's check {check.id} {_NOT_DONE[check.state]}: "
                f"{_shown(check.why or '')}"
            )
    beside = (
        f"; said by the result: {len(said_by_result)}"
        if result.findings or result.checks
        else ""
    )
    _say(
        f"avikala: tables checked: {report.tables}, not checked: "
        f"{len(report.not_read)}; findings: {len(report.findings)}; stated totals "
        f"that hold: {answers.count(Answer.HOLDS)}, do not add up: "
        f"{answers.count(Answer.DOES_NOT_HOLD)}, could not be judged: "
        f"{answers.count(Answer.NOT_JUDGED)}{beside}"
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


def _setup(arguments: argparse.Namespace, transport: httpx.BaseTransport | None) -> int:
    if arguments.kind:
        if arguments.models_dir is not None:
            parser: argparse.ArgumentParser = arguments.parser
            parser.error("--models-dir is the layout model's, which --kind leaves out")
        return setup.run_kind(arguments.local, yes=arguments.yes)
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
        from avikala.pipeline.parsing import Pipeline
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
    pipeline_type: "type[Pipeline]",
    options: Options,
    document: bytes | int,
    language: Language | None,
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
        named = None if language is None else language.name
        return await pipeline.parse(document, language=named)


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
    # An empty variable counts as not set.
    given = arguments.engine_url is not None or os.environ.get("AVIKALA_ENGINE_URL")
    # Before any work: a parse whose tables cannot be written is not started.
    if why := export_command.cannot_write(arguments, arguments.parser):
        _say(f"avikala: {why}")
        return 1
    document_command.check_arguments(arguments, arguments.parser)
    language: Language | None = arguments.language
    if language is not None and (note := not_usable_note(language)):
        _say(f"avikala: {note}")
    try:
        if given:
            return _parse_with(arguments, _options(arguments))
        return _parse_locally(arguments)
    except KeyboardInterrupt:
        _say("avikala: stopped")
        return 130


def _check_outputs(arguments: argparse.Namespace, options: Options) -> bool:
    """Check the places to write to before the parse, which can take minutes. A
    command line that would write one thing over another exits with status 2.
    ``False``, with why said, for a folder that cannot take the pictures."""
    error = arguments.parser.error
    if (
        arguments.output is not None
        and arguments.markdown is not None
        and _name_one_file(arguments.output, arguments.markdown)
    ):
        error("--output and --markdown name the same file")
    written = (("--output", arguments.output), ("--markdown", arguments.markdown))
    documents = (("--html", arguments.html), ("--docx", arguments.docx))
    tables, folder = arguments.tables, arguments.tables_csv
    # The tables and the HTML and Word files are written last, over whatever
    # stands where they go.
    for flag, path in documents:
        for other, taken in written:
            if path is not None and taken is not None and _name_one_file(taken, path):
                error(f"{other} and {flag} name the same file")
        if path is None or folder is None:
            continue
        if export_command.is_in_the_way(path, folder):
            error(f"{flag}: it is the folder of --tables-csv, or a file in it")
    for flag, path in written:
        if path is None:
            continue
        if tables is not None and _name_one_file(path, tables):
            error(f"{flag} and --tables name the same file")
        if folder is not None and export_command.is_in_the_way(path, folder):
            error(
                f"{flag}: it is the folder of --tables-csv, or a file that "
                "--tables-csv writes"
            )
    if (
        tables is not None
        and folder is not None
        and export_command.is_in_the_way(tables, folder)
    ):
        error("--tables: it is the folder of --tables-csv")
    if arguments.figures is None:
        return True
    if options.config.shape == Shape.SINGLE_STAGE:
        arguments.parser.error(
            "--figures: a single-stage pipeline detects no layout, and so no figure"
        )
    for flag, path in (*written, ("--tables", tables), *documents):
        if path is not None and is_in_the_way(path, arguments.figures):
            arguments.parser.error(
                f"{flag}: it is the folder of --figures, or a file that "
                "--figures writes"
            )
    try:
        check_figures_directory(arguments.figures)
    except (FiguresError, OSError) as error:
        _say(f"avikala: {error}")
        return False
    return True


def _read(path: Path) -> bytes | int | None:
    """``_document``, or ``None`` with what is wrong said."""
    try:
        return _document(path)
    except OSError as error:
        # The path is not quoted: with a header's quotes forgotten, what was
        # taken for the document can be the header's secret.
        _say(f"avikala: the document cannot be read: {error.strerror or 'an error'}")
        return None


def _parse_with(arguments: argparse.Namespace, options: Options) -> int:
    """A parse against the engine at the address that was given."""
    if not _check_outputs(arguments, options):
        return 1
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
        _say(f"avikala: {error}")
        return 1


def _local_options(arguments: argparse.Namespace) -> tuple[str, Options]:
    """The recogniser profile and the settings of a parse with the local engine,
    but for its address and key, which it has once it runs."""
    parser: argparse.ArgumentParser = arguments.parser
    local: Local = arguments.local
    for flag, given in (
        ("--model", arguments.model or os.environ.get("AVIKALA_MODEL")),
        ("--engine-header", arguments.engine_header),
    ):
        if given:
            _say(
                "avikala: without an engine's address parse starts the local engine, "
                f"which takes no {flag}"
            )
            # As the worker says it, which reads the same settings (C83).
            parser.error("--engine-url (or AVIKALA_ENGINE_URL) is required")
    named = arguments.profile or os.environ.get("AVIKALA_PROFILE")
    name = named or engine.DEFAULT_PROFILE
    options = _options(arguments, engine.parse_flags(local, name))
    if name not in local.pins.recognisers:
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
    if not _check_outputs(arguments, options):
        return 1
    if (reason := engine.unsupported(local, name)) is not None:
        _say(f"avikala: no engine was given, and {reason}: {_GIVE_AN_ENGINE}")
        return 1
    try:
        engine.check_installed(local, name)
    except (LocalEngineError, OSError) as error:
        setup_command = engine.with_options(
            "avikala setup", name, options.config.models_dir
        )
        named = arguments.profile or os.environ.get("AVIKALA_PROFILE")
        instead = "" if named else _set_up_instead(local, name)
        _say(f"avikala: {error}. Run `{setup_command}`, or {_GIVE_AN_ENGINE}.{instead}")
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
        _say(f"avikala: starting the local engine with {name}")
        return _with_local_engine(arguments, options, pipeline, document, name)
    except (
        _CannotParseError,
        LocalEngineError,
        models.ModelError,
        ExportError,
        OSError,
    ) as error:
        _say(f"avikala: {error}")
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
        timeout=options.wait_ready or engine.START_SECONDS,
        max_tokens=options.config.recognition.max_tokens,
    ) as running:
        config = engine.connected(options.config, running)
        # It is ready, so there is nothing to wait for.
        options = replace(options, config=config, wait_ready=None)
        outcome = asyncio.run(_parsed(pipeline, options, document, arguments.language))
        if running.stopped():
            raise LocalEngineError(
                "the local engine stopped during the parse, for want of memory or "
                f"another reason it has written to {running.log}"
            )
        running.failed = bool(outcome.report.failures)
    # The engine has ended, so a result that cannot be written leaves no log.
    complete = _write(arguments, options, document, outcome)
    if running.failed:
        _say(f"avikala: what the local engine wrote is in {running.log}")
    return _EXIT_CODES[outcome.outcome if complete else "partial"]


def _finish(
    arguments: argparse.Namespace,
    options: Options,
    pipeline: "type[Pipeline]",
    document: bytes | int,
) -> int:
    outcome = asyncio.run(_parsed(pipeline, options, document, arguments.language))
    complete = _write(arguments, options, document, outcome)
    return _EXIT_CODES[outcome.outcome if complete else "partial"]


def _write(
    arguments: argparse.Namespace,
    options: Options,
    document: bytes | int,
    outcome: "ParseOutcome",
) -> bool:
    """Write what was asked for of ``outcome``: the report, and the result, its
    Markdown, its pictures and its tables, or for a failed parse, which has no
    result, the error. Whether every picture asked for was saved."""
    if options.report:
        _say(outcome.report.model_dump_json())
    if outcome.error is not None:
        _say(f"avikala: {outcome.error.code}: {outcome.error.message}")
    if outcome.result is None:
        return True
    result = outcome.result
    written = result.model_dump_json(indent=2).encode() + b"\n"
    complete = True
    if arguments.figures is None or not isinstance(document, bytes):
        if arguments.markdown is not None:
            arguments.markdown.write_bytes(result.markdown.encode())
        _write_json(written, arguments.output)
    else:
        # The result and the text first, so that no picture can cost them. The
        # folder before both, which may be in it; if it cannot be made, saving
        # says why.
        with suppress(OSError):
            arguments.figures.mkdir(parents=True, exist_ok=True)
        _write_json(written, arguments.output)
        if arguments.markdown is not None:
            arguments.markdown.write_bytes(result.markdown.encode())
        complete = _save_figures(arguments, options, document, result)
    # Last, so that files that cannot be written leave the result.
    failures: list[str] = []
    try:
        export_command.write(arguments, result, _say)
    except (ExportError, OSError) as error:
        failures.append(str(error))
    if isinstance(document, bytes):
        language: Language | None = arguments.language
        try:
            complete &= document_command.write_with_pictures(
                document_command.asked(arguments),
                result,
                document,
                _say,
                title=arguments.file.stem,
                language=None if language is None else language.codes[0],
                config=options.config.documents,
            )
        except ExportError as error:
            failures.append(str(error))
    if failures:
        raise ExportError("; ".join(failures))
    return complete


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
        _say(f"avikala: {error}")
        figures, complete = error.figures, False
    except (FiguresError, DocumentError, OSError) as error:
        _say(f"avikala: the pictures were not saved: {error}")
        return False
    except (MemoryError, ValueError) as error:
        # Its message could quote the document.
        _say(f"avikala: the pictures were not saved: {type(error).__name__}")
        return False
    for one in figures.not_saved:
        _say(
            f"avikala: the picture of element {one.element_id} was not saved: "
            f"{one.reason}"
        )
    complete = complete and not figures.not_saved
    markdown = arguments.markdown
    if markdown is None or not figures.figures:
        return complete
    no_links = "avikala: the Markdown file has no links to the pictures"
    if not _is_a_file(markdown):
        _say(f"{no_links}: it is not a file")
        return complete
    try:
        links = figure_links(figures, arguments.figures, markdown)
        written = to_markdown(result.elements, links, result.findings, result.checks)
        _replace(markdown, written.encode())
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
    handle, name = tempfile.mkstemp(dir=real.parent, prefix=".avikala-")
    temporary = Path(name)
    try:
        with os.fdopen(handle, "wb") as stream:
            stream.write(data)
        shutil.copymode(real, temporary)
        temporary.replace(real)
    finally:
        temporary.unlink(missing_ok=True)


def _app(arguments: Sequence[str]) -> int:
    """``avikala app``, which is the package ``avikala-app``'s: this one does not
    depend on it, and an installation without it, such as an image, has no app."""
    try:
        app = importlib.import_module("avikala_app.cli")
    except ModuleNotFoundError as error:
        if error.name != "avikala_app":
            raise
        _say(
            "avikala: the app is not installed. It is this package's extra `app`: "
            "`uv tool install --reinstall --python 3.12 "
            f'"avikala[app]=={version("avikala")}"` installs it. From a checkout of '
            "the repository, `uv run avikala app` runs it."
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
    if line := old_settings_line(os.environ):
        _say(f"avikala: {line}")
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
