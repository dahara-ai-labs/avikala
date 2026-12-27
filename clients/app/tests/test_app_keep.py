"""What the app keeps on this computer (C315): in one folder of the user's, which
they alone can read, named by nothing but hashes, written whole or not at all."""

import errno
import os
import stat
from pathlib import Path

import pytest

from slm_ocr_app.keep import Keep, NotKeptError, folder_of

pytest.importorskip("fcntl", reason="what is kept is locked by POSIX means")

DOCUMENT = f"sha256:{'a' * 64}"
RESULT = f"sha256:{'b' * 64}"


@pytest.mark.parametrize(
    ("environment", "folder"),
    [
        ({}, Path.home() / ".local/share/slm-ocr/app"),
        ({"SLM_OCR_APP_DIR": ""}, Path.home() / ".local/share/slm-ocr/app"),
        ({"SLM_OCR_APP_DIR": "/elsewhere/kept"}, Path("/elsewhere/kept").resolve()),
    ],
    ids=["not set", "empty", "set"],
)
def test_where_the_app_keeps(environment: dict[str, str], folder: Path) -> None:
    assert folder_of(environment) == folder


def test_only_hashes_name_a_folder(tmp_path: Path) -> None:
    keep = Keep(tmp_path)

    with pytest.raises(ValueError, match="hashes"):
        keep.path("../..", RESULT, "corrections.json")
    with pytest.raises(ValueError, match="hashes"):
        keep.path(DOCUMENT, "sha256:..", "corrections.json")
    assert keep.path(DOCUMENT, RESULT, "corrections.json") == (
        tmp_path / ("a" * 64) / ("b" * 64) / "corrections.json"
    )


def test_what_is_written_can_be_read_by_its_user_alone(tmp_path: Path) -> None:
    folder = tmp_path / "data" / "app"
    before = os.umask(0o000)
    try:
        keep = Keep(folder)
        with keep.locked(DOCUMENT, RESULT):
            keep.write(DOCUMENT, RESULT, "result.json", b"{}")
    finally:
        os.umask(before)

    made = [folder, *folder.rglob("*")]
    assert len(made) == 5  # The folder, the document's, the result's and two files.
    for path in made:
        expected = 0o700 if path.is_dir() else 0o600
        assert stat.S_IMODE(path.stat().st_mode) == expected, path


def test_what_is_read_back_is_what_was_written(tmp_path: Path) -> None:
    keep = Keep(tmp_path)
    assert keep.read(DOCUMENT, RESULT, "result.json", 10) is None

    keep.write(DOCUMENT, RESULT, "result.json", b"0123456789abc")

    assert keep.read(DOCUMENT, RESULT, "result.json", 100) == b"0123456789abc"
    # At most one byte more than asked for, so that a caller can tell.
    assert keep.read(DOCUMENT, RESULT, "result.json", 4) == b"01234"


@pytest.mark.parametrize(
    ("number", "said"),
    [
        (errno.ENOSPC, "there is no room left on the disk that holds"),
        (errno.EDQUOT, "there is no room left on the disk that holds"),
        (errno.EACCES, "cannot be written."),
        (errno.EIO, "cannot be written: Input/output error."),
    ],
    ids=["full", "over the quota", "not allowed", "another fault"],
)
def test_a_write_that_fails_is_said_and_loses_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, number: int, said: str
) -> None:
    keep = Keep(tmp_path)
    keep.write(DOCUMENT, RESULT, "result.json", b"the first")

    def fails(*args: object) -> None:
        raise OSError(number, os.strerror(number))

    with monkeypatch.context() as broken:
        broken.setattr("slm_ocr_app.keep.fcntl", None)
        broken.setattr("slm_ocr_app.keep.os.fsync", fails)
        with pytest.raises(NotKeptError) as raised:
            keep.write(DOCUMENT, RESULT, "result.json", b"the second")

    assert said in str(raised.value)
    assert str(tmp_path) in str(raised.value)
    assert keep.read(DOCUMENT, RESULT, "result.json", 100) == b"the first"
    kept = keep.path(DOCUMENT, RESULT, "result.json").parent
    assert [path.name for path in kept.iterdir()] == ["result.json"]
