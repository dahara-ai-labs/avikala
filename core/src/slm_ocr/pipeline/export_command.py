"""``--tables`` and ``--tables-csv`` of the ``slm-ocr`` command: the tables of a
result as an Excel file or as CSV files."""

import argparse
import importlib.util
from collections.abc import Callable
from pathlib import Path

from slm_ocr.pipeline.export import sheet_tables
from slm_ocr.pipeline.export_csv import to_csv
from slm_ocr.result import Result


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
    """Write what was asked for of the tables of ``result``. Raises
    ``ExportError`` or ``OSError``."""
    if arguments.tables is None and arguments.tables_csv is None:
        return
    if arguments.tables is not None:
        # Here, so that only this needs XlsxWriter.
        from slm_ocr.pipeline.export_xlsx import to_xlsx

        arguments.tables.write_bytes(to_xlsx(result))
    guarded = 0
    if (folder := arguments.tables_csv) is not None:
        files = to_csv(result)
        folder.mkdir(parents=True, exist_ok=True)
        for name, written in files.items():
            (folder / name).write_bytes(written)
        if listed := files.get("guarded.csv"):
            guarded = listed.count(b"\r\n") - 1
    tables = sheet_tables(result)
    read = sum(table.table is not None for table in tables)
    say(f"slm-ocr: tables written: {read}, not read: {len(tables) - read}")
    if guarded:
        cells = (
            "cell of the CSV files was"
            if guarded == 1
            else ("cells of the CSV files were")
        )
        say(
            f"slm-ocr: {guarded} {cells} given an apostrophe, so that a spreadsheet "
            "takes it for text; guarded.csv lists them"
        )
