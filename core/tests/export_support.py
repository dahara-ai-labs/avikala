"""Results with made tables, for the tests of the export."""

import re
from html import escape

from slm_ocr.result import Result

BOX = (0.1, 0.2, 0.9, 0.4)


def html(*rows: list[str], head: int = 0, caption: str = "") -> str:
    """A table of those cells. The first ``head`` rows are header cells. A cell
    may begin with ``[RxC]``, its row and column spans."""

    def cell(text: str, tag: str) -> str:
        spans = ""
        if span := re.match(r"\[([0-9]+)x([0-9]+)\]", text):
            spans = f' rowspan="{span[1]}" colspan="{span[2]}"'
            text = text[span.end() :]
        return f"<{tag}{spans}>{escape(text)}</{tag}>"

    written = "".join(
        "<tr>"
        + "".join(cell(text, "th" if number < head else "td") for text in row)
        + "</tr>"
        for number, row in enumerate(rows)
    )
    title = f"<caption>{escape(caption)}</caption>" if caption else ""
    return f"<table>{title}{written}</table>"


def element(
    text: str,
    *,
    element_id: str = "p1-1",
    page: int = 1,
    order: int = 0,
    kind: str = "table",
    text_format: str | None = "html",
) -> dict[str, object]:
    made: dict[str, object] = {
        "id": element_id,
        "type": kind,
        "page": page,
        "bounding_box": list(BOX),
        "reading_order": order,
        "status": "succeeded",
        "text": text,
    }
    if text_format is not None:
        made["text_format"] = text_format
    return made


def failed(
    *, element_id: str, page: int = 1, order: int = 0, kind: str = "table"
) -> dict[str, object]:
    return {
        "id": element_id,
        "type": kind,
        "page": page,
        "bounding_box": list(BOX),
        "reading_order": order,
        "status": "failed",
        "error": {"message": "the engine did not answer"},
    }


def result(*elements: dict[str, object], pages: int = 1) -> Result:
    return Result.model_validate(
        {
            "schema_version": "1.0.0",
            "pages": [
                {"number": number, "width": 9, "height": 9, "unit": "pixel"}
                for number in range(1, pages + 1)
            ],
            "markdown": "",
            "elements": list(elements),
        }
    )


def of_tables(*tables: str) -> Result:
    """A result of one page with those tables, ``p1-1`` onwards."""
    return result(
        *(
            element(text, element_id=f"p1-{number}", order=number)
            for number, text in enumerate(tables, start=1)
        )
    )
