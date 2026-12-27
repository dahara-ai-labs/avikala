"""Score (region picture, candidate text) pairs with MiniCPM-OCR Jev on a local
``llama-server``: how likely the text is what the picture shows.

It runs only inside this environment. It imports nothing of the repository, and
the repository imports nothing of it.

    driver.py fetch --dir FILES
    driver.py check --dir FILES --engine-url URL
    driver.py score --dir FILES --engine-url URL --run RUN

``fetch`` downloads the makers' render module and their three example cases, at a
pinned commit of OpenBMB/MiniCPM-OCR (Apache-2.0), and KaTeX, each checked by
SHA-256. ``check`` scores their cases and fails if a score is off theirs.
``score`` scores ``RUN/regions.json`` into ``RUN/scores.json``. The request and
the padding of very long pictures are adapted from their llama.cpp backend (see
``NOTICE``).
"""

import argparse
import asyncio
import base64
import hashlib
import html
import importlib
import io
import json
import os
import sys
import tarfile
import time
import urllib.request
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from PIL import Image

# The upstream files and KaTeX, by URL and SHA-256.
_PINS = json.loads(Path(__file__).with_name("pins.json").read_text("utf-8"))
_UPSTREAM: str = _PINS["upstream"]["url"]
_FILES: dict[str, str] = _PINS["upstream"]["files"]
_KATEX: str = _PINS["katex"]["url"]
_KATEX_SHA256: str = _PINS["katex"]["sha256"]
_KATEX_PARTS = {
    "package/dist/katex.min.js": "katex.min.js",
    "package/dist/katex.min.css": "katex.min.css",
    "package/dist/contrib/auto-render.min.js": "auto-render.min.js",
}
_RENDERER = "renderer/render_module/render_label.py"
CASES = ("01_text_putnam", "02_formula_putnam", "03_table_gb_standard")
# How far a score of theirs may be from ours: the fonts are not the same.
TOLERANCE = 0.02
_MAX_ASPECT = 200


class PinError(Exception):
    """A download that is not the pinned file."""


def checked(content: bytes, sha256: str, what: str) -> bytes:
    found = hashlib.sha256(content).hexdigest()
    if found != sha256:
        raise PinError(f"{what} has SHA-256 {found}, not {sha256}")
    return content


def _download(url: str, sha256: str) -> bytes:
    if not url.startswith("https://"):
        raise PinError(f"{url} is not HTTPS")
    with urllib.request.urlopen(url, timeout=120) as response:  # noqa: S310
        return checked(response.read(), sha256, url)


def fetch(folder: Path) -> None:
    for name, sha256 in _FILES.items():
        target = folder / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(_download(_UPSTREAM + name, sha256))
    held = io.BytesIO(_download(_KATEX, _KATEX_SHA256))
    katex = folder / "katex"
    with tarfile.open(fileobj=held) as archive:
        for member in archive.getmembers():
            if not member.isfile():
                continue
            if member.name in _KATEX_PARTS:
                target = katex / _KATEX_PARTS[member.name]
            elif member.name.startswith("package/dist/fonts/"):
                target = katex / "fonts" / Path(member.name).name
            else:
                continue
            stream = archive.extractfile(member)
            assert stream is not None  # noqa: S101 - a file has contents
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(stream.read())


