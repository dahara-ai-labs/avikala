"""What the reader of a comparison is given: each page's picture and the
converters' outputs under a hidden number and hidden letters, and, for scoring
regions, each page with our pipeline's regions numbered on it."""

import html
import json
import random
import re
import secrets
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import TypedDict

from PIL import Image, ImageDraw, ImageFont

from avikala.pipeline.documents import DocumentConfig, open_document
from avikala.pipeline.figure_lines import (
    FIGURE_LINE,
    NOTE_MARKER,
    PRINT_LINE,
    TABLE_LINE,
)
from avikala.result import Element, ElementStatus, ElementType, Result
from avikala_bench.blind.convert import output_base, suffixed

REGION_SEED = 20261230
_LETTERS = "XYZUVWRST"
_FURNITURE = {ElementType.PAGE_HEADER, ElementType.PAGE_FOOTER, ElementType.PAGE_NUMBER}


def neutral_markdown(text: str) -> str:
    """The same placeholders for every converter, so that they do not give one
    away: pictures left out, what a converter says it did not read marked alike,
    and character references and escaped underscores written plain."""
    text = re.sub(r"<!-- image -->\s*", "", text)
    added = rf"(?:{FIGURE_LINE}|{PRINT_LINE}|{TABLE_LINE})\n*"
    text = re.sub(added, "", text, flags=re.MULTILINE)
    text = re.sub(NOTE_MARKER, "", text, flags=re.MULTILINE)
    text = text.replace("<!-- formula-not-decoded -->", "[formula not read]")
    text = re.sub(r"<!-- element \S+ failed -->", "[a part not read]", text)
    text = html.unescape(text).replace("\\_", "_")
    return re.sub(r"\n{3,}", "\n\n", text).strip() + "\n"


class Side(TypedDict):
    """A page of the key: which converter each letter stands for."""

    page: str
    outputs: dict[str, str]


class Key(TypedDict):
    """What says whose each output is, and the seed that drew it."""

    seed: int
    pages: dict[str, Side]


def assign_sides(
    pages: Sequence[str], converters: Sequence[str], *, seed: int
) -> dict[str, Side]:
    """The pages in a hidden order, and for each page which letter is whose."""
    rng = random.Random(seed)  # noqa: S311 - repeatable, not a secret
    order = list(pages)
    rng.shuffle(order)
    key: dict[str, Side] = {}
    for number, page in enumerate(order, 1):
        drawn = rng.sample(list(converters), len(converters))
        outputs = dict(zip(_LETTERS, drawn, strict=False))
        key[f"{number:02}"] = Side(page=page, outputs=outputs)
    return key


def page_picture(pdf: Path) -> Image.Image:
    """The page as the pipeline rasterises it, at 200 DPI and at most 3500."""
    config = DocumentConfig(dpi=200, max_long_side=3500)
    return open_document(pdf.read_bytes(), config).render(1).image


def hide(
    pages: Sequence[str],
    outputs: Mapping[str, Path],
    pdfs: Path,
    run: Path,
    *,
    seed: int | None = None,
) -> list[tuple[str, str]]:
    """Write ``run/reader/`` for the reader and ``run/key.json``, which the reader
    is not given. ``outputs`` is each converter's folder of Markdown. Returns the
    converters and pages with no output, which the reader is given as empty.

    The seed is drawn afresh unless one is given to repeat a run: with a seed in
    the repository, anybody who read it could work the letters out."""
    if len(outputs) > len(_LETTERS):
        raise ValueError(f"at most {len(_LETTERS)} converters")
    key_file = run / "key.json"
    if key_file.exists():
        # Readings already made would be matched to the wrong converters.
        raise FileExistsError(f"{key_file} is already drawn")
    reader = run / "reader"
    reader.mkdir(parents=True, exist_ok=True)
    missing: list[tuple[str, str]] = []
    seed = secrets.randbits(63) if seed is None else seed
    key = assign_sides(pages, list(outputs), seed=seed)
    for number, side in key.items():
        page = side["page"]
        picture = page_picture(pdfs / page)
        picture.thumbnail((1900, 1900))
        picture.save(reader / f"{number}.png")
        for letter, converter in side["outputs"].items():
            written = suffixed(output_base(outputs[converter], page), ".md")
            text = written.read_text("utf-8") if written.is_file() else ""
            if not written.is_file():
                missing.append((converter, page))
            (reader / f"{number}.{letter}.md").write_text(
                neutral_markdown(text), "utf-8"
            )
    held = Key(seed=seed, pages=key)
    key_file.write_text(json.dumps(held, indent=1), "utf-8")
    return missing


