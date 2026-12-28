"""``GET /api/state``: the version, the limits, and the engine, which is the one
host the app contacts (C314)."""

import json
import platform
from dataclasses import replace
from importlib.metadata import version
from pathlib import Path
from typing import Any

import pytest
from pydantic import SecretStr

from avikala.local import engine as local_engine
from avikala.local.engine import Local
from avikala.local.pins import PINS
from avikala.pipeline import models
from avikala_app import engine as engines
from avikala_app.engine import EngineAddress
from webapp_support import listening, nothing_listens, running


def _state(address: EngineAddress) -> dict[str, Any]:
    with running(address) as app:
        answer = app.call()
    assert answer.status == 200
    assert answer.headers["content-type"] == ["application/json"]
    return json.loads(answer.body)


def _download(profile: str) -> int:
    """What ``avikala setup`` downloads where nothing is there yet."""
    local = Local()
    files = [pinned for pinned, _ in local.installed(profile)]
    return sum(one.size for one in files) + sum(
        one.size or 0 for one in local.layout_files
    )


@pytest.fixture
def mac(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """A Mac there is a local engine for, with nothing set up on it."""
    monkeypatch.setattr(platform, "system", lambda: "Darwin")
    monkeypatch.setattr(platform, "machine", lambda: "arm64")
    monkeypatch.setattr(local_engine, "physical_memory", lambda: 64 * 2**30)
    monkeypatch.setenv(models.MODELS_DIR_VARIABLE, str(tmp_path / "models"))


@pytest.mark.usefixtures("mac")
def test_the_state_names_the_version_the_limits_and_a_ready_engine() -> None:
    with listening(200) as engine:
        state = _state(EngineAddress(engine.url))

    assert state == {
        "version": version("avikala-app"),
        "limits": {
            "document_bytes": 104_857_600,
            "pages": 500,
            "result_bytes": 67_108_864,
        },
        "keeps": "until_deleted",
        "engine": {
            "state": "ready",
            "host": f"127.0.0.1:{engine.port}",
            "on_this_computer": True,
            "command": "uv run avikala setup",
            "command_download_bytes": _download(local_engine.DEFAULT_PROFILE),
        },
    }
    assert [path for path, _ in engine.asked] == ["/health", "/v1/models"]


@pytest.mark.usefixtures("mac")
def test_no_engine_named_and_nothing_listening_is_no_engine() -> None:
    found = _state(EngineAddress(nothing_listens()))["engine"]

    assert found["state"] == "none"
    assert found["command"] == "uv run avikala setup"
    assert "starts_itself" not in found


@pytest.mark.usefixtures("mac")
def test_a_named_engine_that_is_not_there_does_not_answer() -> None:
    found = _state(EngineAddress(nothing_listens(), named=True))["engine"]

    assert found["state"] == "not_answering"
    # The command starts the local engine, not the one that was named.
    assert "command" not in found


@pytest.mark.parametrize("system", [("Linux", "riscv64"), ("Darwin", "x86_64")])
def test_no_command_is_given_where_the_local_engine_does_not_run(
    system: tuple[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(platform, "system", lambda: system[0])
    monkeypatch.setattr(platform, "machine", lambda: system[1])

    assert "command" not in _state(EngineAddress(nothing_listens()))["engine"]


@pytest.mark.parametrize("named", [False, True])
def test_an_engine_that_is_loading_is_starting(named: bool) -> None:
    with listening(503) as engine:
        state = _state(EngineAddress(engine.url, named=named))

    assert state["engine"]["state"] == "starting"


@pytest.mark.parametrize("status", [401, 404, 500])
@pytest.mark.parametrize("named", [False, True])
def test_an_engine_that_is_not_ready_does_not_answer(status: int, named: bool) -> None:
    with listening(status) as engine:
        state = _state(EngineAddress(engine.url, named=named))

    assert state["engine"]["state"] == "not_answering"


def test_an_engine_that_is_slow_to_answer_does_not_answer() -> None:
    with listening(200, delay=10) as engine:
        state = _state(EngineAddress(engine.url))

    assert state["engine"]["state"] == "not_answering"


@pytest.mark.parametrize("models", [("another/model",), ()], ids=["another", "none"])
def test_what_listens_unnamed_and_does_not_name_the_model_is_something_else(
    models: tuple[str, ...],
) -> None:
    with listening(200, models=models) as engine:
        unnamed = _state(EngineAddress(engine.url))["engine"]
        named = _state(EngineAddress(engine.url, named=True))["engine"]

    assert unnamed["state"] == "other"
    # One that was named is taken at its word: a reading asks what it serves.
    assert named["state"] == "ready"


@pytest.mark.parametrize("status", [200, 404], ids=["another model", "no engine"])
@pytest.mark.usefixtures("mac")
def test_the_app_starts_its_own_where_something_else_listens(
    status: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(engines.LocalEngine, "installed", True)

    with listening(status, models=("another/model",)) as other:
        found = _state(EngineAddress(other.url))["engine"]

    assert found["state"] == "none"
    assert found["starts_itself"] is True


def test_the_engine_is_asked_with_its_headers() -> None:
    headers = {"Modal-Key": SecretStr("a-secret")}
    with listening(200) as engine:
        _state(EngineAddress(engine.url, headers=headers))

    assert engine.asked
    for _, sent in engine.asked:
        assert sent["modal-key"] == "a-secret"


@pytest.mark.parametrize("profile", [local_engine.DEFAULT_PROFILE, "qwen3.5-4b"])
@pytest.mark.usefixtures("mac")
def test_the_app_follows_the_default_profile(
    profile: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Which recogniser is the default is ``avikala.local``'s to say: the command,
    what it downloads and the name the engine serves it under follow."""
    monkeypatch.setattr(local_engine, "DEFAULT_PROFILE", profile)
    address = EngineAddress(nothing_listens())

    found = _state(address)["engine"]
    config = engines.read_settings(address, {}, {}).config

    assert found["command"] == "uv run avikala setup"
    assert found["command_download_bytes"] == _download(profile)
    assert config.recognition.profile == profile
    assert config.engine.model == PINS.recognisers[profile].served_as


@pytest.mark.usefixtures("mac")
def test_another_profile_than_the_default_is_named_in_the_command() -> None:
    address = EngineAddress(nothing_listens())
    settings = engines.read_settings(address, {}, {"--profile": "qwen3.5-4b"})

    offer = engines.LocalEngine(address, settings)

    assert offer.command() == "uv run avikala setup --profile qwen3.5-4b"


@pytest.mark.parametrize("why", ["no files", "another system", "named"])
@pytest.mark.usefixtures("mac")
def test_where_there_is_no_local_engine_none_is_offered(
    why: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    address = EngineAddress(nothing_listens(), named=why == "named")
    local = Local(pins=replace(PINS, recognisers={})) if why == "no files" else Local()
    if why == "another system":
        monkeypatch.setattr(platform, "system", lambda: "Linux")
    settings = engines.read_settings(address, {}, {"--model": "a-model"}, local)

    offer = engines.LocalEngine(address, settings, local)

    assert not offer.offered
    assert offer.command() is None
    assert offer.download_bytes() is None


def test_no_secret_of_the_engine_s_address_is_told() -> None:
    address = EngineAddress(
        "http://user:canary-password@127.0.0.1:9/canary-path?key=canary-query",
        headers={"Modal-Secret": SecretStr("canary-header")},
    )

    state = _state(address)

    assert state["engine"]["host"] == "127.0.0.1:9"
    assert "canary" not in json.dumps(state)
    assert "canary" not in repr(address)


def test_a_redirect_of_the_engine_is_not_followed() -> None:
    with (
        listening(200) as elsewhere,
        listening(307, headers=[("Location", f"{elsewhere.url}/health")]) as engine,
    ):
        state = _state(EngineAddress(engine.url))

    assert state["engine"]["state"] == "not_answering"
    assert elsewhere.asked == []


def test_no_proxy_of_the_environment_is_asked(monkeypatch: pytest.MonkeyPatch) -> None:
    with listening(200) as proxy, listening(200) as engine:
        for name in ("HTTP_PROXY", "http_proxy", "ALL_PROXY", "all_proxy"):
            monkeypatch.setenv(name, proxy.url)
        monkeypatch.delenv("NO_PROXY", raising=False)
        monkeypatch.delenv("no_proxy", raising=False)
        state = _state(EngineAddress(engine.url))

    assert state["engine"]["state"] == "ready"
    assert proxy.asked == []
    assert [path for path, _ in engine.asked] == ["/health", "/v1/models"]


@pytest.mark.parametrize(
    ("url", "host", "here"),
    [
        ("http://127.0.0.1:18080", "127.0.0.1:18080", True),
        ("http://127.8.0.1", "127.8.0.1", True),
        ("http://localhost:8000", "localhost:8000", True),
        ("http://LOCALHOST:8000", "localhost:8000", True),
        ("http://[::1]:8000", "[::1]:8000", True),
        ("http://0.0.0.0:8000", "0.0.0.0:8000", False),
        ("http://192.168.1.2:8000", "192.168.1.2:8000", False),
        ("http://engine:8000", "engine:8000", False),
        ("https://example.modal.run", "example.modal.run", False),
        ("http://127.0.0.1.example.com", "127.0.0.1.example.com", False),
        ("http://localhost.example.com", "localhost.example.com", False),
        ("http://127.0.0.1@example.com", "example.com", False),
        ("http://user:password@127.0.0.1:1", "127.0.0.1:1", True),
    ],
)
def test_only_a_loopback_engine_is_on_this_computer(
    url: str, host: str, here: bool
) -> None:
    address = engines.EngineAddress(url)

    assert address.host == host
    assert address.on_this_computer is here


@pytest.mark.parametrize("host", ["127.0.0.1", "0.0.0.0"], ids=["here", "elsewhere"])  # noqa: S104
def test_where_the_engine_is_can_be_asked_without_asking_it(host: str) -> None:
    with listening(200) as engine:
        address = EngineAddress(f"http://{host}:{engine.port}", named=True)
        with running(address) as app:
            answer = app.call("/api/engine")
            refused = app.call("/api/engine", token=None)

    assert json.loads(answer.body) == {
        "host": f"{host}:{engine.port}",
        "on_this_computer": host == "127.0.0.1",
    }
    assert refused.status == 401
    assert engine.asked == []
