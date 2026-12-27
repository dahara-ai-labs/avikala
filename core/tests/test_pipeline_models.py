"""Fetching and checking the layout model's weights, without the weights."""

import hashlib
from collections.abc import Callable, Iterator
from pathlib import Path

import httpx
import pytest

from slm_ocr.pipeline import models


def _served(content: bytes) -> Callable[[httpx.Request], httpx.Response]:
    def answer(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=content)

    return answer


def _file(content: bytes, name: str = "weights.bin") -> models.ModelFile:
    return models.ModelFile(name, hashlib.sha256(content).hexdigest())


def _everything_under(directory: Path) -> list[Path]:
    return [path for path in directory.rglob("*") if path.is_file()]


def test_the_default_models_directory_is_in_the_home_directory(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("SLM_OCR_MODELS_DIR", raising=False)

    assert models.models_dir() == Path.home() / ".cache" / "slm-ocr" / "models"


def test_the_environment_names_the_models_directory(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("SLM_OCR_MODELS_DIR", str(tmp_path))

    assert models.models_dir() == tmp_path


def test_a_configured_models_directory_wins_over_the_environment(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("SLM_OCR_MODELS_DIR", str(tmp_path / "environment"))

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
    with pytest.raises(models.MissingWeightsError, match="slm-ocr models fetch"):
        models.check_layout_model(tmp_path)


def test_altered_weights_are_an_error_that_names_the_fetch_command(
    tmp_path: Path,
) -> None:
    directory = models.layout_model_dir(tmp_path)
    directory.mkdir(parents=True)
    (directory / "weights.bin").write_bytes(b"altered")

    with pytest.raises(models.MissingWeightsError, match="slm-ocr models fetch"):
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
