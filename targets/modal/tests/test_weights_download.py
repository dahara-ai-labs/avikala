"""The download of the weights (C57), against a local HTTPS server that stands
in for the Hub, with made-up files."""

import errno
import hashlib
from collections.abc import Generator
from pathlib import Path
from typing import Any

import pytest

from avikala_modal import engines, weights
from avikala_modal.weights import (
    Manifest,
    WeightFile,
    WeightsError,
    check_marker,
    download,
)
from https_support import Hub, Served, hub

REVISION = "0123456789abcdef0123456789abcdef01234567"
CONFIG = b'{"a": 1}'
# Longer than one read, so that it arrives in parts.
MODEL = bytes(range(256)) * 9000


def pinned(name: str, content: bytes) -> WeightFile:
    return WeightFile(name, len(content), hashlib.sha256(content).hexdigest())


MANIFEST = Manifest(
    repository="org/model",
    revision=REVISION,
    files=(pinned("config.json", CONFIG), pinned("model.safetensors", MODEL)),
)


def path_of(name: str) -> str:
    return f"/org/model/resolve/{REVISION}/{name}"


@pytest.fixture
def server(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Generator[Hub]:
    # A proxy of the developer's machine must not be asked for a local server.
    monkeypatch.setenv("no_proxy", "127.0.0.1")
    with hub(tmp_path) as server:
        server.served[path_of("config.json")] = Served(CONFIG)
        server.served[path_of("model.safetensors")] = Served(MODEL)
        yield server


@pytest.fixture
def volume(tmp_path: Path) -> Path:
    root = tmp_path / "volume"
    root.mkdir()
    return root


class Run:
    """One download, with what it said and how often it committed."""

    def __init__(self, server: Hub, volume: Path, manifest: Manifest = MANIFEST):
        self.directory = volume / manifest.directory
        self.said: list[str] = []
        self.commits: list[set[str]] = []
        self._server, self._volume, self._manifest = server, volume, manifest

    def __call__(self) -> None:
        download(
            self._manifest,
            self._volume,
            say=self.said.append,
            commit=lambda: self.commits.append(self.names()),
            hub=self._server.url,
            context=self._server.context,
        )

    def names(self) -> set[str]:
        return {path.name for path in self.directory.glob("*")}


@pytest.fixture
def run(server: Hub, volume: Path) -> Run:
    return Run(server, volume)


def assert_refused(run: Run, *, match: str) -> None:
    with pytest.raises(WeightsError, match=match) as refused:
        run()
    assert "model.safetensors" in str(refused.value)
    assert run.names() == {"config.json"}


def test_every_file_is_written_and_the_marker_last(run: Run, server: Hub) -> None:
    server.watch = (run.directory / weights.MARKER).exists

    run()

    assert (run.directory / "config.json").read_bytes() == CONFIG
    assert (run.directory / "model.safetensors").read_bytes() == MODEL
    check_marker(run.directory, MANIFEST)
    assert server.requests == [path_of("config.json"), path_of("model.safetensors")]
    assert server.seen == [False, False]
    assert run.names() == {"config.json", "model.safetensors", weights.MARKER}


def test_each_file_is_committed_before_the_next(run: Run) -> None:
    run()

    assert run.commits == [
        {"config.json"},
        {"config.json", "model.safetensors"},
        {"config.json", "model.safetensors", weights.MARKER},
    ]


def test_it_says_each_file_s_size_and_sha256_and_the_marker(run: Run) -> None:
    run()

    said = "\n".join(run.said)
    for file in MANIFEST.files:
        assert (
            f"org/model {file.name}: {file.size} bytes, sha256 {file.sha256}, "
            "downloaded" in said
        )
    assert f"org/model: marker {MANIFEST.marker.strip()}, written" in said
    assert f"2 files, {len(CONFIG) + len(MODEL)} bytes, 2 downloaded" in said
    assert REVISION in said


def test_a_second_run_downloads_nothing(run: Run, server: Hub) -> None:
    run()
    server.requests.clear()
    run.said.clear()
    run.commits.clear()

    run()

    assert server.requests == []
    assert run.commits == []
    said = "\n".join(run.said)
    assert "downloaded" not in said.replace("0 downloaded", "")
    assert said.count("already there and checked, kept") == 2
    assert "marker" in said
    assert "already right" in said


def test_a_missing_marker_over_good_files_is_written(run: Run, server: Hub) -> None:
    run()
    (run.directory / weights.MARKER).unlink()
    server.requests.clear()

    run()

    assert server.requests == []
    check_marker(run.directory, MANIFEST)


def test_a_file_with_one_byte_changed_is_refused(run: Run, server: Hub) -> None:
    changed = bytes([MODEL[0] ^ 1]) + MODEL[1:]
    server.served[path_of("model.safetensors")] = Served(changed)

    assert_refused(run, match="SHA-256")


@pytest.mark.parametrize(
    "served",
    [
        Served(MODEL[:-1]),
        Served(MODEL + b"x"),
        # The connection closes before the bytes it announced.
        Served(MODEL[: len(MODEL) // 2], declared=len(MODEL)),
    ],
    ids=["short", "long", "cut"],
)
def test_a_file_of_another_size_is_refused(
    run: Run, server: Hub, served: Served
) -> None:
    server.served[path_of("model.safetensors")] = served

    assert_refused(run, match="bytes")


def test_an_error_status_is_refused(run: Run, server: Hub) -> None:
    server.served[path_of("model.safetensors")] = Served(status=503)

    assert_refused(run, match="503")


@pytest.mark.parametrize(
    ("raw", "failure"),
    [
        (b"not HTTP at all\r\n\r\n", "BadStatusLine"),
        # A connection cut inside a part of the body.
        (
            b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n10\r\nabc",
            "IncompleteRead",
        ),
    ],
    ids=["status-line", "part"],
)
def test_a_connection_that_breaks_is_refused(
    run: Run, server: Hub, raw: bytes, failure: str
) -> None:
    server.served[path_of("model.safetensors")] = Served(raw=raw)

    assert_refused(run, match=failure)


def test_a_run_after_a_failure_keeps_what_was_checked(run: Run, server: Hub) -> None:
    server.served[path_of("model.safetensors")] = Served(status=503)
    with pytest.raises(WeightsError):
        run()
    server.served[path_of("model.safetensors")] = Served(MODEL)
    server.requests.clear()

    run()

    assert server.requests == [path_of("model.safetensors")]
    check_marker(run.directory, MANIFEST)


@pytest.mark.parametrize(
    "wrong", [b"x" * len(MODEL), b"short"], ids=["same-size", "short"]
)
def test_a_file_present_and_wrong_is_replaced(
    run: Run, server: Hub, wrong: bytes
) -> None:
    run()
    (run.directory / "model.safetensors").write_bytes(wrong)
    server.requests.clear()
    server.watch = (run.directory / weights.MARKER).exists

    run()

    assert server.requests == [path_of("model.safetensors")]
    # The marker does not vouch for a copy that is being written.
    assert server.seen == [False]
    assert (run.directory / "model.safetensors").read_bytes() == MODEL
    check_marker(run.directory, MANIFEST)


def test_a_wrong_file_that_cannot_be_replaced_leaves_no_marker(
    run: Run, server: Hub
) -> None:
    run()
    (run.directory / "model.safetensors").write_bytes(b"short")
    server.served[path_of("model.safetensors")] = Served(status=503)
    run.commits.clear()

    assert_refused(run, match="503")

    # And the removal is kept on the Volume.
    assert run.commits == [{"config.json"}]


def test_what_a_stopped_download_left_is_removed(run: Run) -> None:
    run.directory.mkdir(parents=True)
    (run.directory / "model.safetensors.0a1b2c3d.partial").write_bytes(b"half")

    run()

    assert run.names() == {"config.json", "model.safetensors", weights.MARKER}


class FullDisk:
    """A file whose disk has no space left."""

    def __init__(self, stream: Any) -> None:
        self._stream = stream

    def __enter__(self) -> "FullDisk":
        return self

    def __exit__(self, *raised: object) -> None:
        self._stream.close()
        raise OSError(errno.ENOSPC, "No space left on device")

    def write(self, data: bytes) -> int:
        raise OSError(errno.ENOSPC, "No space left on device")


def test_a_full_disk_is_refused_and_leaves_nothing(
    run: Run, monkeypatch: pytest.MonkeyPatch
) -> None:
    real_open: Any = Path.open

    def opening(path: Path, mode: str = "r", *args: Any, **kwargs: Any) -> Any:
        stream = real_open(path, mode, *args, **kwargs)
        is_model = path.name.startswith("model.safetensors")
        return FullDisk(stream) if "x" in mode and is_model else stream

    monkeypatch.setattr(Path, "open", opening)

    assert_refused(
        run,
        match="cannot write model.safetensors of org/model: No space left on device",
    )


def test_a_revision_that_is_not_a_commit_is_refused(server: Hub, volume: Path) -> None:
    moving = Manifest("org/model", "main", MANIFEST.files)

    with pytest.raises(WeightsError, match="not a commit"):
        Run(server, volume, moving)()

    assert server.requests == []


def test_a_certificate_that_does_not_verify_is_refused(
    server: Hub, volume: Path
) -> None:
    with pytest.raises(WeightsError, match="CERTIFICATE_VERIFY_FAILED") as refused:
        download(MANIFEST, volume, say=lambda line: None, hub=server.url)

    assert "config.json" in str(refused.value)
    assert list((volume / MANIFEST.directory).iterdir()) == []


def test_an_address_without_tls_is_refused(volume: Path) -> None:
    with pytest.raises(WeightsError, match="not https"):
        download(MANIFEST, volume, say=lambda line: None, hub="http://127.0.0.1:9")


def test_a_redirect_over_tls_is_followed(run: Run, server: Hub) -> None:
    server.served[path_of("model.safetensors")] = Served(
        status=302, location="/blob?signature=s3cret"
    )
    server.served["/blob?signature=s3cret"] = Served(MODEL)

    run()

    check_marker(run.directory, MANIFEST)


def test_a_redirect_that_drops_tls_is_refused(run: Run, server: Hub) -> None:
    server.served[path_of("model.safetensors")] = Served(
        status=302, location="http://127.0.0.1:9/blob?signature=s3cret"
    )

    assert_refused(run, match="not https")


def test_a_redirect_s_address_is_not_repeated(run: Run, server: Hub) -> None:
    server.served[path_of("model.safetensors")] = Served(
        status=302, location="/blob?signature=s3cret"
    )

    with pytest.raises(WeightsError) as refused:
        run()

    assert "s3cret" not in str(refused.value)


def test_a_file_is_fetched_from_the_hub_at_its_commit() -> None:
    assert weights.file_url(weights.GLM_OCR, "config.json") == (
        "https://huggingface.co/zai-org/GLM-OCR/resolve/"
        "2e85a62840ccac27daa451df36c736c4636b8628/config.json"
    )
    for manifest in weights.MANIFESTS:
        weights.file_url(manifest, manifest.files[0].name)


def test_every_manifest_and_every_engine_s_weights_are_downloaded() -> None:
    defined = [each for each in vars(weights).values() if isinstance(each, Manifest)]

    assert set(defined) == set(weights.MANIFESTS)
    assert {spec.weights for spec in engines.ENGINES.values()} <= set(weights.MANIFESTS)


def test_another_manifest_is_downloaded_as_it_is(server: Hub, volume: Path) -> None:
    """A recogniser added later needs only its entry: a file of its own folder,
    with a name that a URL or a pattern would read otherwise."""
    name = "layout/added model[1].bin"
    other = Manifest("org/other", REVISION, (pinned(name, CONFIG),))
    server.served[f"/org/other/resolve/{REVISION}/layout/added%20model%5B1%5D.bin"] = (
        Served(CONFIG)
    )
    directory = volume / other.directory
    (directory / "layout").mkdir(parents=True)
    (directory / f"{name}.0a1b2c3d.partial").write_bytes(b"half")

    Run(server, volume, other)()

    assert (directory / name).read_bytes() == CONFIG
    assert [path.name for path in (directory / "layout").iterdir()] == [
        "added model[1].bin"
    ]
    check_marker(directory, other)


def test_a_directory_that_cannot_be_made_is_refused(server: Hub, volume: Path) -> None:
    (volume / "org").write_bytes(b"a file in the way")

    with pytest.raises(WeightsError, match="cannot make the directory of org/model"):
        Run(server, volume)()


def test_a_file_s_folder_that_cannot_be_made_is_refused(
    server: Hub, volume: Path
) -> None:
    other = Manifest("org/other", REVISION, (pinned("layout/model.bin", CONFIG),))
    (volume / other.directory).mkdir(parents=True)
    (volume / other.directory / "layout").write_bytes(b"a file in the way")

    with pytest.raises(
        WeightsError, match=r"cannot make the directory of layout/model\.bin"
    ):
        Run(server, volume, other)()


@pytest.mark.parametrize(
    ("name", "what"),
    [
        ("config.json", "cannot read config.json of org/model"),
        (weights.MARKER, "cannot read the marker of org/model"),
    ],
)
def test_a_file_that_cannot_be_read_is_said_to_be_that(
    run: Run, monkeypatch: pytest.MonkeyPatch, name: str, what: str
) -> None:
    run()
    real_open: Any = Path.open

    def opening(path: Path, mode: str = "r", *args: Any, **kwargs: Any) -> Any:
        if path.name == name and mode == "rb":
            raise OSError(errno.EIO, "Input/output error")
        return real_open(path, mode, *args, **kwargs)

    monkeypatch.setattr(Path, "open", opening)

    with pytest.raises(WeightsError, match=f"{what}: Input/output error"):
        run()
