"""JPEG against PNG for the app's page pictures, on a scan and on small print.

    uv run --locked python clients/app/scripts/compare_pictures.py OUTPUT_FOLDER

A page of two of the samples is drawn by the pipeline's own renderer, as the app
draws it, and written each way. For each it prints the size, the time to write it
(the median of nine) and to read it back, and how far it is from the drawn page.
To OUTPUT_FOLDER goes, for each case, a part of the page at 200 %: PNG above and
JPEG below. ``docs/app.md`` records what was found, and the choice.
"""

import argparse
import io
import math
import statistics
import time
from pathlib import Path
from typing import Any

from PIL import Image, ImageChops, ImageStat

from slm_ocr.pipeline.documents import open_document

SAMPLES = Path(__file__).resolve().parents[1] / "src/slm_ocr_app/samples"

# Each case: a sample, and the part of its first page to look at, as fractions.
CASES = {
    "scan": ("delivery", (0.07, 0.62, 0.50, 0.76)),
    "small-print": ("report", (0.10, 0.755, 0.55, 0.84)),
}
# As `slm_ocr_app.pictures` writes a page, and PNG as Pillow writes it.
KINDS: dict[str, dict[str, Any]] = {
    "jpeg": {"format": "JPEG", "quality": 90, "subsampling": 0},
    "png": {"format": "PNG"},
}
ROUNDS = 9


def _written(image: Image.Image, kind: str) -> tuple[bytes, float]:
    times: list[float] = []
    data = io.BytesIO()
    for _ in range(ROUNDS):
        data = io.BytesIO()
        started = time.perf_counter()
        image.save(data, **KINDS[kind])
        times.append(time.perf_counter() - started)
    return data.getvalue(), statistics.median(times)


def compare(name: str, folder: Path) -> None:
    sample, (x0, y0, x1, y1) = CASES[name]
    document = open_document((SAMPLES / sample / "document.pdf").read_bytes())
    drawn = document.render(1).image
    print(f"{name}: page 1 of {sample}, drawn at {drawn.width} x {drawn.height}")
    looked: list[Image.Image] = []
    for kind in KINDS:
        data, wrote = _written(drawn, kind)
        started = time.perf_counter()
        back = Image.open(io.BytesIO(data)).convert("RGB")
        read = time.perf_counter() - started
        difference = ImageChops.difference(drawn, back).convert("L")
        error = ImageStat.Stat(difference).rms[0]
        noise = "none" if error == 0 else f"{20 * math.log10(255 / error):.1f} dB PSNR"
        print(
            f"  {kind}: {len(data) / 1000:,.0f} kB, written in {wrote * 1000:.0f} ms, "
            f"read in {read * 1000:.0f} ms, difference {noise}, "
            f"most {difference.getextrema()[1]} of 255"
        )
        box = (x0 * back.width, y0 * back.height, x1 * back.width, y1 * back.height)
        part = back.crop((int(box[0]), int(box[1]), int(box[2]), int(box[3])))
        looked.append(
            part.resize((part.width * 2, part.height * 2), Image.Resampling.BICUBIC)
        )
    jpeg, png = looked
    sheet = Image.new("RGB", (png.width, png.height * 2 + 8), (255, 0, 0))
    sheet.paste(png, (0, 0))
    sheet.paste(jpeg, (0, png.height + 8))
    sheet.save(folder / f"{name}.png")


def main() -> None:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    parser.add_argument("folder", type=Path, help="where the parts at 200 %% go")
    folder: Path = parser.parse_args().folder
    folder.mkdir(parents=True, exist_ok=True)
    for name in CASES:
        compare(name, folder)


if __name__ == "__main__":
    main()
