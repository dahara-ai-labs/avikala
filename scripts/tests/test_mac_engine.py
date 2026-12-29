"""`scripts/mac_engine.py`, run through its `main`, with stand-in files served by a
server on this machine and the engine never started."""

import hashlib
import io
import tarfile
import threading
from collections.abc import Callable, Generator, Mapping
from dataclasses import dataclass, field, replace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest

import mac_engine
from avikala.local import engine
from avikala.local.pins import PINS, PinnedFile, Pins, Recogniser
from avikala.pipeline.profiles import RecogniserProfile, load_profile, profile_names

COMMIT = "0123456789abcdef0123456789abcdef01234567"
SERVER = "llama-b1/llama-server"


def archive(files: Mapping[str, bytes]) -> bytes:
    packed = io.BytesIO()
    with tarfile.open(fileobj=packed, mode="w:gz") as tar:
        for name, content in files.items():
            member = tarfile.TarInfo(name)
            member.size = len(content)
            member.mode = 0o755
            tar.addfile(member, io.BytesIO(content))
    return packed.getvalue()


@dataclass
class FileServer:
    """What a local server holds, by path, and what it was asked for."""

    base_url: str = ""
    files: dict[str, bytes] = field(default_factory=dict[str, bytes])
    redirects: dict[str, str] = field(default_factory=dict[str, str])
    asked: list[str] = field(default_factory=list[str])

    def pin(self, path: str, content: bytes) -> PinnedFile:
        """``content`` served at ``path``, and pinned as it is now."""
        self.files[path] = content
        return PinnedFile(
            name=path.rsplit("/", 1)[-1],
            url=f"{self.base_url}{path}",
            size=len(content),
            sha256=hashlib.sha256(content).hexdigest(),
        )

    def move(self, path: str) -> str:
        """``path`` answers 302 from now on, to the path returned, which holds
        what it held."""
        elsewhere = f"/elsewhere{path}"
        self.files[elsewhere] = self.files.pop(path)
        self.redirects[path] = elsewhere
        return elsewhere


@pytest.fixture
def server() -> Generator[FileServer]:
    served = FileServer()

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            served.asked.append(self.path)
            if elsewhere := served.redirects.get(self.path):
                self.send_response(302)
                self.send_header("Location", f"{served.base_url}{elsewhere}")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            content = served.files.get(self.path)
            if content is None:
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header("Content-Length", str(len(content)))
            self.end_headers()
            self.wfile.write(content)

        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            pass

    http = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=http.serve_forever, daemon=True)
    thread.start()
    served.base_url = f"http://127.0.0.1:{http.server_address[1]}"
    try:
        yield served
    finally:
        http.shutdown()
        http.server_close()
        thread.join()


ENGINE_PATH = "/releases/download/b1/llama-b1-bin-macos-arm64.tar.gz"
WEIGHTS_PATH = f"/org/model/resolve/{COMMIT}/model.gguf"
PROJECTOR_PATH = f"/org/model/resolve/{COMMIT}/mmproj.gguf"


@pytest.fixture
def pins(server: FileServer) -> Pins:
    return Pins(
        engine=server.pin(ENGINE_PATH, archive({SERVER: b"the server"})),
        server=SERVER,
        recognisers={
            "glm-ocr": Recogniser(
                served_as="zai-org/GLM-OCR",
                directory="GLM-OCR-GGUF",
                revision=COMMIT,
                weights=server.pin(WEIGHTS_PATH, b"the weights"),
                projector=server.pin(PROJECTOR_PATH, b"the projector"),
            )
        },
    )