def padded(raw: bytes) -> bytes:
    """``raw``, or a white canvas round it if its aspect is over 200:1."""
    image = Image.open(io.BytesIO(raw))
    width, height = image.size
    if max(width, height) / max(1, min(width, height)) <= _MAX_ASPECT:
        return raw
    if width >= height:
        size = (width, max(height, -(-width // _MAX_ASPECT)))
    else:
        size = (max(width, -(-height // _MAX_ASPECT)), height)
    canvas = Image.new("RGB", size, "white")
    at = ((size[0] - width) // 2, (size[1] - height) // 2)
    canvas.paste(image.convert("RGB"), at)
    return _png(canvas)


def _png(image: Any) -> bytes:
    held = io.BytesIO()
    image.convert("RGB").save(held, format="PNG")
    return held.getvalue()


def request_body(text: str, original: bytes, render: bytes) -> dict[str, Any]:
    urls = [
        "data:image/png;base64," + base64.b64encode(padded(raw)).decode("ascii")
        for raw in (original, render)
    ]
    question = {"type": "choice", "criteria": {"0": None, "1": None}}
    return {"state": text, "files": urls, "questions": {"consistency": question}}


def ask(engine_url: str, text: str, original: bytes, render: bytes) -> float:
    """The probability that ``text`` is what ``original`` shows."""
    if not engine_url.startswith("http://127.0.0.1:"):
        raise ValueError("the engine is on this machine: http://127.0.0.1:PORT")
    request = urllib.request.Request(  # noqa: S310 - loopback, checked above
        f"{engine_url}/v1/systemone",
        data=json.dumps(request_body(text, original, render)).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=180) as response:  # noqa: S310
        answer = json.load(response)["answers"]["consistency"]["probabilities"]
    no, yes = float(answer["0"]), float(answer["1"])
    if abs(no + yes - 1) > 1e-3:
        raise ValueError(f"the two probabilities are {no} and {yes}")
    return yes


class Renderer:
    """Draws a candidate text as the makers' render driver does, in a headless
    Chromium that is let fetch nothing."""

    def __init__(self, files: Path) -> None:
        os.environ["KATEX_ASSET_DIR"] = str((files / "katex").resolve())
        module = files / _RENDERER
        checked(module.read_bytes(), _FILES[_RENDERER], str(module))
        sys.path.insert(0, str(module.parent.resolve()))
        self._labels: Any = importlib.import_module("render_label")

    async def __aenter__(self) -> "Renderer":
        api: Any = importlib.import_module("playwright.async_api")
        self._playwright = await api.async_playwright().start()
        self._browser = await self._playwright.chromium.launch(headless=True)
        self._contexts: dict[bool, Any] = {}
        for formula in (False, True):
            context = await self._browser.new_context(
                viewport={"width": 1600, "height": 1200},
                device_scale_factor=self._labels.device_scale_factor_for(formula),
            )
            await context.route("**/*", _no_network)
            self._contexts[formula] = context
        return self

    async def __aexit__(self, *error: object) -> None:
        await self._browser.close()
        await self._playwright.stop()

    async def render(self, text: str, width: int, category: str) -> tuple[Any, int]:
        """The picture, or None, and the number of KaTeX errors."""
        formula = category == "formula"
        context = self._contexts[formula]
        source = self._labels.prepare_formula_candidate(text) if formula else text
        drawn = self._labels.render_to_pil(
            context,
            source,
            target_width=width,
            formula_mode=formula,
            collect_errors=True,
        )
        image, errors = await asyncio.wait_for(drawn, 60)
        if image is None and text.strip() and not errors:
            literal = f'<div style="white-space: pre-wrap;">{html.escape(text)}</div>'
            drawn = self._labels.render_to_pil(context, literal, target_width=width)
            image, errors = await asyncio.wait_for(drawn, 60)
        return image, len(errors or [])


async def _no_network(route: Any) -> None:
    if route.request.url.startswith("http"):
        await route.abort()
    else:
        await route.continue_()


async def check(files: Path, engine_url: str) -> bool:
    """Whether the scores of their cases, with their render and with ours, are
    within the tolerance of theirs."""
    passed = True
    async with Renderer(files) as renderer:
        for name in CASES:
            folder = files / "examples" / name
            case = json.loads((folder / "case.json").read_text("utf-8"))
            role = case["reference_render_of"]
            text = next(c["text"] for c in case["candidates"] if c["role"] == role)
            block = (folder / case["block_image"]).read_bytes()
            theirs = (folder / case["reference_render"]).read_bytes()
            width = Image.open(io.BytesIO(block)).width
            mine, _ = await renderer.render(text, width, case["category"])
            expected = float(case["observed_prob_yes"][role])
            got = ask(engine_url, text, block, theirs)
            drawn = ask(engine_url, text, block, _png(mine))
            print(f"{name}: theirs {expected:.5f}, {got:.5f} here, {drawn:.5f} drawn")
            passed &= max(abs(got - expected), abs(drawn - expected)) <= TOLERANCE
    return passed


async def score(files: Path, engine_url: str, run: Path) -> None:
    """Score every region not yet in ``run/scores.json``. A region that cannot be
    drawn or scored is recorded with the reason, never left out unsaid."""
    regions: list[dict[str, Any]] = json.loads(
        (run / "regions.json").read_text("utf-8")
    )
    out = run / "scores.json"
    held: list[dict[str, Any]] = []
    if out.exists():
        held = json.loads(out.read_text("utf-8"))
    done: dict[str, dict[str, Any]] = {entry["key"]: entry for entry in held}
    async with Renderer(files) as renderer:
        for n, region in enumerate(regions, 1):
            if region["key"] in done or "crop" not in region:
                continue
            entry: dict[str, Any] = {"key": region["key"]}
            started = time.perf_counter()
            try:
                block = Path(region["crop"]).read_bytes()
                width = Image.open(io.BytesIO(block)).width
                image, errors = await renderer.render(
                    region["text"], width, region["category"]
                )
                if image is None:
                    entry["not_scored"] = "render failed"
                else:
                    entry["render_seconds"] = round(time.perf_counter() - started, 3)
                    entry["katex_errors"] = errors
                    asked = time.perf_counter()
                    entry["score"] = ask(engine_url, region["text"], block, _png(image))
                    entry["score_seconds"] = round(time.perf_counter() - asked, 3)
            except Exception as error:  # recorded, never dropped unsaid
                entry["not_scored"] = f"{type(error).__name__}: {str(error)[:160]}"
            done[region["key"]] = entry
            if n % 50 == 0 or n == len(regions):
                out.write_text(json.dumps(list(done.values())), "utf-8")
                print(n, len(regions), flush=True)
    out.write_text(json.dumps(list(done.values())), "utf-8")


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="driver.py")
    parser.add_argument("step", choices=("fetch", "check", "score"))
    parser.add_argument("--dir", type=Path, required=True)
    parser.add_argument("--engine-url")
    parser.add_argument("--run", type=Path)
    arguments = parser.parse_args(argv)
    if arguments.step == "fetch":
        fetch(arguments.dir)
    elif arguments.step == "check":
        if not asyncio.run(check(arguments.dir, arguments.engine_url)):
            sys.exit("a score is further than the tolerance from the makers'")
    else:
        asyncio.run(score(arguments.dir, arguments.engine_url, arguments.run))


if __name__ == "__main__":
    main()
