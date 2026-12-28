"""A dataset downloaded under the project's old name is not downloaded again."""

from pathlib import Path

import pytest

from avikala_bench import datasets


def test_a_dataset_is_found_in_the_old_cache(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    old = tmp_path / ".cache" / "slm-ocr" / "benchmarks"
    old.mkdir(parents=True)

    revision = datasets.DATASETS["olmocrbench"].revision
    assert datasets.dataset_dir("olmocrbench") == old / "olmocrbench" / revision
