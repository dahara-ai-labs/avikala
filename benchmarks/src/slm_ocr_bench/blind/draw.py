"""Draw the comparison's pages of olmOCR-bench, by seed, from the committed
manifest, so that the lists can be checked without the dataset."""

import random
from collections.abc import Collection, Mapping, Sequence
from pathlib import Path

from slm_ocr_bench.datasets import Manifest

# Where the manifest keeps the pages; a list names a page from here.
PDFS = "bench_data/pdfs/"
FIRST_SEED = 20261227
NEW_SEED = 20261228


def pages_by_category(manifest: Manifest) -> dict[str, list[str]]:
    """Each category's one-page PDFs, in order of their names."""
    pages: dict[str, list[str]] = {}
    for path in sorted(file.path for file in manifest.files):
        if path.startswith(PDFS) and path.endswith(".pdf"):
            page = path.removeprefix(PDFS)
            pages.setdefault(page.split("/")[0], []).append(page)
    return dict(sorted(pages.items()))


def allocate(count: int, sizes: Mapping[str, int]) -> dict[str, int]:
    """``count`` shared in proportion to ``sizes``: the whole part of each share,
    then one more to the largest remainders, by name where they are equal."""
    total = sum(sizes.values())
    quotas = {name: count * size / total for name, size in sizes.items()}
    shares = {name: int(quota) for name, quota in quotas.items()}
    by_remainder = sorted(shares, key=lambda n: (-(quotas[n] - shares[n]), n))
    for name in by_remainder[: count - sum(shares.values())]:
        shares[name] += 1
    return shares


def draw_first(
    pages: Mapping[str, Sequence[str]], *, seed: int = FIRST_SEED
) -> tuple[list[str], list[str]]:
    """200 pages in proportion to the categories: 50 to build on, 150 to test on."""
    drawn = allocate(200, {name: len(held) for name, held in pages.items()})
    build_share = allocate(50, drawn)
    rng = random.Random(seed)  # noqa: S311 - a repeatable draw
    build: list[str] = []
    test: list[str] = []
    for name, held in pages.items():
        picked = rng.sample(held, drawn[name])
        build += picked[: build_share[name]]
        test += picked[build_share[name] :]
    return sorted(build), sorted(test)


def draw_unused(
    pages: Mapping[str, Sequence[str]],
    used: Collection[str],
    count: int = 25,
    *,
    seed: int = NEW_SEED,
) -> list[str]:
    """``count`` pages in proportion to the categories, none of them ``used``."""
    shares = allocate(count, {name: len(held) for name, held in pages.items()})
    rng = random.Random(seed)  # noqa: S311 - a repeatable draw
    drawn: list[str] = []
    for name, held in pages.items():
        drawn += rng.sample([p for p in held if p not in used], shares[name])
    return sorted(drawn)


def draw_lists(pages: Mapping[str, Sequence[str]]) -> dict[str, list[str]]:
    """The committed page lists."""
    build, test = draw_first(pages)
    read = random.Random(FIRST_SEED + 1).sample(test, 25)  # noqa: S311
    return {
        "build50": build,
        "test150": test,
        "read25": sorted(read),
        "new25": draw_unused(pages, set(build) | set(test)),
    }


def read_list(path: Path) -> list[str]:
    """A page list: one page a line."""
    return [line for line in path.read_text("utf-8").splitlines() if line]
