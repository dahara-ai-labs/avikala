"""What the app keeps on this computer (C315): in one folder of the user's, which
they alone can read, named by nothing but hashes, written whole or not at all."""

import errno
import hashlib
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


def test_a_folder_that_cannot_be_flushed_is_said_and_the_change_is_made(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    keep = Keep(tmp_path)
    keep.write(DOCUMENT, RESULT, "result.json", b"the first")
    real = os.open

    def fails(path: str | Path, flags: int, *args: int) -> int:
        if Path(path).is_dir():
            raise OSError(errno.EIO, os.strerror(errno.EIO))
        return real(path, flags, *args)

    with monkeypatch.context() as broken:
        broken.setattr("slm_ocr_app.keep.os.open", fails)
        said = keep.write(DOCUMENT, RESULT, "result.json", b"the second")

    assert said is not None
    assert "could not be flushed to the disk" in said
    assert keep.read(DOCUMENT, RESULT, "result.json", 100) == b"the second"


def test_what_cannot_be_listed_is_tidied_unless_an_app_is_taking_it_in(
    tmp_path: Path,
) -> None:
    keep = Keep(tmp_path)
    others = [f"sha256:{letter * 64}" for letter in "cde"]
    left, corrected, being_taken = others
    for one in others:
        keep.write_file(one, "document", b"%PDF-")
    keep.write(corrected, RESULT, "corrections.json", b"{}")
    claim = keep.claim(being_taken)
    assert claim is not None

    keep.tidy()
    claim.release()

    assert not (tmp_path / left.removeprefix("sha256:")).exists()
    assert not keep.file(corrected, "document").exists()
    assert keep.read(corrected, RESULT, "corrections.json", 10) == b"{}"
    assert keep.file(being_taken, "document").is_file()


# --- The documents themselves, as task 14.5 keeps them ---


def _modes(folder: Path) -> dict[str, int]:
    return {
        path.relative_to(folder).as_posix(): stat.S_IMODE(path.stat().st_mode)
        for path in folder.rglob("*")
    }


def _taken(keep: Keep, content: bytes) -> str:
    with keep.incoming() as incoming:
        for start in range(0, len(content), 3):
            incoming.write(content[start : start + 3])
        assert incoming.size == len(content)
        document = incoming.sha256
        incoming.keep_as("document")
    return document


def test_a_document_is_taken_in_under_the_hash_of_its_content(
    tmp_path: Path,
) -> None:
    keep = Keep(tmp_path / "app")

    before = os.umask(0o000)
    try:
        document = _taken(keep, b"%PDF-1.7 and more")
    finally:
        os.umask(before)

    assert document == f"sha256:{hashlib.sha256(b'%PDF-1.7 and more').hexdigest()}"
    assert keep.file(document, "document").read_bytes() == b"%PDF-1.7 and more"
    hashed = document.removeprefix("sha256:")
    assert _modes(tmp_path / "app") == {
        ".incoming": 0o700,
        hashed: 0o700,
        f"{hashed}/document": 0o600,
    }


def test_what_is_not_kept_of_a_document_that_came_in_is_gone(tmp_path: Path) -> None:
    keep = Keep(tmp_path)

    def cut_off() -> None:
        with keep.incoming() as incoming:
            incoming.write(b"half of a docu")
            raise ConnectionResetError

    with pytest.raises(ConnectionResetError):
        cut_off()

    assert [path.name for path in tmp_path.rglob("*")] == [".incoming"]


def test_what_a_stopped_app_left_half_taken_in_is_cleared_away(
    tmp_path: Path,
) -> None:
    keep = Keep(tmp_path)
    left = tmp_path / ".incoming" / "left-behind"
    deleted = tmp_path / ".deleted-1234" / "document"
    for path in (left, deleted):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"of an app that was killed")

    with keep.incoming() as arriving:
        arriving.write(b"of an app that runs")
        keep.tidy()

        assert [path.read_bytes() for path in (tmp_path / ".incoming").iterdir()] == [
            b"of an app that runs"
        ]
    assert not deleted.parent.exists()


def test_a_journal_keeps_each_line_as_it_is_added(tmp_path: Path) -> None:
    keep = Keep(tmp_path)
    document = _taken(keep, b"one")

    journal = keep.journal(document, "journal-1.jsonl")
    journal.add(b'{"page": 1}')
    journal.add(b'{"page": 2}')

    # Read while it is still open, as after the app was killed.
    assert keep.lines(document, "journal-1.jsonl") == [b'{"page": 1}', b'{"page": 2}']
    journal.to_disk()
    journal.close()
    assert stat.S_IMODE(keep.file(document, "journal-1.jsonl").stat().st_mode) == 0o600


def test_a_line_that_was_cut_off_is_not_read(tmp_path: Path) -> None:
    keep = Keep(tmp_path)
    document = _taken(keep, b"one")
    keep.file(document, "journal-1.jsonl").write_bytes(b'{"page": 1}\n{"pag')

    assert keep.lines(document, "journal-1.jsonl") == [b'{"page": 1}']
    assert keep.lines(document, "journal-2.jsonl") == []


def test_only_one_holds_a_document_at_a_time(tmp_path: Path) -> None:
    keep, another = Keep(tmp_path), Keep(tmp_path)
    document = _taken(keep, b"one")

    claim = keep.claim(document)
    assert claim is not None
    assert another.claim(document) is None
    claim.release()
    second = another.claim(document)
    assert second is not None
    second.release()


def test_the_documents_listed_are_those_that_are_described(tmp_path: Path) -> None:
    keep = Keep(tmp_path / "app")
    assert keep.documents() == []
    described, other = _taken(keep, b"one"), _taken(keep, b"two")
    keep.write_file(described, "about.json", b"{}")
    keep.write(other, RESULT, "corrections.json", b"{}")
    (tmp_path / "app" / "a folder of the user's").mkdir()
    (tmp_path / "app" / ("c" * 64)).symlink_to(tmp_path)

    assert keep.documents() == [described]
    assert sorted(keep.hashes()) == sorted([described, other])


def test_removing_a_document_leaves_nothing_of_it_and_all_else(
    tmp_path: Path,
) -> None:
    folder = tmp_path / "app"
    keep = Keep(folder)
    gone, stays = _taken(keep, b"one"), _taken(keep, b"two")
    keep.write_file(gone, "about.json", b"{}")
    keep.write(gone, RESULT, "corrections.json", b"{}")
    (folder / "a file of the user's").write_text("theirs")

    keep.remove(gone)
    keep.remove(gone)  # What is not there is removed.

    assert {path.name for path in folder.iterdir()} == {
        ".incoming",
        "a file of the user's",
        stays.removeprefix("sha256:"),
    }


def test_a_document_that_cannot_be_taken_in_is_said(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    keep = Keep(tmp_path)

    def full(*args: object) -> None:
        raise OSError(errno.ENOSPC, os.strerror(errno.ENOSPC))

    with monkeypatch.context() as broken:
        broken.setattr("slm_ocr_app.keep.os.write", full)
        with pytest.raises(NotKeptError, match="no room left"), keep.incoming() as one:
            one.write(b"content")

    assert [path.name for path in tmp_path.rglob("*")] == [".incoming"]
