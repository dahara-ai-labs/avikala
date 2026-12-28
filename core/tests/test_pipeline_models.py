"""Fetching and checking the layout model's weights, without the weights."""

import hashlib
import os
import shlex
import stat
import sys
from collections.abc import Callable, Iterator
from pathlib import Path

import httpx
import pytest

from avikala.pipeline import models

POSIX = pytest.mark.skipif(sys.platform == "win32", reason="POSIX permissions")


@pytest.fixture(autouse=True)
def usual_umask() -> Iterator[None]:
    """The umask of most accounts, whatever that of the machine running this."""
    before = os.umask(0o022)
    yield
    os.umask(before)


@pytest.fixture
def no_waiting(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    """The pauses a download would have made, in seconds."""
    pauses: list[float] = []
    monkeypatch.setattr("time.sleep", pauses.append)
    return pauses


def _served(content: bytes) -> Callable[[httpx.Request], httpx.Response]:
    def answer(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=content)

    return answer


def _file(content: bytes, name: str = "weights.bin") -> models.ModelFile:
    return models.ModelFile(name, hashlib.sha256(content).hexdigest())


def _everything_under(directory: Path) -> list[Path]:
    return [path for path in directory.rglob("*") if path.is_file()]


def test_the_default_models_directory_is_in_the_home_directory(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.delenv("AVIKALA_MODELS_DIR", raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))

    assert models.models_dir() == Path.home() / ".cache" / "avikala" / "models"


def test_the_environment_names_the_models_directory(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("AVIKALA_MODELS_DIR", str(tmp_path))

    assert models.models_dir() == tmp_path


def test_a_configured_models_directory_wins_over_the_environment(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("AVIKALA_MODELS_DIR", str(tmp_path / "environment"))

    assert models.models_dir(tmp_path / "configured") == tmp_path / "configured"


def test_fetching_asks_for_each_file_at_the_pinned_revision(tmp_path: Path) -> None:
    asked: list[str] = []

    def answer(request: httpx.Request) -> httpx.Response:
        asked.append(str(request.url))
        return httpx.Response(200, content=b"x")

    models.fetch_layout_model(
        tmp_path,
        files=[_file(b"x", "inference.onnx"), _file(b"x", "inference.yml")],
        transport=httpx.MockTransport(answer),
    )

    base = (
        "https://huggingface.co/PaddlePaddle/PP-DocLayoutV3_onnx/resolve/"
        "46bbdf188bb0a772c08aed74882ce7e51a8f1ea6"
    )
    assert asked == [f"{base}/inference.onnx", f"{base}/inference.yml"]


def test_the_checksums_are_those_of_the_pinned_revision() -> None:
    # As Hugging Face lists the files at that revision.
    assert [(file.name, file.sha256) for file in models.LAYOUT_FILES] == [
        (
            "inference.onnx",
            "45bf71750b00739a41fc209f132eb104a4d6b5bb29483c9078164d8b87cf28ba",
        ),
        (
            "inference.yml",
            "506fcfac13b3b546ae40d7886b44126420f392adb694e3f8bb6a6286a1f90fdc",
        ),
    ]


def test_a_file_that_matches_its_checksum_is_written(tmp_path: Path) -> None:
    content = b"the weights"

    directory = models.fetch_layout_model(
        tmp_path,
        files=[_file(content)],
        transport=httpx.MockTransport(_served(content)),
    )

    assert directory == models.layout_model_dir(tmp_path)
    assert (directory / "weights.bin").read_bytes() == content
    assert _everything_under(tmp_path) == [directory / "weights.bin"]


def test_a_redirect_to_the_content_is_followed(tmp_path: Path) -> None:
    def answer(request: httpx.Request) -> httpx.Response:
        if request.url.host == "huggingface.co":
            return httpx.Response(302, headers={"Location": "https://cdn.example/w"})
        return httpx.Response(200, content=b"the weights")

    directory = models.fetch_layout_model(
        tmp_path,
        files=[_file(b"the weights")],
        transport=httpx.MockTransport(answer),
    )

    assert (directory / "weights.bin").read_bytes() == b"the weights"


def test_a_file_that_does_not_match_is_refused_and_leaves_nothing(
    tmp_path: Path,
) -> None:
    with pytest.raises(models.ChecksumError, match=r"weights\.bin"):
        models.fetch_layout_model(
            tmp_path,
            files=[_file(b"the weights")],
            transport=httpx.MockTransport(_served(b"something else")),
        )

    assert _everything_under(tmp_path) == []


@pytest.mark.parametrize(
    "failure",
    [httpx.ConnectError("refused"), httpx.ReadTimeout("slow")],
    ids=["no connection", "stalled"],
)
def test_a_download_that_fails_leaves_nothing(
    tmp_path: Path, failure: httpx.HTTPError
) -> None:
    def answer(request: httpx.Request) -> httpx.Response:
        raise failure

    with pytest.raises(models.DownloadError, match=r"weights\.bin"):
        models.fetch_layout_model(
            tmp_path,
            files=[_file(b"the weights")],
            transport=httpx.MockTransport(answer),
        )

    assert _everything_under(tmp_path) == []


def test_a_status_other_than_success_is_a_failed_download(tmp_path: Path) -> None:
    with pytest.raises(models.DownloadError, match="404"):
        models.fetch_layout_model(
            tmp_path,
            files=[_file(b"the weights")],
            transport=httpx.MockTransport(lambda request: httpx.Response(404)),
        )

    assert _everything_under(tmp_path) == []


def test_a_file_already_there_and_right_is_not_fetched_again(tmp_path: Path) -> None:
    content = b"the weights"
    directory = models.layout_model_dir(tmp_path)
    directory.mkdir(parents=True)
    (directory / "weights.bin").write_bytes(content)

    def answer(request: httpx.Request) -> httpx.Response:
        raise AssertionError("nothing should be asked for")

    models.fetch_layout_model(
        tmp_path, files=[_file(content)], transport=httpx.MockTransport(answer)
    )

    assert (directory / "weights.bin").read_bytes() == content


def test_a_file_already_there_but_altered_is_replaced(tmp_path: Path) -> None:
    directory = models.layout_model_dir(tmp_path)
    directory.mkdir(parents=True)
    (directory / "weights.bin").write_bytes(b"altered")

    models.fetch_layout_model(
        tmp_path,
        files=[_file(b"the weights")],
        transport=httpx.MockTransport(_served(b"the weights")),
    )

    assert (directory / "weights.bin").read_bytes() == b"the weights"


def test_missing_weights_are_an_error_that_names_the_fetch_command(
    tmp_path: Path,
) -> None:
    with pytest.raises(models.MissingWeightsError, match="avikala models fetch"):
        models.check_layout_model(tmp_path)


def test_altered_weights_are_an_error_that_names_the_fetch_command(
    tmp_path: Path,
) -> None:
    directory = models.layout_model_dir(tmp_path)
    directory.mkdir(parents=True)
    (directory / "weights.bin").write_bytes(b"altered")

    with pytest.raises(models.MissingWeightsError, match="avikala models fetch"):
        models.check_layout_model(tmp_path, files=[_file(b"the weights")])


def test_weights_that_match_pass_the_check(tmp_path: Path) -> None:
    directory = models.layout_model_dir(tmp_path)
    directory.mkdir(parents=True)
    (directory / "weights.bin").write_bytes(b"the weights")

    assert (
        models.check_layout_model(tmp_path, files=[_file(b"the weights")]) == directory
    )


def _partial(tmp_path: Path, held: bytes) -> Path:
    """What a stopped download of ``weights.bin`` left, holding ``held``."""
    directory = models.layout_model_dir(tmp_path)
    directory.mkdir(parents=True)
    path = directory / "weights.bin.partial"
    path.write_bytes(held)
    return path


class _Dropped(httpx.SyncByteStream):
    """A body that sends ``sent`` and then loses its connection."""

    def __init__(self, sent: bytes) -> None:
        self._sent = sent

    def __iter__(self) -> Iterator[bytes]:
        yield self._sent
        raise httpx.ReadError("the connection was lost")


def _fetch(tmp_path: Path, content: bytes, transport: httpx.BaseTransport) -> Path:
    return models.fetch_layout_model(
        tmp_path, files=[_file(content)], transport=transport
    )


def test_what_a_dropped_connection_had_sent_is_kept_for_the_next_time(
    tmp_path: Path,
) -> None:
    transport = httpx.MockTransport(
        lambda request: httpx.Response(200, stream=_Dropped(b"the wei"))
    )

    with pytest.raises(models.DownloadError, match=r"weights\.bin"):
        _fetch(tmp_path, b"the weights", transport)

    directory = models.layout_model_dir(tmp_path)
    assert _everything_under(tmp_path) == [directory / "weights.bin.partial"]
    assert (directory / "weights.bin.partial").read_bytes() == b"the wei"


def test_a_stopped_download_is_resumed_where_it_stopped(tmp_path: Path) -> None:
    _partial(tmp_path, b"the wei")
    asked: list[str | None] = []

    def answer(request: httpx.Request) -> httpx.Response:
        asked.append(request.headers.get("Range"))
        return httpx.Response(
            206, content=b"ghts", headers={"Content-Range": "bytes 7-10/11"}
        )

    directory = _fetch(tmp_path, b"the weights", httpx.MockTransport(answer))

    assert asked == ["bytes=7-"]
    assert (directory / "weights.bin").read_bytes() == b"the weights"
    assert _everything_under(tmp_path) == [directory / "weights.bin"]


@pytest.mark.parametrize(
    "answered",
    [
        httpx.Response(200, content=b"the weights"),
        # A part that does not begin where the file ends.
        httpx.Response(
            206, content=b"weights", headers={"Content-Range": "bytes 4-10/11"}
        ),
    ],
    ids=["the whole file", "another part"],
)
def test_a_server_that_does_not_resume_is_asked_for_the_whole_file(
    tmp_path: Path, answered: httpx.Response
) -> None:
    _partial(tmp_path, b"the wei")

    def answer(request: httpx.Request) -> httpx.Response:
        if "Range" in request.headers:
            return answered
        return httpx.Response(200, content=b"the weights")

    directory = _fetch(tmp_path, b"the weights", httpx.MockTransport(answer))

    assert (directory / "weights.bin").read_bytes() == b"the weights"


def test_a_part_as_long_as_the_file_or_longer_is_fetched_again(
    tmp_path: Path,
) -> None:
    _partial(tmp_path, b"something far too long")
    asked: list[str | None] = []

    def answer(request: httpx.Request) -> httpx.Response:
        asked.append(request.headers.get("Range"))
        if "Range" in request.headers:
            return httpx.Response(416)
        return httpx.Response(200, content=b"the weights")

    directory = _fetch(tmp_path, b"the weights", httpx.MockTransport(answer))

    assert asked[-1] is None
    assert (directory / "weights.bin").read_bytes() == b"the weights"


def test_a_resumed_file_that_does_not_match_is_removed(tmp_path: Path) -> None:
    _partial(tmp_path, b"not the")

    def answer(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            206, content=b"ghts", headers={"Content-Range": "bytes 7-10/11"}
        )

    with pytest.raises(models.ChecksumError, match=r"weights\.bin"):
        _fetch(tmp_path, b"the weights", httpx.MockTransport(answer))

    assert _everything_under(tmp_path) == []


@pytest.mark.skipif(sys.platform == "win32", reason="Windows has no `flock`")
def test_a_second_download_of_the_same_file_is_refused(tmp_path: Path) -> None:
    content = b"the weights"

    def answer(request: httpx.Request) -> httpx.Response:
        with pytest.raises(models.DownloadError, match="another process"):
            _fetch(tmp_path, content, httpx.MockTransport(_served(content)))
        return httpx.Response(200, content=content)

    directory = _fetch(tmp_path, content, httpx.MockTransport(answer))

    assert (directory / "weights.bin").read_bytes() == content


def test_the_layout_files_have_the_sizes_of_the_pinned_revision() -> None:
    assert [file.size for file in models.LAYOUT_FILES] == [130_502_049, 1_482]


def test_progress_is_told_as_bytes_arrive_and_counts_what_was_there(
    tmp_path: Path,
) -> None:
    path = tmp_path / "file"
    (tmp_path / "file.partial").write_bytes(b"the ")
    told: list[int] = []

    def answer(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            206, content=b"weights", headers={"Content-Range": "bytes 4-10/11"}
        )

    with httpx.Client(transport=httpx.MockTransport(answer)) as client:
        models.download(
            client,
            "https://example.test/file",
            path,
            sha256=hashlib.sha256(b"the weights").hexdigest(),
            size=11,
            progress=told.append,
        )

    assert told[-1] == 11
    assert path.read_bytes() == b"the weights"


def _planted(tmp_path: Path, how: str) -> tuple[Path, Path]:
    """A file of the user's, and ``weights.bin.partial`` made to reach it."""
    mine = tmp_path / "mine"
    mine.write_bytes(b"the user's own")
    mine.chmod(0o600)
    directory = models.layout_model_dir(tmp_path / "models")
    directory.mkdir(parents=True)
    partial = directory / "weights.bin.partial"
    if how == "symbolic":
        partial.symlink_to(mine)
    else:
        partial.hardlink_to(mine)
    return mine, directory


@POSIX
@pytest.mark.parametrize("how", ["symbolic", "hard"])
def test_a_link_planted_where_the_part_is_written_is_never_written_through(
    tmp_path: Path, how: str
) -> None:
    mine, directory = _planted(tmp_path, how)

    _fetch(
        tmp_path / "models",
        b"the weights",
        httpx.MockTransport(_served(b"the weights")),
    )

    assert mine.read_bytes() == b"the user's own"
    assert stat.S_IMODE(mine.stat().st_mode) == 0o600
    written = directory / "weights.bin"
    assert not written.is_symlink()
    assert written.stat().st_nlink == 1
    assert written.read_bytes() == b"the weights"


@POSIX
def test_a_part_that_others_could_write_is_not_resumed(tmp_path: Path) -> None:
    partial = _partial(tmp_path, b"theirs!")
    partial.chmod(0o666)
    asked: list[str | None] = []

    def answer(request: httpx.Request) -> httpx.Response:
        asked.append(request.headers.get("Range"))
        return httpx.Response(200, content=b"the weights")

    _fetch(tmp_path, b"the weights", httpx.MockTransport(answer))

    assert asked == [None]


def _nothing_asked(request: httpx.Request) -> httpx.Response:
    raise AssertionError("nothing should be asked for")


def _refused(root: Path, *changed: tuple[int, int]) -> str:
    """What is said when the layout model is fetched into ``root`` with the
    folders of ``changed``, each a depth from ``root`` and a mode, in the way."""
    directory = models.layout_model_dir(root)
    directory.mkdir(parents=True, exist_ok=True)
    folders = [root, directory.parent, directory]
    for depth, mode in changed:
        folders[depth].chmod(mode)

    with pytest.raises(models.UnsafeDirectoryError) as refused:
        _fetch(root, b"the weights", httpx.MockTransport(_nothing_asked))

    assert _everything_under(root) == []
    return str(refused.value)


def _chmod_advised(said: str) -> list[str]:
    """The folders that ``said`` tells the user to take write access from."""
    if "chmod" not in said:
        return []
    command = shlex.split(said.split("`")[1])
    assert command[:2] == ["chmod", "go-w"]
    return command[2:]


@POSIX
@pytest.mark.parametrize("which", [1, 2], ids=["model", "revision"])
@pytest.mark.parametrize("mode", [0o775, 0o770], ids=["group", "group-only"])
def test_a_folder_of_ours_below_a_named_one_is_to_be_closed(
    tmp_path: Path, which: int, mode: int
) -> None:
    root = tmp_path / "models"

    said = _refused(root, (which, mode))

    directory = models.layout_model_dir(root)
    assert _chmod_advised(said) == [str([root, directory.parent, directory][which])]
    assert "run the command again" in said


@POSIX
def test_every_folder_in_the_way_is_named_at_once(tmp_path: Path) -> None:
    # A path that a shell has to have quoted.
    root = tmp_path / "it's here"

    said = _refused(root, (1, 0o775), (2, 0o775))

    directory = models.layout_model_dir(root)
    assert _chmod_advised(said) == [str(directory.parent), str(directory)]


@POSIX
def test_the_default_folders_are_ours_to_close_the_top_one_too(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    root = tmp_path / ".cache" / "avikala" / "models"

    said = _refused(root, (0, 0o775), (1, 0o775), (2, 0o775))

    directory = models.layout_model_dir(root)
    assert _chmod_advised(said) == [str(root), str(directory.parent), str(directory)]


@POSIX
@pytest.mark.parametrize(
    "mode",
    [0o775, 0o777, 0o1777, 0o1775, 0o2775],
    ids=["group", "everyone", "as /tmp", "sticky", "set-group"],
)
def test_a_shared_folder_that_is_named_is_left_as_it_is(
    tmp_path: Path, mode: int
) -> None:
    root = tmp_path / "shared"

    # Even where the folders below it could be closed.
    said = _refused(root, (0, mode), (1, 0o775))

    assert "chmod" not in said
    assert f"{root}: " in said
    assert "shared" in said
    assert "--models-dir" in said


@POSIX
@pytest.mark.parametrize(
    "mode", [0o777, 0o1775, 0o2775], ids=["everyone", "sticky", "set-group"]
)
def test_a_folder_that_was_made_to_be_shared_is_left_even_where_it_is_ours(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, mode: int
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))

    said = _refused(tmp_path / ".cache" / "avikala" / "models", (0, mode))

    assert "chmod" not in said
    assert "shared" in said


@POSIX
def test_a_folder_of_another_user_is_refused_and_left_as_it_is(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("os.geteuid", lambda: os.getuid() + 1)

    with pytest.raises(models.UnsafeDirectoryError, match="another user") as refused:
        _fetch(tmp_path, b"the weights", httpx.MockTransport(_nothing_asked))

    assert "chmod" not in str(refused.value)


@POSIX
def test_weights_already_there_are_used_whatever_the_folder_allows(
    tmp_path: Path,
) -> None:
    directory = models.layout_model_dir(tmp_path)
    directory.mkdir(parents=True)
    (directory / "weights.bin").write_bytes(b"the weights")
    directory.chmod(0o777)

    _fetch(tmp_path, b"the weights", httpx.MockTransport(_nothing_asked))


@POSIX
@pytest.mark.parametrize(
    ("umask", "file", "folder"),
    [(0o000, 0o644, 0o755), (0o022, 0o644, 0o755), (0o077, 0o600, 0o700)],
)
def test_what_is_made_is_no_wider_than_the_users_own_permissions(
    tmp_path: Path, umask: int, file: int, folder: int
) -> None:
    os.umask(umask)
    root = tmp_path / "new" / "models"

    directory = _fetch(
        root, b"the weights", httpx.MockTransport(_served(b"the weights"))
    )

    assert stat.S_IMODE((directory / "weights.bin").stat().st_mode) == file
    for made in (tmp_path / "new", root, directory.parent, directory):
        assert stat.S_IMODE(made.stat().st_mode) == folder


@pytest.mark.parametrize("status", [429, 500, 502, 503, 504, 403])
def test_an_error_answered_to_a_resume_keeps_what_was_downloaded(
    tmp_path: Path, no_waiting: list[float], status: int
) -> None:
    partial = _partial(tmp_path, b"the wei")

    with pytest.raises(models.DownloadError, match=str(status)):
        _fetch(
            tmp_path,
            b"the weights",
            httpx.MockTransport(lambda request: httpx.Response(status)),
        )

    assert partial.read_bytes() == b"the wei"


@pytest.mark.parametrize("status", [429, 503])
def test_a_server_that_is_busy_is_asked_again_and_the_download_goes_on(
    tmp_path: Path, no_waiting: list[float], status: int
) -> None:
    _partial(tmp_path, b"the wei")
    asked: list[str | None] = []

    def answer(request: httpx.Request) -> httpx.Response:
        asked.append(request.headers.get("Range"))
        if len(asked) == 1:
            return httpx.Response(status, headers={"Retry-After": "7"})
        if len(asked) == 2:
            return httpx.Response(status)
        return httpx.Response(
            206, content=b"ghts", headers={"Content-Range": "bytes 7-10/11"}
        )

    directory = _fetch(tmp_path, b"the weights", httpx.MockTransport(answer))

    assert asked == ["bytes=7-"] * 3
    assert no_waiting == [7, 2]
    assert (directory / "weights.bin").read_bytes() == b"the weights"


def test_a_server_that_stays_busy_is_given_up_on_and_the_part_kept(
    tmp_path: Path, no_waiting: list[float]
) -> None:
    partial = _partial(tmp_path, b"the wei")
    asked: list[int] = []

    def answer(request: httpx.Request) -> httpx.Response:
        asked.append(1)
        return httpx.Response(429, headers={"Retry-After": "3600"})

    with pytest.raises(models.DownloadError, match="run the command again"):
        _fetch(tmp_path, b"the weights", httpx.MockTransport(answer))

    assert len(asked) == 4
    # No server makes the command wait for an hour.
    assert no_waiting == [60, 60, 60]
    assert partial.read_bytes() == b"the wei"


def test_a_whole_file_sent_in_answer_to_a_resume_is_not_asked_for_again(
    tmp_path: Path,
) -> None:
    _partial(tmp_path, b"the wei")
    asked: list[int] = []

    def answer(request: httpx.Request) -> httpx.Response:
        asked.append(1)
        return httpx.Response(200, content=b"the weights")

    directory = _fetch(tmp_path, b"the weights", httpx.MockTransport(answer))

    assert len(asked) == 1
    assert (directory / "weights.bin").read_bytes() == b"the weights"


def test_a_part_that_holds_the_whole_file_is_used_and_nothing_is_asked(
    tmp_path: Path,
) -> None:
    _partial(tmp_path, b"the weights")
    directory = models.layout_model_dir(tmp_path)

    models.fetch_layout_model(
        tmp_path,
        files=[
            models.ModelFile(
                "weights.bin", hashlib.sha256(b"the weights").hexdigest(), 11
            )
        ],
        transport=httpx.MockTransport(_nothing_asked),
    )

    assert (directory / "weights.bin").read_bytes() == b"the weights"
