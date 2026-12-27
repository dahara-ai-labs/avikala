"""The right answer of one case, as ``<case>.answer.json`` holds it.

An answer is a list of **expectations**, in the reading order of the document.
Each says one thing a right reading does, and where on the page it is about: the
page's number, counted from 1, and a box as fractions of the page as displayed,
``[x0, y0, x1, y1]`` from the top left, as ``result.v1`` writes one. A reader's
**mark** (a part it says it did not read) is matched against that place.

``mark_ok`` says that a mark there is as good as reading it: print under a
stamp, or a page that cannot be read at all.
"""

from collections import Counter
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

type Box = tuple[float, float, float, float]

WHOLE_PAGE: Box = (0.0, 0.0, 1.0, 1.0)


class _Model(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Spot(_Model):
    """A place on a page."""

    page: int = Field(ge=1)
    box: Box

    @model_validator(mode="after")
    def _is_a_box(self) -> Self:
        x0, y0, x1, y1 = self.box
        if not (0 <= x0 < x1 <= 1 and 0 <= y0 < y1 <= 1):
            raise ValueError(f"not a box as fractions of a page: {self.box}")
        return self


class Passage(Spot):
    text: str = Field(min_length=1)


class _Expectation(Spot):
    id: str = Field(min_length=1)
    mark_ok: bool = False


class Text(_Expectation):
    """``text`` is on the page, as these words one after the other, ``times``
    times: no fewer, and no more."""

    kind: Literal["text"] = "text"
    text: str = Field(min_length=1)
    times: int = Field(default=1, ge=1)
    bare: bool = False
    """The words may have punctuation around them, as the label of a chart does
    where a reader writes ``January: 312``."""


class Absent(_Expectation):
    """``text`` is nowhere on the page. Its place is that of what a reader would
    have written it for, such as the misprint it corrects."""

    kind: Literal["absent"] = "absent"
    text: str = Field(min_length=1)


class _Row(_Expectation):
    """A row of the table ``table``, cell by cell from the left. A position in
    ``covered`` is one that a merged cell reaches over: ``cells`` holds that
    cell's text there, and a reading may repeat it or leave the position
    empty."""

    table: str = Field(min_length=1)
    cells: tuple[str, ...] = Field(min_length=1)
    covered: tuple[int, ...] = ()

    @model_validator(mode="after")
    def _covers_its_own_cells(self) -> Self:
        if any(not 0 <= position < len(self.cells) for position in self.covered):
            raise ValueError("a covered position is a position of the row")
        return self


class Header(_Row):
    """A row of the table's head. A reading has it at least once, however often
    the document prints it."""

    kind: Literal["header"] = "header"


class Row(_Row):
    """A row of the table's body. Two that are alike each want a row of their
    own."""

    kind: Literal["row"] = "row"


class Rows(_Expectation):
    """The body of the table ``table`` has as many rows as its ``row``
    expectations, no more and no fewer, and those that are read come in their
    order."""

    kind: Literal["rows"] = "rows"
    table: str = Field(min_length=1)


class Empty(_Expectation):
    """The page holds nothing to read."""

    kind: Literal["empty"] = "empty"


class Unread(_Expectation):
    """The page cannot be read, so a reading has to mark it."""

    kind: Literal["unread"] = "unread"


class Ranked(Passage):
    depth: int = Field(ge=1)


class _Group(_Model):
    """An expectation about several passages at once. Each passage is also a
    ``text`` expectation of the answer."""

    id: str = Field(min_length=1)
    mark_ok: bool = False


class Order(_Group):
    """The passages come in this order, with none of those in ``apart`` between
    the first and the last of them, such as a sidebar in the main text."""

    kind: Literal["order"] = "order"
    parts: tuple[Passage, ...] = Field(min_length=2)
    apart: tuple[Passage, ...] = ()


class Pairs(_Group):
    """The passages are pairs of a label and its value, and each value stands
    with its label, as in a chart."""

    kind: Literal["pairs"] = "pairs"
    parts: tuple[Passage, ...] = Field(min_length=4)
    """A label, its value, the next label, its value, and so on."""

    @model_validator(mode="after")
    def _is_pairs(self) -> Self:
        if len(self.parts) % 2:
            raise ValueError("every label has a value")
        return self


class Outline(_Group):
    """Each passage is a heading, and the headings are levels deeper or higher
    than one another as their ``depth`` says."""

    kind: Literal["outline"] = "outline"
    parts: tuple[Ranked, ...] = Field(min_length=2)


class Nesting(_Group):
    """Each passage is an item of a list, nested in the others as its ``depth``
    says."""

    kind: Literal["list"] = "list"
    parts: tuple[Ranked, ...] = Field(min_length=2)


type Placed = Text | Absent | Header | Row | Rows | Empty | Unread
type Grouped = Order | Outline | Nesting | Pairs
type Expectation = Annotated[Placed | Grouped, Field(discriminator="kind")]


class Answer(_Model):
    case: str = Field(pattern=r"^[a-z0-9]+(-[a-z0-9]+)*$")
    document: str
    """The case's document, beside the answer."""

    shows: str
    """The failure the case is about, in a sentence."""

    issues: tuple[int, ...]
    """The repository's feature issues that are about this failure."""

    expectations: tuple[Expectation, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def _hangs_together(self) -> Self:
        repeated = [
            name
            for name, count in Counter(one.id for one in self.expectations).items()
            if count > 1
        ]
        if repeated:
            raise ValueError(f"expectation ids must be unique: {repeated}")
        texts = {
            (one.page, one.text) for one in self.expectations if isinstance(one, Text)
        }
        loose = [
            part.text
            for one in self.expectations
            if isinstance(one, Order | Outline | Nesting | Pairs)
            for part in (*one.parts, *(one.apart if isinstance(one, Order) else ()))
            if (part.page, part.text) not in texts
        ]
        if loose:
            raise ValueError(f"no text expectation for the passages {loose}")
        with_rows = {one.table for one in self.expectations if isinstance(one, Row)}
        for one in self.expectations:
            if isinstance(one, Rows | Header) and one.table not in with_rows:
                raise ValueError(f"the table {one.table!r} has no row")
        return self
