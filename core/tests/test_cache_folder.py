"""The cache in the home directory, and the folders of it that were made under
the project's old name, which are used where the new ones are not there."""

import sys
from pathlib import Path

import pytest

from avikala.local import engine
from avikala.pipeline import models


@pytest.fixture
def home(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    monkeypatch.delenv("AVIKALA_MODELS_DIR", raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    return tmp_path


def _old(home: Path, name: str) -> Path:
    return home / ".cache" / "slm-ocr" / name


def _new(home: Path, name: str) -> Path:
    return home / ".cache" / "avikala" / name


def test_the_new_folder_is_used_where_neither_is_there(home: Path) -> None:
    assert models.cache_folder("models") == _new(home, "models")


def test_the_old_folder_is_used_while_only_it_is_there(home: Path) -> None:
    _old(home, "models").mkdir(parents=True)

    assert models.cache_folder("models") == _old(home, "models")
    assert not (home / ".cache" / "avikala").exists()


def test_the_new_folder_is_used_where_only_it_is_there(home: Path) -> None:
    _new(home, "models").mkdir(parents=True)

    assert models.cache_folder("models") == _new(home, "models")


def test_the_new_folder_is_used_where_both_are_there(home: Path) -> None:
    _old(home, "models").mkdir(parents=True)
    _new(home, "models").mkdir(parents=True)

    assert models.cache_folder("models") == _new(home, "models")


def test_each_folder_is_chosen_by_itself(home: Path) -> None:
    """A new folder for one kind does not hide what was downloaded of another."""
    _old(home, "models").mkdir(parents=True)
    _new(home, "tools").mkdir(parents=True)

    assert models.models_dir() == _old(home, "models")
    assert engine.cache_dir() == _new(home, "mac-engine")


def test_the_local_engine_is_found_in_the_old_folder(home: Path) -> None:
    _old(home, "mac-engine").mkdir(parents=True)

    assert engine.cache_dir() == _old(home, "mac-engine")


def test_a_named_models_directory_wins_over_the_old_folder(
    home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _old(home, "models").mkdir(parents=True)
    monkeypatch.setenv("AVIKALA_MODELS_DIR", str(home / "named"))

    assert models.models_dir() == home / "named"
    assert models.models_dir(home / "configured") == home / "configured"


@pytest.mark.skipif(sys.platform == "win32", reason="no such permission bits")
def test_the_old_folder_is_ours_to_close_as_the_new_one_is(home: Path) -> None:
    root = _old(home, "models")
    root.mkdir(parents=True)
    root.chmod(0o775)

    (found,) = models.unsafe_folders(root, root=root)

    assert found.closable
