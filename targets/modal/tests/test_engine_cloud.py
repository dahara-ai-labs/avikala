"""What an engine's session asks of Modal: the command lines, how the lists are
read, and the Volumes, the Dict and the cost. The pinned client is run in a
process of its own with a stand-in for its connection; nothing contacts Modal."""

import json
import subprocess
import sys
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import modal
import pytest

from slm_ocr_modal import engines, weights
from slm_ocr_modal.engine_cloud import CloudError, ModalCloud, RunningContainer

STUB_CLI = Path(__file__).with_name("app_list_cli.py")
FAKE_CLI = Path(__file__).with_name("fake_cli.py")
ENGINE = "vllm-glm-ocr"
CONTAINER = "ta-01ABCDEFGHJKMNPQRSTVWXYZ01"
SINCE = datetime(2027, 1, 5, 10, 0, 0, 500_000, tzinfo=UTC)


def pinned() -> ModalCloud:
    return ModalCloud([sys.executable, str(STUB_CLI)])


@pytest.mark.parametrize("colour", [{}, {"FORCE_COLOR": "1", "TTY_COMPATIBLE": "1"}])
def test_the_containers_of_the_project_are_read(
    monkeypatch: pytest.MonkeyPatch, colour: dict[str, str]
) -> None:
    for name, value in colour.items():
        monkeypatch.setenv(name, value)

    assert pinned().containers() == [
        RunningContainer(CONTAINER, "ap-ours", "slm-ocr-vllm-glm-ocr")
    ]


def test_a_container_is_stopped_without_a_question() -> None:
    pinned().stop_container(CONTAINER)


