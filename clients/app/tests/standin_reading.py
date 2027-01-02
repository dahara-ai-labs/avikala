"""A reading process for the tests: it tells what the document it is given says it
should, in place of reading it. What it is to do is written after the end of the
PDF, where no reader of PDFs looks, so that each document of a test can do
something else. It runs the real process's end, `processes.telling`.

The steps, one after another:

``{"open": true}``             the document was opened
``{"lay": 1, "parts": 3}``     page 1 has three parts, ``p1-1`` to ``p1-3``
``{"read": 1, "part": 2}``     the second is read; with ``"failed": true``, not
                               (both steps take ``"type"``, else a paragraph)
``{"elements": [...]}``        a page's parts, laid and read, as a result's;
                               with ``"read"``, only those of these IDs are read
``{"done": 1}``                page 1 is done
``{"finish": true}``           the result, of what was told, with the ``findings``
                               and ``checks`` given beside it
``{"replay": "statement"}``    a sample recording, page by page
``{"gate": "/a/path"}``        wait until that file is there
``{"sleep": 0.5}``             wait
``{"crash": true}``, ``{"hang": true}``, ``{"freeze": true}``
``{"say": "text"}``            these bytes, as one frame
``{"fail": "no_memory"}``      why it cannot be run to its end
"""

import ctypes
import json
import os
import signal
import sys
import time
from collections.abc import Sequence
from pathlib import Path
from typing import Any, cast

from avikala.local import engine as local_engine
from avikala.pipeline.documents import open_document
from avikala.pipeline.report import ParseReport, StageSeconds
from avikala.result import Check, Element, Finding, Page, Result
from avikala_app import reading
from avikala_app.processes import Say, telling

MARK = b"\n%STANDIN:"
SAMPLES = Path(__file__).resolve().parents[1] / "src/avikala_app/samples"


def _report() -> ParseReport:
    return ParseReport(
        package_version="0",
        profile=local_engine.DEFAULT_PROFILE,
        layout_model_revision=None,
        configuration={},
        seconds=StageSeconds(
            open=0,
            triage=0,
            rasterise=0,
            layout=0,
            crop=0,
            recognise=0,
            assemble=0,
            total=0,
        ),
        pages=0,
        regions=0,
        recognition_requests=0,
        retries=0,
        failures=(),
        triage=(),
    )


class Reading:
    def __init__(self, data: bytes, say: Say) -> None:
        self.say = say
        self.pages = [
            Page(
                number=page.number,
                width=page.width,
                height=page.height,
                unit=page.unit,
            )
            for page in open_document(data).pages
        ]
        self.read: list[Element] = []

    def tell(self, told: reading.Told) -> None:
        self.say(told.model_dump_json().encode())

    def lay(self, page: int, parts: list[dict[str, Any]]) -> None:
        self.tell(
            reading.LaidOut(
                page=page, elements=[reading.Found.model_validate(one) for one in parts]
            )
        )

    def element(self, **fields: Any) -> None:
        made = Element.model_validate({"reading_order": 0, **fields}, strict=False)
        self.read.append(made)
        self.tell(reading.ElementRead(element=made))

    def finish(
        self,
        findings: Sequence[dict[str, Any]] = (),
        checks: Sequence[dict[str, Any]] = (),
    ) -> None:
        elements = [
            one.model_copy(update={"reading_order": order})
            for order, one in enumerate(
                sorted(self.read, key=lambda one: one.page), start=1
            )
        ]
        result = Result(
            schema_version="1.1.0" if findings or checks else "1.0.0",
            pages=tuple(self.pages),
            markdown="",
            elements=tuple(elements),
            findings=tuple(
                Finding.model_validate(one, strict=False) for one in findings
            ),
            checks=tuple(Check.model_validate(one, strict=False) for one in checks),
        )
        self.tell(reading.Finished(result=result, report=_report()))


def _box(part: int) -> list[float]:
    top = 0.04 + 0.06 * ((part - 1) % 15)
    return [0.1, top, 0.9, top + 0.04]


def _text(element: dict[str, Any]) -> tuple[str, str | None]:
    """The text of a sample's element as a recogniser would give it, and its
    format."""
    parts: list[str] = []
    form = None
    for block in element["blocks"]:
        match block["kind"]:
            case "text":
                parts.append(
                    "".join(
                        run["text"] if "text" in run else f"\\({run['math']}\\)"
                        for run in block["runs"]
                    )
                )
            case "table":
                table = block["table"]
                rows = [
                    "".join(
                        f"<td>{cell['text']}</td>"
                        for cell in table["cells"]
                        if cell["row"] == number
                    )
                    for number in range(1, table["rows"] + 1)
                ]
                parts.append(f"<table><tr>{'</tr><tr>'.join(rows)}</tr></table>")
                form = "html"
            case "formula":
                parts.append(block["latex"])
                form = "latex"
            case _:
                parts.append(block["text"])
    return "\n".join(parts), form


