"""``--tables`` and ``--tables-csv`` of the ``slm-ocr`` command: the tables of a
result as an Excel file or as CSV files."""

import argparse
import importlib.util
import os
import re
from collections.abc import Callable
from pathlib import Path

from slm_ocr.pipeline.export import ExportError, sheet_tables
from slm_ocr.pipeline.export_csv import to_csv
from slm_ocr.result import Result

# What `to_csv` names the files that the command writes.
_CSV_FILE = re.compile(
    r"(tables|findings|left_out|corrections|guarded|table-[0-9]{3,})\.csv"
)


def is_in_the_way(path: Path, folder: Path) -> bool:
    """Whether writing a file at ``path`` would write over what ``--tables-csv``
    writes in ``folder``, or stand where the folder goes."""
    # Letter case is ignored, as some file systems ignore it.
    real, where = (os.path.realpath(each).casefold() for each in (path, folder))
    parent, name = os.path.split(real)
    return (
        where == real
        or where.startswith(os.path.join(real, ""))  # noqa: PTH118 - a prefix
        or (parent == where and bool(_CSV_FILE.fullmatch(name)))
    )


def add_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--tables",
        type=Path,
        metavar="FILE.xlsx",
        help="write the tables and their findings as an Excel file (needs the "
        "package's excel extra)",
    )
    parser.add_argument(
        "--tables-csv",
        type=Path,
        metavar="FOLDER",
        help="write the tables and their findings as CSV files in that folder, "
        "which must be empty or not yet there",
    )


def cannot_write(
    arguments: argparse.Namespace, parser: argparse.ArgumentParser
) -> str | None:
    """Why what was asked for cannot be written, found before any work is done.
    A wrong command line exits with status 2."""
    if arguments.tables is not None:
        if arguments.tables.suffix.lower() != ".xlsx":
            parser.error("--tables writes an Excel file: its name must end in .xlsx")
        if importlib.util.find_spec("xlsxwriter") is None:
            return (
                "writing .xlsx needs XlsxWriter, which the package's excel extra "
                "installs; --tables-csv needs nothing"
            )
    folder: Path | None = arguments.tables_csv
    try:
        if folder is not None and folder.is_dir() and any(folder.iterdir()):
            # Files of an earlier document would be taken for this one's.
            return "the folder of --tables-csv is not empty"
    except OSError as error:
        return f"the folder of --tables-csv cannot be read: {error.strerror}"
    return None


def write(
    arguments: argparse.Namespace, result: Result, say: Callable[[str], None]
) -> None:
    """Write what was asked for of the tables of ``result``. A format that
    cannot be written does not stop the other. Raises ``ExportError`` with what
    could not be."""
    if arguments.tables is None and arguments.tables_csv is None:
        return
    failures: list[str] = []
    guarded = too_long = 0
    # CSV first: it holds what a cell of Excel cannot.
    if (folder := arguments.tables_csv) is not None:
        try:
            files = to_csv(result)
            folder.mkdir(parents=True, exist_ok=True)
            for name, written in files.items():
                (folder / name).write_bytes(written)
            if listed := files.get("guarded.csv"):
                guarded = listed.count(b"\r\n") - 1
        except (ExportError, OSError) as error:
            failures.append(str(error))
    if arguments.tables is not None:
        # Here, so that only this needs XlsxWriter.
        from slm_ocr.pipeline.export_xlsx import build_xlsx

        try:
            workbook, too_long = build_xlsx(result)
            arguments.tables.write_bytes(workbook)
        except (ExportError, OSError) as error:
            failures.append(str(error))
    tables = sheet_tables(result)
    read = [table.table for table in tables if table.table is not None]
    if not failures:
        say(
            f"slm-ocr: tables written: {len(read)}, not read: {len(tables) - len(read)}"
        )
    if guarded:
        cells = "cell of the CSV files was"
        if guarded > 1:
            cells = "cells of the CSV files were"
        say(
            f"slm-ocr: {guarded} {cells} given an apostrophe, so that a spreadsheet "
            "takes it for text; guarded.csv lists them"
        )
    if partly := sum(bool(table.left_out) for table in read):
        many = "table is" if partly == 1 else "tables are"
        say(
            f"slm-ocr: {partly} {many} read in part; the list of what is left out "
            "has the rest of the text"
        )
    if too_long:
        many = "text is" if too_long == 1 else "texts are"
        them = "it" if too_long == 1 else "them"
        say(
            f"slm-ocr: {too_long} {many} not in the .xlsx file: its Left out sheet "
            f"lists {them}"
        )
    if failures:
        raise ExportError("; ".join(failures))
