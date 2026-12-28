"""``GET /api/state``: the version, the limits, and the engine, which is the one
host the app contacts (C314)."""

import json
import platform
from importlib.metadata import version
from typing import Any

import pytest
from pydantic import SecretStr

from slm_ocr.local import pins
from slm_ocr_app import engine as engines
from slm_ocr_app.engine import EngineAddress
from webapp_support import listening, nothing_listens, running


def _state(address: EngineAddress) -> dict[str, Any]:
    with running(address) as app:
        answer = app.call()
    assert answer.status == 200
    assert answer.headers["content-type"] == ["application/json"]
    return json.loads(answer.body)


@pytest.fixture
def mac(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(platform, "system", lambda: "Darwin")
    monkeypatch.setattr(platform, "machine", lambda: "arm64")


@pytest.mark.usefixtures("mac")
def test_the_state_names_the_version_the_limits_and_a_ready_engine() -> None:
    with listening(200) as engine:
        state = _state(EngineAddress(engine.url))

    assert state == {
        "version": version("slm-ocr-app"),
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
            "command": "just mac-engine glm-ocr",
            "command_download_bytes": 2_288_081_786,
        },
    }
    assert [path for path, _ in engine.asked] == ["/health"]


@pytest.mark.usefixtures("mac")
def test_no_engine_named_and_nothing_listening_is_no_engine() -> None:
    found = _state(EngineAddress(nothing_listens()))["engine"]

    assert found["state"] == "none"
    assert found["command"] == "just mac-engine glm-ocr"


@pytest.mark.usefixtures("mac")
def test_a_named_engine_that_is_not_there_does_not_answer() -> None:
    found = _state(EngineAddress(nothing_listens(), named=True))["engine"]

    assert found["state"] == "not_answering"
    # The command starts the local engine, not the one that was named.
    assert "command" not in found


@pytest.mark.parametrize("system", [("Linux", "x86_64"), ("Darwin", "x86_64")])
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


def test_the_engine_is_asked_with_its_headers() -> None:
    headers = {"Modal-Key": SecretStr("a-secret")}
    with listening(200) as engine:
        _state(EngineAddress(engine.url, headers=headers))

    [(_, sent)] = engine.asked
    assert sent["modal-key"] == "a-secret"


@pytest.mark.usefixtures("mac")
def test_the_command_and_what_it_downloads_are_those_of_the_default_profile() -> None:
    found = _state(EngineAddress(nothing_listens()))["engine"]

    recogniser = pins.PINS.recognisers[pins.DEFAULT_PROFILE]
    downloaded = (pins.PINS.engine, recogniser.weights, recogniser.projector)
    assert found["command"] == f"just mac-engine {pins.DEFAULT_PROFILE}"
    assert found["command_download_bytes"] == sum(one.size for one in downloaded)


@pytest.mark.usefixtures("mac")
def test_a_profile_that_mac_engine_does_not_know_has_no_command() -> None:
    address = EngineAddress(nothing_listens())

    assert engines.command(address, "a-profile-with-no-files") is None
    assert engines.download_bytes(address, "a-profile-with-no-files") is None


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
    assert len(engine.asked) == 1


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
