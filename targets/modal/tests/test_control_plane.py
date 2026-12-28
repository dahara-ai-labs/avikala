"""What a session asks of Modal, through the pinned client (C181), and what it
gives the app it builds. Nothing here contacts Modal."""

import inspect
import io
import os
import subprocess
import sys
from collections.abc import Callable, Generator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from typing import Any, NamedTuple, cast

import modal
import pytest

from app_support import files
from rates_support import rates
from slm_ocr_modal import target_session
from slm_ocr_modal.budget import create_ledger, read_ledger, target_resources
from slm_ocr_modal.session import AppRow
from slm_ocr_modal.target.settings import JOBS_DICT_VARIABLE, STOP_AT_VARIABLE
from slm_ocr_modal.target_session import ModalControlPlane

STUB_CLI = Path(__file__).with_name("app_list_cli.py")
NOW = datetime(2026, 12, 26, 12, 0, tzinfo=UTC)


class Calls:
    """Records what a stand-in for a part of the client was called with."""

    def __init__(self) -> None:
        self.made: list[tuple[str, tuple[Any, ...], dict[str, Any]]] = []

    def record(self, name: str, result: object = None) -> Callable[..., Any]:
        def call(*arguments: Any, **keywords: Any) -> Any:
            self.made.append((name, arguments, keywords))
            return result

        return call


