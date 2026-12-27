"""The blind page comparison's steps: ``python -m slm_ocr_bench.blind STEP``."""

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path
from statistics import fmean
from typing import Any

from pydantic import BaseModel, ConfigDict, TypeAdapter

from slm_ocr_bench import datasets
from slm_ocr_bench.blind import METHOD, convert, count, draw, materials, offline

_READINGS = TypeAdapter(list[count.Reading])
_LABELS = TypeAdapter(list[count.PageLabels])
_REGIONS = TypeAdapter(list[count.Region])


class Reader(BaseModel):
    """Who or what did a reading, kept beside it."""

    model_config = ConfigDict(extra="forbid", strict=True)

    reader: str
    # For software, its version and settings; empty for a person.
    settings: str


def scorer_manifest() -> datasets.Manifest:
    """The picture model's weights, at their pinned commit."""
    held = json.loads((METHOD / "scorer-model.json").read_text("utf-8"))
    files = tuple(datasets.DatasetFile(**file) for file in held["files"])
    return datasets.Manifest(held["repository"], held["revision"], files)


def _load(path: Path) -> Any:
    return json.loads(path.read_text("utf-8"))


def _draw(arguments: argparse.Namespace) -> Any:
    pages = draw.pages_by_category(datasets.load_manifest("olmocrbench"))
    lists = draw.draw_lists(pages)
    for name, listed in lists.items():
        if arguments.check:
            if draw.read_list(METHOD / "pages" / f"{name}.txt") != listed:
                sys.exit(f"the committed {name} is not what the draw gives")
        else:
            arguments.out.mkdir(parents=True, exist_ok=True)
            (arguments.out / f"{name}.txt").write_text("\n".join(listed) + "\n")
    return {name: len(listed) for name, listed in lists.items()}


def _offline_check(arguments: argparse.Namespace) -> Any:
    offline.check_blocks()
    return {"rule": str(offline.RULE), "blocks outside addresses": True}


def _convert(arguments: argparse.Namespace) -> Any:
    if not arguments.unsandboxed:
        offline.check_blocks()
    slm_ocr = str(Path(sys.executable).parent / "slm-ocr")

    def command(page: Path, base: Path) -> list[str]:
        parse = convert.parse_command(
            page,
            base,
            slm_ocr=slm_ocr,
            engine_url=arguments.engine_url,
            model=arguments.model,
            profile=arguments.profile,
        )
        return parse if arguments.unsandboxed else offline.sandboxed(parse)

    outcomes = convert.convert(
        draw.read_list(arguments.pages),
        arguments.pdfs,
        arguments.out,
        command=command,
    )
    return {"pages": len(outcomes), "not exit 0": [o for o in outcomes if o["exit"]]}


def _hide(arguments: argparse.Namespace) -> Any:
    outputs = dict(given.split("=", 1) for given in arguments.output)
    missing = materials.hide(
        draw.read_list(arguments.pages),
        {name: Path(folder) for name, folder in outputs.items()},
        arguments.pdfs,
        arguments.run,
        seed=arguments.seed,
    )
    return {"given to the reader as empty": missing}


def _regions(arguments: argparse.Namespace) -> Any:
    silent = materials.region_materials(
        draw.read_list(arguments.pages),
        arguments.parsed,
        arguments.pdfs,
        arguments.run,
        seed=arguments.seed,
    )
    return {"gave nothing without saying so": len(silent)}


def _scorer_model(arguments: argparse.Namespace) -> Any:
    fetched = datasets.fetch(scorer_manifest(), arguments.dir, under="")
    return {"downloaded": fetched.downloaded, "kept": fetched.kept}


def _reading(
    run: Path, folder: Path
) -> tuple[Reader, dict[str, dict[str, list[count.Fault]]]]:
    """Who read, from ``folder/reader.json``, and what they found, from every
    other JSON file there."""
    reader = Reader.model_validate_json((folder / "reader.json").read_bytes())
    readings = [
        reading
        for path in sorted(folder.glob("*.json"))
        if path.name != "reader.json"
        for reading in _READINGS.validate_json(path.read_bytes())
    ]
    key = _load(run / "key.json")["pages"]
    return reader, count.by_converter(key, readings)


def _units(run: Path, pages: Sequence[str]) -> dict[str, list[str]]:
    return {
        page: [
            u.get("id", "") for u in _load(run / "content" / f"{page}.json")["units"]
        ]
        for page in pages
    }


def _count(arguments: argparse.Namespace) -> Any:
    run: Path = arguments.run
    folders: list[Path] = arguments.findings or [run / "findings"]
    reader, readings = _reading(run, folders[0])
    units = _units(run, list(readings))
    figures = count.compare(
        readings,
        {page: len(held) for page, held in units.items()},
        against=arguments.against,
        draws=arguments.draws,
    )
    return {"reader": reader.model_dump(), **figures}


