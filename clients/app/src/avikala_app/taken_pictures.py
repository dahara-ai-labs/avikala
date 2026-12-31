"""The pictures of a document as files to take away (#372): one by itself, or all
of them in a zip, alone or beside the Markdown that links them.

Each picture is cut, named and listed by the pipeline's ``save_figures``, as
``avikala parse --figures`` does it, from the document's own file. It runs in the
process that makes the files (``files``), and within its limits: what there is no
room or time for is named in ``figures.json``, and said. No name is made of
anything that was read."""

import hashlib
import io
import zipfile
from collections import Counter
from collections.abc import Callable, Iterator, Mapping, Sequence, Set
from dataclasses import dataclass
from pathlib import Path

from avikala.pipeline import figure_files
from avikala.pipeline.documents import DocumentConfig
from avikala.pipeline.figure_files import (
    MANIFEST,
    Figures,
    UnsavedFigure,
    figure_links,
    save_figures,
)
from avikala.pipeline.markdown import has_figure_line, shown_elements
from avikala.result import Element, Result

# The folder of the pictures beside the Markdown that links them.
FOLDER = "figures"
# Above so many, it is said beforehand that a file may not take them all.
_MANY = 200
# The most that the pictures of a Word file or a web page take together: the web
# page writes them as text, a third longer.
DOCUMENT_BYTES = 200 * 1024**2

_SAMPLE = "A sample holds only pictures of its pages."


class ChangedError(Exception):
    """The document's file is not the one that was read."""


@dataclass(frozen=True)
class Source:
    """Where the document's pictures are cut from, and the limits."""

    path: str
    sha256: str
    """Of its content, without ``sha256:``."""
    max_document_bytes: int
    max_pages: int
    max_bytes: int
    """The most that the pictures take together."""
    max_seconds: float
    """The most that cutting them takes."""
    folder: str | None = None
    """An empty folder of this request's, in which they are cut; ``None`` where
    none is cut. The server makes it and removes it, so that nothing of a
    document is left on the disk where this process is ended before its end."""

    @property
    def cut_into(self) -> Path:
        assert self.folder is not None  # noqa: S101 - the server's
        return Path(self.folder)

    def read(self) -> bytes:
        try:
            with Path(self.path).open("rb") as file:
                data = file.read(self.max_document_bytes + 1)
        except OSError:
            raise ChangedError from None
        if hashlib.sha256(data).hexdigest() != self.sha256:
            raise ChangedError
        return data

    @property
    def config(self) -> DocumentConfig:
        return DocumentConfig(
            max_document_bytes=self.max_document_bytes, max_pages=self.max_pages
        )


def pictured(result: Result) -> list[Element]:
    """The elements of ``result`` that have a picture, in the order read."""
    return [one for one in shown_elements(result.elements) if has_figure_line(one)]


def offered(result: Result, *, has_file: bool, unread: Set[str]) -> dict[str, object]:
    """What the download screen says of the pictures, before any is taken. Those
    of the parts ``unread``, found and not read, are not shown, so not taken."""
    found = [one for one in pictured(result) if one.id not in unread]
    if not found:
        return {}
    if not has_file:
        return {"no_pictures": _SAMPLE}
    of_pages = Counter(one.page for one in found)
    can = min(
        sum(min(n, figure_files.MAX_FIGURES_PER_PAGE) for n in of_pages.values()),
        figure_files.MAX_FIGURES_PER_DOCUMENT,
    )
    # The row of the screen promises no more than a file will hold.
    made: dict[str, object] = {"pictures": can}
    if can < len(found):
        made["pictures_note"] = (
            f"At most {can:,} of the {len(found):,} pictures can be taken: a page "
            f"may give {figure_files.MAX_FIGURES_PER_PAGE:,} and a document "
            f"{figure_files.MAX_FIGURES_PER_DOCUMENT:,}. The rest are named in "
            f"{MANIFEST}, with why."
        )
    elif len(found) > _MANY:
        made["pictures_note"] = (
            f"A file may not take all {len(found):,} pictures; any left out are "
            "named in figures.json, with why."
        )
    return made


def place_of(result: Result, identifier: str) -> tuple[int, int] | None:
    """The page of a picture, and which of the page's pictures it is, from 1."""
    seen: Counter[int] = Counter()
    for one in pictured(result):
        seen[one.page] += 1
        if one.id == identifier:
            return one.page, seen[one.page]
    return None


def one_picture(source: Source, result: Result, identifier: str) -> bytes | str:
    """The PNG of one picture, or why it cannot be had."""
    wanted = [one for one in pictured(result) if one.id == identifier]
    alone = result.model_copy(update={"elements": tuple(wanted)})
    folder = source.cut_into
    saved = save_figures(
        source.read(),
        alone,
        folder,
        source.config,
        max_bytes=source.max_bytes,
        max_seconds=source.max_seconds,
    )
    if not saved.figures:
        return saved.not_saved[0].reason
    return (folder / saved.figures[0].file).read_bytes()