def _listed(number: int, element: Element) -> str:
    head = f"[{number}] ({element.type.value})"
    if element.status is not ElementStatus.SUCCEEDED:
        return f"{head} NOT READ: the tool reports a failure"
    if (element.text or "").strip():
        return f"{head} {element.text}"
    if element.type is ElementType.FIGURE:
        return f"{head} no text written"
    return f"{head} EMPTY TEXT"


def region_materials(
    pages: Sequence[str],
    parsed: Path,
    pdfs: Path,
    run: Path,
    *,
    seed: int = REGION_SEED,
) -> list[dict[str, str]]:
    """For each page of ``parsed``, our pipeline's results, under a hidden number:
    the page with its regions numbered, their texts, and each region's crop for
    the scorer. Returns what gave nothing without saying so."""
    order = list(pages)
    random.Random(seed).shuffle(order)  # noqa: S311 - repeatable, not a secret
    # Not `reader/`: these pictures have other numbers than the hidden pairs'.
    boxes, crops = run / "boxed", run / "regions"
    for folder in (boxes, crops):
        folder.mkdir(parents=True, exist_ok=True)
    regions: list[dict[str, object]] = []
    silent: list[dict[str, str]] = []
    index: dict[str, str] = {}
    for n, page in enumerate(order, 1):
        number = f"{n:02}"
        written = suffixed(output_base(parsed, page), ".result.json")
        if not written.is_file() or not written.stat().st_size:
            silent.append({"page": page, "what": "no result"})
            continue
        result = Result.model_validate_json(written.read_bytes())
        index[number] = page
        if not result.elements:
            silent.append({"page": page, "what": "no element on the page"})
        # The lines of pictures are not words of the page.
        elif not neutral_markdown(result.markdown).strip():
            silent.append({"page": page, "what": "elements and empty Markdown"})
        picture = page_picture(pdfs / page)
        boxed = picture.copy()
        draw = ImageDraw.Draw(boxed)
        font = ImageFont.load_default(size=max(18, picture.width // 80))
        listing: list[str] = []
        for k, element in enumerate(result.elements, 1):
            x0, y0, x1, y1 = element.bounding_box
            box = (
                int(x0 * picture.width),
                int(y0 * picture.height),
                round(x1 * picture.width),
                round(y1 * picture.height),
            )
            listing.append(_listed(k, element))
            draw.rectangle(box, outline=(220, 0, 0), width=3)
            label_at = (box[0] + 2, max(box[1] - 20, 0))
            draw.text(label_at, str(k), fill=(220, 0, 0), font=font)
            kind = element.type
            text = element.text or ""
            succeeded = element.status is ElementStatus.SUCCEEDED
            if succeeded and not text.strip():
                # A figure with nothing written is as it should be.
                if kind is ElementType.FIGURE:
                    continue
                what = f"region {k} ({kind.value}) has empty text"
                silent.append({"page": page, "what": what})
            region: dict[str, object] = {
                "key": f"{page}#{k}",
                "page": page,
                "type": kind.value,
                "furniture": kind in _FURNITURE,
            }
            regions.append(region)
            if not succeeded:
                region["unscorable"] = "failed"
            elif not text.strip():
                region["unscorable"] = "no text"
            elif box[2] - box[0] <= 2 or box[3] - box[1] <= 2:
                region["unscorable"] = "box too small"
            else:
                crop = (
                    crops / f"{page.removesuffix('.pdf').replace('/', '__')}__{k}.png"
                )
                picture.crop(box).save(crop)
                region["category"] = (
                    kind.value if kind.value in ("table", "formula") else "text"
                )
                region["text"] = text
                region["crop"] = str(crop.resolve())
        boxed.thumbnail((2000, 2000))
        boxed.save(boxes / f"{number}.png")
        picture.save(boxes / f"{number}_clean.png")
        (boxes / f"{number}.regions.txt").write_text(
            "\n\n".join(listing) + "\n", "utf-8"
        )
    (run / "regions.json").write_text(json.dumps(regions), "utf-8")
    (run / "index.json").write_text(json.dumps(index, indent=1), "utf-8")
    (run / "silent.json").write_text(json.dumps(silent, indent=1), "utf-8")
    return silent