def _agreement(arguments: argparse.Namespace) -> Any:
    if len(arguments.findings or []) != 2:
        sys.exit("agreement is between two readings: give --findings twice")
    (first, a), (second, b) = (_reading(arguments.run, f) for f in arguments.findings)
    return {
        "readers": [first.reader, second.reader],
        **count.agreement(a, b, _units(arguments.run, list(a))),
    }


def _count_regions(arguments: argparse.Namespace) -> Any:
    run: Path = arguments.run
    index: dict[str, str] = _load(run / "index.json")
    labels: dict[str, str] = {}
    outside: dict[str, int] = {}
    for path in sorted((run / "labels").glob("*.json")):
        for page in _LABELS.validate_json(path.read_bytes()):
            outside[page.page] = len(page.outside)
            for region in page.regions:
                labels[f"{index[page.page]}#{region.i}"] = region.v
    scores = _load(run / "scores.json")
    silent = _load(run / "silent.json")
    figures = count.region_figures(
        list(index.values()),
        _REGIONS.validate_json((run / "regions.json").read_bytes()),
        {entry["key"]: entry.get("score") for entry in scores},
        labels,
        draws=arguments.draws,
    )
    seconds = {
        step: round(fmean(held), 2)
        for step in ("render", "score")
        if (held := [e[f"{step}_seconds"] for e in scores if f"{step}_seconds" in e])
    }
    return {
        **figures,
        "pages_with_no_result": sum(s["what"] == "no result" for s in silent),
        "outside_regions": {
            "losses": sum(outside.values()),
            "pages": sum(n > 0 for n in outside.values()),
        },
        "seconds_per_region": seconds,
    }


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="slm_ocr_bench.blind", description=__doc__)
    steps = parser.add_subparsers(required=True)
    pdfs = datasets.dataset_dir("olmocrbench") / draw.PDFS

    def step(name: str, run: Any, summary: str) -> argparse.ArgumentParser:
        added = steps.add_parser(name, help=summary)
        added.set_defaults(run_step=run)
        return added

    drawn = step("draw", _draw, "draw the page lists from the manifest")
    how = drawn.add_mutually_exclusive_group(required=True)
    how.add_argument("--check", action="store_true", help="against the committed")
    how.add_argument("--out", type=Path)

    step("offline-check", _offline_check, "check that the network rule blocks")

    converted = step("convert", _convert, "run slm-ocr parse over a page list")
    converted.add_argument("--out", type=Path, required=True)
    converted.add_argument("--engine-url", required=True)
    converted.add_argument("--model", default="zai-org/GLM-OCR")
    converted.add_argument("--profile", default="glm-ocr")
    converted.add_argument(
        "--unsandboxed", action="store_true", help="where there is no sandbox-exec"
    )

    hidden = step("hide", _hide, "hide whose output is whose")
    hidden.add_argument("--run", type=Path, required=True)
    hidden.add_argument(
        "--output", action="append", required=True, metavar="NAME=FOLDER"
    )
    hidden.add_argument("--seed", type=int, help="only to repeat a run's key")

    cut = step("regions", _regions, "number and cut out our pipeline's regions")
    cut.add_argument("--parsed", type=Path, required=True)
    cut.add_argument("--run", type=Path, required=True)
    cut.add_argument("--seed", type=int, default=materials.REGION_SEED)

    for added in (converted, hidden, cut):
        added.add_argument("--pages", type=Path, required=True)
        added.add_argument("--pdfs", type=Path, default=pdfs)

    model = step("scorer-model", _scorer_model, "fetch the picture model's weights")
    model.add_argument("--dir", type=Path, required=True)

    counted = step("count", _count, "the figures of the readings")
    counted.add_argument("--against", action="append", default=[], metavar="NAME")
    agreed = step("agreement", _agreement, "how far two readings agree")
    agreed.add_argument("--run", type=Path, required=True)
    for added in (counted, agreed):
        added.add_argument("--findings", type=Path, action="append", metavar="FOLDER")
    scored = step("count-regions", _count_regions, "the figures of the scores")
    for added, draws in ((counted, 20000), (scored, 4000)):
        added.add_argument("--run", type=Path, required=True)
        added.add_argument("--draws", type=int, default=draws)
    return parser


def main(argv: Sequence[str] | None = None) -> None:
    arguments = _parser().parse_args(argv)
    print(json.dumps(arguments.run_step(arguments), indent=1))


if __name__ == "__main__":
    main()