@dataclass(frozen=True)
class Taken:
    """A zip of pictures, and how many of them it holds."""

    content: bytes
    saved: int
    of: int
    not_in: Mapping[str, int]
    """How many are not in it, by why, as ``figures.json`` says it."""


def _saved(
    source: Source,
    result: Result,
    folder: Path,
    *,
    unread: Mapping[str, str],
    max_bytes: int,
) -> tuple[Figures, Figures, int]:
    """Cut the pictures of ``result`` into ``folder``, within the limits. Those of
    the parts ``unread``, each with why, are not cut, as the text does not show
    them, and are named with the others that are not there. What was saved, what
    ``figures.json`` holds, and how many pictures the document has."""
    of = pictured(result)
    held_back = tuple(
        UnsavedFigure(element_id=one.id, page=one.page, reason=unread[one.id])
        for one in of
        if one.id in unread
    )
    shown = tuple(one for one in result.elements if one.id not in unread)
    saved = save_figures(
        source.read(),
        result.model_copy(update={"elements": shown}),
        folder,
        source.config,
        max_bytes=max_bytes,
        max_seconds=source.max_seconds,
    )
    missing = (*saved.not_saved, *held_back)
    return saved, Figures(figures=saved.figures, not_saved=missing), len(of)


class _Cut(Mapping[str, bytes]):
    """The pictures cut into a folder, by their element's ID, each read from
    there only as it is asked for, so that they are never all held at once."""

    def __init__(self, folder: Path, names: Mapping[str, str]) -> None:
        self._folder = folder
        self._names = names

    def __getitem__(self, identifier: str) -> bytes:
        return (self._folder / self._names[identifier]).read_bytes()

    def __iter__(self) -> Iterator[str]:
        return iter(self._names)

    def __len__(self) -> int:
        return len(self._names)


@dataclass(frozen=True)
class Cut:
    """The pictures of a file that holds them itself, and how many it holds."""

    pictures: Mapping[str, bytes]
    saved: int
    of: int
    not_in: Mapping[str, int]
    """How many are not in it, by why."""


def cut(
    source: Source,
    result: Result,
    elements: Sequence[Element],
    *,
    unread: Mapping[str, str],
) -> Cut:
    """The pictures that a file of ``elements``, those of ``result`` as they are
    written, puts inside itself."""
    folder = source.cut_into
    saved, listed, of = _saved(
        source,
        result.model_copy(update={"elements": tuple(elements)}),
        folder,
        unread=unread,
        max_bytes=min(source.max_bytes, DOCUMENT_BYTES),
    )
    names = {one.element_id: one.file for one in saved.figures}
    return Cut(
        _Cut(folder, names),
        len(saved.figures),
        of,
        Counter(one.reason for one in listed.not_saved),
    )


def zipped(
    source: Source,
    result: Result,
    markdown: Callable[[Mapping[str, str], str | None], bytes] | None = None,
    name: str = "document.md",
    *,
    unread: Mapping[str, str],
) -> Taken:
    """The pictures of ``result`` and their ``figures.json``; with ``markdown``,
    in a folder beside the file ``name`` that it writes with links to them.
    ``markdown`` is given the links by element ID, and what is to be said of the
    pictures that are not there. The pictures of the parts ``unread``, each with
    why, are not cut, as the text does not show them, and are named with the
    others that are not there."""
    root = source.cut_into
    folder = root / FOLDER if markdown else root
    saved, listed, of = _saved(
        source, result, folder, unread=unread, max_bytes=source.max_bytes
    )
    missing = listed.not_saved
    # As the pipeline writes it.
    manifest = (listed.model_dump_json(indent=2) + "\n").encode()
    held = io.BytesIO()
    with zipfile.ZipFile(held, "w") as archive:
        if markdown:
            links = figure_links(saved, folder, root / name)
            said = (
                f"{len(saved.figures):,} of {of:,} pictures are in the folder "
                f"{FOLDER}; {MANIFEST} there names the rest, with why."
                if missing
                else None
            )
            _add(archive, name, markdown(links, said))
        prefix = f"{FOLDER}/" if markdown else ""
        for one in saved.figures:
            # A PNG is compressed already.
            content = (folder / one.file).read_bytes()
            _add(archive, f"{prefix}{one.file}", content, compress=False)
            (folder / one.file).unlink()
        _add(archive, f"{prefix}{MANIFEST}", manifest)
    return Taken(
        held.getvalue(),
        len(saved.figures),
        of,
        Counter(one.reason for one in missing),
    )


def _add(
    archive: zipfile.ZipFile, name: str, content: bytes, *, compress: bool = True
) -> None:
    # With no time of its own, so that the same gives the same.
    info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
    info.compress_type = zipfile.ZIP_DEFLATED if compress else zipfile.ZIP_STORED
    info.external_attr = 0o644 << 16
    archive.writestr(info, content)
