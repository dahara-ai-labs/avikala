"""Convert a list of one-page PDFs with Docling's default PDF pipeline, and write
each page's Markdown.

It runs only inside this environment. It imports nothing of the repository, and
the repository imports nothing of Docling.

    driver.py --pages LIST --pdfs DIR --out DIR

The layout model is held to the revision of the first run; Docling itself holds
its table model to a tag. The first run of this file downloads the models; set
HF_HUB_OFFLINE=1 and run it under the comparison's network rule after that.
"""

import argparse
import importlib
import json
import os
import time
from collections.abc import Sequence
from pathlib import Path
from typing import Any

# Before anything imports ONNX Runtime, whose builds report usage by default.
os.environ["ORT_DISABLE_TELEMETRY"] = "1"
os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
os.environ["DO_NOT_TRACK"] = "1"

# docling-project/docling-layout-heron
LAYOUT_REVISION = "8f39ad3c0b4c58e9c2d2c84a38465abf757272d8"


def output_base(folder: Path, page: str) -> Path:
    return folder / page.removesuffix(".pdf")


def _converter() -> Any:
    base = importlib.import_module("docling.datamodel.base_models")
    options = importlib.import_module("docling.datamodel.pipeline_options")
    documents = importlib.import_module("docling.document_converter")
    pipeline = options.PdfPipelineOptions()
    pipeline.layout_options.model_spec.revision = LAYOUT_REVISION
    pdf = documents.PdfFormatOption(pipeline_options=pipeline)
    return documents.DocumentConverter(format_options={base.InputFormat.PDF: pdf})


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="driver.py")
    parser.add_argument("--pages", type=Path, required=True)
    parser.add_argument("--pdfs", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    arguments = parser.parse_args(argv)
    converter = _converter()
    for page in arguments.pages.read_text("utf-8").split():
        base = output_base(arguments.out, page)
        record = base.parent / f"{base.name}.meta.json"
        if record.exists():
            continue
        base.parent.mkdir(parents=True, exist_ok=True)
        started = time.perf_counter()
        converted = converter.convert(arguments.pdfs / page, raises_on_error=False)
        status = str(converted.status.value)
        markdown = converted.document.export_to_markdown()
        (base.parent / f"{base.name}.md").write_text(markdown, "utf-8")
        seconds = round(time.perf_counter() - started, 2)
        outcome = {"page": page, "exit": status, "seconds": seconds}
        record.write_text(json.dumps(outcome), "utf-8")
        print(page, status, seconds, flush=True)


if __name__ == "__main__":
    main()
