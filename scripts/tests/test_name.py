"""The product is Avikala (ADR 0014): its old name is left only where it is kept
on purpose. A file that keeps it is listed with the number of its places, so that
one more, as a change made before the rename would bring, is found."""

import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]

# Every way the old name was written: with or without a separator, in a class of
# a regular expression, and as the head of a macro's name.
_OLD = re.compile(
    r"(?i:slm[-_. ]?(?:ocr|kube|test_))|slm\[|(?<![A-Za-z])slm(?=[A-Z][a-z])"
)

# History as it was written: the decision records made under the old name, the
# analysis of the reference, the plans of the milestones closed by the rename,
# and what was measured.
_HISTORY = re.compile(
    r"^docs/adr/(?:000[1-9]|001[0-3])-|^plans/00-"
    r"|^plans/milestone-(?:01|02|03|04|07|08|09)-"
    r"|^results/cold-start/slm-ocr-|^results/smoke/"
)

# A link to an engine's measured records, which lie in a folder of the old name.
_RECORD = re.compile(r"cold-start/slm-ocr-(?:vllm|sglang)-[\w.*-]+")

# The files that keep the old name, each with the number of its places.
_KEPT: dict[str, int] = {
    # Seeds: another text draws other pages and pictures.
    "benchmarks/src/avikala_bench/failures/drawing.py": 1,
    "core/scripts/make_documents.py": 1,
    # How to take an installation under the old name off a cluster.
    "docs/kubernetes.md": 7,
    # Downloads made under the old name are still used.
    "core/src/avikala/pipeline/models.py": 1,
    "core/tests/test_cache_folder.py": 1,
    "benchmarks/tests/test_dataset_cache_folder.py": 1,
    "docs/pipeline.md": 1,
    # Old settings are named as ignored.
    "core/src/avikala/old_settings.py": 1,
    "core/tests/test_old_settings.py": 8,
    "clients/mcp/src/avikala_mcp/old_settings.py": 1,
    "clients/mcp/tests/test_mcp_old_settings.py": 5,
    "services/worker/tests/test_worker_old_settings.py": 3,
    "services/api/src/old_settings.rs": 6,
    "services/api/tests/old_settings.rs": 2,
    "targets/modal/tests/test_modal_old_settings.py": 7,
    # The budget guard's ledger, moved by hand.
    "docs/modal.md": 1,
    # The notes that say which name earlier records mean.
    "docs/adr/0014-the-product-is-named-avikala.md": 2,
    "plans/01-decisions.md": 1,
    "GLOSSARY.md": 1,
}


def old_names(text: str) -> list[str]:
    return _OLD.findall(_RECORD.sub("", text))


@pytest.mark.parametrize(
    "line",
    [
        "uv tool install slm-ocr",
        "import slm_ocr",
        "SLM_OCR_MODEL=m",
        "X-SLM-OCR-Client",
        "slmocr_AbC",
        "SLM_TEST_LOCAL=1",
        "python -m slm_kube",
        "Slm Ocr",
        r"slm[-_]ocr",
        r"\slmNoSideset",
    ],
)
def test_the_old_name_is_seen_in_each_of_its_forms(line: str) -> None:
    assert old_names(line)


@pytest.mark.parametrize(
    "line",
    [
        "avikala parse my.pdf",
        "a small language model (SLM) reads it",
        "the Production-Grade SLM-Powered OCR Course",
        "[one](../results/cold-start/slm-ocr-vllm-glm-ocr/2026-12-27-1229d145.json)",
    ],
)
def test_other_words_are_not_taken_for_it(line: str) -> None:
    assert not old_names(line)


def test_no_tracked_file_or_path_holds_the_old_name() -> None:
    tracked = subprocess.run(
        ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"],  # noqa: S607
        cwd=ROOT,
        check=True,
        capture_output=True,
        encoding="utf-8",
    ).stdout.split("\0")
    paths: list[str] = []
    found: dict[str, int] = {}
    for name in tracked:
        path = ROOT / name
        if not name or path == Path(__file__).resolve() or _HISTORY.search(name):
            continue
        if old_names(name):
            paths.append(name)
        if path.is_symlink() or not path.is_file():
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:  # A picture or another file that is not text.
            continue
        if count := len(old_names(text)):
            found[name] = count

    assert paths == []
    assert found == _KEPT
