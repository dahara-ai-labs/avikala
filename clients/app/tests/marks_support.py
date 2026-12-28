"""Recordings written by a test, with findings at places of its own choosing."""

import json
import shutil
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from slm_ocr_app.sources.recording import SAMPLES

_PICTURE = SAMPLES / "invoice" / "pages" / "1.webp"
_KINDS = ("failed", "doubtful", "does_not_add_up", "could_not_be_judged")


def paragraph(identifier: str, at: int, **fields: Any) -> dict[str, Any]:
    """A paragraph of a recording, the ``at``-th box down its page."""
    top = 0.05 + 0.08 * (at % 11)
    return {
        "id": identifier,
        "type": "paragraph",
        "label": "text",
        "box": [0.1, top, 0.9, top + 0.05],
        "status": "succeeded",
        "blocks": [{"kind": "text", "runs": [{"text": f"Words of {identifier}."}]}],
        **fields,
    }


def table(identifier: str, rows: int = 4) -> dict[str, Any]:
    """A table of ``rows`` rows under its headings, of a name and a figure."""
    cells: list[dict[str, Any]] = [
        {"row": 1, "column": 1, "text": "Name", "header": True},
        {"row": 1, "column": 2, "text": "Figure", "header": True},
    ]
    for row in range(2, rows + 1):
        cells.append({"row": row, "column": 1, "text": f"Entry {row}"})
        cells.append({"row": row, "column": 2, "text": f"{row}.00"})
    made = {"rows": rows, "columns": 2, "header_rows": 1, "cells": cells}
    return {
        "id": identifier,
        "type": "table",
        "label": "table",
        "box": [0.1, 0.4, 0.9, 0.8],
        "status": "succeeded",
        "blocks": [{"kind": "table", "table": made}],
    }


def finding(identifier: str, kind: str, page: int = 1, **place: Any) -> dict[str, Any]:
    return {
        "id": identifier,
        "check": "tables",
        "kind": kind,
        "page": page,
        "reason": f"The reason of {identifier}.",
        **place,
    }


def recording(
    folder: Path,
    pages: Sequence[tuple[list[dict[str, Any]], list[dict[str, Any]]]],
    checks: Sequence[dict[str, Any]] = (),
    size: tuple[int, int] = (595, 842),
    state: str = "finished",
) -> Path:
    """A folder of samples that holds one recording, ``written``, whose pages hold
    these elements and findings."""
    made = folder / "written"
    (made / "pages").mkdir(parents=True)
    found = [one for _, findings in pages for one in findings]
    document = {
        "id": "written",
        "name": "written.pdf",
        "source": "recording",
        "made_up": True,
        "state": state,
        "revision": 1,
        "changed": list(range(1, len(pages) + 1)),
        "pages": [
            {
                "number": number,
                "width": size[0],
                "height": size[1],
                "unit": "point",
                "state": "done",
            }
            for number in range(1, len(pages) + 1)
        ],
        "findings": {
            kind: sum(one["kind"] == kind for one in found) for kind in _KINDS
        },
        "checks": list(checks)
        or [{"id": "tables", "name": "Shape and stated totals", "state": "done"}],
    }
    (made / "document.json").write_text(json.dumps(document), encoding="utf-8")
    for number, (elements, findings) in enumerate(pages, 1):
        page = {"number": number, "elements": elements, "findings": findings}
        path = made / "pages" / f"{number}.json"
        path.write_text(json.dumps(page), encoding="utf-8")
        shutil.copyfile(_PICTURE, made / "pages" / f"{number}.webp")
    return folder