@pytest.fixture(autouse=True)
def on_a_mac(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("platform.system", lambda: "Darwin")
    monkeypatch.setattr("platform.machine", lambda: "arm64")


@dataclass
class Started:
    """The engine that would have been started."""

    command: list[str] = field(default_factory=list[str])
    environment: dict[str, str] = field(default_factory=dict[str, str])

    def __call__(self, command: list[str], environment: dict[str, str]) -> None:
        self.command, self.environment = command, environment


def run(cache: Path, pins: Pins) -> tuple[int, Started]:
    started = Started()
    code = mac_engine.main(["glm-ocr"], cache=cache, pins=pins, start=started)
    return code, started


def files_under(directory: Path) -> dict[str, bytes]:
    return {
        path.name: path.read_bytes() for path in directory.rglob("*") if path.is_file()
    }


def test_the_server_runs_in_its_own_folder_whatever_folder_it_is_asked_from(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ran_in: list[Path] = []
    monkeypatch.chdir(tmp_path)

    def executed(*_: object) -> None:
        ran_in.append(Path.cwd())

    monkeypatch.setattr("os.execve", executed)
    server = tmp_path / "unpacked" / "llama-server"
    server.parent.mkdir()

    mac_engine._replace_process([str(server)], {})  # pyright: ignore[reportPrivateUsage]

    assert ran_in == [server.parent.resolve()]


def test_every_file_is_downloaded_and_the_engine_is_started(
    tmp_path: Path, server: FileServer, pins: Pins
) -> None:
    code, started = run(tmp_path, pins)

    assert code == 0
    assert sorted(server.asked) == sorted([ENGINE_PATH, WEIGHTS_PATH, PROJECTOR_PATH])
    assert Path(started.command[0]).read_bytes() == b"the server"
    assert files_under(tmp_path) == {
        "llama-b1-bin-macos-arm64.tar.gz": server.files[ENGINE_PATH],
        "llama-server": b"the server",
        "model.gguf": b"the weights",
        "mmproj.gguf": b"the projector",
    }


def one_byte_changed(content: bytes) -> bytes:
    return bytes([content[0] ^ 1]) + content[1:]


def short(content: bytes) -> bytes:
    return content[:-1]


def long(content: bytes) -> bytes:
    return content + b"x"


@pytest.mark.parametrize(
    "spoil",
    [one_byte_changed, short, long],
    ids=["one byte changed", "short", "long"],
)
@pytest.mark.parametrize(
    "path",
    [ENGINE_PATH, WEIGHTS_PATH, PROJECTOR_PATH],
    ids=["engine", "weights", "projector"],
)
def test_a_download_that_is_not_the_pinned_file_is_refused(
    tmp_path: Path,
    server: FileServer,
    pins: Pins,
    capsys: pytest.CaptureFixture[str],
    path: str,
    spoil: Callable[[bytes], bytes],
) -> None:
    server.files[path] = spoil(server.files[path])

    code, started = run(tmp_path, pins)

    name = path.rsplit("/", 1)[-1]
    assert code == 1
    assert name in capsys.readouterr().err
    assert started.command == []
    # Neither under its own name nor as a partial file.
    assert not [left for left in files_under(tmp_path) if left.startswith(name)]


# Release assets on GitHub and files on Hugging Face are both served through a
# redirect.
def test_a_redirected_download_is_followed(
    tmp_path: Path, server: FileServer, pins: Pins
) -> None:
    elsewhere = server.move(WEIGHTS_PATH)

    code, started = run(tmp_path, pins)

    assert code == 0
    assert elsewhere in server.asked
    assert Path(str(settings_of(started.command)["--model"])).read_bytes() == (
        b"the weights"
    )


def test_a_redirected_download_that_is_not_the_pinned_file_is_refused(
    tmp_path: Path,
    server: FileServer,
    pins: Pins,
    capsys: pytest.CaptureFixture[str],
) -> None:
    elsewhere = server.move(WEIGHTS_PATH)
    server.files[elsewhere] = one_byte_changed(server.files[elsewhere])

    code, started = run(tmp_path, pins)

    assert code == 1
    assert "model.gguf" in (said := capsys.readouterr().err)
    assert "SHA-256" in said
    assert started.command == []
    assert not list(tmp_path.rglob("model.gguf*"))


def test_a_file_already_there_and_right_is_not_downloaded_again(
    tmp_path: Path, server: FileServer, pins: Pins
) -> None:
    run(tmp_path, pins)
    server.asked.clear()

    code, started = run(tmp_path, pins)

    assert code == 0
    assert server.asked == []
    assert started.command != []


@pytest.mark.parametrize(
    "path",
    [ENGINE_PATH, WEIGHTS_PATH, PROJECTOR_PATH],
    ids=["engine", "weights", "projector"],
)
def test_a_file_already_there_and_wrong_is_downloaded_again(
    tmp_path: Path, server: FileServer, pins: Pins, path: str
) -> None:
    run(tmp_path, pins)
    kept = next(tmp_path.rglob(path.rsplit("/", 1)[-1]))
    kept.write_bytes(one_byte_changed(kept.read_bytes()))  # Same size.
    server.asked.clear()

    code, _ = run(tmp_path, pins)

    assert code == 0
    assert server.asked == [path]
    assert kept.read_bytes() == server.files[path]


def test_a_wrong_file_is_removed_even_if_it_cannot_be_replaced(
    tmp_path: Path, server: FileServer, pins: Pins
) -> None:
    run(tmp_path, pins)
    weights = next(tmp_path.rglob("model.gguf"))
    weights.write_bytes(b"something else")
    del server.files[WEIGHTS_PATH]

    code, started = run(tmp_path, pins)

    assert code == 1
    assert started.command == []
    assert not weights.exists()


def test_what_a_stopped_download_left_is_removed_before_the_next_one(
    tmp_path: Path, pins: Pins
) -> None:
    # A process that is terminated removes nothing, so a partial file stays, under
    # a name no later run would choose.
    weights_dir = tmp_path / "GLM-OCR-GGUF" / COMMIT
    weights_dir.mkdir(parents=True)
    left = [
        tmp_path / "llama-b1-bin-macos-arm64.tar.gz.k3j9x1qa.partial",
        weights_dir / "model.gguf.p0o9i8u7.partial",
        weights_dir / "mmproj.gguf.a1s2d3f4.partial",
    ]
    for partial in left:
        partial.write_bytes(b"the first bytes")

    code, _ = run(tmp_path, pins)

    assert code == 0
    assert not [partial for partial in left if partial.exists()]


def test_an_unpacked_file_that_was_changed_is_replaced_on_the_next_run(
    tmp_path: Path, pins: Pins
) -> None:
    _, started = run(tmp_path, pins)
    unpacked = Path(started.command[0])
    unpacked.write_bytes(b"changed")
    (unpacked.parent / "added.dylib").write_bytes(b"added")

    _, started = run(tmp_path, pins)

    assert Path(started.command[0]).read_bytes() == b"the server"
    assert not (unpacked.parent / "added.dylib").exists()


@pytest.mark.parametrize("part", ["weights", "projector"])
@pytest.mark.parametrize(
    "revision", ["main", "v1.0", COMMIT[:12]], ids=["branch", "tag", "short"]
)
def test_a_weight_url_that_names_no_commit_is_refused(
    tmp_path: Path,
    server: FileServer,
    pins: Pins,
    capsys: pytest.CaptureFixture[str],
    part: str,
    revision: str,
) -> None:
    pinned = server.pin(f"/org/model/resolve/{revision}/{part}.gguf", b"content")
    recogniser = replace(pins.recognisers["glm-ocr"], **{part: pinned})
    pins = replace(pins, recognisers={"glm-ocr": recogniser})

    code, started = run(tmp_path, pins)

    assert code == 1
    assert f"{part}.gguf" in capsys.readouterr().err
    assert started.command == []
    # Refused before anything, the engine included, is downloaded.
    assert server.asked == []


@pytest.mark.parametrize(
    ("system", "machine"),
    [
        ("Linux", "x86_64"),
        ("Linux", "aarch64"),
        ("Darwin", "x86_64"),
        ("Windows", "AMD64"),
    ],
)
def test_anything_but_an_arm64_mac_is_refused_before_a_download(
    tmp_path: Path,
    server: FileServer,
    pins: Pins,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    system: str,
    machine: str,
) -> None:
    monkeypatch.setattr("platform.system", lambda: system)
    monkeypatch.setattr("platform.machine", lambda: machine)

    code, started = run(tmp_path, pins)

    assert code == 1
    said = capsys.readouterr().err
    assert "macOS on arm64" in said
    assert f"{system} on {machine}" in said
    assert server.asked == []
    assert started.command == []
    assert list(tmp_path.iterdir()) == []


def settings_of(command: list[str]) -> dict[str, str | None]:
    """The flags of a command line, each with its value, or ``None`` for a
    switch. A flag given twice fails."""
    settings: dict[str, str | None] = {}
    flag = None
    for argument in command[1:]:
        if argument.startswith("--"):
            assert argument not in settings
            settings[argument], flag = None, argument
        else:
            assert flag is not None
            settings[flag], flag = argument, None
    return settings


# The settings of C65, written out, and two that keep a web page in a browser on
# the same machine from the engine.
SHARED_SETTINGS = {
    "--parallel": "2",
    "--fit": "off",
    "--no-cache-prompt": None,
    "--cache-ram": "0",
    "--host": "127.0.0.1",
    "--port": "18080",
    "--no-webui": None,
    "--offline": None,
    "--cors-origins": "localhost",
    "--no-slots": None,
}
EXPECTED_SETTINGS = {
    "paddleocr-vl-1.8": SHARED_SETTINGS
    | {
        "--model": "/files/PaddleOCR-VL-1.8-GGUF.gguf",
        "--mmproj": "/files/PaddleOCR-VL-1.8-GGUF-mmproj.gguf",
        "--alias": "PaddlePaddle/PaddleOCR-VL-1.8",
        # Two slots of 8,192.
        "--ctx-size": "16384",
        "--image-min-tokens": "144",
        "--image-max-tokens": "1280",
    },
    "glm-ocr": SHARED_SETTINGS
    | {
        "--model": "/files/GLM-OCR-f16.gguf",
        "--mmproj": "/files/mmproj-GLM-OCR-Q8_0.gguf",
        "--alias": "zai-org/GLM-OCR",
        # Two slots of 16,384.
        "--ctx-size": "32768",
        "--image-min-tokens": "16",
        "--image-max-tokens": "6144",
    },
    "qwen3.5-4b": SHARED_SETTINGS
    | {
        "--model": "/files/Qwen3.5-4B-BF16.gguf",
        "--mmproj": "/files/mmproj-Qwen3.5-4B-BF16.gguf",
        "--alias": "Qwen/Qwen3.5-4B",
        # Two slots of 20,480.
        "--ctx-size": "40960",
        "--image-min-tokens": "64",
        "--image-max-tokens": "16384",
        "--chat-template-kwargs": '{"enable_thinking":false}',
    },
}


def command_for(name: str, profile: RecogniserProfile) -> list[str]:
    return engine.engine_command(
        name, profile, server=Path("/engine/llama-server"), directory=Path("/files")
    )


def test_every_shipped_profile_has_pinned_files_and_expected_settings() -> None:
    assert sorted(PINS.recognisers) == profile_names()
    assert sorted(EXPECTED_SETTINGS) == profile_names()


def test_the_default_recogniser_is_paddleocr_vl_and_fits_a_small_mac() -> None:
    assert engine.DEFAULT_PROFILE == "paddleocr-vl-1.8"
    pinned = PINS.recognisers[engine.DEFAULT_PROFILE]
    assert (pinned.licence, pinned.memory_gib) == ("Apache-2.0", 8)


@pytest.mark.parametrize("name", sorted(EXPECTED_SETTINGS))
def test_the_engine_is_started_with_the_settings_that_match_the_profile(
    name: str,
) -> None:
    command = command_for(name, load_profile(name))

    assert command[0] == "/engine/llama-server"
    assert settings_of(command) == EXPECTED_SETTINGS[name]


@pytest.mark.parametrize(
    ("name", "context"), [("glm-ocr", 2 * 20480), ("qwen3.5-4b", 2 * 24576)]
)
def test_a_longer_token_limit_raises_the_context(name: str, context: int) -> None:
    profile = load_profile(name)
    longer = profile.model_copy(update={"max_tokens": profile.max_tokens + 2048})

    settings = settings_of(command_for(name, longer))

    assert settings["--ctx-size"] == str(context)


def test_the_image_tokens_follow_the_profiles_geometry() -> None:
    profile = load_profile("glm-ocr")
    geometry = profile.geometry.model_copy(
        update={"min_pixels": 28 * 28 * 20, "max_pixels": 28 * 28 * 1000}
    )

    settings = settings_of(
        command_for("glm-ocr", profile.model_copy(update={"geometry": geometry}))
    )

    assert settings["--image-min-tokens"] == "20"
    assert settings["--image-max-tokens"] == "1000"
    # 1,000 image tokens, 256 for the prompt and 8,192 of answer: 12,288 a slot.
    assert settings["--ctx-size"] == str(2 * 12288)


def test_no_setting_of_the_engines_reaches_it_from_the_environment(
    tmp_path: Path, pins: Pins, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The engine reads these for any setting, so they could change one that the
    # command line leaves at its default.
    monkeypatch.setenv("LLAMA_ARG_SPEC_TYPE", "draft-mtp")
    monkeypatch.setenv("LLAMA_API_KEY", "secret")
    monkeypatch.setenv("MTMD_BACKEND_DEVICE", "none")
    monkeypatch.setenv("GGML_BACKEND_PATH", "somewhere")
    monkeypatch.setenv("KEPT", "value")

    _, started = run(tmp_path, pins)

    assert started.environment["KEPT"] == "value"
    assert not [
        name
        for name in started.environment
        if name.startswith(("LLAMA_ARG_", "LLAMA_API", "MTMD_", "GGML_"))
    ]
    # What the engine keeps for itself goes in the cache too.
    assert started.environment["LLAMA_CACHE"] == str(tmp_path / "llama-cache")


def test_the_engine_is_started_from_the_unpacked_archive_with_the_fetched_files(
    tmp_path: Path, pins: Pins
) -> None:
    _, started = run(tmp_path, pins)

    settings = settings_of(started.command)
    assert started.command[0] == str(tmp_path / "engine" / SERVER)
    assert Path(str(settings["--model"])).read_bytes() == b"the weights"
    assert Path(str(settings["--mmproj"])).read_bytes() == b"the projector"


def test_an_archive_that_would_write_outside_its_directory_is_refused(
    tmp_path: Path,
    server: FileServer,
    pins: Pins,
    capsys: pytest.CaptureFixture[str],
) -> None:
    escaping = archive({SERVER: b"the server", "../escaped": b"escaped"})
    pins = replace(pins, engine=server.pin(ENGINE_PATH, escaping))
    cache = tmp_path / "cache"

    code, started = run(cache, pins)

    assert code == 1
    assert "mac-engine:" in capsys.readouterr().err
    assert started.command == []
    assert not (cache / "escaped").exists()
    assert not (tmp_path / "escaped").exists()


def test_an_archive_without_the_server_is_refused(
    tmp_path: Path,
    server: FileServer,
    pins: Pins,
    capsys: pytest.CaptureFixture[str],
) -> None:
    pins = replace(pins, engine=server.pin(ENGINE_PATH, archive({"other": b"x"})))

    code, started = run(tmp_path, pins)

    assert code == 1
    assert "llama-server" in capsys.readouterr().err
    assert started.command == []


def test_the_cache_is_under_the_home_directory(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))

    assert engine.cache_dir() == Path.home() / ".cache/avikala/mac-engine"


def test_the_pinned_urls_name_a_release_tag_and_commits() -> None:
    assert PINS.engine.url == (
        "https://github.com/ggml-org/llama.cpp/releases/download/"
        "b13681/llama-b13681-bin-macos-arm64.tar.gz"
    )
    # ggml-org's conversions, and PaddlePaddle's own of its model.
    for name, recogniser in PINS.recognisers.items():
        by = "PaddlePaddle" if name == "paddleocr-vl-1.8" else "ggml-org"
        for pinned in (recogniser.weights, recogniser.projector):
            assert pinned.url.startswith(f"https://huggingface.co/{by}/")
            assert f"/resolve/{recogniser.revision}/{pinned.name}" in pinned.url
    # The sizes of the downloads, as C64 gives them.
    sizes = {
        name: recogniser.weights.size + recogniser.projector.size
        for name, recogniser in PINS.recognisers.items()
    }
    assert sizes == {
        "glm-ocr": 2_270_175_296,
        "paddleocr-vl-1.8": 1_817_539_296,
        "qwen3.5-4b": 9_099_962_784,
    }