def test_the_dicts_are_made_listed_and_deleted(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = Calls()
    listed = [SimpleNamespace(name="one"), SimpleNamespace(name="two")]
    manager = SimpleNamespace(
        create=calls.record("create"),
        delete=calls.record("delete"),
        list=calls.record("list", listed),
    )
    monkeypatch.setattr(modal.Dict, "objects", manager)
    control = ModalControlPlane()

    control.create_dict("a")
    control.create_dict("b", allow_existing=True)
    control.delete_dict("a")

    assert control.dict_names() == ["one", "two"]
    assert calls.made[:3] == [
        ("create", ("a",), {"allow_existing": False}),
        ("create", ("b",), {"allow_existing": True}),
        # A Dict that is not there is not an error.
        ("delete", ("a",), {"allow_missing": True}),
    ]


def test_the_client_takes_what_the_control_plane_gives_it() -> None:
    """The stand-in above must not allow what the pinned client refuses."""
    manager = cast("Any", modal.Dict).objects
    names = {
        "create": {"name", "allow_existing"},
        "delete": {"name", "allow_missing"},
        "list": set[str](),
    }
    for method, wanted in names.items():
        assert wanted <= set(_parameters(getattr(manager, method))), method
    assert "required_keys" in _parameters(modal.Secret.from_name)


def _parameters(function: object) -> list[str]:
    return list(inspect.signature(cast("Callable[..., Any]", function)).parameters)


def test_the_secret_is_looked_up_with_its_key_and_no_value_is_read(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = Calls()
    secret = SimpleNamespace(hydrate=calls.record("hydrate"))
    monkeypatch.setattr(modal.Secret, "from_name", calls.record("from_name", secret))

    ModalControlPlane().check_secret("a-secret", "A_KEY")

    assert calls.made == [
        ("from_name", ("a-secret",), {"required_keys": ["A_KEY"]}),
        ("hydrate", (), {}),
    ]


def looked_up(state: str) -> Any:
    lifecycle = SimpleNamespace(state=modal.types.AppState(state))
    return SimpleNamespace(info=lambda: SimpleNamespace(lifecycle=lifecycle))


def returns_from_lookup(monkeypatch: pytest.MonkeyPatch, app: object) -> None:
    def lookup(name: str) -> object:
        return app

    monkeypatch.setattr(modal.App, "lookup", lookup)


@pytest.mark.parametrize("state", ["deployed", "stopping", "disabled"])
def test_an_app_that_is_deployed_is_found(
    monkeypatch: pytest.MonkeyPatch, state: str
) -> None:
    app = looked_up(state)
    returns_from_lookup(monkeypatch, app)

    assert ModalControlPlane().find_deployed("slm-ocr-target") is app


def test_no_app_is_found_where_none_is_deployed_or_it_is_stopped(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def missing(name: str) -> None:
        raise modal.exception.NotFoundError("no such app")

    monkeypatch.setattr(modal.App, "lookup", missing)
    assert ModalControlPlane().find_deployed("slm-ocr-target") is None

    returns_from_lookup(monkeypatch, looked_up("stopped"))
    assert ModalControlPlane().find_deployed("slm-ocr-target") is None


def test_a_lookup_that_fails_is_not_taken_for_no_app(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def lost(name: str) -> None:
        raise modal.exception.ConnectionError("lost")

    monkeypatch.setattr(modal.App, "lookup", lost)

    with pytest.raises(modal.exception.ConnectionError):
        ModalControlPlane().find_deployed("slm-ocr-target")


def test_the_app_list_of_the_pinned_client_is_read_and_holds_this_project_s_apps() -> (
    None
):
    control = ModalControlPlane(cli=(sys.executable, str(STUB_CLI)))

    assert control.app_list() == [
        AppRow("ap-ours", "slm-ocr-target", "deployed", "2"),
        AppRow("ap-running", "slm-ocr-sglang-glm-ocr", "ephemeral", "1"),
        AppRow("ap-engine", "slm-ocr-vllm-glm-ocr", "stopped", "0"),
    ]


@pytest.mark.parametrize(
    "variables",
    [
        {"FORCE_COLOR": "1"},
        {"FORCE_COLOR": "0", "NO_COLOR": "1"},
        {"TTY_COMPATIBLE": "1"},
    ],
)
def test_the_app_list_is_read_whatever_the_terminal_s_colours(
    monkeypatch: pytest.MonkeyPatch, variables: dict[str, str]
) -> None:
    for name, value in variables.items():
        monkeypatch.setenv(name, value)

    control = ModalControlPlane(cli=(sys.executable, str(STUB_CLI)))

    ids = [row.app_id for row in control.app_list()]
    assert ids == ["ap-ours", "ap-running", "ap-engine"]


@pytest.mark.skipif(sys.platform == "win32", reason="no process sessions")
def test_a_ctrl_c_at_the_terminal_does_not_reach_the_app_list() -> None:
    """The child is in a process session of its own."""
    tell = (
        "import json, os; print(json.dumps([{'app_id': 'a', 'description': "
        "'slm-ocr-x', 'state': str(os.getsid(0)), 'tasks': '0'}]))"
    )
    control = ModalControlPlane(cli=(sys.executable, "-c", tell))

    [row] = control.app_list()

    assert row.state != str(os.getsid(0))


def test_an_app_list_that_fails_raises() -> None:
    control = ModalControlPlane(cli=(sys.executable, "-c", "raise SystemExit(1)"))

    with pytest.raises(subprocess.CalledProcessError):
        control.app_list()


class Summary(NamedTuple):
    metered_cost: Decimal = Decimal(0)
    billed_cost: Decimal = Decimal(0)


class Quiet:
    """A control plane on which every session goes through."""

    def create_dict(self, name: str, *, allow_existing: bool = False) -> None: ...

    def delete_dict(self, name: str) -> None: ...

    def dict_names(self) -> list[str]:
        return []

    def check_secret(self, name: str, key: str) -> None: ...

    def find_deployed(self, name: str) -> None:
        return None

    def stop_app(self, app_id: str) -> None: ...

    def app_list(self) -> list[AppRow]:
        return []


@pytest.mark.parametrize("deploy", [False, True], ids=["ephemeral", "deployed"])
@pytest.mark.parametrize("engine", ["vllm-glm-ocr", "simulator"])
def test_the_app_a_session_builds_is_told_its_dict_and_deadline(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, engine: str, deploy: bool
) -> None:
    """The real app, built by the real builder: what starts and stops it is
    replaced."""
    monkeypatch.setenv("MODAL_IMAGE_BUILDER_VERSION", "2024.10")
    environments: dict[str, dict[str, str]] = {}
    real_function = modal.App.function
    started: list[str] = []

    def function(app: modal.App, **given: Any) -> Any:
        environments[given["name"]] = given["env"] or {}
        return cast("Any", real_function)(app, **given)

    @contextmanager
    def run(app: modal.App) -> Generator[modal.App]:
        started.append("run")
        yield app
        started.append("exit")

    def web_url(function: object) -> str:
        return "https://stand-in.modal.run"

    def deploying(app: modal.App) -> None:
        started.append("deploy")

    def stopping(app: modal.App) -> None:
        started.append("stop")

    def any_checkout(*_: object) -> None:
        return None

    monkeypatch.setattr(modal.App, "function", function)
    monkeypatch.setattr(modal.App, "run", run)
    monkeypatch.setattr(modal.App, "deploy", deploying)
    monkeypatch.setattr(modal.App, "stop", stopping)
    monkeypatch.setattr(modal.Function, "get_web_url", web_url)
    ledger = tmp_path / "ledger.json"
    create_ledger(ledger)
    out = io.StringIO()
    slept: list[float] = []

    def sleep(seconds: float) -> None:
        slept.append(seconds)

    if deploy:
        monkeypatch.setattr(target_session, "check_deployable", any_checkout)
    else:
        monkeypatch.setattr(target_session, "say_what_is_not_uploaded", any_checkout)

    code = target_session.main(
        [engine, *(["--deploy"] if deploy else [])],
        {"SLM_OCR_MODAL_BUDGET": "50"},
        out,
        control_plane=Quiet(),
        files=files,
        repository=tmp_path,
        uploads=lambda: "0" * 40,
        ledger=ledger,
        summary=lambda cycle: Summary(),
        rates=rates,
        clock=lambda: NOW + timedelta(seconds=sum(slept)),
        sleep=sleep,
        monotonic=lambda: sum(slept),
    )

    assert code == 0, out.getvalue()
    assert started == (["deploy", "stop"] if deploy else ["run", "exit"])
    [session] = read_ledger(ledger).sessions
    assert sorted(environments) == ["api", "parse", "serve", "sweep"]
    for name, environment in environments.items():
        assert environment[STOP_AT_VARIABLE] == "2026-12-26T12:27:00+00:00", name
        assert environment[JOBS_DICT_VARIABLE] == f"slm-ocr-target-jobs-{session.id}"
    assert "https://stand-in.modal.run" in out.getvalue()
    # The ceiling is that of what was built.
    priced = sum(
        (
            (Decimal(str(each.cpu_limit)) * Decimal("0.00001314"))
            + Decimal(each.memory_limit_mib or 0) / 1024 * Decimal("0.000002223")
            + (Decimal("0.000206") if each.gpu else 0)
        )
        * (each.max_containers or 0)
        for each in target_resources(engine)
    )
    assert session.ceiling == priced * 1800


def test_arguments_it_does_not_take_are_not_repeated(
    capsys: pytest.CaptureFixture[str],
) -> None:
    with pytest.raises(SystemExit) as stopped:
        target_session.main(
            ["simulator", "--header", "s3cret"],
            {},
            io.StringIO(),
            repository=Path.cwd(),
        )

    assert stopped.value.code == 2
    assert "s3cret" not in capsys.readouterr().err


def test_an_app_is_stopped_by_its_id(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = Calls()
    app = SimpleNamespace(stop=calls.record("stop"))
    monkeypatch.setattr(modal.App, "lookup", calls.record("lookup", app))

    ModalControlPlane().stop_app("ap-one")

    assert calls.made == [("lookup", ("ap-one",), {}), ("stop", (), {})]
