"""Draw the comparison's pages of olmOCR-bench, by seed, from the committed
manifest, so that the lists can be checked without the dataset."""

import random
from collections.abc import Collection, Mapping, Sequence
from pathlib import Path

from avikala_bench.datasets import Manifest

# Where the manifest keeps the pages; a list names a page from here.
PDFS = "bench_data/pdfs/"
SET_ASIDE_SEED = 20261227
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


def set_aside(
    pages: Mapping[str, Sequence[str]], *, seed: int = SET_ASIDE_SEED
) -> set[str]:
    """200 pages in proportion to the categories, drawn beforehand and kept out
    of the comparison."""
    shares = allocate(200, {name: len(held) for name, held in pages.items()})
    rng = random.Random(seed)  # noqa: S311 - a repeatable draw
    return {p for name, held in pages.items() for p in rng.sample(held, shares[name])}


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
    return {"new25": draw_unused(pages, set_aside(pages))}


def read_list(path: Path) -> list[str]:
    """A page list: one page a line."""
    return [line for line in path.read_text("utf-8").splitlines() if line]