def _replay(into: Reading, sample: str, gate: str | None) -> None:
    """The sample's pages, each laid out and then read part by part. With
    ``gate``, each step of it waits for the file ``gate.<n>``."""
    steps = 0

    def wait() -> None:
        nonlocal steps
        steps += 1
        if gate:
            _wait_for(Path(f"{gate}.{steps}"), Path(gate))

    into.tell(reading.Opened(pages=into.pages))
    for page in into.pages:
        recorded = json.loads(
            (SAMPLES / sample / f"pages/{page.number}.json").read_text()
        )
        wait()
        into.lay(
            page.number,
            [
                {
                    "id": one["id"],
                    "type": one["type"],
                    "layout_label": one.get("label"),
                    "box": one["box"],
                }
                for one in recorded["elements"]
            ],
        )
        for one in recorded["elements"]:
            wait()
            fields = {
                "id": one["id"],
                "type": one["type"],
                "page": page.number,
                "layout_label": one.get("label"),
                "bounding_box": one["box"],
                "status": one["status"],
            }
            if one["status"] == "failed":
                fields["error"] = {"message": one["error"]}
            else:
                text, form = _text(one)
                if form is None and one["type"] in ("table", "formula"):
                    form = "html" if one["type"] == "table" else "latex"
                fields |= {"text": text, **({"text_format": form} if form else {})}
            into.element(**fields)
        into.tell(reading.PageRead(page=page.number))
    wait()
    into.finish()


def _wait_for(*paths: Path) -> None:
    while not any(path.exists() for path in paths):
        time.sleep(0.01)


def _do(step: dict[str, Any], into: Reading, parts: dict[int, int]) -> None:
    match step:
        case {"open": True}:
            into.tell(reading.Opened(pages=into.pages))
        case {"lay": int(page), "parts": int(count)}:
            parts[page] = count
            type_ = step.get("type", "paragraph")
            into.lay(
                page,
                [
                    {"id": f"p{page}-{one}", "type": type_, "box": _box(one)}
                    for one in range(1, count + 1)
                ],
            )
        case {"read": int(page), "part": int(part)}:
            said: dict[str, Any] = (
                {"status": "failed", "error": {"message": "cut off"}}
                if step.get("failed")
                else {"status": "succeeded", "text": f"Part {part} of page {page}."}
            )
            into.element(
                id=f"p{page}-{part}",
                type=step.get("type", "paragraph"),
                page=page,
                bounding_box=_box(part),
                **said,
            )
        case {"elements": given}:  # One page's, as a result holds them.
            found = cast("list[dict[str, Any]]", given)
            into.lay(
                found[0]["page"],
                [
                    {
                        "id": one["id"],
                        "type": one["type"],
                        "layout_label": one["layout_label"],
                        "box": one["bounding_box"],
                    }
                    for one in found
                ],
            )
            for one in found:
                if one["id"] not in step.get("read", [one["id"]]):
                    continue
                into.element(**{k: v for k, v in one.items() if k != "reading_order"})
        case {"done": int(page)}:
            into.tell(reading.PageRead(page=page))
        case {"finish": True}:
            into.finish(step.get("findings", ()), step.get("checks", ()))
        case {"replay": str(sample)}:
            _replay(into, sample, step.get("gate"))
        case {"gate": str(path)}:
            _wait_for(Path(path))
        case {"sleep": seconds}:
            time.sleep(seconds)
        case {"crash": True}:
            into.say.flush()
            os.kill(os.getpid(), signal.SIGSEGV)
            time.sleep(60)
        case {"hang": True}:
            time.sleep(3600)
        case {"freeze": True}:
            into.say.flush()
            ctypes.PyDLL(None).sleep(3600)
        case {"say": str(text)}:
            into.say(text.encode())
        case {"fail": why}:
            into.tell(reading.Failed(why=why))
        case other:
            raise LookupError(str(other))


def main() -> None:
    with telling(arguments=sys.argv[1:]) as (request, say):
        asked = reading.Asked.model_validate_json(request)
        data = Path(asked.path).read_bytes()
        script = data.rpartition(MARK)[2]
        into = Reading(data, say)
        parts: dict[int, int] = {}
        for step in json.loads(script):
            _do(step, into, parts)


if __name__ == "__main__":
    main()
