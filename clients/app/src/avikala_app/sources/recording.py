"""A recording (C302): a document's answers as files, for the samples, the tests
and the demo. ``document.json``, then ``pages/{n}.json`` with each page's picture
beside it."""

import hashlib
from pathlib import Path

from avikala_app.shapes import Document, Listed, Page
from avikala_app.sources import AsRead, Held, Picture, Wanted

SAMPLES = Path(__file__).resolve().parents[1] / "samples"
"""The sample recordings, which are data of the package."""

# The order they are listed in: the design's.
_ORDER = ("statement", "invoice", "delivery", "report", "report-whole")

_PICTURES = {".webp": "image/webp", ".png": "image/png"}


class Recording:
    def __init__(self, folder: Path) -> None:
        self._folder = folder
        self.id = folder.name

    def _document(self) -> Document:
        text = (self._folder / "document.json").read_bytes()
        return Document.model_validate_json(text, strict=True)

    async def listed(self) -> Listed:
        document = self._document()
        return Listed(
            id=self.id,
            name=document.name,
            source=document.source,
            made_up=document.made_up,
            state=document.state,
            error=document.error,
            read_by=document.read_by,
            pages=len(document.pages),
            findings=document.findings,
            checks=document.checks,
        )

    async def document(self, since: int) -> Document:
        document = self._document()
        if since < document.revision:
            return document
        return document.model_copy(update={"changed": []})

    async def page(self, number: int) -> Page | None:
        path = self._folder / "pages" / f"{number}.json"
        if not path.is_file():
            return None
        return Page.model_validate_json(path.read_bytes(), strict=True)

    async def counted(self) -> None:
        return None

    async def as_read(self) -> AsRead | None:
        """Its own answers, whose files stand for a result's: the hash of the
        result is that of its pages' files, in order."""
        pages: list[Page] = []
        result = hashlib.sha256()
        for one in self._document().pages:
            data = (self._folder / "pages" / f"{one.number}.json").read_bytes()
            result.update(data)
            pages.append(Page.model_validate_json(data, strict=True))
        path = self._folder / "document.pdf"
        if not path.is_file():
            path = self._folder / "document.json"
        document = hashlib.sha256(path.read_bytes()).hexdigest()
        return AsRead(f"sha256:{document}", f"sha256:{result.hexdigest()}", pages)

    async def held(self) -> Held | None:
        path = self._folder / "result.json"
        if not path.is_file():
            return None
        document = self._document()
        sha256 = hashlib.sha256(path.read_bytes()).hexdigest()
        return Held(path, sha256, document.name, made_up=bool(document.made_up))

    async def picture(
        self, number: int, width: int | None, wanted: Wanted, again: bool
    ) -> Picture | None:
        """The picture as it was recorded, whatever the width asked for."""
        for suffix, media_type in _PICTURES.items():
            path = self._folder / "pages" / f"{number}{suffix}"
            if path.is_file():
                return Picture(path.read_bytes(), media_type)
        return None


def recordings(folder: Path) -> list[Recording]:
    """The recordings in ``folder``, if it is there."""
    if not folder.is_dir():
        return []
    found = [Recording(path.parent) for path in folder.glob("*/document.json")]
    return sorted(
        found,
        key=lambda one: (
            _ORDER.index(one.id) if one.id in _ORDER else len(_ORDER),
            one.id,
        ),
    )
