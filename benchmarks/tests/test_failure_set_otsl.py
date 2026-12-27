"""The failure set's tables, answered in OTSL and converted, keep every cell
where the scorer looks for it. The answers are made from the tables the pages
are drawn from, not by a recogniser.
"""

from collections.abc import Sequence
from typing import Any

import pytest

from failure_set_support import answer, blocks
from slm_ocr.pipeline.normalisation import normalise
from slm_ocr.pipeline.otsl import otsl_to_html
from slm_ocr.pipeline.recognition import RecognitionKind
from slm_ocr.result import ElementType, TextFormat
from slm_ocr_bench.failures import drawing
from slm_ocr_bench.failures.answers import Header, Row
from slm_ocr_bench.failures.cases import CASES
from slm_ocr_bench.failures.reading import from_markdown
from slm_ocr_bench.failures.scoring import Outcome, score

_DrawnRows = Sequence[Sequence[drawing.Cell | str]]

TABLE_CASES = [
    name
    for name in CASES
    if any(isinstance(one, Header | Row) for one in answer(name).expectations)
]


def otsl(columns: int, rows: _DrawnRows) -> str:
    """The OTSL of the table drawn from ``rows``, as ``Sheet.table`` places its
    cells."""
    reached: dict[tuple[int, int], str] = {}
    written: list[str] = []
    for number, row in enumerate(rows):
        waiting = iter(row)
        for column in range(columns):
            if (number, column) in reached:
                written.append(reached[number, column])
                continue
            given = next(waiting)
            cell = drawing.Cell((given,)) if isinstance(given, str) else given
            written.append(f"<fcel>{cell.text}" if cell.text else "<ecel>")
            for down in range(cell.down):
                for across in range(cell.across):
                    if down or across:
                        token = "<xcel>" if down and across else None
                        token = token or ("<ucel>" if down else "<lcel>")
                        reached[number + down, column + across] = token
        written.append("<nl>")
    return "".join(written)


def drawn_tables(name: str, monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """The OTSL of each table the case's pages draw, in drawing order."""
    drawn: list[str] = []
    table = drawing.Sheet.table

    def kept(
        sheet: drawing.Sheet,
        x: float,
        y: float,
        widths: Sequence[float],
        rows: _DrawnRows,
        **options: Any,
    ) -> list[drawing.TableRow]:
        drawn.append(otsl(len(widths), rows))
        return table(sheet, x, y, widths, rows, **options)

    monkeypatch.setattr(drawing.Sheet, "table", kept)
    CASES[name].drafted()
    return drawn


def converted(table: str) -> str:
    text, text_format = normalise(
        otsl_to_html(table),
        element_type=ElementType.TABLE,
        kind=RecognitionKind.TABLE,
        table_format=TextFormat.HTML,
    )
    assert text_format is TextFormat.HTML
    return text


def test_the_failure_set_has_tables() -> None:
    assert "table-merged-cell" in TABLE_CASES


@pytest.mark.parametrize("name", TABLE_CASES)
def test_a_table_converted_from_otsl_reads_right(
    name: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    tables = [converted(table) for table in drawn_tables(name, monkeypatch)]
    # The right reading's tables give way to the converted ones, in its place.
    written = blocks(name)
    places = [n for n, block in enumerate(written) if block.startswith("<table>")]
    for place in reversed(places):
        del written[place]
    written[places[0] : places[0]] = tables

    scored = score(answer(name), from_markdown("\n\n".join(written)))

    wrong = {
        judged.expectation.id: judged.outcome
        for judged in scored.judged
        if judged.outcome not in (Outcome.RIGHT, Outcome.ALLOWED)
    }
    assert wrong == {}


def test_a_merged_cell_of_the_set_is_merged_in_otsl(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    [table] = drawn_tables("table-merged-cell", monkeypatch)

    assert table.startswith("<fcel>Stage<fcel>Volume<lcel><fcel>Note<nl><ucel>")
    assert 'rowspan="4"' in converted(table)
    assert 'colspan="2"' in converted(table)
