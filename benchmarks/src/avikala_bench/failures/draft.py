"""A case as it is written: its pages and, with each thing drawn, what a right
reading does with it. One source for both keeps an answer from drifting from its
page (``docs/failure-set.md``, "Adding a case").
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass

from avikala_bench.failures.answers import (
    WHOLE_PAGE,
    Absent,
    Answer,
    Box,
    Empty,
    Expectation,
    Header,
    Nesting,
    Order,
    Outline,
    Pairs,
    Passage,
    Ranked,
    Row,
    Rows,
    Text,
    Unread,
)
from avikala_bench.failures.drawing import (
    Passage as Drawn,
)
from avikala_bench.failures.drawing import (
    Scan,
    Sheet,
    TableRow,
    around,
    pdf,
    text_boxes,
)

# The box of each text object of each page.
type _Boxes = list[list[Box]]


class Draft:
    """The pages of one case and its expectations, which are stated in reading
    order."""

    def __init__(self) -> None:
        self.sheets: list[Sheet] = []
        self.stated: list[Callable[[_Boxes, Callable[[Box], Box]], Expectation]] = []

    def page(self, *, broken: bool = False) -> Sheet:
        self.sheets.append(Sheet(len(self.sheets) + 1, broken=broken))
        return self.sheets[-1]

    def _name(self, kind: str) -> str:
        return f"{kind}-{len(self.stated) + 1}"

    def say(
        self,
        passage: Drawn,
        *,
        mark_ok: bool = False,
        times: int = 1,
        bare: bool = False,
    ) -> None:
        """The passage is read, ``times`` times in all on its page."""
        name = self._name("text")
        self.stated.append(
            lambda boxes, moved: Text(
                id=name,
                page=passage.page,
                box=moved(_box(boxes, passage)),
                text=passage.text,
                times=times,
                mark_ok=mark_ok,
                bare=bare,
            )
        )

    def never(self, text: str, near: Drawn) -> None:
        """``text`` is not read; ``near`` is what would have led a reader to
        write it."""
        name = self._name("absent")
        self.stated.append(
            lambda boxes, moved: Absent(
                id=name, page=near.page, box=moved(_box(boxes, near)), text=text
            )
        )

    def table(self, name: str, rows: Sequence[TableRow], *, head: int = 1) -> None:
        """A table of which the first ``head`` rows are its head. Call it once
        for each part of a table that runs over pages; a part's head that only
        repeats the first is left out."""
        for number, row in enumerate(rows):
            self._row(name, row, header=number < head)

    def _row(self, table: str, row: TableRow, *, header: bool) -> None:
        kind = Header if header else Row
        name = self._name("header" if header else "row")
        passage = row.passage
        self.stated.append(
            lambda boxes, moved: kind(
                id=name,
                page=passage.page,
                box=moved(_box(boxes, passage)),
                table=table,
                cells=row.cells,
                covered=row.covered,
            )
        )

    def complete(self, table: str, rows: Sequence[TableRow]) -> None:
        """The table has these body rows, no more and no fewer."""
        name = self._name("rows")
        passages = [row.passage for row in rows]
        self.stated.append(
            lambda boxes, moved: Rows(
                id=name,
                page=passages[0].page,
                box=moved(
                    around(
                        [
                            _box(boxes, passage)
                            for passage in passages
                            if passage.page == passages[0].page
                        ]
                    )
                ),
                table=table,
            )
        )

    def order(self, *passages: Drawn, apart: Sequence[Drawn] = ()) -> None:
        name = self._name("order")
        self.stated.append(
            lambda boxes, moved: Order(
                id=name,
                parts=_passages(boxes, moved, passages),
                apart=_passages(boxes, moved, apart),
            )
        )

    def pairs(self, *pairs: tuple[Drawn, Drawn]) -> None:
        """Each pair is a label and its value."""
        name = self._name("pairs")
        passages = [passage for pair in pairs for passage in pair]
        self.stated.append(
            lambda boxes, moved: Pairs(id=name, parts=_passages(boxes, moved, passages))
        )

    def outline(self, *headings: tuple[int, Drawn]) -> None:
        self._ranked(Outline, "outline", headings)

    def nesting(self, *items: tuple[int, Drawn]) -> None:
        self._ranked(Nesting, "list", items)

    def _ranked(
        self,
        kind: type[Outline] | type[Nesting],
        label: str,
        parts: Sequence[tuple[int, Drawn]],
    ) -> None:
        name = self._name(label)
        self.stated.append(
            lambda boxes, moved: kind(
                id=name,
                parts=tuple(
                    Ranked(
                        page=part.page,
                        box=moved(_box(boxes, part)),
                        text=part.text,
                        depth=depth,
                    )
                    for depth, part in parts
                ),
            )
        )

    def empty(self, sheet: Sheet) -> None:
        name = self._name("empty")
        self.stated.append(
            lambda _boxes, _moved: Empty(id=name, page=sheet.number, box=WHOLE_PAGE)
        )

    def unread(self, sheet: Sheet) -> None:
        name = self._name("unread")
        self.stated.append(
            lambda _boxes, _moved: Unread(id=name, page=sheet.number, box=WHOLE_PAGE)
        )


def _box(boxes: _Boxes, passage: Drawn) -> Box:
    return around([boxes[passage.page - 1][index] for index in passage.objects])


def _passages(
    boxes: _Boxes, moved: Callable[[Box], Box], drawn: Sequence[Drawn]
) -> tuple[Passage, ...]:
    return tuple(
        Passage(page=part.page, box=moved(_box(boxes, part)), text=part.text)
        for part in drawn
    )


@dataclass(frozen=True, kw_only=True)
class Case:
    name: str
    shows: str
    issues: tuple[int, ...]
    draw: Callable[[Draft], None]
    scan: Scan | None = None
    """How its one page is scanned; ``None`` for a PDF with a text layer."""

    @property
    def document_name(self) -> str:
        return f"{self.name}.{'png' if self.scan else 'pdf'}"

    def drafted(self) -> Draft:
        draft = Draft()
        self.draw(draft)
        if self.scan and len(draft.sheets) != 1:
            raise ValueError(f"the case {self.name} is a scan of more than one page")
        return draft

    def document(self) -> bytes:
        data = pdf(self.drafted().sheets)
        return self.scan.png(data) if self.scan else data

    def answer(self) -> Answer:
        draft = self.drafted()
        boxes = text_boxes(pdf(draft.sheets), draft.sheets)
        moved = self.scan.moved if self.scan else _unmoved
        return Answer(
            case=self.name,
            document=self.document_name,
            shows=self.shows,
            issues=self.issues,
            expectations=tuple(stated(boxes, moved) for stated in draft.stated),
        )


def _unmoved(box: Box) -> Box:
    return box
