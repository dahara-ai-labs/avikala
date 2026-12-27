"""Convert a list of one-page PDFs with Docling's default PDF pipeline, and write
each page's Markdown.

It runs only inside this environment. It imports nothing of the repository, and
the repository imports nothing of Docling.

    driver.py --pages LIST --pdfs DIR --out DIR

The models are held to those of ``pins.json``, and a run stops if one of them is
not. The first run of this file downloads the models; set
HF_HUB_OFFLINE=1 and run it under the comparison's network rule after that.
"""

import argparse
import hashlib
import importlib
import json
import os
import time
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

# Before anything imports ONNX Runtime, whose builds report usage by default.
os.environ["ORT_DISABLE_TELEMETRY"] = "1"
os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
os.environ["DO_NOT_TRACK"] = "1"

# The models' commits and the OCR model files' SHA-256.
_PINS = json.loads(Path(__file__).with_name("pins.json").read_text("utf-8"))
LAYOUT_REVISION: str = _PINS["layout"]["commit"]


class PinError(Exception):
    """A model that is not the pinned one."""


def check_files(folder: Path, pins: Mapping[str, str]) -> None:
    for name, sha256 in pins.items():
        path = folder / name
        if not path.is_file():
            raise PinError(f"{name} is missing from {folder}")
        found = hashlib.sha256(path.read_bytes()).hexdigest()
        if found != sha256:
            raise PinError(f"{name} has SHA-256 {found}, not {sha256}")


def check_commit(snapshot: Path, commit: str) -> None:
    """A Hub snapshot's folder is named by its commit."""
    if snapshot.name != commit:
        raise PinError(f"{snapshot} is not at commit {commit}")


def _check_models(converter: Any) -> None:
    """The layout model is asked for by commit; the table model is held by
    Docling to a tag, and the OCR files come with RapidOCR, so both are checked
    once they are loaded."""
    base = importlib.import_module("docling.datamodel.base_models")
    converter.initialize_pipeline(base.InputFormat.PDF)
    hub = importlib.import_module("huggingface_hub")
    table = _PINS["table"]
    held = hub.snapshot_download(
        table["repository"], revision=table["tag"], local_files_only=True
    )
    check_commit(Path(held), table["commit"])
    rapidocr = importlib.import_module("rapidocr")
    check_files(Path(str(rapidocr.__file__)).parent / "models", _PINS["ocr"])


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
    _check_models(converter)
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
