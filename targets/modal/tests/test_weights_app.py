"""The app that downloads the weights onto their Volume (C57), built with no
Modal to talk to: ``conftest.py`` points the client at a closed port."""

import os
import subprocess
import sys
from collections.abc import Callable
from datetime import timedelta
from pathlib import Path
from typing import Any, cast

import modal
import modal.image
import pytest

from app_support import settings
from avikala_modal import engines, weights
from avikala_modal.apps import weights as apps
from avikala_modal.budget import PRICES, session_ceiling, weights_resources
from avikala_modal.session import ModalApp


@pytest.fixture(autouse=True)
def builder_version(monkeypatch: pytest.MonkeyPatch) -> None:
    """Building the app sets the image builder's version for the whole process:
    put back after each test what was there before it."""
    monkeypatch.setenv("MODAL_IMAGE_BUILDER_VERSION", "2024.10")


class Built:
    """What Modal was asked for while the app was built."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.functions: list[dict[str, Any]] = []
        self.handles: list[Any] = []
        self.volumes: list[tuple[str, dict[str, Any]]] = []
        self.layers: list[Callable[[str], Any]] = []
        real_function = modal.App.function
        real_from_name = modal.Volume.from_name
        real_from_args = cast("Any", modal.image)._Image._from_args

        def function(app: modal.App, **options: Any) -> Callable[[Any], Any]:
            decorate = cast("Any", real_function)(app, **options)

            def decorated(body: Any) -> Any:
                self.functions.append(options)
                self.handles.append(decorate(body))
                return self.handles[-1]

            return decorated

        def from_name(name: str, **options: Any) -> modal.Volume:
            self.volumes.append((name, options))
            return real_from_name(name, **options)

        def from_args(**options: Any) -> Any:
            if (layer := options.get("dockerfile_function")) is not None:
                self.layers.append(layer)
            return real_from_args(**options)

        with monkeypatch.context() as patched:
            patched.setattr(modal.App, "function", function)
            patched.setattr(modal.Volume, "from_name", from_name)
            patched.setattr(cast("Any", modal.image)._Image, "_from_args", from_args)
            self.app, self.function = apps.weights_app()


@pytest.fixture
def built(monkeypatch: pytest.MonkeyPatch) -> Built:
    return Built(monkeypatch)


def test_the_app_has_one_function(built: Built) -> None:
    assert built.app.name == "avikala-weights"
    assert [options["name"] for options in built.functions] == ["download"]
    assert built.function is built.handles[0]


def test_the_function_has_the_limits_of_the_plan_and_no_gpu(built: Built) -> None:
    [options] = built.functions
    info = settings(built.function)

    assert not info.gpus
    assert info.cpu == (2, 2)
    assert info.memory_mib == (4096, 8192)
    assert info.timeout == 900
    assert options["max_containers"] == 1
    assert options["min_containers"] is None
    assert options["buffer_containers"] == 0
    assert options["scaledown_window"] == 60


def test_the_weights_volume_is_mounted_to_be_written(built: Built) -> None:
    mounts = settings(built.function).volumes

    assert {
        path: (volume.name, volume.read_only) for path, volume in mounts.items()
    } == {"/weights": ("avikala-weights", False)}
    assert built.volumes == [
        ("avikala-weights", {"create_if_missing": True, "version": 2})
    ]


def test_the_image_is_modal_s_debian_slim_with_telemetry_off(built: Built) -> None:
    version = os.environ["MODAL_IMAGE_BUILDER_VERSION"]
    lines = [line for layer in built.layers for line in layer(version).commands]

    assert version == "2026.10"
    assert "FROM python:3.12-slim-trixie" in lines
    env = [line for line in lines if line.startswith("ENV ")]
    assert env == [
        "ENV VLLM_NO_USAGE_STATS=1",
        "ENV DO_NOT_TRACK=1",
        "ENV HF_HUB_DISABLE_TELEMETRY=1",
        "ENV ORT_DISABLE_TELEMETRY=1",
    ]


def test_the_guard_prices_what_the_app_declares(built: Built) -> None:
    [options] = built.functions
    info = settings(built.function)
    resources = weights_resources()

    assert resources.name == options["name"]
    assert resources.gpu is None
    assert resources.cpu_limit == info.cpu[1]
    assert resources.memory_limit_mib == info.memory_mib[1]
    assert resources.max_containers == options["max_containers"]
    assert resources.scaledown_window == options["scaledown_window"]
    app = ModalApp(built.app, [resources])
    # 2 cores and 8 GiB, one container, for the 900 s of the session.
    assert session_ceiling(app.functions, timedelta(minutes=15)) == 900 * (
        2 * PRICES.cpu_core + 8 * PRICES.memory_gib
    )


def test_the_container_needs_the_standard_library_and_modal_only() -> None:
    absent = ("avikala", "avikala_worker", "filelock", "pydantic", "httpx")
    code = f"""
import sys

class Absent:
    def find_spec(self, name, path=None, target=None):
        if name.split(".")[0] in {absent!r}:
            raise ImportError(f"{{name}} is not in the image")

sys.meta_path.insert(0, Absent())
import avikala_modal.apps.weights
"""

    done = subprocess.run(  # noqa: S603 - this interpreter, on the code above
        [sys.executable, "-c", code], capture_output=True, text=True, check=False
    )

    assert done.returncode == 0, done.stderr


class FakeVolume:
    def __init__(self) -> None:
        self.commits = 0

    def commit(self) -> None:
        self.commits += 1


def test_the_function_downloads_every_manifest_onto_the_volume(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    volume = FakeVolume()
    looked_up: list[tuple[str, dict[str, Any]]] = []
    downloaded: list[tuple[weights.Manifest, Path]] = []

    def from_name(name: str, **options: Any) -> FakeVolume:
        looked_up.append((name, options))
        return volume

    def download(
        manifest: weights.Manifest,
        root: Path,
        *,
        say: Callable[[str], None],
        commit: Callable[[], None],
    ) -> None:
        downloaded.append((manifest, root))
        say(f"{manifest.repository}: done")
        commit()

    monkeypatch.setattr(modal.Volume, "from_name", from_name)
    monkeypatch.setattr(weights, "download", download)

    lines = apps.download_weights()

    assert looked_up == [("avikala-weights", {"version": 2})]
    assert downloaded == [
        (manifest, Path(engines.WEIGHTS_MOUNT)) for manifest in weights.MANIFESTS
    ]
    assert volume.commits == len(weights.MANIFESTS)
    assert lines == [f"{each.repository}: done" for each in weights.MANIFESTS]
    # In the container's log too, where a run that fails leaves what it did.
    assert capsys.readouterr().out.splitlines() == lines
