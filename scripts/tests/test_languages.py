"""The languages that the default recogniser cannot be used for yet are listed in
several places, one of them the package's page on the index, which cannot be
changed for a version once it is uploaded. Every list names the same ones."""

import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

LANGUAGES = {"Gujarati", "Punjabi", "Kannada", "Odia", "Santali", "Manipuri"}


def test_every_list_names_the_same_languages() -> None:
    tracked = subprocess.run(
        ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard", "*.md"],  # noqa: S607
        cwd=ROOT,
        check=True,
        capture_output=True,
        encoding="utf-8",
    ).stdout.split("\0")
    lists: dict[str, set[str]] = {}
    for name in filter(None, tracked):
        lines = (ROOT / name).read_text(encoding="utf-8").splitlines()
        for number, line in enumerate(lines, start=1):
            named = {word for word in re.findall(r"\w+", line) if word in LANGUAGES}
            if len(named) > 1:  # A list, and not a word about one of them.
                lists[f"{name}:{number}"] = named

    # The README, the package's page and the pipeline's.
    assert {place.partition(":")[0] for place in lists} >= {
        "README.md",
        "core/README.md",
        "docs/pipeline.md",
    }
    assert lists == dict.fromkeys(lists, LANGUAGES)