@pytest.fixture
def asked(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    log = tmp_path / "asked"
    monkeypatch.setenv("FAKE_CLI_LOG", str(log))
    return log


def commands(log: Path) -> list[list[str]]:
    return [json.loads(line) for line in log.read_text("utf-8").splitlines()]


def test_each_command_is_one_the_pinned_client_takes(
    asked: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("FAKE_CLI_PRINTS", "NVIDIA L4\n")
    cloud = ModalCloud([sys.executable, str(FAKE_CLI)])

    assert cloud.execute(CONTAINER, ("nvidia-smi", "--format=csv")) == "NVIDIA L4\n"
    cloud.stop_container(CONTAINER)
    cloud.logs("ap-abcdefghijklmnopqrstuv", SINCE)

    executed, stopped, logs = commands(asked)
    assert executed == [
        "container", "exec", "--no-pty", CONTAINER, "--",
        "nvidia-smi", "--format=csv",
    ]  # fmt: skip
    assert stopped == ["container", "stop", "--yes", CONTAINER]
    assert logs == [
        "app", "logs", "ap-abcdefghijklmnopqrstuv",
        "--since", "2027-01-05T10:00:00+00:00",
        "--timestamps", "--show-container-id",
    ]  # fmt: skip
    # The pinned client takes each, and gets as far as asking Modal.
    for command, question in (
        (executed, "TaskGetCommandRouterAccess"),
        (logs, "AppGetLifecycle"),
    ):
        done = subprocess.run(  # noqa: S603 - fixed commands, no shell
            [sys.executable, str(STUB_CLI), *command],
            capture_output=True,
            text=True,
            stdin=subprocess.DEVNULL,
            timeout=120,
        )
        assert f"asked: {question}" in done.stderr, done.stderr


def test_a_command_that_fails_says_its_status_alone(
    asked: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("FAKE_CLI_FAILS", "1")
    cloud = ModalCloud([sys.executable, str(FAKE_CLI)])

    with pytest.raises(CloudError) as error:
        cloud.containers()

    assert str(error.value) == "`modal container list`: 3"


def test_a_list_that_is_none_is_said(
    asked: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("FAKE_CLI_PRINTS", "a table")

    with pytest.raises(CloudError, match="cannot be read"):
        ModalCloud([sys.executable, str(FAKE_CLI)]).containers()


class Volume:
    def __init__(self, files: dict[str, bytes] | None) -> None:
        self.files = files
        self.removed: list[str] = []

    def _found(self) -> dict[str, bytes]:
        if self.files is None:
            raise modal.exception.NotFoundError("no such Volume")
        return self.files

    def read_file(self, path: str) -> list[bytes]:
        if path not in self._found():
            raise FileNotFoundError(path)
        return [self._found()[path]]

    def listdir(self, path: str, *, recursive: bool) -> list[Any]:
        found = [
            SimpleNamespace(size=len(content))
            for name, content in self._found().items()
            if name.startswith(f"{path}/")
        ]
        if not found:
            raise FileNotFoundError(path)
        return found

    def remove_file(self, path: str, *, recursive: bool) -> None:
        if not any(name.startswith(f"{path}/") for name in self._found()):
            raise FileNotFoundError(path)
        self.removed.append(path)


def test_the_weights_marker_is_read_from_their_volume() -> None:
    manifest = weights.GLM_OCR
    path = f"{manifest.directory}/{weights.MARKER}"
    volumes = {weights.VOLUME_NAME: Volume({path: b"the marker"})}

    cloud = ModalCloud(volume=volumes.__getitem__)

    assert cloud.weights_marker(manifest) == b"the marker"
    assert cloud.weights_marker(weights.QWEN3_5_4B) is None
    assert ModalCloud(volume=lambda name: Volume(None)).weights_marker(manifest) is None


def test_the_compile_cache_is_an_engine_s_own() -> None:
    cache = Volume({f"{ENGINE}/graph": b"compiled", "other/empty": b""})
    volumes = {engines.CACHE_VOLUME_NAME: cache}
    cloud = ModalCloud(volume=volumes.__getitem__)

    assert not cloud.cache_is_empty(ENGINE)
    assert cloud.cache_is_empty("other")
    assert cloud.cache_is_empty("never-run")
    cloud.clear_cache(ENGINE)
    cloud.clear_cache("never-run")
    assert cache.removed == [ENGINE]
    assert ModalCloud(volume=lambda name: Volume(None)).cache_is_empty(ENGINE)


def test_the_timeline_is_the_engine_s_entry_of_the_dict() -> None:
    entries = {
        ENGINE: {
            "container": "ta-one",
            "points": {"engine_ready": "2027-01-05T10:00:00Z"},
        }
    }
    made: list[tuple[str, bool]] = []

    def dictionary(name: str, *, create_if_missing: bool) -> Any:
        made.append((name, create_if_missing))
        return SimpleNamespace(get=entries.get, hydrate=lambda: None)

    cloud = ModalCloud(dictionary=dictionary)

    cloud.create_timeline()
    assert cloud.timeline(ENGINE) == {
        "engine_ready": datetime(2027, 1, 5, 10, tzinfo=UTC)
    }
    assert cloud.timeline("sglang-glm-ocr") == {}
    assert made[0] == ("slm-ocr-cold-start", True)


def test_the_cost_is_the_month_s_metered() -> None:
    months: list[datetime] = []

    def summary(cycle: datetime) -> Any:
        months.append(cycle)
        return SimpleNamespace(metered_cost=Decimal("1.5"), billed_cost=Decimal(0))

    assert ModalCloud(summary=summary).metered(SINCE) == Decimal("1.5")
    assert months == [datetime(2027, 1, 1, tzinfo=UTC)]


def test_an_app_s_cost_is_that_of_its_hours_in_the_report() -> None:
    asked: list[dict[str, Any]] = []
    rows = [
        SimpleNamespace(description="slm-ocr-vllm-glm-ocr", cost=Decimal("0.25")),
        SimpleNamespace(description="slm-ocr-vllm-glm-ocr", cost=Decimal("0.13")),
        SimpleNamespace(description="another-app", cost=Decimal(9)),
    ]

    def report(**given: Any) -> list[Any]:
        asked.append(given)
        return rows

    workspace = SimpleNamespace(billing=SimpleNamespace(report=report))
    cloud = ModalCloud(workspace=lambda: workspace)
    since = datetime(2027, 1, 5, 18, 29, 2, tzinfo=UTC)
    now = datetime(2027, 1, 5, 19, 1, 30, tzinfo=UTC)

    assert cloud.app_cost("slm-ocr-vllm-glm-ocr", since, now) == Decimal("0.38")
    assert cloud.app_cost("slm-ocr-not-there", since, now) is None
    # Whole hours: an interval that is not whole is left out of a report.
    assert asked[0] == {
        "start": datetime(2027, 1, 5, 18, tzinfo=UTC),
        "end": datetime(2027, 1, 5, 20, tzinfo=UTC),
        "resolution": "h",
    }


_REPORT = """
import sys
from datetime import UTC, datetime
sys.path.insert(0, sys.argv[1])
import app_list_cli
from slm_ocr_modal.engine_cloud import ModalCloud
since = datetime(2027, 1, 5, 18, 29, tzinfo=UTC)
print(ModalCloud().app_cost("slm-ocr-vllm-glm-ocr", since, since))
"""


def test_the_report_is_read_with_the_pinned_client() -> None:
    done = subprocess.run(  # noqa: S603 - fixed commands, no shell
        [sys.executable, "-c", _REPORT, str(STUB_CLI.parent)],
        capture_output=True,
        text=True,
        timeout=120,
    )

    assert done.stdout.strip() == "0.38", done.stderr


_ASK = """
import sys
sys.path.insert(0, sys.argv[1])
import app_list_cli
from slm_ocr_modal.engine_cloud import ModalCloud
cloud = ModalCloud()
for token in ("wk-allowed", "wk-nowhere", "wk-unscoped", "wk-unknown"):
    print(token, cloud.token_allowed(token))
"""


def test_a_token_is_looked_up_in_the_environment_with_the_pinned_client() -> None:
    done = subprocess.run(  # noqa: S603 - fixed commands, no shell
        [sys.executable, "-c", _ASK, str(STUB_CLI.parent)],
        capture_output=True,
        text=True,
        timeout=120,
    )

    assert done.stdout.split("\n")[:4] == [
        "wk-allowed True",
        "wk-nowhere False",
        "wk-unscoped True",
        "wk-unknown False",
    ], done.stderr
