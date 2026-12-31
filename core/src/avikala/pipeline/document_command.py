"""``--html`` and ``--docx`` of the ``avikala`` command: a whole document as an
HTML file or a Word file."""

import argparse
import tempfile
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path

from avikala.pipeline.documents import DocumentConfig, DocumentError
from avikala.pipeline.export import ExportError
from avikala.pipeline.export_docx import to_docx
from avikala.pipeline.export_html import to_html
from avikala.pipeline.figure_files import (
    FiguresError,
    FiguresListError,
    save_figures,
)
from avikala.result import Result

# Of the pictures of one document together: a file that holds more is of little
# use, and each is held in the file as it is written.
_MAX_PICTURE_BYTES = 500_000_000

# Each flag, with the names that its file may have.
_SUFFIXES = {"--html": (".html", ".htm"), "--docx": (".docx",)}


@dataclass(frozen=True)
class Asked:
    """What the command line asks for."""

    html: Path | None
    docx: Path | None
    page_breaks: bool


def asked(arguments: argparse.Namespace) -> Asked:
    return Asked(arguments.html, arguments.docx, arguments.page_breaks)


def add_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--html",
        type=Path,
        metavar="FILE.html",
        help="write the document as one HTML file",
    )
    parser.add_argument(
        "--docx",
        type=Path,
        metavar="FILE.docx",
        help="write the document as a Word file",
    )
    parser.add_argument(
        "--page-breaks",
        action="store_true",
        help="start each page of the document on a new page in --html (when "
        "printed) and --docx",
    )


def check_arguments(
    arguments: argparse.Namespace, parser: argparse.ArgumentParser
) -> None:
    """A wrong command line exits with status 2."""
    for flag, path in (("--html", arguments.html), ("--docx", arguments.docx)):
        if path is not None and path.suffix.lower() not in _SUFFIXES[flag]:
            parser.error(f"{flag}: the file's name must end in {_SUFFIXES[flag][0]}")
    if arguments.page_breaks and arguments.html is None and arguments.docx is None:
        parser.error("--page-breaks is of --html and --docx")


def write(
    wanted: Asked,
    result: Result,
    *,
    title: str,
    language: str | None = None,
    pictures: Mapping[str, bytes] | None = None,
) -> None:
    """Write what was asked for of ``result``. A file that cannot be written does
    not stop the other. Raises ``ExportError`` with what could not be."""
    failures: list[str] = []
    for path, written in ((wanted.html, to_html), (wanted.docx, to_docx)):
        if path is None:
            continue
        try:
            path.write_bytes(
                written(
                    result,
                    pictures=pictures,
                    title=title,
                    language=language,
                    page_breaks=wanted.page_breaks,
                )
            )
        except (ExportError, OSError) as error:
            failures.append(str(error))
    if failures:
        raise ExportError("; ".join(failures))


def write_with_pictures(
    wanted: Asked,
    result: Result,
    document: bytes,
    say: Callable[[str], None],
    *,
    title: str,
    language: str | None = None,
    config: DocumentConfig | None = None,
) -> bool:
    """``write``, with the pictures of the figures cut from ``document``. Whether
    all of them are in the files; what is not is said."""
    if wanted.html is None and wanted.docx is None:
        return True
    with tempfile.TemporaryDirectory(prefix="avikala-") as made:
        folder = Path(made)
        complete = True
        try:
            figures = save_figures(
                document, result, folder, config, max_bytes=_MAX_PICTURE_BYTES
            )
        except FiguresListError as error:  # Its list is not used here.
            figures = error.figures
        except (FiguresError, DocumentError, OSError) as error:
            say(f"avikala: the pictures are not in the file: {error}")
            figures, complete = None, False
        except (MemoryError, ValueError) as error:
            # Its message could quote the document.
            say(f"avikala: the pictures are not in the file: {type(error).__name__}")
            figures, complete = None, False
        files: dict[str, Path] = {}
        if figures is not None:
            files = {one.element_id: folder / one.file for one in figures.figures}
            for missing in figures.not_saved:
                say(
                    f"avikala: the picture of element {missing.element_id} is not "
                    f"in the file: {missing.reason}"
                )
                complete = False
        write(
            wanted,
            result,
            title=title,
            language=language,
            pictures=_Files(files),
        )
    return complete


class _Files(Mapping[str, bytes]):
    """Pictures read from their files as they are asked for."""

    def __init__(self, files: Mapping[str, Path]) -> None:
        self._files = files

    def __getitem__(self, element_id: str) -> bytes:
        return self._files[element_id].read_bytes()

    def __iter__(self) -> Iterator[str]:
        return iter(self._files)

    def __len__(self) -> int:
        return len(self._files)
